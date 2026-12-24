# Milestone 2, step 1: real clock, freeze mode, save/load, catch-up, lights button, rest mode

User decisions (2026-12-17, see `docs/plan.md` "Milestone 2"): the tank's date and time are the
PC's; the speed keys (+/−) are removed; Space is the freeze ("vacation") mode; time passes while
the game is closed and is caught up on start, unless the tank was frozen; animals may die later
(step 2), so the catch-up must be able to make a tank hungry and dirty.

## Core contracts (done by the orchestrator, read `src/aquarium/core/`)

- `config.py`: two clock modes. `REAL_MINUTES_PER_SECOND = 1/60` (normal play), `SIM_MINUTES_PER_SECOND = 1`
  (headless, tests, screenshots, `--hour`). `CATCH_UP_MAX_DAYS`, `AUTOSAVE_SECONDS`.
- `world.py`:
  - `world.clock_mode` "real" | "sim"; `world.minutes_per_second`; `world.sim_dt_minutes`
    (simulated minutes this frame, 0 while frozen); `world.wall` (PC datetime, real mode);
    `world.created` (date of day 1); `world.hour` / `world.day` work in both modes.
  - `world.frozen` (core writes it on the `FREEZE` event). `world.paused` is a deprecated alias of
    `frozen`, to be removed once ui stops using it. `world.speed` is internal (warm-up only): ui
    must not change it anymore.
  - While frozen (user decision 2026-12-17, revised): animals, plants, bubbles and water keep
    moving (systems get the real `dt`), but every tank parameter stops changing:
    `world.minutes_per_second` and `world.sim_dt_minutes` are 0, so hunger, chemistry, algae,
    temperature, growth and ageing stand still. The lamp still follows the schedule / switches.
- `events.py`: `FREEZE` (on: bool | None = toggle), ui → core.
- `protocols.py`: optional System methods `fast_forward(world, minutes)`, `save_state(world) -> dict`,
  `load_state(world, state)`. Core calls them only if they exist.
- `save.py`: core saves clock, settings, water (with the algae grid), fish (position, depth, size,
  hunger, health, alive, gut) and waste; modules add their own state via `save_state`.
  Order on start (real mode): World → core state from the save → `build()` of every module →
  `load_state` → `fast_forward(minutes closed)` (skipped if the save was frozen).

## Rule for every module: simulated time

Slow processes (hunger, digestion/waste, water chemistry, algae, wetness drying, growth, ageing)
must use simulated minutes: `world.sim_dt_minutes` in `update`, never `dt * config.SIM_MINUTES_PER_SECOND`
and never a rate computed at import time from that constant. Animation (swimming, sway, particles
falling, bubbles) keeps using `dt` (real seconds). Balance stays as it is in simulated time
(hunger 0→1 in 72 h, algae visible after ~3 days without cleaning): in real mode this now means
real hours and days.

## Per module

- **ecosystem**: switch to `world.sim_dt_minutes`; `fast_forward(world, minutes)` for water
  chemistry, glass algae, surface film, turbidity, waste produced by the fish (from their gut /
  hunger), food rotting, wetness drying; coarse steps (e.g. 10–30 simulated minutes) or closed
  form, fast (< 1 s for 60 days). `save_state` / `load_state` for any internal model state that is
  not in `WaterState` (e.g. accumulators, timers).
- **behavior**: switch hunger/graze rates to simulated minutes; `fast_forward` raises hunger for
  the absence (fish do not eat while the game is closed: there is no food) and keeps positions
  valid. Waste produced while absent is ecosystem's job (it estimates it from the fish biomass in
  its own `fast_forward`). `save_state` / `load_state` only if behavior has state worth keeping.
- **ui**: remove the speed keys and the speed display; Space emits `FREEZE` (on=None) and the clock
  pill/panel show a clear "Frozen" state (a snowflake icon or text, tank time not advancing);
  the clock shows the PC date and time in real mode (e.g. "Wed 17 Dec · 17:45 · Day 3") and the
  demo clock in sim mode; a toolbar button for the lights (cycles schedule / on / off like `L`,
  icon shows the state) and one for freeze; **rest mode** (F7 in the plan): a key (`R`) and a
  button that hide every ui element (toolbar, panels, toasts, cursor tool) until the user presses
  `R` or `Esc` (mouse moves must not leave rest mode, so it works as a screen saver; `Esc` in rest
  mode only leaves rest mode: set `world.rest_mode`, core then ignores Esc); a small hint toast when entering ("R to show the controls"); update the help
  overlay. Remove ui's use of `world.paused` and `world.speed`.
- **tests**: update tests that relied on `world.speed`/`paused`; add tests for the new behaviour
  of each module (after the module agents finish).

## Temperature control (added 2026-12-17, user request)

Core: `world.heater_on` and `world.heater_setpoint` (ui writes; saved), `world.heater_heating`
(ecosystem writes: element on right now), `world.room_temperature()` (config `ROOM_TEMP_C` ± daily
swing), limits `config.HEATER_RANGE_C`, default 25 °C, `HEATER_WATTS` 150 for ~150 L.

- **ecosystem**: water temperature physics in simulated minutes: without heating it relaxes toward
  the room temperature (time constant a few hours for ~150 L, e.g. τ ≈ 4–6 h); the heater adds heat
  at a rate that warms the tank ~1 °C per hour when far below the setpoint, with a thermostat
  (hysteresis ±0.2 °C) switching `world.heater_heating`; a heater cannot cool (above the setpoint the
  water just drifts toward the room); water changes still cool the water (new water at room
  temperature, proportional to the fraction); lamp adds a tiny warming by day. Include it in
  `fast_forward` (closed form or coarse steps) and keep `save_state` compatible. pH/ammonia toxicity
  vs temperature is step 2 (health); do not change health now.
- **ui**: thermostat control: `+`/`−` (keys now free) change the setpoint by 0.5 °C within the
  limits, with a toast "Heater 25.5 °C"; a toolbar button (thermometer/heater icon) that toggles
  the heater on/off (tooltip shows state and setpoint); the info panel shows water temperature,
  setpoint and whether it is heating (e.g. "25.0 °C → 26.0 °C · heating", a small red dot when the
  element is on); help overlay lines. Keep the toolbar right edge ≤ 1200.
