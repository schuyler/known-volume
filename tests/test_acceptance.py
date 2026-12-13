"""Acceptance tests over the built files; skipped when the build has not run."""
from pathlib import Path

import duckdb
import pandas as pd
import pytest

import merge
import sources

ROOT = Path(__file__).resolve().parent.parent
FILES = [ROOT / "db" / f"known_volume_200pc{s}.parquet" for s in ("", "_members", "_exceptions")]
pytestmark = pytest.mark.skipif(not all(f.exists() for f in FILES), reason="build not run")


@pytest.fixture(scope="module")
def obj():
    return pd.read_parquet(FILES[0])


@pytest.fixture(scope="module")
def mem():
    return pd.read_parquet(FILES[1])


@pytest.fixture(scope="module")
def exc():
    return pd.read_parquet(FILES[2])


def raw(key):
    return pd.read_parquet(ROOT / "data" / "raw" / f"{key}.parquet")


def test_r1_loads_in_pandas_and_duckdb(obj):
    n = duckdb.sql(f"select count(*) from read_parquet('{FILES[0]}')").fetchall()[0][0]
    assert n == len(obj)


def test_r21_duckdb_database(obj, mem, exc):
    with duckdb.connect(str(ROOT / "db" / "known_volume_200pc.duckdb"), read_only=True) as con:
        for table, df in (("objects", obj), ("members", mem), ("exceptions", exc)):
            got = con.execute(f"select * from {table}").df()
            assert list(got.columns) == list(df.columns) and len(got) == len(df)


def test_r2_position_distance_type(obj):
    assert obj[["ra", "dec", "distance_pc"]].notna().all().all()
    assert obj.type.isin(["star", "brown_dwarf", "white_dwarf", "planet"]).all()


def test_r4_values_have_sources(obj):
    for val, src in merge.SRC_COLS.items():
        bad = obj[obj[val].notna() & obj[src].isna()]
        assert bad.empty, (val, bad.object_id.head().tolist())


def test_r5_gcns_objects_present(obj, mem):
    g = mem[mem.src == "gcns"]
    assert len(g) == len(raw("gcns")) and g.src_row.is_unique
    assert g.drop_reason.isna().all() and g.object_id.isin(set(obj.object_id)).all()


def test_r6_reyle_rows_distinct(obj, mem):
    r = mem[mem.src == "reyle"]
    assert len(r) == 477 and r.object_id.nunique() == 477 and set(r.object_id) <= set(obj.object_id)


def test_r6_hipparcos_census_zone(obj, mem):
    census = obj[obj.object_id.str.startswith(("reyle:", "kirk:"))]
    gcns_objs = obj[obj.object_id.isin(mem[mem.src == "gcns"].object_id)]
    held = set(census.hip.dropna()) | set(gcns_objs.hip.dropna())
    dz = mem[(mem.src == "hip2007") & (mem.drop_reason == "census_zone")]
    assert not {int(x) for x in dz.src_row} & {int(x) for x in held}


def test_r6_hipparcos_beyond_200pc(obj, mem):
    # inner hip2007 rows all have Plx >= MIN_PLX, so a beyond_200pc drop needs another source's parallax;
    # the Gaia-keyed ones return as shell rows on their Gaia values
    b = set(mem.loc[(mem.src == "hip2007") & (mem.drop_reason == "beyond_200pc"), "object_id"])
    others = set(mem.loc[mem.object_id.isin(b) & (mem.src != "hip2007"), "object_id"])
    assert b and b <= others and not b & set(obj.object_id[~obj.outer_shell])


def test_r6_ucs_census_zone(obj, mem):
    u = sources.normalize_ucs(raw("ucs")).set_index("src_row")
    dz = mem[(mem.src == "ucs") & (mem.drop_reason == "census_zone")]
    ids = set(u.loc[dz.src_row, "own_gaia_id"].dropna().astype(int))
    census = set(obj[obj.object_id.str.startswith(("reyle:", "kirk:"))].gaia_dr3_id.dropna().astype(int))
    assert not ids & census


def test_r7_planet_hosts(obj, exc, mem):
    p = obj[obj.type == "planet"]
    assert p.host_id.dropna().isin(set(obj.object_id)).all()
    n = mem[mem.src == "nasa"]
    assert set(n.src_row) == set(raw("nasa").pl_name)
    kept = n[n.object_id.notna()]
    assert kept.object_id.isin(set(p.object_id)).all()
    hostless = set(p.loc[p.host_id.isna(), "object_id"]) & set(kept.object_id)
    missing = set(n.loc[n.object_id.isna(), "src_row"]) | set(kept.loc[kept.object_id.isin(hostless), "src_row"])
    assert missing <= set(exc[exc.category == "host_not_found"].src_row)


def test_r8_unique_identifiers_and_sources(obj, mem):
    for col in ("gaia_dr3_id", "hip", "gj"):
        v = obj[col].dropna()
        assert not v.duplicated().any(), col
    live = mem[mem.object_id.notna() & mem.drop_reason.isna() & ~mem.src.isin(["nasa"])]
    d = live[live.duplicated(["src", "object_id"], keep=False)]
    assert d.empty, d.head(10).to_string()


def test_r11_system_ids(obj):
    assert obj.system_id.notna().all() and obj.system_id.isin(set(obj.object_id)).all()


def test_r12_free_floating_planets(obj, mem):
    u = sources.normalize_ucs(raw("ucs"))
    u = u[u.planet_flag & (u.parallax >= merge.MIN_PLX)]
    m = mem[(mem.src == "ucs") & mem.src_row.isin(u.src_row)]
    ok = m.object_id.notna() & m.drop_reason.isna() | m.drop_reason.isin(["census_zone", "nasa_planet"])
    assert ok.all(), m[~ok].head().to_string()


