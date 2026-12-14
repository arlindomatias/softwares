"""Water chemistry, glass algae and land wetness: pure functions, no pygame.

Rates are per simulated minute unless the constant name ends in ``_PER_DAY``.
``dt_min`` is already scaled by the game speed, so every decay is written as an
exponential (exact for any step) and growth is linear and clipped: the model is
stable for the large steps of a fast-forward warm-up.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from aquarium.core import config as C

if TYPE_CHECKING:
    from aquarium.core.world import WaterState

MIN_PER_DAY = 1440.0

# --- bacteria and digestion (simulated minutes) ---
TAU_AMMONIA = 8.0          # nitrifying bacteria: fast
TAU_NITRITE = 12.0
TAU_DIGEST = 30.0          # fish digest eaten food, then excrete ammonia
TAU_MULM = 1.5 * MIN_PER_DAY   # settled detritus mineralises slowly
TAU_TURBIDITY = 20.0 / math.log(2.0)   # filter: half-life ~20 min
TAU_TEMPERATURE = 10.0
TAU_PH = 30.0
TAU_WETNESS = 45.0         # ~2 h back to the dry baseline

# --- nitrogen sources (ppm of NO3 equivalent) ---
NITROGEN_PER_FLAKE = 0.05
FISH_BIOMASS_REF = 20.0
FISH_AMMONIA_PER_DAY = 0.55
PLANT_NITRATE_PER_DAY = 0.35

# --- other water values ---
TANNIN_PER_DAY = 0.02
TANNIN_MAX = 0.7
FILM_GROWTH_PER_DAY = 0.08
FILM_MIXING = 0.0012       # per min, the waterfall breaks the surface film
WETNESS_BASE = 0.3
WETNESS_PER_MIST = 0.35

# --- glass algae ---
ALGAE_PER_DAY = 0.25       # at full light, 20 ppm nitrate, average patch noise
ALGAE_NITRATE_REF = 20.0
ALGAE_SCRUB = 0.6         # glass_algae removed at the centre of one scrub event


# --------------------------------------------------------------------- algae
def build_algae_maps(seed: int) -> np.ndarray:
    """Fixed patchiness map (row, col) in ~0.35..1.25, zero above the water.

    Rows are weighted by the light reaching the glass: x2 near the surface,
    x0.5 near the substrate.
    """
    rows = C.HEIGHT // C.ALGAE_CELL
    cols = C.WIDTH // C.ALGAE_CELL
    rng = np.random.default_rng(seed ^ 0x5EED)
    coarse = rng.random((rows // 8 + 2, cols // 8 + 2)).astype(np.float32)
    noise = np.kron(coarse, np.ones((8, 8), np.float32))[:rows, :cols]
    fine = rng.random((rows, cols)).astype(np.float32)
    noise = 0.72 * noise + 0.28 * fine
    noise = (noise - noise.min()) / (noise.max() - noise.min() + 1e-6)
    noise = 0.35 + 0.9 * noise

    y = (np.arange(rows, dtype=np.float32) + 0.5) * C.ALGAE_CELL
    depth = np.clip((y - C.WATER_TOP) / (C.HEIGHT - C.WATER_TOP), 0.0, 1.0)
    row_factor = 2.0 - 1.5 * depth          # 2 at the surface .. 0.5 at the bottom
    row_factor[y <= C.WATER_TOP] = 0.0      # no algae on the dry glass
    return (noise * row_factor[:, None]).astype(np.float32)


def scrub_algae(water: "WaterState", x: float, y: float, radius: float) -> None:
    """Remove algae from the glass in a soft circle (smooth falloff to the edge)."""
    grid = water.glass_algae
    cell = C.ALGAE_CELL
    c0 = max(0, int((x - radius) // cell))
    c1 = min(grid.shape[1], int((x + radius) // cell) + 1)
    r0 = max(0, int((y - radius) // cell))
    r1 = min(grid.shape[0], int((y + radius) // cell) + 1)
    if c1 <= c0 or r1 <= r0:
        return
    xs = (np.arange(c0, c1, dtype=np.float32) + 0.5) * cell
    ys = (np.arange(r0, r1, dtype=np.float32) + 0.5) * cell
    d = np.hypot(xs[None, :] - x, ys[:, None] - y) / max(radius, 1e-3)
    fall = np.clip(1.0 - d, 0.0, 1.0)
    fall = fall * fall * (3.0 - 2.0 * fall)
    patch = grid[r0:r1, c0:c1]
    grid[r0:r1, c0:c1] = np.maximum(0.0, patch - ALGAE_SCRUB * fall)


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
    _buf: np.ndarray = field(default_factory=lambda: np.zeros(0, np.float32))

    def __post_init__(self) -> None:
        self._buf = np.zeros_like(self.algae_map)

    @classmethod
    def build(cls, seed: int) -> "WaterModel":
        return cls(algae_map=build_algae_maps(seed))

    # ------------------------------------------------------------------ inputs
    def add_eaten_food(self, nitrogen: float) -> None:
        """Food swallowed by a fish becomes ammonia over the next ~30 min."""
        self.digest += max(0.0, nitrogen)

    def add_rotted_food(self, nitrogen: float) -> None:
        """Uneaten food that settled and rotted becomes slow mineralising mulm."""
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
        exp = math.exp

        # Nitrogen becomes ammonia: digested food fast, settled mulm slowly.
        digested = self.digest * (1.0 - exp(-dt_min / TAU_DIGEST))
        self.digest -= digested
        mineralised = self.mulm * (1.0 - exp(-dt_min / TAU_MULM))
        self.mulm -= mineralised
        produced = digested + 0.5 * mineralised
        produced += (FISH_AMMONIA_PER_DAY / MIN_PER_DAY
                     * (fish_biomass / FISH_BIOMASS_REF) * dt_min)

        # Nitrification: ammonia -> nitrite -> nitrate.
        to_nitrite = water.ammonia * (1.0 - exp(-dt_min / TAU_AMMONIA))
        to_nitrate = water.nitrite * (1.0 - exp(-dt_min / TAU_NITRITE))
        water.ammonia = max(0.0, water.ammonia + produced - to_nitrite)
        water.nitrite = max(0.0, water.nitrite + to_nitrite - to_nitrate)
        uptake = PLANT_NITRATE_PER_DAY / MIN_PER_DAY * light * dt_min
        water.nitrate = max(0.0, water.nitrate + to_nitrate - uptake)

        # Tannin stains the water from the driftwood, up to its maximum.
        water.tannin += (TANNIN_PER_DAY / MIN_PER_DAY) * dt_min * max(
            0.0, 1.0 - water.tannin / TANNIN_MAX)
        water.tannin = min(water.tannin, 1.0)

        # Protein film: grows slowly, broken by the waterfall mixing.
        film = water.surface_film
        film += FILM_GROWTH_PER_DAY / MIN_PER_DAY * dt_min * max(0.0, 1.0 - film)
        film *= exp(-FILM_MIXING * dt_min)
        water.surface_film = min(max(film, 0.0), 1.0)

        # Turbidity is cleared by the filter.
        water.turbidity = min(max(water.turbidity * exp(-dt_min / TAU_TURBIDITY), 0.0), 1.0)

        # Temperature: heater at 25 C, slow oscillation, a little colder at night.
        target = 25.0 + 0.2 * math.sin(minutes * (2.0 * math.pi / 720.0)) - 0.3 * (1.0 - light)
        water.temperature += (target - water.temperature) * (1.0 - exp(-dt_min / TAU_TEMPERATURE))

        # pH: rises while the plants have used CO2 under the lamp, drops at night.
        if light > 0.5:
            self.lit_minutes = min(self.lit_minutes + dt_min, 240.0)
        else:
            self.lit_minutes = max(0.0, self.lit_minutes - 2.0 * dt_min)
        target_ph = 6.8 + 0.15 * min(1.0, self.lit_minutes / 240.0)
        water.ph += (target_ph - water.ph) * (1.0 - exp(-dt_min / TAU_PH))

        # Glass algae: only under light, patchy, faster near the surface.
        if light > 0.01:
            nutrient = 0.6 + water.nitrate / ALGAE_NITRATE_REF
            scale = ALGAE_PER_DAY / MIN_PER_DAY * light * nutrient * dt_min
            np.multiply(self.algae_map, scale, out=self._buf)
            np.add(water.glass_algae, self._buf, out=water.glass_algae)
            np.clip(water.glass_algae, 0.0, 1.0, out=water.glass_algae)


def fish_biomass(fish) -> float:
    """Relative biomass of the tank from the fish lengths (reference ~20)."""
    total = 0.0
    for f in fish:
        total += (f.length_px / 50.0) ** 2
    return total


def water_change(water: "WaterState", fraction: float) -> None:
    """Dilute the dissolved compounds and shock the water (briefly)."""
    fraction = min(max(fraction, 0.0), 1.0)
    keep = 1.0 - fraction
    water.ammonia *= keep
    water.nitrite *= keep
    water.nitrate *= keep
    water.tannin *= keep
    water.surface_film *= keep
    water.turbidity = min(1.0, water.turbidity + 0.06 * fraction)
    water.temperature -= 1.5 * fraction


def add_turbidity(water: "WaterState", amount: float) -> None:
    """Stir something up (feeding, scrubbing...)."""
    water.turbidity = min(1.0, water.turbidity + amount)


def clear_turbidity(water: "WaterState", amount: float) -> None:
    """The siphon takes a little suspended dirt with it."""
    water.turbidity = max(0.0, water.turbidity - amount)
