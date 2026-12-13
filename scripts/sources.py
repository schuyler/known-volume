"""Raw catalogue downloads (cached under data/raw/) and normalizers to the contributions schema."""
import hashlib
import io
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from merge import BAND_MAX_PLX, MIN_PLX, R_PC, SHELLS, component_of, make_contribs

RAW = Path("data/raw")
VIZIER_SERVER = "vizier.cfa.harvard.edu"
NASA_TAP = "https://exoplanetarchive.ipac.caltech.edu/TAP/sync"
UCS_RECORD = "https://zenodo.org/api/records/15802304"


def cached(key, download):
    path = RAW / f"{key}.parquet"
    if path.exists():
        return pd.read_parquet(path)
    df = download()
    RAW.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return df


def cached_by_content(prefix, items, download):
    """cached() keyed on the set of items, so a changed input set fetches afresh."""
    digest = hashlib.sha1("\n".join(map(str, sorted(items))).encode()).hexdigest()[:12]
    return cached(f"{prefix}_{digest}", download)


def _vizier(catalog, columns=("**",), **kw):
    from astroquery.vizier import Vizier

    v = Vizier(columns=list(columns), row_limit=-1, **kw)
    v.VIZIER_SERVER = VIZIER_SERVER
    return v.get_catalogs(catalog)[0].to_pandas()


def fetch_gcns():
    return cached("gcns", lambda: _vizier("J/A+A/649/A6/table1c"))


def fetch_gcns_missing():
    return cached("gcns_missing", lambda: _vizier("J/A+A/649/A6/missing"))


def fetch_gcns_pairs():
    return cached("gcns_pairs", lambda: _vizier("J/A+A/649/A6/table3"))


def fetch_reyle():
    return cached("reyle", lambda: _vizier("J/A+A/650/A201/tablea1"))


def fetch_kirk():
    return cached("kirk", lambda: _vizier("J/ApJS/271/55/table4"))


def fetch_kirk_photdist():
    return cached("kirk_photdist", lambda: _vizier("J/ApJS/271/55/table2"))


def fetch_hip2007():
    return cached("hip2007", lambda: _vizier("I/311/hip2"))


def fetch_elbadry():
    return cached(
        "elbadry_5mas",
        lambda: _vizier(
            "J/MNRAS/506/2269/catalog",
            columns=["Source1", "Source2", "Plx1", "R"],
            column_filters={"Plx1": f">={MIN_PLX:g}"},
        ),
    )


def fetch_nasa():
    def download():
        r = requests.post(
            NASA_TAP,
            data={"query": "select * from pscomppars", "format": "csv"},
            timeout=300,
        )
        r.raise_for_status()
        return pd.read_csv(io.StringIO(r.text), low_memory=False)

    return cached("nasa", download)


def fetch_ucs():
    def download():
        rec = requests.get(UCS_RECORD, timeout=60).json()
        url = next(f["links"]["self"] for f in rec["files"] if f["key"] == "UltracoolSheet - Main.csv")
        r = requests.get(url, timeout=300)
        r.raise_for_status()
        df = pd.read_csv(io.StringIO(r.text), dtype={"sourceID_Gaia_DR3": str}, low_memory=False)
        return df.astype({c: str for c in df.columns if df[c].dtype == object}, errors="ignore")

    return cached("ucs", download)


GAIA_COLS = (
    "source_id, ra, dec, ra_error, dec_error, parallax, parallax_error, pmra, pmdec, "
    "pmra_error, pmdec_error, radial_velocity, radial_velocity_error, phot_g_mean_mag, bp_rp"
)


def gaia_by_id(ids):
    from astroquery.gaia import Gaia

    Gaia.ROW_LIMIT = -1
    ids = sorted({int(i) for i in ids})
    out = []
    for i in range(0, len(ids), 1000):
        chunk = ",".join(map(str, ids[i : i + 1000]))
        q = f"SELECT {GAIA_COLS} FROM gaiadr3.gaia_source WHERE source_id IN ({chunk})"
        out.append(Gaia.launch_job(q).get_results().to_pandas())
    return pd.concat(out, ignore_index=True)


BAND_EDGES = [5, 5.5, 6, 6.5, 7.5, BAND_MAX_PLX]
BAND_COLS = (
    "g.source_id, g.ra, g.dec, g.ra_error, g.dec_error, g.parallax, g.parallax_error, g.pmra, g.pmdec, "
    "g.pmra_error, g.pmdec_error, g.radial_velocity, g.radial_velocity_error, g.phot_g_mean_mag, "
    "g.phot_bp_mean_mag, g.phot_rp_mean_mag, s.fidelity_v2"
)
GAVO_TAP = "https://dc.g-vo.org/tap"


