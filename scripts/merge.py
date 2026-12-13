"""Pure merge logic: contributions -> objects. No I/O."""
import re
from zlib import crc32

import numpy as np
import pandas as pd

STR_COLS = [
    "src", "src_row", "src_name", "lookup_name", "component", "radec_ref", "parallax_ref",
    "photdist_ref", "pm_ref", "rv_ref", "spt", "spt_ref", "type_hint", "name", "sys_key",
]
INT_COLS = ["own_gaia_id", "primary_gaia_id", "hip"]
FLT_COLS = [
    "ra", "dec", "radec_err", "parallax", "parallax_error", "photdist", "pmra", "pmdec",
    "pmra_error", "pmdec_error", "rv", "rv_error", "gmag", "bp_rp", "vmag", "gcns_wdprob",
]
CONTRIB_COLS = STR_COLS[:3] + INT_COLS + STR_COLS[3:] + FLT_COLS + ["primary_names", "planet_flag"]

PRECEDENCE = ["gcns", "gaia_dr3", "reyle", "kirk", "ucs", "hip2007", "gcns_missing", "simbad"]
RANK = {s: i for i, s in enumerate(PRECEDENCE)}
SPT_RANK = {"reyle": 0, "kirk": 1, "ucs": 2, "simbad": 3}
VMAG_RANK = {"reyle": 0, "simbad": 1}
CENSUS = ("reyle:", "kirk:")
ZONE_RADIUS = 120.0  # arcsec: measured duplicates lie within 62" of the row they repeat, real omissions 236"+ from any row
R_PC = 200
MIN_PLX = 1000 / R_PC
SHELLS = [(240.0, 15.0), (np.inf, 7.5)]  # (outer radius pc, limiting magnitude); the inner edge is R_PC
BAND_MAX_PLX = 10  # the Gaia band stops here; GCNS decides inside 100 pc
HIP2007_REF = "2007A&A...474..653V"

SRC_COLS = {
    "name": "name_src", "type": "type_src", "ra": "radec_src", "dec": "radec_src",
    "parallax": "parallax_src", "distance_pc": "distance_src", "pmra": "pm_src", "pmdec": "pm_src",
    "rv": "rv_src", "gmag": "gmag_src", "bp_rp": "gmag_src", "vmag": "vmag_src", "spt": "spt_src",
    **{f"orb_{e}": f"orb_{e}_src" for e in
       ("period_d", "a_au", "e", "i_deg", "omega_deg", "node_deg", "tp_jd")},
}
ELEMENTS = ["period_d", "a_au", "e", "i_deg", "omega_deg", "node_deg", "tp_jd"]
OUTPUT_COLS = [
    "object_id", "name", "name_src", "type", "type_src", "system_id", "host_id", "ra", "dec",
    "radec_src", "radec_ref", "parallax", "parallax_error", "parallax_src", "parallax_ref",
    "distance_pc", "distance_src", "distance_ref", "pmra", "pmdec", "pmra_error", "pmdec_error",
    "pm_src", "pm_ref", "rv", "rv_error", "rv_src", "rv_ref", "gmag", "bp_rp", "gmag_src", "vmag",
    "vmag_src", "spt", "spt_src", "spt_ref", "gaia_dr3_id", "hip", "gj", "simbad_main_id", "outer_shell",
] + [c for e in ELEMENTS for c in (f"orb_{e}", f"orb_{e}_src", f"orb_{e}_ref")]


def make_contribs(src, d):
    d = d.reindex(columns=CONTRIB_COLS)
    d["src"] = src
    for c in STR_COLS:
        d[c] = d[c].astype(object).where(d[c].notna(), None)
    for c in INT_COLS:
        d[c] = d[c].astype("Int64")
    for c in FLT_COLS:
        d[c] = d[c].astype(float)
    d["planet_flag"] = d["planet_flag"].astype(object).fillna(False).astype(bool)
    return d.reset_index(drop=True)


def component_of(name):
    tok = name.split()[-1] if name and name.split() else ""
    m = re.fullmatch(r"([A-Z]{1,3}[a-z]?)", tok) or re.fullmatch(r".*\d([A-Z]{1,3}[a-z]?)", tok)
    return m.group(1) if m else None


def name_base(name):
    """The name without its trailing component suffix (as component_of reads it)."""
    comp = component_of(name)
    if comp is None:
        return name
    tok = name.split()[-1]
    return name[: len(name) - len(comp)] if tok != comp else name[: len(name) - len(tok)].rstrip()


def same_system_name(a, b):
    return a != b and name_base(a) == name_base(b)


def _norm(s):
    return re.sub(r"\s+", "", s) if isinstance(s, str) else None


def _within(ra, dec, ras, decs, radius):
    """True when (ra, dec) lies within `radius` arcsec (great-circle) of any point in the arrays."""
    ra, dec, ras, decs = map(np.radians, (ra, dec, np.asarray(ras), np.asarray(decs)))
    h = np.sin((decs - dec) / 2) ** 2 + np.cos(dec) * np.cos(decs) * np.sin((ras - ra) / 2) ** 2
    return bool((2 * np.degrees(np.arcsin(np.sqrt(h))) * 3600 <= radius).any())


def _first_owner(pairs):
    """pairs: iterable of (ident, object_id) in priority order -> dict, first holder wins."""
    out = {}
    for k, v in pairs:
        if pd.notna(k):
            out.setdefault(int(k), v)
    return out


def _records(resolved):
    return resolved.drop_duplicates("name").set_index("name")


