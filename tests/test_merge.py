import numpy as np
import pandas as pd

import merge
import sources
from merge import make_contribs


def C(src, rows):
    return make_contribs(src, pd.DataFrame(rows))


def rec(name, main_id, g=None, otype="*", hip=None, **kw):
    r = dict(name=name, main_id=main_id, oid=abs(hash(main_id)) % 10**8, otype=otype, sp_type=None,
             gaia_dr3_id=g, hip=hip, gj=None, common_name=None, vmag=np.nan, pmra=np.nan, pmdec=np.nan,
             pmra_error=np.nan, pmdec_error=np.nan, rv=np.nan, rv_error=np.nan, pm_ref=None, rv_ref=None)
    r.update(kw)
    return r


def resolved(*recs):
    d = pd.DataFrame(list(recs))
    d["gaia_dr3_id"] = d["gaia_dr3_id"].astype("Int64")
    d["hip"] = d["hip"].astype("Int64")
    return d


NONE = resolved(rec("zz", "zz"))


def objects_of(contribs, records=None):
    contribs = contribs.copy()
    for col in ("object_id", "drop_reason"):
        if col not in contribs:
            contribs[col] = None
    for col in ("id_gaia", "id_hip"):
        if col not in contribs:
            contribs[col] = pd.array([None] * len(contribs), dtype="Int64")
    contribs["id_simbad"] = None
    if records is None:
        records = pd.DataFrame(columns=["object_id", "main_id", "oid", "otype", "sp_type", "gaia_dr3_id", "hip",
                                        "gj", "common_name", "vmag", "pmra", "pmdec", "pmra_error",
                                        "pmdec_error", "rv", "rv_error", "pm_ref", "rv_ref"])
    return merge.select_values(contribs, records).set_index("object_id")


# R3, R9
def test_lowest_error_wins_and_unquoted_after_quoted():
    c = pd.concat([
        C("reyle", [dict(src_row="1", src_name="a", parallax=100.0, parallax_error=5.0, parallax_ref="r")]),
        C("hip2007", [dict(src_row="2", src_name="b", parallax=98.0, parallax_error=1.0)]),
        C("gcns_missing", [dict(src_row="3", src_name="c", parallax=97.0)]),
    ], ignore_index=True)
    c["object_id"] = "o"
    o = objects_of(c).loc["o"]
    assert (o.parallax, o.parallax_src) == (98.0, "hip2007")
    c = c[c.src != "hip2007"]
    o = objects_of(c).loc["o"]
    assert o.parallax_src == "reyle"
    c = c[c.src == "gcns_missing"]
    assert objects_of(c).loc["o"].parallax_src == "gcns_missing"


def test_nonpositive_parallax_is_discarded():
    c = pd.concat([
        C("gcns", [dict(src_row="1", src_name="a", parallax=-3.0, parallax_error=0.1, photdist=None)]),
        C("hip2007", [dict(src_row="2", src_name="b", parallax=12.0, parallax_error=1.0)]),
    ], ignore_index=True)
    c["object_id"] = "o"
    o = objects_of(c).loc["o"]
    assert (o.parallax, o.parallax_src) == (12.0, "hip2007")
    assert o.distance_pc == 1000 / 12.0


# R4
def test_every_value_has_a_source():
    c = pd.concat([
        C("reyle", [dict(src_row="1", src_name="a", ra=1.0, dec=2.0, parallax=50.0, parallax_error=1.0,
                         pmra=1.0, pmdec=2.0, pmra_error=.1, pmdec_error=.1, vmag=9.0, spt="M2",
                         rv=1.0, rv_error=.1, gmag=8.0, bp_rp=1.0)]),
    ], ignore_index=True)
    c["object_id"] = "o"
    o = objects_of(c).loc["o"]
    for val, src in merge.SRC_COLS.items():
        if val in o.index and pd.notna(o[val]):
            assert pd.notna(o[src]), val


