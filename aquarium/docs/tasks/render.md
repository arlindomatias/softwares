# Task: render (water, light, glass)

Package: `src/aquarium/render/` (you may split it into several files). Budget: **5 ms** per frame
(update + draw). Read `AGENTS.md` and every file in `src/aquarium/core/` first.

You turn a flat drawing into "looking through the glass of a real tank". Everything you draw must
react to `world.light`, `world.water` (turbidity, tannin, surface_film, glass_algae) and time.

## Layers you own (z from `core/layers.py`)

| z | What |
|---|---|
| `ROOM` | Base fill of the whole frame: very dark warm grey vertical gradient (what is behind everything). |
| `WATER_BACK` | Water volume over the backdrop, **only below `terrain.water_top`**: semi-transparent tint, lighter teal-green near the surface, deeper blue-green with depth; amber stain from `water.tannin`; extra grey-green haze from `water.turbidity`. Pre-render the gradient once; re-tint only when water values change noticeably. |
| `CAUSTICS` | Animated caustic light network on the land slope, rocks and substrate **underwater only** (use `terrain.solid_surface` below the water line as mask). Precompute ~24–32 tileable frames (256×256, numpy: e.g. sum of distorted sine fields or a worley/voronoi edge pattern, sharpened), loop them, blit additively (`BLEND_ADD`) with strength ∝ `world.light`, fading with depth. Must look like moving bright lines, not blobs. |
| `WATER_FRONT` | (a) 4–7 soft god rays from the lamp, slanted slightly, slowly swaying and changing alpha, additive, fading with depth, ∝ `world.light`. (b) ~150 suspended micro-particles drifting with `world.current`, tiny, some in focus, some blurred (depth). (c) Bubbles: a stream from the filter outlet `config.FILTER_OUTLET` area and a few from plants (oxygen pearling, tiny, only when light > 0.7); bubbles wobble, grow slightly while rising, have a bright rim and highlight, pop at the surface. (d) The waterfall: a falling ribbon from `terrain.waterfall_top` (width `waterfall_width`) down to the water surface, made of scrolling streak textures (white-translucent), plus foam/splash where it hits the surface and a plume of tiny bubbles going down 40–80 px underwater. (e) Turbidity haze overall. |
| `SURFACE` | The water surface seen from the side at y = `water_top`: a thin bright meniscus line with gentle animated ripples (sum of sines) plus ripples spreading from events (`FEED` at its x, `SURFACE_GULP`, `SPLASH`, and constantly from the waterfall point and the filter outlet). Just under the surface draw the total-internal-reflection band: a faint mirrored copy (≈20–30 px) of what is under it (flip a strip of the screen, low alpha, wavy). `water.surface_film` adds a dull oily sheen. |
| `MIST` | Humid air above the water: a few large, very soft, low-alpha fog sheets drifting slowly left/right, denser near the waterfall and right after a `MIST` event (then fades over ~20 s). Condensation droplets on the upper part of the glass (pre-rendered, static, tiny lenses with a highlight). |
| `LIGHTING` | Global light: multiply the frame toward night (deep blue moonlight, ~12–18% brightness) as `world.light` → 0; at full light a warm-neutral lamp falloff (brighter centre-top, darker bottom corners). Use one precomputed light map + `BLEND_MULT`. |
| `GLASS` | (a) Algae film from `water.glass_algae` (grid of `ALGAE_CELL` px): upscale with `smoothscale`, colour as green film + small green spot-algae dots (pre-rendered noise), alpha ∝ value; recompute at most 4×/s. (b) Very subtle glass reflections (a couple of diagonal soft light streaks, 3–6% alpha). (c) Thin dark silicone/frame edges on left, right and bottom; a black lid rim at the top with the LED lamp strip glowing (brightness ∝ `world.light`). (d) Gentle vignette. |

## Events you listen to

`FEED`, `SURFACE_GULP`, `SPLASH` (surface ripples), `SIPHON` (a puff of stirred particles at pos),
`WATER_CHANGE` (temporary bubbles/turbulence for a few seconds), `MIST` (denser mist, more droplets).

## Visual targets

Photographs of planted paludariums with a small waterfall: dim humid air above, clear slightly
tea-tinted water, light shafts and caustics on the sand, a bright thin waterline with its mirror
band, crisp but soft bubbles. Subtle beats strong: if an effect is obvious at first glance, it is
too strong. Nothing may flicker.

## Done when

- `tools/check.sh` passes and `--report` shows render ≤ 5 ms.
- `tools/shots.sh` screenshots `day`, `night`, `sunset`, `dirty`, `misted` show every effect above
  and you looked at them.
