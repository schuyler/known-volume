# known-volume

It builds a database of the known stars, brown dwarfs, white dwarfs and
exoplanets within 200 parsecs of the Sun, one row per object, plus the stars
beyond 200 pc bright enough to be seen from inside that sphere, flagged as
such.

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

- `known_volume_200pc.parquet`: the objects, 3.4 million rows (3,317,067
  stars, 108,154 white dwarfs, 2,426 planets and 1,611 brown dwarfs), 478 MB.
  2,110,408 of them lie within 200 pc (2,018,850 stars, 87,522 white dwarfs,
  2,426 planets and 1,610 brown dwarfs) and 1,318,850 beyond it, with
  `outer_shell` true (1,298,217 stars, 20,632 white dwarfs and a brown dwarf)
- `known_volume_200pc_members.parquet`: every source row considered, which
  object it ended up in, and why it was dropped if it was
- `known_volume_200pc_exceptions.parquet`: catalogue conflicts the build
  couldn't settle on its own, for a human to look at
- `known_volume_200pc.duckdb`: the same three tables as `objects`,
  `members` and `exceptions`, 1.2 GB

```
uv run python -c "import duckdb; print(duckdb.connect('db/known_volume_200pc.duckdb').sql(
    'select name, type, distance_pc, spt from objects order by distance_pc limit 5'))"
```

