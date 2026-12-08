# known-volume

It builds a database of the known stars, brown dwarfs, white dwarfs and
exoplanets within 100 parsecs of the Sun, one row per object.

The point is exploring and visualizing the local neighbourhood, not doing
population statistics. Every measured value records the catalogue it came
from. Where positions, parallaxes or motions are available from several
catalogues, the one with the smallest quoted uncertainty wins; magnitudes,
spectral types and names go by a fixed catalogue precedence.

## Usage

```
uv sync
uv run python scripts/build_volume.py
```

That writes four files to `db/`:

- `known_volume_100pc.parquet`: the objects, ~335k rows
- `known_volume_100pc_members.parquet`: every source row considered, which
  object it ended up in, and why it was dropped if it was
- `known_volume_100pc_exceptions.parquet`: catalogue conflicts the build
  couldn't settle on its own, for a human to look at
- `known_volume_100pc.duckdb`: the same three tables as `objects`,
  `members` and `exceptions`

```
uv run python -c "import duckdb; print(duckdb.connect('db/known_volume_100pc.duckdb').sql(
    'select name, type, distance_pc, spt from objects order by distance_pc limit 5'))"
```

(The `duckdb` CLI works too if you have one installed, as long as its version
matches the Python package's.)

Raw catalogue downloads, including the bulk SIMBAD table, are cached under
`data/raw/`. Delete a file there to refetch it. The SIMBAD name lookups,
record and hierarchy queries, and the Gaia by-ID query run on every build.

## What's in a row

Position (`ra`, `dec`), `parallax` and `distance_pc`, proper motion and
radial velocity, Gaia `gmag`/`bp_rp`, `vmag`, spectral type, a `type` of
`star`, `brown_dwarf`, `white_dwarf` or `planet`, a `system_id` grouping
components that a catalogue lists as one system, and the identifiers
`gaia_dr3_id`, `hip`, `gj` and `simbad_main_id`. Each measured value has a
matching `*_src` column (`name_src`, `radec_src`, `parallax_src`, `pm_src`,
...), and most also have a `*_ref` column with the original reference. The
identifiers, `system_id` and `host_id` don't.

Planets have a `host_id`, except free-floating ones and one planet (CFBDS
1458 b) whose host wasn't found. The other NASA planets whose host isn't found
are left out of `objects`; all of them are listed in the exceptions file. Planets with a period or
semi-major axis get a full set of orbital elements; where NASA doesn't give an
element, it gets filled in and the element's `orb_*_src` column says how:

- `nasa`: measured, with the NASA reference link in `orb_*_ref`
- `kepler3`: period or semi-major axis from Kepler's third law
- `transit`: inclination 90°, or time of periastron from the transit time
- `assumed_circular`: e = 0, and ω = 90° when e = 0
- `assumed_random`: a draw seeded by the planet's name. Don't mistake one of
  these for a measurement.

The Sun is a row too, at distance zero.

## Sources

| `*_src` key | Catalogue |
|---|---|
| `gcns` | Gaia Catalogue of Nearby Stars (Gaia Collaboration, Smart et al. 2021, A&A 649, A6), VizieR J/A+A/649/A6 |
| `gcns_missing` | GCNS table of known nearby objects missing from Gaia, same paper |
| `reyle` | The 10 parsec sample (Reylé et al. 2021, A&A 650, A201), J/A+A/650/A201 |
| `kirk`, `kirk_photdist` | The 20 parsec census (Kirkpatrick et al. 2024, ApJS 271, 55), J/ApJS/271/55 |
| `ucs` | The UltracoolSheet v2.1.0 (Best et al.), Zenodo record 15802304 |
| `hip2007` | Hipparcos new reduction (van Leeuwen 2007, A&A 474, 653), I/311 |
| `gaia_dr3` | Gaia DR3 (Gaia Collaboration, Vallenari et al. 2023, A&A 674, A1) |
| `nasa` | NASA Exoplanet Archive, Planetary Systems Composite Parameters |
| `simbad` | SIMBAD (Wenger et al. 2000, A&AS 143, 9) |

El-Badry, Rix & Heintz (2021, MNRAS 506, 2269) supply wide-binary pairs for
grouping systems, and nothing else. The key `sun` marks the Sun's hand-written
values. A `type_src` of `default` means no rule fired and the object was called
a star, which is the case for most of the GCNS.

## How it works

The GCNS is the backbone. Inside 10 pc the Reylé census rows *are* the
objects, and inside 20 pc the Kirkpatrick census rows are. Other catalogues
attach to those by Gaia ID or HIP number (UltracoolSheet rows also by name,
ignoring whitespace, and Hipparcos stars through SIMBAD's Gaia ID), never by
position. Everything else gets an identity from its Gaia ID, or failing that
from resolving its name through SIMBAD, or failing that from its own catalogue
name (`ucs:...`, `gcns_missing:...`). Components that a catalogue lists separately stay separate
rows. Systems come from groupings the catalogues publish; nothing infers
co-motion.

Every GCNS member is included, and the GCNS goes out a bit past 100 pc, so about
29,000 rows have `distance_pc` over 100. Filter on it if you want a clean
sphere.

## Notes

- **The code talks to the CfA mirrors** (`vizier.cfa.harvard.edu`,
  `simbad.cfa.harvard.edu`), because CDS itself is unreachable from the
  network this runs on. The hostnames are constants in `scripts/sources.py` and
  `scripts/simbad.py`.
- **A build is slow.** Most of the time goes to resolving ~39,000 names through
  SIMBAD in 100-name scripts, which takes 30 to 90 minutes depending on how the
  server feels that day. SIMBAD at CfA throws the occasional 503; the build
  retries.
- **The exceptions file is meant to be read.** It lists Kirkpatrick leaves
  inside 10 pc that share no Gaia ID or HIP with a Reylé row (most are Reylé
  objects under other identifiers), GCNS stars inside 20 pc that match no
  census row, NASA planets whose host wasn't found, and so on. About 4,850 of
  the ~5,300 rows are `host_not_found` planets, nearly all because the host
  lies beyond 100 pc, but a handful are nearby (nu Oct A b at 21 pc, for
  one); their distances (`sy_dist`) are in the NASA archive.
- **Known gaps:**
  - Positions mix epochs.
  - Objects inside 20 pc missing from both censuses and from GCNS are left out.
  - Some ultracool objects and planets appear twice under different names.
  - SIMBAD quotes Gaia's proper motions and RVs with rounded errors, which
    often come out smaller than the errors taken from Gaia directly. So about
    half the rows credit `pm_src` to `simbad`, and those are nearly all Gaia
    values (check `pm_ref`). About 30% credit `rv_src` to `simbad`; about 70% of
    those are Gaia RVs and the rest are other surveys' measurements, which
    `rv_ref` names.
  - Inside 20 pc, an UltracoolSheet, Hipparcos or GCNS-missing row that
    matches no census object is dropped, even when its parallax is the most
    precise one going.
  - SIMBAD white dwarf and brown dwarf *candidates* without a spectral type
    are typed `star` (about 190), and L0–L2 count as brown dwarfs.
  - 13 census objects with no Gaia ID of their own (12 brown dwarfs and an
    M7 star) don't pick one up from the UltracoolSheet row that names them.

`scripts/gaia_radius.py` and `scripts/compare_10pc.py` are standalone scripts: a raw Gaia DR3
radius pull and a Gaia-vs-10-pc-census comparison.

## Tests

```
uv run pytest
```

Unit tests run on synthetic fixtures. Acceptance tests read the built files and
skip if there aren't any.
