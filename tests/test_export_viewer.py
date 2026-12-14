import json
import re
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

import export_viewer as ev

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "db" / "known_volume_200pc.parquet"


def row(object_id, name, type_="star", ra=10.0, dec=20.0, dist=5.0, gmag=8.0, bp_rp=1.0, spt="K2", host_id=None,
        vmag=np.nan, system_id=None, parallax_error=0.1, orb_a_au=np.nan, simbad_main_id=None, gj=None,
        hip=pd.NA, outer_shell=False):
    return dict(object_id=object_id, name=name, type=type_, ra=ra, dec=dec, distance_pc=dist,
                gmag=gmag, bp_rp=bp_rp, spt=spt, host_id=host_id, vmag=vmag,
                system_id=system_id or object_id, parallax_error=parallax_error, orb_a_au=orb_a_au,
                simbad_main_id=simbad_main_id, gj=gj, hip=hip, outer_shell=outer_shell)


@pytest.fixture
def frame(tmp_path):
    df = pd.DataFrame([
        row("sun", "Sun", ra=0.0, dec=0.0, dist=0.0, gmag=np.nan, bp_rp=np.nan, spt="G2V"),
        row("a", "Alpha", dist=4.0, spt=None),
        row("b", "Beta", "white_dwarf", ra=100.0, dec=-30.0, dist=50.0, gmag=12.0, bp_rp=-0.1),
        row("far", "Far", dist=200.5, outer_shell=True),
        row("a1", "Alpha b", "planet", dist=4.0, host_id="a", orb_a_au=1.5),
        row("a2", "Alpha c", "planet", dist=4.0, host_id="a"),
    ])
    path = tmp_path / "objects.parquet"
    df.to_parquet(path)
    return path


SUN = row("sun", "Sun", ra=0.0, dec=0.0, dist=0.0, gmag=np.nan, bp_rp=np.nan, spt="G2V")


def decode(out_dir, order):
    """Everything the export wrote, indexed by row of the input frame; order is write_viewer_data's return."""
    meta = json.loads((out_dir / "meta.json").read_text())
    n = meta["count"]
    assert not any((out_dir / f).exists() for f in ["meta.bin", "search.bin", "gaia.bin", "points.bin"])
    _, _, records = read_bands(out_dir)
    inv = np.argsort(order)
    dense = lambda field: np.array([records[i][1][field] for i in range(n)])[inv]
    gaia, primary, spt, tag, shell, names, alternates = [], [], [], [], [], [], []
    ends = [*meta["labels"][1:], n]
    for s, (a, b) in enumerate(zip(meta["labels"], ends)):
        buf = (out_dir / "labels" / f"{s}.bin").read_bytes()
        m = b - a
        gaia += np.frombuffer(buf, "<u8", m).tolist()
        primary += np.frombuffer(buf, "<i4", m, 8 * m).tolist()
        spt += [meta["spt_table"][c] for c in np.frombuffer(buf, "<u2", m, 12 * m)]
        tag += [meta["tag_table"][c] for c in np.frombuffer(buf, np.uint8, m, 14 * m)]
        shell += np.frombuffer(buf, np.uint8, m, 15 * m).tolist()
        text = buf[16 * m:].decode().split("\n")
        names += text[:m]
        alternates += text[m:]
    assert len(names) == len(alternates) == len(gaia) == n
    primary = [int(order[p]) if p >= 0 else -1 for p in primary]  # ids to rows
    by_row = lambda v: [v[i] for i in inv]
    return meta, dict(
        pos=dense("pos"), bp_rp=dense("bp_rp"), abs_g=dense("abs_g"), type=dense("type"), primary=by_row(primary),
        spt=by_row(spt), tag=by_row(tag), shell=by_row(shell), gaia=by_row(gaia), name=by_row([x or None for x in names]),
        alternates=by_row(alternates))


def test_galactic_xyz_axes():
    xyz = ev.galactic_xyz([266.405, 192.860, 0.0], [-28.936, 27.128, 0.0], [10.0, 10.0, 0.0])
    np.testing.assert_allclose(xyz[0], [10, 0, 0], atol=0.01)
    np.testing.assert_allclose(xyz[1], [0, 0, 10], atol=0.01)
    np.testing.assert_array_equal(xyz[2], [0, 0, 0])