(The `duckdb` CLI works too if you have one installed, as long as its version
matches the Python package's.)

Raw catalogue downloads are cached under `data/raw/`; delete a file there to
refetch it. That covers the bulk SIMBAD table, and also the SIMBAD name and
hierarchy lookups (`resolved_*`, `children_*`), the Gaia by-ID query, the
outer shells' Gaia rows (`gaia_shells_*`) and their SIMBAD records
(`simbad_shell_*`), whose file names end in a hash of what they asked for, so
a build whose inputs change fetches them afresh (and leaves the old file
behind for you to delete). `hip2_neighbours.parquet` is Gaia's table of which
Gaia source each Hipparcos star is. With everything cached, a rebuild takes
about 19 minutes and sends nothing to any archive.

The Gaia rows beyond 100 pc (see How it works) come from the
[GAVO Data Center](https://dc.g-vo.org/)'s TAP service in five parallax bins,
cached as `data/raw/gaia_band_<lo>_<hi>.parquet`. Fetching them is most of a
cold build of the 200 pc volume. On a quiet night it took about an hour and a half, but GAVO runs
jobs in a queue shared with everyone else, and one bin once sat there for over
five hours. The build checks each job every 10 minutes and prints the job's
URL when it submits it, so if the build dies while a job is still queued or
running, you can fetch the result by hand once it's done and save it as that
bin's file rather than go to the back of the queue again.

The outer shells (see How it works) come from the [ESA Gaia
archive](https://gea.esac.esa.int/archive/), which needs an account: put its
username on the first line of `.gaia-credentials` in the repo root and its
password on the second (the file is gitignored). The shell rows take minutes
there, but naming them takes one SIMBAD query per 1,000 stars, and a cold
fetch of the shells, with the 200 pc caches already warm, took 1 hour 43
minutes, about 80 of them SIMBAD.

## Viewer

There's a browser viewer for the built database:

```
uv run python scripts/export_viewer.py
uv run python -m http.server -d viewer
```

Then open http://localhost:8000. The export reads `db/known_volume_200pc.parquet`
and its `_members` table, keeps the stars, brown dwarfs and white dwarfs (planets
are drawn as circles around their hosts), and writes 184 MB in 3,608 files to
`viewer/data/`, so rerun it after a build. At startup the page loads
`meta.json` and, from `bands/`, the manifest and `layer.bin`: 2.7 MB in all.
It fetches the rest of `bands/` as the camera needs it, a file of `labels/` when
it needs to show an object's name, and the search files the first time the
search box gets focus. A band file, label shard or search file whose fetch
fails is tried again the next time the page needs it, but not within a second
of the failure. The page pulls three.js from jsDelivr, so it needs an internet
connection.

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
known-volume commit it was run from. It doesn't run the export. GitHub Pages
caches every file for 10 minutes and doesn't let you change that, so the page
guards against mixing files. The manifest carries a format version and an
export id (the UTC time of the export). The page always revalidates the
manifest, fetches every other data file with `?v=<export id>` so it can't get
one from an older export out of the cache, and, if the manifest's format
version isn't the one it reads, shows a message asking for a reload in a few
minutes and draws nothing. `FORMAT_VERSION` in `scripts/export_viewer.py` and
`viewer/main.js` must match; bump both when a data format changes. Either
order of deploying the two then shows that message for a while; deploy the
data first, so it lasts only until the Pages workflow publishes the code. A
page left open across a data deploy isn't protected: what it fetches after the
deploy may come from the new export.

`bands/` holds the stars cut up for loading on demand, 83 MB in 2,766 files;
from the default starting view at the default settings the page needs 37 of
them. Stars go into 14 bands 1.5 mag wide in
absolute G, each on its own grid of cubic blocks centred on Sol. A band's block
side is the largest power-of-two multiple of 40 pc no bigger than the distance
at which its brightest stars still reach magnitude 15, and never under 40 pc.
So the nine brightest bands are one file each, everything from absolute G 10.5
on sits in 40 pc cells, and from 12.0 on it's one open-ended band (its `faint`
edge in the manifest is null). Stars beyond 200 pc are filed like any other,
by their absolute G. Brown dwarfs, white dwarfs, planet hosts and
objects with no magnitude go in `layer.bin`, which is always loaded, except
that no star beyond 200 pc goes there unless it has no magnitude: the 20,632
white dwarfs out there would add half a megabyte to a layer that holds 100,877
objects in 2.5 MB. A system's
members, and objects that sit at exactly the same position, travel as one unit:
if any of them belongs in the layer they all go there (about 7,300 ordinary
stars ride along that way), and otherwise they're all filed in the band and
block of the brightest. So whenever one of them is loaded, the rest are too.
A band file loads once its block comes within the distance from the camera at which the band's brightest stars reach the cutoff
magnitude, and within the view range of the centre object; nothing is
unloaded. `manifest.json` lists each band's edges and block side, and its
files (`<band>/<i>_<j>_<k>.bin`, centred on side × (i, j, k)) with their
counts. Every file holds 25 bytes per
object, little-endian, column by column: every object's xyz in pc relative to
the block centre (to Sol in the layer), then every BP−RP, then every absolute
G, all float32; then every object's id as uint32; then every type as uint8.

An object's id is its position in the order of file (the layer, then the band
files in manifest order), then system, so each file holds one run of
consecutive ids and a system's members are consecutive. The page finds an
object's file by looking its id up in the manifest's counts.

`labels/` holds what a box shows beyond the point itself, in 837 shards of
consecutive ids, each cut at a system boundary to hold about 4,096 objects (the
largest is 127 kB, all of them 72 MB). A shard is little-endian, column by column: every object's
Gaia DR3 source ID (uint64, 0 unless its name is "Gaia DR3" and the ID), its
primary's id (int32, −1 for none), its spectral type and tag (uint16 and uint8,
indexes into tables in `meta.json`), whether it's an outer shell star (uint8,
0 or 1), then the displayed names, newline-separated
and empty for the objects named by their Gaia DR3 ID, then each object's other
names as the box shows them, ", "-separated, one line per object and empty for
most. Whenever the page needs a label, it fetches the
shard, so a box always shows a whole system.

