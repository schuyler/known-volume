"""Export the objects to viewer/data/ for the browser viewer.

Rows beyond the complete volume (outer_shell) are filed in the bands like any star, never in the layer
unless they have no magnitude, and flagged in the label shards."""
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from astropy import units as u
from astropy.coordinates import SkyCoord

ROOT = Path(__file__).resolve().parent.parent
TYPES = ["star", "brown_dwarf", "white_dwarf"]
SUN_ABS_G = 4.67  # Casagrande & VandenBerg 2018
SUN_BP_RP = 0.82
SUN_SPT = "G2V"
# Rough BP-RP for a mid-class dwarf of each spectral class (Pecaut & Mamajek); D is a white dwarf.
SPT_BP_RP = {"O": -0.45, "B": -0.2, "A": 0.15, "F": 0.6, "G": 0.85, "K": 1.4, "M": 2.8,
             "L": 4.5, "T": 5.0, "Y": 5.0, "D": 0.0}
GIANT_MAX_ABS_G = 2.0
COLOURS = {"O": "blue", "B": "blue", "A": "white", "F": "yellow-white", "G": "yellow", "K": "orange", "M": "red"}
LUMINOSITY = {"VI": "subdwarf", "V": "dwarf", "IV": "subgiant", "III": "giant", "II": "bright giant"}
SPT_CLASS = re.compile(r"(esd|usd|sd|d)?([OBAFGKMLTYC])(\d?)")
# (?!NT) keeps the "INT-G" gravity flag from reading as class I
SPT_LUMINOSITY = re.compile(r"(Iab|Ia|Ib|III|II|IV|VI|V|I)(?!NT)")
LETTERS = "αβγδεζηθικλμνξοπρστυφχψω"
GREEK = dict(zip(
    "alf bet gam del eps zet eta tet iot kap lam mu nu ksi omi pi rho sig tau ups phi chi psi ome".split(), LETTERS))
GREEK |= dict(zip("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma "
                  "tau upsilon phi chi psi omega".split(), LETTERS))
SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
# Bayer forms, e.g. "* kap01 Scl B" -> "κ¹ Scl B"; requiring a constellation after it avoids false hits.
BAYER = re.compile(r"\b(" + "|".join(GREEK) + r")\.?(\d*)(?= [A-Z][A-Za-z]{2}\b)")
# Latin Bayer letters carry SIMBAD's zero-padded component ("q01 Eri"); "V740 Cas" is a variable star.
LATIN_BAYER = re.compile(r"\b([A-Za-z])(0\d)(?= [A-Z][A-Za-z]{2}\b)")
GENITIVE = dict(line.split(" ", 1) for line in """\
And Andromedae|Ant Antliae|Aps Apodis|Aqr Aquarii|Aql Aquilae|Ara Arae|Ari Arietis|Aur Aurigae|Boo Boötis|Cae Caeli|\
Cam Camelopardalis|Cnc Cancri|CVn Canum Venaticorum|CMa Canis Majoris|CMi Canis Minoris|Cap Capricorni|Car Carinae|\
Cas Cassiopeiae|Cen Centauri|Cep Cephei|Cet Ceti|Cha Chamaeleontis|Cir Circini|Col Columbae|Com Comae Berenices|\
CrA Coronae Australis|CrB Coronae Borealis|Crv Corvi|Crt Crateris|Cru Crucis|Cyg Cygni|Del Delphini|Dor Doradus|\
Dra Draconis|Equ Equulei|Eri Eridani|For Fornacis|Gem Geminorum|Gru Gruis|Her Herculis|Hor Horologii|Hya Hydrae|\
Hyi Hydri|Ind Indi|Lac Lacertae|Leo Leonis|LMi Leonis Minoris|Lep Leporis|Lib Librae|Lup Lupi|Lyn Lyncis|Lyr Lyrae|\
Men Mensae|Mic Microscopii|Mon Monocerotis|Mus Muscae|Nor Normae|Oct Octantis|Oph Ophiuchi|Ori Orionis|Pav Pavonis|\
Peg Pegasi|Per Persei|Phe Phoenicis|Pic Pictoris|Psc Piscium|PsA Piscis Austrini|Pup Puppis|Pyx Pyxidis|Ret Reticuli|\
Sge Sagittae|Sgr Sagittarii|Sco Scorpii|Scl Sculptoris|Sct Scuti|Ser Serpentis|Sex Sextantis|Tau Tauri|\
Tel Telescopii|Tri Trianguli|TrA Trianguli Australis|Tuc Tucanae|UMa Ursae Majoris|UMi Ursae Minoris|Vel Velorum|\
Vir Virginis|Vol Volantis|Vul Vulpeculae""".split("|"))
# Only a trailing constellation (plus component and planet letters) is a designation's; catalogue names keep theirs.
CONSTELLATION = re.compile(r" (" + "|".join(GENITIVE) + r")((?: [A-Z][a-z]?| AB)?(?: [b-z])?)$")
FAMILY = {**dict.fromkeys(["WISEA", "WISEPC", "WISEPA", "WISEP", "WISEU"], "WISE"),
          **dict.fromkeys(["2MASSW", "2MASSI"], "2MASS"), "DENIS-P": "DENIS", "SDSSp": "SDSS",
          **dict.fromkeys(["CWISEP", "CWISER"], "CWISE"),
          "WISENF": "WISE", "2MASP": "2MASS"}