# R14
def test_star_without_g_gets_v_from_reyle_or_simbad():
    c = C("kirk", [dict(src_row="1", src_name="a", parallax=50.0)])
    c["object_id"] = "o"
    recs = pd.DataFrame([rec("x", "A", vmag=11.0) | dict(object_id="o")])
    o = objects_of(c, recs).loc["o"]
    assert (o.vmag, o.vmag_src) == (11.0, "simbad")
    c2 = pd.concat([c, C("reyle", [dict(src_row="2", src_name="a", vmag=10.5)])], ignore_index=True)
    c2["object_id"] = "o"
    assert objects_of(c2, recs).loc["o"].vmag_src == "reyle"


# R8 clause 1: HIP held by an earlier object is not taken by a later one from a SIMBAD record
def test_hip_uniqueness_across_objects():
    c = pd.concat([
        C("reyle", [dict(src_row="1", src_name="a", parallax=100.0, hip=77)]),
        C("ucs", [dict(src_row="9", src_name="b", parallax=40.0)]),
    ], ignore_index=True)
    c["object_id"] = ["reyle:1", "simbad:B"]
    c["id_hip"] = pd.array([77, None], dtype="Int64")
    recs = pd.DataFrame([rec("b", "B", hip=77) | dict(object_id="simbad:B")])
    o = objects_of(c, recs)
    assert o.loc["reyle:1", "hip"] == 77 and pd.isna(o.loc["simbad:B", "hip"])


def _assign(rows, res, planets=()):
    c = pd.concat([C(s, [r]) for s, r in rows], ignore_index=True)
    c["object_id"] = None
    c["drop_reason"] = None
    c["id_gaia"] = pd.array([None] * len(c), dtype="Int64")
    c["id_simbad"] = None
    c["gaia_adopted"] = False
    return merge.assign_keys(c, res, planets)


# R8 clause 2: same-source collision separates the later row, leaves the A row alone
def test_same_source_collision_after_component_guard():
    res = resolved(rec("n1", "STAR A", g=5), rec("n2", "STAR A", g=5))
    c = _assign([
        ("ucs", dict(src_row="1", src_name="STAR A", lookup_name="n1", component="A")),
        ("ucs", dict(src_row="2", src_name="STAR Aa", lookup_name="n2", component="A")),
    ], res)
    assert c.object_id.tolist() == ["gaia:5", "simbad:STAR A#A"]
    assert c.collision.tolist() == [False, True]


def test_collision_flag_and_fallback():
    res = resolved(rec("n1", "STAR", g=5), rec("n2", "STAR", g=5))
    c = _assign([
        ("ucs", dict(src_row="1", src_name="x1", lookup_name="n1")),
        ("ucs", dict(src_row="2", src_name="x2", lookup_name="n2")),
    ], res)
    assert c.object_id.tolist() == ["gaia:5", "ucs:x2"]
    assert c.collision.tolist() == [False, True] and c.fallback.tolist() == [False, True]


# R8 clause 3
def test_component_b_does_not_take_non_b_key():
    res = resolved(rec("n", "STAR A", g=5))
    c = _assign([("gcns_missing", dict(src_row="1", src_name="STAR B", lookup_name="n", component="B"))], res)
    assert c.object_id[0] == "simbad:STAR A#B"


def test_ucs_p_row_resolving_to_primary_is_separate():
    res = resolved(rec("n", "PRIM", g=5))
    c = _assign([("ucs", dict(src_row="1", src_name="Comp", lookup_name="n", primary_gaia_id=5))], res)
    assert c.object_id[0] == "ucs:Comp" and c.fallback[0]


def test_component_of():
    assert merge.component_of("HIP 65517B") == "B"
    assert merge.component_of("GJ 1294 A") == "A"
    assert merge.component_of("TWA 5Aab") is None
    assert merge.component_of("HR 858 b") is None
    assert merge.component_of("alf Cen") is None


# R11 / R13
def test_group_systems_joins_listed_components_and_planets():
    o = pd.DataFrame({"object_id": ["b", "a", "p", "c"], "type": ["star", "star", "planet", "star"],
                      "host_id": [None, None, "b", None]})
    g = merge.group_systems(o, pd.DataFrame({"a": ["a"], "b": ["b"]})).set_index("object_id")
    assert g.system_id.to_dict() == {"a": "a", "b": "a", "p": "a", "c": "c"}