`search.json` is a JSON array of `[id, name, alternate names]`, one row per
object with a searchable name of its own, other names or planets, in the order
search ranks them: 756,132 rows, 25.0 MB (8.7 MB gzipped). Planet names come
from `meta.json`. Gaia designations aren't in it. `search-first.json` holds the
rows most searches are after, in the same order and format: the first 20,000,
plus every object within 20 pc of Sol and every planet host, which brings in
Proxima, Barnard's star and TRAPPIST-1. That's 24,591 rows, 285 kB gzipped.
The page fetches it first, so search works within a moment on a slow
connection, then fetches `search.json` and searches that instead; an open
result list updates when it arrives.

The page draws every star, brown dwarf and white dwarf in the database, 3.4
million points out to 6,669 pc, in galactic coordinates with Sol at the origin.
The camera can't leave the 200 pc sphere: zooming out stops at its surface,
and orbiting or panning near the edge slides along it, so every view is from
somewhere the sky is complete. The stars beyond are the backdrop. They're
drawn, clickable and searchable like any other, but only the bright ones are
there (see How it works), so the sky thins as you look outward from the edge.
Drag to rotate, right-drag or shift-drag to pan, scroll to zoom. On the
keyboard, holding an arrow key turns the view at a steady 60° a second
(Cmd-arrows do nothing, since macOS loses the key's release while Cmd is
down), and Page Up/Down zoom; a notch of the scroll
wheel zooms about as much as a Page Up, and a trackpad pinch zooms at a quarter
of the scroll rate. When a slider has focus, the arrow keys and Page Up/Down
move the slider instead of the camera; click the sky to give them back. The
closest you can get is 0.05 AU from whatever you're orbiting, close enough to
see the orbits of the tightest planetary systems.
The scale bar at the bottom right shows a round length (in AU under a tenth of a
light-year, light-years above) at the distance of whatever you're orbiting. In
a window narrower than about 700 pixels it moves up above the search box.
Double-click a point and the view glides over to orbit it, close enough to
frame its system's circles and the orbits of every member's planets (see
below), or from 1 ly away if it has neither. The camera can't leave the
200 pc sphere, so for a star beyond it the view glides to the nearest point of
the sphere instead, stopping 1 pc inside the edge, facing the star with Sol
directly behind. Orbiting there pivots on a point 1 pc past the edge on the line
to the star, not on the star, and swings about 60° either way before the edge
gets in the way. A drag or arrow key during a glide does nothing until it ends.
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
object's own name after it in brackets. Gaia designations are the exception:
they aren't searchable, even where one is the name the viewer shows. Survey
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
if you'd double-clicked, once the result's band file and label shard have
arrived if they hadn't already. Escape clears it.

Below that, in a box of its own, the view range slider hides everything
farther than a given distance from the object in the top box, from 10 ly
through 1,318 ly (404 pc, just past the width of the volume the camera flies
in) to "all". It's logarithmic, so half its travel covers the nearest 116 ly or so.
Hidden objects can't be clicked. The setting isn't saved; every visit starts at
"all".

