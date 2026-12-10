import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

import export_viewer as ev

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "db" / "known_volume_100pc.parquet"


def row(object_id, name, type_="star", ra=10.0, dec=20.0, dist=5.0, gmag=8.0, bp_rp=1.0, spt="K2", host_id=None,
        vmag=np.nan, system_id=None, parallax_error=0.1, orb_a_au=np.nan, simbad_main_id=None, gj=None,
        hip=pd.NA):
    return dict(object_id=object_id, name=name, type=type_, ra=ra, dec=dec, distance_pc=dist,
                gmag=gmag, bp_rp=bp_rp, spt=spt, host_id=host_id, vmag=vmag,
                system_id=system_id or object_id, parallax_error=parallax_error, orb_a_au=orb_a_au,
                simbad_main_id=simbad_main_id, gj=gj, hip=hip)


@pytest.fixture
def frame(tmp_path):
    df = pd.DataFrame([
        row("sun", "Sun", ra=0.0, dec=0.0, dist=0.0, gmag=np.nan, bp_rp=np.nan, spt="G2V"),
        row("a", "Alpha", dist=4.0, spt=None),
        row("b", "Beta", "white_dwarf", ra=100.0, dec=-30.0, dist=50.0, gmag=12.0, bp_rp=-0.1),
        row("far", "Far", dist=100.5),
        row("a1", "Alpha b", "planet", dist=4.0, host_id="a", orb_a_au=1.5),
        row("a2", "Alpha c", "planet", dist=4.0, host_id="a"),
    ])
    path = tmp_path / "objects.parquet"
    df.to_parquet(path)
    return path


def decode(out_dir):
    meta = json.loads((out_dir / "meta.json").read_text())
    n = meta["count"]
    buf = (out_dir / "points.bin").read_bytes()
    assert len(buf) == 21 * n
    mbuf = (out_dir / "meta.bin").read_bytes()
    assert len(mbuf) == 7 * n
    gbuf = (out_dir / "gaia.bin").read_bytes()
    assert len(gbuf) == 8 * n
    return meta, dict(
        pos=np.frombuffer(buf, "<f4", 3 * n).reshape(n, 3),
        bp_rp=np.frombuffer(buf, "<f4", n, 12 * n),
        abs_g=np.frombuffer(buf, "<f4", n, 16 * n),
        type=np.frombuffer(buf, np.uint8, n, 20 * n),
        primary=np.frombuffer(mbuf, "<i4", n).tolist(),
        spt=[meta["spt_table"][c] for c in np.frombuffer(mbuf, "<u2", n, 4 * n)],
        tag=[meta["tag_table"][c] for c in np.frombuffer(mbuf, np.uint8, n, 6 * n)],
        gaia=np.frombuffer(gbuf, "<u8", n).tolist(),
    )


def test_galactic_xyz_axes():
    xyz = ev.galactic_xyz([266.405, 192.860, 0.0], [-28.936, 27.128, 0.0], [10.0, 10.0, 0.0])
    np.testing.assert_allclose(xyz[0], [10, 0, 0], atol=0.01)
    np.testing.assert_allclose(xyz[1], [0, 0, 10], atol=0.01)
    np.testing.assert_array_equal(xyz[2], [0, 0, 0])


def test_roundtrip(frame, tmp_path):
    df, planets, orbits, _ = ev.load_objects(frame)
    assert df.name.tolist() == ["Sun", "Alpha", "Beta"]
    assert planets == {1: ["Alpha b", "Alpha c"]}
    assert orbits == {1: [1.5]}
    out = tmp_path / "out"
    ev.write_viewer_data(df, planets, orbits, {1: ["A b"]}, out)
    meta, d = decode(out)
    assert meta["count"] == 3 and meta["name"] == ["Sol", "Alpha", "Beta"]
    assert d["spt"] == ["Yellow dwarf (G2)", None, "Orange dwarf (K2)"]  # Sol's comes from SUN_SPT
    assert meta["orbits"] == {"1": [1.5]}
    assert meta["alt"] == {"1": ["A b"]}
    assert meta["planets"] == {"1": ["Alpha b", "Alpha c"]}
    np.testing.assert_allclose(d["pos"], ev.galactic_xyz(df.ra, df.dec, df.distance_pc))
    assert d["type"].tolist() == [0, 0, 2]
    np.testing.assert_allclose(d["bp_rp"][1:], [1.0, -0.1])
    np.testing.assert_allclose(d["abs_g"][1:], [8 - 5 * np.log10(4) + 5, 12 - 5 * np.log10(50) + 5], rtol=1e-6)