def census_objects(contribs, resolved):
    """Steps 3-4. Adds object_id, drop_reason and the identity columns id_gaia, id_hip,
    id_simbad, gaia_adopted (what each census contribution adds to its object's identity set)."""
    c = contribs.copy()
    n = len(c)
    c["object_id"] = pd.Series([None] * n, dtype=object, index=c.index)
    c["drop_reason"] = pd.Series([None] * n, dtype=object, index=c.index)
    c["id_gaia"] = pd.array([None] * n, dtype="Int64")
    c["id_hip"] = pd.array([None] * n, dtype="Int64")
    c["id_simbad"] = pd.Series([None] * n, dtype=object, index=c.index)
    c["gaia_adopted"] = False
    rec = _records(resolved)

    ry = c.index[c.src == "reyle"]
    c.loc[ry, "object_id"] = "reyle:" + c.loc[ry, "src_row"]
    c.loc[ry, "id_gaia"] = c.loc[ry, "own_gaia_id"]
    c.loc[ry, "id_hip"] = c.loc[ry, "hip"]
    rg = _first_owner(zip(c.loc[ry, "own_gaia_id"], c.loc[ry, "object_id"]))
    rh = _first_owner(zip(c.loc[ry, "hip"], c.loc[ry, "object_id"]))
    gaia_owner, hip_owner = dict(rg), dict(rh)
    rnames = {}
    for i in ry:
        rnames.setdefault(_norm(c.at[i, "src_name"]), c.at[i, "object_id"])
    rpos = c.loc[ry, ["ra", "dec"]]

    for i in c.index[c.src == "kirk"]:
        g, h = c.at[i, "own_gaia_id"], c.at[i, "hip"]
        join = rg.get(int(g)) if pd.notna(g) else None
        if join is None and pd.notna(h):
            join = rh.get(int(h))
        if join is None:
            join = rnames.get(_norm(c.at[i, "src_name"]))
        if join is None:
            plx = c.at[i, "parallax"]
            if pd.notna(plx) and plx >= 100 and _within(c.at[i, "ra"], c.at[i, "dec"], rpos.ra, rpos.dec, ZONE_RADIUS):
                c.at[i, "drop_reason"] = "census_zone"
                continue
            join = "kirk:" + c.at[i, "src_row"]
        c.at[i, "object_id"] = join
        if pd.notna(g) and int(g) not in gaia_owner:
            gaia_owner[int(g)] = join
            c.at[i, "id_gaia"] = g
        if pd.notna(h) and int(h) not in hip_owner:
            hip_owner[int(h)] = join
            c.at[i, "id_hip"] = h

    census = c[c.src.isin(["reyle", "kirk"]) & c.object_id.notna()]
    has_gaia = set(census.loc[census.id_gaia.notna(), "object_id"])
    for i in census.index[census.id_hip.notna()]:
        oid = c.at[i, "object_id"]
        nm = f"HIP {int(c.at[i, 'id_hip'])}"
        if oid in has_gaia or nm not in rec.index:
            continue
        r = rec.loc[nm]
        c.at[i, "id_simbad"] = r["main_id"]
        g = r["gaia_dr3_id"]
        if pd.notna(g) and int(g) not in gaia_owner:
            gaia_owner[int(g)] = oid
            c.at[i, "id_gaia"] = g
            c.at[i, "gaia_adopted"] = True
            has_gaia.add(oid)

    names = {}
    for i in census.index:
        names.setdefault(_norm(c.at[i, "src_name"]), c.at[i, "object_id"])

    gcns_ids = set(c.loc[c.src == "gcns", "own_gaia_id"].dropna().astype(int))
    cands = []
    for i in c.index[~c.src.isin(["reyle", "kirk"]) & c.object_id.isna() & c.drop_reason.isna()]:
        g, h = c.at[i, "own_gaia_id"], c.at[i, "hip"]
        join = gaia_owner.get(int(g)) if pd.notna(g) else None
        if join is None and pd.notna(h):
            join = hip_owner.get(int(h))
        if join is None and c.at[i, "src"] == "ucs":
            join = names.get(_norm(c.at[i, "src_name"])) or names.get(_norm(c.at[i, "lookup_name"]))
        if join is None and c.at[i, "src"] == "hip2007":
            nm = f"HIP {int(h)}"
            rg2 = rec.at[nm, "gaia_dr3_id"] if nm in rec.index else None
            if pd.notna(rg2):
                join = gaia_owner.get(int(rg2))
                if join is None and int(rg2) in gcns_ids:
                    join = f"gaia:{int(rg2)}"
        if join is not None:
            c.at[i, "object_id"] = join
            continue
        plx = c.at[i, "parallax"]
        if c.at[i, "src"] != "gcns" and pd.notna(plx) and plx >= 50:
            cands.append(i)
    others = c.drop(index=cands)
    others = others[~(others.parallax < BAND_MAX_PLX)]  # a duplicate of a plx >= 50 object isn't 5x farther
    for i in cands:
        if (c.at[i, "src"] == "hip2007" or c.at[i, "parallax_ref"] == HIP2007_REF
                or _within(c.at[i, "ra"], c.at[i, "dec"], others.ra, others.dec, ZONE_RADIUS)):
            c.at[i, "drop_reason"] = "census_zone"
    return c


def _census_maps(c):
    """identity key -> object_id over census contributions."""
    cc = c[c.object_id.notna() & c.src.isin(["reyle", "kirk"])]
    m = {}
    for g, s, o in zip(cc.id_gaia, cc.id_simbad, cc.object_id):
        if pd.notna(g):
            m.setdefault(f"gaia:{int(g)}", o)
        if pd.notna(s):
            m.setdefault(f"simbad:{s}", o)
    return m