def test_roundtrip(frame, tmp_path):
    df, planets, orbits, _ = ev.load_objects(frame)
    assert df.name.tolist() == ["Sun", "Alpha", "Beta", "Far"]
    assert planets == {1: ["Alpha b", "Alpha c"]}
    assert orbits == {1: [1.5]}
    out = tmp_path / "out"
    order = ev.write_viewer_data(df, planets, orbits, {1: ["A b"]}, {1: "X, Y"}, out)
    meta, d = decode(out, order)
    inv = np.argsort(order)
    assert meta["count"] == 4 and meta["radius"] == 200 and meta["extent"] == 201
    assert d["name"] == ["Sol", "Alpha", "Beta", "Far"]
    assert d["gaia"] == [0, 0, 0, 0] and d["primary"] == [-1, -1, -1, -1]
    assert d["shell"] == [0, 0, 0, 1]
    assert meta["sol"] == inv[0]
    assert d["spt"] == ["Yellow dwarf (G2)", None, "Orange dwarf (K2)", "Orange giant (K2)"]  # Sol's comes from SUN_SPT
    assert d["tag"] == [None, None, None, None]
    assert d["alternates"] == ["", "X, Y", "", ""]
    assert meta["orbits"] == {str(inv[1]): [1.5]}
    assert meta["planets"] == {str(inv[1]): ["Alpha b", "Alpha c"]}
    np.testing.assert_allclose(d["pos"], ev.galactic_xyz(df.ra, df.dec, df.distance_pc))
    assert d["type"].tolist() == [0, 0, 2, 0]
    np.testing.assert_allclose(d["bp_rp"][1:], [1.0, -0.1, 1.0])
    np.testing.assert_allclose(d["abs_g"][1:3], [8 - 5 * np.log10(4) + 5, 12 - 5 * np.log10(50) + 5], rtol=1e-6)


@pytest.mark.parametrize("spt, abs_g, expected", [
    ("M3.5V", 10.0, "Red dwarf (M3)"),
    ("DA1.2", np.nan, "White dwarf (DA)"),
    ("D+", np.nan, "White dwarf (D)"),
    ("wd", 0, "White dwarf"),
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
    order = ev.write_viewer_data(df, planets, orbits, {}, {}, tmp_path)
    _, d = decode(tmp_path, order)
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
    assert ev.display_name("Wolf  489") == "Wolf 489"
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


@pytest.mark.parametrize("raw, tier", [
    ("NAME Proxima Cen", 1), ("* c Psc", 2), ("* G Dor", 2), ("* X Pup", 2), ("* eps Eri", 2), ("* q01 Eri", 2),
    ("*  61 Cyg A", 2), ("c Psc", 2), ("61 Cyg", 2),
    ("AB Dor", 3), ("R Dor", 3), ("V* DY Psc", 3), ("V* V740 Cas", 3), ("S Ori 62", 11),
    ("S Ori J053804.65-021352.5", 11), ("GJ 551", 4), ("NN 3618", 4), ("HD 39082", 5), ("HR 1", 5),
    ("Wolf   28", 6), ("LP  584-61", 6), ("L 789-6", 6), ("NLTT 123", 6), ("HIP 70890", 7),
    ("BD+05 1668", 8), ("CD-37 1", 8), ("CPD-41 1", 8), ("G 99-49", 9), ("LSPM J0000+0000", 9),
    ("2MASS J01234567+1234567", 10), ("WISEA J085510.74-071442.5", 10), ("Teegarden's Star", 11)])
def test_name_tier(raw, tier):
    assert ev.name_tier(raw) == tier


def test_box_alternates():
    df = pd.DataFrame([
        row("sun", "Sun"),
        row("prox", "Proxima Cen", gj="GJ 551", hip=70890, simbad_main_id="NAME Proxima Cen"),
        row("hd", "HD 39082", hip=27573),
        row("gaia", "Gaia DR3 1", simbad_main_id="Gaia DR3 1"),
        row("many", "Many", gj="GJ 1", hip=7, simbad_main_id="* eps Eri"),
        row("lp", "Lp", simbad_main_id="LP  584-61"),
        row("none", "Lonely"),
    ])
    members = pd.DataFrame([
        ("x", 0, "2MASS J01234567+1234567", "gaia"),
        ("x", 1, "Gaia DR3 1", "gaia"),
        ("x", 2, "HD 5", "many"),
        ("x", 3, "Wolf  359", "many"),
        ("x", 4, "BD+05  1668", "many"),
        ("x", 5, "LP 584-61", "lp"),
        ("x", 6, "Gaia EDR3 9", "none"),
    ], columns=["src", "src_row", "src_name", "object_id"])
    assert ev.box_alternates(df, members) == {
        1: "GJ 551",
        3: "2MASS J01234567+1234567",
        4: "ε Eridani, GJ 1, HD 5, Wolf 359",
        5: "LP 584-61",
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
        SUN,
    ]).to_parquet(path)
    df, planets, orbits, _ = ev.load_objects(path)
    order = ev.write_viewer_data(df, planets, orbits, {}, {}, tmp_path)
    _, d = decode(tmp_path, order)
    assert d["name"] == [None, "Gaia DR2 5853498713160606720", "R Doradus", "KPP 4401B", "Sol"]
    assert d["gaia"] == [4472832130942575872, 0, 0, 0, 0]
    assert d["tag"] == [None, None, "Variable", "Binary", None]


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
        row("solo", "Solo", ra=11.0),
        SUN,
    ]).to_parquet(path)
    df, planets, orbits, _ = ev.load_objects(path)
    assert ev.system_primary(df, ev.abs_g(df.gmag, df.distance_pc)) == {0: 2, 1: 2}
    order = ev.write_viewer_data(df, planets, orbits, {}, {}, tmp_path)
    _, d = decode(tmp_path, order)
    assert d["primary"] == [2, 2, -1, -1, -1, -1, -1]


