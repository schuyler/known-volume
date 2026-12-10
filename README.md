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

## Viewer

There's a browser viewer for the built database:

```
uv run python scripts/export_viewer.py
uv run python -m http.server -d viewer
```

Then open http://localhost:8000. The export reads `db/known_volume_100pc.parquet`
and its `_members` table and writes about 20 MB to `viewer/data/`, so rerun it
after a build. At startup the page loads `meta.json`, `meta.bin`,
`search.bin`, and from `bands/` the manifest and
`layer.bin`. It fetches the rest of `bands/` as the camera needs it, and
`gaia.bin`, the 2.4 MB of Gaia DR3 source IDs, the first time it shows an
object whose name is one or a search contains "gaia". The page pulls three.js
from jsDelivr, so it needs an internet connection.

The published viewer is at https://schuyler.github.io/known-volume/, which
GitHub redirects to https://schuyler.info/known-volume/. Each push to main
publishes `viewer/` there through the Pages workflow in
`.github/workflows/pages.yml`. The data lives in a separate repo,
[known-volume-data](https://github.com/schuyler/known-volume-data), served
alongside it at `/known-volume-data/`, so the exported binaries never enter
this repo's history. The page reads its data from there whenever its path
starts with `/known-volume/`, and from `data/` otherwise. To publish the data:

```
scripts/deploy_data.sh
```

It replaces the data repo's contents with what's in `viewer/data/` as a single
commit, so that repo's history stays one commit long, and names the
known-volume commit it was run from. It doesn't run the export. Deploy the
data before pushing code that reads a new format. GitHub Pages caches every
file for 10 minutes and doesn't let you change that, so for a few minutes
after a deploy a visitor can still get the old files.

`bands/` holds the stars cut up for loading on demand, about 8 MB in all;
from the default starting view at the default settings the page needs 26 of
its 277 band files. Stars go into bands 1.5 mag wide in
absolute G, each on its own grid of cubic blocks centred on Sol. A band's block
side is the largest power-of-two multiple of 40 pc no bigger than the distance
at which its brightest stars still reach magnitude 15, and never under 40 pc.
So the nine brightest bands are one file each, everything from absolute G 10.5
on sits in 40 pc cells, and from 12.0 on it's one open-ended band (its `faint`
edge in the manifest is null). Brown dwarfs, white dwarfs, planet hosts and
objects with no magnitude go in `layer.bin`, which is always loaded. A system's
members, and objects that sit at exactly the same position, travel as one unit:
if any of them belongs in the layer they all go there (about 2,300 ordinary
stars ride along that way), and otherwise they're all filed in the band and
block of the brightest. So whenever one of them is loaded, the rest are too.
A band file loads once its block comes within the distance from the camera at which the band's brightest stars reach the cutoff
magnitude, and within the view range of the centre object; nothing is
unloaded. `manifest.json` lists each band's edges and block side, and its
files (`<band>/<i>_<j>_<k>.bin`, centred on side × (i, j, k)) with their
counts. Every file holds 25 bytes per
object, little-endian, column by column: every object's xyz in pc relative to
the block centre (to Sol in the layer), then every BP−RP, then every absolute
G, all float32; then every object's row in the export as uint32; then every
type as uint8.

`search.bin` holds 6 bytes per object, little-endian, column by column: every
object's rank in brightness as seen from Sol (uint32, 0 for Sol), which orders
search results, then the number of the file that holds it (uint16: 0 for the
layer, then the band files in manifest order), so the file holding a search
result can be fetched first.

