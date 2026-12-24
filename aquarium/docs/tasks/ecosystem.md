# Task: ecosystem (food, waste, algae, water quality)

Package: `src/aquarium/ecosystem/`. Budget: **1 ms** per frame (update + draw).
Read `AGENTS.md` and `src/aquarium/core/` first (`World`, `Food`, `Waste`, `WaterState`).

You write `world.food`, `world.waste`, `world.water`, `world.wetness`, `Fish.health` and you drain
`Fish.gut`. Behavior marks food as eaten; you remove eaten food.

All rates below are in **simulated minutes** (`sim_min = dt * config.SIM_MINUTES_PER_SECOND`);
the UI can speed time up to ×60, so updates must be stable for large `dt` (clamp/sub-step).

## Events you handle

| Event | Effect |
|---|---|
| `FEED(pos, amount)` | Spawn `amount` flakes on the surface around `pos.x` (spread ±25 px), each `Food` with a random `seed` and size 2–4 px. Slight turbidity increase. |
| `SCRUB(pos, radius)` | Reduce `glass_algae` in a soft circle (falloff to the edge, −0.6 per event at the centre). A few algae flakes (as `Waste`) drift down from there. |
| `SIPHON(pos, radius)` | Remove `Waste` and settled `Food` within the radius (pull them toward the tube first for ~0.3 s), small turbidity decrease. |
| `WATER_CHANGE(fraction)` | Multiply ammonia, nitrite, nitrate, tannin and surface_film by `1 - fraction`; temperature dips by ~1.5 °C·fraction then recovers over ~30 min; brief turbidity bump that settles. |
| `MIST(pos)` | `world.wetness` → min(1, wetness + 0.35). Wetness decays to ~0.3 over ~2 h. |

## Particles (you also draw them)

- **Food** (`FOOD` layer for floating/sinking, `BOTTOM_PARTICLES` for settled): flakes float on the
  surface film, drift with `world.current` and spread out, soak for 10–60 s then sink slowly
  (≈ 15–25 px/s) tumbling and zig-zagging, settle on `terrain.floor_y(x)` or on the first solid
  below (`terrain.solid`). Draw each flake as a tiny irregular polygon (3–5 points from its seed),
  colours from fish-food mix (orange-red, brown, green, beige), slightly translucent, rotating while
  sinking. Uneaten settled food turns into waste after ~120 min (darker, then replaced by `Waste`).
- **Waste / mulm** (`BOTTOM_PARTICLES`): fish excrete `gut` over ~30 min as tiny dark brown specks
  sinking behind the fish; dead plant bits occasionally; they settle and accumulate in low-flow areas
  (near rocks, the land foot, under plants). Draw small, soft, dark brown specks; when many, they
  form a visible dirty film on the sand. Cap the list (e.g. 600) by merging old particles.

## Water model (simple, believable; the tank is cycled)

- Ammonia from waste decay and fish (∝ biomass); bacteria convert ammonia → nitrite → nitrate quickly
  (ammonia and nitrite stay near 0 unless there is a lot of waste); nitrate accumulates
  (~+1.5 ppm/day with normal feeding); plants consume a little nitrate when the light is on.
- Turbidity: rises with feeding and stirring, the filter clears it (half-life ~20 min).
- `glass_algae` (grid, 0..1): grows only with light, faster where light is strong (top rows,
  ×2 near the top, ×0.5 at the bottom) and with nitrate; patchy (multiply the growth by a fixed noise
  map from the world seed so spots appear in the same places); ~0.3 per simulated day in the top half.
- Tannin slowly increases from the driftwood (+0.02/day, max 0.7). Surface film grows slowly, reduced
  by the waterfall (mixing) and water changes.
- Temperature: heater at 25.0 °C, ±0.2 °C slow oscillation, −0.3 °C at night. pH 6.8, +0.15 when the
  lights have been on for hours (plants use CO₂), back down at night.
- `Fish.health`: falls slowly when ammonia > 0.25 ppm, nitrite > 0.25 ppm, nitrate > 60 ppm or
  hunger > 0.9; otherwise recovers toward 1. Animals do not die in this version.

Put pure functions (no pygame drawing) for the water model in a separate file so they are easy to
test, e.g. `ecosystem/model.py`.

## Done when

`tools/check.sh` passes; `screenshots/feeding.png` shows flakes on the surface and sinking,
`screenshots/dirty.png` (3 simulated days) shows algae (drawn by render from your grid) and waste
on the sand, `screenshots/cleaning.png` shows clean patches; ecosystem ≤ 1 ms in `--report`.