def test_photometry_fallbacks(tmp_path):
    path = tmp_path / "objects.parquet"
    pd.DataFrame([
        row("v", "Bright", dist=10.0, gmag=np.nan, vmag=1.5, bp_rp=0.0),
        row("a", "Atype", bp_rp=np.nan, spt="A1V"),
        row("w", "Dwarf", "white_dwarf", bp_rp=np.nan, spt="DA2"),
        row("n", "Nothing", gmag=np.nan, bp_rp=np.nan, spt=None),
        SUN,
    ]).to_parquet(path)
    df, planets, orbits, _ = ev.load_objects(path)
    order = ev.write_viewer_data(df, planets, orbits, {}, {}, tmp_path)
    _, d = decode(tmp_path, order)
    np.testing.assert_allclose(d["abs_g"][0], 1.5, rtol=1e-6)
    np.testing.assert_allclose(d["bp_rp"][:3], [0.0, 0.15, 0.0], rtol=1e-6)
    assert np.isnan(d["bp_rp"][3]) and np.isnan(d["abs_g"][3])


DUCKDB = ROOT / "db" / "known_volume_200pc.duckdb"


@pytest.mark.skipif(not (DB.exists() and DUCKDB.exists()), reason="build not run")
def test_r1_count_matches_duckdb():
    with duckdb.connect(str(DUCKDB), read_only=True) as con:
        n = con.execute("select count(*) from objects where type != 'planet'").fetchone()[0]
    df, *_ = ev.load_objects(DB)
    assert len(df) == n


def read_bands(out_dir):
    """id -> (file key, record with absolute position) for every record under bands/."""
    bands = out_dir / "bands"
    manifest = json.loads((bands / "manifest.json").read_text())
    files = [("layer", bands / "layer.bin", 0.0)]
    for b, band in enumerate(manifest["bands"]):
        files += [((b, i, j, k), bands / str(b) / f"{i}_{j}_{k}.bin", band["side"] * np.array([i, j, k]))
                  for i, j, k, _ in band["files"]]
    records = {}
    for key, path, centre in files:
        buf = path.read_bytes()
        assert len(buf) % 25 == 0
        n = len(buf) // 25
        pos = np.frombuffer(buf, "<f4", 3 * n).reshape(n, 3)
        for r, oid in enumerate(np.frombuffer(buf, "<u4", n, 20 * n)):
            assert oid not in records
            records[int(oid)] = (key, dict(
                pos=pos[r] + centre, bp_rp=np.frombuffer(buf, "<f4", n, 12 * n)[r],
                abs_g=np.frombuffer(buf, "<f4", n, 16 * n)[r], type=buf[24 * n + r]))
    return manifest, files, records


def write_bands(pos, bp_rp, ag, types, primary, hosts, out_dir, shell=None):
    """Export the arrays' objects; returns read_bands' results with records keyed by the arrays' row, not by id."""
    shell = np.zeros(len(pos), bool) if shell is None else np.array(shell, bool)
    file_number, unit, manifest = ev.file_objects(pos, ag, types, primary, hosts, shell)
    order = np.lexsort((np.arange(len(pos)), unit, file_number))
    ev.write_band_files(pos[order], bp_rp[order], ag[order], types[order], file_number[order], manifest, out_dir)
    manifest, files, records = read_bands(out_dir)
    return manifest, files, {int(order[i]): r for i, r in records.items()}


