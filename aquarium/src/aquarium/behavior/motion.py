"""Low-level movement: steering primitives, safe integration, animation.

Every free-swimming position change goes through :func:`move_safe`, which
slides along solids instead of entering them.  All vectors are screen pixels
(origin top-left, y down) and speeds are px/s.
"""

from __future__ import annotations

import math

import pygame

from ..core import config as C
from ..core.terrain import Terrain
from ..core.world import Fish

V = pygame.Vector2
TWO_PI = math.pi * 2.0


def clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else (hi if x > hi else x)


# ------------------------------------------------------------------ steering
def steer_to(f: Fish, target: pygame.Vector2, speed: float, arrive: float = 0.0) -> V:
    """Velocity toward ``target`` at ``speed``, easing inside ``arrive``."""
    d = target - f.pos
    dist = d.length()
    if dist < 1e-3:
        return V()
    if arrive > 0.0 and dist < arrive:
        speed *= dist / arrive
    return d * (speed / dist)


# ----------------------------------------------------------------- avoidance
def avoid(terrain: Terrain, f: Fish, desired: V, speed: float, look: float,
          half_h: float, length: float, surface_ok: bool = False) -> V:
    """Add look-ahead and near-field steering away from solids and the surface."""
    pos = f.pos
    clr = terrain.clearance(pos.x, pos.y)
    top = terrain.water_top + half_h + 2.0
    reach = length * look + 10.0
    # Open water all around: nothing to steer from.
    if clr > reach + half_h * 2.5 + 14.0 and pos.y > top + reach:
        return desired
    heading = f.vel if f.vel.length_squared() > 25.0 else desired
    if heading.length_squared() > 1e-6:
        d = heading.normalize()
        ahead = pos + d * reach
        if ahead.y <= terrain.water_top + 3.0:
            if not surface_ok:
                desired.y += speed * 0.8
        elif not terrain.in_water(ahead.x, ahead.y):
            rep = terrain.repel(ahead.x, ahead.y)
            if rep.length_squared() == 0.0:
                rep = -d
            desired += rep * (speed * 2.2)
        else:
            margin = half_h * 2.5 + 6.0
            ahead_clr = terrain.clearance(ahead.x, ahead.y)
            if ahead_clr < margin:
                push = speed * 1.6 * (1.0 - ahead_clr / margin)
                desired += terrain.repel(ahead.x, ahead.y) * push

    margin = half_h + 8.0
    if clr < margin:
        desired += terrain.repel(pos.x, pos.y) * (speed * 1.8 * (1.0 - clr / margin))

    if not surface_ok and pos.y < top + 14.0:
        desired.y += (top + 14.0 - pos.y) / 14.0 * speed * 0.6
    return desired


# --------------------------------------------------------------- integration
def free(terrain: Terrain, x: float, y: float, top_limit: float) -> bool:
    """True if an animal centre may be at (x, y)."""
    return (5.0 <= x < C.WIDTH - 5.0 and top_limit <= y < C.HEIGHT - 2.0
            and not terrain.solid(x, y))


def unstick(terrain: Terrain, f: Fish, top_limit: float) -> None:
    """Bring an animal that ended up outside open water back into it."""
    pos = f.pos
    pos.x = clamp(pos.x, 6.0, C.WIDTH - 6.0)
    pos.y = max(pos.y, top_limit)
    for _ in range(12):
        if free(terrain, pos.x, pos.y, top_limit):
            return
        rep = terrain.repel(pos.x, pos.y)
        if rep.length_squared() == 0.0:
            break
        pos += rep * 2.0
        pos.y = max(pos.y, top_limit)
    # Deep inside a solid: walk up until open water.
    while pos.y > top_limit and terrain.solid(pos.x, pos.y):
        pos.y -= 2.0
    pos.y = max(pos.y, top_limit)
    while terrain.solid(pos.x, pos.y) and pos.x < C.WIDTH - 8.0:
        pos.x += 4.0


def move_safe(terrain: Terrain, f: Fish, dt: float, top_limit: float) -> None:
    """Advance ``f.pos`` by ``f.vel*dt``: never solid, slide along surfaces."""
    pos = f.pos
    if pos.y < top_limit:
        # Ease back under the limit instead of teleporting (e.g. after a gulp).
        pos.y = min(top_limit, pos.y + 60.0 * dt + 0.5)
        top_limit = pos.y
    if not free(terrain, pos.x, pos.y, top_limit):
        unstick(terrain, f, top_limit)
    step = f.vel * dt
    length = step.length()
    n = 1 if length <= 4.0 else int(length / 4.0) + 1
    sub = step / n
    for _ in range(n):
        nx, ny = pos.x + sub.x, pos.y + sub.y
        if free(terrain, nx, ny, top_limit):
            pos.x, pos.y = nx, ny
            continue
        moved = False
        if abs(sub.x) > 1e-4 and free(terrain, nx, pos.y, top_limit):
            pos.x = nx
            f.vel.y *= 0.45
            moved = True
        elif abs(sub.y) > 1e-4 and free(terrain, pos.x, ny, top_limit):
            pos.y = ny
            f.vel.x *= 0.60
            moved = True
        if moved:
            continue
        rep = terrain.repel(pos.x, pos.y)
        if rep.length_squared() > 0.0:
            into = f.vel.dot(rep)
            if into < 0.0:
                f.vel -= rep * into
            f.vel += rep * 8.0
        else:
            f.vel *= 0.45
        break


# ---------------------------------------------------------------- animation
def animate(f: Fish, dt: float, burst_px: float, beat_scale: float = 1.0,
            face: float | None = None, pitch: float | None = None,
            pitch_limit: float = 0.5) -> None:
    """Advance ``swim_phase``; turn ``facing`` and ``pitch`` smoothly.

    ``face`` (+1/-1) and ``pitch`` override the values derived from velocity.
    """
    vx, vy = f.vel.x, f.vel.y
    speed = math.hypot(vx, vy)
    beat = (1.5 + 7.0 * speed / burst_px) * beat_scale
    f.swim_phase = (f.swim_phase + TWO_PI * beat * dt) % TWO_PI

    # facing: full turn in ~0.25 s, with hysteresis so small sway does not flip it
    if face is None:
        if vx > 7.0:
            face = 1.0
        elif vx < -7.0:
            face = -1.0
        else:
            face = 1.0 if f.facing >= 0.0 else -1.0
    f.facing += clamp(face - f.facing, -8.0 * dt, 8.0 * dt)

    if pitch is None:
        pitch = math.atan2(vy, abs(vx) + 4.0) if speed > 3.0 else 0.0
    pitch = clamp(pitch, -pitch_limit, pitch_limit)
    f.pitch += (pitch - f.pitch) * min(1.0, dt * 8.0)
    f.pitch = clamp(f.pitch, -pitch_limit, pitch_limit)
