# Task: tests (pytest suite and performance check)

Files: `tests/test_<module>.py` for module in render, scenery, creatures, behavior, ecosystem, ui,
audio. Do not edit `tests/conftest.py`, `tests/test_core.py` or any source file. Read `AGENTS.md`,
`src/aquarium/core/` and the task file of each module in `docs/tasks/` first; test the behaviour the
specification promises, not implementation details.

Fixtures in `tests/conftest.py`: pygame is initialised headless with a 1280×720 display; `world`
gives a fresh `World(seed=1)`. Build a module with `aquarium.<module>.build(world)` and call its
systems/layers directly.

## What to test (examples; add what the specs promise)

- **every module**: `build(world)` returns a `Module`; every layer has an int `z` from
  `core/layers.py`; `draw` does not change world state (compare a snapshot of fish positions, food,
  water before/after drawing); `update` with `dt = 0` changes nothing.
- **behavior** (run 600 steps of 1/60 s): no animal ever inside a solid or above the water (except
  `state == "gulp"`); `facing` in [-1, 1]; `pitch` within limits; schooling species stay closer to
  their own species than random; after `FEED`, food gets eaten and hunger drops; after `TAP_GLASS`,
  mean distance from the tap point grows; with `world.light = 0` mean speed drops.
- **ecosystem**: `FEED(amount=12)` adds 12 food items; food sinks and settles on
  `terrain.floor_y`; `SCRUB` lowers `glass_algae` around the point and not far away; `SIPHON`
  removes waste near the point; `WATER_CHANGE(0.5)` halves nitrate; with light on, algae grows and
  with light off it does not; values stay in realistic ranges after 7 simulated days with
  `world.speed = 60` (and no NaN).
- **ui**: posting fake pygame events in `world.input.events` (key presses, mouse clicks) changes the
  tool, emits the expected events with the expected payload, honours the rate limits, toggles pause,
  speed and lights.
- **audio**: `build` works without a mixer (returns an empty Module) and the synth functions return
  arrays without clipping (if they are importable as functions).
- **performance**: a test marked `@pytest.mark.slow` that runs the full game headless for 300 frames
  with every module and asserts mean frame time < 16.7 ms (skip if the machine is very slow: compare
  with a calibration loop).

Keep the full suite under 60 s (excluding `slow`). Deterministic: fixed seeds only.

## Done when

`conda run -n aquarium python -m pytest -q tests` passes; report every failing expectation that is a
bug in a module (do not fix source files): which module, what the spec says, what happens.