def band_arrays(rows):
    """rows: (pos, abs_g, type, primary) -> arrays for write_band_files."""
    pos, ag, types, primary = zip(*rows)
    n = len(rows)
    return (np.array(pos, np.float32), np.zeros(n, np.float32), np.array(ag, np.float32),
            np.array(types, np.uint8), np.array(primary, np.int32))


@pytest.fixture
def band_frame():
    df = pd.DataFrame([
        row("sun", "Sun", ra=0.0, dec=0.0, dist=0.0, gmag=np.nan, bp_rp=np.nan),
        row("bright", "Bright", ra=30.0, dist=10.0, gmag=0.0),
        row("mid", "Mid", ra=60.0, dist=10.0, gmag=5.0),
        row("faint", "Faint", ra=90.0, dist=10.0, gmag=13.0, system_id="s"),
        row("bd", "BD", "brown_dwarf", ra=120.0, dist=10.0, gmag=14.0),
        row("wd", "WD", "white_dwarf", ra=150.0, dist=10.0, gmag=12.0),
        row("none", "NoMag", ra=180.0, dist=10.0, gmag=np.nan, spt=None, bp_rp=np.nan),
        row("host", "Host", ra=210.0, dist=10.0, gmag=6.0),
        row("comp", "Comp", ra=90.001, dist=10.0, gmag=15.0, system_id="s"),
    ])
    return df, {7: ["Host b"]}


def test_band_files_cover_every_object_once(band_frame, tmp_path):
    df, planets = band_frame
    ev.write_viewer_data(df, planets, {}, {}, {}, tmp_path)
    _, _, records = read_bands(tmp_path)
    assert sorted(records) == list(range(len(df)))


def test_band_manifest_matches_disk(band_frame, tmp_path):
    df, planets = band_frame
    ev.write_viewer_data(df, planets, {}, {}, {}, tmp_path)
    manifest, files, records = read_bands(tmp_path)
    assert manifest["origin"] == [0, 0, 0]
    assert (tmp_path / "bands" / "layer.bin").stat().st_size == 25 * manifest["layer"]
    listed = [(b, i, j, k, c) for b, band in enumerate(manifest["bands"]) for i, j, k, c in band["files"]]
    for b, i, j, k, c in listed:
        assert (tmp_path / "bands" / str(b) / f"{i}_{j}_{k}.bin").stat().st_size == 25 * c
    assert len(list((tmp_path / "bands").glob("*/*.bin"))) == len(listed)
    assert manifest["layer"] + sum(c for *_, c in listed) == len(records)


def test_band_layer_membership(tmp_path):
    # 0 BD, 1 WD, 2 host, 3 no magnitude, 4 plain star, 5 star filed with host 2,
    # 6 WD companion of plain star 4 (which joins it), 7 plain star alone
    pos, bp_rp, ag, types, primary = band_arrays([
        ((1, 0, 0), 14.0, 1, -1), ((2, 0, 0), 12.0, 2, -1), ((3, 0, 0), 3.0, 0, -1), ((4, 0, 0), np.nan, 0, -1),
        ((5, 0, 0), 5.0, 0, -1), ((6, 0, 0), 8.0, 0, 2), ((7, 0, 0), 13.0, 2, 4), ((8, 0, 0), 7.0, 0, -1)])
    manifest, _, records = write_bands(pos, bp_rp, ag, types, primary, [2], tmp_path)
    assert {i for i, (key, _) in records.items() if key == "layer"} == {0, 1, 2, 3, 4, 5, 6}
    assert manifest["layer"] == 7
    assert sorted(records) == list(range(8))


def test_shell_rows_never_in_layer(tmp_path):
    # 0 inner WD, 1 shell WD, 2 shell star with no magnitude, 3 shell star
    pos, bp_rp, ag, types, primary = band_arrays([
        ((10, 0, 0), 12.0, 2, -1), ((300, 0, 0), 2.0, 2, -1), ((400, 0, 0), np.nan, 0, -1), ((500, 0, 0), 3.0, 0, -1)])
    _, _, records = write_bands(pos, bp_rp, ag, types, primary, [], tmp_path, shell=[0, 1, 1, 1])
    assert [records[i][0] == "layer" for i in range(4)] == [True, False, True, False]