def assign_keys(contribs, resolved, planet_names=()):
    """Step 5. Adds `rec_name` (lookup name whose SIMBAD record the object takes) and the
    flags `collision` and `fallback` used by the exceptions file."""
    c = contribs.copy()
    n = len(c)
    c["rec_name"] = pd.Series([None] * n, dtype=object, index=c.index)
    c["collision"] = False
    c["fallback"] = False
    rec = _records(resolved)
    census = _census_maps(c)
    planet_targets = {rec.at[p, "main_id"] for p in planet_names if p in rec.index}

    todo = c.index[c.object_id.isna() & c.drop_reason.isna()]
    own = [i for i in todo if pd.notna(c.at[i, "own_gaia_id"])]
    for i in own:
        c.at[i, "object_id"] = f"gaia:{int(c.at[i, 'own_gaia_id'])}"

    cand = {}  # index -> (key, T, different)
    own_set = set(own)
    for i in todo:
        if i in own_set:
            continue
        name = c.at[i, "lookup_name"]
        src, sname = c.at[i, "src"], c.at[i, "src_name"]
        r = rec.loc[name] if name in rec.index else None
        if r is not None and src == "ucs" and r["main_id"] in planet_targets:
            c.at[i, "drop_reason"] = "nasa_planet"
            continue
        if r is not None and r["otype"] in ("Pl", "Pl?") and not c.at[i, "planet_flag"]:
            spt = c.at[i, "spt"]
            if not (isinstance(spt, str) and spt[:1] in "LTY"):
                r = None
        if r is None:
            c.at[i, "object_id"] = f"{src}:{sname}"
            c.at[i, "fallback"] = True
            continue
        g = r["gaia_dr3_id"]
        key = f"gaia:{int(g)}" if pd.notna(g) else f"simbad:{r['main_id']}"
        comp = c.at[i, "component"]
        diff = False
        if comp and comp != "A" and not str(r["main_id"]).rstrip().endswith(comp):
            diff = True
        pg = c.at[i, "primary_gaia_id"]
        if pd.notna(pg) and pd.notna(g) and int(g) == int(pg):
            diff = True
        cand[i] = (key, r["main_id"], diff)

    holders = {}  # (src, key) -> index of the holding row
    for i in own:
        holders.setdefault((c.at[i, "src"], c.at[i, "object_id"]), i)
    for i, (key, T, diff) in cand.items():
        if not diff:
            holders.setdefault((c.at[i, "src"], key), i)
    for i, (key, T, diff) in cand.items():
        src, sname, comp = c.at[i, "src"], c.at[i, "src_name"], c.at[i, "component"]
        if not diff:
            h = holders[(src, key)]
            if h != i:
                diff = True
                c.at[i, "collision"] = True
        if diff:
            if comp:
                c.at[i, "object_id"] = f"simbad:{T}#{comp}"
            else:
                c.at[i, "object_id"] = f"{src}:{sname}"
                c.at[i, "fallback"] = True
        else:
            c.at[i, "object_id"] = census.get(key, key)
            c.at[i, "rec_name"] = c.at[i, "lookup_name"]
    return c


def simbad_records(contribs, bulk, resolved):
    """Step 6: one SIMBAD record per object (object_id + record columns)."""
    c = contribs[contribs.object_id.notna() & contribs.drop_reason.isna()]
    rec = _records(resolved)
    bulk = bulk.drop_duplicates("gaia_dr3_id").set_index("gaia_dr3_id")
    rows = []
    for oid, g in c.groupby("object_id", sort=False):
        r = None
        if oid.startswith(CENSUS):
            own = g.loc[g.id_gaia.notna() & ~g.gaia_adopted, "id_gaia"]
            if len(own):
                r = bulk.loc[int(own.iloc[0])] if int(own.iloc[0]) in bulk.index else None
            else:
                h = g.id_hip.dropna()
                if len(h) and f"HIP {int(h.iloc[0])}" in rec.index:
                    r = rec.loc[f"HIP {int(h.iloc[0])}"]
        elif oid.startswith("gaia:"):
            gid = int(oid[5:])
            if gid in bulk.index:
                r = bulk.loc[gid]
        if r is None and not oid.startswith(CENSUS):
            names = g["rec_name"].dropna()
            if len(names) and names.iloc[0] in rec.index:
                r = rec.loc[names.iloc[0]]
        if r is not None:
            d = r.to_dict()
            d["object_id"] = oid
            rows.append(d)
    # object dtype first: a float column would round 19-digit Gaia IDs
    out = pd.DataFrame(rows, dtype=object).astype({"oid": "Int64", "gaia_dr3_id": "Int64", "hip": "Int64"})
    return out.drop(columns="name", errors="ignore").infer_objects()


STELLAR_OTYPE = lambda o: isinstance(o, str) and o.endswith("*")


def drop_pair_entries(contribs, children, records):
    """Step 8. `records` is the per-object SIMBAD record table (object_id, oid, ...).
    Returns contribs, pairs[a, b], kept[object_id, detail]."""
    c = contribs.copy()
    oid_of = dict(zip(records.object_id, records.oid))
    obj_of = {v: k for k, v in oid_of.items()}
    stellar = children[children.child_otype.map(STELLAR_OTYPE)]
    present = stellar[stellar.child.isin(obj_of)]
    pairs, kept = [], []
    entries = [o for o in oid_of if o.startswith("simbad:")]
    parent_of = {oid_of[o]: o for o in entries}
    has_children = set(stellar.parent) & set(parent_of)
    live = c[c.object_id.notna() & c.drop_reason.isna()]
    for poid in sorted(has_children):
        pobj = parent_of[poid]
        kids = [obj_of[k] for k in present.loc[present.parent == poid, "child"]]
        kids = list(dict.fromkeys(kids))
        if not kids:
            kept.append((pobj, "no child present"))
            continue
        mine = c.index[(c.object_id == pobj) & c.drop_reason.isna()]
        hip = c.index[(c.object_id == pobj) & (c.src == "hip2007") & c.drop_reason.isna()]
        if len(hip):
            kc = live[live.object_id.isin(kids)]
            g = kc.groupby("object_id")["gmag"].min().reindex(kids)
            v = kc.groupby("object_id")["vmag"].min().reindex(kids)
            if g.notna().any():
                target = g.idxmin()
            elif v.notna().any():
                target = v.idxmin()
            else:
                target = kids[0]
                kept.append((target, "HIP moved to child chosen without G or V"))
            c.loc[hip, "object_id"] = target
        rest = [i for i in mine if i not in set(hip)]
        c.loc[rest, "drop_reason"] = "system_entry"
        pairs += [(kids[0], k) for k in kids[1:]]
    return c, pd.DataFrame(pairs, columns=["a", "b"]), pd.DataFrame(kept, columns=["object_id", "detail"])


