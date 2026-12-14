# TODO

## Database

- **Put the Sun's photometry in the build.** `merge.sun_row()` should carry
  gmag −26.90, bp_rp 0.82 and spt G2V, with `*_src` set to `sun`. The viewer
  export could then drop its hardcoded Sun constants and get absolute G by
  treating the Sun's distance as 1 AU, which works out to the same 4.67. This
  needs a full rebuild.
- **Duplicate planets.** Ten planets appear twice, once as an
  UltracoolSheet object and once as a NASA planet, mostly attached to a
  different SIMBAD target: AB Pic b, WD 0806-661 b, b Cen AB b, HIP 99770 b,
  2MASS J2236+4751 b, VHS 1256-1257 b, 2MASS J0122-2439 b and 2MASS
  J2126-8140; ROXs 42B b and 1RXS J1609 b sit on the same host under two
  names. Each should be one object.
- **Duplicate ultracool objects.** UltracoolSheet rows at 20–100 pc that are a
  Kirkpatrick object under another name stay separate rows, e.g. PSO
  J243.9421+67.2075 and CWISE J161546.07+671227.4.
- **Duplicate stars across the 200 pc edge and in the shells.** 28 inner
  objects (30 pairs) placed by a SIMBAD or Hipparcos name have a shell Gaia row within
  5″ and 1.5 mag (HD 129632, HD 39852), and 11 Hipparcos shell rows have a
  shell Gaia row (Heka and λ Ori X-3). The shell dedup goes by identifier, so
  it misses them. Each pair should be one object, kept on its better
  astrometry, as with the beyond-100 pc fallback objects.
- **Luhman 16 twice.** "WISE J1049-5319AB" and "Luhman 16" are the same
  system, 6.5 ly away, as two rows.
- **Gaia IDs for 14 census objects.** Thirteen brown dwarfs and an M7 star in the
  census have no Gaia ID of their own and don't adopt the one on the
  UltracoolSheet row that names them (e.g. WISEPC J004928.48+044100.1), so
  they miss their Gaia astrometry. A census object with no Gaia ID should take
  a name-joined row's.
- **SIMBAD-rounded proper motions.** SIMBAD quotes Gaia proper motions with
  rounded errors, which come out smaller, so about 460k rows (162k inside 100
  pc) credit `pm_src` to `simbad` for what are Gaia values. Either count
  equal-after-rounding as a tie that Gaia wins, or skip SIMBAD values that cite the Gaia catalogue.