def test_companion_filed_with_primary(tmp_path):
    # Primary in block 1 of the 40 pc grid, companion alone in block 0.
    pos, bp_rp, ag, types, primary = band_arrays([((25, 0, 0), 13.0, 0, -1), ((-5, 0, 0), 15.0, 0, 0)])
    _, _, records = write_bands(pos, bp_rp, ag, types, primary, [], tmp_path)
    assert records[0][0] == records[1][0] == (0, 1, 0, 0)
    np.testing.assert_allclose(records[1][1]["pos"], [-5, 0, 0], atol=1e-4)


def test_block_side():
    assert ev.block_side(-6.0) == 81920
    assert ev.block_side(-1.5) == 10240
    assert ev.block_side(0.0) == 5120
    assert ev.block_side(9.0) == 80
    assert ev.block_side(10.5) == 40  # r = 79 pc
    assert ev.block_side(12.0) == 40  # r = 39.8 pc


def test_band_edges():
    edges = ev.band_edges([-5.6, 4.0, 20.4])
    assert len(edges) == 13
    assert edges[0] == (-6.0, -4.5) and edges[-2] == (10.5, 12.0) and edges[-1] == (12.0, None)
    assert ev.band_edges([3.2, 4.0])[0] == (3.0, 4.5)


def test_band_and_block_follow_the_filing_row(tmp_path):
    # 0 bright primary in block 1 of a 5120 pc grid, 1 its much fainter companion (own block 0, own band 6),
    # 2 remainder-band star in block 3 of the 40 pc grid
    pos, bp_rp, ag, types, primary = band_arrays([
        ((6000, 0, 0), 0.0, 0, -1), ((-100, 0, 0), 9.0, 0, 0), ((100, 0, 0), 13.0, 0, -1)])
    manifest, _, records = write_bands(pos, bp_rp, ag, types, primary, [], tmp_path)
    brights = [b["bright"] for b in manifest["bands"]]
    filing = np.where(primary >= 0, primary, np.arange(3))
    for i, (key, _) in records.items():
        band = np.searchsorted(brights, ag[filing[i]], "right") - 1
        side = manifest["bands"][band]["side"]
        assert key == (band, *np.floor(pos[filing[i]] / side + 0.5).astype(int))
    assert [records[i][0] for i in range(3)] == [(0, 1, 0, 0), (0, 1, 0, 0), (8, 3, 0, 0)]


def test_white_dwarf_at_a_plain_stars_position_sends_both_to_the_layer(tmp_path):
    pos, bp_rp, ag, types, primary = band_arrays([((5, 0, 0), 13.0, 0, -1), ((5, 0, 0), 12.0, 2, -1), ((9, 0, 0), 13.0, 0, -1)])
    _, _, records = write_bands(pos, bp_rp, ag, types, primary, [], tmp_path)
    assert [records[i][0] for i in range(3)] == ["layer", "layer", (0, 0, 0, 0)]


def test_unit_chain_is_filed_with_the_brightest_member(tmp_path):
    # P (0) has companion C (1) in another block; C shares a position with U (2), fainter, which would be in
    # another band and block alone. Labels need more than one round to reach U. 3 anchors the band edges.
    pos, bp_rp, ag, types, primary = band_arrays([
        ((45, 0, 0), 9.0, 0, -1), ((-5, 0, 0), 10.0, 0, 0), ((-5, 0, 0), 18.0, 0, -1), ((200, 0, 0), 0.0, 0, -1)])
    np.testing.assert_array_equal(ev.filing_units(pos, primary), [0, 0, 0, 3])
    _, _, records = write_bands(pos, bp_rp, ag, types, primary, [], tmp_path)
    assert records[0][0] == records[1][0] == records[2][0] == (6, 1, 0, 0)


def test_ids_follow_file_then_unit(band_frame, tmp_path):
    df, planets = band_frame
    order = ev.write_viewer_data(df, planets, {}, {}, {}, tmp_path)
    _, files, records = read_bands(tmp_path)
    start = 0
    for key, path, _ in files:
        n = path.stat().st_size // 25
        assert sorted(i for i, (k, _) in records.items() if k == key) == list(range(start, start + n))
        start += n
    inv = np.argsort(order)
    assert abs(inv[3] - inv[8]) == 1  # the system "s": faint and its companion comp


