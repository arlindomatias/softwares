# Task: photo-like backdrop + deeper water (orchestrator, before the next agent wave)

Decided with the user on 2026-12-13. Reference: a photo of a large planted paludarium with a dense
emersed wall (ferns, pink bromeliads, spider wood branches, cushion moss, pothos, dark lava rock),
a small waterfall into the pool, nano fish in the water. We do NOT use that photo (geometry and
scale do not match, unclear rights); we generate our own image in that style, made for our layout.

## 1. Deeper water (core change, orchestrator)

- Water fills ~75 % of the height: `config.WATER_TOP = 180` (was 250).
- Rework `core/terrain.py` to match: land polygon on the left rises above y = 180 (emersed part
  ~0–180), waterfall ledge just above the new water line, driftwood starting above the water,
  substrate and rocks unchanged unless needed. Keep the open swimming space in the centre-right.
- Update `tests/test_core.py`, `AGENTS.md` (water line), every `docs/tasks/*.md` that mentions
  y = 250 or x/y ranges that depend on it (plants floating zone, behavior, render surface), and
  `tools/shots.sh` / `tools/check.sh` action coordinates (feed/scrub/siphon/mist points).
- Check: `tools/check.sh`, then `tools/shots.sh`; no module may hard-code the old 250.

## 2. Generated backdrop image

- Generate ONE background image, 1280×720 (or larger, then crop/scale), with the generate_image
  tool: the **back wall** of the paludarium only, seen straight on, as in a photo through clean
  glass: dense emersed wall (maidenhair/boston ferns, pink-red and green bromeliads, spider wood
  roots, cushion moss, pothos/marcgravia, dark lava rock), dim and humid at the top, receding.
  Its lower 75 % is what stays behind the water: there it must be darker, less detailed and
  slightly bluish-green (distant submerged back wall with moss and some stems), with NO water line,
  NO fish, NO glass frame, NO room, NO text. The left side must leave room for our own land mass
  and waterfall drawn in front (keep the left darker/plainer there).
- Save it as `assets/backdrop.png` (new folder `assets/`; the only image file allowed). Keep the
  exact prompt in `assets/README.md` so it can be regenerated.
- Update the rule in `AGENTS.md`: "no image files" except `assets/backdrop.png`.

## 3. Use it (hardscape agent, `docs/tasks/hardscape.md`)

- `BACKDROP` layer loads `assets/backdrop.png` (`convert()`), scaled to 1280×720, with a slight
  depth-of-field blur (it is far behind the tank contents) and a mild darkening so the foreground
  (procedural land, wood, plants, fish) stays the focus. Fallback to the procedural backdrop if the
  file is missing.
- Colour-match the procedural land, moss and wood to the image (sample its palette).
- Water tint, caustics and lighting from `render` go over it as for any backdrop.