The box at the top of the screen names the last thing you double-clicked or
searched for (Sol to begin with) and, unless it's Sol, how far it is from Sol.
Click a point (if several sit under the cursor, the brightest wins) and a box
like it appears beside the point, tied to it by a line, with the distance from
the object in the top box; click empty sky to close it. Each box gives the
name, then the object's other names after "also", then one line with "Variable" or "Binary" if the name comes from one of
those catalogues, the spectral type in words with its class (or, failing that,
the type as well when it's not an ordinary star and the spectral type doesn't
say so, as with a brown dwarf typed M9), the magnitude, G or failing that V, and
a rough distance (in AU under a tenth of a light-year), then any planets. The
top box gives the absolute magnitude ("Abs. mag."); the clicked object's box
gives the apparent one ("Mag.") as seen from the object in the top box, so
centred on α Cen, Sol shows as Mag. 0.2. (That's G; the familiar 0.5 is V.) Where several objects share a position, they're all listed.

The other names come from the catalogues and SIMBAD records the build matched,
in this order: proper names, Bayer and Flamsteed designations, variable star
names, GJ, HD and HR, then the old nearby-star catalogues named after their
observers (Wolf, Ross, Lalande, Lacaille, Groombridge, and Luyten's LHS, LTT,
NLTT, LP and L). Anything else (HIP, BD, 2MASS and so on) shows only when the
object has no name of those kinds, counting the one it's shown under; so
Lalande 21185 reads "also GJ 411, HD 95735", and HD 39082 gets no line, though
it's HIP 27573. Gaia IDs never show there. 15,456 objects have such a line.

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
alone. An object known only by its Gaia DR3 source ID shows it in the label as
"Gaia DR3 n".

All the members of a system sit at one distance, that of the member with the
most precise parallax. Companions' separate parallaxes would otherwise scatter
them along the line of sight by far more than their real separation (a median
of about 70,000 AU, against about 400 AU on the sky), so this way a pair shows
up as a pair once you zoom in close. It does mean a companion's distance is its
system's: Rigel Kentaurus and Toliman (α Cen A and B) sit at Proxima's 4.2 ly.

While the top box shows any member of a system, each of its companions gets a
faint grey circle around the system's brightest member, through the companion
and facing Sol. Other systems' circles aren't drawn. Don't read it as the orbit: the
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
Instead, each planet with a known semi-major axis (2,408 of them) gets a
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
The cutoff goes up to 15, which keeps the band files to fetch from Sol at 244
of 2,766. From Sol, a cutoff of 12, 14 and 15 takes 14, 116 and 244 files, 18.4,
34.5 and 44.3 MB. Your settings are saved in the browser; Reset puts back the defaults
from `viewer/main.js`.
Where Gaia has no G (Sirius, Vega and most of the other bright stars), the
magnitude comes from V instead. Where there's no BP−RP, the colour is a rough
guess from the spectral class letter. Objects with neither colour nor spectral
type, about 61,500 of them, nearly all stars, come out grey. Objects with
no magnitude at all (3,460: 2,780 stars, 676 brown dwarfs and 4 white dwarfs)
aren't drawn unless they're highlighted, in the top box, or companions of a
primary in the top box.

The three buttons at the top right highlight brown dwarfs, white dwarfs and
planet hosts, so they stand out from the stars around them. A highlighted
object is drawn however faint it is, at no less than the floor brightness, in
its natural colour inside a ring in its button's colour (magenta, green, or the
planet circles' cyan). The point is at least 10 px across so the ring shows at
any distance, and can be clicked. A brown or white dwarf that hosts planets gets
the cyan ring when planet hosts are on. From Sol, even at a cutoff of 15, every one of the 1,610 brown dwarfs
and all but about 610 of the 87,522 white dwarfs inside 200 pc are too faint
to see, so this is the way to see them. The 20,632 white dwarfs beyond 200 pc
aren't in the layer, so the highlight rings one only once its band file has
loaded. The buttons start off on every visit and Reset leaves them alone.

The Sun has no Gaia photometry or spectral type in the database, so the export
hardcodes them: BP−RP 0.82 and M_G 4.67 from Casagrande & VandenBerg (2018),
and G2V.

## What's in a row

Position (`ra`, `dec`), `parallax` and `distance_pc`, proper motion and
radial velocity, Gaia `gmag`/`bp_rp`, `vmag`, spectral type, a `type` of
`star`, `brown_dwarf`, `white_dwarf` or `planet`, `outer_shell` (true for the
stars beyond 200 pc), a `system_id` grouping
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
- `kepler3_assumed_mass`: the same, with a 1 M☉ host because NASA gives no
  stellar mass, so a lighter host's true period is longer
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
| `gaia_dr3` | Gaia DR3 (Gaia Collaboration, Vallenari et al. 2023, A&A 674, A1): by ID from the Gaia archive, from 100 to 200 pc from the GAVO Data Center's `gaia.dr3lite`, and beyond 200 pc from the Gaia archive |
| `nasa` | NASA Exoplanet Archive, Planetary Systems Composite Parameters |
| `simbad` | SIMBAD (Wenger et al. 2000, A&AS 143, 9) |

El-Badry, Rix & Heintz (2021, MNRAS 506, 2269) supply wide-binary pairs for
grouping systems, and nothing else. Rybizki et al. (2022, MNRAS 510, 2597, "A
classifier for spurious astrometric solutions in Gaia EDR3") supply the
`fidelity_v2` score that decides which Gaia sources beyond 100 pc get in,
from GAVO's `gedr3spur.main` out to 200 pc and from the Gaia archive's
`external.gaiaedr3_spurious` beyond; the score stays in the raw cache, not the
database. The Gaia archive's `gaiadr3.hipparcos2_best_neighbour` says which
Gaia source each Hipparcos star is. The key `sun` marks the Sun's hand-written values. A `type_src` of
`default` means no rule fired and the object was called a star, which is the
case for most of the GCNS and the Gaia rows beyond it.

## How it works

Inside 100 pc the GCNS is the backbone. Inside 10 pc the Reylé census rows
*are* the objects, and inside 20 pc the Kirkpatrick census rows are. Other catalogues
attach to those by Gaia ID or HIP number (UltracoolSheet rows and Kirkpatrick
leaves also by name, ignoring whitespace, and Hipparcos stars
through SIMBAD's Gaia ID), never by position. Position decides only what
happens to an UltracoolSheet, GCNS-missing or Hipparcos row inside 20 pc, or
a Kirkpatrick leaf inside 10 pc, that attaches to nothing. An UltracoolSheet,
GCNS-missing or Hipparcos row whose only parallax is from Hipparcos is
dropped, because most of those turn out to be bad solutions. Otherwise the
row is dropped as a duplicate if any other row
lies within 2′ of it (for a Kirkpatrick leaf, any Reylé row), and kept if
not. Rows with a parallax under 10 mas don't count here: a duplicate of
something inside 20 pc isn't measured five times farther away, and the
1.8 million Gaia stars beyond 100 pc would otherwise land within 2′ of a
real nearby object every so often. On the current catalogues 2′ sits in a
wide empty band: every row dropped this way is within about 75″ of a row it
was tested against, and every row kept is at least 236″ from all of them. A non-census row left
unattached gets an identity from its Gaia ID, or failing that from resolving
its name through
SIMBAD, or failing that from its own catalogue name (`ucs:...`,
`gcns_missing:...`). Components that a catalogue lists separately stay
separate rows. Systems come from groupings the catalogues publish, including the GCNS and
El-Badry wide-binary pairs; nothing infers co-motion. Those wide pairs are
statistical matches, though, and a few of them put stars well apart along the
line of sight, so a wide pair is dropped when its two parallaxes differ by more
than 5σ *and* by more than 1 pc in distance. That cuts about 890 of 128,000
links. Without it HD 83096, for one, picks up a pair 2.4 ly away on the sky and
1.6 pc nearer. Systems a catalogue declares outright keep all their members,
since a disagreeing parallax there is more likely a bad one.

The GCNS pairs have a catch of their own. Bound pairs it flags as part of a
multiple, rather than as a binary, include co-moving cluster members, and
those chain: η Chamaeleontis would come out with 12 of its cluster siblings
as companions. So a multiple-flagged GCNS pair is kept only if it's closer
than 10,000 au on the sky or its two names differ only by a component suffix
("HD 1234" and "HD 1234 B"). That breaks up η Cha and drops 86 other wide
links inside 100 pc.

Beyond 100 pc, out to 200, the backbone is Gaia DR3 itself: every source with
a parallax of 5 to 10 mas, parallax over error at least 5, and `fidelity_v2`
over 0.5. Gaia's catalogue at those distances carries a lot of spurious
astrometric solutions, most of all toward the galactic plane, and
`fidelity_v2` is Rybizki et al.'s classifier score for telling them from real
stars. A source that's a GCNS member is left out of these rows, so GCNS
members keep only GCNS values. The other catalogues (Hipparcos, the
UltracoolSheet, El-Badry's pairs, NASA's planets) come in out to 200 pc as
well, and SIMBAD records come from its bulk Gaia DR3 ID join down to 5 mas.
All told, 483,536 stars, brown dwarfs and white dwarfs inside 200 pc carry a
name other than a Gaia designation, 480,393 of them from SIMBAD. The
bulk records also carry most `HIP n` names, so those don't need a lookup of
their own.

Apart from the outer shells (below), everything in `objects` lies within 200 pc. The 100 pc sphere is
`distance_pc <= 100`: 306,086 objects. The GCNS goes a bit past 100 pc,
since it selects on a distance estimate rather than on parallax, so 29,046 of
the 1,804,322 objects beyond 100 pc take their distance from a GCNS member;
1,774,102 take it from Gaia DR3, and the rest from Hipparcos, the
UltracoolSheet and one from Kirkpatrick.

The outer shells are rows for the stars beyond 200 pc that the viewer needs
to draw the sky from inside the 200 pc sphere, where a star can be as near as
D − 200 pc. A star is admitted if it would reach its shell's limiting magnitude
from the nearest point of the sphere: G + 5 log10(1 − 0.2ϖ) ≤ m, with ϖ in mas.
The shells are 200 to 240 pc at m = 15 (the viewer's faintest cutoff, so the
sky just outside the edge is as full as the slider can ask for) and everything
beyond at m = 7.5, which takes in every naked-eye star with a usable parallax.
That's 1,196,222 rows from 200 to 240 pc and 122,628 beyond, out to 6,669 pc.
The shells are the most generous set whose load from Sol stays within 20 MB at
a cutoff of 12 and 45 MB at 15 (see Viewer). The shell sources are Gaia DR3 sources with a
parallax over error of at least 5 and `fidelity_v2` over 0.5 or G under 6.5
(a few naked-eye stars score low on fidelity), plus, for bright stars that Gaia
has no usable parallax for, Hipparcos rows with parallax over error at least 5
(234 of them, Rigel and Deneb among them) admitted on Hp. A Hipparcos star is
skipped if the 200 pc volume or a shell Gaia row already stands for it. Shell
rows get their SIMBAD names by identifier (`Gaia DR3 n` or `HIP n`), and 272,559
of them carry a name other than a Gaia designation. They're built on their own
path, after the 200 pc objects are final, so those rows come out exactly as they
would without the shells. Each shell star is its own system: the catalogues that
group systems and the planet archive are only matched inside 200 pc.

## Notes

- **The code talks to the CfA mirrors** (`vizier.cfa.harvard.edu`,
  `simbad.cfa.harvard.edu`), because CDS itself is unreachable from the
  network this runs on. The hostnames are constants in `scripts/sources.py` and
  `scripts/simbad.py`.
- **A cold build is slow.** The GAVO fetch takes hours (see Usage). After
  that, resolving about 26,000 names through SIMBAD in 100-name scripts took
  14 minutes, and the shells took 1 hour 43 minutes, about 80 of them SIMBAD,
  though that depends on how the server feels that day. SIMBAD at
  CfA throws the occasional 503; the build retries.
- **The exceptions file is meant to be read.** It lists Kirkpatrick leaves
  inside 10 pc dropped for lying within 2′ of a Reylé row (nearly all are
  Reylé objects under other identifiers), GCNS stars inside 20 pc that match no
  census row, NASA planets whose host wasn't found, and so on. 4,068 of the
  4,726 rows are `host_not_found` planets, nearly all because the host lies
  beyond 200 pc, but a handful are nearby (nu Oct A b at 21 pc, for one); their distances (`sy_dist`) are in the NASA archive.
- **Known gaps:**
  - Positions mix epochs.
  - Inside 20 pc, an object missing from both censuses and from GCNS is left
    out if it lies within 2′ of any other row inside 100 pc or its only
    parallax is from Hipparcos. Everything else is kept, including one
    doubtful star, RGO 7809, on a 1986 parallax.
  - A row dropped as a duplicate takes its measurements with it, even when
    its parallax is the most precise one going (GJ 229 B, for one).
  - A Kirkpatrick component inside 10 pc that Reylé lists only under its
    sibling's or its system's row is dropped as a duplicate, which loses
    2MASSW J0036159+182110 B, L 403-31 B and one of 2MASS J0939-2448 AB.
  - Some ultracool objects and planets appear twice under different names.
  - A star can sit in the database twice across the 200 pc edge or within the
    shells. 28 inner objects known only by a SIMBAD or Hipparcos name (HD
    129632, HD 39852) have a shell Gaia row within 5″ and 1.5 mag (30
    pairs), and 11
    Hipparcos shell rows (Heka, at 337 pc, and λ Ori X-3's Gaia row at 386 pc,
    0.05″ apart) have one too. The shell dedup matches by identifier, not
    position. Most of the other 3,305 pairs of a shell row and an inner row
    within 5″ and 1.5 mag are two Gaia sources with discrepant parallaxes, as for Gaia
    doubles inside 200 pc.
  - Beyond 100 pc, an object known only by a SIMBAD, UltracoolSheet or
    Hipparcos name, whose SIMBAD record has no single Gaia DR3 ID, can be the
    same star as one of the Gaia rows, and nothing catches it. Of the 1,111
    such objects, 284 lie within 2′ of a Gaia row beyond 100 pc.
  - SIMBAD quotes Gaia's proper motions and RVs with rounded errors, which
    often come out smaller than the errors taken from Gaia directly. So inside
    100 pc about half the rows credit `pm_src` to `simbad`, and those are
    nearly all Gaia values (check `pm_ref`). About 30% credit `rv_src` to `simbad`; about 70% of
    those are Gaia RVs and the rest are other surveys' measurements, which
    `rv_ref` names.
  - SIMBAD brown dwarf *candidates* (`BD?`) without a spectral type are
    typed `star` (55, 30 of them inside 100 pc): their median absolute G is
    two magnitudes brighter than that of SIMBAD's confirmed brown dwarfs, so
    the candidacy looks weak. SIMBAD's white dwarf candidates (`WD?`) count as white
    dwarfs. L0–L2 count as brown dwarfs.
  - 14 census objects with no Gaia ID of their own (13 brown dwarfs and an
    M7 star) don't pick one up from the UltracoolSheet row that names them.
  - Stars beyond 200 pc have no planets and no companions: NASA's planets
    whose hosts lie out there are left out (4,067 planets whose host isn't in the database, nearly all
    beyond 200 pc), and
    El-Badry's pairs are only fetched inside 200 pc.
  - Only the bright stars beyond 200 pc are there, by design, so the sky
    thins outward and a faint star out there is simply absent.
  - 119 naked-eye stars (Hipparcos Hp under 6.5) have no parallax with an
    error under 20% in Gaia or Hipparcos, and aren't in the database. Alnilam
    and Aludra are two. Orion's belt has a hole in it.
  - μ¹ Scorpii and HIP 90098 are missing: the 200 pc build adopts a Gaia parallax
    with an error over 20% in preference to Hipparcos's, so neither the
    volume nor the shells take them.
  - 35 of the Hipparcos shell rows have no V magnitude in SIMBAD, mostly
    double-star entries, so they have no magnitude and aren't drawn unless
    they're the centre.

`scripts/gaia_radius.py` and `scripts/compare_10pc.py` are standalone scripts: a raw Gaia DR3
radius pull and a Gaia-vs-10-pc-census comparison.

## Tests

```
uv run pytest
```

Unit tests run on synthetic fixtures. Acceptance tests read the built files and
skip if there aren't any.