def test_label_shards_cut_at_unit_boundaries(monkeypatch, tmp_path):
    monkeypatch.setattr(ev, "LABEL_SHARD", 2)
    df = pd.DataFrame([
        row("p", "P", gmag=5.0, system_id="s"),
        row("c", "C", gmag=8.0, ra=10.001, system_id="s"),
        row("u", "U", gmag=12.0),  # at P's position
        row("x", "X", ra=50.0),
        row("y", "Y", ra=60.0),
        row("z", "Z", ra=70.0),
        SUN,
    ])
    order = ev.write_viewer_data(df, {}, {}, {}, {}, tmp_path)
    meta, _ = decode(tmp_path, order)
    starts = meta["labels"]
    assert starts[0] == 0 and starts == sorted(set(starts))
    inv = np.argsort(order)
    shard = lambda row_: np.searchsorted(starts, inv[row_], "right")
    assert shard(0) == shard(1) == shard(2)
    assert len(starts) > 2


def test_search_rows(tmp_path):
    path = tmp_path / "objects.parquet"
    pd.DataFrame([
        row("a", "Alpha", dist=4.0, gmag=9.0),
        row("g", "Gaia DR3 11", dist=6.0, gmag=7.0),
        row("g2", "Gaia DR3 12", dist=7.0),
        row("d", "Gaia DR2 13", dist=8.0),
        row("e", "Gaia EDR3 14", dist=9.0),
        row("b", "Beta", dist=3.0, gmag=12.0),
        row("p", "Gaia DR3 11 b", "planet", dist=6.0, host_id="g"),
        SUN,
    ]).to_parquet(path)
    df, planets, orbits, _ = ev.load_objects(path)
    alts = {0: ["Alef"], 2: ["HD 2"]}
    order = ev.write_viewer_data(df, planets, orbits, alts, {}, tmp_path)
    text = (tmp_path / "search.json").read_text(encoding="utf-8")
    rows = json.loads(text)
    assert "Gaia D" not in text and "Gaia E" not in text
    expected = {int(np.argsort(order)[r]): [n, a] for r, n, a in
                [(0, "Alpha", ["Alef"]), (1, None, []), (2, None, ["HD 2"]), (5, "Beta", []), (6, "Sol", [])]}
    assert {i: [n, a] for i, n, a in rows} == expected
    ag = ev.abs_g(df.gmag, df.distance_pc)
    ag[6] = ev.SUN_ABS_G
    rank = ev.search_rank(ev.galactic_xyz(df.ra, df.dec, df.distance_pc), ag)
    ranks = [rank[order[i]] for i, *_ in rows]
    assert ranks == sorted(ranks)


def test_manifest_format_and_export(band_frame, tmp_path):
    df, planets = band_frame
    ev.write_viewer_data(df, planets, {}, {}, {}, tmp_path)
    manifest = json.loads((tmp_path / "bands" / "manifest.json").read_text())
    assert manifest["format"] == ev.FORMAT_VERSION
    assert re.fullmatch(r"\d{8}T\d{6}Z", manifest["export"])


def test_search_first_rows(monkeypatch, tmp_path):
    monkeypatch.setattr(ev, "SEARCH_FIRST_ROWS", 2)
    path = tmp_path / "objects.parquet"
    pd.DataFrame([
        row("a", "Alpha", dist=50.0, gmag=6.0),
        row("b", "Beta", dist=60.0, gmag=7.0),
        row("c", "Gamma", dist=70.0, gmag=8.0),
        row("d", "Delta", dist=80.0, gmag=9.0),
        row("n", "Near", dist=10.0, gmag=20.0),
        row("h", "Host", dist=90.0, gmag=21.0),
        row("p", "Host b", "planet", dist=90.0, host_id="h"),
        row("t", "Tail", dist=100.0, gmag=22.0),
        SUN,
    ]).to_parquet(path)
    df, planets, orbits, _ = ev.load_objects(path)
    ev.write_viewer_data(df, planets, orbits, {}, {}, tmp_path)
    rows = json.loads((tmp_path / "search.json").read_text(encoding="utf-8"))
    first = json.loads((tmp_path / "search-first.json").read_text(encoding="utf-8"))
    names = lambda rs: [n for _, n, _ in rs]
    assert names(rows)[-1] == "Tail"
    assert first == [r for r in rows if r[1] in set(names(rows)[:2]) | {"Sol", "Near", "Host"}]
    assert names(rows)[:2] == ["Sol", "Alpha"]
