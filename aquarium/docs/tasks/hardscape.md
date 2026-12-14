# Task: hardscape (backdrop, land, moss, substrate, rocks, driftwood)

> **Changed 2026-12-13:** the water line is now y = 180 (water fills 75 % of the height) and the
> terrain was reworked (`core/terrain.py`). A previous agent left a first version of
> `hardscape.py`: review it, keep what is good, fix it for the new geometry.
>
> **Backdrop image:** if `assets/backdrop.png` exists (project root, generated photo-like back wall:
> emersed ferns/bromeliads/moss in the top band, dark mossy submerged wall below), `BACKDROP` loads
> it (`convert()`), scales it to 1280×720, applies a slight depth-of-field blur and mild darkening,
> and you colour-match land, moss and wood to it. If the file is missing (it may not exist yet),
> use the procedural backdrop described below. Both paths must work. Style reference for the whole
> tank: a lush paludarium with a dense emersed wall of maidenhair/boston ferns, pink-red bromeliads,
> spider-wood roots, cushion moss, pothos and dark lava rock, a small waterfall into the pool.

File: `src/aquarium/scenery/hardscape.py` (you may add `scenery/hardscape_*.py`). It must expose
`build(world) -> Module`. Do not edit `scenery/__init__.py` or `scenery/plants.py`.
Budget: shared scenery budget 3.5 ms; your part should stay **≤ 1.5 ms**.
Read `AGENTS.md` and `src/aquarium/core/` first, especially `core/terrain.py`.

Everything here is static, so pre-render it at `build()` into surfaces (`.convert()` /
`.convert_alpha()`) and only blit per frame. Build time may take up to ~3 s.

## Layers you own

| z | What |
|---|---|
| `BACKDROP` | Back wall of the paludarium, whole screen: textured cork bark / rock background (brown-grey, vertical fissures and bark plates, fBm noise from numpy), lit from the top (brighter top, darker bottom), patches of dark moss, a few far, blurred, dim plant silhouettes. It must be opaque. The water tint is added later by `render`, so draw it as seen in air. |
| `TERRAIN` | (1) **Land mass** (`terrain.land_polygon`): layered rock with strata, cracks, ambient occlusion in crevices; above the water line covered by moss carpets (cushion/Java moss: many tiny green dots/clumps, several greens, lighter tips, darker under-layer), wet dark rock just above the waterline, slimy brown-green rock below it, a few hanging roots and pothos-free spots for the plants agent. The waterfall ledge (`terrain.waterfall_top`) gets a wet, glossy dark stone with highlights. (2) **Substrate** (`terrain.substrate_points`, use `terrain.substrate_y(x)`): fine beige-brown sand with grain noise, scattered small pebbles of varied colours, darker band at the very bottom (front glass edge where the sand shows its layers), slight shadow at the back edge. (3) **Rocks** (`terrain.rocks`): Seiryu-style grey-blue stones with white veins, shaded from the top, soft contact shadow on the sand. (4) **Driftwood** (`terrain.driftwood` capsules): spider/mopani wood, brown with lighter worn ridges, bark grain along the branch, a few thin twigs; shading cylinder-like (light on top). |

Shapes must follow the terrain polygons exactly (they are the collision geometry) but edges must not
look like polygons: break outlines with noise of ±2–4 px, rounded rocks, no straight long edges.

## Wetness

`world.wetness` (0..1, written by ecosystem, rises after `MIST`) should make moss and land above
water look wet: pre-render a "wet" variant (darker, more saturated, small specular glints) and blend
it over the dry one with alpha ∝ wetness, updated at most 4×/s.

## Visual targets

Real paludarium hardscape photos (cork background, mossy stone slope, spider wood, Seiryu stone,
fine sand). Natural, low-saturation colours; no outlines; texture at several scales.

## Done when

`tools/check.sh` passes; `screenshots/day.png` from `tools/shots.sh` looks like real rock, moss,
wood and sand, and your draw time is ≤ 1.5 ms.