The page draws every star, brown dwarf and white dwarf out to 100 pc, about
305,000 points, in galactic coordinates with Sol at the origin.
Drag to rotate, right-drag or shift-drag to pan, scroll to zoom. On the
keyboard, the arrow keys pan, Cmd- or Shift-arrows rotate 2° a press
(Ctrl-arrows too, outside macOS), and Page Up/Down zoom; a notch of the scroll
wheel zooms about as much as a Page Up, and a trackpad pinch zooms at a quarter
of the scroll rate. When a slider has focus, the arrow keys and Page Up/Down
move the slider instead of the camera; click the sky to give them back. The
closest you can get is 0.05 AU from whatever you're orbiting, close enough to
see the orbits of the tightest planetary systems.
The scale bar at the bottom right shows a round length (in AU under a tenth of a
light-year, light-years above) at the distance of whatever you're orbiting. In
a window narrower than about 700 pixels it moves up above the search box.
Double-click a point and the view glides over to orbit it, close enough to
frame its system's circles or its planets' orbits (see below), whichever is
bigger, or from 1 ly away if it has neither.
A crosshair marks the object in the top box, and stays on it if you pan away.
That object is always drawn, however faint, with at least the minimum
brightness its companions get (see below). When the top box
shows anything other than Sol, a gold ring marks where home is, even from far
enough out that Sol itself is too faint to see.

The search box at the bottom finds things by name, so you don't have to hunt
for them. It matches anywhere in the name, ignoring case, and you can spell the
Greek out: "zeta hydri" finds ζ Hydri, "omicron2 ori" finds ο² Orionis. An
object's other catalogue names work as well: "GJ 570 D" finds Gliese 570D and
"HIP 2" finds HD 224690, and the list shows the name you matched with the
object's own name after it in brackets. Gaia source IDs are the exception;
they're searchable only where one is the name the viewer shows. Survey
designations also match in the short form papers use, hours and minutes of
right ascension and degrees and arcminutes of declination, with or without the
J: "WISE 0855-0714" and "WISE J0855-0714" both find WISE J085510.83-071442.5.
In the short form, a survey's prefix variants count as the survey (WISEA and
WISEPC as WISE, 2MASSW as 2MASS, and so on), and Pan-STARRS's decimal names
shorten to one decimal of right ascension and whole degrees of declination, as
in "PSO J243.9+67". Planet names, other catalogue names included, work too and
take you to the host star. Exact
matches come first, then names that start with what you typed, then the rest,
brightest-from-Earth first within each, and each object appears once. Arrow
keys and Enter pick from the list, or click; either way the view glides over as
if you'd double-clicked, once the result's band file has arrived if it hadn't
already. Escape clears it.

Below that, in a box of its own, the view range slider hides everything
farther than a given distance from the object in the top box, from 10 ly out to
"all". It's logarithmic, so half its travel covers the nearest 58 ly or so.
Hidden objects can't be clicked. The setting isn't saved; every visit starts at
"all".

The box at the top of the screen names the last thing you double-clicked or
searched for (Sol to begin with) and, unless it's Sol, how far it is from Sol.
Click a point (if several sit under the cursor, the brightest wins) and a box
like it appears beside the point, tied to it by a line, with the distance from
the object in the top box; click empty sky to close it. Each box gives the
name, then one line with "Variable" or "Binary" if the name comes from one of
those catalogues, the spectral type in words with its class (or, failing that,
the type unless it's an ordinary star), the absolute magnitude ("Mag", G or
failing that V) and a rough distance (in AU under a tenth of a light-year), then
any planets. Where several objects share a position, they're all listed.

The spectral type reads like "Red dwarf (M3)" for M3.5V or "White dwarf (DA)"
for DA1.2: a colour from the class letter (O and B blue, A white, F
yellow-white, G yellow, K orange, M red), a size from the luminosity class (V
dwarf, VI or an "sd" prefix subdwarf, IV subgiant, III giant, II bright giant, I
supergiant), then the class letter and first digit (for a white dwarf, the D and
the letter after it). A-type dwarfs say "main-sequence star" so they don't read
as white dwarfs; L, T and Y are brown dwarfs, C is a carbon star, and anything
that doesn't parse shows as the catalogue wrote it. About half the stars'
spectral types have no luminosity class. Those are guessed from brightness: a G,
K or M star brighter than absolute magnitude 2 is called a giant, and everything
else a dwarf. Tried on the stars whose class is given, a star it calls a giant
is one about 91% of the time for G and 97% for K, but it misses about a third of
the giants, calling them dwarfs. For O through F, giants aren't bright enough to
tell apart, so they're all called dwarfs.

