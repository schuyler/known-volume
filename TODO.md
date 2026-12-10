# TODO

## Database

- **Put the Sun's photometry in the build.** `merge.sun_row()` should carry
  gmag −26.90, bp_rp 0.82 and spt G2V, with `*_src` set to `sun`. The viewer
  export could then drop its hardcoded Sun constants and get absolute G by
  treating the Sun's distance as 1 AU, which works out to the same 4.67. This
  needs a full rebuild.
- **Duplicate planets.** Eight planets appear twice, once as an
  UltracoolSheet object and once as a NASA planet attached to a different
  SIMBAD target: AB Pic b, WD 0806-661 b, b Cen AB b, HIP 99770 b, 2MASS
  J2236+4751 b, VHS 1256-1257 b, 2MASS J0122-2439 b and 2MASS J2126-8140.
  Each should be one object.
- **Duplicate ultracool objects.** UltracoolSheet rows at 20–100 pc that are a
  Kirkpatrick object under another name stay separate rows, e.g. PSO
  J243.9421+67.2075 and CWISE J161546.07+671227.4.
- **Luhman 16 twice.** "WISE J1049-5319AB" and "Luhman 16" are the same
  system, 6.5 ly away, as two rows.
- **Doubled spaces in names.** Main names keep SIMBAD's padding ("Wolf  489",
  "CD-32  5613"); `display_name` should collapse spaces as the alternate
  names already do.
- **"wd" label.** G 203-47 B's spectral type is the literal "wd", which
  `readable_spt` doesn't parse, so the label shows it raw; it should read
  "White dwarf".
- **Gaia IDs for 14 census objects.** Thirteen brown dwarfs and an M7 star in the
  census have no Gaia ID of their own and don't adopt the one on the
  UltracoolSheet row that names them (e.g. WISEPC J004928.48+044100.1), so
  they miss their Gaia astrometry. A census object with no Gaia ID should take
  a name-joined row's.
- **SIMBAD-rounded proper motions.** SIMBAD quotes Gaia proper motions with
  rounded errors, which come out smaller, so about 172k rows credit `pm_src`
  to `simbad` for what are Gaia values. Either count equal-after-rounding as a
  tie that Gaia wins, or skip SIMBAD values that cite the Gaia catalogue.
