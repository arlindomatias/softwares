"""Food and waste particles: spawning, physics, siphoning (no drawing).

`Food` and `Waste` are the data classes of `core.world`; this module only
mutates their fields and `world.food` / `world.waste`. Extra per-flake state
(soak time, sink speed, tumble) lives here, keyed by object id.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import pygame

from aquarium.core.world import Food, Waste
from .model import NITROGEN_PER_FLAKE, WaterModel

MAX_WASTE = 600
SETTLED_ROT_SECONDS = 120.0 * 60.0   # uneaten settled food turns into waste
GUT_TAU_SECONDS = 30.0 * 60.0        # fish excrete what they ate over ~30 min
GUT_PER_SPECK = 1.0
PLANT_DEBRIS_EVERY = 90.0 * 60.0     # sim seconds between dead plant bits
SOAK_RANGE = (10.0, 60.0)            # seconds floating before sinking
SINK_RANGE = (15.0, 25.0)            # px/s
PULL_SECONDS = 0.3                  # siphon tube pull before removal
PULL_SPEED = 320.0                  # px/s toward the tube


@dataclass
class Flake:
    """Per-flake state that `core.world.Food` does not carry."""

    soak: float
    sink: float
    phase: float
    spin: float
    drift: float
    rot: float = 0.0


class ParticleField:
    """Owns the food/waste simulation; the draw layers read its caches."""

    def __init__(self, world, model: WaterModel) -> None:
        self.model = model
        self.rng = random.Random(world.seed * 7919 + 131)
        self.flakes: dict[int, Flake] = {}
        self.sucking: dict[int, tuple[float, float, float]] = {}
        self._gut = 0.0
        self._debris = 0.0

    # ---------------------------------------------------------------- spawning
    def spawn_food(self, world, pos: pygame.Vector2, amount: int) -> None:
        """Drop `amount` flakes on the surface around pos.x (spread +-25 px)."""
        top = world.terrain.water_top
        for _ in range(max(1, int(amount))):
            f = Food(
                pos=pygame.Vector2(pos.x + self.rng.uniform(-25.0, 25.0),
                                   top + self.rng.uniform(0.0, 2.0)),
                vel=pygame.Vector2(self.rng.uniform(-3.0, 3.0), 0.0),
                size=self.rng.uniform(2.0, 4.0),
                seed=self.rng.randrange(1 << 20),
            )
            world.food.append(f)
            self.flakes[id(f)] = Flake(
                soak=self.rng.uniform(*SOAK_RANGE),
                sink=self.rng.uniform(*SINK_RANGE),
                phase=self.rng.uniform(0.0, math.tau),
                spin=self.rng.uniform(-3.5, 3.5),
                drift=self.rng.uniform(-4.0, 4.0),
            )

    def spawn_waste(self, world, x: float, y: float, size: float = 2.0) -> Waste:
        """Add one detritus speck (fish waste, algae flake, plant bit)."""
        w = Waste(
            pos=pygame.Vector2(x, y),
            vel=pygame.Vector2(self.rng.uniform(-4.0, 4.0), self.rng.uniform(-2.0, 2.0)),
            size=size,
            seed=self.rng.randrange(1 << 20),
        )
        world.waste.append(w)
        return w

    def suck(self, world, pos: pygame.Vector2, radius: float) -> None:
        """Mark food and waste inside the circle to be pulled into the siphon."""
        r2 = radius * radius
        hit = 0
        for w in world.waste:
            if id(w) not in self.sucking and (w.pos - pos).length_squared() <= r2:
                self.sucking[id(w)] = (PULL_SECONDS, pos.x, pos.y)
                hit += 1
        for f in world.food:
            if (f.settled and id(f) not in self.sucking
                    and (f.pos - pos).length_squared() <= r2):
                self.sucking[id(f)] = (PULL_SECONDS, pos.x, pos.y)
        if hit:
            self.model.siphoned(hit / max(1, len(world.waste)))

    # ------------------------------------------------------------------ update
    def update(self, world, dt: float) -> None:
        """Advance the particles by `dt` simulated seconds."""
        if dt <= 0.0:
            return
        self._update_food(world, dt)
        self._update_waste(world, dt)
        self._update_gut(world, dt)
        self._update_debris(world, dt)

    # -------------------------------------------------------------------- food
    def _update_food(self, world, dt: float) -> None:
        terrain = world.terrain
        top = terrain.water_top
        keep: list[Food] = []
        for f in world.food:
            fl = self.flakes.get(id(f))
            if fl is None:
                fl = self._new_flake(f)
                self.flakes[id(f)] = fl
            if f.eaten:
                self.model.add_eaten_food(NITROGEN_PER_FLAKE * (f.size / 3.0) ** 2)
                self.flakes.pop(id(f), None)
                continue
            if self._pull(f, dt):
                self.flakes.pop(id(f), None)
                continue
            f.age += dt
            if f.floating:
                cur = world.current(f.pos.x, f.pos.y)
                f.pos.x += (cur.x * 0.25 + fl.drift) * dt
                f.pos.y = top + 1.0 + math.sin(f.age * 1.3 + fl.phase) * 0.6
                if f.age > fl.soak:
                    f.floating = False
                if terrain.solid(f.pos.x, f.pos.y + 2.0):
                    self._settle(f, f.pos.y + 2.0, terrain)
            elif not f.settled:
                cur = world.current(f.pos.x, f.pos.y)
                f.pos.y += fl.sink * dt
                f.pos.x += (cur.x * 0.18 + math.sin(f.age * 3.1 + fl.phase) * 7.0) * dt
                fl.rot += fl.spin * dt
                if terrain.solid(f.pos.x, f.pos.y + 1.0):
                    self._settle(f, f.pos.y + 1.0, terrain)
            if f.settled and f.age > fl.soak + SETTLED_ROT_SECONDS:
                world.waste.append(Waste(pos=pygame.Vector2(f.pos), vel=pygame.Vector2(),
                                         size=f.size, seed=f.seed))
                self.model.add_rotted_food(NITROGEN_PER_FLAKE * (f.size / 3.0) ** 2)
                self.flakes.pop(id(f), None)
                continue
            keep.append(f)
        world.food[:] = keep

    def _new_flake(self, f: Food) -> Flake:
        r = random.Random(f.seed)
        return Flake(soak=r.uniform(*SOAK_RANGE), sink=r.uniform(*SINK_RANGE),
                     phase=r.uniform(0.0, math.tau), spin=r.uniform(-3.5, 3.5),
                     drift=r.uniform(-4.0, 4.0))

    @staticmethod
    def _settle(p, y: float, terrain) -> None:
        """Snap a particle to the first free pixel above the solid at (x, y)."""
        x = p.pos.x
        yy = y
        for _ in range(12):
            if not terrain.solid(x, yy):
                break
            yy -= 2.0
        p.pos.y = yy
        p.settled = True
        p.vel.xy = (0.0, 0.0)

    # ------------------------------------------------------------------- waste
    def _update_waste(self, world, dt: float) -> None:
        terrain = world.terrain
        keep: list[Waste] = []
        for w in world.waste:
            if self._pull(w, dt):
                continue
            w.age += dt
            if not w.settled:
                w.vel.y = min(w.vel.y + 18.0 * dt, 14.0)
                cur = world.current(w.pos.x, w.pos.y)
                w.pos.x += (cur.x * 0.06 + w.vel.x) * dt
                w.pos.y += w.vel.y * dt
                if terrain.solid(w.pos.x, w.pos.y + 1.0):
                    yy = w.pos.y + 1.0
                    for _ in range(12):
                        if not terrain.solid(w.pos.x, yy):
                            break
                        yy -= 2.0
                    w.pos.y = yy
                    w.settled = True
                    w.vel.xy = (0.0, 0.0)
            keep.append(w)
        world.waste[:] = keep
        if len(world.waste) > MAX_WASTE + 64:
            world.waste.sort(key=lambda p: p.age, reverse=True)
            for p in world.waste[MAX_WASTE:]:
                self.sucking.pop(id(p), None)
            del world.waste[MAX_WASTE:]

    # ---------------------------------------------------------------- fish gut
    def _update_gut(self, world, dt: float) -> None:
        fish = world.fish
        if not fish:
            return
        for f in fish:
            if f.gut > 0.002:
                drained = f.gut * (1.0 - math.exp(-dt / GUT_TAU_SECONDS))
                f.gut -= drained
                self._gut += drained
        while self._gut >= GUT_PER_SPECK:
            self._gut -= GUT_PER_SPECK
            f = fish[self.rng.randrange(len(fish))]
            x = f.pos.x - f.facing * f.length_px * 0.35
            y = f.pos.y + f.length_px * 0.1
            self.spawn_waste(world, x + self.rng.uniform(-3.0, 3.0), y,
                             size=self.rng.uniform(1.5, 2.6))

    # ------------------------------------------------------------ plant debris
    def _update_debris(self, world, dt: float) -> None:
        self._debris += dt
        if self._debris < PLANT_DEBRIS_EVERY:
            return
        self._debris = 0.0
        x = self.rng.uniform(620.0, 1260.0)
        y = world.terrain.floor_y(x) - self.rng.uniform(10.0, 90.0)
        self.spawn_waste(world, x, y, size=self.rng.uniform(1.5, 3.0))

    # ---------------------------------------------------------------- siphoning
    def _pull(self, p, dt: float) -> bool:
        """Move one particle toward the siphon tube; True when it is gone."""
        rec = self.sucking.get(id(p))
        if rec is None:
            return False
        t, tx, ty = rec
        dx = tx - p.pos.x
        dy = ty - p.pos.y
        dist = math.hypot(dx, dy)
        t -= dt
        if t <= 0.0 or dist < 3.0:
            self.sucking.pop(id(p), None)
            return True
        step = min(dist, PULL_SPEED * dt)
        p.pos.x += dx / dist * step
        p.pos.y += dy / dist * step
        self.sucking[id(p)] = (t, tx, ty)
        return False