Names are SIMBAD's, written out the way they'd be in print: `* kap01 Scl B`
shows as κ¹ Sculptoris B, `71 Tau` as 71 Tauri. SIMBAD's catalogue prefixes come
off: `V* R Dor` is R Doradus, tagged Variable, and `** KPP 4401B` is KPP 4401B,
tagged Binary. Catalogue names that merely
contain a constellation abbreviation, like `[BFO2002] UMi 70502`, are left
alone.

All the members of a system sit at one distance, that of the member with the
most precise parallax. Companions' separate parallaxes would otherwise scatter
them along the line of sight by far more than their real separation (a median
of about 70,000 AU, against about 400 AU on the sky), so this way a pair shows
up as a pair once you zoom in close. It does mean a companion's distance is its
system's: Rigel Kentaurus and Toliman (α Cen A and B) sit at Proxima's 4.2 ly.

Each companion gets a faint grey circle around the brightest member of its
system, through the companion and facing Sol. Don't read it as the orbit: the
database has no orbits for stars, only where they sit on the sky, so the circle
is just the separation you'd see from here, and the real orbit is probably
bigger and tilted. In a triple or bigger, every companion circles the brightest
star. Systems where no member has a magnitude, so there's no telling which is
brightest, get no circles. Circles too small to make out aren't drawn. The ☰
menu's track brightness slider sets how faint they are. While you're centred on
a system's primary, its companions are drawn at least twice as bright as their
circles, even ones too faint to see otherwise or with no magnitude at all, so
each one shows up on its circle.

Planets aren't drawn as points, since they'd sit right on top of their hosts.
Instead, each planet with a known semi-major axis (about 1,600 of them) gets a
pale cyan circle around its host, with the semi-major axis as its radius, also
facing Sol. That one *is* the orbit's size, but not its shape or tilt: the
direction an orbit is tipped on the sky isn't in the catalogue for any of them,
so a circle seen face-on is the honest picture. Planet circles follow the same
rules as the grey ones: the track brightness slider, the view range, and nothing
drawn too small to make out. Most planetary systems are under an AU across, so
zoom in.

Every object is a point of light, coloured by BP−RP and as bright as it would
look from where the camera is, so stars brighten as you fly toward them. Points
are 6 pixels across, except that anything brighter than magnitude 8 grows, up to
four times that at magnitude 1. Brightness runs linearly in apparent magnitude,
from a dim floor at magnitude 12 up to full at magnitude 1. Anything fainter
than 12 isn't drawn and can't be clicked, except for the object in the top
box, its companions, and highlighted objects (below). The ☰ menu has sliders
for all of these: point size, glow size, the magnitude where the glow starts,
the floor brightness, and the magnitudes for full brightness and the cutoff.
The cutoff goes up to 15, which keeps the band files to fetch from Sol at 151
of 277. Your settings are saved in the browser; Reset puts back the defaults
from `viewer/main.js`.
Where Gaia has no G (Sirius, Vega and most of the other bright stars), the
magnitude comes from V instead. Where there's no BP−RP, the colour is a rough
guess from the spectral class letter. Objects with neither colour nor spectral
type, about 6,400 of them, nearly all faint stars, come out grey. Objects with
no magnitude at all (1,647: 975 stars, 668 brown dwarfs and 4 white dwarfs)
aren't drawn unless they're highlighted, in the top box, or companions of a
primary in the top box.

The three buttons at the top right highlight brown dwarfs, white dwarfs and
planet hosts, so they stand out from the stars around them. A highlighted
object is drawn however faint it is, at no less than the floor brightness, in
its natural colour inside a ring in its button's colour (magenta, green, or the
planet circles' cyan). The point is at least 10 px across so the ring shows at
any distance, and can be clicked. A brown or white dwarf that hosts planets gets
the cyan ring when planet hosts are on. From Sol, even at a cutoff of 15, every brown dwarf and all but
about 520 of the 16,869 white dwarfs are too faint to see, so this is the way
to see them. The buttons start off on every visit and Reset leaves them alone.

