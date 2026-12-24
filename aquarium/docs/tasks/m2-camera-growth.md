# Milestone 2: camera + photo mode (F11), plant growth + pruning (F12)

Read `AGENTS.md` first. Core is done; read `core/camera.py`, `core/flora.py`, the new events in
`core/events.py` (`PRUNE`, `PRUNED`, `PHOTO`, `PHOTO_SAVED`) and the new `World` fields (`camera`,
`flora`, `photo_mode`, `input.world_pos`). Scripted actions for headless runs: `camera:zoom,x,y`,
`photo`, `prune:x,y`, `grow:plant_id,growth`.

How the view works: layers below `layers.UI` draw in tank coordinates as always. When zoomed, core
draws them off-screen and scales the visible part up. The `UI` layer draws in screen coordinates.
A new tank (growth 1.0, zoom 1.0) must look exactly as it does today.

## ui (`src/aquarium/ui/` only)

Camera:
- Mouse wheel zooms at the mouse (`camera.zoom_at(mouse, 1.15 ** ev.y)`), except while the shop is
  open (the wheel scrolls it) or help is visible. Middle-button drag and right-button drag pan. A right
  click without a drag (< 5 px) keeps its current meaning (back to Look; flip in the editor), so it
  now acts on button release. Keys `0` and `Home` reset the view. No zoom in rest mode changes: the
  wheel and pan still work there (it is for watching the tank).
- **Every tank action uses tank coordinates**: feed, tap, scrub, siphon, mist, fish picking (tag and
  shop sell), editor (press, drag, pick, drop) and the in_water tests use `camera.to_world(pos)` of
  the event position. Toolbar, panels, popups and banners keep screen coordinates.
- Things drawn over a tank position (tap rings, fish tag, editor outline/handles, sell highlight) go
  through `camera.to_screen`; sizes that follow tank objects (outline rectangles) scale with
  `camera.zoom`; text, icons and cursors keep their size.
- A small "2.3x" pill while zoomed (click it = reset). Help lines for all the new controls.

Photo mode (`world.photo_mode`, key `P` and a toolbar camera button): hides the whole ui and the
cursor tools, shows only one discreet hint line at the bottom (it is never in the saved photo: core
saves before the ui is drawn). Wheel zooms, left/right/middle drag pans, `Enter` or a left click
without a drag emits `PHOTO`; brief white flash (~0.15 s) and a toast "Photo saved" on `PHOTO_SAVED`
(path "" = "Could not save the photo"). `Esc` or `P` leaves; set `world.ui_modal` while it is on so
core does not quit. Entering closes shop, editor and help. Tank tools do nothing in it.

Prune tool (key `8`, toolbar button with scissors, after Water change): a click (not repeated while
held) emits `PRUNE` with the tank position. While the tool is selected and a plant is under the mouse
(`world.flora.plant_at(x, y, world)`), draw a thin dashed cut line across the group at the mouse
height (footprint half width from `world.layout`). Custom scissors cursor. Toast on `PRUNED`.
The toolbar must still fit the screen. Update `ui/selftest.py` and your tests in `tests/test_ui.py`.

## plants (`src/aquarium/scenery/plants*.py` only)

- Each placeable group is drawn at `world.flora.plants[id].growth` (0.35 .. 1.30). 1.0 = today's art,
  pixel for pixel. Growth changes very slowly, and drops at once on `PRUNED`.
- Realistic, not a vertical squash: rotala stems get longer with more leaf whorls, leaf size constant;
  after a cut the stem tops are flat cuts, and once growing again they show new side shoots;
  vallisneria ribbons shorten or, above 1.0, lie further along the surface; crypts get more and larger
  leaves. Suggested: paint a few growth stages per group (e.g. 0.35, 0.55, 0.75, 1.0, 1.3) with
  the SAME per-stem random numbers so stages match, cached on disk, then pick/crop/shift between them.
  The drawn top of the plant must stay within ~12 px of `height_now` above the sand.
- Must keep working: layout moves and flips (`LAYOUT_CHANGED`, `drag_preview`), sway, kicks by
  fish, taps. Paint from `Terrain(Layout())`, never `world.terrain` (the cache must not depend on a save).
- On `PRUNED`: a few cut leaf pieces drift up/down from the cut for a few seconds (pre-rendered, cheap).
- Performance: scenery is at its 3.5 ms budget: do not add per-frame cost while nothing changes.
  A growth step may rebuild one group at most, < 5 ms per frame. Cold start may grow by at most 3 s
  in total; warm start by at most 0.15 s; build stages lazily if needed.

## ecosystem (`src/aquarium/ecosystem/` only)

- Grow every plant: `growth` rises toward `GROWTH_MAX` (logistic or saturating), in SIMULATED minutes
  (`world.sim_dt_minutes`, 0 while frozen). Under good conditions 0.35 -> 1.0 takes about 14 days for
  rotala, 18 for vallisneria, 40 for crypts; 1.0 -> 1.25 takes roughly as long again. Scale by light (only
  with the lamp on), nitrate (Monod, half at ~3 ppm) and temperature (best 22-28 C, less outside).
  `light` is 0..1; calibrate with the normal lamp schedule. Growth never goes down by itself.
- The plants' nitrate uptake scales with the total leaf mass (sum of height*growth, 1.0 at growth 1.0, so a
  new tank behaves as today) .
- `PRUNED`: add a little floating plant debris (`Waste(kind="plant")`, 1-3 pieces by amount) that later sinks
  and rots like other plant waste; the siphon removes it. Respect existing waste caps.
- `fast_forward`: same growth over the absence, matching step-by-step play within 5 %.
- Check every amount at real time (1 simulated minute = 60 s), not only at demo speed.
- Core saves growth. Add tests to `tests/test_ecosystem.py`.

## audio (`src/aquarium/audio/` only, second wave)

Soft camera shutter on `PHOTO`, soft scissor snip on `PRUNED` (underwater-muffled, panned by x).