# Tiers of the alternate names in the box; family tokens are mapped through FAMILY first.
TIERS = {t: ks.split() for t, ks in {
    4: "GJ Gl NN", 5: "HD HR", 6: "Wolf Ross Lalande Lacaille Groombridge LHS LTT NLTT LP L", 7: "HIP",
    8: "BD CD CPD", 9: "G LSPM PM UPM", 10: "2MASS WISE CWISE DENIS PSO SDSS ULAS"}.items()}
# A designation is followed by a constellation that isn't followed by a number or J: "S Ori 62" is a cluster star.
_DESIGNATION_END = rf" ({'|'.join(GENITIVE)})\b(?! \d| J\d)"
_GREEK = "|".join(GREEK)
BAYER_FLAMSTEED = re.compile(rf"^(\* +[A-Za-z](0\d)?|(\* +)?(({_GREEK})\.?\d*|[a-z](0\d)?|[A-Q](0\d)?|\d+)){_DESIGNATION_END}")
VARIABLE = re.compile(rf"^(V\* +)?(V\d+|[R-Z]|[A-Z][A-Z]){_DESIGNATION_END}")
SIGNED_CATALOGUE = re.compile(r"^(BD|CD|CPD)[+-]")
SEXAGESIMAL = re.compile(r"^(.+?) ?J(\d{4})\d*(\.\d+)?([+-])(\d{4})\d*(\.\d+)?(.*)$")
PSO = re.compile(r"^PSO J(\d{3}\.\d)\d*([+-]\d+)\.\d+(.*)$")
GAIA_ID = re.compile(r"^Gaia (DR2|EDR3|DR3) \d+$")
GAIA_DR3 = re.compile(r"^Gaia DR3 (\d+)$")
TAGS = [None, "Variable", "Binary"]
RADIUS_PC = 200
FORMAT_VERSION = 1  # bump by hand when a viewer data format changes; viewer/main.js checks it
SEARCH_FIRST_ROWS = 20_000  # search-first.json: the first rows of search.json,
SEARCH_FIRST_PC = 20  # plus objects this close to Sol, plus planet hosts
LABEL_SHARD = 4096  # objects per label shard, before rounding up to whole filing units
BAND_WIDTH = 1.5  # mag
BASE_CELL = 40.0  # pc
SLIDER_CAP = 15.0  # limiting magnitude that sizes the blocks


def superscript(digits):
    return digits.lstrip("0").translate(SUPERSCRIPT)


def display_name(name):
    name = BAYER.sub(lambda m: GREEK[m[1]] + superscript(m[2]), name)
    name = LATIN_BAYER.sub(lambda m: m[1] + superscript(m[2]), name)
    if not name.startswith("Speedy"):  # "Speedy Mic" is BO Mic's nickname, not a designation
        name = CONSTELLATION.sub(lambda m: " " + GENITIVE[m[1]] + m[2], name)
    name = " ".join(name.split())
    return "Sol" if name == "Sun" else re.sub(r"^(V\*|\*\*|\*) +", "", name)


def short_designation(name):
    if m := SEXAGESIMAL.match(name):
        return f"{FAMILY.get(m[1], m[1])} J{m[2]}{m[4]}{m[5]}{m[7]}"
    if m := PSO.match(name):
        return f"PSO J{m[1]}{m[2]}{m[3]}"
    return None


def shown(name):
    return display_name(re.sub(r"^NAME ", "", name))


def candidates(src_names, oid, main, gj, hip):
    """Raw names an object is known by, apart from Gaia IDs: its catalogue source names, SIMBAD main ID, GJ and HIP."""
    names = [*src_names.get(oid, []), main, gj, f"HIP {hip}" if pd.notna(hip) else None]
    return [n for n in names if isinstance(n, str) and not GAIA_ID.match(n)]


