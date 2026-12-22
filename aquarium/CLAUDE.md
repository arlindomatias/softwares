# Paludarium (`private/aquarium/`): orchestrator memory

Realistic freshwater paludarium in **pygame-ce** built by AI agents (OpenCode subagents). I (Claude,
Opus 5.5) am the **orchestrator**: I own `src/aquarium/core/`, `docs/`, `tools/`, `AGENTS.md`,
`README.md`, `run.py`, `tests/conftest.py`, `tests/test_core.py`, `scenery/__init__.py`. Agents
own one package each (table in `AGENTS.md`); their specs are in `docs/tasks/<agent>.md`.
Progress checklist: `docs/plan.md`. Talk to the user in pt-BR, write files in English.

This is a game, not a data project: the global data layout (`data/`, `results/`, Snakemake, report)
does not apply here (decision 2026-12-13). Env: `envs/aquarium.yaml` (name `aquarium`, Python 3.12,
pygame-ce 2.5.2, numpy 2.1.3, pytest) + lock `envs/aquarium.linux-64.pin.txt` (pip pins as comments).

## User decisions (2026-12-13)

- Engine: pygame (I chose pygame-ce, drop-in fork, faster). Fixed 1280×720, `pygame.SCALED`.
- Priority: visual realism first, but interactive: feed, clean (scrub glass algae, siphon waste,
  water change), tap glass, mist the land, lights.
- Tank: freshwater, planted, **paludarium** style (land with moss, waterfall, mist).
- Agents other than me: first free OpenCode models; they all hit the account-level free-tier limit.
  **Since 2026-12-13 the user switched every subagent to `claude-agent/sonnet#medium`.**
- Background: option "2" — generated photo-like backdrop (`assets/backdrop.png`, prompt in
  `assets/README.md`) behind procedural content; water fills 75 % of the height (`WATER_TOP = 180`,
  done in `bf83fe9`). The image is NOT generated yet: the default image model
  (gemini-nano-banana-3) needs OpenCode balance (empty); free image models exist (Seedream 5.5,
  Grok Imagine 2.0) but I may only pick a model if the user asks. Hardscape has a procedural
  fallback.

## Architecture (all in `src/aquarium/core/`)

- `config.py` constants (14 px/cm, water line y=250, 1 sim min per real s, budgets per module).
- `terrain.py` fixed geometry (land polygon left with waterfall ledge, substrate, 2 rocks, driftwood
  capsules) + queries (`solid`, `in_water`, `floor_y`, `top_y`, `clearance`, `repel`), `current_at`.
- `world.py` `World` (clock/light, fish, food, waste, water, tool, wetness, volume/muted) and
  `Fish`/`Food`/`Waste`/`WaterState`, with field ownership comments.
- `species.py` 6 species: neon tetra 12, harlequin rasbora 8, panda cory 5, otocinclus 3,
  honey gourami 2, cherry shrimp 10.
- `events.py` event bus with a fixed list of events; `layers.py` z order; `protocols.py`
  `build(world) -> Module(systems, layers)`.
- `app.py` loop; module order ui → ecosystem → behavior → scenery → creatures → render → audio;
  a module that fails to load is skipped unless `--strict`. CLI: `--headless --seconds --report
  --screenshot --warmup <sim min> --hour --actions "t:feed:x,y;t:tap:x,y;..."`. F3 overlay, F12 shot.
- Checks: `tools/check.sh` (compileall, pytest, strict headless run with scripted actions + report);
  `tools/shots.sh` standard screenshots (day, feeding, startle, dirty, cleaning, misted, sunset, night)
  into `screenshots/` (git-ignored).

## Status (2026-12-13, end of session 1)

Committed: `fd3d0be` foundation (contracts, terrain, loop, placeholders, specs). Not pushed.
Everything below is **uncommitted** agent output, not yet reviewed:

