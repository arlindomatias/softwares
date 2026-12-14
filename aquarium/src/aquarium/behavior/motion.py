"""Low-level movement: body metrics, steering primitives, safe integration.

Every position change in this package goes through :func:`move_safe`, which
slides along solids instead of entering them.  All vectors are screen pixels
(origin top-left, y down) and speeds are px/s.
"""

from __future__ import annotations

import math
import random

import pygame

from ..core import config as C
from ..core.terrain import Terrain
from ..core.world import Fish
from .tuning import Tuning

V = pygame.Vector2
TWO_PI = math.pi * 2.0


# --------------------------------------------------------------------- body
def body(f: Fish) -> tuple[float, float, float, float, float]:
    """(length, height, half height, cruise px/s, burst px/s), cached per fish."""
    b = f.memory.get("_body")
    if b is None:
        length = f.length_px
        height = length * f.species.body_ratio
        b = (length, height, height * 0.5,
             f.species.cruise_speed * length, f.species.burst_speed * length)
        f.memory["_body"] = b
    return b


def speed_cap(burst_px: float) -> float:
    return burst_px * 1.05


# ------------------------------------------------------------------ steering
def steer_to(f: Fish, target: pygame.Vector2, speed: float, arrive: float = 0.0) -> V:
    """Unit-free velocity toward ``target`` at ``speed``, easing inside ``arrive``."""
    d = target - f.pos
    dist = d.length()
    if dist < 1e-3:
        return V()
    if arrive > 0.0 and dist < arrive:
        speed *= dist / arrive
    return d * (speed / dist)


def separation(f: Fish, others: list[Fish], radius: float) -> V:
    """Inverse-square push away from neighbours inside ``radius``."""
    push = V()
    r2 = radius * radius
    for o in others:
        if o is f:
            continue
        d = f.pos - o.pos
        d2 = d.length_squared()
        if 4.0 < d2 < r2:
            push += d * (1.0 / d2)
    length = push.length()
    if length > 1.0:
        push *= 1.0 / length
    return push


def alignment(f: Fish, others: list[Fish], radius: float) -> V:
    """Average heading of same-species neighbours, as a unit vector."""
    acc = V()
    n = 0
    r2 = radius * radius
    for o in others:
        if o is f:
            continue
        if f.pos.distance_squared_to(o.pos) < r2:
            spd = o.vel.length()
            if spd > 1.0:
                acc += o.vel * (1.0 / spd)
                n += 1
    if not n:
        return V()
    return acc * (1.0 / n)


def cohesion(f: Fish, others: list[Fish], radius: float) -> V:
    """Heading toward the centroid of same-species neighbours."""
    acc = V()
    n = 0
    r2 = radius * radius
    for o in others:
        if o is f:
            continue
        if f.pos.distance_squared_to(o.pos) < r2:
            acc += o.pos
            n += 1
    if not n:
        return V()
    return steer_to(f, acc * (1.0 / n), 1.0)


# ------------------------------------------------------------------ profiles
def pulse_drive(f: Fish, t: Tuning, dt: float, rng: random.Random, active: bool) -> float:
    """Burst-and-glide drive in 0..1: quick tail-beat pulse, slow coast."""
    m = f.memory
    if "pulse_on" not in m:
        m["pulse_on"] = bool(rng.getrandbits(1))
        m["pulse_left"] = rng.uniform(0.0, 0.6)
        m["drive"] = 0.3
    m["pulse_left"] -= dt
    if m["pulse_left"] <= 0.0:
        if m["pulse_on"]:
            m["pulse_on"] = False
            m["pulse_left"] = rng.uniform(*t.pulse_off)
        else:
            m["pulse_on"] = True
            m["pulse_left"] = rng.uniform(*t.pulse_on)
    drive = float(m["drive"])
    if active and m["pulse_on"]:
        drive += (1.0 - drive) * min(1.0, dt * 9.0)
    else:
        drive *= math.exp(-dt * 2.4)
    m["drive"] = drive
    return drive


def wander_offset(f: Fish, t: Tuning, dt: float, rng: random.Random, gain: float = 1.0) -> float:
    """Bounded random-walk heading offset in radians."""
    m = f.memory
    a = m.get("wander", 0.0)
    a += rng.gauss(0.0, t.wander_rate * gain * math.sqrt(dt))
    a *= math.exp(-dt * 0.8)          # mean-reverting, stays small
    a = max(-0.85, min(0.85, a))
    m["wander"] = a
    return a