def name_tier(raw):
    """1 (proper names) to 11 (everything else), the order alternate names are listed in the box."""
    if raw.startswith("NAME "):
        return 1
    if BAYER_FLAMSTEED.match(raw):
        return 2
    if VARIABLE.match(raw):
        return 3
    if SIGNED_CATALOGUE.match(raw):
        return 8
    token = raw.split(" ", 1)[0]
    token = FAMILY.get(token, token)
    return next((t for t, tokens in TIERS.items() if token in tokens), 11)


def box_alternates(df, members):
    """Row of df -> the alternate names the box shows, ", "-joined in tier order; rows with none are left out.
    A row with a name in tiers 1-6, its primary's included, shows no name beyond tier 6."""
    src_names = members.groupby("object_id").src_name.agg(list)
    cols = ["object_id", "name", "simbad_main_id", "gj", "hip"]
    out = {}
    for i, (oid, name, *rest) in enumerate(df[cols].itertuples(index=False)):
        own = shown(name).casefold()
        tiers = {}
        for n in candidates(src_names, oid, *rest):
            d = shown(n)
            if d.casefold() != own:
                tiers[d] = min(name_tier(n), tiers.get(d, 11))
        if tiers and min(*tiers.values(), name_tier(name)) <= 6:
            tiers = {d: t for d, t in tiers.items() if t <= 6}
        if tiers:
            out[i] = ", ".join(sorted(tiers, key=lambda d: (tiers[d], d.casefold())))
    return out


def alternate_names(df, planets, members):
    """Row of df -> sorted alternate names and short forms, in display form, including its planets'; rows with none are left out."""
    src_names = members.groupby("object_id").src_name.agg(list)

    def names_of(oid, name, main, gj, hip):
        own = shown(name)
        names = {shown(n) for n in candidates(src_names, oid, main, gj, hip)} | {own}
        return {x for n in names for x in (n, short_designation(n)) if x and x.casefold() != own.casefold()}

    cols = ["object_id", "name", "simbad_main_id", "gj", "hip"]
    alt = {i: names_of(*r) for i, r in enumerate(df[cols].itertuples(index=False))}
    index_of = {oid: i for i, oid in enumerate(df.object_id)}
    for host, *r in planets[["host_id", *cols]].itertuples(index=False):
        if host in index_of:
            alt[index_of[host]] |= names_of(*r)
    host_names = [shown(n).casefold() for n in df.name]
    kept = {i: sorted(x for x in names if x.casefold() != host_names[i]) for i, names in alt.items()}
    return {i: names for i, names in kept.items() if names}


def catalogue_tag(name):
    # SIMBAD's prefix says which kind of catalogue the name is from; display_name drops it.
    return {"V*": "Variable", "**": "Binary"}.get(name.split(" ", 1)[0])


def load_objects(parquet_path):
    df = pd.read_parquet(parquet_path)
    planets = df[df.type == "planet"]
    objs = df[df.type != "planet"].reset_index(drop=True)
    index_of = {oid: i for i, oid in enumerate(objs.object_id)}
    planets_by_host = {}
    for host, name in zip(planets.host_id, planets.name):
        if host in index_of:
            planets_by_host.setdefault(index_of[host], []).append(name)
    has_a = planets[planets.orb_a_au.notna() & planets.host_id.isin(index_of)]
    orbits_by_host = {}
    for host, a in zip(has_a.host_id, has_a.orb_a_au):
        orbits_by_host.setdefault(index_of[host], []).append(a)
    return objs, planets_by_host, orbits_by_host, planets


def galactic_xyz(ra_deg, dec_deg, dist_pc):
    c = SkyCoord(ra=np.asarray(ra_deg) * u.deg, dec=np.asarray(dec_deg) * u.deg,
                 distance=np.asarray(dist_pc) * u.pc, frame="icrs").galactic.cartesian
    return np.column_stack([c.x.value, c.y.value, c.z.value]).astype(np.float32)


def abs_g(gmag, dist_pc):
    gmag, dist_pc = np.asarray(gmag, float), np.asarray(dist_pc, float)
    with np.errstate(divide="ignore"):
        out = gmag - 5 * np.log10(dist_pc) + 5
    out[dist_pc == 0] = np.nan
    return out.astype(np.float32)


