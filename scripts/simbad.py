"""SIMBAD access: bulk TAP records by Gaia DR3 ident, name resolution via sim-script, h_link children."""
import io
import re
import time

import pandas as pd
import requests

TAP = "https://simbad.cfa.harvard.edu/simbad/sim-tap/sync"
SCRIPT = "https://simbad.cfa.harvard.edu/simbad/sim-script"

RECORD_COLS = [
    "main_id", "oid", "otype", "sp_type", "gaia_dr3_id", "hip", "gj", "common_name", "vmag",
    "pmra", "pmdec", "pmra_error", "pmdec_error", "rv", "rv_error", "pm_ref", "rv_ref",
]

SELECT = (
    "SELECT b.oid, b.main_id, b.otype, b.sp_type, b.pmra, b.pmdec, b.pm_err_maj, b.pm_bibcode, "
    "b.rvz_radvel, b.rvz_err, b.rvz_bibcode, f.V, ids.ids "
    "FROM basic b JOIN ids ON ids.oidref = b.oid LEFT JOIN allfluxes f ON f.oidref = b.oid "
)


def _post(url, data, timeout, attempts=5):
    """POST with pauses-and-retries: SIMBAD intermittently resets connections, times out, cuts
    responses short, or answers 502/503/504."""
    for i in range(attempts):
        try:
            r = requests.post(url, data=data, timeout=timeout)
            r.raise_for_status()
            return r
        except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError,
                requests.HTTPError) as e:
            retryable = not isinstance(e, requests.HTTPError) or e.response.status_code in (502, 503, 504)
            if not retryable or i == attempts - 1:
                raise
            time.sleep(30 * (i + 1))


def _tap(query):
    r = _post(TAP, {"request": "doQuery", "lang": "adql", "format": "csv", "query": query}, (30, 600))
    return pd.read_csv(io.StringIO(r.text), low_memory=False)


def _first(pattern, ids):
    m = re.search(pattern, ids)
    return m.group(1) if m else None


def _to_records(df):
    out = pd.DataFrame(index=df.index)
    ids = df["ids"].fillna("").map(lambda s: "|" + s + "|")
    gaia = ids.map(lambda s: re.findall(r"\|Gaia DR3 (\d+)\|", s))
    hip = ids.map(lambda s: _first(r"\|HIP (\d+)\|", s))
    gj = ids.map(lambda s: _first(r"\|((?:GJ|Gl|NN) [^|]+)\|", s))
    out["main_id"] = df["main_id"]
    out["oid"] = df["oid"].astype("int64")
    out["otype"] = df["otype"]
    out["sp_type"] = df["sp_type"]
    out["gaia_dr3_id"] = pd.array([int(g[0]) if len(g) == 1 else None for g in gaia], dtype="Int64")
    out["two_gaia"] = gaia.map(len) > 1
    out["hip"] = pd.array([int(h) if pd.notna(h) else None for h in hip], dtype="Int64")
    out["gj"] = gj
    out["common_name"] = ids.map(lambda s: _first(r"\|NAME ([^|]+)\|", s))
    out["vmag"] = df["V"]
    out["pmra"], out["pmdec"] = df["pmra"], df["pmdec"]
    out["pmra_error"] = out["pmdec_error"] = df["pm_err_maj"]
    out["rv"], out["rv_error"] = df["rvz_radvel"], df["rvz_err"]
    out["pm_ref"], out["rv_ref"] = df["pm_bibcode"], df["rvz_bibcode"]
    return out


def records_by_oid(oids):
    oids = sorted({int(o) for o in oids})
    parts = []
    for i in range(0, len(oids), 2000):
        chunk = ",".join(map(str, oids[i : i + 2000]))
        parts.append(_to_records(_tap(SELECT + f"WHERE b.oid IN ({chunk})")))
    return pd.concat(parts, ignore_index=True)


def gaia_records():
    # parallax bands small enough for the server to return each in one response
    edges = [5 + i / 4 for i in range(10)] + [7.5, 8, 9, 10, 11, 12, 14, 18, 30, 1e6]
    parts = [
        _to_records(_tap(SELECT + "JOIN ident i ON i.oidref = b.oid WHERE i.id LIKE 'Gaia DR3 %' "
                         f"AND b.plx_value >= {lo} AND b.plx_value < {hi}"))
        for lo, hi in zip(edges, edges[1:])
    ]
    df = pd.concat(parts, ignore_index=True)
    df = df[~df["two_gaia"]].drop(columns="two_gaia")
    return df[RECORD_COLS].drop_duplicates("gaia_dr3_id")


def records_by_ident(names):
    """name -> SIMBAD record for each identifier ("Gaia DR3 n", "HIP n") SIMBAD holds."""
    names = sorted(set(names))
    parts = []
    for i in range(0, len(names), 1000):
        in_list = ",".join(f"'{n}'" for n in names[i : i + 1000])
        df = _tap(SELECT.replace("SELECT ", "SELECT i.id AS name, ", 1)
                  + f"JOIN ident i ON i.oidref = b.oid WHERE i.id IN ({in_list})")
        parts.append(_to_records(df).assign(name=df["name"]))
        if i // 1000 % 100 == 0:
            print(f"  records for {min(i + 1000, len(names))}/{len(names)} names", flush=True)
    recs = pd.concat(parts, ignore_index=True)
    return recs[["name"] + RECORD_COLS]


def resolve_names(names):
    """name -> SIMBAD record for each name sim-script resolves; unresolved names are absent."""
    names = sorted({n for n in names if n})
    rows = []
    size = 100  # larger scripts hit the gateway's ~60 s timeout (504)
    for i in range(0, len(names), size):
        chunk = names[i : i + size]
        lines = ["output console=off script=off"]
        for n in chunk:
            tag = n.replace('"', "").replace("|", "/")
            lines.append(f'format object "@@{tag}@@|%OID"')
            lines.append(f"query id {n}")
        r = _post(SCRIPT, {"script": "\n".join(lines)}, (30, 120))
        if i // size % 20 == 0:
            print(f"  resolved {i + len(chunk)}/{len(names)} names", flush=True)
        for line in r.text.splitlines():
            m = re.match(r"@@(.*)@@\|@(\d+)$", line)
            if m:
                rows.append((m.group(1), int(m.group(2))))
    tag_to_name = {n.replace('"', "").replace("|", "/"): n for n in names}
    hits = pd.DataFrame(rows, columns=["tag", "oid"])
    hits["name"] = hits["tag"].map(tag_to_name)
    recs = records_by_oid(hits["oid"]).drop(columns="two_gaia")
    return hits[["name", "oid"]].merge(recs, on="oid")[["name"] + RECORD_COLS]


def children(oids):
    oids = sorted({int(o) for o in oids})
    parts = []
    for i in range(0, len(oids), 2000):
        chunk = ",".join(map(str, oids[i : i + 2000]))
        parts.append(
            _tap(
                "SELECT h.parent, h.child, b.otype AS child_otype FROM h_link h "
                f"JOIN basic b ON b.oid = h.child WHERE h.parent IN ({chunk})"
            )
        )
    return pd.concat(parts, ignore_index=True)
