# Task: plants (aquatic and emersed)

File: `src/aquarium/scenery/plants.py` (you may add `scenery/plants_*.py`). It must expose
`build(world) -> Module`. Do not edit `scenery/__init__.py` or `scenery/hardscape.py`.
Budget: shared scenery budget 3.5 ms; your part should stay **≤ 2 ms**.
Read `AGENTS.md` and `src/aquarium/core/` first, especially `core/terrain.py`.

## Layers you own

`PLANTS_BACK` (behind the fish) and `PLANTS_FRONT` (in front of the fish, and all emersed plants).

## Planting plan (screen x ranges; anchor plants on `terrain.floor_y(x)` underwater and on
`terrain.top_y(x)` on the land)

Underwater:
- **Background, right side x 1050–1270** (`PLANTS_BACK`): tall stem plants up to near the surface —
  Rotala rotundifolia (fine leaves, pink-red tops) and Limnophila sessiliflora (feathery light green).
- **Vallisneria** (`PLANTS_BACK`, x 700–900 at the back): long thin ribbons from the sand to the
  surface, bending with the current and lying along the surface at the tips.
- **Cryptocoryne wendtii** rosettes (`PLANTS_BACK`, around x 820 and 1180): wavy brown-green leaves.
- **Anubias nana** on the rocks and driftwood (`PLANTS_FRONT`): a few broad, dark glossy leaves.
- **Java fern** on the driftwood (`PLANTS_BACK`): long narrow dark green leaves.
- **Carpet** (`PLANTS_FRONT`): dwarf hairgrass / Monte Carlo along the front of the sand
  (x 660–1280), low (≤ 25 px), leave a few sandy gaps.
- **Floating plants** (`PLANTS_FRONT`): a few Amazon frogbit / Salvinia patches on the surface
  (x 850–1200), with dangling roots 20–60 px; keep clear of the waterfall and the filter outlet.

Emersed, on the land above the water (`PLANTS_FRONT`):
- Ferns (small Asplenium / Nephrolepis), Fittonia (nerve plant: green with pink or white veins),
  a small bromeliad near the top, Pilea, and a pothos vine trailing down the rock into the water
  near x 470–560 with a few leaves underwater.

Leave the centre (x 640–1000, y 300–560) mostly open for swimming. Front-layer plants must stay low
or at the edges so they do not hide the fish.

## Motion

- Underwater plants sway with `world.current(x, y)` plus slow noise; amplitude grows toward the
  tip. Cheap approach: pre-render each plant (or cluster) in ~12–16 sway poses at `build()` and pick
  / cross-fade the pose from a smooth phase; or draw stems as a chain of segments with cached leaf
  sprites. No per-frame rebuilding of big surfaces.
- Emersed plants are almost still (very slow, tiny motion). When `world.wetness` is high, add small
  glinting droplets on leaves.

## Look

Pre-render leaves at 2–4× and smoothscale down. Each leaf: base colour, lighter midrib, darker
edge, slight gradient (lit from above), semi-transparency for thin leaves. Vary hue, size and angle
per leaf; plants further back are smaller, darker and slightly bluer. Natural, not cartoon.

## Done when

`tools/check.sh` passes; `screenshots/day.png` from `tools/shots.sh` shows a lush, natural planting
plan, plants move smoothly in the window (`python run.py`), and your draw time is ≤ 2 ms.
