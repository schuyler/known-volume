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
- **Gaia IDs for 13 census objects.** Twelve brown dwarfs and an M7 star in the
  census have no Gaia ID of their own and don't adopt the one on the
  UltracoolSheet row that names them (e.g. WISEPC J004928.48+044100.1), so
  they miss their Gaia astrometry. A census object with no Gaia ID should take
  a name-joined row's.
- **Lost census brown dwarfs.** GJ 570 D (T8, 5.9 pc) and CFBDS J213926+022023
  (L8.5+T3.5, 9.9 pc) aren't in the database. Inside 10 pc a Kirkpatrick
  object that shares no ID with a Reylé row is dropped; 129 of the 131 dropped
  that way are in the database under their Reylé names, but these two aren't
  anywhere (only GJ 570 C made it). Match by SIMBAD identity before dropping,
  and find out why no Reylé row carries GJ 570 D.
- **Low-precision ultracool objects dropped.** Six objects whose only parallax
  inside 20 pc comes from the UltracoolSheet or the GCNS missing table, with
  7–18 mas errors, aren't in the Kirkpatrick census and get dropped outright
  instead of placed at their own distance: 2MASS J23312378-4718274 (T5),
  2MASS J00345684-0706013 (L4), 2MASS J06395596-7418446 (L5), CWISEP
  J102201.27+145520.2, CWISEP J203821.53-064930.9 and LP 467-16.
- **SIMBAD-rounded proper motions.** SIMBAD quotes Gaia proper motions with
  rounded errors, which come out smaller, so about 172k rows credit `pm_src`
  to `simbad` for what are Gaia values. Either count equal-after-rounding as a
  tie that Gaia wins, or skip SIMBAD values that cite the Gaia catalogue.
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

- **Search by short designation.** Search matches substrings of full names, so
  "WISE 0855-0714" doesn't find WISE J085510.83-071442.5 (you have to type
  "J0855"). Index the usual HHMM±DDMM short form of survey designations (WISE,
  2MASS, PSO and so on) too.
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