def _gavo_band(lo, hi):
    import pyvo

    q = (f"SELECT {BAND_COLS} FROM gaia.dr3lite AS g JOIN gedr3spur.main AS s ON s.source_id = g.source_id "
         f"WHERE g.parallax >= {lo} AND g.parallax < {hi} AND g.parallax >= 5 * g.parallax_error "
         f"AND s.fidelity_v2 > 0.5")
    # GAVO ignores PHASE=RUN in the creation POST and truncates silently without MAXREC
    job = pyvo.dal.TAPService(GAVO_TAP).submit_job(q, maxrec=16_000_000)
    job.run()
    print(f"[{time.strftime('%H:%M:%S')}]   GAVO band {lo}-{hi} mas: submitted {job.url}", flush=True)
    # GAVO holds a WAIT long-poll past its bound, so pyvo's wait() times out every poll; poll plainly.
    # Jobs can sit QUEUED for hours behind other users'.
    while (phase := job.phase) not in ("COMPLETED", "ERROR", "ABORTED"):
        print(f"[{time.strftime('%H:%M:%S')}]   GAVO band {lo}-{hi} mas: {phase}", flush=True)
        time.sleep(600)
    job.raise_if_error()
    df = job.fetch_result().to_table().to_pandas()
    job.delete()
    print(f"[{time.strftime('%H:%M:%S')}]   GAVO band {lo}-{hi} mas: {len(df)} rows", flush=True)
    return df


def fetch_gaia_band():
    """Raw GAVO rows, 5 <= parallax < BAND_MAX_PLX, one cached bin at a time."""
    bins = zip(BAND_EDGES, BAND_EDGES[1:])
    return pd.concat([cached(f"gaia_band_{lo}_{hi}", lambda lo=lo, hi=hi: _gavo_band(lo, hi)) for lo, hi in bins],
                     ignore_index=True)


def _gaia_async(query):
    from astroquery.gaia import Gaia

    Gaia.login(credentials_file=".gaia-credentials")
    Gaia.ROW_LIMIT = -1
    return Gaia.launch_job_async(query, dump_to_file=False).get_results().to_pandas()


def shell_where():
    r_in, parts = float(R_PC), []
    for r_out, mag in SHELLS:
        lo = "" if np.isinf(r_out) else f"g.parallax >= 1000.0/{r_out} AND "
        parts.append(f"({lo}g.parallax < 1000.0/{r_in} AND "
                     f"g.phot_g_mean_mag + 5*LOG10(1 - {R_PC / 1000}*g.parallax) <= {mag})")
        r_in = r_out
    # the G < 6.5 exemption keeps naked-eye stars whose fidelity is low
    return (f"g.parallax < {MIN_PLX} AND g.parallax_over_error >= 5 AND "
            f"(s.fidelity_v2 > 0.5 OR g.phot_g_mean_mag < 6.5) AND ({' OR '.join(parts)})")


def fetch_gaia_shells():
    q = (f"SELECT {BAND_COLS} FROM gaiadr3.gaia_source AS g "
         f"JOIN external.gaiaedr3_spurious AS s ON s.source_id = g.source_id WHERE {shell_where()}")
    return cached_by_content("gaia_shells", [shell_where()], lambda: _gaia_async(q))


def fetch_hip2_neighbours():
    return cached("hip2_neighbours", lambda: _gaia_async(
        "SELECT original_ext_source_id AS hip, source_id FROM gaiadr3.hipparcos2_best_neighbour"))


# ---- normalizers ---------------------------------------------------------------------------------


def _s(series):
    """'' -> None."""
    return series.astype(object).where(series.notna() & (series.astype(str).str.strip() != ""), None)


def _int(series):
    return pd.array([int(x) if pd.notna(x) and x != "" else None for x in series], dtype="Int64")


def _digits(series, prefix=""):
    def f(x):
        m = re.search(prefix + r"(\d+)", x) if isinstance(x, str) else None
        return int(m.group(1)) if m else None

    return pd.array([f(x) for x in series], dtype="Int64")


def normalize_gcns(raw):
    d = pd.DataFrame({
        "src_row": raw.GaiaEDR3.astype(str),
        "src_name": "Gaia DR3 " + raw.GaiaEDR3.astype(str),
        "own_gaia_id": raw.GaiaEDR3.astype("Int64"),
        "ra": raw.RA_ICRS, "dec": raw.DE_ICRS, "radec_err": np.fmax(raw.e_RA_ICRS, raw.e_DE_ICRS),
        "parallax": raw.Plx, "parallax_error": raw.e_Plx,
        "pmra": raw.pmRA, "pmdec": raw.pmDE, "pmra_error": raw.e_pmRA, "pmdec_error": raw.e_pmDE,
        "rv": raw.RV, "rv_error": raw.e_RV, "rv_ref": _s(raw.r_RV),
        "gmag": raw.Gmag, "bp_rp": raw.BPmag - raw.RPmag, "gcns_wdprob": raw.WDprob,
    })
    return make_contribs("gcns", d)