def spt_bp_rp(spt):
    if not isinstance(spt, str):
        return np.nan
    if spt.startswith("D"):
        return SPT_BP_RP["D"]
    m = re.search("[OBAFGKMLTY]", spt)
    return SPT_BP_RP[m[0]] if m else np.nan


def readable_spt(spt, abs_g):
    if not isinstance(spt, str):
        return None
    if spt == "wd":
        return "White dwarf"
    if spt.startswith("D"):
        return f"White dwarf ({spt[:2] if spt[1:2].isupper() else 'D'})"
    m = SPT_CLASS.search(spt)
    if not m:
        return spt
    prefix, letter, digit = m.groups()
    code = letter + digit
    if letter in "LTY":
        return f"Brown dwarf ({code})"
    if letter == "C":
        return f"Carbon star ({code})"
    lum = SPT_LUMINOSITY.search(spt, m.end())
    if prefix and prefix != "d":
        noun = "subdwarf"
    elif prefix:
        noun = "dwarf"
    elif lum:
        noun = LUMINOSITY.get(lum[1], "supergiant")
    else:
        noun = "giant" if letter in "GKM" and abs_g < GIANT_MAX_ABS_G else "dwarf"
    if letter == "A" and noun == "dwarf":
        noun = "main-sequence star"
    return f"{COLOURS[letter].capitalize()} {noun} ({code})"


def system_distance(df):
    best = df.sort_values("parallax_error", na_position="last").groupby("system_id").distance_pc.first()
    return df.system_id.map(best)


def system_primary(df, mags):
    """Companion row -> row of its system's brightest member; members without a magnitude are never brightest."""
    members = pd.DataFrame({"system": df.system_id.to_numpy(), "mag": mags}).dropna(subset=["mag"])
    best = members.sort_values("mag", kind="stable").groupby("system").head(1)
    primary = df.system_id.map(pd.Series(best.index, index=best.system))
    return {i: int(p) for i, p in enumerate(primary) if pd.notna(p) and p != i}


def visibility_radius(abs_mag, m_lim):
    """Distance in pc at which an object of this absolute magnitude reaches apparent magnitude m_lim."""
    return 10 ** ((m_lim - abs_mag + 5) / 5)


def band_edges(bright_mags):
    """(bright, faint) per band, anchored below the brightest magnitude; the last band, whose faint is None, is the remainder."""
    edge = np.floor(np.min(bright_mags) / BAND_WIDTH) * BAND_WIDTH
    edges = []
    while visibility_radius(edge, SLIDER_CAP) >= BASE_CELL:
        edges.append((float(edge), float(edge + BAND_WIDTH)))
        edge += BAND_WIDTH
    return [*edges, (float(edge), None)]


def block_side(bright_edge):
    """Largest BASE_CELL * 2**k, k >= 0, that does not exceed the band's visibility radius at the cap."""
    k = np.floor(np.log2(visibility_radius(bright_edge, SLIDER_CAP) / BASE_CELL))
    return BASE_CELL * 2 ** max(int(k), 0)


def search_rank(pos, ag):
    """id -> rank by magnitude as seen from Sol (0 is the brightest), in float64 as the viewer's search orders results."""
    with np.errstate(divide="ignore"):
        mag = np.where(np.isnan(ag), 99.0, ag) + 5 * np.log10(np.hypot.reduce(pos.astype(np.float64), axis=1) / 10)
    rank = np.empty(len(pos), np.uint32)
    rank[np.argsort(mag, kind="stable")] = np.arange(len(pos))
    return rank


def filing_units(pos, primary):
    """id -> label (the lowest id) of its component: objects linked by being a companion or primary, or by sharing a float32 position."""
    n = len(pos)
    _, same = np.unique(pos, axis=0, return_inverse=True)
    first = np.full(same.max() + 1, n)
    np.minimum.at(first, same.ravel(), np.arange(n))
    companions = np.flatnonzero(primary >= 0)
    a = np.concatenate([np.arange(n), companions])
    b = np.concatenate([first[same.ravel()], primary[companions]])
    label = np.arange(n)
    while True:
        low = np.minimum(label[a], label[b])
        before = label.copy()
        np.minimum.at(label, a, low)
        np.minimum.at(label, b, low)
        if (label == before).all():
            return label


