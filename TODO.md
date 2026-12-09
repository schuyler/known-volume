# TODO

## Database

- **Put the Sun's photometry in the build.** `merge.sun_row()` should carry
  gmag −26.90, bp_rp 0.82 and spt G2V, with `*_src` set to `sun`. The viewer
  export could then drop its hardcoded Sun constants and get absolute G by
  treating the Sun's distance as 1 AU, which works out to the same 4.67. This
  needs a full rebuild.
- **Published radii.** Gaia DR3's own stellar radii (FLAME, GSP-Phot), fetched
  by Gaia ID, would beat estimates from photometry for ordinary stars, though
  not for the coolest giants.

## Going bigger

- **200 pc volume.** Gaia DR3 has 3.6 million sources with parallax ≥ 5 mas
  and parallax over error ≥ 5, against 542k at 100 pc (GCNS keeps about 302k
  of those). GCNS goes only a little past 100 pc, so a bigger volume needs its
  own quality cuts against the spurious sources that crowd the galactic plane,
  and names from catalogue cross-matches: resolving the ~39,000 names the
  build looks up already takes 30 to 90 minutes. Every naked-eye star (V <
  6.5, about 8,900 in SIMBAD) could come along whatever its distance, so the
  sky from Sol looks right.
- **Static tiles.** Millions of stars need loading on demand. Split stars into
  absolute-magnitude tiers, cut each tier into spatial tiles (an octree), and
  fetch a tier's tiles only within the distance at which it can still reach
  the limiting magnitude: d_max = 10 pc × 10^((M_LIM − M)/5). These are plain
  files on a CDN, with no server. The names for search load separately. GitHub
  Pages takes sites up to about 1 GB but won't serve Git LFS files from a
  branch.

## Viewer

- **Skybox.** A realistic sky beyond the volume. NASA SVS's Deep Star Maps 2020
  is public domain, equirectangular, and comes in galactic coordinates, which
  matches the viewer's frame. One catch: it's the sky as seen from the Sun, so
  the bright nearby stars are painted on it too, and they show up twice once
  the camera leaves the origin.
- **Planet host markers.** Something on screen that marks planet hosts from
  afar; only the click label says so until you're close enough to see their
  orbit circles.

- **Smoother planet circles.** Orbit circles are 64-segment polygons, so up
  close to a large orbit, at the 0.05 AU minimum, the corners show.
- **Frame a companion's planets.** Double-clicking a primary frames its
  system's circles and its own planets, but not the planets of a companion,
  which can reach past the companion's circle.
- **Brown dwarf label.** The label shows the readable spectral type in place
  of the object type, so BD+16 2708 Bb, a brown dwarf typed M9, reads only
  "Red dwarf (M9)". Keep the type when the spectral type doesn't name it.

- **Type filters.** A checkbox per type, so the white dwarfs and brown dwarfs
  can be seen without 286,000 stars in the way.
- **System links.** Draw members of a `system_id` as connected groups, so
  multiplicity is visible.

- **Smaller meta.json.** It's 12.8 MB, mostly text that says little. Half the
  names are "Gaia DR3 " plus a 19-digit ID (4.7 MB), and `tag` and `spt` hold
  one entry per object although 99.7% and 77% of them are null (4.7 MB between
  them). Sparse `{row: value}` maps for `tag` and `spt`, and Gaia IDs in binary
  with the label built in the viewer, would bring it to about 5.4 MB of JSON
  (1.3 MB gzipped) plus 1.2 MB of binary IDs.

- **Pixel ratio.** Point sizes are fixed to the screen's pixel ratio at page
  load, so moving the window to a display with a different ratio sizes them
  wrong until reload.
- **Pinch zoom in Safari.** Untested. Two-finger scroll zooms either way.
