"""Food and waste particles: spawning, physics, siphoning (no drawing).

`Food` and `Waste` are the data classes of `core.world`; this module only
mutates their fields and `world.food` / `world.waste`. Extra per-flake state
(soak time, sink speed, tumble) lives here, keyed by object id.

Particle motion uses real seconds (`dt`); digestion / rot / excretion use simulated
minutes (`dt * world.minutes_per_second`, so real time in real mode).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import pygame

from aquarium.core import config as C
from aquarium.core.world import Food, Waste
from .model import NITROGEN_PER_FLAKE, TAU_MULM, WaterModel

MAX_FOOD = 300
MAX_WASTE = 600
WASTE_MERGE_BATCH = 20
MAX_WASTE_SIZE = 4.5
CLUMP_CHANCE = 0.4            # share of fish waste dropped beside the previous speck

ROT_MINUTES = 120.0           # settled food turns into waste
DARKEN_MINUTES = 70.0         # ... and looks darker from here on
GUT_TAU_MINUTES = 30.0        # fish excrete what they ate over ~30 min
GUT_PER_SPECK = 0.24          # behavior adds 0.35 per flake eaten
BACKGROUND_SPECKS_PER_DAY = 95.0   # grazing and biofilm waste, without any feeding
PLANT_DEBRIS_MINUTES = 90.0   # between dead plant bits
ALGAE_PER_FLAKE = 6.0         # removed algae (cell units) per drifting algae flake

FLAKE_SIZE = (3.0, 5.0)       # px
SPECK_SIZE = (2.0, 3.0)       # px
SOAK_RANGE = (10.0, 60.0)     # seconds floating before sinking
SINK_RANGE = (15.0, 25.0)     # px/s
WASTE_SINK = 14.0             # px/s
SAND_DEPTH = 34               # px of sand floor (seen in perspective) that waste lands on
SURFACE_DRIFT = 0.12          # share of the water current that moves floating flakes
MAX_SUBSTEP = 0.25            # s; keeps fast-forwarded particles from tunnelling
MAX_SUBSTEPS = 400
PULL_SECONDS = 0.3            # siphon tube pull before removal
PULL_SPEED = 320.0            # px/s toward the tube


def sinks_x(layout) -> tuple[float, ...]:
    """Low-flow spots on the sand where mulm collects: land foot, plants, flanks of the stones."""
    big, small = layout.get("stone_big").x, layout.get("stone_small").x
    if getattr(layout, "tank_id", "freshwater") == "saltwater":   # between the reef mounds
        spots = (432.0, 470.0, 868.0, 940.0, big - 75.0, big + 75.0, small - 64.0, small + 48.0, 1258.0)
    else:
        spots = (712.0, 832.0, big - 75.0, big + 75.0, small - 64.0, small + 48.0, 1258.0)
    return tuple(min(max(x, 24.0), C.WIDTH - 22.0) for x in spots)


def flake_nitrogen(f: Food) -> float:
    """Nitrogen in one flake, by area (an average 4 px flake is the reference)."""
    return NITROGEN_PER_FLAKE * (f.size / 4.0) ** 2


@dataclass
class Flake:
    """Per-flake state that `core.world.Food` does not carry."""

    soak: float
    sink: float
    phase: float
    spin: float
    drift: float
    rot: float = 0.0
    rest: float = 0.0         # simulated minutes spent settled


class ParticleField:
    """Owns the food/waste simulation; the draw layers read its state."""

    def __init__(self, world, model: WaterModel) -> None:
        self.model = model
        self.sinks = sinks_x(world.layout)
        self.debris_x = (260.0, 1260.0) if world.tank_id == "saltwater" else (700.0, 1260.0)
        self.rng = random.Random(world.seed * 7919 + 131)
        self.flakes: dict[int, Flake] = {}
        self.sucking: dict[int, tuple[float, float, float]] = {}
        self._gut = 0.0
        self._background = 0.0
        self._last_spot: tuple[float, float] | None = None
        self._debris = 0.0
        self._algae = 0.0
        self.moving: list[Waste] = []   # waste in motion, redrawn every frame
        self.version = 0                # bumped when the resting waste changes

    # ---------------------------------------------------------------- spawning
    def spawn_food(self, world, pos: pygame.Vector2, amount: int) -> None:
        """Drop `amount` flakes on the surface around pos.x (spread +-25 px)."""
        terrain = world.terrain
        top = terrain.water_top
        centre = min(max(pos.x, 30.0), C.WIDTH - 30.0)
        # A pinch thrown over the land lands on the nearest open water.
        while centre < C.WIDTH - 30.0 and terrain.solid(centre - 25.0, top + 3.0):
            centre += 8.0
        for _ in range(max(1, int(amount))):
            x = centre + self.rng.uniform(-25.0, 25.0)
            if terrain.solid(x, top + 3.0):
                x = centre
            f = Food(
                pos=pygame.Vector2(x, top + 1.0),
                vel=pygame.Vector2(),
                size=self.rng.uniform(*FLAKE_SIZE),
                seed=self.rng.randrange(1 << 20),
            )
            world.food.append(f)
            self.flakes[id(f)] = self._new_flake(f)
        if len(world.food) > MAX_FOOD:
            for f in world.food[:-MAX_FOOD]:
                self._forget(f)
            del world.food[:-MAX_FOOD]

    def spawn_waste(self, world, x: float, y: float, size: float | None = None,
                    kind: str = "mulm") -> Waste:
        """Add one detritus speck (fish waste, algae flake, plant bit)."""
        w = Waste(
            pos=pygame.Vector2(x, max(y, world.terrain.water_top + 2.0)),
            vel=pygame.Vector2(self.rng.uniform(-4.0, 4.0), self.rng.uniform(-2.0, 2.0)),
            size=self.rng.uniform(*SPECK_SIZE) if size is None else size,
            seed=self.rng.randrange(1 << 20),
            kind=kind,
        )
        world.waste.append(w)
        self.moving.append(w)
        return w

    def scraped(self, world, pos: pygame.Vector2, radius: float, removed: float) -> None:
        """Algae flakes drift down from a scrubbed spot, in proportion to what came off."""
        self._algae += removed
        while self._algae >= ALGAE_PER_FLAKE:
            self._algae -= ALGAE_PER_FLAKE
            x = pos.x + self.rng.uniform(-radius * 0.6, radius * 0.6)
            y = pos.y + self.rng.uniform(-radius * 0.6, radius * 0.6)
            if world.terrain.in_water(x, y):
                self.spawn_waste(world, x, y, kind="algae")

    def suck(self, world, pos: pygame.Vector2, radius: float) -> None:
        """Mark waste and settled food inside the circle to be pulled into the siphon."""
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
            self.version += 1
            self.model.siphoned(hit / max(1, len(world.waste)))

    # ------------------------------------------------------------------ update
    def update(self, world, dt: float) -> None:
        """Advance the particles by `dt` real seconds (already scaled by the game speed)."""
        if dt <= 0.0:
            return
        self._update_food(world, dt)
        self._update_waste(world, dt)
        self._excrete(world, dt * world.minutes_per_second)
        if len(world.waste) > MAX_WASTE:
            self._merge_old(world)

    def relayout(self, world) -> None:
        """An item moved: what a stone now covers is swept beside it, what lay on it falls."""
        terrain = world.terrain
        self.sinks = sinks_x(world.layout)
        solids = [(min(p[0] for p in r), max(p[0] for p in r)) for r in terrain.rocks]
        if terrain.has_diver:
            (ax, _), _, radius = terrain.diver
            solids.append((ax - radius, ax + radius))
        for p in world.food + world.waste:
            if not p.settled:
                continue
            x, y = p.pos
            sand = terrain.substrate_y(x)
            hit = next(((a, b) for a, b in solids if a <= x <= b), None)
            if hit is not None:
                a, b = hit
                gap = self.rng.uniform(3.0, 16.0)
                side = a - gap if (x - a < b - x and a - gap > 6.0) or b + gap > C.WIDTH - 6.0 else b + gap
                p.pos.update(side, terrain.substrate_y(side) - 6.0)
            elif y >= sand - 2.0 or terrain.solid(x, y + 2.0):
                continue
            p.settled = False
            p.vel.xy = (0.0, 0.0)
        self.moving = [w for w in world.waste if not w.settled or id(w) in self.sucking]
        self.version += 1

    # -------------------------------------------------------------------- food
    def _update_food(self, world, dt: float) -> None:
        minutes = dt * world.minutes_per_second
        keep: list[Food] = []
        for f in world.food:
            fl = self.flakes.get(id(f))
            if fl is None:
                fl = self.flakes[id(f)] = self._new_flake(f)
            if f.eaten:
                self.model.add_eaten_food(flake_nitrogen(f))
                self._forget(f)
                continue
            if self.sucking and self._pull(f, dt):
                self._forget(f)
                continue
            f.age += dt
            if not f.settled:
                self._move_flake(world, f, fl, dt)
            else:
                fl.rest += minutes
                if fl.rest >= ROT_MINUTES:
                    world.waste.append(Waste(pos=pygame.Vector2(f.pos), vel=pygame.Vector2(),
                                             size=f.size * 0.6, settled=True, seed=f.seed))
                    self.version += 1
                    self.model.add_rotted_food(flake_nitrogen(f))
                    self._forget(f)
                    continue
            keep.append(f)
        world.food[:] = keep

    def _move_flake(self, world, f: Food, fl: Flake, dt: float) -> None:
        terrain = world.terrain
        top = terrain.water_top
        steps = min(MAX_SUBSTEPS, max(1, math.ceil(dt / MAX_SUBSTEP)))
        h = dt / steps
        age = f.age - dt
        for _ in range(steps):
            age += h
            cur = world.current(f.pos.x, max(f.pos.y, top + 2.0))
            if f.floating:
                x = f.pos.x + (cur.x * SURFACE_DRIFT + fl.drift) * h
                if not terrain.solid(x, top + 3.0):
                    f.pos.x = x
                f.pos.y = top + 1.0 + math.sin(age * 1.3 + fl.phase) * 0.6
                if age > fl.soak:
                    f.floating = False
                continue
            x = f.pos.x + (cur.x * 0.18 + math.sin(age * 3.1 + fl.phase) * 7.0) * h
            if not terrain.solid(x, f.pos.y):
                f.pos.x = x
            fl.rot += fl.spin * h
            if not self._fall(terrain, f, fl.sink * h):
                break

    def _new_flake(self, f: Food) -> Flake:
        r = random.Random(f.seed)
        return Flake(soak=r.uniform(*SOAK_RANGE), sink=r.uniform(*SINK_RANGE),
                     phase=r.uniform(0.0, math.tau), spin=r.uniform(-3.5, 3.5),
                     drift=r.uniform(-2.0, 2.0))

    # ----------------------------------------------------------------- physics
    @staticmethod
    def _fall(terrain, p, dy: float) -> bool:
        """Sink by `dy`, sliding down steep faces; False once the particle settled."""
        x, y = p.pos.x, p.pos.y
        sand = terrain.substrate_y(x)
        if isinstance(p, Waste) and y + dy >= sand - 1.0:
            # Waste comes to rest anywhere across the floor, not only on its back edge.
            target = sand + (p.seed >> 3) % SAND_DEPTH
            if y + dy < target:
                p.pos.y = y + dy
                return True
            p.pos.y = max(y, target)
            p.settled = True
            p.vel.xy = (0.0, 0.0)
            return False
        if not terrain.solid(x, y + dy + 1.0):
            p.pos.y = y + dy
            return True
        if y + dy + 1.0 < sand - 2.0:  # land, rock or wood: roll off if steeper than 45 deg
            side = 1.0 if (p.seed & 1) else -1.0
            for s in (side, -side):
                if not terrain.solid(x + 3.0 * s, y + 3.0):
                    p.pos.x = x + dy * s
                    p.pos.y = y + dy
                    return True
        yy = y + dy + 1.0
        for _ in range(40):
            if not terrain.solid(x, yy):
                break
            yy -= 1.0
        # On the sand, sit a few px into it so particles do not form a single line.
        if abs(yy - sand) < 4.0:
            yy = sand + (p.seed >> 3) % 6 - 1.0
        p.pos.y = yy
        p.settled = True
        p.vel.xy = (0.0, 0.0)
        return False

    # ------------------------------------------------------------------- waste
    def _update_waste(self, world, dt: float) -> None:
        keep: list[Waste] = []
        moving: list[Waste] = []
        steps = min(MAX_SUBSTEPS, max(1, math.ceil(dt / MAX_SUBSTEP)))
        h = dt / steps
        for w in world.waste:
            pulled = False
            if self.sucking and id(w) in self.sucking:
                pulled = True
                if self._pull(w, dt):
                    self.version += 1
                    continue
            w.age += dt
            if not w.settled:
                self._move_waste(world, w, h, steps)
                if w.settled:
                    self.version += 1
            keep.append(w)
            if pulled or not w.settled:
                moving.append(w)
        world.waste[:] = keep
        self.moving = moving

    def _move_waste(self, world, w: Waste, h: float, steps: int) -> None:
        terrain = world.terrain
        sink_x = self.sinks[(w.seed >> 5) % len(self.sinks)] + (w.seed >> 9) % 49 - 24
        for _ in range(steps):
            w.vel.y = min(w.vel.y + 18.0 * h, WASTE_SINK)
            cur = world.current(w.pos.x, w.pos.y)
            vx = cur.x * 0.06 + w.vel.x
            if w.pos.y > 420.0:  # the weak bottom flow gathers mulm in sheltered spots
                vx += max(-7.0, min(7.0, (sink_x - w.pos.x) * 0.15))
            x = w.pos.x + vx * h
            if w.pos.y >= terrain.substrate_y(x) - 1.0 or not terrain.solid(x, w.pos.y):
                w.pos.x = x
            if not self._fall(terrain, w, w.vel.y * h):
                break

    def _merge_old(self, world) -> None:
        """Keep the list under the cap: the oldest specks clump into older neighbours."""
        world.waste.sort(key=lambda p: p.age, reverse=True)
        drop = len(world.waste) - MAX_WASTE + WASTE_MERGE_BATCH
        old, rest = world.waste[:drop], world.waste[drop:]
        hosts: dict[int, Waste] = {}
        for p in rest:
            if p.settled:
                hosts.setdefault(int(p.pos.x) // 16, p)
        for p in old:
            host = hosts.get(int(p.pos.x) // 16)
            if host is not None:
                host.size = min(MAX_WASTE_SIZE, host.size + p.size * 0.15)
            self.sucking.pop(id(p), None)
        world.waste[:] = rest
        self.moving = [p for p in rest if not p.settled or id(p) in self.sucking]
        self.version += 1

    # --------------------------------------------------------------- excretion
    def _excrete(self, world, minutes: float) -> None:
        """Fish waste (digested food plus background) and dead plant bits."""
        fish = world.fish
        if fish:
            keep = math.exp(-minutes / GUT_TAU_MINUTES)
            for f in fish:
                if f.gut > 0.002:
                    self._gut += f.gut * (1.0 - keep)
                    f.gut *= keep
            self._background += BACKGROUND_SPECKS_PER_DAY / 1440.0 * minutes
            count = int(self._gut / GUT_PER_SPECK)
            self._gut -= count * GUT_PER_SPECK
            extra = int(self._background)
            self._background -= extra
            for _ in range(min(count + extra, MAX_WASTE)):
                if self._last_spot is not None and self.rng.random() < CLUMP_CHANCE:
                    # Fish gather in the same spots: part of the waste lands in a clump.
                    x, y = self._last_spot
                    x += self.rng.uniform(-7.0, 7.0)
                    y += self.rng.uniform(-6.0, 6.0)
                else:
                    f = fish[self.rng.randrange(len(fish))]
                    x = f.pos.x - f.facing * f.length_px * 0.35
                    y = f.pos.y + f.length_px * 0.1
                    self._last_spot = (x, y)
                self.spawn_waste(world, x + self.rng.uniform(-3.0, 3.0), y)

        self._debris += minutes
        while self._debris >= PLANT_DEBRIS_MINUTES:
            self._debris -= PLANT_DEBRIS_MINUTES
            x = self.rng.uniform(*self.debris_x)
            y = world.terrain.floor_y(x) - self.rng.uniform(10.0, 90.0)
            if world.terrain.in_water(x, y):
                self.spawn_waste(world, x, y, size=self.rng.uniform(2.5, 3.5), kind="plant")
                self.model.add_rotted_food(0.005)

    # ------------------------------------------------------------ fast forward
    def fast_forward(self, world, minutes: float, load: float = 1.0) -> None:
        """Skip `minutes` of simulated time without animating anything.

        Food rots or is eaten as usual, drifting waste settles, the guts empty and the
        background specks (scaled by the fish `load`, 1 = the starting stock) pile up on
        the sand, capped like in normal play.
        """
        if minutes <= 0.0:
            return
        terrain = world.terrain
        # Food: settled flakes keep their rot clock, anything older than the rot time is mulm.
        keep: list[Food] = []
        for f in world.food:
            fl = self.flakes.get(id(f)) or self._new_flake(f)
            self.flakes[id(f)] = fl
            if f.eaten:
                self.model.add_eaten_food(flake_nitrogen(f))
                self._forget(f)
                continue
            fl.rest += minutes - (0.0 if f.settled else 1.0)
            if fl.rest >= ROT_MINUTES:
                self._settle_waste(world, f.pos.x, f.size * 0.6, f.seed, "mulm")
                self.model.add_rotted_food(flake_nitrogen(f))
                self._forget(f)
                continue
            keep.append(f)
        world.food[:] = keep
        # Waste still sinking lands on the sand.
        for w in world.waste:
            if not w.settled:
                self._to_floor(terrain, w, w.pos.x)
        self.sucking.clear()
        # Digested food becomes specks, plus the background waste and dead plant bits.
        gut = math.exp(-minutes / GUT_TAU_MINUTES)
        for f in world.fish:
            self._gut += f.gut * (1.0 - gut)
            f.gut *= gut
        specks = int(self._gut / GUT_PER_SPECK)
        self._gut -= specks * GUT_PER_SPECK
        self._background += BACKGROUND_SPECKS_PER_DAY / 1440.0 * minutes * max(0.0, load)
        extra = int(self._background)
        self._background -= extra
        for _ in range(min(specks + extra, MAX_WASTE)):
            self._settle_waste(world, self.rng.uniform(40.0, C.WIDTH - 40.0),
                               self.rng.uniform(*SPECK_SIZE), None, "mulm")
        self._debris += minutes
        bits = int(self._debris // PLANT_DEBRIS_MINUTES)
        self._debris -= bits * PLANT_DEBRIS_MINUTES
        for _ in range(min(bits, MAX_WASTE)):
            self._settle_waste(world, self.rng.uniform(*self.debris_x),
                               self.rng.uniform(2.5, 3.5), None, "plant")
        # Normal play only drops a bit where the spot is open water: sample that share.
        probe = min(bits, 200)
        if probe:
            ok = 0
            for _ in range(probe):
                x = self.rng.uniform(*self.debris_x)
                ok += terrain.in_water(x, terrain.floor_y(x) - self.rng.uniform(10.0, 90.0))
            # Bits fall evenly over the absence: on average only part is still mulm at the end.
            left = TAU_MULM / minutes * (1.0 - math.exp(-minutes / TAU_MULM))
            self.model.add_rotted_food(0.005 * bits * ok / probe * left)
        if len(world.waste) > MAX_WASTE:
            self._merge_old(world)
        self.moving = []
        self.version += 1

    def _to_floor(self, terrain, p, x: float) -> None:
        """Put a particle at rest on the sand at (about) x, never inside rock or the land."""
        for _ in range(40):
            if terrain.in_water(x, terrain.substrate_y(x)) and not terrain.solid(
                    x, terrain.substrate_y(x) + 1.0):
                break
            x += self.rng.uniform(-60.0, 60.0)
            x = min(max(x, 40.0), C.WIDTH - 40.0)
        p.pos.x = x
        p.pos.y = terrain.substrate_y(x) + self.rng.randrange(SAND_DEPTH)
        p.vel.xy = (0.0, 0.0)
        p.settled = True

    def _settle_waste(self, world, x: float, size: float, seed: int | None, kind: str) -> None:
        """Add a speck already at rest on the sand, favouring the low-flow spots."""
        if self.rng.random() < 0.6:
            x = self.sinks[self.rng.randrange(len(self.sinks))] + self.rng.uniform(-24.0, 24.0)
        w = Waste(pos=pygame.Vector2(x, 0.0), vel=pygame.Vector2(), size=size,
                  age=self.rng.uniform(0.0, 3600.0),
                  seed=self.rng.randrange(1 << 20) if seed is None else seed, kind=kind)
        self._to_floor(world.terrain, w, x)
        world.waste.append(w)

    # ------------------------------------------------------------------- state
    def save_state(self) -> dict:
        return {"gut": self._gut, "background": self._background, "debris": self._debris,
                "algae": self._algae}

    def load_state(self, state: dict) -> None:
        for key, attr in (("gut", "_gut"), ("background", "_background"),
                          ("debris", "_debris"), ("algae", "_algae")):
            try:
                setattr(self, attr, max(0.0, float(state.get(key, getattr(self, attr)))))
            except (TypeError, ValueError):
                pass

    # ---------------------------------------------------------------- siphoning
    def _forget(self, p) -> None:
        self.flakes.pop(id(p), None)
        self.sucking.pop(id(p), None)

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
        if t <= 0.0:
            self.sucking.pop(id(p), None)
            return True
        if dist > 0.5:
            step = min(dist, PULL_SPEED * dt)
            p.pos.x += dx / dist * step
            p.pos.y += dy / dist * step
        self.sucking[id(p)] = (t, tx, ty)
        return False