def file_objects(pos, ag, types, primary, hosts, shell):
    """Assign each object to the layer or a band file, each filing unit whole.

    Returns (file number per object: 0 is the layer, then the band files in manifest order;
    filing unit per object; manifest)."""
    n = len(pos)
    unit = filing_units(pos, primary)
    layer = ((types != 0) & ~shell) | np.isnan(ag)
    layer[list(hosts)] = True
    in_layer = np.zeros(n, bool)
    np.logical_or.at(in_layer, unit, layer)
    layer = in_layer[unit]
    # Each unit files by its brightest member, the lowest id on ties.
    order = np.lexsort((np.arange(n), ag, unit))
    heads = order[np.r_[True, unit[order][1:] != unit[order][:-1]]]
    head_of = np.empty(n, int)
    head_of[unit[heads]] = heads
    filing = head_of[unit]
    file_number = np.zeros(n, np.uint16)
    rest = np.flatnonzero(~layer)
    edges = band_edges(ag[filing[rest]])
    sides = np.array([block_side(b) for b, _ in edges])
    band = np.searchsorted([b for b, _ in edges], ag[filing[rest]], side="right") - 1
    block = np.floor(pos[filing[rest]] / sides[band, None] + 0.5).astype(int)
    keys, group = np.unique(np.column_stack([band, block]), axis=0, return_inverse=True)
    bands = [{"bright": b, "faint": f, "side": float(s), "files": []} for (b, f), s in zip(edges, sides)]
    for g, (b, *ijk) in enumerate(keys):
        members = rest[group.ravel() == g]
        bands[b]["files"].append([*map(int, ijk), len(members)])
        file_number[members] = g + 1
    return file_number, unit, {"origin": [0, 0, 0], "layer": int(layer.sum()), "bands": bands}


def write_band_files(pos, bp_rp, ag, types, file_number, manifest, out_dir):
    """Write the layer, the band files and the manifest under out_dir/bands; ids are positions in file order."""
    bands_dir = out_dir / "bands"
    shutil.rmtree(bands_dir, ignore_errors=True)
    bands_dir.mkdir()
    files = [(bands_dir / "layer.bin", np.zeros(3))]
    for b, band in enumerate(manifest["bands"]):
        (bands_dir / str(b)).mkdir()
        files += [(bands_dir / str(b) / f"{i}_{j}_{k}.bin", band["side"] * np.array([i, j, k]))
                  for i, j, k, _ in band["files"]]
    starts = np.searchsorted(file_number, np.arange(len(files) + 1))
    for (path, centre), a, b in zip(files, starts, starts[1:]):
        ids = np.arange(a, b)
        with open(path, "wb") as f:
            f.write((pos[ids].astype(np.float64) - centre).astype("<f4").tobytes())
            f.write(bp_rp[ids].astype("<f4").tobytes())
            f.write(ag[ids].astype("<f4").tobytes())
            f.write(ids.astype("<u4").tobytes())
            f.write(types[ids].astype(np.uint8).tobytes())
    with open(bands_dir / "manifest.json", "w") as f:
        json.dump(manifest, f)


def label_shards(unit):
    """Start ids of the label shards, given each id's filing unit (a unit's ids are consecutive)."""
    bounds = [*np.flatnonzero(np.r_[True, unit[1:] != unit[:-1]]).tolist(), len(unit)]
    starts, size = [0], 0
    for a, b in zip(bounds, bounds[1:]):
        if size and size + b - a > LABEL_SHARD:
            starts.append(a)
            size = 0
        size += b - a
    return starts


def write_labels(gaia, primary, spt_code, tag_code, shell, names, alternates, starts, out_dir):
    """Write out_dir/labels/<s>.bin per shard; every argument is indexed by id, names are "" for Gaia DR3 objects
    and alternates "" for none. A shard's text is its names, then its alternates, one line per object."""
    labels_dir = out_dir / "labels"
    shutil.rmtree(labels_dir, ignore_errors=True)
    labels_dir.mkdir()
    assert not any("\n" in text for text in [*names, *alternates])
    for s, (a, b) in enumerate(zip(starts, [*starts[1:], len(names)])):
        with open(labels_dir / f"{s}.bin", "wb") as f:
            f.write(gaia[a:b].astype("<u8").tobytes())
            f.write(primary[a:b].astype("<i4").tobytes())
            f.write(spt_code[a:b].astype("<u2").tobytes())
            f.write(tag_code[a:b].astype("u1").tobytes())
            f.write(shell[a:b].astype("u1").tobytes())
            f.write("\n".join([*names[a:b], *alternates[a:b]]).encode())