def normalize_gcns_missing(raw):
    raw = raw[~raw.Type.isin(["G", "MGr"])]
    d = pd.DataFrame({
        "src_row": raw.recno.astype(str), "src_name": raw.Name, "lookup_name": raw.Name,
        "type_hint": raw.Type, "ra": raw.RAICRS, "dec": raw.DEICRS, "parallax": raw.plx,
        "parallax_ref": _s(raw.r_plx), "component": [component_of(n) for n in raw.Name],
    })
    return make_contribs("gcns_missing", d)


def _reyle_hip(r):
    hip = _digits(r.HIP, "HIP ")
    key = pd.DataFrame({
        "hip": hip, "g": r.Gmag, "v": r.Vmag, "seq": r.Seq,
    })
    key = key[key.hip.notna()].assign(gn=lambda k: k.g.isna(), vn=lambda k: k.v.isna())
    best = key.sort_values(["gn", "g", "vn", "v", "seq"]).drop_duplicates("hip")
    keep = set(best.seq)
    return pd.array([h if s in keep else None for h, s in zip(hip, r.Seq)], dtype="Int64")


def normalize_reyle(raw):
    r = raw[raw.ObjType != "Planet"].reset_index(drop=True)
    est = r.Gest.notna()
    d = pd.DataFrame({
        "src_row": r.Seq.astype(str), "src_name": r.ObjName, "name": _s(r.Common),
        "type_hint": r.ObjType, "own_gaia_id": r.GaiaEDR3.astype("Int64"), "hip": _reyle_hip(r),
        "ra": r.RAICRS, "dec": r.DEICRS,
        "parallax": r.plx, "parallax_error": r.e_plx, "parallax_ref": _s(r.r_plx),
        "pmra": r.pmRA, "pmdec": r.pmDE, "pmra_error": r.e_pmRA, "pmdec_error": r.e_pmDE,
        "pm_ref": _s(r.r_pmDE), "rv": r.RV, "rv_error": r.e_RV, "rv_ref": _s(r.r_RV),
        "gmag": r.Gmag.where(~est), "bp_rp": (r.GBPmag - r.GRPmag).where(~est),
        "vmag": r.Vmag, "spt": _s(r.SpType), "spt_ref": _s(r.r_SpType),
        "sys_key": "reyle:" + r.Sys.astype(str),
    })
    return make_contribs("reyle", d)


def _syst_key(s):
    return tuple(int(x) for x in s.split("."))


def _sexagesimal(col, hours):
    def f(s):
        sign = -1 if s.strip().startswith("-") else 1
        a, b, c = (abs(float(x)) for x in s.split())
        return sign * (a + b / 60 + c / 3600) * (15 if hours else 1)

    return col.map(f)


def normalize_kirk(raw, photdist):
    k = raw[raw.Syst != "0"].reset_index(drop=True)
    parents = {p for s in k.Syst if "." in s for p in (s.rsplit(".", 1)[0],)}
    leaf = ~k.Syst.isin(parents)
    gaia = _digits(k.Gaia, "DR3 ")
    hip = _digits(k.HIP, "HIP ")
    gaia = pd.Series(gaia, index=k.index)
    hip = pd.Series(hip, index=k.index)
    # D3: a system row's Gaia ID / HIP goes to its first leaf when none of its leaves carries one
    for i in k.index[~leaf]:
        pre = k.at[i, "Syst"] + "."
        leaves = k.index[leaf & k.Syst.str.startswith(pre)]
        if not len(leaves):
            continue
        first = min(leaves, key=lambda j: _syst_key(k.at[j, "Syst"]))
        for col in (gaia, hip):
            if pd.notna(col[i]) and col[leaves].isna().all():
                col[first] = col[i]
    k = k.assign(_gaia=gaia, _hip=hip)[leaf].reset_index(drop=True)
    name = k.Name.str.lstrip("-")
    ra = k.RAPdeg.fillna(_sexagesimal(k.RAJ2000, True))
    dec = k.DEPdeg.fillna(_sexagesimal(k.DEJ2000, False))
    pd_ = photdist.drop_duplicates("Name").set_index("Name")["Dist"]
    pdist = name.map(pd_).where(~(k.Plx > 0))
    d = pd.DataFrame({
        "src_row": k.Syst, "src_name": name, "name": _s(k.OName),
        "own_gaia_id": k._gaia, "hip": k._hip,
        "ra": ra, "dec": dec, "radec_err": np.fmax(k.e_RAPdeg, k.e_DEPdeg),
        "parallax": k.Plx, "parallax_error": k.e_Plx, "parallax_ref": _s(k.PlxPMRef),
        "photdist": pdist,
        "pmra": k.pmRA, "pmdec": k.pmDE, "pmra_error": k.e_pmRA, "pmdec_error": k.e_pmDE,
        "pm_ref": _s(k.PlxPMRef), "rv": k.GaiaRV, "rv_error": k.e_GaiaRV,
        "gmag": k.Gmag, "bp_rp": k.BPmag - k.RPmag,
        "spt": _s(k.SpTOpt).fillna(_s(k.SpTNIR)),
        "spt_ref": _s(k.r_SpTOpt).where(_s(k.SpTOpt).notna(), _s(k.r_SpTNIR)),
        "sys_key": "kirk:" + k.Syst.str.split(".").str[0],
    })
    return make_contribs("kirk", d)


