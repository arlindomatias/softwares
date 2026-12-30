# Paludarium: rules for every agent

A realistic freshwater paludarium (planted tank with a land section, waterfall and mist) in
**pygame-ce**, built by a team of AI agents. The goal is **visual realism first**, plus
interaction: feed the fish, clean the tank, tap the glass, mist the land, switch the lights.

## Saltwater milestone

Read `docs/tasks/saltwater.md` alongside your role specification.
Both tanks retain independent worlds and module instances.
Use `world.tank_id` and `world.terrain.water_top`.
Never change global geometry when switching tanks.
Cache marine artwork separately from freshwater artwork.
Reference photographs guide procedural artwork only.

Read this file, then your task file in `docs/tasks/`. Never assume anything that is not written in
these files or in `src/aquarium/core/`.

## Team and ownership

| Agent | Writes ONLY | Task file |
|---|---|---|
| orchestrator | `src/aquarium/core/`, `docs/`, `tools/`, `AGENTS.md`, `README.md`, `run.py`, `tests/conftest.py`, `tests/test_core.py` | — |
| render | `src/aquarium/render/` | `docs/tasks/render.md` |
| hardscape | `src/aquarium/scenery/hardscape.py` (+ `scenery/hardscape_*.py`) | `docs/tasks/hardscape.md` |
| plants | `src/aquarium/scenery/plants.py` (+ `scenery/plants_*.py`) | `docs/tasks/plants.md` |
| creatures | `src/aquarium/creatures/` | `docs/tasks/creatures.md` |
| behavior | `src/aquarium/behavior/` | `docs/tasks/behavior.md` |
| ecosystem | `src/aquarium/ecosystem/` | `docs/tasks/ecosystem.md` |
| ui | `src/aquarium/ui/` | `docs/tasks/ui.md` |
| audio | `src/aquarium/audio/` | `docs/tasks/audio.md` |
| tests | `tests/test_<module>.py` (not conftest, not test_core) | `docs/tasks/tests.md` |
| visual QA | `docs/qa/` | `docs/tasks/visual_qa.md` |

- Write only your own files. `src/aquarium/scenery/__init__.py` is owned by the orchestrator.
- Never import another agent's module. Talk to other modules only through `World` fields and the
  events in `src/aquarium/core/events.py`.
- If you need a new field, event or constant, do not add it: write the request in your final report
  and work around it with a clearly marked `# TODO(orchestrator):` comment.
- Do not commit, do not install packages, do not touch `envs/`.

## Contracts (read them, they are short)

| File | What it defines |
|---|---|
| `core/config.py` | Screen size, scale (14 px/cm), water line (y = 180, water fills 75 % of the height), time, filter position, diver air stone (`DIVER_BASE`, `AIR_OUTLET`), wreck (`WRECK_BOX`, `PROP_DEPTH`), frame-time budgets |
| `core/terrain.py` | Fixed geometry: land polygon, waterfall, substrate, rocks, driftwood. Collision (`solid`, `in_water`, `floor_y`, `clearance`, `repel`) = substrate + rocks only: the land and the driftwood stand at the back and fish swim in front of them. Drawing: `visual_solid`, `back_y`, `top_y`, `solid_surface`. `current_at` |
| `core/world.py` | `World` (clock, light, fish, food, waste, water state, tool, wetness), `Fish`, `Food`, `Waste`, `WaterState` and who writes each field |
| `core/species.py` | The 6 species with real sizes, colours, depth bands and schooling |
| `core/events.py` | Every event name and its payload |
| `core/camera.py`, `core/flora.py` | View transform (zoom/pan, `to_world`, `to_screen`) and growth of the plant groups |
| `core/layers.py` | Draw order (z) of every layer |
| `core/life.py` | Health, ageing, breeding and death rules; the only writer of `health, age, sex, energy, breed, eggs, alive` |
| `core/stream.py` | Live stream through `ffmpeg`. `world.stream` is read-only for modules; only the ui emits `STREAM`, after asking the player |
| `core/paths.py` | Where assets, cache and screenshots live, from source and in the packaged executable. Never build these paths from `__file__` |
| `core/protocols.py` | `build(world) -> Module(systems, layers)`; `System.update(world, dt)`; `Layer.draw(screen, world)` |

Your package exposes `build(world) -> Module`. `update` receives `dt` in seconds already scaled
by the game speed (0 when paused). `draw` must not change world state.

## Code rules

- Python 3.12, pygame-ce 2.5 and numpy only. No other packages, no image or sound files: every
  texture and sound is generated in code (procedural), at `build()` time when possible.
  Only exception: `assets/backdrop.png` (generated photo-like back wall, used by hardscape as
  `BACKDROP`; optional, there is always a procedural fallback).
- Performance is part of realism: 60 fps at 1280×720. Stay inside your frame budget
  (`core/config.py: BUDGET_MS`, shown by `--report` and the F3 overlay).
  - No per-pixel Python loops per frame. Pre-render to Surfaces in `build()`, then blit, scroll,
    rotate or alpha-blend them. numpy per frame only on small arrays (≤ 320×180).
  - Cache rotated/scaled sprites; prefer `special_flags=pygame.BLEND_ADD / BLEND_MULT / BLEND_RGBA_MULT`.
  - Anti-aliasing: draw at 2–4× size then `pygame.transform.smoothscale` down; soft edges with
    `pygame.transform.gaussian_blur` / `box_blur` at build time.
- Realism checklist: no pure saturated colours, no hard black outlines, soft shading (light from the
  top lamp), depth (things further back are smaller, bluer, dimmer), constant subtle motion.
- Draw daytime, fully lit colours. Night, global lighting and the glass are done by `render`.
- Start-up time matters (target: the whole game opens in < 4 s on the second run). Wrap expensive
  static painting in `core/cache.py: cached_surfaces(name, world.seed, build)`; it stores PNGs in
  `cache/` and rebuilds automatically when your code changes.
- Deterministic: use `world.rng` / `world.np_rng` (or a `random.Random` seeded from `world.seed`),
  never the global `random`.
- Type hints, short docstrings, English everywhere.

## How to run and check

```bash
cd aquarium   # every command runs from the project folder
conda run -n aquarium python run.py                       # play (window)
conda run -n aquarium python run.py --headless --seconds 6 --report --strict \
    --screenshot screenshots/me.png --actions "1:feed:900,300;3:tap:700,450"
tools/check.sh                                            # every check; must pass before you report
tools/shots.sh                                            # standard screenshot set in screenshots/
```

Look at your screenshots (open the PNG) and compare with the visual targets in your task file
before you report. Your final report must list: files changed, what is done, what is not done,
the `--report` timings of your module, and any request to the orchestrator.