def search_rows(names, alt_names, planets_by_host, rank):
    """[id, name, alternate names] for each object with a name that isn't a Gaia designation, alternates or planets,
    in rank order; name is null when it is "" or a Gaia designation."""
    rows = []
    for i, name in enumerate(names):
        name = None if not name or GAIA_ID.match(name) else name
        if name is not None or i in alt_names or i in planets_by_host:
            rows.append([i, name, alt_names.get(i, [])])
    rows.sort(key=lambda r: rank[r[0]])
    return rows


def write_viewer_data(df, planets_by_host, orbits_by_host, alt_names, box_alts, out_dir):
    """Object ids are positions in the order (file number, filing unit, row of df), so each file's objects and each
    unit's are consecutive ids. Returns the row of df of each id."""
    out_dir.mkdir(parents=True, exist_ok=True)
    dist = system_distance(df)
    pos = galactic_xyz(df.ra, df.dec, dist)
    bp_rp = df.bp_rp.fillna(df.spt.map(spt_bp_rp)).to_numpy(np.float32, na_value=np.nan)
    ag = abs_g(df.gmag.fillna(df.vmag), dist)
    sun = (dist == 0).to_numpy()
    bp_rp[sun], ag[sun] = SUN_BP_RP, SUN_ABS_G
    types = df.type.map(TYPES.index).to_numpy(np.uint8)
    gaia = np.array([int(m[1]) if (m := GAIA_DR3.match(n)) else 0 for n in df.name], dtype="<u8")
    shown_names = np.array(["" if g else display_name(n) for n, g in zip(df.name, gaia)], dtype=object)
    spt = [readable_spt(SUN_SPT if d == 0 else s, a) for s, d, a in zip(df.spt, dist, ag)]
    spt_table = [None, *sorted({s for s in spt if s})]
    spt_index = {s: i for i, s in enumerate(spt_table)}
    spt_code = np.array([spt_index[s] if s else 0 for s in spt], dtype="<u2")
    tag_code = np.array([TAGS.index(catalogue_tag(n)) for n in df.name], dtype="u1")
    primary = np.full(len(df), -1, dtype="<i4")
    for c, p in system_primary(df, ag).items():
        primary[c] = p
    shell = df.outer_shell.to_numpy(bool)
    file_number, unit, manifest = file_objects(pos, ag, types, primary, planets_by_host, shell)
    manifest["format"] = FORMAT_VERSION
    manifest["export"] = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    order = np.lexsort((np.arange(len(df)), unit, file_number))
    new_id = np.empty(len(df), int)
    new_id[order] = np.arange(len(df))
    primary = np.where(primary[order] >= 0, new_id[primary[order]], -1)
    write_band_files(pos[order], bp_rp[order], ag[order], types[order], file_number[order], manifest, out_dir)
    starts = label_shards(unit[order])
    write_labels(gaia[order], primary, spt_code[order], tag_code[order], shell[order], shown_names[order].tolist(),
                [box_alts.get(int(i), "") for i in order], starts, out_dir)
    keyed = lambda d: {int(new_id[i]): v for i, v in d.items()}
    planets = keyed({i: [display_name(n) for n in names] for i, names in planets_by_host.items()})
    rows = search_rows(shown_names[order].tolist(), keyed(alt_names), planets, search_rank(pos[order], ag[order]))
    near = dist.to_numpy() <= SEARCH_FIRST_PC
    first = [r for k, r in enumerate(rows) if k < SEARCH_FIRST_ROWS or near[order[r[0]]] or r[0] in planets]
    for name, subset in [("search.json", rows), ("search-first.json", first)]:
        with open(out_dir / name, "w", encoding="utf-8") as f:
            json.dump(subset, f, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    meta = {
        "count": len(df),
        "radius": RADIUS_PC,
        "extent": int(np.ceil(dist.max())),
        "sol": int(new_id[np.flatnonzero(sun)[0]]),
        "types": TYPES,
        "spt_table": spt_table,
        "tag_table": TAGS,
        "labels": starts,
        "planets": {str(i): names for i, names in planets.items()},
        "orbits": {str(i): a for i, a in keyed(orbits_by_host).items()},
    }
    with open(out_dir / "meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return order


def main():
    df, planets_by_host, orbits_by_host, planets = load_objects(ROOT / "db" / "known_volume_200pc.parquet")
    members = pd.read_parquet(ROOT / "db" / "known_volume_200pc_members.parquet")
    write_viewer_data(df, planets_by_host, orbits_by_host, alternate_names(df, planets, members),
                      box_alternates(df, members), ROOT / "viewer" / "data")
    print(f"wrote {len(df)} objects, {len(planets_by_host)} planet hosts")


if __name__ == "__main__":
    main()