@pytest.mark.parametrize("spt, abs_g, expected", [
    ("M3.5V", 10.0, "Red dwarf (M3)"),
    ("DA1.2", np.nan, "White dwarf (DA)"),
    ("D+", np.nan, "White dwarf (D)"),
    ("K0III", 5.0, "Orange giant (K0)"),
    ("A0V", 1.0, "White main-sequence star (A0)"),
    ("B5V", -1.0, "Blue dwarf (B5)"),
    ("sdM1", 9.0, "Red subdwarf (M1)"),
    ("L3", 14.0, "Brown dwarf (L3)"),
    ("G5", 0.8, "Yellow giant (G5)"),
    ("G5", 5.0, "Yellow dwarf (G5)"),
    ("M", 8.2, "Red dwarf (M)"),
    ("F5", 0.8, "Yellow-white dwarf (F5)"),
    ("M8.2 INT-G", 12.0, "Red dwarf (M8)"),
    ("???", 5.0, "???"),
    (None, 5.0, None),
])
def test_readable_spt(spt, abs_g, expected):
    assert ev.readable_spt(spt, abs_g) == expected


def test_sun_record(frame, tmp_path):
    df, planets, orbits, _ = ev.load_objects(frame)
    ev.write_viewer_data(df, planets, orbits, {}, tmp_path)
    _, d = decode(tmp_path)
    assert d["abs_g"][0] == np.float32(4.67) and d["bp_rp"][0] == np.float32(0.82)
    assert d["pos"][0].tolist() == [0, 0, 0]


def test_display_name():
    assert ev.display_name("* tet Oct") == "θ Octantis"
    assert ev.display_name("* kap01 Scl B") == "κ¹ Sculptoris B"
    assert ev.display_name("* pi. Tuc") == "π Tucanae"
    assert ev.display_name("nu Oct B") == "ν Octantis B"
    assert ev.display_name("* sig02 UMa B") == "σ² Ursae Majoris B"
    assert ev.display_name("*  85 Peg") == "85 Pegasi"
    assert ev.display_name("** KPP 4401B") == "KPP 4401B"
    assert ev.display_name("*  71 Tau") == "71 Tauri"
    assert ev.display_name("V* BU Psc") == "BU Piscium"
    assert ev.display_name("V* R Dor") == "R Doradus"
    assert ev.display_name("Proxima Cen") == "Proxima Centauri"
    assert ev.display_name("Proxima Cen b") == "Proxima Centauri b"
    assert ev.display_name("alpha Tri B") == "α Trianguli B"
    assert ev.display_name("* q01 Eri") == "q¹ Eridani"
    assert ev.display_name("chi Cap E") == "χ Capricorni E"
    assert ev.display_name("[BFO2002] UMi 70502") == "[BFO2002] UMi 70502"
    assert ev.display_name("lambda Ori X-1") == "λ Ori X-1"
    assert ev.display_name("Speedy Mic") == "Speedy Mic"
    assert ev.display_name("Sun") == "Sol"


@pytest.mark.parametrize("name, expected", [
    ("WISE J085510.83-071442.5", "WISE J0855-0714"),
    ("WISEA J000131.93-084126.9", "WISE J0001-0841"),
    ("WISEPC J140518.40+553421.4", "WISE J1405+5534"),
    ("WISEPA J061135.13-041024.0", "WISE J0611-0410"),
    ("WISEP J060738.65+242953.4", "WISE J0607+2429"),
    ("WISEU J050305.68-564834.0", "WISE J0503-5648"),
    ("2MASSW J0015447+351603", "2MASS J0015+3516"),
    ("2MASSI J0003422-282241", "2MASS J0003-2822"),
    ("DENIS-P J003006.2-373948", "DENIS J0030-3739"),
    ("SDSSp J005406.55-003101.8", "SDSS J0054-0031"),
    ("CWISEP J040235.55-265145.4", "CWISE J0402-2651"),
    ("CWISER J021550.96+674017.2", "CWISE J0215+6740"),
    ("PSO J000.2794+16.6237", "PSO J000.2+16"),
    ("PSO J243.9421+67.2075", "PSO J243.9+67"),
    ("WISE J085510.83-071442.5 B", "WISE J0855-0714 B"),
    ("[SLS2012] PYC J00025+3422N", "[SLS2012] PYC J0002+3422N"),
    ("LSPM J0000+7924", "LSPM J0000+7924"),
    ("2MASP J0345432+254023", "2MASS J0345+2540"),
    ("WISENF J193656.08+040801.2", "WISE J1936+0408"),
    ("ATO J123.4567+12.3456", None),
])
def test_short_designation(name, expected):
    assert ev.short_designation(name) == expected


