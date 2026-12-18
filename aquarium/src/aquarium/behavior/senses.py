"""Perception helpers: light activity, food, surfaces, escape and school paths."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import pygame

from ..core import config as C
from ..core.species import Species
from ..core.terrain import Terrain
from ..core.world import Fish, Food, World

V = pygame.Vector2

# Columns used by bottom dwellers: the whole sand floor, glass to glass.
SAND_X = (20.0, C.WIDTH - 20.0)


def column(terrain: Terrain) -> float:
    """Height of the water column in px (surface to deepest substrate)."""
    return max(p[1] for p in terrain.substrate_points) - terrain.water_top


# -------------------------------------------------------------------- light
def activity(light: float) -> float:
    """0 asleep .. 1 fully awake."""
    x = (light - 0.16) / 0.5
    x = 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)
    return x * x * (3.0 - 2.0 * x)


class Columns:
    """Per-column table of the sand and rock tops (rebuilt when the layout changes)."""

    def __init__(self, terrain: Terrain) -> None:
        self.floor = [terrain.floor_y(x) for x in range(C.WIDTH)]

    def y(self, x: float) -> float:
        i = int(x)
        return self.floor[0 if i < 0 else (C.WIDTH - 1 if i >= C.WIDTH else i)]


# --------------------------------------------------------------------- food
def notice_delay(f: Fish, target: pygame.Vector2, rng: random.Random) -> float:
    """0.2 .. 1.5 s: hungry and close animals notice first."""
    d = f.pos.distance_to(target)
    delay = 0.2 + min(1.0, d / 700.0) * (1.5 - f.hunger) + rng.uniform(-0.05, 0.25)
    return min(1.5, max(0.2, delay))


def pick_food(f: Fish, foods: list[Food],
              feeders: list[tuple[float, float, int]] = ()) -> Food | None:
    """Nearest flake, with a stable per-animal bias so they spread over the food.

    ``feeders`` (x, y, id) of the animals already feeding: a flake with someone
    right next to it is less attractive, so the school fans out over the food.
    """
    best: Food | None = None
    best_d = 1e18
    px, py = f.pos.x, f.pos.y
    for food in foods:
        if food.eaten:
            continue
        bias = 1.0 + ((f.id * 31 + food.seed) % 11) * 0.09
        dx, dy = food.pos.x - px, food.pos.y - py
        d = (dx * dx + dy * dy) * bias
        for fx, fy, fid in feeders:
            if fid != f.id and abs(fx - food.pos.x) < 45.0 and abs(fy - food.pos.y) < 40.0:
                d = d * 2.2 + 900.0
        if d < best_d:
            best_d = d
            best = food
    return best


# -------------------------------------------------------------------- points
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


def escape_direction(terrain: Terrain, pos: pygame.Vector2, away: pygame.Vector2,
                     reach: float, rng: random.Random) -> pygame.Vector2:
    """Unit direction roughly ``away`` from a threat that leads into open water."""
    if away.length_squared() < 1.0:
        away = V(1.0 if rng.random() < 0.5 else -1.0, 0.0)
    base = away.normalize()
    base.y *= 0.6
    base = base.normalize()
    best, best_score = base, -1e9
    for deg in (0, 30, -30, 60, -60, 95, -95, 135, -135):
        d = base.rotate(deg + rng.uniform(-8.0, 8.0))
        run = 0.0
        for k in (0.33, 0.66, 1.0):
            x, y = pos.x + d.x * reach * k, pos.y + d.y * reach * k
            if not terrain.in_water(x, y) or terrain.clearance(x, y) < 8.0:
                break
            run = k
        score = run * 160.0 + 90.0 * math.cos(math.radians(deg))
        if score > best_score:
            best, best_score = d, score
    return best


# --------------------------------------------------------------------- spots
@dataclass(frozen=True)
class ClingSpot:
    """A place an otocinclus can suck onto."""

    pos: tuple[float, float]
    kind: str            # rock | glass
    depth: float
    angle: float         # surface tangent, radians (folded to -pi/2..pi/2)


def _fold(angle: float) -> float:
    while angle > math.pi / 2:
        angle -= math.pi
    while angle < -math.pi / 2:
        angle += math.pi
    return angle


def cling_spots(terrain: Terrain, seed: int) -> list[ClingSpot]:
    """Surfaces an otocinclus can cling to.

    TODO(orchestrator): plants expose no leaf-surface query, so only the rocks
    and the front glass are used.
    """
    spots: list[ClingSpot] = []
    for rock in terrain.rocks:
        cx = sum(p[0] for p in rock) / len(rock)
        cy = sum(p[1] for p in rock) / len(rock)
        for (x0, y0), (x1, y1) in zip(rock, rock[1:]):
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
            ln = math.hypot(x - cx, y - cy) or 1.0
            x += (x - cx) / ln * 7.0
            y += (y - cy) / ln * 7.0
            if terrain.in_water(x, y) and y < terrain.substrate_y(x) - 12.0:
                spots.append(ClingSpot((x, y), "rock", 0.55,
                                       _fold(math.atan2(y1 - y0, x1 - x0))))
    rng = random.Random(seed * 101 + 4242)
    panes = 18
    width = (C.WIDTH - 80.0) / panes
    for i in range(panes):                   # one glass spot per vertical strip
        p = water_point(terrain, rng, 40.0 + i * width, 40.0 + (i + 1) * width,
                        terrain.water_top + 40.0, terrain.water_top + 400.0, 30.0)
        spots.append(ClingSpot((p.x, p.y), "glass", 1.0, rng.uniform(-0.5, 0.5)))
    return spots


# ------------------------------------------------------------------- school
class SchoolPath:
    """Slow shared wander target that keeps a school together."""

    def __init__(self, world: World, species: Species, rng: random.Random) -> None:
        terrain = world.terrain
        col = column(terrain)
        lo, hi = species.depth_band
        self.center = V(C.WIDTH * 0.5, terrain.water_top + 0.5 * (lo + hi) * col)
        self.ax = C.WIDTH * 0.5 - 130.0      # sweep the whole width of the tank
        self.ay = max(16.0, (hi - lo) * 0.45 * col)
        self.w1 = rng.uniform(0.04, 0.065)
        self.w2 = rng.uniform(0.085, 0.15)
        self.p1 = rng.uniform(0.0, math.tau)
        self.p2 = rng.uniform(0.0, math.tau)
        self.target = V(self.center)

    def update(self, world: World, t: float) -> None:
        terrain = world.terrain
        x = self.center.x + self.ax * math.sin(self.w1 * t + self.p1)
        y = self.center.y + self.ay * math.sin(self.w2 * t + self.p2)
        for _ in range(3):
            if terrain.in_water(x, y) and terrain.clearance(x, y) > 40.0:
                break
            x = (x + self.center.x) * 0.5
            y = (y + self.center.y) * 0.5
        self.target.update(x, y)
