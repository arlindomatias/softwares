"""Plant growth (F12): pure functions on `core.flora.Flora`, no pygame.

`growth` rises toward a saturating cap with a rate that follows the lamp, the nitrate (Monod) and
the water temperature. Rates are calibrated so that, under the normal lamp schedule and good
conditions, 0.35 -> 1.0 takes `GROW_DAYS[kind]` days and 1.0 -> 1.25 takes about as long again.
Every step is the exact solution for constant conditions, so any step size (a fast-forward) works.
"""

from __future__ import annotations

import math

from aquarium.core import config as C
from aquarium.core.flora import GROWTH_MAX, GROWTH_MIN, Flora

MIN_PER_DAY = 1440.0

GROWTH_CAP = 1.40            # asymptote of the saturating curve (GROWTH_MAX clips the visible range)
GROW_DAYS = {"rotala": 14.0, "vallisneria": 18.0, "crypt": 40.0,
              "macroalgae": 9.0, "coral": 45.0}   # 0.35 -> 1.0, good conditions
NITRATE_HALF = 3.0           # ppm at which the Monod factor is 0.5
NITRATE_FLOOR = 0.05         # the substrate and fish waste always give plants a little
NITRATE_REF = 12.0          # "good conditions": a typical mid-life tank
TEMP_OPTIMUM = (22.0, 28.0)  # full speed inside, linear drop to zero 8 C below / 6 C above
KIND_WEIGHT = {"coral": 0.25}   # corals take far less nitrate than leaves or macroalgae
PRUNE_NITROGEN = 0.4         # ppm of nitrate equivalent in ALL the leaves; rots when cut off


def _mean_lamp() -> float:
    """Average lamp level over a day of the normal schedule (the rate is calibrated on it)."""
    n = 1440
    total = 0.0
    ramp = C.LIGHT_RAMP_MINUTES / 60.0
    on, off = C.LIGHTS_ON_HOUR, C.LIGHTS_OFF_HOUR
    for i in range(n):
        h = (i + 0.5) / 60.0
        if h < on or h >= off + ramp:
            continue
        if h < on + ramp:
            total += (h - on) / ramp
        elif h >= off:
            total += 1.0 - (h - off) / ramp
        else:
            total += 1.0
    return total / n


MEAN_LAMP = _mean_lamp()


def nitrate_factor(nitrate: float) -> float:
    n = max(0.0, nitrate)
    return NITRATE_FLOOR + (1.0 - NITRATE_FLOOR) * n / (n + NITRATE_HALF)


def temperature_factor(temp: float) -> float:
    lo, hi = TEMP_OPTIMUM
    if temp < lo:
        return max(0.0, 1.0 - (lo - temp) / 8.0)
    if temp > hi:
        return max(0.0, 1.0 - (temp - hi) / 6.0)
    return 1.0


def _rate_per_day(kind: str) -> float:
    """Exponential rate (per lit day at full conditions) from the 0.35 -> 1.0 duration."""
    days = GROW_DAYS.get(kind, 18.0)
    span = math.log((GROWTH_CAP - GROWTH_MIN) / (GROWTH_CAP - 1.0))
    return span / (days * MEAN_LAMP * nitrate_factor(NITRATE_REF))


RATES = {kind: _rate_per_day(kind) for kind in GROW_DAYS}


def leaf_mass(flora: Flora) -> float:
    """Total leaf mass relative to the tank at growth 1.0 (1.0 for a default tank)."""
    total = sum(p.height * KIND_WEIGHT.get(p.kind, 1.0) for p in flora.plants.values())
    if total <= 0.0:
        return 0.0
    return sum(p.height * p.growth * KIND_WEIGHT.get(p.kind, 1.0)
               for p in flora.plants.values()) / total


def grow(flora: Flora, dt_min: float, light: float, nitrate: float, temperature: float) -> None:
    """Advance every plant by `dt_min` simulated minutes (growth never goes down by itself)."""
    if dt_min <= 0.0 or light <= 0.0:
        return
    speed = light * nitrate_factor(nitrate) * temperature_factor(temperature)
    if speed <= 0.0:
        return
    x = speed * dt_min / MIN_PER_DAY
    for p in flora.plants.values():
        if p.growth >= GROWTH_MAX:
            continue
        cap = GROWTH_CAP
        g = cap - (cap - p.growth) * math.exp(-RATES.get(p.kind, RATES["vallisneria"]) * x)
        p.growth = min(GROWTH_MAX, max(p.growth, g))