def test_r13_resolved_links_share_system(obj, mem, exc):
    u = sources.normalize_ucs(raw("ucs"))
    u = u[u.primary_gaia_id.notna()]
    host = obj.dropna(subset=["gaia_dr3_id"]).drop_duplicates("gaia_dr3_id").set_index("gaia_dr3_id").object_id
    own = mem[mem.src == "ucs"].set_index("src_row").object_id
    sysid = obj.set_index("object_id").system_id
    for r in u.itertuples():
        a, h = own.get(r.src_row), host.get(int(r.primary_gaia_id))
        if a in sysid.index and h is not None and a != h:
            assert sysid[a] == sysid[h], r.src_name
    linked = mem[(mem.src == "ucs") & mem.object_id.isin(sysid.index)].merge(
        sources.normalize_ucs(raw("ucs"))[["src_row", "primary_gaia_id", "primary_names"]], on="src_row")
    linked = linked[linked.primary_gaia_id.notna() | linked.primary_names.notna()]
    unresolved = set(exc.loc[exc.category == "primary_link_unresolved", "src_row"])
    size = sysid.value_counts()
    for r in linked.itertuples():
        assert r.src_row in unresolved or size[sysid[r.object_id]] > 1, r.src_name


def test_r15_motion(obj, mem):
    contribs = pd.concat([
        sources.normalize_gcns(raw("gcns")),
        sources.normalize_gcns_missing(raw("gcns_missing")),
        sources.normalize_reyle(raw("reyle")),
        sources.normalize_kirk(raw("kirk"), raw("kirk_photdist")),
        sources.normalize_ucs(raw("ucs")),
        sources.normalize_hip2007(raw("hip2007").query("Plx >= @merge.MIN_PLX")),
    ])
    live = mem[mem.object_id.notna() & mem.drop_reason.isna()]
    m = live[["src", "src_row", "object_id"]].merge(contribs, on=["src", "src_row"])
    o = obj.set_index("object_id")
    for val, cols, src in (("pmra", ["pmra", "pmdec"], "pm_src"), ("rv", ["rv"], "rv_src")):
        want = sorted(set(m.loc[m[cols].notna().all(axis=1), "object_id"]) & set(o.index))
        assert o.loc[want, val].notna().all() and o.loc[want, src].notna().all(), val


def test_r16_orbits(obj):
    p = obj[obj.orb_period_d.notna() | obj.orb_a_au.notna()]
    for e in merge.ELEMENTS:
        assert p[f"orb_{e}"].notna().all() and p[f"orb_{e}_src"].notna().all(), e


def test_r17_sun(obj):
    s = obj[obj.object_id == "sun"]
    assert len(s) == 1 and s.distance_pc.iloc[0] == 0


def test_r18_photometric_distance(obj, mem):
    k = sources.normalize_kirk(raw("kirk"), raw("kirk_photdist"))
    k = k[k.photdist.notna()]
    ids = mem[mem.src == "kirk"].set_index("src_row").object_id
    o = obj.set_index("object_id")
    for r in k.itertuples():
        row = o.loc[ids[r.src_row]]
        assert row.distance_src == "kirk_photdist" and row.distance_pc == r.photdist


def test_r20_exceptions_cover_fallbacks(mem, exc):
    keyed = mem[mem.object_id.fillna("").str.startswith(("gcns_missing:", "ucs:", "hip2007:"))]
    covered = set(zip(exc.src, exc.src_row))
    missing = [(s, r) for s, r in zip(keyed.src, keyed.src_row) if (s, r) not in covered]
    assert not missing, missing[:10]


def test_r1c_outer_shell_flag(obj):
    assert obj.outer_shell.dtype == bool
    assert (obj.outer_shell == (obj.distance_pc > merge.R_PC)).all()


def test_r1c_shell_rule(obj, mem):
    shell = obj[obj.outer_shell]
    g = shell[shell.object_id.str.startswith("gaia:")]
    assert merge.in_shells(g.parallax, g.gmag - 1e-9).all()  # G_eff is computed server-side
    assert shell.object_id.isin(set(mem.object_id[mem.drop_reason.isna()])).all()


def test_r1c_naked_eye(obj):
    o = obj.set_index("object_id")
    for name in ("Rigel", "Deneb"):
        r = obj[obj.name == name]
        assert len(r) == 1 and r.outer_shell.iloc[0] and r.parallax_src.iloc[0] == "hip2007", name
    for key in ("simbad:* alf UMi", "simbad:* alf Ori", "simbad:* alf Sco", "simbad:* alf Car"):
        assert not o.loc[key, "outer_shell"], key


def test_r1c_simbad_names(obj):
    recs = pd.read_parquet(max((ROOT / "data" / "raw").glob("simbad_shell_*.parquet"), key=lambda f: f.stat().st_mtime))
    recs["want"] = recs.common_name.fillna(recs.main_id)
    by_name = recs.drop_duplicates("name").set_index("name").want
    by_main = recs.drop_duplicates("main_id").set_index("main_id").want
    shell = obj[obj.outer_shell]
    gaia = shell.object_id.str.startswith("gaia:")
    want = pd.concat([("Gaia DR3 " + shell.object_id[gaia].str[5:]).map(by_name),
                      shell.object_id[~gaia].str[7:].map(by_main)])
    want = want[want.notna()]
    assert len(want) and (shell.name[want.index] == want).all()


def test_r1c_no_inner_duplicates(obj):
    inner, shell = obj[~obj.outer_shell], obj[obj.outer_shell]
    assert not set(shell.gaia_dr3_id.dropna()) & set(inner.gaia_dr3_id.dropna())
    assert not set(shell.hip.dropna()) & set(inner.hip.dropna())
