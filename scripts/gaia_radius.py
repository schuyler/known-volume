#!/usr/bin/env python3
"""
scripts/gaia_radius.py - count and download Gaia stars within a radius of Sol.

  python scripts/gaia_radius.py count    --radius 100            # (a) just the count
  python scripts/gaia_radius.py download --radius 100 -o near.fits   # (b) the extract

Radius is in parsecs by default; use --ly for light-years (1 kly -> --radius 1000 --ly).

How the cut works: distance ~= 1000/parallax(mas) pc, so "within R pc" becomes
"parallax >= 1000/R mas". That is a cut on the *measured* parallax. Noisy faint
stars scatter across the boundary in both directions, so the sample is not a
clean sphere. At 100 pc (10 mas) this barely matters for bright stars; at
300 pc it matters more. Use --poe to require parallax_over_error > N, which
trades completeness for cleanliness.

Requires: pip install astroquery astropy   (plus pandas pyarrow for --format parquet)
"""
import argparse
import sys

LY_PER_PC = 3.26156

DEFAULT_COLUMNS = (
    "source_id, ra, dec, parallax, parallax_error, parallax_over_error, "
    "pmra, pmdec, phot_g_mean_mag, bp_rp, radial_velocity, ruwe"
)


def build_where(radius_pc, poe, ruwe):
    min_plx = 1000.0 / radius_pc
    clauses = [f"parallax >= {min_plx:.6f}"]
    if poe is not None:
        clauses.append(f"parallax_over_error > {poe}")
    if ruwe is not None:
        clauses.append(f"ruwe < {ruwe}")
    return " AND ".join(clauses)


def build_query(kind, args):
    radius_pc = args.radius / LY_PER_PC if args.ly else args.radius
    where = build_where(radius_pc, args.poe, args.ruwe)
    if kind == "count":
        return f"SELECT COUNT(*) AS n FROM {args.table} WHERE {where}", radius_pc
    cols = args.columns or DEFAULT_COLUMNS
    return f"SELECT {cols} FROM {args.table} WHERE {where}", radius_pc


def get_gaia(args):
    try:
        from astroquery.gaia import Gaia
    except ImportError:
        sys.exit("Missing dependency: pip install astroquery astropy")
    Gaia.ROW_LIMIT = -1  # no client-side row cap; server may still impose one
    if args.login:
        Gaia.login()  # prompts for ESA Gaia archive credentials
    return Gaia


def fits_to_parquet(fits_path, parquet_path):
    """Convert a FITS table to Parquet via astropy -> pandas.

    Goes through astropy.table.Table.to_pandas(), which handles FITS' big-endian
    columns and masked values (masked -> NaN/NA). Building a DataFrame straight
    from the raw FITS array fails with a byte-order error.
    """
    try:
        from astropy.table import Table
        import pyarrow  # noqa: F401  (fail early with a clear message)
    except ImportError:
        sys.exit("--format parquet needs: pip install astropy pandas pyarrow")
    df = Table.read(fits_path).to_pandas()
    df.to_parquet(parquet_path, index=False, compression="zstd")
    return len(df)


def cmd_count(args):
    query, r_pc = build_query("count", args)
    print(f"Radius: {r_pc:.2f} pc ({r_pc * LY_PER_PC:.1f} ly)\n{query}\n")
    if args.dry_run:
        return
    Gaia = get_gaia(args)
    job = Gaia.launch_job_async(query)  # async: COUNT over a huge table can exceed sync timeout
    n = int(job.get_results()["n"][0])
    print(f"{n:,} sources")


def cmd_download(args):
    query, r_pc = build_query("download", args)
    print(f"Radius: {r_pc:.2f} pc ({r_pc * LY_PER_PC:.1f} ly)\n{query}\n")
    if args.dry_run:
        return
    Gaia = get_gaia(args)

    if not args.skip_count:
        cq, _ = build_query("count", args)
        n = int(Gaia.launch_job_async(cq).get_results()["n"][0])
        print(f"Server reports {n:,} matching sources.")
        if n > args.warn_rows:
            print(
                f"WARNING: {n:,} rows exceeds {args.warn_rows:,}. Anonymous async jobs may be "
                "truncated by the archive's row cap. Reduce --radius, add --poe, or use --login.",
                file=sys.stderr,
            )
            if not args.force:
                sys.exit("Aborting. Re-run with --force to try anyway.")

    fmt = args.format
    out = args.output or f"db/gaia_within_{args.radius:g}{'ly' if args.ly else 'pc'}.{fmt}"
    # astroquery writes the file itself; the archive does the format conversion.
    dl_fmt = "fits" if fmt == "parquet" else fmt
    dl_out = out + ".tmp.fits" if fmt == "parquet" else out
    job = Gaia.launch_job_async(query, dump_to_file=True, output_file=dl_out, output_format=dl_fmt)
    if fmt == "parquet":
        import os
        rows = fits_to_parquet(dl_out, out)
        os.remove(dl_out)
        print(f"Wrote {out} ({rows:,} rows)")
    else:
        print(f"Wrote {out}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--radius", type=float, required=True, help="radius from Sol (pc, or ly with --ly)")
        sp.add_argument("--ly", action="store_true", help="interpret --radius as light-years")
        sp.add_argument("--table", default="gaiadr3.gaia_source",
                        help="ADQL table. Default is DR3. For DR4 check the archive's schema "
                             "browser; I expect something like gaiadr4.gaia_source but have not verified it.")
        sp.add_argument("--poe", type=float, default=None, help="require parallax_over_error > N")
        sp.add_argument("--ruwe", type=float, default=None, help="require ruwe < N (1.4 is the usual cut)")
        sp.add_argument("--login", action="store_true", help="log in to the Gaia archive (higher limits)")
        sp.add_argument("--dry-run", action="store_true", help="print the ADQL and exit")

    c = sub.add_parser("count", help="count stars within the radius")
    common(c)
    c.set_defaults(func=cmd_count)

    d = sub.add_parser("download", help="download the extract")
    common(d)
    d.add_argument("-o", "--output", help="output file name")
    d.add_argument("--format", default="fits", choices=["fits", "csv", "votable", "ecsv", "parquet"],
                   help="parquet is produced locally from a FITS download (needs pandas + pyarrow)")
    d.add_argument("--columns", help="override the comma-separated column list")
    d.add_argument("--skip-count", action="store_true", help="skip the pre-flight count")
    d.add_argument("--warn-rows", type=int, default=2_000_000)
    d.add_argument("--force", action="store_true", help="proceed even if over --warn-rows")
    d.set_defaults(func=cmd_download)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