def _pick(cands, rank=RANK):
    if cands.empty:
        return cands
    cands = cands.assign(_q=cands["err"].isna(), _p=cands["src"].map(rank))
    cands = cands.sort_values(["object_id", "_q", "err", "_p"], kind="stable")
    return cands.drop_duplicates("object_id").set_index("object_id")


def _dedupe(s, rank):
    """Keep each identifier value only on its best-ranked holder."""
    df = pd.DataFrame({"v": s, "r": rank})
    df = df[df.v.notna()].sort_values(["r"], kind="stable")
    dup = df.duplicated("v", keep="first")
    out = s.copy()
    out.loc[df.index[dup]] = None
    return out


def select_values(contribs, simbad):
    """Step 9: one row per object with the best value of each quantity."""
    c = contribs[contribs.object_id.notna() & contribs.drop_reason.isna()]
    ids = pd.Index(c.object_id.unique(), name="object_id")
    out = pd.DataFrame(index=ids)
    sb = simbad.set_index("object_id")

    def assign(picked, cols):
        for dst, src_col in cols.items():
            out[dst] = picked[src_col].reindex(ids) if not picked.empty else np.nan

    k = c[c.ra.notna() & c.dec.notna()].rename(columns={"radec_err": "err", "radec_ref": "ref"})
    p = _pick(k)
    assign(p, {"ra": "ra", "dec": "dec", "radec_src": "src", "radec_ref": "ref"})

    k = c[c.parallax > 0].rename(columns={"parallax_error": "err", "parallax_ref": "ref"})
    k = k.assign(parallax_error=k["err"])
    p = _pick(k)
    assign(p, {"parallax": "parallax", "parallax_error": "parallax_error", "parallax_src": "src",
               "parallax_ref": "ref"})

    kc = c[c.pmra.notna() & c.pmdec.notna()]
    kc = kc.assign(err=np.fmax(kc.pmra_error, kc.pmdec_error), ref=kc.pm_ref)
    ks = sb[sb.pmra.notna() & sb.pmdec.notna()].reset_index()
    ks = ks.assign(src="simbad", err=np.fmax(ks.pmra_error, ks.pmdec_error), ref=ks.pm_ref)
    cols = ["object_id", "src", "pmra", "pmdec", "pmra_error", "pmdec_error", "err", "ref"]
    p = _pick(pd.concat([kc[cols], ks[cols]], ignore_index=True))
    assign(p, {"pmra": "pmra", "pmdec": "pmdec", "pmra_error": "pmra_error", "pmdec_error": "pmdec_error",
               "pm_src": "src", "pm_ref": "ref"})

    kc = c[c.rv.notna()]
    kc = kc.assign(err=kc.rv_error, ref=kc.rv_ref)
    ks = sb[sb.rv.notna()].reset_index()
    ks = ks.assign(src="simbad", err=ks.rv_error, ref=ks.rv_ref)
    cols = ["object_id", "src", "rv", "rv_error", "err", "ref"]
    p = _pick(pd.concat([kc[cols], ks[cols]], ignore_index=True))
    assign(p, {"rv": "rv", "rv_error": "rv_error", "rv_src": "src", "rv_ref": "ref"})

    k = c[c.gmag.notna()].assign(err=np.nan)
    p = _pick(k)
    assign(p, {"gmag": "gmag", "bp_rp": "bp_rp", "gmag_src": "src"})

    kc = c[c.vmag.notna()][["object_id", "src", "vmag"]]
    ks = sb[sb.vmag.notna()].reset_index().assign(src="simbad")[["object_id", "src", "vmag"]]
    p = _pick(pd.concat([kc, ks], ignore_index=True).assign(err=np.nan), VMAG_RANK)
    assign(p, {"vmag": "vmag", "vmag_src": "src"})

    kc = c[c.spt.notna() & (c.spt != "")][["object_id", "src", "spt", "spt_ref"]]
    ks = sb[sb.sp_type.notna()].reset_index().assign(src="simbad", spt=lambda d: d.sp_type, spt_ref=None)
    p = _pick(pd.concat([kc, ks[["object_id", "src", "spt", "spt_ref"]]], ignore_index=True).assign(err=np.nan),
              SPT_RANK)
    assign(p, {"spt": "spt", "spt_src": "src", "spt_ref": "spt_ref"})

    out["distance_pc"] = 1000.0 / out["parallax"]
    out["distance_src"] = out["parallax_src"]
    out["distance_ref"] = out["parallax_ref"]
    kp = c[c.photdist.notna()].assign(err=np.nan)
    p = _pick(kp)
    miss = out.distance_pc.isna()
    if not p.empty:
        pdist = p["photdist"].reindex(ids)
        out.loc[miss, "distance_pc"] = pdist[miss]
        out.loc[miss & pdist.notna(), "distance_src"] = "kirk_photdist"
        out.loc[miss & pdist.notna(), "distance_ref"] = p["photdist_ref"].reindex(ids)[miss & pdist.notna()]

    cand = []
    for rank, (d, col) in enumerate([
        (sb.reset_index().assign(src="simbad"), "common_name"),
        (c[c.src == "reyle"], "name"), (c[c.src == "kirk"], "name"), (c[c.src == "ucs"], "name"),
        (sb.reset_index().assign(src="simbad"), "main_id"),
    ]):
        t = d[d[col].notna() & (d[col] != "")][["object_id", "src", col]].rename(columns={col: "name"})
        cand.append(t.assign(_r=rank))
    # gcns/gaia_dr3 src_names are the "Gaia DR3 <id>" placeholder, which ranks last
    placeholder = c.src.isin(["gcns", "gaia_dr3"])
    s = c[c.src_name.notna()].assign(_r=5 + c.src.map(RANK) + 100 * placeholder)
    cand.append(s[["object_id", "src", "src_name", "_r"]].rename(columns={"src_name": "name"}))
    nm = pd.concat(cand, ignore_index=True).sort_values(["object_id", "_r"], kind="stable")
    nm = nm.drop_duplicates("object_id").set_index("object_id")
    out["name"] = nm["name"].reindex(ids)
    out["name_src"] = nm["src"].reindex(ids)

    cen = c[c.src.isin(["reyle", "kirk"])]
    cg = cen.dropna(subset=["id_gaia"]).groupby("object_id").id_gaia.first()
    keyg = pd.Series({o: int(o[5:]) for o in ids if o.startswith("gaia:")}, dtype="Int64")
    gaia = cg.reindex(ids).astype("Int64").fillna(keyg.reindex(ids))
    gaia = gaia.fillna(sb["gaia_dr3_id"].reindex(ids).astype("Int64"))
    prio = pd.Series(np.where(ids.str.startswith("reyle:"), 0, np.where(ids.str.startswith("kirk:"), 1, 2)),
                     index=ids)
    ch = cen.dropna(subset=["id_hip"]).groupby("object_id").id_hip.first().reindex(ids).astype("Int64")
    oh = c[(c.src == "hip2007") & c.hip.notna()].groupby("object_id").hip.first()
    oh = oh.reindex(ids).astype("Int64")
    sh = sb["hip"].reindex(ids).astype("Int64")
    hip = ch.fillna(oh).fillna(sh)
    hrank = prio.where(ch.notna(), np.where(oh.notna(), 2, 3))
    out["gaia_dr3_id"] = _dedupe(gaia, prio)
    out["hip"] = _dedupe(hip, pd.Series(hrank, index=ids))
    out["gj"] = _dedupe(sb["gj"].reindex(ids), prio)
    out["simbad_main_id"] = sb["main_id"].reindex(ids)

    out["_planet_flag"] = c.groupby("object_id").planet_flag.any().reindex(ids)
    rt = c[c.src == "reyle"].groupby("object_id").type_hint.first()
    out["_reyle_hint"] = rt.reindex(ids)
    gm = c[c.src == "gcns_missing"].groupby("object_id").type_hint.first()
    out["_gcns_hint"] = gm.reindex(ids)
    out["_wdprob"] = c.groupby("object_id").gcns_wdprob.max().reindex(ids)
    out["_has_gcns"] = c.groupby("object_id").src.agg(lambda s: (s == "gcns").any()).reindex(ids)
    out["_otype"] = sb["otype"].reindex(ids)
    out["_planet_src"] = c[c.planet_flag].groupby("object_id").src.first().reindex(ids)
    out["host_id"] = None
    return out.reset_index()