def _pairs(plx_b, err=0.1, binary=1, sep=100.0, names=("a", "b")):
    """a (plx 10) and b (plx_b) linked by a GCNS pair and, separately, by an El-Badry pair."""
    objects = pd.DataFrame({"object_id": ["a", "b"], "name": list(names), "gaia_dr3_id": [1, 2], "hip": [pd.NA] * 2,
                            "simbad_main_id": [None] * 2, "parallax": [10.0, plx_b], "parallax_error": [err] * 2})
    objects = pd.concat([objects, pd.DataFrame([merge.sun_row()])], ignore_index=True)  # as build_volume does
    gcns = pd.DataFrame({"SourceID1": [1], "SourceID2": [2], "bound": [1], "Hyades": [0], "Coma": [0],
                         "binary": [binary], "projSep": [sep]})
    none = pd.DataFrame({"SourceID1": [], "SourceID2": [], "bound": [], "Hyades": [], "Coma": [],
                         "binary": [], "projSep": []})
    eb = pd.DataFrame({"Source1": [1], "Source2": [2], "R": [0.01]})
    no_eb = pd.DataFrame({"Source1": [], "Source2": [], "R": []})
    contribs = pd.DataFrame({"object_id": [], "sys_key": []})
    links = pd.DataFrame({"object_id": [], "host_id": []})
    children = pd.DataFrame({"a": [], "b": []})
    return (merge.system_pairs(contribs, objects, gcns, no_eb, links, children),
            merge.system_pairs(contribs, objects, none, eb, links, children))


def test_system_pairs_drops_wide_pairs_in_both_tables():
    for p in _pairs(5.0):  # 10 vs 5 mas: 100 pc apart, ~35 sigma
        assert len(p) == 0


def test_system_pairs_keeps_pair_over_sigma_but_under_1_pc():
    for p in _pairs(9.99, err=0.001):  # ~7 sigma, 0.1 pc apart
        assert len(p) == 1


def test_system_pairs_keeps_pair_over_1_pc_but_under_sigma():
    for p in _pairs(9.0, err=1.0):  # 0.7 sigma, ~11 pc apart
        assert len(p) == 1


# R3
def test_same_system_name():
    assert merge.same_system_name("HD 1234", "HD 1234 B")  # the primary needn't carry "A"
    assert merge.same_system_name("HD 1234 A", "HD 1234 B")
    assert merge.same_system_name("LP 123-45A", "LP 123-45B")  # glued suffix
    assert merge.same_system_name("LP 123-45", "LP 123-45B")
    assert not merge.same_system_name("HD 1234", "HD 1235")
    assert not merge.same_system_name("Gaia DR3 1", "Gaia DR3 2")
    assert not merge.same_system_name("HD 1234 B", "HD 1234 B")


def test_gcns_pair_filter_keeps_binary_0_pair_under_10000_au_and_drops_one_over_it():
    names = ("Gaia DR3 1", "Gaia DR3 2")
    assert len(_pairs(10.0, binary=0, sep=9_999.0, names=names)[0]) == 1
    assert len(_pairs(10.0, binary=0, sep=10_001.0, names=names)[0]) == 0
    assert len(_pairs(10.0, binary=0, sep=10_001.0, names=("HD 1234", "HD 1234 B"))[0]) == 1


def test_include_at_200_pc_boundary():
    o = pd.DataFrame({"object_id": ["in", "out", "est_in", "est_out"], "_has_gcns": False,
                      "parallax": [merge.MIN_PLX, merge.MIN_PLX - 0.01, np.nan, np.nan],
                      "distance_pc": [200.0, 200.01, 200.0, 200.01]})
    kept, dropped = merge.include(o)
    assert kept.object_id.tolist() == ["in", "est_in"]
    assert dict(zip(dropped.object_id, dropped.drop_reason)) == {"out": "beyond_200pc", "est_out": "beyond_200pc"}