# ----------------------------------------------------------------- avoidance
def avoid(terrain: Terrain, f: Fish, desired: V, speed: float, t: Tuning,
          half_h: float, length: float, surface_ok: bool = False) -> V:
    """Add look-ahead and near-field steering away from solids and the surface."""
    pos = f.pos
    heading = f.vel if f.vel.length_squared() > 25.0 else desired
    if heading.length_squared() > 1e-6:
        d = heading.normalized()
        ahead = pos + d * (length * t.look + 10.0)
        if ahead.y <= terrain.water_top + 3.0 and not surface_ok:
            desired.y += speed * 0.8
        elif not terrain.in_water(ahead.x, ahead.y):
            rep = terrain.repel(ahead.x, ahead.y)
            if rep.length_squared() == 0.0:
                rep = -d
            desired += rep * (speed * 2.2)
        else:
            margin = half_h * 2.5 + 6.0
            clr = terrain.clearance(ahead.x, ahead.y)
            if clr < margin:
                desired += terrain.repel(ahead.x, ahead.y) * (speed * 1.6 * (1.0 - clr / margin))

    margin = half_h + 7.0
    clr = terrain.clearance(pos.x, pos.y)
    if clr < margin:
        rep = terrain.repel(pos.x, pos.y)
        desired += rep * (speed * 1.8 * (1.0 - clr / margin))

    top = terrain.water_top + half_h + 2.0
    if not surface_ok and pos.y < top + 24.0:
        desired.y += min(90.0, (top + 24.0 - pos.y) * 2.5)
    return desired


# --------------------------------------------------------------- integration
def _free(terrain: Terrain, x: float, y: float, top_limit: float) -> bool:
    return (5.0 <= x < C.WIDTH - 5.0 and top_limit < y < C.HEIGHT - 2.0
            and terrain.in_water(x, y))


def _unstick(terrain: Terrain, f: Fish, top_limit: float) -> None:
    """Nudge a fish that ended up outside open water back into it."""
    pos = f.pos
    if pos.y < top_limit:
        pos.y = top_limit
    for _ in range(10):
        if _free(terrain, pos.x, pos.y, top_limit):
            return
        rep = terrain.repel(pos.x, pos.y)
        if rep.length_squared() == 0.0:
            pos.x = min(max(pos.x, 8.0), C.WIDTH - 8.0)
            pos.y = max(pos.y, top_limit)
            return
        pos += rep * 1.5


def move_safe(terrain: Terrain, f: Fish, dt: float, top_limit: float) -> None:
    """Advance ``f.pos`` by ``f.vel*dt``: never solid, slide along surfaces."""
    pos = f.pos
    if pos.y < top_limit:
        f.pos.y = top_limit
    step = f.vel * dt
    length = step.length()
    n = 1 if length <= 5.0 else min(3, int(length / 5.0) + 1)
    sub = step / n
    for _ in range(n):
        nx, ny = pos.x + sub.x, pos.y + sub.y
        if _free(terrain, nx, ny, top_limit):
            pos.x, pos.y = nx, ny
            continue
        moved = False
        if abs(sub.x) > 1e-4 and _free(terrain, pos.x + sub.x, pos.y, top_limit):
            pos.x += sub.x
            f.vel.y *= 0.45
            moved = True
        if abs(sub.y) > 1e-4 and _free(terrain, pos.x, pos.y + sub.y, top_limit):
            pos.y += sub.y
            f.vel.x *= 0.60
            moved = True
        if moved:
            continue
        _unstick(terrain, f, top_limit)
        rep = terrain.repel(pos.x, pos.y)
        if rep.length_squared() > 0.0:
            into = f.vel.dot(rep)
            if into < 0.0:
                f.vel -= rep * into
            f.vel += rep * 6.0
        else:
            f.vel *= 0.45
        break


# ---------------------------------------------------------------- animation
def animate(f: Fish, dt: float, burst_px: float, resting: bool = False) -> None:
    """Advance ``swim_phase``; face and pitch follow the velocity smoothly."""
    speed = f.vel.length()
    beat = 1.5 + 7.0 * speed / max(burst_px, 1e-3)
    if resting:
        beat *= 0.55
    f.swim_phase = (f.swim_phase + TWO_PI * beat * dt) % TWO_PI

    # facing, with hysteresis so small sway does not flip it
    if f.vel.x > 6.0:
        target = 1.0
    elif f.vel.x < -6.0:
        target = -1.0
    else:
        target = f.facing
    f.facing += (target - f.facing) * min(1.0, dt * 8.0)
    if f.facing > 1.0:
        f.facing = 1.0
    elif f.facing < -1.0:
        f.facing = -1.0

    # pitch: nose follows the vertical part of the velocity
    pitch = math.atan2(f.vel.y, abs(f.vel.x) + 1e-3)
    pitch = max(-0.9, min(0.9, pitch))
    f.pitch += (pitch - f.pitch) * min(1.0, dt * 7.0)


def clamp_pitch(f: Fish, limit: float) -> None:
    if f.pitch > limit:
        f.pitch = limit
    elif f.pitch < -limit:
        f.pitch = -limit
