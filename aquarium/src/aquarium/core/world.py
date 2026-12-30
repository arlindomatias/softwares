"""Shared state of the paludarium. Owned by the orchestrator.

Field ownership (who may WRITE each field) is written next to it; everyone may
read everything. Add fields only through the orchestrator.
"""

from __future__ import annotations

import datetime as dt
import math
import random
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pygame

from . import config as C
from .camera import Camera
from .flora import Flora
from . import events as E
from .events import EventBus
from .species import TANK_SPECIES, SPECIES_BY_ID, Species
from . import life
from .layout import Layout
from .terrain import Terrain, current_at


@dataclass
class Fish:
    """One animal. Written by `behavior`, except the life fields (written by core/life.py)
    and `gut` (behavior adds what the fish eats, ecosystem drains it as waste)."""
    id: int
    species: Species
    pos: pygame.Vector2
    vel: pygame.Vector2
    depth: float              # 0 = near the back glass .. 1 = near the front glass
    size: float               # individual scale factor (~0.85..1.15) on species length
    hunger: float = 0.3       # 0 full .. 1 starving
    health: float = 1.0       # 0 dead .. 1 healthy (life.py)
    age: float = 0.0          # biological days (life.py)
    sex: str = "f"            # "f" | "m"
    energy: float = 1.0       # food reserves: 1 well fed .. 0 starved (life.py)
    breed: float = 0.0        # progress to the next brood, or of the incubation while eggs > 0 (life.py)
    eggs: int = 0             # young on the way (life.py)
    decay: float = 0.0        # dead animals: 0 fresh .. 1 decomposed (ecosystem)
    state: str = "cruise"     # cruise | school | feed | flee | rest | graze | forage | gulp
    swim_phase: float = 0.0   # radians; tail beat phase, advanced faster when swimming fast
    facing: float = 1.0       # -1 facing left .. +1 facing right (smooth during turns)
    pitch: float = 0.0        # radians, positive = nose down (screen y grows down)
    mouth_open: float = 0.0   # 0..1, for eating animation
    gut: float = 0.0          # food eaten but not yet excreted (ecosystem turns it into waste)
    alive: bool = True
    shelter: int = -1         # behavior: id of the cave (terrain.caves) the animal is inside, -1 = outside
    # behavior, saltwater: opening the animal is passing through (cave id, mouth x, y, unit vector pointing out)
    # and how far it has gone in (0 outside .. 1 deep inside: smaller, darker, all behind the rim)
    rim: tuple[int, float, float, float, float] | None = None
    recess: float = 0.0
    memory: dict[str, Any] = field(default_factory=dict)  # private scratch space of `behavior`

    @property
    def length_px(self) -> float:
        """Body length now: a young animal is smaller than its species' adult length."""
        return self.species.length_cm * C.PX_PER_CM * self.scale

    @property
    def growth(self) -> float:
        """Length relative to the adult: life.BIRTH_SIZE .. 1."""
        return life.growth(self.species.id, self.age)

    @property
    def scale(self) -> float:
        """Drawn size relative to the species length: individual size x growth."""
        return self.size * self.growth

    @property
    def stage(self) -> str:
        """"young" | "adult" | "old"."""
        return life.stage(self)

    @property
    def sick(self) -> bool:
        return self.alive and self.health < life.SICK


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
    salinity: float = 0.0         # ppt; matched replacement water keeps marine tanks at 35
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
    mouse_pos: tuple[int, int] = (0, 0)          # screen pixels (toolbar, panels)
    world_pos: tuple[float, float] = (0.0, 0.0)  # the same point in tank coordinates (see core/camera.py)
    mouse_buttons: tuple[bool, bool, bool] = (False, False, False)


def dt_now() -> dt.datetime:
    """The PC's local date and time (a function so tests can replace it)."""
    return dt.datetime.now()