# R16
def test_fill_orbits_leaves_no_null_element():
    o = pd.DataFrame({"_pl_name": ["P1", "P2", "P3", None], "_st_mass": [1.0, 1.0, 1.0, np.nan],
                      "_tranmid": [np.nan, 2459000.0, np.nan, np.nan],
                      "orb_period_d": [365.25, np.nan, np.nan, np.nan], "orb_a_au": [np.nan, 1.0, np.nan, np.nan]})
    for e in merge.ELEMENTS:
        for suf in ("", "_src", "_ref"):
            col = f"orb_{e}{suf}"
            if col not in o:
                o[col] = np.nan if suf == "" else None
    o.loc[0, "orb_period_d_src"] = "nasa"
    o.loc[1, "orb_a_au_src"] = "nasa"
    f = merge.fill_orbits(o)
    for i in (0, 1):
        for e in merge.ELEMENTS:
            assert pd.notna(f.at[i, f"orb_{e}"]) and f.at[i, f"orb_{e}_src"], (i, e)
    assert abs(f.at[0, "orb_a_au"] - 1.0) < 1e-6 and f.at[0, "orb_a_au_src"] == "kepler3"
    assert f.at[1, "orb_i_deg_src"] == "transit" and f.at[1, "orb_period_d_src"] == "kepler3"
    assert f.orb_period_d.isna()[2] and f.orb_a_au.isna()[2]
    assert merge.fill_orbits(o).orb_node_deg.tolist()[:2] == f.orb_node_deg.tolist()[:2]


def test_fill_orbits_assumes_solar_mass_without_host_mass():
    o = pd.DataFrame({"_pl_name": ["P1"], "_st_mass": [np.nan], "_tranmid": [np.nan],
                      "orb_period_d": [np.nan], "orb_a_au": [1.0]})
    for e in merge.ELEMENTS:
        for suf in ("", "_src", "_ref"):
            if f"orb_{e}{suf}" not in o:
                o[f"orb_{e}{suf}"] = np.nan if suf == "" else None
    o.loc[0, "orb_a_au_src"] = "nasa"
    f = merge.fill_orbits(o)
    assert abs(f.at[0, "orb_period_d"] - 365.25) < 1e-6
    assert f.at[0, "orb_period_d_src"] == "kepler3_assumed_mass"


# R19
def test_fetch_skips_present_file(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "RAW", tmp_path)
    pd.DataFrame({"x": [1]}).to_parquet(tmp_path / "k.parquet")

    def boom():
        raise AssertionError("downloaded")

    assert sources.cached("k", boom).x.tolist() == [1]
    assert sources.cached("new", lambda: pd.DataFrame({"x": [2]})).x.tolist() == [2]
    assert (tmp_path / "new.parquet").exists()


def _census_input(rows, res=None):
    c = pd.concat([C(s, [r]) for s, r in rows], ignore_index=True)
    return merge.census_objects(c, NONE if res is None else res)


# D1
def test_pair_entry_hip_goes_to_lower_g_child():
    c = pd.concat([
        C("hip2007", [dict(src_row="9", src_name="HIP 9", hip=9, parallax=20.0)]),
        C("ucs", [dict(src_row="1", src_name="c1", gmag=12.0), ]),
        C("ucs", [dict(src_row="2", src_name="c2", gmag=10.0)]),
    ], ignore_index=True)
    c["object_id"] = ["simbad:PAIR", "gaia:1", "gaia:2"]
    c["drop_reason"] = None
    recs = pd.DataFrame([
        rec("p", "PAIR", otype="**") | dict(object_id="simbad:PAIR", oid=100),
        rec("a", "A", g=1) | dict(object_id="gaia:1", oid=101),
        rec("b", "B", g=2) | dict(object_id="gaia:2", oid=102),
    ])
    kids = pd.DataFrame({"parent": [100, 100], "child": [101, 102], "child_otype": ["*", "*"]})
    out, pairs, kept = merge.drop_pair_entries(c, kids, recs)
    assert out.object_id[0] == "gaia:2"
    assert objects_of(out).loc["gaia:2", "hip"] == 9
    assert pairs.values.tolist() == [["gaia:1", "gaia:2"]]
    assert kept.empty


