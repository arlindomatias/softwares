"""Water chemistry, glass algae and land wetness: pure functions, no pygame.

Rates are per simulated minute unless the constant name ends in ``_PER_DAY``.
``dt_min`` is simulated minutes (real minutes in real mode), so every decay is written as an
exponential (exact for any step) and growth is linear and clipped: the model is
stable for the large steps of a fast-forward warm-up.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from aquarium.core import config as C
from aquarium.core.life import toxicity
from .growth import grow, leaf_mass

if TYPE_CHECKING:
    from aquarium.core.world import WaterState

MIN_PER_DAY = 1440.0

# --- bacteria and digestion (simulated minutes) ---
TAU_AMMONIA = 8.0          # nitrifying bacteria: fast
TAU_NITRITE = 12.0
TAU_DIGEST = 30.0          # fish digest eaten food, then excrete ammonia
TAU_MULM = 1.5 * MIN_PER_DAY   # settled detritus mineralises slowly
TAU_TURBIDITY = 20.0 / math.log(2.0)   # filter: half-life ~20 min
TAU_TEMPERATURE = 300.0    # ~150 L of water relaxes toward the room with tau ~5 h
HEATER_RATE_PER_MIN = 1.0 / 60.0   # 150 W in ~150 L: ~1 C per hour when far below the setpoint
HEATER_HYSTERESIS = 0.2    # thermostat switches at setpoint -+ 0.2 C
LAMP_WARMING_C = 0.5       # equilibrium warming of the water at full lamp light
TAU_PH = 30.0
TAU_WETNESS = 45.0         # ~2 h back to the dry baseline
MAX_STEP_MIN = 5.0         # longer updates are sub-stepped

# --- nitrogen sources (ppm of NO3 equivalent) ---
NITROGEN_PER_FLAKE = 0.004   # ppm per flake in ~150 L: a pinch (16) gives ~0.06 (was 0.05: tuned for the demo clock, 2026-12-17)
FISH_BIOMASS_REF = 45.0   # fish_biomass() of the starting stock
FISH_AMMONIA_PER_DAY = 0.55
PLANT_NITRATE_PER_DAY = 0.35
MARINE_NITRATE_PER_DAY = 0.30   # macroalgae take most of it, corals little
MARINE_SALINITY = 35.0
MARINE_PH = (8.12, 8.28)        # night .. end of the lit day

# --- other water values ---
TURBIDITY_BASE = 0.025     # a filtered tank is never perfectly clear
TANNIN_PER_DAY = 0.02
TANNIN_MAX = 0.7
FILM_GROWTH_PER_DAY = 0.08
FILM_MIXING = 0.0012       # per min, the waterfall breaks the surface film
WETNESS_BASE = 0.3
WETNESS_PER_MIST = 0.35

# --- glass algae ---
ALGAE_PER_DAY = 0.145      # rate at full light; top half ~0.3 after 3 days, ~0.6 after 7
ALGAE_NITRATE_REF = 20.0
ALGAE_SCRUB = 0.6          # glass_algae removed at the centre of one scrub event

# --- dead animals ---
BODY_DAYS = 4.0            # a body decomposes in this many tank days
BODY_NITROGEN = 0.06       # ppm released in total by a body of 50 px


def scheduled_light(h: float) -> float:
    """Lamp level at hour-of-day `h` for the daily schedule (same curve as World.scheduled_light)."""
    ramp = C.LIGHT_RAMP_MINUTES / 60.0
    on, off = C.LIGHTS_ON_HOUR, C.LIGHTS_OFF_HOUR
    if h < on or h >= off + ramp:
        return 0.0
    if h < on + ramp:
        return (h - on) / ramp
    if h >= off:
        return 1.0 - (h - off) / ramp
    return 1.0


# --------------------------------------------------------------------- algae
def _value_noise(rng: np.random.Generator, rows: int, cols: int, cell: int) -> np.ndarray:
    """Smoothly interpolated random lattice with `cell` grid cells between nodes."""
    lattice = rng.random((rows // cell + 2, cols // cell + 2)).astype(np.float32)
    fy = np.arange(rows, dtype=np.float32) / cell
    fx = np.arange(cols, dtype=np.float32) / cell
    y0, x0 = fy.astype(int), fx.astype(int)
    ty, tx = fy - y0, fx - x0
    ty = (ty * ty * (3 - 2 * ty))[:, None]
    tx = (tx * tx * (3 - 2 * tx))[None, :]
    top = lattice[y0][:, x0] * (1 - tx) + lattice[y0][:, x0 + 1] * tx
    low = lattice[y0 + 1][:, x0] * (1 - tx) + lattice[y0 + 1][:, x0 + 1] * tx
    return top * (1 - ty) + low * ty


def build_algae_maps(seed: int, water_top: int = C.WATER_TOP) -> np.ndarray:
    """Fixed growth-rate map (row, col), zero above the water.

    Algae colonises the glass in patches: a thresholded noise field gives clear
    gaps and dense colonies (with small speckles), weighted by the light that
    reaches the glass (x2 near the surface, x0.5 at the substrate, a bright spot
    under the lamp) and by the corners and side edges, where the film grows
    first. The mean rate over the whole grid stays at 0.9 so the balance holds.
    """
    rows = C.HEIGHT // C.ALGAE_CELL
    cols = C.WIDTH // C.ALGAE_CELL
    rng = np.random.default_rng([seed & 0x7FFFFFFF, 0x5EED])
    noise = (0.50 * _value_noise(rng, rows, cols, 12)
             + 0.30 * _value_noise(rng, rows, cols, 4)
             + 0.20 * _value_noise(rng, rows, cols, 2))
    noise = (noise - noise.mean()) / (noise.std() + 1e-6)
    patch = 0.12 + 1.9 * np.clip((noise + 0.5) / 1.8, 0.0, 1.0) ** 1.8   # gaps and colonies

    y = (np.arange(rows, dtype=np.float32) + 0.5) * C.ALGAE_CELL
    x = (np.arange(cols, dtype=np.float32) + 0.5) * C.ALGAE_CELL
    depth = np.clip((y - water_top) / (C.HEIGHT - water_top), 0.0, 1.0)
    row_factor = 2.0 - 1.5 * depth          # 2 at the surface .. 0.5 at the bottom
    lamp = np.exp(-(((x - 700.0) / 380.0) ** 2))       # light-facing side
    edge = np.clip(np.abs(x - C.WIDTH / 2) / (C.WIDTH / 2), 0.0, 1.0) ** 3
    col_factor = 0.75 + 0.5 * lamp + 0.9 * edge
    corner = 1.0 + 0.7 * np.exp(-(C.HEIGHT - y)[:, None] / 60.0) * edge[None, :]
    out = patch * row_factor[:, None] * col_factor[None, :] * corner
    out[y <= water_top] = 0.0               # no algae on the dry glass
    # The mean over the wet glass is the same in every tank (0.9 over the whole freshwater grid).
    fresh_rows = int((y > C.WATER_TOP).sum())
    wet = out[y > water_top]
    out *= 0.9 * rows / fresh_rows / float(wet.mean()) if wet.size else 1.0
    return out.astype(np.float32)


def scrub_algae(water: "WaterState", x: float, y: float, radius: float) -> float:
    """Remove algae in a soft circle; returns the amount removed (sum over cells)."""
    grid = water.glass_algae
    cell = C.ALGAE_CELL
    c0 = max(0, int((x - radius) // cell))
    c1 = min(grid.shape[1], int((x + radius) // cell) + 1)
    r0 = max(0, int((y - radius) // cell))
    r1 = min(grid.shape[0], int((y + radius) // cell) + 1)
    if c1 <= c0 or r1 <= r0:
        return 0.0
    xs = (np.arange(c0, c1, dtype=np.float32) + 0.5) * cell
    ys = (np.arange(r0, r1, dtype=np.float32) + 0.5) * cell
    d = np.hypot(xs[None, :] - x, ys[:, None] - y) / max(radius, 1e-3)
    fall = np.clip((1.0 - d) / 0.6, 0.0, 1.0)   # full strength in the inner 40 %
    fall = fall * fall * (3.0 - 2.0 * fall)
    patch = grid[r0:r1, c0:c1]
    cleaned = np.maximum(0.0, patch - ALGAE_SCRUB * fall)
    removed = float((patch - cleaned).sum())
    grid[r0:r1, c0:c1] = cleaned
    return removed


def decay_wetness(wetness: float, dt_min: float) -> float:
    """Land wetness relaxes back to the dry baseline with a ~45 min time constant."""
    if dt_min <= 0.0:
        return wetness
    return WETNESS_BASE + (wetness - WETNESS_BASE) * math.exp(-dt_min / TAU_WETNESS)


# ---------------------------------------------------------------- water model
@dataclass
class WaterModel:
    """Slow chemistry pools that `WaterState` does not carry, plus fixed maps."""

    algae_map: np.ndarray
    digest: float = 0.0        # ppm of nitrogen in the fishes' guts, becoming ammonia
    mulm: float = 0.0          # ppm of nitrogen locked in settled detritus
    lit_minutes: float = 0.0   # how long the lamp has been on (drives the pH swing)
    heating: bool = False      # thermostat state (element on right now)
    heater_on: bool = True     # set by the ecosystem module from world.heater_on
    plant_mass: float = 1.0    # leaf mass relative to growth 1.0 (scales the nitrate uptake)
    setpoint: float = C.HEATER_DEFAULT_C
    marine: bool = False       # saltwater: 35 ppt, pH 8.2, no tannin
    biomass_ref: float = FISH_BIOMASS_REF   # fish_biomass() of the starting stock of this tank
    _buf: np.ndarray = field(default_factory=lambda: np.zeros(0, np.float32))

    def __post_init__(self) -> None:
        self._buf = np.zeros_like(self.algae_map)

    @classmethod
    def build(cls, seed: int, tank_id: str = "freshwater", water_top: int | None = None,
              biomass_ref: float | None = None) -> "WaterModel":
        marine = tank_id == "saltwater"
        top = C.WATER_TOP if water_top is None else int(water_top)
        return cls(algae_map=build_algae_maps(seed, top), marine=marine,
                   biomass_ref=FISH_BIOMASS_REF if biomass_ref is None else max(1.0, biomass_ref))

    # ------------------------------------------------------------------ inputs
    def add_eaten_food(self, nitrogen: float) -> None:
        """Food swallowed by a fish becomes ammonia over the next ~30 min."""
        self.digest += max(0.0, nitrogen)

    def add_rotted_food(self, nitrogen: float) -> None:
        """Rotting food or plant matter becomes slowly mineralising mulm."""
        self.mulm += max(0.0, nitrogen)

    def siphoned(self, fraction: float) -> None:
        """Remove part of the detritus nitrogen along with the siphoned waste."""
        self.mulm *= max(0.0, 1.0 - min(1.0, fraction))

    # ------------------------------------------------------------------ update
    def update(self, water: "WaterState", dt_min: float, light: float, hour: float,
               fish_biomass: float, minutes: float) -> None:
        """Advance the water chemistry by ``dt_min`` simulated minutes."""
        if dt_min <= 0.0:
            return
        steps = max(1, math.ceil(dt_min / MAX_STEP_MIN))
        step = dt_min / steps
        for i in range(steps):
            self._chemistry(water, step, light, fish_biomass,
                            minutes - (steps - 1 - i) * step,
                            (hour - (steps - 1 - i) * step / 60.0) % 24.0)
        self._grow_algae(water, dt_min, light)

    def _chemistry(self, water: "WaterState", dt_min: float, light: float,
                   fish_biomass: float, minutes: float, hour: float = 12.0) -> None:
        exp = math.exp

        # Nitrogen becomes ammonia: digested food fast, settled mulm slowly.
        digested = self.digest * (1.0 - exp(-dt_min / TAU_DIGEST))
        self.digest -= digested
        mineralised = self.mulm * (1.0 - exp(-dt_min / TAU_MULM))
        self.mulm -= mineralised
        produced = digested + mineralised
        produced += (FISH_AMMONIA_PER_DAY / MIN_PER_DAY
                     * (fish_biomass / self.biomass_ref) * dt_min)

        # Nitrification: ammonia -> nitrite -> nitrate.
        to_nitrite = water.ammonia * (1.0 - exp(-dt_min / TAU_AMMONIA))
        to_nitrate = water.nitrite * (1.0 - exp(-dt_min / TAU_NITRITE))
        water.ammonia = max(0.0, water.ammonia + produced - to_nitrite)
        water.nitrite = max(0.0, water.nitrite + to_nitrite - to_nitrate)
        uptake = (MARINE_NITRATE_PER_DAY if self.marine else PLANT_NITRATE_PER_DAY) / MIN_PER_DAY * light * dt_min * self.plant_mass
        water.nitrate = max(0.0, water.nitrate + to_nitrate - uptake)

        # Tannin stains the water from the driftwood, up to its maximum.
        if self.marine:
            water.tannin = 0.0
            water.salinity = MARINE_SALINITY
        else:
            water.tannin += (TANNIN_PER_DAY / MIN_PER_DAY) * dt_min * max(
                0.0, 1.0 - water.tannin / TANNIN_MAX)
            water.tannin = min(water.tannin, 1.0)
            water.salinity = 0.0

        # Protein film: grows slowly, broken by the waterfall mixing.
        film = water.surface_film
        film += FILM_GROWTH_PER_DAY / MIN_PER_DAY * dt_min * max(0.0, 1.0 - film)
        film *= exp(-FILM_MIXING * dt_min)
        water.surface_film = min(max(film, 0.0), 1.0)

        # Turbidity is cleared by the filter, down to a faint background haze.
        excess = water.turbidity - TURBIDITY_BASE
        water.turbidity = min(max(TURBIDITY_BASE + excess * exp(-dt_min / TAU_TURBIDITY), 0.0), 1.0)

        self._temperature(water, dt_min, light, hour)

        # pH: rises while the plants have used CO2 under the lamp, drops at night.
        if light > 0.5:
            self.lit_minutes = min(self.lit_minutes + dt_min, 240.0)
        else:
            self.lit_minutes = max(0.0, self.lit_minutes - 2.0 * dt_min)
        lit = min(1.0, self.lit_minutes / 240.0)
        target_ph = MARINE_PH[0] + (MARINE_PH[1] - MARINE_PH[0]) * lit if self.marine else 6.8 + 0.15 * lit
        water.ph += (target_ph - water.ph) * (1.0 - exp(-dt_min / TAU_PH))

    def _temperature(self, water: "WaterState", dt_min: float, light: float, hour: float) -> None:
        """Newton cooling toward the room (+ lamp warming) and a thermostat-driven heater.

        The heater only adds heat (it cannot cool). While it is on the water warms at
        HEATER_RATE_PER_MIN but never beyond setpoint + hysteresis, which also keeps the
        coarse steps of a fast-forward stable.
        """
        target = room_temperature(hour) + LAMP_WARMING_C * light
        t0 = water.temperature
        t1 = target + (t0 - target) * math.exp(-dt_min / TAU_TEMPERATURE)
        if not self.heater_on:
            self.heating = False
        else:
            if t0 < self.setpoint - HEATER_HYSTERESIS:
                self.heating = True
            elif t0 > self.setpoint + HEATER_HYSTERESIS:
                self.heating = False
            if self.heating:
                cap = self.setpoint + HEATER_HYSTERESIS
                t1 = max(t1, min(t1 + HEATER_RATE_PER_MIN * dt_min, cap))
                if t1 >= cap:
                    self.heating = False
        water.temperature = t1

    def fast_forward(self, water: "WaterState", minutes: float, hour_now: float,
                     sim_minutes_now: float, fish_biomass: float, step_min: float = 20.0,
                     flora=None) -> list[tuple[float, float, float]]:
        """Run the chemistry over `minutes` in coarse steps, following the lamp schedule.

        ``hour_now`` / ``sim_minutes_now`` are the clock at the END of the absence.
        Algae growth is integrated in closed form (``1 - g`` decays by ``exp(-map * S)``
        with S the summed rate). Returns, per step, (minutes, toxicity, temperature) for core/life.py.
        """
        if minutes <= 0.0:
            return []
        # Coarse steps, then fine ones for the last hour so the final state matches normal play.
        fine = min(60.0, minutes)
        steps: list[float] = []
        if minutes > fine:
            n = math.ceil((minutes - fine) / step_min)
            steps += [(minutes - fine) / n] * n
        steps += [fine / math.ceil(fine / MAX_STEP_MIN)] * math.ceil(fine / MAX_STEP_MIN)
        t = minutes - sum(steps)   # ~0
        start_h = hour_now * 60.0 - minutes
        start_m = sim_minutes_now - minutes
        growth = 0.0
        log: list[tuple[float, float, float]] = []
        for step in steps:
            light = scheduled_light(((start_h + t + step / 2) / 60.0) % 24.0)
            self._chemistry(water, step, light, fish_biomass, start_m + t + step / 2,
                            ((start_h + t + step / 2) / 60.0) % 24.0)
            t += step
            if flora is not None:
                grow(flora, step, light, water.nitrate, water.temperature)
                self.plant_mass = leaf_mass(flora)
            if light > 0.01:
                nutrient = 0.6 + water.nitrate / ALGAE_NITRATE_REF
                growth += ALGAE_PER_DAY / MIN_PER_DAY * light * nutrient * step
            log.append((step, toxicity(water), water.temperature))
        if growth > 0.0:
            rest = (1.0 - water.glass_algae) * np.exp(-self.algae_map * growth)
            np.clip(1.0 - rest, 0.0, 1.0, out=water.glass_algae)
        return log

    def _grow_algae(self, water: "WaterState", dt_min: float, light: float) -> None:
        """Glass algae: only under light, patchy, faster near the surface."""
        if light > 0.01:
            nutrient = 0.6 + water.nitrate / ALGAE_NITRATE_REF
            scale = ALGAE_PER_DAY / MIN_PER_DAY * light * nutrient * dt_min
            # Growth slows as a patch fills the glass: g += (1 - g) * (1 - exp(-rate)).
            np.multiply(self.algae_map, -scale, out=self._buf)
            np.expm1(self._buf, out=self._buf)
            self._buf *= water.glass_algae - 1.0
            np.add(water.glass_algae, self._buf, out=water.glass_algae)
            np.clip(water.glass_algae, 0.0, 1.0, out=water.glass_algae)


def room_temperature(hour: float) -> float:
    """Room air temperature at `hour` (same formula as World.room_temperature)."""
    return C.ROOM_TEMP_C + C.ROOM_TEMP_SWING_C * math.cos((hour - 15.0) / 24.0 * 2.0 * math.pi)


def fish_biomass(fish) -> float:
    """Relative biomass of the tank from the fish lengths (reference ~20). Dead animals do not count."""
    total = 0.0
    for f in fish:
        if not f.alive:
            continue
        total += (f.length_px / 50.0) ** 2
    return total


def decompose(fish, dt_min: float) -> float:
    """Advance `decay` of the dead animals; returns the nitrogen (ppm) they release."""
    released = 0.0
    for f in fish:
        if f.alive or f.species.habitat == "land" or f.decay >= 1.0:
            continue
        step = min(1.0 - f.decay, dt_min / (BODY_DAYS * MIN_PER_DAY))
        f.decay += step
        released += BODY_NITROGEN * (f.length_px / 50.0) ** 2 * step
    return released


def water_change(water: "WaterState", fraction: float, room_temp: float | None = None,
                 marine: bool = False) -> None:
    """Dilute the dissolved compounds and shock the water (briefly).

    New water is at room temperature: the tank mixes toward it in proportion to the fraction.
    """
    fraction = min(max(fraction, 0.0), 1.0)
    keep = 1.0 - fraction
    water.ammonia *= keep
    water.nitrite *= keep
    water.nitrate *= keep
    if marine:   # matched saltwater: salinity unchanged, never any tannin
        water.tannin = 0.0
        water.salinity = MARINE_SALINITY
    else:
        water.tannin *= keep
    water.surface_film *= keep
    water.turbidity = min(1.0, water.turbidity + 0.2 * fraction)
    room = C.ROOM_TEMP_C if room_temp is None else room_temp
    water.temperature += (room - water.temperature) * fraction


def add_turbidity(water: "WaterState", amount: float) -> None:
    """Stir something up (feeding, scrubbing...)."""
    water.turbidity = min(1.0, water.turbidity + amount)


def clear_turbidity(water: "WaterState", amount: float) -> None:
    """The siphon takes a little suspended dirt with it."""
    water.turbidity = max(0.0, water.turbidity - amount)
