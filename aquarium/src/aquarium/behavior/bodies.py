"""Dead animals: bodies sink with a slow rocking drift, rest on the floor and then cost nothing.

Land animals (crab, frog) stay where they stand. A body is "at rest" once `Fish.memory["rest"]` is set; the
system only looks at it again when the layout changes. Nothing here eats, schools or is counted by anything.
"""

from __future__ import annotations

import math

import pygame

from ..core import config as C
from . import caves, crawl, motion
from .mind import Mind, mind_of

V = pygame.Vector2

SINK = 20.0                 # px/s, terminal speed of a sinking body
SWAY = 7.0                  # px/s, sideways rocking of a sinking body
SINK_LIMIT = 90.0           # s: a body that has not found the floor by then is put down where it is
ROCK = 0.35                 # rad, head-down/head-up rocking while sinking


def forget(f) -> None:
    """The layout changed: look at this body again (the floor may have moved)."""
    f.memory.pop("rest", None)
    f.memory.pop("dead", None)


def _is_land(f) -> bool:
    return f.species.habitat != "water"


def _start(sys, f, m: Mind) -> None:
    """First frame as a body: leave any cave, stop everything, land animals settle on their surface."""
    f.memory["dead"] = True
    caves.reset(f, m, sys.world.terrain)
    f.shelter = -1
    f.vel.update(0.0, 0.0)
    f.mouth_open = 0.0
    m.food, m.notice_at, m.hide_spot, m.target = None, None, None, None
    m.dead_t = 0.0
    if _is_land(f):
        surf = sys.geo.crab_surface if f.species.kind == "crab" else sys.geo.land_surface
        f.pos.y = crawl.stand_y(surf, f.pos.x, m.half_h)[0]
        _rest(f)


def _rest(f) -> None:
    f.vel.update(0.0, 0.0)
    f.pitch = 0.0
    f.memory["rest"] = True


def _floor_below(terrain, x: float, y: float, half_h: float) -> bool:
    return terrain.solid(x, y + half_h + 1.5)


def sink(sys, f, dt: float) -> None:
    """One frame of a body that is not at rest yet."""
    m = mind_of(f, sys.rng, sys.now)
    if "dead" not in f.memory:
        _start(sys, f, m)
        if "rest" in f.memory:
            return
    terrain = sys.world.terrain
    now = sys.now
    m.dead_t += dt
    if f.depth > 0.9:                                # a snail that fell off the glass
        f.depth = max(0.85, f.depth - 0.15 * dt)
    if _floor_below(terrain, f.pos.x, f.pos.y, m.half_h) or m.dead_t > SINK_LIMIT:
        _rest(f)
        return
    phase = now * 0.8 + f.id * 1.7
    want = V(math.sin(phase) * SWAY, SINK)
    f.vel += (want - f.vel) * min(1.0, 2.0 * dt)
    rock = ROCK * math.sin(now * 0.9 + f.id * 2.1)
    f.pitch += (rock - f.pitch) * min(1.0, 3.0 * dt)
    motion.move_safe(terrain, f, dt, terrain.water_top + 1.0)


def drop(sys, f) -> None:
    """Put a body on the floor at once (after an absence): same place a sinking body would reach."""
    m = mind_of(f, sys.rng, sys.now)
    forget(f)
    _start(sys, f, m)
    if "rest" in f.memory:
        return
    terrain = sys.world.terrain
    if not terrain.in_water(f.pos.x, f.pos.y) or terrain.clearance(f.pos.x, f.pos.y) < 1.0:
        motion.unstick(terrain, f, terrain.water_top + 1.0)
    x, y = f.pos.x, f.pos.y
    while y < C.HEIGHT - 4.0 and not _floor_below(terrain, x, y, m.half_h):
        y += 3.0
    f.pos.update(x, y)
    if f.depth > 0.9:
        f.depth = 0.85
    _rest(f)