# D2
def test_census_zone_and_gcns_never_dropped():
    c = pd.concat([
        C("reyle", [dict(src_row="1", src_name="R", own_gaia_id=1, parallax=200.0, ra=10.0, dec=0.0)]),
        C("ucs", [dict(src_row="1", src_name="U", own_gaia_id=2, parallax=60.0, ra=10.0, dec=0.0)]),
        C("hip2007", [dict(src_row="3", src_name="HIP 3", hip=3, parallax=70.0, ra=10.0, dec=0.0)]),
        C("gcns_missing", [dict(src_row="4", src_name="M", lookup_name="M", parallax=80.0, ra=10.0, dec=0.0)]),
        C("gcns", [dict(src_row="5", src_name="G", own_gaia_id=5, parallax=90.0)]),
        C("gcns", [dict(src_row="1", src_name="G1", own_gaia_id=1, parallax=200.0)]),
    ], ignore_index=True)
    r = merge.census_objects(c, NONE)
    assert r.drop_reason.tolist() == [None, "census_zone", "census_zone", "census_zone", None, None]
    assert r.object_id.tolist()[-1] == "reyle:1"


def _kirk(name, row, ra):
    return ("kirk", dict(src_row=row, src_name=name, parallax=150.0, ra=ra, dec=0.0))


def _reyle(name="R", ra=10.0):
    return ("reyle", dict(src_row="1", src_name=name, parallax=200.0, ra=ra, dec=0.0))


# Z1
def test_kirk_zone_row_name_join_position_drop_or_keep():
    joined = _census_input([_reyle("2MASS J1 +2"), _kirk("2MASSJ1+2", "7", 20.0)])
    assert joined.object_id.tolist() == ["reyle:1", "reyle:1"] and joined.drop_reason.isna().all()
    near = _census_input([_reyle(), _kirk("K", "7", 10.0 + 60 / 3600)])
    assert near.drop_reason.tolist() == [None, "census_zone"]
    far = _census_input([_reyle(), _kirk("K", "7", 10.0 + 240 / 3600)])
    assert far.object_id.tolist() == ["reyle:1", "kirk:7"]


def test_kirk_below_100_mas_joins_reyle_by_name_but_zone_drop_stays_for_nonmatching():
    k = lambda name, row, ra: ("kirk", dict(src_row=row, src_name=name, parallax=90.0, ra=ra, dec=0.0))
    joined = _census_input([_reyle("2MASS J1 +2"), k("2MASSJ1+2", "7", 20.0)])
    assert joined.object_id.tolist() == ["reyle:1", "reyle:1"] and joined.drop_reason.isna().all()
    near = _census_input([_reyle(), k("K", "7", 10.0 + 60 / 3600)])
    assert near.object_id.tolist() == ["reyle:1", "kirk:7"] and near.drop_reason.isna().all()


# Z2
def test_non_census_zone_row_dropped_only_near_another_row_or_hip2007():
    def ucs(ra, **kw):
        return ("ucs", dict(src_row="9", src_name="U", parallax=60.0, ra=ra, dec=0.0, **kw))

    near = _census_input([_reyle(), ucs(10.0 + 60 / 3600)])
    assert near.drop_reason.tolist() == [None, "census_zone"]
    far = _census_input([_reyle(), ucs(10.0 + 240 / 3600)])
    assert far.drop_reason.isna().all() and pd.isna(far.object_id[1])
    other = _census_input([("ucs", dict(src_row="8", src_name="V", parallax=30.0, ra=10.0, dec=0.0)),
                           ucs(10.0 + 60 / 3600)])
    assert other.drop_reason.tolist() == [None, "census_zone"]
    hip = _census_input([_reyle(), ("hip2007", dict(src_row="3", src_name="HIP 3", hip=3, parallax=60.0,
                                                    ra=20.0, dec=0.0))])
    assert hip.drop_reason[1] == "census_zone"
    miss = _census_input([_reyle(), ("gcns_missing", dict(src_row="4", src_name="M", lookup_name="M",
                                                          parallax=60.0, ra=20.0, dec=0.0,
                                                          parallax_ref=merge.HIP2007_REF))])
    assert miss.drop_reason[1] == "census_zone"