def _spt_type(spt):
    s = re.sub(r"^(usd|esd|sd)", "", spt)
    if s.startswith("D"):
        return "white_dwarf"
    if s[:1] in ("L", "T", "Y"):
        return "brown_dwarf"
    return "star"


def derive_type(objects):
    """Step 10: first rule that fires; type_src records it."""
    hint = {"LM": "star", "LM?": "star", "*": "star", "BD": "brown_dwarf", "BD?": "brown_dwarf",
            "WD": "white_dwarf", "WD?": "white_dwarf"}
    o = objects.copy()
    types, srcs = [], []
    for r in o.to_dict("records"):
        otype, ghint, spt = r["_otype"], r["_gcns_hint"], r["spt"]
        if r["_planet_flag"]:
            t, s = "planet", r["_planet_src"]
        elif r["_reyle_hint"] in hint:
            t, s = hint[r["_reyle_hint"]], "reyle"
        elif isinstance(spt, str) and spt.strip():
            t, s = _spt_type(spt.strip()), r["spt_src"]
        elif otype in ("WD*", "WD?") or ghint == "WD*":
            t, s = "white_dwarf", "simbad" if otype in ("WD*", "WD?") else "gcns_missing"
        elif otype == "BD*" or ghint == "BD*":
            t, s = "brown_dwarf", "simbad" if otype == "BD*" else "gcns_missing"
        elif r["_wdprob"] >= 0.5:
            t, s = "white_dwarf", "gcns"
        else:
            t, s = "star", "default"
        types.append(t)
        srcs.append(s)
    o["type"], o["type_src"] = types, srcs
    return o


def include(objects):
    """Step 10 inclusion. Returns (included objects, dropped[object_id, drop_reason])."""
    d = objects["distance_pc"]
    plx = objects["parallax"]
    reason = pd.Series(None, index=objects.index, dtype=object)
    reason[d.isna()] = "no_distance"
    beyond = d.notna() & ~((plx >= MIN_PLX) | (plx.isna() & (d <= R_PC)))
    reason[beyond] = "beyond_200pc"
    reason[objects["_has_gcns"].astype(bool)] = None
    drop = reason.notna()
    return objects[~drop].copy(), pd.DataFrame(
        {"object_id": objects.loc[drop, "object_id"], "drop_reason": reason[drop]})


# ---- outer shells --------------------------------------------------------------------------------