| Agent | Model | Session | Result |
|---|---|---|---|
| render | DeepSeek V4.1 Flash max | ses_d8e340c2cffeBg2M29KutizwqN | stopped (free limit); wrote nothing, placeholder still there |
| hardscape | Muse Ember 1.1 high | ses_d8e33fbc4ffecN7Qi3SIEvIKg1 | stopped ("Endpoint is unavailable"); `scenery/hardscape.py` written, to review (screenshots `hardscape-*.png` exist) |
| plants | Iceman (Tidepool Alpha was "unavailable") | ses_d8e3377aeffeSiPku2Z178wrWE | cancelled before reporting; `scenery/plants.py` written, to review |
| creatures | Hy4 flash high | ses_d8e33d7ffffegEp8rha8l1Sta2 | stopped (free limit); partial but working (`sprites.py`, `profiles.py`, `preview.py`); close-up looks crude: rasbora wedge is a hard triangle, cory mask misplaced, gourami throat blob |
| behavior | Big Pickle | ses_d8e33c322ffeD9vPey7yB1fhtm | stopped (free limit); wrote `brain.py`, `motion.py`, `senses.py`, `tuning.py` but `__init__.py` is still the placeholder (not wired) |
| ecosystem | SubQ Savant 1.4 high | ses_d8e33b0c2ffeCV3Cav52wsXEuB | cancelled before reporting; `__init__.py`, `model.py`, `particles.py`, `draw.py`, `sprites.py` written, to review |
| ui | MiMo-V2.6-Flash | ses_d8e33a020ffeavbmCLTq7B7eWh | stopped (free limit); wrote nothing |
| audio | Nemotron 3.5 Lightning | ses_d8e33902cffe7ny4c9Y3GuQ67z | done; works, no clipping (`python -m aquarium.audio.export_wavs` with PYTHONPATH=src). Bugs to fix: `play_one_shot` overrides the low `food_eaten` volume (loud plop per bite), no stereo pan or pitch variants, no filter bubble loop, scrub/siphon not continuous |

"Free usage limit reached" hit 4 different free models within minutes: it is an **account-level**
limit of the OpenCode free tier, not per model.

## Next steps