# Z3
def test_non_census_rows_see_newly_kept_kirk_row():
    kept = _kirk("K", "7", 20.0)
    r = _census_input([_reyle(), kept,
                       ("ucs", dict(src_row="9", src_name="U", parallax=60.0, ra=20.0 + 60 / 3600, dec=0.0)),
                       ("ucs", dict(src_row="8", src_name="K", parallax=60.0, ra=30.0, dec=0.0))])
    assert r.object_id.tolist()[:2] == ["reyle:1", "kirk:7"]
    assert r.drop_reason[2] == "census_zone"
    assert r.object_id[3] == "kirk:7" and pd.isna(r.drop_reason[3])


# D3
def test_kirk_system_row_ids_go_to_first_leaf():
    raw = pd.DataFrame({c: [""] * 4 for c in sources_cols()})
    raw["Syst"] = ["1", "1.1", "1.2", "0"]
    raw["Name"] = ["85 Peg AB", "--85 Peg A", "--85 Peg B", "Sun"]
    raw["Gaia"] = ["", "", "", ""]
    raw["HIP"] = ["HIP 171", "", "", ""]
    for c in ("Plx", "e_Plx", "RAPdeg", "DEPdeg", "e_RAPdeg", "e_DEPdeg", "pmRA", "pmDE", "e_pmRA", "e_pmDE",
              "GaiaRV", "e_GaiaRV", "Gmag", "BPmag", "RPmag"):
        raw[c] = np.nan
    raw["RAJ2000"] = "00 00 00.0"
    raw["DEJ2000"] = "+00 00 00.0"
    k = sources.normalize_kirk(raw, pd.DataFrame({"Name": ["x"], "Dist": [1.0]}))
    assert k.src_name.tolist() == ["85 Peg A", "85 Peg B"]
    assert k.hip.tolist()[0] == 171 and pd.isna(k.hip.tolist()[1])


def sources_cols():
    return ["Syst", "Name", "OName", "Gaia", "HIP", "PlxPMRef", "SpTOpt", "SpTNIR", "r_SpTOpt", "r_SpTNIR",
            "RAJ2000", "DEJ2000"]


# D4
def test_reyle_repeated_hip_goes_to_brightest():
    raw = pd.DataFrame({
        "Seq": [1, 2, 3], "Sys": [1, 1, 1], "ObjName": ["a", "b", "c"], "Common": ["", "", ""],
        "ObjType": ["LM"] * 3, "GaiaEDR3": pd.array([1, 2, 3], dtype="Int64"), "HIP": ["HIP 5"] * 3,
        "Gmag": [11.0, 9.0, np.nan], "Gest": [np.nan, np.nan, 0.1], "Vmag": [np.nan] * 3,
        "RAICRS": 0.0, "DEICRS": 0.0, "plx": 100.0, "e_plx": 1.0, "r_plx": "", "pmRA": 0.0, "pmDE": 0.0,
        "e_pmRA": 0.0, "e_pmDE": 0.0, "r_pmDE": "", "RV": np.nan, "e_RV": np.nan, "r_RV": "",
        "GBPmag": np.nan, "GRPmag": np.nan, "SpType": "", "r_SpType": ""})
    r = sources.normalize_reyle(raw)
    assert r.hip.tolist()[1] == 5 and r.hip.isna().tolist() == [True, False, True]