- **Planets of shell stars.** NASA planets whose host is an outer shell star
  are dropped (`host_not_included`, 4,067 planets in all, whose hosts nearly all
  lie beyond 200 pc; 252 of them name a shell star's Gaia ID). Each one whose host is a shell
  row should be a planet row linked to it, so a host beyond 200 pc shows its
  planets. Their hosts would need to be in the layer, or the highlight to
  change.
- **Systems beyond 200 pc.** Shell stars are each their own system, because
  El-Badry's pairs are fetched only inside 200 pc. Pairs with both members
  in the shells should share a `system_id`, so a double-clicked shell binary
  shows its companion circle.
- **Naked-eye stars with no usable parallax.** 119 stars with Hp under 6.5
  have no parallax with an error under 20% in either Gaia or Hipparcos
  (Alnilam, Aludra), so they're missing, and Orion's belt has a hole. Each
  should be a row placed from a literature distance, with its source
  recorded. μ¹ Scorpii and HIP 90098 are missing for a different reason: the
  200 pc build adopts Gaia's unusable parallax over Hipparcos's. That
  changes rows inside 200 pc, so it waits for a rebuild that may.
- **Magnitudes for Hipparcos shell rows without V.** 35 of the 234 Hipparcos
  shell rows have no V in SIMBAD (mostly `**` double-star entries), so they
  have no magnitude and aren't drawn. Each should get one, with its source
  recorded.
- **Published radii.** Gaia DR3's own stellar radii (FLAME, GSP-Phot), fetched
  by Gaia ID, would beat estimates from photometry for ordinary stars, though
  not for the coolest giants.

## Going bigger

- **300 pc.** Gaia DR3 has 8.8 million sources at 300 pc with parallax over
  error ≥ 5. Counting the spurious ones by their negative-parallax mirror,
  scaled to match GCNS at 100 pc, leaves about 6.6 million real objects. The
  same method gave 2.3 million at 200 pc, where the `fidelity_v2` cut keeps
  2.1 million, so expect 300 pc to come in under 6.6 million too. Counts grow
  slower than r³ because the disk's density falls by e every 300 pc or so
  from the midplane, and because Gaia loses faint stars with distance. The
  Gaia band and the SIMBAD bulk join would go down to 3.33 mas; the 5–10 mas
  band, about 1.8 million rows, took about an hour and a half to fetch from GAVO on
  a quiet night. The outer shells already hold the stars from 200 to 240 pc
  that reach G_eff 15 (1,196,222 of them) and a 7.5 magnitude backdrop beyond,
  so a 300 pc volume would swap the shell rows inside 300 pc for complete
  ones and move the shells' inner edge.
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
    everywhere (M ≤ 6 at 200 pc) are one file each. Everything fainter
    than M 10.5 goes in one file per 40 pc cell, fetched only near
    the camera. A file is fetched when its block's nearest point is close
    enough for the band's bright edge.
  - The bands are independent, so the grids needn't nest: centre each on Sol
    (Sol sits near the corner of most nested blocks; from Sol, M_LIM 12 needs
    one file per band, 14 requests), and let bright bands' grids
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
    Measured at 200 pc with the outer shells (2,766 band files) from Sol at
    M_LIM 12 / 14 / 15: 14 / 116 / 244 band requests, 18.4 / 34.5 / 44.3 MB.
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
  - Brown dwarfs and white dwarfs are faint (mostly M_G 12–16 and beyond),
    so a magnitude cut drops them a few pc out; the nearest brown dwarfs
    are G 17–20, and most T and Y dwarfs have no G at all. The highlightable
    objects (brown dwarfs, white dwarfs and planet hosts) and the objects with no
    magnitude, which can't be sorted into a band, ship as a layer that's
    always loaded: about 23k objects at 100 pc, 100,877 (2.5 MB) at
    200 pc. Shell white dwarfs stay out of it (see Viewer).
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
  arrive. A cross-volume trip of 400 pc would need a speed fast enough not to
  drag, and a hop of a few AU would be over in a frame, so it may need a floor
  and a cap on the duration.

- **Single stars with no magnitude.** 2,351 stars with no magnitude are
  neither planet hosts nor companions, so no highlight button covers them
  and they're drawn only when they're in the top box. Search reaches the
  663 with a name; the other 1,688 are named only by their Gaia DR3 ID,
  which search leaves out, so nothing reaches them. Some setting should
  draw them, so they can be found by browsing.
- **View range out to the volume's edge.** The view range slider's last
  stop before "all" is about 99 pc, so ranges between 100 and 400 pc around
  the centre object can't be chosen. Its last finite stop should reach at
  least 400 pc, the diameter of the volume the camera flies in.
- **Shell white dwarfs in the highlight.** The 20,632 white dwarfs beyond
  200 pc are filed in band files, not the always-loaded layer (which would
  grow by about half a megabyte), so the white dwarf highlight rings one only
  once its band file has loaded. The highlight should ring them wherever
  they are, from Sol, with the layer inside its 2.6 MB budget.
- **First-search download.** The first focus on the search box fetches
  `search.json`, 25.0 MB (8.7 MB gzipped), 756,132 rows of which the outer
  shells are 272,559. The first search should be quick on a slow connection:
  split the index, or load the 200 pc names first and the shells' on demand.
- **Retry failed fetches.** A label shard or `search.json` whose fetch fails
  is never asked for again, so those labels stay empty, or search stays
  empty, until a reload. A failed fetch should be retried the next time it's
  needed.
- **Circles around undrawn companions.** Centred on one companion, a sibling
  with no magnitude isn't drawn but its grey circle is, so the circle runs
  through an empty spot (see the no-magnitude bullet under Planets as points).
  The one planet host with no magnitude gets planet circles around nothing
  when planet hosts are off. The track shader should skip a circle whose
  companion or host isn't drawn.
- **Highlight buttons on narrow screens.** On a phone the top box (top
  centre, up to 360 px wide) may overlap the highlight buttons at the top
  right. Untested; if it does, a media query could move them.
- **Multiple stars button.** Companion circles draw only for the system in
  the top box. A fourth button, "Multiple stars", beside the three highlight
  buttons, would bring back every system's circles. Primaries are known only
  from the label shards, so it would need the shards of every loaded file.
  Still to settle: whether it also tints the members, like the other
  buttons. This overlaps System links below.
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
    `Points` for all 2,408, independent of the band files. Hosts are all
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
- **Alternate names in the box.** Under an object's name in the centre box and
  the hover label, add a line with its other names: "also HIP 27573". There
  are two possible sources:
  - Now: the export's `alternate_names()` already gathers catalogue source
    names, the SIMBAD main ID, GJ and HIP for search. It also adds short forms
    and the names of planets, which the box shouldn't show. 219,586 objects
    have at least one alternate, averaging one each. That's thin: HD 39082
    would only get "HIP 27573".
  - Richer: every SIMBAD TAP query in `simbad.py` already fetches `ids.ids`,
    all of an object's identifiers, but `_to_records()` keeps only the
    Gaia/HIP/GJ/NAME matches. Keeping a curated subset as a new column would
    give HD, HR, Bayer/Flamsteed, variable-star and proper names, and
    `display_name()` already renders "* eps Ori" as "ε Ori". The cached
    SIMBAD files don't have the column, though, so this needs a cold rebuild
    (about 2 h).

  The box reads only label shards; `search.json` loads only when the search
  box gets focus, so it can't supply the names. The alternates go into the
  shards as one more newline-separated section after the names. Measure how
  much that grows `labels/` (69 MB now).

  Order: proper names (SIMBAD `NAME`), then Bayer/Flamsteed (`*`), variable
  star names (`V*`), GJ (with Gl and NN), HD and HR, and then whatever else
  SIMBAD has (HIP, BD, 2MASS, …). The "whatever else" means the richer source
  is the one to build.

  Still to settle: the order within that last group; a cap per object; and
  whether a system's box lists alternates for each member.
- **System links.** Draw members of a `system_id` as connected groups, so
  multiplicity is visible.

- **Pixel ratio.** Point sizes are fixed to the screen's pixel ratio at page
  load, so moving the window to a display with a different ratio sizes them
  wrong until reload.
- **Pinch zoom in Safari.** Untested. Two-finger scroll zooms either way.