def shell_limit(parallax):
    """The limiting magnitude of the shell each parallax (mas) falls in; NaN inside R_PC."""
    plx = np.asarray(parallax, dtype=float)
    limit = np.full(plx.shape, np.nan)
    r_in = R_PC
    for r_out, mag in SHELLS:
        limit[(plx >= 1000 / r_out) & (plx < 1000 / r_in)] = mag
        r_in = r_out
    return limit


def in_shells(parallax, mag):
    """Would a star of this magnitude reach its shell's limit from the nearest point of the volume?"""
    plx, mag = np.asarray(parallax, dtype=float), np.asarray(mag, dtype=float)
    with np.errstate(invalid="ignore", divide="ignore"):
        eff = mag + 5 * np.log10(1 - plx / MIN_PLX)
        return (plx > 0) & (plx < MIN_PLX) & (eff <= shell_limit(plx))


def hipparcos_candidates(raw, neighbours, gaia, inner):
    """Raw Hipparcos rows that enter the shells on Hipparcos astrometry: those no inner row or shell
    Gaia row already stands for."""
    h = raw[(raw.Plx / raw.e_Plx >= 5) & in_shells(raw.Plx, raw.Hpmag)]
    h = h[~h.HIP.isin(inner.hip.dropna().astype("int64"))]
    seen = set(gaia.own_gaia_id.dropna().astype("int64")) | set(inner.gaia_dr3_id.dropna().astype("int64"))
    return h[~h.HIP.isin(neighbours.hip[neighbours.source_id.isin(seen)])]


def shell_objects(gaia, hip, records, neighbours, inner):
    """Contributions and objects for the shell stars. records: SIMBAD records by name ("Gaia DR3 n",
    "HIP n"); neighbours: Hipparcos -> Gaia best neighbour; inner: the 200 pc objects."""
    held = inner.hip[inner.gaia_dr3_id.isna()].dropna().astype("int64")
    dup = set(inner.gaia_dr3_id.dropna().astype("int64")) | set(neighbours.source_id[neighbours.hip.isin(held)])
    g = gaia.assign(object_id="gaia:" + gaia.src_row, drop_reason=None)
    g.loc[g.own_gaia_id.isin(dup), "drop_reason"] = "shell_inner_duplicate"

    rec = _records(records)
    r = rec.reindex(hip.lookup_name)
    h = hip.assign(object_id=("simbad:" + r.main_id).values, drop_reason=None)
    h.loc[r.gaia_dr3_id.isin(set(gaia.own_gaia_id)).values, "drop_reason"] = "shell_gaia_duplicate"
    h.loc[r.main_id.isna().values, "drop_reason"] = "no_simbad_record"

    c = pd.concat([g, h], ignore_index=True)
    c["id_gaia"] = pd.array([None] * len(c), dtype="Int64")
    c["id_hip"] = pd.array([None] * len(c), dtype="Int64")
    c["id_simbad"] = pd.Series([None] * len(c), dtype=object)
    c["gaia_adopted"] = False
    live = c[c.drop_reason.isna()]
    named = pd.DataFrame({"name": live.lookup_name.fillna(live.src_name), "object_id": live.object_id})
    per_object = named.merge(records.drop_duplicates("name"), on="name").drop(columns="name").drop_duplicates("object_id")

    o = derive_type(select_values(c, per_object))
    o["hip"] = o.hip.where(~o.hip.isin(inner.hip.dropna().astype("int64")))
    # SIMBAD can cross-identify a shell star with an unrelated inner Gaia source (HIP 82611).
    o["gaia_dr3_id"] = o.gaia_dr3_id.where(~o.gaia_dr3_id.isin(inner.gaia_dr3_id.dropna().astype("int64")))
    o["system_id"] = o.object_id
    o["outer_shell"] = True
    return c, o


def sun_row():
    r = {c: None for c in OUTPUT_COLS}
    r.update(object_id="sun", name="Sun", name_src="sun", type="star", type_src="sun", ra=0.0, dec=0.0,
             radec_src="sun", distance_pc=0.0, distance_src="sun", vmag=-26.74, vmag_src="sun")
    return r


# ---- planets -------------------------------------------------------------------------------------

NASA_ELEMENTS = {
    "period_d": "pl_orbper", "a_au": "pl_orbsmax", "e": "pl_orbeccen", "i_deg": "pl_orbincl",
    "omega_deg": "pl_orblper", "tp_jd": "pl_orbtper",
}
COPY_FROM_HOST = [
    "ra", "dec", "radec_src", "radec_ref", "parallax", "parallax_error", "parallax_src", "parallax_ref",
    "distance_pc", "distance_src", "distance_ref", "pmra", "pmdec", "pmra_error", "pmdec_error", "pm_src",
    "pm_ref", "rv", "rv_error", "rv_src", "rv_ref",
]


def _reflink(s):
    m = re.search(r"href=(\S+)", s) if isinstance(s, str) else None
    return m.group(1) if m else None


def _ident_map(objects):
    m = {}
    for r in objects.itertuples():
        m.setdefault(r.object_id, r.object_id)
        if pd.notna(r.gaia_dr3_id):
            m.setdefault(f"gaia:{int(r.gaia_dr3_id)}", r.object_id)
        if pd.notna(r.hip):
            m.setdefault(f"hip:{int(r.hip)}", r.object_id)
        if isinstance(r.simbad_main_id, str):
            m.setdefault(f"simbad:{r.simbad_main_id}", r.object_id)
    return m


def _record_keys(r):
    keys = []
    if pd.notna(r["gaia_dr3_id"]):
        keys.append(f"gaia:{int(r['gaia_dr3_id'])}")
    keys.append(f"simbad:{r['main_id']}")
    if pd.notna(r["hip"]):
        keys.append(f"hip:{int(r['hip'])}")
    return keys