0. DONE except the image (see above). **Was: pending user decision (2026-12-13), do it before relaunching agents, not earlier:** photo-like
   background in the style of the user's reference photo (dense emersed wall with ferns,
   bromeliads, spider wood, moss), via option "2": generate our own image for our layout (do not use
   the user's photo), used only as `BACKDROP`, with procedural water/plants/fish in front. Water
   must fill ~75 % of the height (`WATER_TOP = 180`). Full spec: `docs/tasks/backdrop.md`.
1. Ask the user how to continue (pending question): wait for the free limit to reset, local Ollama
   models (gemma4 12B, qwen3.5 4B), Claude Sonnet/Haiku as agents (needs authorisation), or I finish
   the stopped modules myself (my recommendation for render, creatures, behavior).
2. Review each module: read the code, `tools/check.sh`, `tools/shots.sh`, look at the screenshots,
   check `--report` budgets; commit module by module once verified.
3. Second wave: tests (`docs/tasks/tests.md`, planned Flint 1.1), visual QA
   (`docs/tasks/visual_qa.md`, Nemotron 3.5 Super VL high, writes `docs/qa/round-N.md`), then 2–3
   realism fix rounds.
4. Subagent launch pattern: `general` agent with `model` = `opencode/<id>#<variant>`; the prompt
   tells it to read `AGENTS.md` + its task file, write only its files, name screenshots
   `screenshots/<agent>-*.png`, not run `tools/shots.sh`, not commit, ignore check failures caused
   by other agents' files.

## Session 2 (2026-12-13): wave 2 with Sonnet medium

Launched in parallel, each told to review the previous partial code: render ses_d8e136b81ffeHJIQdWXtQguTcd,
hardscape ses_d8e1353afffeoRlOotcRa0j1fF, plants ses_d8e133da8ffe1bbK9D63pdxwFg,
creatures ses_d8e1326c4ffebUbzG098Upd3L4, behavior ses_d8e13110dffexuO8srvEJDqsGt,
ecosystem ses_d8e12fcbefferoU423j3F4jTiv, ui ses_d8e12e931ffeU2n2liFZ5hHVBg,
audio (bug fixes) ses_d8e12cb86ffex2iju1261AMKzN.
Done and committed in session 2: audio d5b7e15, hardscape 9824c36, creatures dd79826, ui (next commit).
Backlog for the realism/QA round: driftwood twigs look like spikes (stick insect); scenery build 5–7 s
and creatures 3.6 s (consider a disk cache in `cache/`); optional `WATER_CHANGE_START` event so audio
pours during the 4 s ui progress bar; re-measure all budgets on an idle machine (agents ran in
parallel, load 9–13); Salvinia missing; plants do not react to fish/taps.

## Status after session 2 (2026-12-13, pushed 8e96b98)

All 8 modules implemented by Sonnet agents, reviewed and committed: audio, hardscape (+ background
roots/boulder `BACK_FAR`/`BACK_MID`, data in `scenery/hardscape_back.py`), plants, creatures,
behavior, ecosystem, ui, render. Full game idle: ~9 ms/frame mean (render ~4 ms, scenery ~2.9 ms).
User decisions this session: subagents use Sonnet medium; water 75 % (WATER_TOP 180); fish swim in
front of the left rock and the driftwood (collision = substrate + rocks only; `visual_solid`,
`back_y` for drawing); underwater background aquascape (spec `docs/tasks/background_aquascape.md`,
user reference photo `~/Desktop/f6698f496df65c9bdce83e0d46b1bf56.webp`).
Balance: hunger 0→1 in 72 h, 0.35 per flake, pinch = 16 flakes; algae ~0.3 top half at day 3.
In progress: plants agent adding background plants (ses_d8e133da8ffe1bbK9D63pdxwFg).
Next: tests agent (`docs/tasks/tests.md`), visual QA (`docs/tasks/visual_qa.md`), backlog above,
render in check.sh scenario ~5–6 ms (borderline), backdrop image still not generated.

## Session 3 (2026-12-15)

Session 2 ended with the Claude 5-hour usage limit (all Sonnet subagents stopped at once); the user
committed the partial state as `9e3c7e4 aquarium` (pushed). Added in session 2 after the last notes:
shipwreck ornament on the left (`PROPS` z 29 between `CREATURES_BACK`/`CREATURES`, split at
`config.PROP_DEPTH` 0.5, `config.WRECK_BOX`, no collision; spec `docs/tasks/shipwreck.md`, user
reference `~/Desktop/images.jpeg`), diver air stone (`config.DIVER_BASE`,
`AIR_OUTLET`, collision capsule `terrain.DIVER`; spec `docs/tasks/diver.md`), background plants.
Resumed on 2026-12-15: hardscape (wreck fuller + diver), render (diver bubbles, ≤ 5 ms), audio
(bubbles from the diver), behavior (no depth crossing over the wreck). Running 4–5 Sonnet agents in
parallel drains the 5-hour limit quickly: keep waves small.

## Paused by the user (2026-12-15)

Committed locally, NOT pushed: fb61aec (wreck + diver + behavior), 2a8aca8 (core/cache.py),
30961c6 (hardscape/plants cache), 0197f3c (creatures cache).
Render agent (ses_d8e136b81ffeHJIQdWXtQguTcd) interrupted mid-work: uncommitted, unreviewed changes in
`render/state.py` and `render/water.py` (diver bubble column bursts/glugs, performance; render was
5.6–6 ms in check.sh vs 5 ms budget). Cold build times: scenery 13.7 s, render ~2.6 s, creatures
2.5 s; warm: hardscape 0.16, plants 0.16, creatures 0.05 s. To resume: review/finish render (then
`cached_surfaces("render", ...)`), measure start-up and frame budgets on an idle machine (scenery
measured 3.3–4.2 ms under load vs 3.5), then tests agent and visual QA. Keep agent waves small
(Claude 5-hour limit).

## Session 4 (2026-12-17)

Subagents now run as Claude Code `Agent` subagents (model sonnet, effort medium), not OpenCode.
Baseline on an idle machine: check.sh passes, frame mean 10.3 ms, render 5.17 ms (over 5).
Done by me: full screen (commit 54adfb8): `events.FULLSCREEN` (on: bool | None = toggle),
`world.fullscreen` (core writes), F11 / Alt+Enter toggle, Esc leaves full screen before quitting,
`--fullscreen`, scripted action `fullscreen[:0/1]`, test in test_core. Tested a real toggle on Wayland.
Wave 1 launched in parallel: render (finish 506e7d5 WIP, ≤ 5 ms, cached_surfaces), ui (full-screen
button + help line, spec section at the end of docs/tasks/ui.md), tests (docs/tasks/tests.md).
Next: review + commit each, then visual QA wave (docs/tasks/visual_qa.md) and fix rounds.
Wave 1 done and committed: ui 8f26275, tests a4668b0 (86 tests, `--runslow`), render 8d1308c
(4.2–4.6 ms, render cache), cache per seed + atomic publish, plan 038ae97. Warm start-up 3.2 s.
Visual QA round 1 committed 67ba136 (`docs/qa/round-1.md`, issues V1–V25; QA can be wrong: agents
verify first; V25 shrimp is creatures, V23 foreground leaves is plants).
Fix wave A launched: render (V6 caustics, V7, V15, V18, V20), creatures (V2, V3, V19, V25),
plants (V8 Salvinia, V10 reactions, V11, V12, V23). Fix wave B still to launch: behavior (V1, V4,
V24), hardscape (V5 wreck smudge = the PROPS overhang xfail, V9 twigs, V13, V14, V22),
ecosystem (V16, V17), ui (V21). Then QA round 2.
Wave A committed: creatures 1e14beb, render 2f26b09 (caustics visible), plants 334f118 (Salvinia,
sway, foreground). After wave A with Firefox load ~2.5: frame mean ~11.3 ms, scenery 3.1–3.4 (3.5),
render 5.1–5.6 ms (slightly over 5 again): decide later (optimise or raise the budget; total is far
under 16.7). Wave B launched: behavior (V1, V4, V24), hardscape (V5, V9, V13, V14, V22, static only),
ecosystem (V16, V17). ui V21 still to do, then QA round 2.
Wave B committed: hardscape dd53292 (wreck xfail removed, now passes), ecosystem 1207d08 (algae
patchier, same mean: top half 0.135 at day 3 vs 0.138 before; the old "0.3" note was measured
differently), behavior 082c98e. Wave C launched: render (glass algae visibility per ecosystem's
request + back under 5 ms), plants (V5 foliage blob right of the wreck bow, x 545–610), ui (V21
toolbar contrast/pipe). Then QA round 2 (docs/qa/round-2.md).
Wave C committed: ui 5f7aa54, plants 142fcf8, render (algae visible, draw 3.7–4.3 ms), shots.sh
cleaning scrub moved to the left wall where algae grow (c36ee2e). QA round 2 launched
(docs/qa/round-2.md with a round-1 status section).
QA round 2 committed d06e321: scores water 7.5, hardscape 7.5, plants 7, creatures 6.5, particles 7,
ui 8.5, composition 7.5 (all up from round 1); 22/25 round-1 items fixed or improved. New issues
W1–W15. Its claim "cleaning.png identical to dirty.png" is wrong (48k px differ, 3.5k in the scrub
area) but the scrub effect is weak in a still. Next fix wave (not launched yet): hardscape W1 (wreck
base seam/contact shadow), creatures W2/W14 (cory marks, shrimp), behavior W3–W5 (use the right side,
feeding separation, corys avoid diver), plants W10–W12 (curved AA blades, background shrubs, Salvinia
edges), ecosystem/render W6 (day-4 algae now too strong), render W8/W9 (sunset warmth, black
waterline at dusk). Many local commits not pushed yet (since 903b6a7).

## Milestone 2 requested (2026-12-17)

The user asked for: new species (nerite, betta, ramirezi, pencilfish, crab or frog on land), life
cycle (ageing, reproduction, fry), health (sick in dirty water, recover), shop with coins, tank
clock = PC clock, freeze ("vacation") mode where real time passes but the tank stays as it is,
rest mode (no UI), manual lights (already exists as `L`; add a button), layout editor (drag
rocks/plants/wreck), left rock with crevices/holes/overhangs fish swim through, camera (wheel zoom,
pan, photo mode), plant growth + pruning. Full plan, implied foundations (save/load, real clock +
catch-up, dynamic population, data-driven layout, view transform), order and open decisions D1–D6
are in `docs/plan.md` "Milestone 2". Nothing implemented yet.
User decisions for milestone 2 (2026-12-17): animals can die (body stays until siphoned); speed
keys removed, Space = freeze mode; time passes while closed (catch-up on start); coins from care,
daily health bonus, selling grown fry, plus starting coins; both crab and frog on the land; layout
editor = free placement in the water area, land and waterfall fixed. Recorded in docs/plan.md.

## PAUSED 2026-12-17 (user: wait for the 5-hour limit reset) during M2 step 1

Committed: core contracts for step 1 (clock modes, `world.frozen`/`rest_mode`/`wall`/`created`,
`paused` alias, FREEZE event, optional `fast_forward`/`save_state`/`load_state`, `core/save.py`,
`paths.SAVE_FILE`, spec `docs/tasks/m2-foundations.md`). NOT done yet by me: `core/app.py` wiring
(real mode when not headless and no `--hour`: `--hour` default None; load save → apply_core →
build → apply_modules → fast_forward(min(absence, CATCH_UP_MAX_DAYS)) → sim_minutes += minutes;
step uses `world.frozen`; FREEZE handler in bind_core_events; autosave every AUTOSAVE_SECONDS,
on quit and on freeze; `--new` (move old save to tank.json.old), `--save PATH`; headless never
saves), test_core tests (save round-trip, freeze, real clock, catch-up hook calls).
Agents stopped mid-work (uncommitted, unreviewed partial edits may exist): ecosystem (sim minutes +
fast_forward + save), behavior (sim minutes + fast_forward), ui (remove speed, Space=FREEZE, real
date clock, lights/freeze/rest buttons, rest mode `R`). On resume: `git status`, review or relaunch
each with the same prompts (spec covers them), then tests agent updates speed/pause tests.

## Resumed 2026-12-17 (later): M2 step 1

Done by me: app wiring fc22189 (real mode when windowed without `--hour`; `--hour` default None;
save at `save/tank.json`, autosave 2 min + on freeze + on quit; catch-up capped at 60 days;
`--new`; `run(save_path=...)` forces real mode for tests). End-to-end check: save 26 KB, reload with
3 h absence → "3.0 h caught up". Relaunched agents: ecosystem, behavior, ui (same prompts).
Backlog: hardscape.py:132 comment says world.time is in simulated minutes (wrong; it is real
seconds; dividing by SIM_MINUTES_PER_SECOND=1 is a no-op): fix next time hardscape is touched.
Next after the agents: tests agent updates speed/pause tests and adds module fast_forward tests;
then M2 step 2 (health, life cycle, species).
M2 step 1 DONE (2026-12-17): behavior 82e399a, ecosystem ac49212, ui e1e9509, tests b484376
(122 tests), README 9523fee, plan updated. check.sh: frame 11.4 ms, every module in budget.
Real windowed run created the user's tank `save/tank.json` (26 KB). Leftovers: test_render.py:171
sets world.speed=60 (harmless); ui/controller.py uses `dt / world.speed` (speed stays 1, fine).
Next: M2 step 2 (health re-balance + death D1, life cycle, new species incl. crab/frog on land).

## 2026-12-17 (evening)

- User reported NH3 and turbidity rising too fast in real time: demo-clock magnitudes. Fixed
  cec760b (NITROGEN_PER_FLAKE 0.05 -> 0.004, TURBIDITY_PER_FEED 0.01 -> 0.003); user's save had 5.5
  ppm pending digest, scaled x0.08 (backup save/tank.json.before-fix). Lesson: every per-event
  amount and rate must be checked at real time, not only at demo speed.
- Web version (pygbag) tried and DROPPED by the user ("esquece a versão web"); all web code reverted.
  Cosmopolitan APE is not viable for pygame (SDL needs per-OS GUI). Workflow now builds Windows +
  Linux (a8b6a9b; Linux tested locally: 45 MB onefile, smoke test OK).
- User asked for temperature control: core c1314de (heater_on, heater_setpoint, heater_heating,
  room_temperature, saved); agents ecosystem (physics, thermostat, fast_forward) and ui (+/−
  setpoint, heater button, panel) running.
- Heater done: ecosystem 5f7e120 (tau 300 min to room temp, 1 C/h heater, +-0.2 hysteresis), ui 4ea6533
  (T toggles, +/- setpoint, panel row). User decision: freeze keeps animals moving, only parameters stop
  (645591b: world.minutes_per_second property = 0 while frozen, real dt goes to systems).
- Ecosystem agent ran `git stash` while others edited (restored by hand): tell agents never to use
  git stash/checkout/reset.
- Pushed b8d41f7. USER RE-PRIORITISED (2026-12-17): new species, shop, left rock (then editor,
  camera, plant growth) BEFORE health/life cycle (docs/plan.md "Order (revised)").
- Step 2 (species) in progress: core contracts uncommitted (species fields habitat/temp_range/
  territorial/price, 6 new species count 0, World.add_animal/remove_animal, ANIMAL_ADDED/REMOVED,
  terrain.land_y/random_land_point/land_walk_x, save next_animal_id, --stock + stock action, tests;
  spec docs/tasks/m2-species.md). Game crashes in creatures until the creatures agent finishes
  (commit core together with it). Agents running: creatures, behavior. Default chosen by me: new
  species only via shop/--stock (count 0) — mention to user.
- Shop started (user: "começa a loja"): core/economy.py (Economy as modules["core"], BUY/SELL/
  COINS/SHOP_REFUSED, world.coins saved, START_COINS 60, capped care rewards, daily bonus 20:00,
  limits betta 1 / ram 2 / frog 3 / crab 4, MAX_ANIMALS 90), tests/test_economy.py (8 pass),
  spec docs/tasks/m2-shop.md; ui agent running. Audio coin sounds: later wave. All uncommitted.
- Rock caves started (user request): core terrain.CAVES (grotto, tunnel, 3 holes, crevice, nest,
  2 land burrows), cave_at/in_cave/caves_for, Fish.shelter, layers CREATURES_CAVE 16 / ROCK_FRONT 17;
  spec docs/tasks/m2-rock-caves.md (also user-reported wreck mast seam). hardscape agent running;
  creatures (cave layer) and behavior (cave use) go after the behavior species work finishes.
- Committed: core 1e5870a (species, shop, caves core), creatures 9881aad, behavior e5b2b23,
  ui 52d2319, README. check.sh all passed (144 tests), 56 animals stocked: frame 10.1 ms,
  behavior 1.76 ms. Running: hardscape (caves + mast seam), behavior (cave use), creatures (cave layer).
  Later: audio coin sounds; ecosystem: grazing snails clear glass algae (state graze, depth 1.0).
- Committed creatures cave layer 284091e, hardscape caves + mast fix 65344e8. Pending: plants must
  leave ~25 px around land burrows (178,112), (338,128) uncovered; scenery measured 4.22 ms in check
  (plants layers, load 2.5) -> re-measure idle; behavior cave use still running.
- Committed plants burrows 82f49b7, audio 033207f, behavior caves (after it). check.sh all passed
  (145), frame 10.2 ms. F10 (rock caves) DONE. Next per user order: layout editor (F9), camera (F11),
  plant growth (F12); then health/life cycle. Fish inside the grotto are very dark (maybe lighten).
- User (2026-12-17): "quando puder dá git e push" -> commit AND push each verified piece without
  asking again in this session.
- Layout editor (F9) started: core f515e8c (core/layout.py: items along the sand, x + flip, solid
  items no overlap; terrain.rebuild in place ~90 ms; derived terrain.rocks/diver/diver_base/
  air_outlet/wreck_box/wreck_flip; MOVE_ITEM/LAYOUT_RESET/LAYOUT_CHANGED/LAYOUT_REFUSED;
  world.edit_mode, drag_preview; saved; tests/test_layout.py; spec docs/tasks/m2-layout-editor.md).
  Wave 1 running: hardscape (movable sprites), plants (placeable groups), ui (edit mode).
  Wave 2 to launch after: render (caustics masks, bubbles at air_outlet), behavior, ecosystem, audio.
  Driftwood stays fixed in v1 (attached to land) - tell user.

## Session 5 (2026-12-18): layout editor (F9) finished

- Commit `ed1dc48 pause` already held complete wave-1 code (hardscape, plants, ui). Wave 2 done by me, no
  subagents: render, behavior, ecosystem, audio read the terrain fields and react to `LAYOUT_CHANGED`;
  tests in `tests/test_layout_modules.py`.
- Rule: cached art (`cached_surfaces`) must be painted from `Terrain(Layout())`, never `world.terrain`
  (the user's save already had the diver moved, which would have poisoned the cache).
- Core: default positions are always allowed (rotala_c jumped 12 px on reload); solid items may not block
  the nest cave mouth. Wreck foot thins out at both ends.
- `../new_species/` species are in the shop (2026-12-18): amano_shrimp 5, java_loach 8, glass_catfish 9,
  goldstripe_rasbora 5 coins; count 0; art in `creatures/fish_shop.py` and `_LOOKS` in `shrimp.py`. `species.py` is
  the source of truth (sizes/colours corrected, differ from the YAML). `Anatomy.waves`/`shorten` = eel-like bodies,
  `_Painter.see` = see-through flank, `Tuning.nose`/`gulp` = cory style for the loach.
- Neighbour sums are reused every other frame above 45 animals (`brain.CROWDED`). With 79 animals: frame 13.4-13.8 ms,
  behavior 2.1-2.3 (budget 2) and scenery 3.7 (3.5), measured with Firefox and the file indexer running.
- F11 + F12 done 2026-12-18 (spec `docs/tasks/m2-camera-growth.md`; wave of 4 Sonnet medium agents: ui, plants,
  ecosystem, audio). Core: `camera.py` (layers below UI are drawn to a scene and scaled when zoomed, ~1.3-1.7 ms),
  `flora.py` (growth 0.35..1.30 per plant group, saved), events PHOTO/PHOTO_SAVED/PRUNE/PRUNED,
  `input.world_pos`, actions `camera`, `photo`, `prune`, `grow`. Every tool position is in tank coordinates.
  Growth art: `scenery/plants_growth.py` (growth 1.0 = original pixels; the cut is saved by its save_state).
- Zoomed sprites are only upscaled (soft at 4x): sharper creatures when zoomed is a possible later step.
- User (2026-12-18): subagents = Sonnet, medium effort.

## Requested by the user on 2026-12-18 (in this order)

1. Scissors (prune tool): better design, and an animation that opens and closes when it cuts (ui).
2. Health, life cycle and death of the animals (F3, F2, D1), **and they must reproduce** (fry / shrimplets).
   Standing decisions: D1 animals can die (old age, long illness, starvation), the body sinks and stays until
   siphoned; D3 time passes while closed (catch-up); D4 grown fry can be sold; frozen = nothing changes.
   **Ageing as in reality** (user, 2026-12-18): 1 tank day = 1 day of life (`life.LIFE_SPEED` = 1).
3. Better design of the fish icons in the shop (ui; today `ui/shop.py: silhouette` draws ellipses).
4. Option to live stream the tank's video to a platform such as YouTube (asked 2026-12-18, while item 2 was in
   progress). The stream key is a secret: never in git, in the tank save, in logs or on screen.
Work with Sonnet medium subagents; I do core contracts + spec first, then review.
Status 2026-12-18: items 1-4 done, reviewed, committed and pushed (`d85b945`, with F11 + F12). 317 tests, 10.7-11.0 ms per frame idle.
- Stream: `core/stream.py`, `V` key, frames pushed before the ui layers. Settings in `~/.config/aquarium/stream.json`.
  End-to-end test: real window -> local `ffmpeg -listen 1` with XDG_CONFIG_HOME on a temporary folder and a fake key.
  Never stream to a real platform from here: only the user goes live.
- **Sound capture trap:** `pw-record --target <playback node>` silently records the MICROPHONE. Always start it with
  `--target 0` and link our own node's ports with `pw-link`, then verify the link graph (what stream.py does).
- Measure budgets only after checking `uptime`: simulations left running by a subagent raised every module by 50 %.
- Never tested: a real broadcast on YouTube / Twitch, hours of streaming; nobody listened to the photo and prune sounds.

## Session 6 (2026-12-21): visual QA round 3

- Done by me, pushed in 42d02ec: W2, W3, W8, W9, W14, with 2 new behaviour tests. Status and open items: `docs/qa/round-3.md`.
- Corys crossing the diver must rise above the helmet before moving sideways (`bottom._cory_move`), or the
  rounded shoulder of the collision capsule holds them.
- The full suite takes 78 s in four parallel `pytest` parts against 139 s in one. Measure budgets alone, after the tests.

## Session 7 (2026-12-22): visual QA round 4

- Wave of 4 Sonnet medium agents closed W1, W5, W10-W13. Status and open items: `docs/qa/round-4.md`.
- New files: `behavior/rush.py` (turns at the food), `render/pipes.py`, `scenery/hardscape_bed.py` (sand against movable items).
- `Sprite.fine` (plants) = thin blades with half-pixel sway. Use it for any new thin plant.
- Scenery has almost no budget left (3.45 of 3.5 ms): new scenery art needs an optimisation first.
- With 79 animals behavior takes 2.3 ms calm and 2.9 ms while feeding (budget 2).
- Give each agent its own scratchpad subfolder: two agents overwrote each other's scripts.
