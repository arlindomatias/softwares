# Saltwater paludarium

## Decisions

- Branch: `aquarium/saltwater-paludarium`.
- Switch tanks during play.
- Keep independent worlds, saves, layouts, and economies.
- Preserve existing freshwater saves.
- Adapt existing mechanics for marine life.
- Reference images: `saltwater.jpeg`, `reef_of_the_month_sep.jpg`.
- Use procedural artwork inspired by these references.
- Show pale sand, porous rock, and colorful corals.
- Add emersed mangroves, roots, and blue-violet lighting.

## Shared contracts

- `World(..., tank_id="freshwater" | "saltwater")`.
- `world.tank_id` stays fixed throughout each world's lifetime.
- `world.species` lists that tank's available species.
- `world.water.salinity` is ppt: freshwater 0, saltwater 35.
- Marine pH starts at 8.2; tannin starts at zero.
- `world.terrain.water_top` replaces global waterline assumptions.
- Marine waterline: 180 px, same height as freshwater. Emersed land,
  roots, and mangroves stay above the line; reef mounds rise above and
  below it.
- Geometry lives in `core/marine.py` and `core/terrain.py`.
- `terrain.land_polygon`, `reef_mounds`, `driftwood`, `rocks`, `caves`.
- `terrain.boulders`: rock piles as (cx, cy, rx, ry, tilt); land first.
  `land_polygon` and `reef_mounds` are their outlines; the last mound is an arch.
- `terrain.sunken_wood`: painted branches, chains of (x, y, radius).
- `terrain.lamps`, `mangroves`, `epiphytes`: anchors above the water.
- Marine `terrain.has_diver` and `has_waterfall` are false.
- No marine wreck. Marine layouts contain no `wreck` item.
- Read placement identifiers through `world.layout.items`.
- Marine flora: `macroalgae_a`, `macroalgae_b`, `coral_branch`,
  `coral_plate`, `coral_soft`, `coral_garden`.
- Flora kinds: `macroalgae`, `coral`. Existing growth/pruning applies.
- Marine species: `ocellaris_clownfish`, `royal_gramma`, `firefish`,
  `banggai_cardinal`, `cleaner_shrimp`, `trochus_snail`, `blue_tang`,
  `red_starfish`.
- Marine species use the kinds fish, shrimp, snail, and `star`.
- `Fish.rim`, `Fish.recess`: opening an animal passes and how deep it is.
  Behavior writes them; creatures draws the inner and outer parts.
- `world.bare_rock`: mask of free rock face, written by scenery.
- `E.SWITCH_TANK`, payload `tank_id=None` toggles tanks.
- Core applies switches between frames.
- Optional `system.set_active(world, active)` manages audio resources.
- Inactive tanks catch up when revisited.
- Frozen inactive tanks skip parameter changes.
- Switching stops any active stream.
- F2 and a UI control request switching.
- `catalogue(tank_id="freshwater")` filters shop species.
- `--tank saltwater` starts the marine tank.
- Scripted `tank:saltwater` or `tank:freshwater` switches.
- Keep caches tank-specific. Never change global geometry.

## Ownership and waves

Existing ownership rules in `AGENTS.md` remain authoritative.
Each role reads its original task and this supplement.
At most three agents run simultaneously.
Use separate scratch directories under `/tmp/opencode/<role>-marine`.
Never stash, reset, checkout, commit, or install packages.

1. Orchestrator: contracts, geometry, switching, saves, lifecycle.
2. Hardscape, plants, creatures: distinct marine artwork.
3. Render, behavior, ecosystem: marine simulation and effects.
4. UI, audio, tests: controls, sound, regression coverage.
5. Visual QA: inspect both tanks and switching screenshots.
6. Owners resolve verified integration and visual issues.

The orchestrator creates the missing Conda environment.
The user authorized dependency installation for this environment.
Agents still must not install packages independently.

## Role targets

### Hardscape

Build marine scenery through `hardscape.build(world)`.
Use a separate `hardscape_marine.py` implementation.
Render charcoal background, cream sand, textured porous limestone.
Include reef mounds, emersed roots, and mangrove supports.
Preserve movable stones and cave occlusion.
Exclude freshwater moss, wreck, and diver.
Use `terrain` geometry and tank-specific cached surfaces.

### Plants

Build marine life through `plants.build(world)`.
Use `plants_marine.py` for corals, macroalgae, and mangroves.
Favor recognizable branching, plate, and soft coral silhouettes.
Use muted peach, lavender, olive, and rose colors.
Place corals below water, mangrove foliage above water.
Support movement, mirroring, growth, pruning, and gentle sway.
Avoid freshwater leaves and floating salvinia.

### Creatures

Provide distinctive marine anatomy and markings.
Clownfish: orange body and three pale bars.
Gramma: purple anterior and golden posterior.
Firefish: pale forebody, red tail, tall dorsal spine.
Cardinal: silver body, dark bands, elongated fins.
Cleaner shrimp: red body, pale dorsal stripe, long antennae.
Trochus: conical mottled shell and pale foot.
Support portraits, births, health, death, and dynamic purchases.
Do not render freshwater species inside marine tanks.

### Render

Use marine waterline throughout effects and masks.
Add clear blue water and subtle actinic highlights.
Keep lighting, glass, ripples, caustics, and mist.
Suppress waterfall and diver bubbles in marine scenes.
Adapt equipment placement to the marine waterline.
Keep freshwater rendering stable.

### Behavior

Add marine tuning and correct species-specific movement.
Marine fish must feed, flee, rest, and shelter.
Avoid freshwater gulping and ornament-specific movement assumptions.
Keep marine animals below their tank's waterline.
Support dynamic population, freeze, and absence.

### Ecosystem

Use the tank's waterline for particles and algae.
Maintain saltwater chemistry and marine plant growth.
Water changes use matched saltwater at 35 ppt.
Never add driftwood tannins to marine water.
Preserve existing feed, clean, mist, freeze, and catch-up.
No expanded salinity-management interface is required.

### UI

Expose F2 and a visible tank-switch control.
Label the active aquarium.
Filter shop stock through `catalogue(world.tank_id)`.
Show marine salinity and appropriate water readings.
Adapt layout labels, pruning hints, and water-change descriptions.
Retain all existing interactions and modal behavior.

### Audio

Retain procedural interaction sounds.
Use quieter marine circulation instead of waterfall ambience.
Respect mute, volume, and independent tank switching.
No music is requested.

### Tests

Cover tank isolation, marine modules, chemistry, and interactions.
Verify habitat filtering, purchases, and save compatibility.
Verify repeated switching and inactive-tank state retention.
Run existing tests and strict headless smoke tests.

### Visual QA

Compare marine output with both reference photographs.
Inspect freshwater regression, lighting, and switching.
Record verified findings in `docs/qa/saltwater.md`.
Include frame timings and known limitations.
