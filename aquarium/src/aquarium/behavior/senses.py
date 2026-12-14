"""Perception helpers: light activity, food, surfaces and school paths."""

from __future__ import annotations

import math
import random

import pygame

from ..core import config as C
from ..core.species import Species
from ..core.terrain import Terrain
from ..core.world import Fish, Food, World
from . import tuning

V = pygame.Vector2


# -------------------------------------------------------------------- light
def activity(light: float, species: Species) -> float:
    """0 asleep .. 1 fully awake.  Cory and shrimp stay active at night."""
    if species.bottom_dweller:
        return 1.0 if light >= 0.2 else 0.8
    x = (light - 0.16) / 0.44
    x = 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)
    return x * x * (3.0 - 2.0 * x)


# ------------------------------------------------------------------ surfaces
def support_y(terrain: Terrain, f: Fish, now: float, step: float = 8.0) -> float:
    """y of the first solid surface below the fish (cached for ~0.2 s)."""
    m = f.memory
    cache = m.get("_support")
    if cache is not None:
        sx, sy, stamp = cache
        if abs(sx - f.pos.x) < 10.0 and now - stamp < 0.2:
            return sy
    x = f.pos.x
    y = f.pos.y + step * 0.5
    limit = C.HEIGHT - 2.0
    while y < limit:
        if terrain.solid(x, y):
            break
        y += step
    sy = min(y, limit)
    m["_support"] = (x, sy, now)
    return sy


def floor_at(terrain: Terrain, x: float) -> float:
    """Column floor (used for targets, not for collisions)."""
    return terrain.floor_y(x)


# --------------------------------------------------------------------- food
def food_target(world: World, f: Fish) -> Food | None:
    """Nearest flake this animal can eat, or None."""
    bottom = f.species.bottom_dweller
    best: Food | None = None
    best_d2 = 1e18
    for food in world.food:
        if food.eaten:
            continue
        if bottom:
            if not food.settled:
                continue
        elif food.settled and food.pos.y > world.terrain.water_top + 0.85 * _column(world.terrain):
            # mid-water fish do not grub on the substrate
            continue
        d2 = f.pos.distance_squared_to(food.pos)
        if d2 < best_d2:
            best_d2 = d2
            best = food
    return best


def _column(terrain: Terrain) -> float:
    bottom = max(p[1] for p in terrain.substrate_points)
    return bottom - terrain.water_top


def notice_delay(f: Fish, target: pygame.Vector2, rng: random.Random) -> float:
    """0.2 .. 1.5 s: hungry and close fish notice first."""
    d = f.pos.distance_to(target)
    delay = 0.2 + min(1.0, d / 700.0) * (1.5 - f.hunger)
    return min(1.5, max(0.2, delay)) + rng.uniform(-0.05, 0.1)


# -------------------------------------------------------------------- spots
def water_point(terrain: Terrain, rng: random.Random, x_lo: float, x_hi: float,
                y_lo: float, y_hi: float, clearance: float = 20.0,
                tries: int = 32) -> pygame.Vector2:
    """Deterministic random open-water point inside a rectangle."""
    for _ in range(tries):
        x = rng.uniform(x_lo, x_hi)
        y = rng.uniform(y_lo, y_hi)
        if terrain.in_water(x, y) and terrain.clearance(x, y) >= clearance:
            return V(x, y)
    return terrain.random_water_point(rng, y_lo, y_hi, min(clearance, 14.0))


def rest_spot(world: World, f: Fish, t: tuning.Tuning, rng: random.Random) -> pygame.Vector2:
    """Low, plant/wood-side hiding place for resting and after repeated taps."""
    terrain = world.terrain
    col = _column(terrain)
    top = terrain.water_top
    lo, hi = t.rest_band
    return water_point(terrain, rng, 500.0, 960.0,
                       top + lo * col, top + hi * col, clearance=22.0)


def hide_spot(world: World, f: Fish, rng: random.Random) -> pygame.Vector2:
    """Back of the tank, low, near the driftwood (plants are not queryable yet)."""
    terrain = world.terrain
    col = _column(terrain)
    top = terrain.water_top
    return water_point(terrain, rng, 540.0, 880.0,
                       top + 0.55 * col, top + 0.85 * col, clearance=20.0)


def cling_spots(terrain: Terrain) -> list[tuple[pygame.Vector2, str, float]]:
    """Surfaces an otocinclus can cling to: (point, kind, depth).

    TODO(orchestrator): plants expose no leaf-surface query, so leaves are
    approximated by the driftwood and rock spots only.
    """
    spots: list[tuple[pygame.Vector2, str, float]] = []
    for a, b, radius in terrain.driftwood:
        ax, ay = a
        bx, by = b
        dx, dy = bx - ax, by - ay
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln, dx / ln
        for i in range(1, 10):
            u = i / 10.0
            for side in (-1.0, 1.0):
                x = ax + dx * u + nx * side * (radius + 4.0)
                y = ay + dy * u + ny * side * (radius + 4.0)
                if terrain.in_water(x, y) and terrain.clearance(x, y) >= 6.0:
                    spots.append((V(x, y), "wood", 0.72))
    for rock in terrain.rocks:
        cx = sum(p[0] for p in rock) / len(rock)
        cy = sum(p[1] for p in rock) / len(rock)
        for x, y in rock:
            dx, dy = x - cx, y - cy
            ln = math.hypot(dx, dy) or 1.0
            px, py = x + dx / ln * 7.0, y + dy / ln * 7.0
            if terrain.in_water(px, py) and terrain.clearance(px, py) >= 6.0:
                spots.append((V(px, py), "rock", 0.38))
    rng = random.Random(4242)
    for _ in range(8):
        p = terrain.random_water_point(rng, terrain.water_top + 40.0,
                                       terrain.water_top + 300.0, min_clearance=30.0)
        spots.append((p, "glass", 1.0))
    return spots


# ------------------------------------------------------------------- school
class SchoolPath:
    """Slow shared wander target that keeps a school together."""

    def __init__(self, world: World, species: Species, rng: random.Random) -> None:
        terrain = world.terrain
        top = terrain.water_top
        col = _column(terrain)
        lo, hi = species.depth_band
        self.center = V(950.0, top + 0.5 * (lo + hi) * col)
        self.ax = 230.0
        self.ay = max(16.0, (hi - lo) * 0.45 * col)
        self.w1 = rng.uniform(0.055, 0.095)
        self.w2 = rng.uniform(0.085, 0.15)
        self.p1 = rng.uniform(0.0, math.tau)
        self.p2 = rng.uniform(0.0, math.tau)
        self.target = V(self.center)

    def update(self, world: World, t: float) -> None:
        terrain = world.terrain
        x = self.center.x + self.ax * math.sin(self.w1 * t + self.p1)
        y = self.center.y + self.ay * math.sin(self.w2 * t + self.p2)
        for _ in range(3):
            if terrain.in_water(x, y) and terrain.clearance(x, y) > 24.0:
                break
            x = (x + self.center.x) * 0.5
            y = (y + self.center.y) * 0.5
        self.target.update(x, y)