def normalize_ucs(raw):
    u = raw.reset_index(drop=True)
    p = u.astrom_Gaia == "P"
    gid = _int(u.sourceID_Gaia_DR3.fillna(""))
    gid = pd.Series(gid, index=u.index)
    alt = u.has_higher_mass_companion.fillna("N")
    names = [
        [x.strip() for x in a.split(" / ")] if a != "N" and "?" not in a else None for a in alt
    ]
    phot = ~p
    d = pd.DataFrame({
        "src_row": u.index.astype(str), "src_name": u.name, "lookup_name": u.name_simbadable,
        "name": u.name, "component": [component_of(n) for n in u.name],
        "own_gaia_id": gid.where(~p), "primary_gaia_id": gid.where(p),
        "ra": u.ra_j2000_formula, "dec": u.dec_j2000_formula,
        "parallax": u.plx_formula, "parallax_error": u.plxerr_formula, "parallax_ref": _s(u.ref_plx_formula),
        "pmra": u.pmra_formula, "pmdec": u.pmdec_formula,
        "pmra_error": u.pmraerr_formula, "pmdec_error": u.pmdecerr_formula, "pm_ref": _s(u.ref_pm_formula),
        "rv": u.rv_formula, "rv_error": u.rverr_formula, "rv_ref": _s(u.ref_rv_formula),
        "gmag": u.G_Gaia.where(phot), "bp_rp": (u.BP_Gaia - u.RP_Gaia).where(phot),
        "spt": _s(u.spt_opt).fillna(_s(u.spt_ir)),
        "spt_ref": _s(u.ref_spt_opt).where(_s(u.spt_opt).notna(), _s(u.ref_spt_ir)),
        "planet_flag": u.exoplanet.isin(["Y", "Y?"]),
        "primary_names": pd.Series(names, dtype=object),
    })
    return make_contribs("ucs", d)


def normalize_hip2007(raw):
    h = raw.reset_index(drop=True)
    d = pd.DataFrame({
        "src_row": h.HIP.astype(str), "src_name": "HIP " + h.HIP.astype(str),
        "lookup_name": "HIP " + h.HIP.astype(str), "hip": h.HIP.astype("Int64"),
        "ra": h.RArad, "dec": h.DErad, "radec_err": np.fmax(h.e_RArad, h.e_DErad),
        "parallax": h.Plx, "parallax_error": h.e_Plx,
        "pmra": h.pmRA, "pmdec": h.pmDE, "pmra_error": h.e_pmRA, "pmdec_error": h.e_pmDE,
    })
    return make_contribs("hip2007", d)


def normalize_gaia_dr3(raw):
    d = pd.DataFrame({
        "src_row": raw.source_id.astype(str), "src_name": "Gaia DR3 " + raw.source_id.astype(str),
        "own_gaia_id": raw.source_id.astype("Int64"),
        "ra": raw.ra, "dec": raw.dec, "radec_err": np.fmax(raw.ra_error, raw.dec_error),
        "parallax": raw.parallax, "parallax_error": raw.parallax_error,
        "pmra": raw.pmra, "pmdec": raw.pmdec, "pmra_error": raw.pmra_error, "pmdec_error": raw.pmdec_error,
        "rv": raw.radial_velocity, "rv_error": raw.radial_velocity_error,
        "gmag": raw.phot_g_mean_mag, "bp_rp": raw.bp_rp,
    })
    return make_contribs("gaia_dr3", d)
