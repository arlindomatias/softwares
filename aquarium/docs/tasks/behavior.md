# Task: behavior (how fish and shrimp move and act)

Package: `src/aquarium/behavior/`. Budget: **2 ms** per frame for ~40 animals.
Read `AGENTS.md` and `src/aquarium/core/` first (`Fish`, `Food` in `core/world.py`,
`core/species.py`, the query methods of `Terrain`, `world.current`).

You write the `Fish` fields `pos`, `vel`, `depth`, `state`, `swim_phase`, `facing`, `pitch`,
`mouth_open`, `hunger`, `memory`, and `gut` (add what is eaten). You may set `Food.eaten = True`.
Never write `health` (ecosystem). Never draw anything.

## Movement model

Steering behaviours (seek, wander, separation/alignment/cohesion, obstacle avoidance) with
per-species tuning (keep extra tuning in your package keyed by `species.id`).
Speeds: `species.cruise_speed` and `burst_speed` are in **body lengths per second**
(`fish.length_px`). Realism matters more than smooth constant motion:
- Tetras and rasboras: **burst-and-glide** (short tail-beat pulses, then coast and slow down),
  small heading jitter, quick darts.
- Cory: hops along the bottom, nose down (`pitch` > 0) sifting the sand in `forage`, rests on the
  sand, and every few (simulated) minutes dashes to the surface to gulp air (`state = "gulp"`,
  emit `SURFACE_GULP` at the surface) and glides back down.
- Otocinclus: `graze` — clings to surfaces (driftwood, rocks, leaves, or the front glass:
  `depth` → 1.0) almost still for long periods, tiny moves, occasional short darts.
- Honey gourami: slow, hovering near the surface, gentle turns, sometimes inspects things,
  probing forward.
- Cherry shrimp: walk on surfaces (`terrain.floor_y(x)` and the land slope underwater), picking
  (`forage`), occasionally swim short hops; when startled, tail-flick backwards fast (2–3 body
  lengths in 0.15 s).

Keep every animal inside open water with clearance ≥ half its body height (`terrain.clearance`,
`terrain.repel`, look-ahead along the velocity). Never enter a solid; if the next position is
solid, slide along the surface. Stay below `water_top + body height/2` except during `gulp`.
`depth` drifts slowly in 0.1..0.95 (otos on the glass go to 1.0); fish that are close in screen
space should spread in depth.

Animation fields:
- `swim_phase` += 2π · (1.5 + 7 · speed / (burst_speed · length_px)) · dt (tail beats faster when
  swimming fast; almost stopped while gliding/resting).
- `facing` follows the sign of `vel.x` smoothly (about 0.25 s to go from -1 to 1), with hysteresis
  so it does not flip on tiny moves.
- `pitch` = angle of the velocity relative to horizontal, limited to ±0.5 rad (±0.9 for cory foraging),
  smoothed.
- `mouth_open` → 1 for ~0.2 s when biting.

## Needs and reactions

- Hunger rises from 0 to 1 over ~72 simulated hours (`dt * config.SIM_MINUTES_PER_SECOND` minutes).
  Balance (orchestrator, 2026-12-13): two pinches of 16 flakes a day must keep the tank fed, so one
  flake reduces hunger by 0.35 (and adds 0.35 to `gut`). Shrimp and otocinclus also feed by
  grazing: while in `graze`/`forage` on a surface their hunger drops by ~0.05 per simulated hour
  (add the same to `gut`).
- `FEED` event: food appears at the surface. Fish notice after a delay of 0.2–1.5 s (shorter when
  hungry or close). Mid/upper fish rise and snap at floating and sinking flakes; cory and shrimp
  eat food that reached the bottom (`Food.settled`). The mouth is at `pos + heading * length/2`; a
  bite within ~6 px eats the flake: `food.eaten = True`, `hunger -= 0.35`, `gut += 0.35`, emit
  `FOOD_EATEN`. Full fish (hunger < 0.05) lose interest. Fish compete and the school becomes
  chaotic while feeding.
- `TAP_GLASS` event: animals within ~350 px flee away from the tap point at burst speed for
  0.4–1.2 s (school compacts, shrimp tail-flick); emit `STARTLED` for those that react. Repeated taps
  within a few seconds make them hide near plants/wood at the back for a while.
- Night (`world.light` < 0.2): most fish slow to ~25%, hold position low in the water near plants
  or wood (`rest`); cory and shrimp stay active. At sunrise activity returns gradually.
- `SIPHON` near animals: they move away from the tube (radius ~60 px).

## Tests

Put a few small tests in `tests/test_behavior.py` is NOT your job (the tests agent does it), but
your code must be easy to test: deterministic with `world.rng`, no hidden global state.

## Done when

`tools/check.sh` passes, `behavior.update` ≤ 2 ms in `--report`, and in the window
(`python run.py`) the school looks alive, feeding (click with the feed tool, or
`--actions "1:feed:900,300"`) and tapping look believable, nobody gets stuck in rocks or leaves the
water.
