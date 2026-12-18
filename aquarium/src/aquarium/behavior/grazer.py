"""Otocinclus: clings to rocks or the front glass, with rare short darts."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import pygame

from ..core import config as C
from ..core.world import Fish
from . import motion
from .mind import Mind

if TYPE_CHECKING:
    from .brain import BehaviorSystem

V = pygame.Vector2


def disturb(m: Mind) -> None:
    """Let go of the surface; a new spot is chosen after the fright."""
    m.mode = ""
    m.target = None


def _choose_spot(sys: "BehaviorSystem", f: Fish, m: Mind, hide: bool) -> None:
    rng = sys.rng
    taken = {om.spot for o, om in zip(sys.fish, sys.minds)
             if o.species.id == f.species.id and o is not f}
    options = [i for i, s in enumerate(sys.spots) if i not in taken and i != m.spot]
    if f.depth < C.PROP_DEPTH:
        # Behind the wreck it cannot reach the front glass inside the wreck's box.
        x0, y0, x1, y1 = sys.world.terrain.wreck_box
        options = [i for i in options
                   if not (sys.spots[i].kind == "glass"
                           and x0 - 30.0 < sys.spots[i].pos[0] < x1 + 30.0
                           and sys.spots[i].pos[1] > y0 - 15.0)]
    if hide:
        low = [i for i in options if sys.spots[i].kind == "rock"]
        options = low or options
    # Prefer reasonably near surfaces, with some variety.
    options.sort(key=lambda i: f.pos.distance_to(sys.spots[i].pos) * rng.uniform(0.4, 1.6))
    m.spot = options[0] if options else 0
    m.target = V(sys.spots[m.spot].pos)
    m.mode = "travel"
    m.mode_until = sys.now + 16.0


def otocinclus(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    rng = sys.rng
    now = sys.now
    if sys.fleeing(m):
        sys.swim(f, m, dt, m.flee_dir.copy(), m.burst * 0.85, "flee", response=22.0,
                 current=0.0, beat=1.2)
        return
    hide = now < m.hide_until
    if m.mode and sys.siphon_away(f) is not None:
        sys.swim(f, m, dt, V(), m.cruise * 2.0, "flee")
        disturb(m)
        return
    if not m.mode or m.target is None:
        _choose_spot(sys, f, m, hide)
    spot = sys.spots[m.spot]
    m.depth_target = 0.15 if hide else spot.depth

    if m.mode == "travel":
        offset = m.target - f.pos
        dist = offset.length()
        if dist < 3.0:
            m.mode = "cling"
            m.mode_until = now + rng.uniform(20.0, 70.0)
            m.act_at = now + rng.uniform(2.0, 6.0)
            m.direction = 1.0 if f.facing >= 0 else -1.0
        elif now > m.mode_until:            # cannot get there: try another place
            _choose_spot(sys, f, m, hide)
        else:
            close = dist < 36.0
            # Swims in short spurts.
            spurt = 1.0 if close or math.sin(now * 3.0 + f.id * 2.0) > -0.3 else 0.45
            speed = min(m.cruise * 2.0 * spurt, dist * 2.5 + 4.0)
            sys.swim(f, m, dt, offset, speed, "graze", response=5.0 if close else 2.5,
                     current=0.0 if close else 0.1, avoid=not close, beat=spurt)
        return

    # clinging: almost still, creeping a few pixels now and then
    if now > m.mode_until:
        _choose_spot(sys, f, m, hide)
        return
    if now >= m.act_at + 0.8:
        m.act_at = now + rng.uniform(2.5, 7.0)
        home = V(spot.pos)
        step = V(math.cos(spot.angle), math.sin(spot.angle)) * rng.uniform(-9.0, 9.0)
        goal = home + step
        if sys.world.terrain.in_water(goal.x, goal.y):
            m.target = goal
        if rng.random() < 0.25:
            m.direction = -m.direction
    creeping = now >= m.act_at
    offset = m.target - f.pos
    speed = min(10.0, offset.length() * 2.0) if creeping else 0.0
    if creeping and rng.random() < dt * 4.0:
        f.mouth_open = 0.5
    # Nose follows the surface it is stuck to.
    sys.swim(f, m, dt, offset, speed, "graze", response=6.0, current=0.0, avoid=False,
             face=m.direction, pitch=spot.angle * m.direction, beat=0.35 if creeping else 0.08)
