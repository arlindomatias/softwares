# Plan

## Milestone 3: saltwater paludarium

Specification: [`tasks/saltwater.md`](tasks/saltwater.md).

- [x] Branch and isolated worktree.
- [x] User choices and visual references.
- [x] Tank contracts, marine geometry, species, and lifecycle.
- [x] Independent state, saves, and switching infrastructure.
- [x] Hardscape, corals, mangroves, and animal sprites.
- [x] Marine rendering, behavior, and ecosystem.
- [x] Switching controls, shop, and marine sound.
- [x] Regression tests and strict interaction scenarios.
- [x] Visual comparison and performance review.
- [x] User follow-up: same waterline as freshwater (180 px), dense rear reef
      filling the dark background, sponges, shells, and larger plants/branches.
- [x] User follow-up: planted driftwood trunk, mangrove saplings, visible lamps,
      depth in the rear reef, cast shadows, clearer fish, fewer and larger corals.
- [x] Front reef and layout groups rebuilt as small 3D models rendered in code (Opus 5.6).
- [x] Rock in the same style: piles of rounded boulders, a natural arch, 12 caves of five
      kinds, sunken branches; corals recomposed; fish enter the caves and use the tunnel.

### State (2026-12-30)

Reference photos are not in git (third-party images).
Art agents (corals, rock) use Opus 5.6 medium; others Sonnet.

- [x] Centre pile no longer reads as a face; rounder loose stone.
- [x] Cave visits slide in head first, shrink and darken (`Fish.rim`, `Fish.recess`).
- [x] Contact shadows on sand; feet and shells sunk into the bed.
- [x] Hair-fine algae swaying behind the reef (`scenery/plants_marine_hair.py`).
- [x] Blue tang (`tang` style) and red starfish (`star` kind and style).
- [x] Motion checked in a real window; algae sway at 18 images/s (steps of about 1 px).
- [x] Saltwater snails keep to sand, stones and the end panes, where a side view looks right.
- [x] Emersed plants as 3D models (`scenery/plants_marine_leaves.py`); trunk, forks and roots as
      one relief (`scenery/hardscape_marine_wood.py`).
- [x] Reef colonies rooted in the rock, like the freshwater ornaments in the sand: the rock closes
      over the foot and the shadow starts there (`_root`, `_lay` in `scenery/plants_marine.py`).
- [x] Circulation pump on the right pane, where the current starts (`render/pipes.py`). No air
      stone: bubbles would spread salt over the lid and the plants.