- **Clusters chained into one system.** `group_systems` joins pairwise links
  transitively, so co-moving cluster members that pass a wide-binary test
  merge into one system: η Chamaeleontis comes out with 12 companions
  (EG–EQ Cha, RECX 17, HD 75505), all η Cha cluster siblings. SIMBAD lists
  η Cha as a single star in the cluster Mamajek 1. The chain is 14 GCNS
  pairs (bound, flagged multiple rather than binary) at 12,862–141,568 au;
  El-Badry pairs can't chain, since that catalogue keeps only isolated
  pairs. It's the only GCNS-linked group bigger than four, and nothing past
  100 pc chains with the current sources. Fix: drop GCNS multiple-flag
  pairs unless the two names share a base and differ by component suffix
  (the primary needn't carry "A"), or the pair is closer than 10,000 au.
  That breaks η Cha into singles and takes the groups from 431 triples and
  21 quadruples to 381 and 11.
- **Published radii.** Gaia DR3's own stellar radii (FLAME, GSP-Phot), fetched
  by Gaia ID, would beat estimates from photometry for ordinary stars, though
  not for the coolest giants.

## Going bigger

- **Bigger volume.** Gaia DR3 has 3.6 million sources with parallax ≥ 5 mas
  and parallax over error ≥ 5, and 8.8 million at 300 pc, against 542k at
  100 pc (GCNS keeps about 302k of those). Counting the spurious ones by
  their negative-parallax mirror, scaled to match GCNS at 100 pc, leaves
  about 2.3 million real objects at 200 pc and 6.6 million at 300 pc.
  Counts grow slower than r³ because the disk's density falls by e every
  300 pc or so from the midplane, and because Gaia loses faint stars with
  distance. GCNS goes only a little past 100 pc, so a bigger volume needs its
  own quality cuts against the spurious sources that crowd the galactic plane,
  and names from catalogue cross-matches: resolving the ~39,000 names the
  build looks up already takes 30 to 90 minutes.
- **Flyable region with outer shells.** A complete inner volume (radius
  R_fly, 200 pc say) that the camera can fly through, wrapped in concentric
  shells of brighter stars that it can't.
  - Outer-shell stars get the same treatment as inner ones: clickable,
    searchable, a centre box and labels, and the camera turns to face
    one when it's chosen. But the camera never glides to them.
  - Zoom-out is clamped so the camera stays within R_fly. What an outer
    star needs is set by where the camera can be, not by which stars it
    can glide to. Without the clamp, orbiting out from an edge star would
    carry the camera past R_fly.
  - From anywhere the camera can go, a star at distance D shows at the
    slider's M_LIM if M ≤ M_LIM + 5 − 5 log10(D − R_fly). Every star beyond
    R_fly brighter than G = M_LIM passes, so using the slider cap here is
    out of the question. Counted in Gaia DR3 (poe ≥ 5) for R_fly 200: 473k
    stars at M_LIM 8, 1.59M at 10, 6.0M at 12, 45M at 15. At 15 the
    200–250 pc shell alone is 1.93M, essentially every real star there,
    because from a camera at the edge those stars are close.
  - So each shell gets its own M_LIM, falling outward. Measured for
    R_fly 200 (the 200 pc volume itself is about 2.3M real objects):

    | Shells (pc @ M_LIM) | Stars |
    |---|---|
    | 200–300 @ 12, 300–500 @ 10, beyond @ 8 | 1.86M |
    | 200–250 @ 12, 250–400 @ 10, beyond @ 8 | 1.52M |
    | 200–300 @ 11, 300–500 @ 9, beyond @ 8 | 1.28M |
    | 200–300 @ 10, beyond @ 8 | 0.90M |

    Past a shell's M_LIM, raising the slider adds nothing in that shell,
    so looking outward from near the edge the sky is thinner than the
    slider promises. Shells fit the band files: each band's grid just
    stops at the radius its shells allow.
  - There's no geometric limit to how far a bright star shows: the most
    luminous (M_G −7 to −9) would reach G 12 from 60–150 kpc, so in
    practice dust sets it, at a few kpc in the plane. Past 1 kpc the
    M_LIM 8 backdrop is only 5.5k stars. Every naked-eye star (V < 6.5,
    about 8,900 in SIMBAD) comes along. Another 0.77M stars brighter than
    G 14 have no usable parallax, mostly distant giants or bad astrometry.
  - G is observed, so its extinction is right as seen from Sol and
    slightly off elsewhere in the region. The Milky Way's glow behind the
    points comes from the Skybox below.
- **Magnitude bands on their own grids.** Millions of stars need loading on
  demand, from plain files on a CDN with no server. From a camera at
  distance d, a star of absolute magnitude M can be drawn if
  M ≤ M_LIM + 5 − 5 log10(d / 1 pc); the brighter the star, the farther away
  it matters.
  - Storing the volume cell by cell (one file per cell, or one packed file
    of magnitude-sorted cells read by range) fails on request count: from
    Sol every cell holds some star bright enough to draw, so it takes one
    request per cell, 5,256 of them at 200 pc in 20 pc cells and 16,464 at
    300 pc, most for a few hundred bytes.
  - Instead, cut stars into bands 1.5 mag wide: each band's visibility radius
    is twice the next fainter one's. Each band gets its own grid of cubic
    blocks, with side the largest power-of-two multiple of 40 pc no bigger
    than the band's visibility radius at the slider cap. Bands visible from
    everywhere (about M ≤ 7 at 200 pc) are one file each. Everything fainter
    than about M 12–13.5 goes in one file per 40 pc cell, fetched only near
    the camera. A file is fetched when its block's nearest point is close
    enough for the band's bright edge.
  - The bands are independent, so the grids needn't nest: centre each on Sol
    (Sol sits near the corner of most nested blocks, so this should cut the
    initial view's requests; not yet measured), and let bright bands' grids
    reach past the flyable region to their visibility radius, which is the
    backdrop.
  - Modelled from the 100 pc luminosity function with the disk's falloff,
    ignoring Gaia's incompleteness:

    | | 200 pc | 300 pc |
    |---|---|---|
    | Files | ~1,700 | ~4,800 |
    | Requests from Sol, M_LIM 12 / 14 | ~85 / ~150 | ~90 / ~170 |
    | Fetched, M_LIM 12 / 14 | 14 / 19 MB | 34 / 47 MB |

    That's 1.5–2× the stars actually visible. About 90 requests is a floor:
    some 14 bands, each touching up to 8 blocks. Narrower bands cost more
    requests for the same bytes (0.5 mag: 250–450); blocks up to twice the
    visibility radius bring M_LIM 14 to about 100 requests but fetch 20–60%
    more. Over HTTP/2 at about 130 KB a request, per-request overhead is
    under 1%. Fetch bright bands first: a few big files put a recognisable
    sky up at once.
  - Separate files beat one file read by byte range. A range over a
    gzip-encoded response counts compressed bytes, so a range-read file must
    be served uncompressed from a host with Range support, and GitHub
    refuses files over 100 MB, which a packed file passes at 300 pc. Ranges
    could fetch exactly a cell's prefix (about 1.2× overfetch), so files cost
    about 1.5× the bytes, but they work on any static host with compression.
    Rebuilt binaries bloat git history, so deploy from a force-pushed orphan
    branch or to R2. GitHub Pages takes sites up to about 1 GB but won't
    serve Git LFS files from a branch.
  - One star per fixed-size record: block-relative float32 xyz, bp_rp,
    absolute G, type and global id, about 25 bytes. uint16 positions would
    be about 120 AU across a 40 pc block, too coarse for close binaries.
  - File a system's members with its primary, in the primary's band and
    block, so companions arrive with their primaries.
  - Centre the cut on the camera, which is where apparent magnitude is
    measured from, intersected with the view range around the centre object.
  - Each file becomes its own `Points` object at blockCentre − origin, so
    rebasing moves objects rather than rewriting every vertex, and positions
    lose less to float32 rounding than absolute float32 positions
    (about 1 AU at 100 pc).
  - The viewer indexes everything by row (primaries, planets, search,
    picking); with lazy loading those need stable global ids, and search
    needs its own index carrying each object's file number, so choosing a
    result can fetch its file and fly there. At 200 pc the search names alone are about
    8 MB, too much to load up front, so search needs splitting too: by
    prefix, or eager only for SIMBAD and catalogue names.
  - Brown dwarfs and white dwarfs are faint (mostly M_G 12–16 and beyond),
    so a magnitude cut drops them a few pc out; the nearest brown dwarfs
    are G 17–20, and most T and Y dwarfs have no G at all. The highlightable
    objects (brown dwarfs, white dwarfs and planet hosts) and the objects with no
    magnitude, which can't be sorted into a band, ship as a layer that's
    always loaded: about 23k objects at 100 pc, perhaps 100k (2.5 MB) at
    200 pc.
  - The limiting-magnitude slider stops at 15, the cap the blocks are sized
    for. The cut is on apparent magnitude, so close up everything nearby
    still loads. Stars visible from Sol, before overfetch:

    | M_LIM | 100 pc | 200 pc | 300 pc |
    |---|---|---|---|
    | 12 | 60k | 265k | 570k |
    | 14 | 111k | 490k | 1.16M |
    | 16 | 200k | 920k | 2.1M |

    At 300 pc the cap should drop to 14 (15 strains phones there); 15 suits
    200 pc.
  - Start at 100 pc: build band files from the current data and switch the
    viewer to them, checking against the viewer as it stands, before going
    bigger.

- **Code and data versions must match.** The page deploys on push and the
  data by `scripts/deploy_data.sh`, and GitHub Pages caches every file for 10
  minutes. So a visitor can get new code with old data, or a new manifest
  with old band files: just after a deploy, or whenever code is pushed
  before the data it reads. The viewer would then draw the wrong objects or
  fail to load. The export should write a format version into the manifest,
  and the viewer should check it on load and say the data is out of date
  rather than draw nonsense. Cache-busting file names (a hash in each path)
  would also fix the stale-band-file case, at the cost of a new path per
  export.

- **Dust clouds.** Inside 100 pc there's almost no dust, but a 250–300 pc
  region reaches the wall of the Local Bubble and the clouds on it: Taurus,
  Ophiuchus and the Pipe Nebula, Corona Australis, Lupus, Chamaeleon and
  Musca, the Coalsack (roughly 120–200 pc), and Perseus at about 300 pc.
  3D dust maps from Gaia could draw them in place: Leike et al. 2020 (a box
  about 740 pc across at 1–2 pc resolution) and Edenhofer et al. 2024 (to
  about 1.25 kpc). Rendered as volume or isosurfaces, they'd show the Bubble
  wall from inside the region, which the skybox can't. Check the cloud
  distances against the maps before quoting them.
- **Nebulae.** None lie inside 100 pc, but about a dozen are worth drawing in
  a 250–300 pc region, each as a textured billboard or small volume at its
  3D position, sized by its physical extent. Reflection nebulae: the
  Pleiades (~136 pc), the ρ Ophiuchi complex around ρ Oph and Antares
  (~130–170 pc), Corona Australis (NGC 6726/6727, ~150 pc), the Witch Head
  (IC 2118, lit by Rigel, ~250–300 pc), NGC 1333 in Perseus (~300 pc).
  Emission: ζ Ophiuchi's HII region (Sh 2-27, ~110–140 pc), the Vela
  supernova remnant (~290 pc), the near side of the Gum Nebula (~200 pc).
  Planetary nebulae: Sh 2-216 (~130 pc, large and faint) and the Helix
  (NGC 7293, ~200 pc), whose central stars are likely already points.
  Distances here are from memory; take positions and sizes from the
  literature.

## Viewer

- **Skybox.** The Milky Way's diffuse glow behind everything: millions of
  unresolved stars and the dust lanes, which points can't draw. A texture
  at infinity never shifts as the camera moves, which is right for the glow
  (mostly kpc away; the galactic centre moves a degree or two across a
  300 pc region) and wrong for stars: one at 1 kpc should swing up to 17°
  and brighten 0.8 mag as the camera crosses the region, 6° and 0.2 mag at
  3 kpc. So stars stay points, the backdrop included, and the skybox
  carries only the glow. NASA SVS's Deep Star Maps 2020 is public domain,
  equirectangular, and in galactic coordinates, which matches the viewer's
  frame, but it's the sky from the Sun with every star painted on, so the
  stars would show twice. Remove them at build time: median-filter a
  version of around 2048×1024, where a star covers a few pixels, or use a
  star-free layer if SVS publishes one. A glow-only image compresses well,
  likely under 1 MB as JPEG. It needs its own brightness setting against
  the points, and the brightest stars may leave halos that need masking.
- **Ring planet hosts instead of tinting them.** The Planet hosts button
  draws hosts in cyan in place of their BP−RP colour. That suits brown and
  white dwarfs, which are nearly all invisible otherwise, but 1,069 of the
  1,092 hosts are visible from Sol at a cutoff of 15 anyway, so for them the
  tint mostly throws away what kind of star each is. With the button on, a
  host should keep its own colour inside a thin cyan ring. Keep it behind the
  button: about 1,100 rings at once would clutter the sky.

- **Pointer to an off-screen Sol.** The gold ring only marks Sol when it's on
  screen. After a double-click frames a nearby system tightly, Sol is usually
  off-screen or behind the camera (from Sirius, until you've zoomed out to
  about 2 ly). A gold chevron at the screen edge, pointing toward Sol, would
  show the way home.

- **Look back after a glide.** After gliding to a new object, swing the camera
  smoothly around it until the previous centre sits in view behind it, so you
  can see where you came from. The orbit target stays on the new object.

- **Glide at constant speed.** Every glide takes `GLIDE_MS` (600 ms), however
  far it goes. Travelling at a constant speed instead would make farther
  stars take longer to reach, so distance reads as time. It would also give
  the loader time to fetch the band files near the destination before you
  arrive. A cross-volume trip of 200 pc would need a speed fast enough not to
  drag, and a hop of a few AU would be over in a frame, so it may need a floor
  and a cap on the duration.

- **Arrow keys rotate.** Plain arrows pan now (OrbitControls' key handling),
  and only Ctrl/Cmd/Shift+arrows rotate, by a fixed 2° step per keypress.
  Plain arrows should rotate instead.
- **Smooth key rotation.** Rotation by key jumps a step per keypress, at the
  keyboard's repeat rate. While an arrow is held, the camera should turn
  continuously at a steady angular speed, starting on keydown and stopping on
  keyup.

- **Smoother planet circles.** Orbit circles are 64-segment polygons, so up
  close to a large orbit, at the 0.05 AU minimum, the corners show.
- **Frame a companion's planets.** Double-clicking a primary frames its
  system's circles and its own planets, but not the planets of a companion,
  which can reach past the companion's circle.
- **Apparent magnitude in the label.** Both boxes show absolute G as "Mag".
  The centre box should say "Abs. mag." and the click label should show
  "Mag." as the apparent magnitude seen from the centre object, the point its
  distance is already measured from, so you can see, say, how bright Sol is
  from α Centauri (about 0.5). Leave it off where the distance is 0.
- **Brown dwarf label.** The label shows the readable spectral type in place
  of the object type, so BD+16 2708 Bb, a brown dwarf typed M9, reads only
  "Red dwarf (M9)". Keep the type when the spectral type doesn't name it.

- **Single stars with no magnitude.** 560 stars with no magnitude are
  neither planet hosts nor companions, so no highlight button covers them
  and they're drawn only when they're in the top box. You can reach one
  only by searching for its name. Some setting should draw them, so they
  can be found by browsing.
- **Circles around undrawn companions.** A companion with no magnitude
  isn't drawn unless its primary is in the top box, but its grey circle
  still is, so the circle runs through an empty spot. The one planet host
  with no magnitude gets planet circles around nothing when planet hosts are
  off. The track shader should skip a circle whose companion or host isn't
  drawn.
- **Highlight buttons on narrow screens.** On a phone the top box (top
  centre, up to 360 px wide) may overlap the highlight buttons at the top
  right. Untested; if it does, a media query could move them.
- **Companion circles only for the centred system.** Every system's grey
  companion circles draw all the time, wherever they're big enough to make
  out. Only the system in the top box should get them. A fourth button,
  "Multiple stars", beside the three highlight buttons, would bring back
  every system's circles. Still to settle: whether it also tints the
  members, like the other buttons. Planet circles aren't affected. This
  overlaps System links below, and mostly settles Circles around undrawn
  companions above.
- **Planets as points, and gaps in the circles.** Planets get no point of
  their own, only their cyan circle, and a companion sits on its grey circle
  where it's hard to pick out.
  - Each planet with a circle gets a point on it, at the smallest size
    (`STAR_PX`, no glow) and the floor brightness, in the planet tint.
    The catalogue has no orbital phase, so any spot will do. Use angle 0
    of the unit circle, the end of `axisU`, which `fillTracks` already
    computes. The point draws whenever its circle does (same view range
    and 2 px minimum), not by magnitude.
  - Planets aren't objects in the export, so their points come from the
    host's position plus `axisU`, filled alongside the circles: one extra
    `Points` for all 1,615, independent of the band files. Hosts are all
    in the layer.
  - Each circle gets a gap centred on its point, so the point stands
    clear: a planet's gap around angle 0, and a companion's slightly
    wider gap around the companion. A companion circle's angle 0 is
    already the companion, since `axisU` runs from primary to companion.
    So both kinds draw as a line strip from gap/2 to 2π − gap/2 instead
    of a closed loop, one geometry per kind.
  - Still to settle: whether the gap is a fixed angle (simplest, but a
    large circle up close gets a long gap and a small one a short one)
    or a fixed number of pixels, which the vertex shader would compute
    per frame from the circle's size on screen. Also whether clicking a
    planet's point selects anything; the host's label already lists its
    planets.
  - No-magnitude objects in the centred system: when any member of a
    system is in the top box, all its members with no magnitude draw at
    no less than the floor brightness. Today only the centre and, when
    the centre is the primary, its companions get the exemption floor;
    centred on a companion, its no-magnitude siblings and primary aren't
    drawn. The system is the primary and its companions (`primaryOf`,
    `companionsOf`), all filed together, so they're loaded together.
- **System links.** Draw members of a `system_id` as connected groups, so
  multiplicity is visible.

- **Pixel ratio.** Point sizes are fixed to the screen's pixel ratio at page
  load, so moving the window to a display with a different ratio sizes them
  wrong until reload.
- **Pinch zoom in Safari.** Untested. Two-finger scroll zooms either way.