def test_alternate_names():
    df = pd.DataFrame([
        row("sun", "Sun"),
        row("a", "WISE J085510.83-071442.5", simbad_main_id="NAME  Fancy  Star", gj="GJ 570 D", hip=2),
        row("b", "Beta", simbad_main_id="* kap01 Scl"),
        row("g", "Gaia DR3 1", simbad_main_id="Gaia DR3 1"),
        row("none", "Lonely"),
    ])
    planets = pd.DataFrame([
        row("p", "LP  261-75 B", "planet", host_id="b", simbad_main_id="LP 261-75 b"),
        row("q", "WISEA J010203.04+112233.4 b", "planet", host_id="b"),
        row("r", "Far b", "planet", host_id="elsewhere", simbad_main_id="Nowhere"),
    ])
    members = pd.DataFrame([
        ("x", 0, "WISEA J085510.74-071442.5", "a", None),
        ("y", 1, "Gaia DR3 5", "a", None),
        ("y", 2, "Gaia DR2 6", "a", None),
        ("z", 3, "Dropped dup", "b", "duplicate"),
        ("x", 6, "2MASS J01234567+1234567", "b", None),
        ("z", 4, "Sun", "sun", None),
        ("z", 5, "Orphan", "elsewhere", None),
        ("x", 7, "HD 44627B", "p", None),
        ("x", 8, "Gaia DR3 7", "p", None),
        ("x", 9, "lp 261-75  b", "p", None),
    ], columns=["src", "src_row", "src_name", "object_id", "drop_reason"])
    assert ev.alternate_names(df, planets, members) == {
        1: ["Fancy Star", "GJ 570 D", "HIP 2", "WISE J0855-0714", "WISEA J085510.74-071442.5"],
        2: ["2MASS J0123+1234", "2MASS J01234567+1234567", "Dropped dup", "HD 44627B", "WISE J0102+1122 b",
            "κ¹ Sculptoris"],
    }


def test_catalogue_tag():
    assert ev.catalogue_tag("V* R Dor") == "Variable"
    assert ev.catalogue_tag("** KPP 4401B") == "Binary"
    assert ev.catalogue_tag("* tet Oct") is None


def test_names_and_tags(tmp_path):
    path = tmp_path / "objects.parquet"
    pd.DataFrame([
        row("g", "Gaia DR3 4472832130942575872"),
        row("g2", "Gaia DR2 5853498713160606720"),
        row("v", "V* R Dor"),
        row("b", "** KPP 4401B"),
    ]).to_parquet(path)
    df, planets, orbits, _ = ev.load_objects(path)
    ev.write_viewer_data(df, planets, orbits, {}, tmp_path)
    meta, d = decode(tmp_path)
    assert meta["name"] == [None, "Gaia DR2 5853498713160606720", "R Doradus", "KPP 4401B"]
    assert d["gaia"] == [4472832130942575872, 0, 0, 0]
    assert d["tag"] == [None, None, "Variable", "Binary"]


def test_system_distance():
    df = pd.DataFrame([
        row("a", "A", dist=10.0, system_id="s", parallax_error=0.5),
        row("b", "B", dist=11.0, system_id="s", parallax_error=0.02),
        row("c", "C", dist=12.0, system_id="s", parallax_error=np.nan),
        row("d", "D", dist=20.0),
    ])
    assert ev.system_distance(df).tolist() == [11.0, 11.0, 11.0, 20.0]


def test_system_primary(tmp_path):
    path = tmp_path / "objects.parquet"
    pd.DataFrame([
        row("x", "NoMag", system_id="s", gmag=np.nan),  # first, so a NaN-blind argmin would pick it
        row("y", "Faint", system_id="s", gmag=9.0, ra=10.001),
        row("z", "Bright", system_id="s", gmag=7.0, ra=10.002),
        row("p", "P", system_id="t", gmag=np.nan),
        row("q", "Q", system_id="t", gmag=np.nan, ra=10.003),
        row("solo", "Solo"),
    ]).to_parquet(path)
    df, planets, orbits, _ = ev.load_objects(path)
    assert ev.system_primary(df, ev.abs_g(df.gmag, df.distance_pc)) == {0: 2, 1: 2}
    ev.write_viewer_data(df, planets, orbits, {}, tmp_path)
    _, d = decode(tmp_path)
    assert d["primary"] == [2, 2, -1, -1, -1, -1]


def test_photometry_fallbacks(tmp_path):
    path = tmp_path / "objects.parquet"
    pd.DataFrame([
        row("v", "Bright", dist=10.0, gmag=np.nan, vmag=1.5, bp_rp=0.0),
        row("a", "Atype", bp_rp=np.nan, spt="A1V"),
        row("w", "Dwarf", "white_dwarf", bp_rp=np.nan, spt="DA2"),
        row("n", "Nothing", gmag=np.nan, bp_rp=np.nan, spt=None),
    ]).to_parquet(path)
    df, planets, orbits, _ = ev.load_objects(path)
    ev.write_viewer_data(df, planets, orbits, {}, tmp_path)
    _, d = decode(tmp_path)
    np.testing.assert_allclose(d["abs_g"][0], 1.5, rtol=1e-6)
    np.testing.assert_allclose(d["bp_rp"][:3], [0.0, 0.15, 0.0], rtol=1e-6)
    assert np.isnan(d["bp_rp"][3]) and np.isnan(d["abs_g"][3])


DUCKDB = ROOT / "db" / "known_volume_100pc.duckdb"


@pytest.mark.skipif(not (DB.exists() and DUCKDB.exists()), reason="build not run")
def test_r1_count_matches_duckdb():
    with duckdb.connect(str(DUCKDB), read_only=True) as con:
        n = con.execute("select count(*) from objects where type != 'planet' and distance_pc <= 100").fetchone()[0]
    df, *_ = ev.load_objects(DB)
    assert len(df) == n