- [x] Executable: broken corals fixed (numpy's OpenBLAS limited to one thread), both tanks tested in
      the build, artwork bundled (`prebuilt/`) so the first start does not paint for minutes.
- [x] Anemone for the clownfish (`core/marine.py: ANEMONE`, `scenery/plants_marine_anemone.py`): swaying
      tentacles in two layers, the fish between them; they hide and sleep in it (`behavior/reef.py`).
- [x] Three coral groups moved off the caves (310, 565, 841); the fixed colonies stay where they were
      (`_PLANNED` in `scenery/plants_marine.py`).

Orchestrator: Opus 5.5. Agents run as OpenCode subagents, each owning one package (see `AGENTS.md`).
Wave 1 used free models (stopped by the free-tier limit); since wave 2 every agent uses Sonnet 5.5 (medium).

## Milestone 1: first playable, realistic tank

- [x] orchestrator: contracts (`core/`), terrain geometry, main loop, placeholders, checks, task specs
- [x] orchestrator, FIRST when agents run again (image itself still to generate): `docs/tasks/backdrop.md` (water to 75 % of the
      height, `WATER_TOP = 180`, terrain rework, generated photo-like backdrop `assets/backdrop.png`),
      then update every task spec before relaunching agents
- [ ] render (DeepSeek V4.1 Flash, max): `docs/tasks/render.md` (stopped by the free-tier limit, nothing written)
- [ ] hardscape (Muse Ember 1.1, high): `docs/tasks/hardscape.md` (code written, to review)
- [ ] plants (Iceman; Tidepool Alpha unavailable): `docs/tasks/plants.md` (code written, to review)
- [ ] creatures (Hy4 flash, high): `docs/tasks/creatures.md` (stopped by the limit, partial, working)
- [ ] behavior (Big Pickle): `docs/tasks/behavior.md` (stopped by the limit, partial, not wired)
- [ ] ecosystem (SubQ Savant 1.4, high): `docs/tasks/ecosystem.md` (code written, to review)
- [ ] ui (MiMo-V2.6-Flash): `docs/tasks/ui.md` (stopped by the limit, nothing written)
- [~] audio (Nemotron 3.5 Lightning): `docs/tasks/audio.md` (done; fix volume of `food_eaten`, pan, bubble loop, continuous scrub/siphon)
- [ ] orchestrator: review, integrate, frame budget
- [ ] tests (Flint 1.1): `docs/tasks/tests.md`
- [ ] visual QA (Nemotron 3.5 Super VL, high): `docs/tasks/visual_qa.md`, 2–3 rounds of fixes

Reserve models if an agent fails: Nemotron 3.5 Super VL, local Ollama (gemma4 12B).
The OpenCode free tier has an account-level usage limit: plan waves so that the most important
modules run first.

## Session 4 (2026-12-17): Claude Code subagents (Sonnet, medium)

- [x] orchestrator: full screen (F11 / Alt+Enter, Esc leaves it, `--fullscreen`, `events.FULLSCREEN`)
- [x] ui: full-screen toolbar button, help line, toast
- [x] render: diver bubble column reviewed, 4.2–4.6 ms (budget 5), disk cache (warm build ~0.45 s)
- [x] tests: 86 module tests (`--runslow` for the performance test); one xfail: PROPS paints past `WRECK_BOX`
- [x] orchestrator: cache entries per seed, atomic publish (suite 41 s cold, 22 s warm)
- [ ] visual QA round 1 (`docs/qa/round-1.md`), then fix rounds by owner module

## Milestone 2: living tank, real time, shop and editing (requested 2026-12-17)

Requested by the user on 2026-12-17. Nothing here is implemented yet. Open decisions are listed at
the end; specs go to `docs/tasks/m2-<feature>.md` before agents start.

### Features

| # | Feature | What the user asked for | Owners |
|---|---|---|---|
| F1 | New species | Nerite snail (eats glass algae), betta, ramirezi (German blue ram), pencilfish, and a crab or a small frog on the land | core (`species.py`), creatures, behavior, ecosystem, audio |
| F2 | Life cycle | Animals age (juvenile → adult → old); shrimp (and possibly other species) reproduce; fry/shrimplets hide in moss and plants and grow up | core (fields, events), behavior, creatures, ecosystem |
| F3 | Health | Animals get sick when the water is dirty (clamped fins, faded colour, slow, hiding) and recover after water changes / clean water | ecosystem (water → health), behavior, creatures (visual cues), ui (info) |
| F4 | Shop | Buy fish, plants and ornaments with coins earned by caring for the tank | core (inventory, coins, events), ui, ecosystem (bioload) |
| F5 | Real clock | The tank's date and time are the PC's date and time | core (clock), ui, ecosystem (balance re-tuned for 1:1 time) |
| F6 | Freeze mode ("vacation") | Real time keeps passing but the tank freezes exactly as it is, for when the user cannot care for it; unfreezing resumes from that state | core (clock, save), ui |
| F7 | Rest mode | No UI at all, just the tank (screen-saver style, pairs with full screen) | ui |
| F8 | Manual lights | Lights can be switched on/off by hand. **Already exists** (`L`: schedule / on / off); add a visible toolbar button | ui |
| F9 | Layout editor | Drag and drop rocks, plants and the wreck; the layout is saved | core (data-driven layout + terrain from layout), hardscape, plants, ui |
| F10 | Left rock with caves | The left rock gets crevices, holes and overhangs that fish swim into and through (real collision and depth: parts of the rock in front of the fish) | core (`terrain.py`, layers), hardscape, behavior |
| F11 | Camera | Zoom with the mouse wheel and pan; photo mode (hide UI, save a PNG) | core (view transform), render, ui |
| F12 | Plant growth | Plants grow over time (height, new leaves, runners), and need pruning (new tool) | plants, ecosystem (nutrients/light), ui (prune tool) |

### Implied foundations (core, orchestrator first)

- **Save / load** (`core/save.py`): F2–F6, F9 and F12 need the tank to persist between runs
  (fish with age/health, plants' growth, water state, coins, inventory, layout, freeze state).
  JSON in the user data folder (`core/paths.py`), versioned, autosave every few minutes and on quit.
- **Real-time clock and offline catch-up** (F5): `World.time` from the PC clock; when the game
  opens after being closed, simulate the elapsed time in coarse steps (unless frozen, F6). The
  current `SIM_MINUTES_PER_SECOND = 1` and the speed keys (+/−) conflict with this (decision D2).
- **Re-balance for real time**: hunger 0→1 in 72 h, algae growth, waste, plant growth and ageing
  must make sense at 1:1 time (a fish lives years, a shrimp ~1–2 years, a betta ~3 years).
- **Dynamic population**: fish/plants/ornaments can be added and removed at run time (shop,
  births, deaths): `World` lists + events (`BORN`, `DIED`, `PURCHASED`, `LAYOUT_CHANGED`,
  `PRUNED`, …); creatures must build sprites for new species/ages lazily (cached).
- **Data-driven layout** (F9, F10): `terrain.py` built from a layout description (positions of
  rocks, wreck, diver, driftwood, plants) instead of constants; scenery caches keyed by layout.
- **View transform** (F11): every layer draws to the 1280×720 world surface; the camera scales
  and crops it to the screen; mouse positions map back to world coordinates.

### Order (revised by the user, 2026-12-17)

The user put new species, the shop and the left rock first; health and the life cycle come last.

1. DONE: foundations (save/load, real clock, catch-up, freeze, rest mode, lights button), heater.
2. New species + dynamic population (F1; spec `docs/tasks/m2-species.md`).
3. Shop + coins (F4).
4. Left rock caves (F10).
5. Layout editor (F9): DONE 2026-12-18, version 1 (items move along the sand and flip; the driftwood
   stays attached to the land).
   Camera + photo mode (F11) and plant growth + pruning (F12): 2026-12-18, spec
   `docs/tasks/m2-camera-growth.md`.
6. Health (F3, incl. temperature ranges per species), life cycle (F2), death (D1).

Freeze (user decision 2026-12-17): animals keep moving, only tank parameters stop.

### Original suggested order

1. Foundations: save/load, real clock + catch-up + freeze mode (F5, F6), re-balance; manual lights
   button (F8) and rest mode (F7) are small and can go with them.
2. Living tank: health (F3), life cycle (F2), new species (F1).
3. Scenery: left rock caves (F10), plant growth + pruning (F12).
4. Player tools: camera + photo (F11), shop (F4), layout editor (F9, the largest).

### User decisions (2026-12-17)

- D1: Animals **can die** (old age, long illness, starvation). The body sinks and stays until the
  user removes it with the siphon.
- D2: The real clock is the only clock: the speed keys (+/−) are **removed**; pause (Space)
  becomes the freeze mode (F6).
- D3: While the game is closed (and not frozen) **time passes**: on start the game simulates the
  elapsed time (catch-up). Freeze mode is the way to stop time for trips.
- D4: Coins come from **all of**: daily care (feeding on time, cleaning, water changes), a daily
  bonus for clean water and healthy animals, selling grown fry/shrimplets back to the shop, and a
  **starting amount** to stock the first tank.
- D5: **Both** a crab and a small frog on the land (the land needs walkable surfaces/collision for
  them; the crab may also enter the water).
- D6: Layout editor: **free placement inside the water area** (rocks, plants, wreck, diver,
  driftwood on the sand/floor); the land and the waterfall stay fixed.

### Step 1 status (2026-12-17)

- [x] core: clock modes, freeze, rest_mode, save/load, catch-up, autosave (543551b, fc22189)
- [x] behavior: simulated minutes, `fast_forward` (82e399a)
- [x] ecosystem: simulated minutes, `fast_forward` (0.17 s for 60 days), `save_state` (ac49212)
- [x] ui: speed keys removed, Space = freeze, PC date clock, lights/freeze/rest buttons, rest mode `R` (e1e9509)
- [x] tests: ui, fast_forward and save tests (b484376); 122 tests; README (9523fee). Step 1 DONE.

Measured catch-up after N days away (no feeding): 1 d hunger 0.60, health 1.00; 2 d health mean
0.62, min 0.20; 3 d+ health at the 0.20 floor. **Re-balance in step 2 (health)**: at real time this
is too harsh (healthy adult fish survive 1–2 weeks without food). Target: a 2–3 day weekend away
leaves fish hungry but healthy; starvation damage starts after ~5–7 days; death (D1) only after
~2–3 weeks without food, or sooner with bad water / old age / disease. Hunger for behaviour (eager
feeding) can keep the 72 h scale; the health response needs a separate, slower starvation clock.

### Life and stream status (2026-12-18)

- [x] core: `core/life.py` (health, ageing in real time, breeding, death, catch-up), tests
- [x] ecosystem: water log for the catch-up, dead bodies release nitrogen over 4 days
- [x] creatures: size by growth, old / sick / dead looks, eggs on shrimp and crab, shop portraits
- [x] ui: new scissors with cutting animation, look tag, life toasts, shop icons
- [x] behavior: bodies sink and rest, sick animals slow and hiding, young ones shy and foraging
- [x] live stream (`docs/tasks/stream.md`): module, ui button; tested from a real window to a local RTMP
  receiver (h264 720p30 + game sound, push 0.27 ms). Not tested: a real YouTube or Twitch broadcast, hours of use

The re-balance asked for above is done: hunger keeps the 72 h scale and `Fish.energy` is the slower
starvation clock (17 days of reserves; the health suffers from about day 9, death at about day 20).

### Visual QA round 3 (2026-12-21)

- [x] W2, W3, W8, W9, W14 (`docs/qa/round-3.md`)
- [x] W1, W5, W10, W11, W12, W13 (2026-12-22, `docs/qa/round-4.md`)
