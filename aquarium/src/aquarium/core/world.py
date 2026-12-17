"""Shared state of the paludarium. Owned by the orchestrator.

Field ownership (who may WRITE each field) is written next to it; everyone may
read everything. Add fields only through the orchestrator.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pygame

from . import config as C
from .events import EventBus
from .species import SPECIES, Species
from .terrain import Terrain, current_at


@dataclass
class Fish:
    """One fish or shrimp. Written by `behavior`, except `health` (written by `ecosystem`)
    and `gut` (behavior adds what the fish eats, ecosystem drains it as waste)."""
    id: int
    species: Species
    pos: pygame.Vector2
    vel: pygame.Vector2
    depth: float              # 0 = near the back glass .. 1 = near the front glass
    size: float               # individual scale factor (~0.85..1.15) on species length
    hunger: float = 0.3       # 0 full .. 1 starving
    health: float = 1.0       # 0 dead .. 1 healthy
    state: str = "cruise"     # cruise | school | feed | flee | rest | graze | forage | gulp
    swim_phase: float = 0.0   # radians; tail beat phase, advanced faster when swimming fast
    facing: float = 1.0       # -1 facing left .. +1 facing right (smooth during turns)
    pitch: float = 0.0        # radians, positive = nose down (screen y grows down)
    mouth_open: float = 0.0   # 0..1, for eating animation
    gut: float = 0.0          # food eaten but not yet excreted (ecosystem turns it into waste)
    alive: bool = True
    memory: dict[str, Any] = field(default_factory=dict)  # private scratch space of `behavior`

    @property
    def length_px(self) -> float:
        return self.species.length_cm * C.PX_PER_CM * self.size


@dataclass
class Food:
    """A food flake or pellet. Physics by `ecosystem`; `behavior` sets `eaten`."""
    pos: pygame.Vector2
    vel: pygame.Vector2
    size: float = 3.0         # px
    age: float = 0.0          # seconds since it was dropped
    floating: bool = True     # on the surface film
    settled: bool = False     # resting on a solid surface
    eaten: bool = False
    seed: int = 0             # for stable per-flake shape/colour


@dataclass
class Waste:
    """Detritus (fish waste, rotting food, plant debris). Owned by `ecosystem`."""
    pos: pygame.Vector2
    vel: pygame.Vector2
    size: float = 2.0
    age: float = 0.0
    settled: bool = False
    seed: int = 0
    kind: str = "mulm"        # "mulm" (fish waste, rotten food) | "algae" (scraped) | "plant" (debris)


@dataclass
class WaterState:
    """Water chemistry and cleanliness. Written by `ecosystem`."""
    temperature: float = 25.0     # deg C
    ph: float = 6.8
    ammonia: float = 0.0          # ppm NH3/NH4
    nitrite: float = 0.0          # ppm NO2
    nitrate: float = 8.0          # ppm NO3
    turbidity: float = 0.04       # 0 crystal clear .. 1 murky
    tannin: float = 0.25          # 0 clear .. 1 dark tea colour (driftwood stain)
    surface_film: float = 0.05    # 0 .. 1 protein film on the surface
    glass_algae: np.ndarray = field(default_factory=lambda: np.zeros(
        (C.HEIGHT // C.ALGAE_CELL, C.WIDTH // C.ALGAE_CELL), dtype=np.float32))
    # glass_algae[row, col] in 0..1 covers the front glass; ALGAE_CELL px per cell.


@dataclass
class InputState:
    """Filled by core every frame; only `ui` should act on it."""
    events: list = field(default_factory=list)   # pygame events of this frame
    mouse_pos: tuple[int, int] = (0, 0)
    mouse_buttons: tuple[bool, bool, bool] = (False, False, False)


class World:
    def __init__(self, seed: int = 0, start_hour: float = C.START_HOUR) -> None:
        self.seed = seed
        self.rng = random.Random(seed)
        self.np_rng = np.random.default_rng(seed)
        self.events = EventBus()
        self.events.clock = lambda: self.time
        self.terrain = Terrain()
        self.input = InputState()

        # Clock (written by core).
        self.time = 0.0                       # real seconds since start (scaled by speed)
        self.sim_minutes = start_hour * 60.0  # minutes since day 0 midnight
        self.speed = 1.0                      # time multiplier, set by ui
        self.paused = False                   # set by ui
        self.lights_override: bool | None = None  # None = follow the schedule
        self.light = 1.0                      # 0 dark .. 1 tank lamp fully on
        self.frame = 0

        self.water = WaterState()             # written by ecosystem
        self.fish: list[Fish] = []            # written by behavior
        self.food: list[Food] = []            # written by ecosystem (+ eaten flag by behavior)
        self.waste: list[Waste] = []          # written by ecosystem
        self.tool: str = "look"               # current ui tool, written by ui
        self.volume = 0.7                     # master volume 0..1, written by ui
        self.muted = False                    # written by ui
        self.fullscreen = False               # written by core (F11, Alt+Enter, FULLSCREEN event); read by ui
        self.wetness = 0.5                    # 0 dry .. 1 freshly misted land, written by ecosystem
        self.stats: dict[str, float] = {}     # per-module timings (ms), written by core

        self._spawn_fish()

    # ------------------------------------------------------------------ clock
    @property
    def hour(self) -> float:
        return (self.sim_minutes / 60.0) % 24.0

    @property
    def day(self) -> int:
        return int(self.sim_minutes // (24 * 60))

    def scheduled_light(self) -> float:
        h = self.hour
        ramp = C.LIGHT_RAMP_MINUTES / 60.0
        on, off = C.LIGHTS_ON_HOUR, C.LIGHTS_OFF_HOUR
        if h < on or h >= off + ramp:
            return 0.0
        if h < on + ramp:
            return (h - on) / ramp
        if h >= off:
            return 1.0 - (h - off) / ramp
        return 1.0

    def advance_clock(self, dt: float) -> None:
        self.time += dt
        self.sim_minutes += dt * C.SIM_MINUTES_PER_SECOND
        target = self.scheduled_light() if self.lights_override is None else float(self.lights_override)
        # The lamp responds smoothly (about 1 s) to switches.
        self.light += (target - self.light) * min(1.0, dt * 3.0)

    # ------------------------------------------------------------- helpers
    def current(self, x: float, y: float) -> pygame.Vector2:
        """Water current in px/s at a point (zero above the water)."""
        if y <= self.terrain.water_top:
            return pygame.Vector2()
        return current_at(x, y, self.time)

    def _spawn_fish(self) -> None:
        next_id = 0
        for sp in SPECIES:
            lo, hi = sp.depth_band
            top = self.terrain.water_top
            bottom = max(p[1] for p in self.terrain.substrate_points)
            for _ in range(sp.count):
                if sp.bottom_dweller:
                    x = self.rng.uniform(40, 1240)
                    pos = pygame.Vector2(x, self.terrain.floor_y(x) - 6)
                else:
                    pos = self.terrain.random_water_point(
                        self.rng, top + lo * (bottom - top), top + hi * (bottom - top))
                ang = self.rng.uniform(0, 6.283)
                vel = pygame.Vector2(1, 0).rotate_rad(ang) * 10
                self.fish.append(Fish(
                    id=next_id, species=sp, pos=pos, vel=vel,
                    depth=self.rng.uniform(0.15, 0.95), size=self.rng.uniform(0.85, 1.12),
                    hunger=self.rng.uniform(0.2, 0.5),
                    swim_phase=self.rng.uniform(0, 6.283),
                    facing=1.0 if vel.x >= 0 else -1.0,
                ))
                next_id += 1
