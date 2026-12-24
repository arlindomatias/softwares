# Health, life cycle, reproduction, death; scissors; shop icons (2026-12-18)

Read `AGENTS.md`, then `core/life.py` (the rules, already implemented and tested), the new `Fish` fields in
`core/world.py` and the events ANIMAL_DIED, EGGS, ANIMAL_ADDED (`reason="born"`), ANIMAL_REMOVED
(`reason="siphoned"`) in `core/events.py`. `core` and `ecosystem` are done. Nobody but `core/life.py` writes
`health, age, sex, energy, breed, eggs, alive`.

Facts the modules rely on:
- `fish.length_px` now includes growth (a newborn is 22 % of the adult length), `fish.scale` = size x growth,
  `fish.stage` = "young" | "adult" | "old", `fish.sick` = health below 0.5.
- A dead animal stays in `world.fish` with `alive=False, state="dead"`, `decay` 0..1 (4 days), until core
  removes it on SIPHON. Births arrive as ANIMAL_ADDED at the mother's position, any time, several at once.
- Frozen tank: no ageing, but animals still move. No new per-frame cost beyond the existing budgets.
- Scripted states for screenshots: `--actions "0:animal:cherry_shrimp,eggs,3;0:animal:neon_tetra,health,0.3;0:animal:panda_cory,age,5"`
  (fields age, health, energy, breed, eggs, hunger; health 0 kills at the next life step). `--stock id:n` adds animals.

## creatures
1. Size: draw every animal at `fish.scale` (today `size_b` clamps at 0.85): young animals must really look small,
   growth must not pop visibly, and the sprite cache must stay bounded (buckets of growth, finer when small).
   Newborns: slightly translucent, bigger eye impression if cheap. Shadows and mouth follow the scale.
2. Old: slightly paler / duller. Sick: faded colour and clamped fins (at least desaturated + thinner fins or
   narrower body), clearly different from a healthy one side by side but not cartoonish. Use few buckets.
3. Dead: pale, no swimming animation, lying on its side or belly up, fading further with `decay`. Never a horror
   effect. Crab, snail, frog, shrimp too.
4. `eggs > 0` on shrimp and crab: a visible egg cluster under the abdomen (cherry: yellow-green).
5. `world.portrait = fn` in `build`: `fn(species_id, width, height) -> Surface` (SRCALPHA, *straight* alpha, animal
   facing left, centred, fitted with ~2 px margin, transparent background, painted crisply at that size from your
   real artwork, any species incl. ones not in the tank). Cache it on disk (`cached_surfaces`) and in memory; the
   first call for a species may take at most ~60 ms warm. Must never depend on tank state.

## behavior
1. Dead animals: sink with a slow rocking drift and come to rest on the substrate/rock (`floor_y`), then stay;
   land animals just stay. No mind, no eating, no flocking, not counted by anything. A snail on the glass falls.
   Positions in `fast_forward` must be valid (a body rests on the floor after an absence).
2. Sick: slower, less schooling, stays near plants or the bottom, hides more, still comes to food sometimes.
   Old: a bit slower.
3. Young: speed relative to body length looks right for tiny animals, hide in plants/moss/caves and near the bottom
   the first half of their growth, may join the school later; they can eat flakes (and fine food: their hunger must
   stay under 0.7 with the same feeding as adults, e.g. they also pick microfauna off plants).
   Adults do not eat them (the broods are already the survivors).
4. Keep lengths dynamic: anything cached from `length_px` at creation must follow growth.

## ui
1. Scissors cursor (prune tool): redesign it as believable aquascaping scissors: long slim steel blades with a
   highlight and edge, a pivot screw, two finger rings, good at 1x; hotspot where the blades cross/cut. Animated: idle
   slightly open; on a click they close fast and open again (~0.25 s, pre-rendered frames, no per-frame rotation);
   repeated clicks restart it. The closing is visible also when nothing is cut. Match the toolbar icon to the new
   design. The cut itself (PRUNE) stays immediate.
2. Look tag (`FishTag`): sex (♂/♀ drawn, not font glyphs if the font lacks them), stage and age in words ("young",
   "adult", "old"; age in days = `age / life.LIFE_SPEED`), health bar, hunger bar, "carrying eggs", and for a sick
   animal the main cause: `life.stress_of(fish, life.toxicity(world.water), world.water.temperature)`.
   Dead bodies get a tag too ("dead", "remove it with the siphon").
3. Toasts: EGGS, births (one toast for a brood, not one per animal), ANIMAL_DIED with its cause in plain words.
   After a long absence several may arrive: group them ("3 animals died while you were away").
4. Shop: replace the ellipse `silhouette` icons by `world.portrait(species_id, w, h)` on a subtle water-coloured
   rounded tile (species differ in size: show the relative size a little, small ones never below ~60 % of the tile).
   If `world.portrait` is None keep a simple fallback. Build icons lazily, at most one new per frame, so opening
   the shop never stalls. Sell list: use `economy.sell_problem` / `sell_value` (young, sick and dead cannot be sold,
   show why) and the stage.
5. Help and README-facing texts: list what you added in your report.

## Everyone
Add tests for your part in `tests/test_<module>.py` (that file is yours in this task). Run only your own test file
plus `tests/test_life.py`, not the whole suite (several agents share this machine), and never `git stash`,
`git checkout`, `git reset` or commit. Never write to `save/`. Look at your own screenshots before reporting
(`screenshots/<agent>-*.png`, headless with `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy`).
Run Python with `conda run --no-capture-output -n aquarium python`.