class World:
    def __init__(self, seed: int = 0, start_hour: float = C.START_HOUR,
                 tank_id: str = "freshwater") -> None:
        self.tank_id = tank_id
        self.species = TANK_SPECIES[tank_id]
        self.seed = seed
        self.rng = random.Random(seed)
        self.np_rng = np.random.default_rng(seed)
        self.events = EventBus()
        self.events.clock = lambda: self.time
        self.layout = Layout(tank_id=tank_id)  # written by core (MOVE_ITEM / LAYOUT_RESET)
        self.terrain = Terrain(self.layout)   # rebuilt in place by core when the layout changes
        self.flora = Flora(tank_id=tank_id)    # ecosystem grows; core prunes
        self.input = InputState()
        self.camera = Camera()                # zoom / pan; commands from ui, eased by core

        # Clock (written by core). See core/config.py for the two clock modes.
        self.clock_mode = "sim"               # "real" (PC clock, saved) | "sim" (demo/test clock)
        self._rate = C.SIM_MINUTES_PER_SECOND # see the `minutes_per_second` property
        self.time = 0.0                       # real seconds of animation since start (runs while frozen too)
        self.sim_minutes = start_hour * 60.0  # simulated minutes since the tank started (day 0 midnight in sim mode)
        self.sim_dt_minutes = 0.0             # simulated minutes advanced in the current frame (0 while frozen)
        self.wall = dt.datetime.now()         # real mode: the PC's local date and time, updated every frame
        self.created = self.wall.date()       # real mode: date the tank was set up ("Day 1")
        self.frozen = False                   # freeze ("vacation") mode: animals keep moving, tank parameters stop changing
        self.speed = 1.0                      # internal time multiplier (warm-up only); not a player control
        self.lights_override: bool | None = None  # None = follow the schedule
        self.light = 1.0                      # 0 dark .. 1 tank lamp fully on
        self.frame = 0

        self.water_log: list[tuple[float, float, float]] = []  # ecosystem.fast_forward: (minutes, life.toxicity, deg C) per step
        self.water = WaterState()             # written by ecosystem
        if tank_id == "saltwater":
            self.water.ph = 8.2
            self.water.salinity = 35.0
            self.water.tannin = 0.0
        self.bare_rock = None                 # written by scenery (saltwater): pygame Mask of rock face without
                                              # corals and cave mouths, where a starfish can walk
        self.fish: list[Fish] = []            # all animals (fish, shrimp, snails, crabs, frogs); positions
                                              # written by behavior; the list itself only via add/remove_animal
        self.next_animal_id = 0               # written by core (add_animal)
        self.coins = C.START_COINS            # written by core (economy.py: BUY, SELL, rewards)
        self.food: list[Food] = []            # written by ecosystem (+ eaten flag by behavior)
        self.waste: list[Waste] = []          # written by ecosystem
        self.tool: str = "look"               # current ui tool, written by ui
        self.volume = 0.7                     # master volume 0..1, written by ui
        self.muted = False                    # written by ui
        self.heater_on = True                 # written by ui: heater switched on
        self.heater_setpoint = C.HEATER_DEFAULT_C  # written by ui: thermostat target, deg C (config.HEATER_RANGE_C)
        self.heater_heating = False           # written by ecosystem: the element is on right now (thermostat)
        self.edit_mode = False                # written by ui: layout editor active
        self.drag_preview: dict[str, tuple[float, bool]] = {}  # written by ui: item id -> (x, flip) while dragging
        self.ui_modal = False                 # written by ui: a panel (shop) is open; Esc closes it, does not quit
        # Set by creatures.build: portrait(species_id, width, height) -> Surface (alpha, animal centred).
        self.portrait = None
        self.stream = None        # core/stream.py Streamer (None in headless runs): status, error, seconds, ... (ui reads)
        self.photo_mode = False               # written by ui: ui hidden, framing a photo (PHOTO event saves it)
        self.rest_mode = False                # written by ui: every ui element hidden (core leaves Esc to ui then)
        self.fullscreen = False               # written by core (F11, Alt+Enter, FULLSCREEN event); read by ui
        self.wetness = 0.5                    # 0 dry .. 1 freshly misted land, written by ecosystem
        self.stats: dict[str, float] = {}     # per-module timings (ms), written by core

        self._spawn_fish()

    # ------------------------------------------------------------------ clock
    @property
    def hour(self) -> float:
        """Hour of day 0..24: the PC's in real mode, the demo clock's in sim mode."""
        if self.clock_mode == "real":
            w = self.wall
            return w.hour + w.minute / 60.0 + (w.second + w.microsecond / 1e6) / 3600.0
        return (self.sim_minutes / 60.0) % 24.0

    @property
    def day(self) -> int:
        """Days since the tank was set up (0 = first day)."""
        if self.clock_mode == "real":
            return (self.wall.date() - self.created).days
        return int(self.sim_minutes // (24 * 60))

    @property
    def minutes_per_second(self) -> float:
        """Simulated minutes per real second: 1/60 in real mode, 1 in sim mode, 0 while frozen.
        Slow processes (hunger, chemistry, algae, temperature, growth, ageing) multiply by this,
        so they stop while frozen; animation uses real seconds and keeps going."""
        return 0.0 if self.frozen else self._rate

    @minutes_per_second.setter
    def minutes_per_second(self, value: float) -> None:
        """Set the base rate (tests, clock modes); freezing still forces 0."""
        self._rate = float(value)

    @property
    def paused(self) -> bool:
        """Deprecated alias of `frozen` (the old pause became the freeze mode, 2026-12-17)."""
        return self.frozen

    @paused.setter
    def paused(self, value: bool) -> None:
        self.frozen = bool(value)

    def use_real_clock(self) -> None:
        """Switch to the PC clock (normal play). Called by core before modules are built."""
        self.clock_mode = "real"
        self._rate = C.REAL_MINUTES_PER_SECOND
        self.wall = dt.datetime.now()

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
        """Advance by dt real seconds (already scaled by the internal `speed`). While frozen the
        animation clock runs but simulated time does not (`sim_dt_minutes` = 0)."""
        if self.clock_mode == "real":
            self.wall = dt_now()
        self.time += dt
        self.sim_dt_minutes = dt * self.minutes_per_second
        self.sim_minutes += self.sim_dt_minutes
        target = self.scheduled_light() if self.lights_override is None else float(self.lights_override)
        # The lamp responds smoothly (about 1 s) to switches (it keeps working while frozen).
        step = dt if dt > 0 else 1.0 / C.FPS
        self.light += (target - self.light) * min(1.0, step * 3.0)

    def room_temperature(self) -> float:
        """Room air temperature now (deg C): config mean +- daily swing, warmest at 15:00."""
        return C.ROOM_TEMP_C + C.ROOM_TEMP_SWING_C * math.cos((self.hour - 15.0) / 24.0 * 2 * math.pi)

    # ------------------------------------------------------------- helpers
    def current(self, x: float, y: float) -> pygame.Vector2:
        """Water current in px/s at a point (zero above the water)."""
        if y <= self.terrain.water_top:
            return pygame.Vector2()
        return current_at(x, y, self.time, self.terrain.water_top)

    # ------------------------------------------------------------- population
    def spawn_point(self, sp: Species) -> pygame.Vector2:
        """Where a new animal of this species appears (by habitat)."""
        t = self.terrain
        if sp.habitat in ("land", "amphibious"):
            return t.random_land_point(self.rng)
        if sp.bottom_dweller:
            x = self.rng.uniform(40, 1240)
            return pygame.Vector2(x, t.floor_y(x) - 6)
        lo, hi = sp.depth_band
        top = t.water_top
        bottom = max(p[1] for p in t.substrate_points)
        return t.random_water_point(self.rng, top + lo * (bottom - top), top + hi * (bottom - top))

    def add_animal(self, species_id: str, pos: pygame.Vector2 | None = None,
                   reason: str = "shop", emit: bool = True, age: float | None = None) -> Fish:
        """Add one animal (shop, --stock, births). Emits ANIMAL_ADDED. Raises KeyError for an
        unknown species. `age` in biological days (None: a young adult)."""
        sp = SPECIES_BY_ID[species_id]
        if sp.tank_id != self.tank_id:
            raise ValueError(f"{species_id} cannot live in {self.tank_id}")
        if pos is None:
            pos = self.spawn_point(sp)
        ang = self.rng.uniform(0, 6.283)
        vel = pygame.Vector2(1, 0).rotate_rad(ang) * (0.0 if sp.habitat != "water" or sp.kind in ("snail", "star") else 10.0)
        fish = Fish(
            id=self.next_animal_id, species=sp, pos=pygame.Vector2(pos), vel=vel,
            depth=self.rng.uniform(0.15, 0.95), size=self.rng.uniform(0.85, 1.12),
            hunger=self.rng.uniform(0.2, 0.5), swim_phase=self.rng.uniform(0, 6.283),
            facing=1.0 if math.cos(ang) >= 0 else -1.0,
        )
        fish.age, fish.sex = life.start_traits(sp.id, self.seed, fish.id)
        if age is not None:
            fish.age = age
        # Females are at different points of the breeding cycle.
        fish.breed = life.individual(self.seed, fish.id + 100003).uniform(0.0, 0.8) if age is None else 0.0
        self.next_animal_id += 1
        self.fish.append(fish)
        if emit:
            self.events.emit(E.ANIMAL_ADDED, fish_id=fish.id, species_id=sp.id, reason=reason)
        return fish

    def remove_animal(self, fish: Fish, reason: str = "removed") -> None:
        """Take an animal out of the tank (sold, removed, a dead body siphoned). Emits ANIMAL_REMOVED."""
        if fish in self.fish:
            self.fish.remove(fish)
            self.events.emit(E.ANIMAL_REMOVED, fish_id=fish.id, species_id=fish.species.id, reason=reason)

    def _spawn_fish(self) -> None:
        """Stock a new tank with each species' starting count (no events: modules are not built yet)."""
        for sp in self.species:
            for _ in range(sp.count):
                self.add_animal(sp.id, reason="stock", emit=False)