The Sun has no Gaia photometry or spectral type in the database, so the export
hardcodes them: BP−RP 0.82 and M_G 4.67 from Casagrande & VandenBerg (2018),
and G2V.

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
attach to those by Gaia ID or HIP number (UltracoolSheet rows and Kirkpatrick
leaves also by name, ignoring whitespace, and Hipparcos stars
through SIMBAD's Gaia ID), never by position. Position decides only what
happens to an UltracoolSheet, GCNS-missing or Hipparcos row inside 20 pc, or
a Kirkpatrick leaf inside 10 pc, that attaches to nothing. An UltracoolSheet,
GCNS-missing or Hipparcos row whose only parallax is from Hipparcos is
dropped, because most of those turn out to be bad solutions. Otherwise the
row is dropped as a duplicate if any other row
lies within 2′ of it (for a Kirkpatrick leaf, any Reylé row), and kept if
not. On the current catalogues 2′ sits in a wide empty band: every row
dropped this way is within about 75″ of a row it was tested against, and
every row kept is at least 236″ from all of them. A non-census row left
unattached gets an identity from its Gaia ID, or failing that from resolving
its name through
SIMBAD, or failing that from its own catalogue name (`ucs:...`,
`gcns_missing:...`). Components that a catalogue lists separately stay
separate rows. Systems come from groupings the catalogues publish, including the GCNS and
El-Badry wide-binary pairs; nothing infers co-motion. Those wide pairs are
statistical matches, though, and a few of them put stars well apart along the
line of sight, so a wide pair is dropped when its two parallaxes differ by more
than 5σ *and* by more than 1 pc in distance. That cuts about 330 of 37,700
links. Without it HD 83096, for one, picks up a pair 2.4 ly away on the sky and
1.6 pc nearer. Systems a catalogue declares outright keep all their members,
since a disagreeing parallax there is more likely a bad one.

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
  inside 10 pc dropped for lying within 2′ of a Reylé row (nearly all are
  Reylé objects under other identifiers), GCNS stars inside 20 pc that match no
  census row, NASA planets whose host wasn't found, and so on. About 4,850 of
  the ~5,300 rows are `host_not_found` planets, nearly all because the host
  lies beyond 100 pc, but a handful are nearby (nu Oct A b at 21 pc, for
  one); their distances (`sy_dist`) are in the NASA archive.
- **Known gaps:**
  - Positions mix epochs.
  - Inside 20 pc, an object missing from both censuses and from GCNS is left
    out if it lies within 2′ of any other row or its only parallax is from
    Hipparcos. Everything else is kept, including one doubtful star, RGO
    7809, on a 1986 parallax.
  - A row dropped as a duplicate takes its measurements with it, even when
    its parallax is the most precise one going (GJ 229 B, for one).
  - A Kirkpatrick component inside 10 pc that Reylé lists only under its
    sibling's or its system's row is dropped as a duplicate, which loses
    2MASSW J0036159+182110 B, L 403-31 B and one of 2MASS J0939-2448 AB.
  - Some ultracool objects and planets appear twice under different names.
  - SIMBAD quotes Gaia's proper motions and RVs with rounded errors, which
    often come out smaller than the errors taken from Gaia directly. So about
    half the rows credit `pm_src` to `simbad`, and those are nearly all Gaia
    values (check `pm_ref`). About 30% credit `rv_src` to `simbad`; about 70% of
    those are Gaia RVs and the rest are other surveys' measurements, which
    `rv_ref` names.
  - SIMBAD white dwarf and brown dwarf *candidates* without a spectral type
    are typed `star` (about 190), and L0–L2 count as brown dwarfs.
  - 14 census objects with no Gaia ID of their own (13 brown dwarfs and an
    M7 star) don't pick one up from the UltracoolSheet row that names them.

`scripts/gaia_radius.py` and `scripts/compare_10pc.py` are standalone scripts: a raw Gaia DR3
radius pull and a Gaia-vs-10-pc-census comparison.

## Tests

```
uv run pytest
```

Unit tests run on synthetic fixtures. Acceptance tests read the built files and
skip if there aren't any.
