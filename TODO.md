# TODO

## Database

- **Put the Sun's photometry in the build.** `merge.sun_row()` should carry
  gmag −26.90, bp_rp 0.82 and spt G2V, with `*_src` set to `sun`. The viewer
  export could then drop its hardcoded Sun constants and get absolute G by
  treating the Sun's distance as 1 AU, which works out to the same 4.67. This
  needs a full rebuild.
- **Drop unlikely companions.** GCNS's wide-pair table flags pairs as `bound`
  whose parallaxes disagree. HD 83096 picks up a pair 2.3 ly away on the sky
  whose parallax is 12σ off, and the shared system distance then moves HD 83096
  itself by 1.65 pc.
  About 330 members in 320 systems sit more than 5σ from their system's
  parallax and get moved more than 1 pc. Either reject pairs whose parallaxes
  disagree, or only give a member the system distance when its own parallax
  agrees. Needs a rebuild.
- **Published radii.** Gaia DR3's own stellar radii (FLAME, GSP-Phot), fetched
  by Gaia ID, would beat estimates from photometry for ordinary stars, though
  not for the coolest giants.

## Viewer

- **Skybox.** A realistic sky beyond the volume. NASA SVS's Deep Star Maps 2020
  is public domain, equirectangular, and comes in galactic coordinates, which
  matches the viewer's frame. One catch: it's the sky as seen from the Sun, so
  the bright nearby stars are painted on it too, and they show up twice once
  the camera leaves the origin.
- **Planet host markers.** Something on screen that marks planet hosts; only
  the click label says so.

- **Type filters.** A checkbox per type, so the white dwarfs and brown dwarfs
  can be seen without 286,000 stars in the way.
- **System links.** Draw members of a `system_id` as connected groups, so
  multiplicity is visible.

- **Pixel ratio.** Point sizes are fixed to the screen's pixel ratio at page
  load, so moving the window to a display with a different ratio sizes them
  wrong until reload.
- **Pinch zoom in Safari.** Untested. Two-finger scroll zooms either way.