# R8 clause 1 / step 3: a Gaia-less census object adopts its HIP record's Gaia ID, so GCNS joins it
def test_census_object_adopts_hip_record_gaia_id():
    c = pd.concat([
        C("kirk", [dict(src_row="3.1", src_name="85 Peg A", hip=171, parallax=80.0)]),
        C("gcns", [dict(src_row="7", src_name="Gaia DR3 7", own_gaia_id=7, parallax=80.0)]),
    ], ignore_index=True)
    r = merge.census_objects(c, resolved(rec("HIP 171", "* 85 Peg", g=7, hip=171)))
    assert r.object_id.tolist() == ["kirk:3.1", "kirk:3.1"]
    assert r.id_gaia.tolist()[0] == 7 and r.gaia_adopted.tolist()[0] and r.id_simbad.tolist()[0] == "* 85 Peg"


def _planet_inputs():
    objs = pd.DataFrame([{c: None for c in merge.OUTPUT_COLS} | dict(object_id="gaia:1", gaia_dr3_id=1,
                                                                        type="star", ra=1.0, dec=2.0)])
    nasa = pd.DataFrame({"pl_name": ["Lost b", "Sub b"], "hostname": ["nohost", "Host"],
                         "gaia_dr3_id": ["Gaia DR3 999", "Gaia DR3 1"], "st_mass": [1.0, 1.0],
                         "pl_tranmid": [np.nan, np.nan]})
    for col in merge.NASA_ELEMENTS.values():
        nasa[col], nasa[col + "_reflink"] = np.nan, None
    res = resolved(rec("Sub b", "SUB", g=77, otype="BD*"))
    return nasa, objs, res


# R20 categories
def test_exceptions_categories():
    c = pd.concat([
        C("gcns", [dict(src_row="1", src_name="g", own_gaia_id=1, parallax=60.0)]),
        C("kirk", [dict(src_row="9", src_name="k", parallax=120.0)]),
        C("reyle", [dict(src_row="3", src_name="r", parallax=90.0)]),
        C("ucs", [dict(src_row="4", src_name="u1")]),
        C("ucs", [dict(src_row="5", src_name="u2")]),
    ], ignore_index=True)
    c["object_id"] = ["gaia:1", None, "reyle:3", "ucs:u1", "ucs:u2"]
    c["drop_reason"] = [None, "census_zone", None, None, None]
    c["collision"] = [False, False, False, False, True]
    c["fallback"] = [False, False, False, True, np.nan]
    _, notes = merge.link_planets(*_planet_inputs())
    links = pd.DataFrame({"object_id": ["ucs:u1"], "host_id": [None], "src_row": ["4"], "src_name": ["u1"]})
    kept = pd.DataFrame({"object_id": ["simbad:PAIR"], "detail": ["no child present"]})
    e = merge.exceptions(c, notes, links, kept)
    assert set(e.category) == {"gcns_census_unmatched", "kirk_zone_unmatched", "reyle_outside_10pc",
                               "same_source_collision", "own_key_fallback", "host_not_found",
                               "planet_substellar_unmerged", "primary_link_unresolved",
                               "pair_entry_unresolved"}
    assert e[e.category == "own_key_fallback"].src_row.tolist() == ["4"]


def test_derive_type_simbad_candidates():
    rows = pd.DataFrame({"_otype": ["WD?", "BD?"], "_gcns_hint": None, "spt": None, "spt_src": None,
                         "_planet_flag": False, "_planet_src": None, "_reyle_hint": None, "_wdprob": np.nan})
    out = merge.derive_type(rows)
    assert out[["type", "type_src"]].values.tolist() == [["white_dwarf", "simbad"], ["star", "default"]]


def test_in_shells():
    def eff(plx, g_eff):  # the magnitude whose shell-effective magnitude is g_eff
        return g_eff - 5 * np.log10(1 - plx / merge.MIN_PLX)

    plx = np.array([4.5, 4.5, 4.0, 4.0, 5.0, 6.0, 0.0, -1.0])
    mag = np.array([eff(4.5, 14.99), eff(4.5, 15.01), eff(4.0, 7.49), eff(4.0, 7.51), 1.0, 1.0, 1.0, 1.0])
    assert merge.in_shells(plx, mag).tolist() == [True, False, True, False, False, False, False, False]