def link_planets(nasa, objects, resolved):
    """Step 11 (links and orbit inputs). Returns (objects incl. planets, notes)."""
    o = objects.copy()
    for e in ELEMENTS:
        o[f"orb_{e}"], o[f"orb_{e}_src"], o[f"orb_{e}_ref"] = np.nan, None, None
    o["_pl_name"], o["_st_mass"], o["_tranmid"] = None, np.nan, np.nan
    rec = _records(resolved)
    ident = _ident_map(o)
    notes, new = [], []
    for p in nasa.itertuples():
        host = None
        gid = re.search(r"DR3 (\d+)", p.gaia_dr3_id) if isinstance(p.gaia_dr3_id, str) else None
        if gid:
            host = ident.get(f"gaia:{gid.group(1)}")
        if host is None and p.hostname in rec.index:
            for k in _record_keys(rec.loc[p.hostname]):
                if k in ident:
                    host = ident[k]
                    break
        target = None
        tr = rec.loc[p.pl_name] if p.pl_name in rec.index else None
        substellar = False
        if tr is not None and tr["otype"] in ("Pl", "Pl?", "BD*", "BD?"):
            substellar = tr["otype"] in ("BD*", "BD?")
            target = ident.get(_record_keys(tr)[0])
        elems = {}
        for e, col in NASA_ELEMENTS.items():
            v = getattr(p, col)
            if pd.notna(v):
                elems[e] = (float(v), "nasa", _reflink(getattr(p, col + "_reflink")))
        extra = {"_pl_name": p.pl_name, "_st_mass": p.st_mass, "_tranmid": p.pl_tranmid}
        if target is not None and target != host:
            i = o.index[o.object_id == target][0]
            o.at[i, "type"], o.at[i, "type_src"] = "planet", "nasa"
            if host is not None:
                o.at[i, "host_id"] = host
            for k, v in extra.items():
                o.at[i, k] = v
            for e, (v, s, ref) in elems.items():
                o.at[i, f"orb_{e}"], o.at[i, f"orb_{e}_src"], o.at[i, f"orb_{e}_ref"] = v, s, ref
            if host is None:
                notes.append(("host_not_found", "nasa", p.pl_name, p.pl_name, target, f"host {p.hostname}"))
            continue
        if host is None:
            notes.append(("host_not_found", "nasa", p.pl_name, p.pl_name, None, f"host {p.hostname}"))
            continue
        h = o.loc[o.object_id == host].iloc[0]
        row = {c: None for c in OUTPUT_COLS}
        row.update({c: h[c] for c in COPY_FROM_HOST})
        row.update(object_id=f"planet:{p.pl_name}", name=p.pl_name, name_src="nasa", type="planet",
                   type_src="nasa", host_id=host, **extra)
        for e, (v, s, ref) in elems.items():
            row[f"orb_{e}"], row[f"orb_{e}_src"], row[f"orb_{e}_ref"] = v, s, ref
        new.append(row)
        if substellar:
            notes.append(("planet_substellar_unmerged", "nasa", p.pl_name, p.pl_name,
                          f"planet:{p.pl_name}", "substellar target matched no object"))
    if new:
        o = pd.concat([o, pd.DataFrame(new)], ignore_index=True)
    cols = ["category", "src", "src_row", "src_name", "object_id", "detail"]
    return o, pd.DataFrame(notes, columns=cols)


def fill_orbits(objects):
    """Step 11 orbit rule for every row linked to a NASA planet."""
    o = objects.copy()
    for i in o.index[o["_pl_name"].notna()]:
        rng = np.random.default_rng(crc32(o.at[i, "_pl_name"].encode()))
        P, a, e = (o.at[i, f"orb_{k}"] for k in ("period_d", "a_au", "e"))
        M, tm = o.at[i, "_st_mass"], o.at[i, "_tranmid"]
        if pd.isna(P) and pd.isna(a):
            continue
        k3 = "kepler3" if pd.notna(M) else "kepler3_assumed_mass"
        M = M if pd.notna(M) else 1.0

        def put(k, v, s):
            o.at[i, f"orb_{k}"], o.at[i, f"orb_{k}_src"] = v, s

        if pd.isna(a):
            a = (M * (P / 365.25) ** 2) ** (1 / 3)
            put("a_au", a, k3)
        if pd.isna(P):
            P = np.sqrt(a ** 3 / M) * 365.25
            put("period_d", P, k3)
        if pd.isna(e):
            e = 0.0
            put("e", e, "assumed_circular")
        w = o.at[i, "orb_omega_deg"]
        if pd.isna(w):
            if e == 0:
                w = 90.0
                put("omega_deg", w, "assumed_circular")
            else:
                w = rng.uniform(0, 360)
                put("omega_deg", w, "assumed_random")
        inc = o.at[i, "orb_i_deg"]
        if pd.isna(inc):
            if pd.notna(tm):
                inc = 90.0
                put("i_deg", inc, "transit")
            else:
                inc = float(np.degrees(np.arccos(rng.uniform(0, 1))))
                put("i_deg", inc, "assumed_random")
        put("node_deg", rng.uniform(0, 360), "assumed_random")
        if pd.isna(o.at[i, "orb_tp_jd"]):
            if pd.notna(tm):
                f = np.pi / 2 - np.radians(w)
                E = 2 * np.arctan(np.sqrt((1 - e) / (1 + e)) * np.tan(f / 2))
                mean_anom = E - e * np.sin(E)
                put("tp_jd", tm - mean_anom / (2 * np.pi) * P, "transit")
            else:
                put("tp_jd", 2451545.0 + rng.uniform(0, 1) * P, "assumed_random")
    return o


# ---- systems -------------------------------------------------------------------------------------

