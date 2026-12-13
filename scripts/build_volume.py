#!/usr/bin/env python3
"""Build the database of known objects within 200 pc. Usage: uv run python scripts/build_volume.py"""
import time

import duckdb
import pandas as pd

import merge
import simbad
import sources

OUT = "db/known_volume_200pc"


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def lookup_names(contribs, nasa):
    census_hips = contribs.loc[contribs.src.isin(["reyle", "kirk"]) & contribs.hip.notna(), "hip"]
    primary = [n for ns in contribs.primary_names.dropna() for n in ns]
    names = set(contribs.lookup_name.dropna()) | {f"HIP {int(h)}" for h in census_hips} | set(primary)
    return sorted(names | set(nasa.pl_name) | set(nasa.hostname))


def main():
    log("fetching")
    nasa = sources.fetch_nasa()
    gcns_pairs, elbadry = sources.fetch_gcns_pairs(), sources.fetch_elbadry()
    bulk = sources.cached("simbad_5mas", simbad.gaia_records)
    gcns = sources.normalize_gcns(sources.fetch_gcns())
    hip2007 = sources.fetch_hip2007()
    band = sources.fetch_gaia_band()
    band = sources.normalize_gaia_dr3(band.assign(bp_rp=band.phot_bp_mean_mag - band.phot_rp_mean_mag))
    band = band[~band.own_gaia_id.isin(set(gcns.own_gaia_id))]  # GCNS alone decides its members
    contribs = pd.concat([
        gcns,
        band,
        sources.normalize_gcns_missing(sources.fetch_gcns_missing()),
        sources.normalize_reyle(sources.fetch_reyle()),
        sources.normalize_kirk(sources.fetch_kirk(), sources.fetch_kirk_photdist()),
        sources.normalize_ucs(sources.fetch_ucs()),
        sources.normalize_hip2007(hip2007[hip2007.Plx >= merge.MIN_PLX]),
    ], ignore_index=True)

    log("resolving names in SIMBAD")
    names = lookup_names(contribs, nasa)
    bulk_hip = bulk.dropna(subset=["hip"]).assign(name=lambda b: "HIP " + b.hip.astype(str))
    bulk_hip = bulk_hip[bulk_hip.name.isin(names)][["name"] + simbad.RECORD_COLS]
    covered = set(bulk_hip.name)
    fresh = [n for n in names if n not in covered]
    resolved = sources.cached_by_content("resolved", fresh, lambda: simbad.resolve_names(fresh))
    resolved = pd.concat([resolved, bulk_hip], ignore_index=True)
    log(f"resolved {len(resolved)} names")

    log("census objects, keys")
    contribs = merge.census_objects(contribs, resolved)
    contribs = merge.assign_keys(contribs, resolved, planet_names=set(nasa.pl_name))
    records = merge.simbad_records(contribs, bulk, resolved)

    log("Gaia DR3 values by id")
    live = contribs[contribs.object_id.notna() & contribs.drop_reason.isna() & (contribs.src != "gcns")]
    has_gcns = set(contribs.loc[contribs.src == "gcns", "object_id"])
    targets = {}
    for r in live.itertuples():
        if r.object_id in has_gcns:
            continue
        if r.src in ("reyle", "kirk") and pd.notna(r.id_gaia) and not r.gaia_adopted:
            targets[int(r.id_gaia)] = r.object_id
        elif r.object_id.startswith("gaia:"):
            targets[int(r.object_id[5:])] = r.object_id
    band_ids = set(band.own_gaia_id)
    targets = {g: o for g, o in targets.items() if g not in band_ids}
    gaia = sources.cached_by_content("gaia_by_id", targets, lambda: sources.gaia_by_id(list(targets)))
    gaia = sources.normalize_gaia_dr3(gaia)
    gaia["object_id"] = gaia.own_gaia_id.map(lambda g: targets[int(g)])
    gaia["drop_reason"] = None
    contribs = pd.concat([contribs, gaia], ignore_index=True)

    log("pair entries")
    oids = sorted({int(o) for o in records.loc[records.object_id.str.startswith("simbad:"), "oid"]})
    kids = sources.cached_by_content("children", oids, lambda: simbad.children(oids))
    contribs, child_pairs, kept = merge.drop_pair_entries(contribs, kids, records)

    log("select values")
    objects = merge.select_values(contribs, records)
    objects = merge.derive_type(objects)
    objects, dropped = merge.include(objects)
    contribs = contribs.merge(dropped.rename(columns={"drop_reason": "_obj_drop"}), on="object_id", how="left")
    contribs["drop_reason"] = contribs.drop_reason.fillna(contribs._obj_drop)
    contribs = contribs.drop(columns="_obj_drop")

    log("planets, systems")
    links = merge.primary_links(contribs, objects, resolved)
    host = links.dropna(subset=["host_id"]).set_index("object_id").host_id
    flagged = objects.object_id.isin(host.index) & (objects.type == "planet")
    objects.loc[flagged, "host_id"] = objects.loc[flagged, "object_id"].map(host)
    objects, notes = merge.link_planets(nasa, objects, resolved)
    objects = merge.fill_orbits(objects)
    objects = pd.concat([objects, pd.DataFrame([merge.sun_row()])], ignore_index=True)
    pairs = merge.system_pairs(contribs, objects, gcns_pairs, elbadry, links, child_pairs)
    objects = merge.group_systems(objects, pairs)

    exc = merge.exceptions(contribs, notes, links, kept)

    log("outer shells")
    shells = sources.fetch_gaia_shells()
    shells = sources.normalize_gaia_dr3(shells.assign(bp_rp=shells.phot_bp_mean_mag - shells.phot_rp_mean_mag))
    neighbours = sources.fetch_hip2_neighbours()
    hip_shell = sources.normalize_hip2007(merge.hipparcos_candidates(hip2007, neighbours, shells, objects))
    shell_names = list(shells.src_name) + list(hip_shell.lookup_name)
    shell_records = sources.cached_by_content("simbad_shell", shell_names, lambda: simbad.records_by_ident(shell_names))
    shell_contribs, shell_rows = merge.shell_objects(shells, hip_shell, shell_records, neighbours, objects)
    contribs = pd.concat([contribs, shell_contribs], ignore_index=True)
    objects = pd.concat([objects.assign(outer_shell=False), shell_rows], ignore_index=True)

    planet_of = objects.dropna(subset=["_pl_name"]).set_index("_pl_name").object_id
    planet_ids = nasa.pl_name.map(planet_of)
    members = pd.concat([
        contribs[["src", "src_row", "src_name", "object_id", "drop_reason"]],
        pd.DataFrame({"src": "nasa", "src_row": nasa.pl_name, "src_name": nasa.pl_name,
                      "object_id": planet_ids,
                      "drop_reason": planet_ids.isna().map({True: "host_not_included", False: None})}),
    ], ignore_index=True)

    out = objects[merge.OUTPUT_COLS].astype({"gaia_dr3_id": "Int64", "hip": "Int64", "outer_shell": bool})
    out.to_parquet(f"{OUT}.parquet", index=False)
    members.to_parquet(f"{OUT}_members.parquet", index=False)
    exc.to_parquet(f"{OUT}_exceptions.parquet", index=False)
    with duckdb.connect(f"{OUT}.duckdb") as con:
        for table, df in (("objects", out), ("members", members), ("exceptions", exc)):
            con.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM df")
    log(f"objects: {len(out)}\n{out.type.value_counts().to_string()}")
    log(f"outer shell rows by parallax_src:\n{out[out.outer_shell].parallax_src.value_counts().to_string()}")
    log(f"members drop_reason:\n{members.drop_reason.value_counts(dropna=False).to_string()}")
    log(f"exceptions:\n{exc.category.value_counts().to_string()}")


if __name__ == "__main__":
    main()