def _hip_raw(rows):
    return pd.DataFrame([dict(HIP=h, Plx=plx, e_Plx=e, Hpmag=hp) for h, plx, e, hp in rows])


def test_hipparcos_candidates():
    # all at 4.5 mas (222 pc), shell limit 15: Hp 8 passes, Hp 25 fails
    raw = _hip_raw([(1, 4.5, 0.5, 8.0), (2, 4.5, 0.5, 8.0), (3, 4.5, 0.5, 8.0), (4, 4.5, 0.5, 8.0),
                    (5, 4.5, 0.5, 8.0), (6, 4.5, 1.0, 8.0), (7, 4.5, 0.5, 25.0)])
    neighbours = pd.DataFrame({"hip": [3, 4], "source_id": [100, 200]})
    gaia = pd.DataFrame({"own_gaia_id": pd.array([100], dtype="Int64")})
    inner = pd.DataFrame({"hip": pd.array([2], dtype="Int64"), "gaia_dr3_id": pd.array([200], dtype="Int64")})
    assert merge.hipparcos_candidates(raw, neighbours, gaia, inner).HIP.tolist() == [1, 5]


def test_shell_objects():
    def gaia_row(sid):
        return dict(source_id=sid, ra=1.0, dec=1.0, ra_error=0.1, dec_error=0.1, parallax=4.5,
                    parallax_error=0.1, pmra=0.0, pmdec=0.0, pmra_error=0.1, pmdec_error=0.1,
                    radial_velocity=np.nan, radial_velocity_error=np.nan, phot_g_mean_mag=12.0, bp_rp=1.0)

    def hip_row(h):
        return dict(HIP=h, RArad=2.0, DErad=2.0, e_RArad=1.0, e_DErad=1.0, Plx=4.5, e_Plx=0.5, pmRA=0.0, pmDE=0.0,
                    e_pmRA=1.0, e_pmDE=1.0)

    gaia = sources.normalize_gaia_dr3(pd.DataFrame([gaia_row(s) for s in (1, 2, 3, 4, 5, 6)]))
    hip = sources.normalize_hip2007(pd.DataFrame([hip_row(h) for h in (40, 41, 42)]))
    records = resolved(
        rec("Gaia DR3 3", "HD 3", g=3, hip=30),
        rec("Gaia DR3 4", "LP 4", g=4, otype="WD*"),
        rec("Gaia DR3 5", "HD 5", g=5, common_name="Bar"),
        rec("HIP 40", "HD 40", g=5),
        rec("HIP 42", "HD 42", hip=42, g=42),
    )
    neighbours = pd.DataFrame({"hip": [20, 30], "source_id": [2, 3]})
    inner = pd.DataFrame({"gaia_dr3_id": pd.array([1, None, 99], dtype="Int64"),
                          "hip": pd.array([None, 20, 30], dtype="Int64")})
    c, o = merge.shell_objects(gaia, hip, records, neighbours, inner)

    assert c.set_index("src_row").drop_reason.dropna().to_dict() == {
        "1": "shell_inner_duplicate", "2": "shell_inner_duplicate", "40": "shell_gaia_duplicate",
        "41": "no_simbad_record"}
    o = o.set_index("object_id")
    assert sorted(o.index) == ["gaia:3", "gaia:4", "gaia:5", "gaia:6", "simbad:HD 42"]
    assert pd.isna(o.loc["gaia:3", "hip"]) and o.loc["simbad:HD 42", "hip"] == 42
    assert o.name.to_dict() == {"gaia:3": "HD 3", "gaia:4": "LP 4", "gaia:5": "Bar", "gaia:6": "Gaia DR3 6",
                                "simbad:HD 42": "HD 42"}
    assert o.loc["gaia:4", "type"] == "white_dwarf" and o.loc["gaia:5", "type"] == "star"
    assert o.loc["gaia:4", "type_src"] == "simbad" and o.loc["gaia:6", "parallax_src"] == "gaia_dr3"
    assert o.loc["simbad:HD 42", "parallax_src"] == "hip2007"
    assert (o.system_id == o.index).all() and o.outer_shell.all()