def primary_links(contribs, objects, resolved):
    """UCS primary links. Returns DataFrame[object_id, host_id, src_row, src_name] (host_id null if
    unresolved)."""
    ident = _ident_map(objects)
    rec = _records(resolved)
    u = contribs[(contribs.src == "ucs") & contribs.object_id.isin(ident)]
    rows = []
    for r in u.itertuples():
        host = None
        if pd.notna(r.primary_gaia_id):
            host = ident.get(f"gaia:{int(r.primary_gaia_id)}")
        elif r.primary_names:
            keys = (k for nm in r.primary_names if nm in rec.index for k in _record_keys(rec.loc[nm]))
            host = next((ident[k] for k in keys if k in ident), None)
        else:
            continue
        rows.append((r.object_id, host if host != r.object_id else None, r.src_row, r.src_name))
    return pd.DataFrame(rows, columns=["object_id", "host_id", "src_row", "src_name"])


PAIR_MAX_SIGMA = 5
PAIR_MAX_DIST_PC = 1


def _too_far_apart(pairs, objects):
    o = objects.set_index("object_id")[["parallax", "parallax_error"]].astype(float)  # the Sun row makes them object
    a, b = o.loc[pairs.a], o.loc[pairs.b]
    dplx = np.abs(a.parallax.to_numpy() - b.parallax.to_numpy())
    sigma = dplx / np.hypot(a.parallax_error.to_numpy(), b.parallax_error.to_numpy())
    dist = np.abs(1000 / a.parallax.to_numpy() - 1000 / b.parallax.to_numpy())
    return (sigma > PAIR_MAX_SIGMA) & (dist > PAIR_MAX_DIST_PC)


def system_pairs(contribs, objects, gcns_pairs, elbadry, links, children_pairs):
    ident = _ident_map(objects)
    pairs = []
    c = contribs[contribs.object_id.isin(set(objects.object_id)) & contribs.sys_key.notna()]
    for _, g in c.groupby("sys_key"):
        ids = list(dict.fromkeys(g.object_id))
        pairs += [(ids[0], x) for x in ids[1:]]
    gp = gcns_pairs[(gcns_pairs.bound == 1) & (gcns_pairs.Hyades == 0) & (gcns_pairs.Coma == 0)]
    eb = elbadry[elbadry.R < 0.1]
    name = dict(zip(objects.object_id, objects.name))
    cand = [(s1, s2, bin_ == 1 or sep < 10_000) for s1, s2, bin_, sep in zip(gp.SourceID1, gp.SourceID2, gp.binary, gp.projSep)]
    cand += [(s1, s2, True) for s1, s2 in zip(eb.Source1, eb.Source2)]
    wide = []
    for s1, s2, keep in cand:
        a, b = ident.get(f"gaia:{int(s1)}"), ident.get(f"gaia:{int(s2)}")
        if a and b and (keep or same_system_name(name[a], name[b])):
            wide.append((a, b))
    wide = pd.DataFrame(wide, columns=["a", "b"])
    pairs += list(wide[~_too_far_apart(wide, objects)].itertuples(index=False, name=None))
    for a, b in zip(links.object_id, links.host_id):
        if pd.notna(b):
            pairs.append((a, b))
    pairs += list(zip(children_pairs.a, children_pairs.b))
    return pd.DataFrame(pairs, columns=["a", "b"])


def group_systems(objects, pairs):
    """Union-find over pairs and planet <-> host; adds system_id."""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    ids = set(objects.object_id)
    for a, b in zip(pairs.a, pairs.b):
        if a in ids and b in ids:
            parent[find(a)] = find(b)
    for a, h in zip(objects.object_id, objects.host_id):
        if pd.notna(h) and h in ids:
            parent[find(a)] = find(h)
    o = objects.copy()
    root = o.object_id.map(find)
    nonplanet = o.type != "planet"
    best = {}
    for oid, r, np_ in sorted(zip(o.object_id, root, nonplanet), key=lambda t: (not t[2], t[0])):
        best.setdefault(r, oid)
    o["system_id"] = root.map(best)
    return o


# ---- exceptions ----------------------------------------------------------------------------------

EXC_COLS = ["category", "src", "src_row", "src_name", "object_id", "detail"]


def exceptions(contribs, planet_notes, links, kept):
    """Step 13. planet_notes from link_planets; links from primary_links; kept from
    drop_pair_entries."""
    c = contribs
    un = links[links.host_id.isna()]
    parts = [
        planet_notes,
        pd.DataFrame({"category": "primary_link_unresolved", "src": "ucs", "src_row": un.src_row,
                      "src_name": un.src_name, "object_id": un.object_id,
                      "detail": "named primary resolves to no included object"}),
        pd.DataFrame({"category": "pair_entry_unresolved", "src": "simbad", "src_row": kept.object_id,
                      "src_name": kept.object_id, "object_id": kept.object_id, "detail": kept.detail}),
    ]

    def take(mask, category, detail=""):
        d = c[mask]
        parts.append(pd.DataFrame({
            "category": category, "src": d.src, "src_row": d.src_row, "src_name": d.src_name,
            "object_id": d.object_id, "detail": detail}))

    take((c.src == "gcns") & (c.parallax >= 50) & ~c.object_id.fillna("").str.startswith(CENSUS),
         "gcns_census_unmatched", "GCNS plx >= 50 joined no census object")
    take((c.src == "kirk") & (c.drop_reason == "census_zone"), "kirk_zone_unmatched",
         "Kirk leaf plx >= 100 within 120\" of a Reyle row")
    take((c.src == "reyle") & (c.parallax < 100), "reyle_outside_10pc", "Reyle plx < 100")
    # gaia_dr3 rows fetched by id join after assign_keys and carry NaN here, which must not count
    take(c.collision.eq(True), "same_source_collision", "guard (c) fired")
    take(c.fallback.eq(True), "own_key_fallback", "keyed by source name")
    return pd.concat(parts, ignore_index=True)[EXC_COLS]
