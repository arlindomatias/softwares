"""Bottom dwellers: corydoras (hop, sift, rest, gulp air) and cherry shrimp
(walk on surfaces, pick, short swims, tail-flick)."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import pygame

from ..core import config as C
from ..core import events as E
from ..core.terrain import Terrain
from ..core.world import Fish, Food
from . import motion, senses
from .mind import Mind

if TYPE_CHECKING:
    from .brain import BehaviorSystem

V = pygame.Vector2

FLICK_TIME = 0.15
FLICK_LENGTHS = 2.6             # body lengths covered by one tail flick
DIVER_MARGIN = 14.0             # px each side of the diver where corys never settle


# ====================================================================== cory
def _off_diver(sys: "BehaviorSystem", x: float, side: float = 0.0) -> float | None:
    """Nearest column clear of the diver if ``x`` is over it (``side``: leave that way), else None."""
    (bx, _), _, r = sys.world.terrain.diver
    reach = r + DIVER_MARGIN
    if abs(x - bx) >= reach:
        return None
    side = side or (1.0 if x >= bx else -1.0)
    out = bx + side * (reach + 6.0)
    if not senses.SAND_X[0] <= out <= senses.SAND_X[1]:
        out = bx - side * (reach + 6.0)
    return out


def _cory_move(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float, tx: float, speed: float,
               state: str, lift: float = 0.0, pitch: float | None = None,
               face: float | None = None, response: float = 6.0, beat: float = 1.0) -> None:
    """Swim just above the sand/rocks toward column ``tx``."""
    terrain = sys.world.terrain
    x = f.pos.x
    tx = motion.clamp(tx, *senses.SAND_X)
    dx = tx - x
    side = 1.0 if dx >= 0 else -1.0
    reach = m.length * 0.5 if abs(dx) > 8.0 else 0.0
    gy = min(sys.columns.y(x), sys.columns.y(x + side * reach))
    ty = gy - m.half_h - 1.0 - lift
    vx = motion.clamp(dx * 3.0, -speed, speed)
    climb = max(speed, 45.0)
    vy = motion.clamp((ty - f.pos.y) * 4.0, -climb, climb)
    if f.pos.y < ty - 60.0:             # high above the bottom: glide down gently
        vy = min(vy, 70.0)
    if vy < -20.0 and abs(vx) > 1.0:    # a rock ahead: go up before going on
        vx *= 0.4
    (bx, _), (_, by), r = terrain.diver
    if abs(x - bx) < r + m.length * 0.6 and (tx - bx) * (x - bx) < 0.0:
        over = by - r - m.half_h - 5.0  # crossing the diver: rise above the helmet first
        if f.pos.y > over + 4.0:
            vx = math.copysign(18.0, x - bx) if abs(x - bx) < r + DIVER_MARGIN else 0.0
        vy = motion.clamp((over - f.pos.y) * 4.0, -climb, climb)
    crowd = sys.flock.space.get(f.id)
    # Keep about a body length from the other corys, but not while hopping over the
    # diver: two that meet there would hold each other on the helmet.
    if crowd is not None and _off_diver(sys, x) is None:
        vx += crowd[0] * m.cruise * 3.2
    away = sys.siphon_away(f)
    if away is not None:
        vx, vy = away.x * m.cruise * 3.0, min(0.0, away.y) * m.cruise * 3.0
        response, pitch, face, state = 14.0, None, None, "flee"
    k = min(1.0, response * dt)
    f.vel.x += (vx - f.vel.x) * k
    f.vel.y += (vy - f.vel.y) * k
    motion.move_safe(terrain, f, dt, terrain.water_top + m.half_h + 1.5)
    f.state = state
    motion.animate(f, dt, m.burst, beat, face, pitch, 0.9)


def _cory_neighbour_x(sys: "BehaviorSystem", f: Fish) -> float:
    """Column near another cory: they like company."""
    rng = sys.rng
    others = [o.pos.x for o in sys.fish if o.species.id == f.species.id and o is not f]
    gap = f.length_px * 1.1
    x = f.pos.x
    for _ in range(6):                   # a loose group: near company, never on top of it
        if others and rng.random() < 0.55:
            x = rng.choice(others) + rng.choice((-1.0, 1.0)) * rng.uniform(gap, 190.0)
        else:
            x = f.pos.x + rng.uniform(-450.0, 450.0)
        x = motion.clamp(x, *senses.SAND_X)
        clear = _off_diver(sys, x)
        x = x if clear is None else clear
        if all(abs(x - ox) > gap for ox in others):
            break
    return x


def _cory_gulp(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    """Dash to the surface for a gulp of air, then glide back down."""
    terrain = sys.world.terrain
    top = terrain.water_top
    side = 1.0 if f.facing >= 0 else -1.0
    if m.mode == "gulp_move":
        _cory_move(sys, f, m, dt, m.target.x, m.cruise * 2.0, "forage", lift=10.0)
        if abs(f.pos.x - m.target.x) < 16.0 or sys.now > m.mode_until:
            m.mode, m.mode_until = "gulp_up", sys.now + 8.0
        return
    sys.swim(f, m, dt, V(side * 0.22, -1.0), m.burst * 0.55, "gulp", response=8.0,
             surface_ok=True, current=0.1, avoid=False, face=side, pitch=-0.9,
             pitch_limit=0.9, beat=1.3)
    mx, my = sys.mouth(f)
    if my <= top + 3.0 or f.pos.y <= top + m.half_h + 4.0:
        f.mouth_open = 1.0
        sys.world.events.emit(E.SURFACE_GULP, pos=V(mx, top))
        m.mode, m.mode_until = "dive", sys.now + 10.0
        m.target = V(_cory_neighbour_x(sys, f), 0.0)
        f.vel.y = m.burst * 0.3
    elif sys.now > m.mode_until:
        m.mode, m.mode_until = "dive", sys.now + 10.0


def cory(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    terrain = sys.world.terrain
    rng = sys.rng
    now = sys.now
    if m.target is None:
        m.target = V(_cory_neighbour_x(sys, f), 0.0)
        m.mode = "move"
        m.depth_target = rng.uniform(0.3, 0.9)

    if sys.fleeing(m):
        side = 1.0 if m.flee_dir.x >= 0 else -1.0
        _cory_move(sys, f, m, dt, f.pos.x + side * 160.0, m.burst * 0.85, "flee",
                   lift=24.0, response=20.0, beat=1.3)
        m.mode, m.mode_until = "move", now + 2.0
        m.target.x = f.pos.x
        return
    if now < m.hide_until:
        m.depth_target = 0.15
        if m.hide_spot is None:
            m.hide_spot = V(f.pos.x + rng.uniform(-150.0, 150.0), 0.0)
        near = abs(f.pos.x - m.hide_spot.x) < 25.0
        _cory_move(sys, f, m, dt, m.hide_spot.x, m.cruise * (0.15 if near else 1.4),
                   "rest" if near else "cruise", beat=0.5 if near else 1.0)
        return
    if m.mode in ("gulp_move", "gulp_up"):
        _cory_gulp(sys, f, m, dt)
        return
    if m.mode == "dive":
        _cory_move(sys, f, m, dt, m.target.x, m.cruise * 1.4, "cruise", response=3.0, beat=0.6)
        low = f.pos.y > sys.columns.y(f.pos.x) - m.half_h - 8.0
        if low or now > m.mode_until:
            m.mode, m.mode_until = "move", now + rng.uniform(2.0, 5.0)
            m.gulp_at = now + rng.uniform(50.0, 170.0) * m.tune.gulp
        return

    food = None
    if sys.food_settled:
        eligible = [x for x in sys.food_settled
                    if x.pos.y > sys.columns.y(x.pos.x) - 16.0]
        food = sys.seek_food(f, m, eligible)
    if food is not None:
        _cory_feed(sys, f, m, dt, food)
        return

    if now >= m.gulp_at:
        m.mode, m.mode_until = "gulp_move", now + 6.0
        m.target = V(f.pos.x, 0.0)
        return

    if now >= m.mode_until:
        roll = rng.random()
        if m.mode != "rest" and roll < 0.12:
            m.mode, m.mode_until = "rest", now + rng.uniform(5.0, 16.0)
        elif m.mode != "sift" and roll < 0.55:
            m.mode, m.mode_until = "sift", now + rng.uniform(1.5, 4.5)
        else:
            m.mode, m.mode_until = "move", now + rng.uniform(1.0, 3.5)
            m.target = V(_cory_neighbour_x(sys, f), 0.0)
            m.depth_target = motion.clamp(m.depth_target + rng.uniform(-0.2, 0.2), 0.25, 0.92)

    side = 1.0 if f.facing >= 0 else -1.0
    clear = _off_diver(sys, f.pos.x, side)
    if clear is not None and (m.mode != "move" or _off_diver(sys, m.target.x) is not None):
        m.mode, m.mode_until, m.target = "move", now + 3.0, V(clear, 0.0)
    if m.mode == "rest":
        _cory_move(sys, f, m, dt, f.pos.x, 0.0, "rest", pitch=0.04, face=side, beat=0.25)
    elif m.mode == "sift":
        # Nose in the sand, shuffling forward in little jerks.
        jerk = max(0.0, math.sin(now * 5.0 + f.id * 2.0))
        if rng.random() < dt * 2.5:
            f.mouth_open = 0.7
        _cory_move(sys, f, m, dt, f.pos.x + side * 30.0, 14.0 * jerk, "forage",
                   pitch=(0.5 + 0.12 * math.sin(now * 9.0 + f.id)) * m.tune.nose, face=side, beat=0.6)
    else:
        # Short hops along the bottom.
        phase = (now * 1.4 + f.id * 0.37) % 1.0
        hop = max(0.0, math.sin(phase * math.pi / 0.6)) if phase < 0.6 else 0.0
        arrived = abs(m.target.x - f.pos.x) < 14.0
        if arrived:
            m.mode_until = min(m.mode_until, now)
        _cory_move(sys, f, m, dt, m.target.x, m.cruise * (0.5 + 1.4 * hop), "forage",
                   lift=12.0 * hop, pitch=(0.3 - 0.5 * hop) * m.tune.nose, beat=0.6 + 0.7 * hop)


def _cory_feed(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float, food: Food) -> None:
    half = m.length * 0.5
    dx = food.pos.x - f.pos.x
    side = 1.0 if dx >= 0 else -1.0
    if abs(dx) < half * 0.4:
        side = 1.0 if f.facing >= 0 else -1.0
    near = abs(dx) < m.length * 1.5
    pitch = face = None
    goal_x = food.pos.x
    if near:
        pitch = motion.clamp(math.asin(motion.clamp((food.pos.y - f.pos.y) / half, -0.95, 0.95)),
                             -0.2, 0.9)
        goal_x = food.pos.x - side * math.cos(pitch) * half
        face = side
    speed = min(m.cruise * 1.8, abs(goal_x - f.pos.x) * 4.0 + 3.0)
    _cory_move(sys, f, m, dt, goal_x, speed, "feed", pitch=pitch, face=face)
    sys.try_bite(f, m, food)


# ==================================================================== shrimp
def _stand_y(sys: "BehaviorSystem", m: Mind, x: float) -> tuple[float, float]:
    """(centre y of a shrimp standing at x, surface slope dy/dx)."""
    columns = sys.columns
    slope = (columns.y(x + 7.0) - columns.y(x - 7.0)) / 14.0
    slope = motion.clamp(slope, -3.0, 3.0)
    lift = (m.half_h + 0.5) * min(1.7, math.sqrt(1.0 + slope * slope))
    y = columns.y(x) - lift
    return max(y, sys.world.terrain.water_top + m.half_h + 1.0), slope


def start_flick(f: Fish, m: Mind, threat: pygame.Vector2, rng, now: float) -> None:
    """Snap the tail: shoot backwards, facing the threat."""
    away = f.pos - threat
    if away.length_squared() < 1.0:
        away = V(-f.facing or 1.0, 0.0)
    away = away.normalize()
    away.y = min(away.y, 0.1) - 0.55          # off the surface, not into it
    m.flee_dir = away.normalize()
    m.flee_at = now
    m.flee_until = now + FLICK_TIME
    m.mode = "flick"


def _shrimp_swim_to(sys: "BehaviorSystem", m: Mind, x: float, now: float) -> None:
    """Start a short swim to a surface point near column ``x``."""
    terrain = sys.world.terrain
    x = motion.clamp(x, *senses.SAND_X)
    y, _ = _stand_y(sys, m, x)
    m.target, m.mode = V(x, y), "swim"
    m.mode_until = now + 7.0


def _shrimp_air(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float, vx: float, vy: float,
                response: float, state: str, face: float | None, beat: float) -> None:
    """Free movement off the surface."""
    terrain = sys.world.terrain
    away = sys.siphon_away(f)
    if away is not None:
        vx, vy = away.x * 90.0, away.y * 90.0
        response, state = 14.0, "flee"
    k = min(1.0, response * dt)
    f.vel.x += (vx - f.vel.x) * k
    f.vel.y += (vy - f.vel.y) * k
    motion.move_safe(terrain, f, dt, terrain.water_top + m.half_h + 1.0)
    f.state = state
    motion.animate(f, dt, m.burst, beat, face, None, 0.5)


def _shrimp_walk(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float, speed: float,
                 state: str) -> None:
    """Step along the current surface in ``m.direction``."""
    terrain = sys.world.terrain
    x = f.pos.x
    stand, slope = _stand_y(sys, m, x)
    if abs(stand - f.pos.y) > 9.0:            # not on the surface: swim/drop to it
        m.mode, m.target, m.mode_until = "sink", None, sys.now + 30.0
        return
    nx = x + m.direction * speed * dt / math.sqrt(1.0 + slope * slope)
    cliff = abs(sys.columns.y(nx + m.direction * 5.0) - sys.columns.y(x)) > 30.0
    ny, _ = _stand_y(sys, m, nx)
    if cliff or not senses.SAND_X[0] <= nx <= senses.SAND_X[1] or terrain.solid(nx, ny):
        m.direction = -m.direction
        nx, ny = x, stand
        if sys.rng.random() < 0.4:            # hop off the ledge instead
            _shrimp_swim_to(sys, m, x - m.direction * sys.rng.uniform(40.0, 120.0), sys.now)
            return
    y = f.pos.y + (ny - f.pos.y) * min(1.0, dt * 14.0)
    if terrain.solid(nx, y):
        y = ny
    f.vel.update((nx - x) / dt, motion.clamp((y - f.pos.y) / dt, -60.0, 60.0))
    if not terrain.solid(nx, y):
        f.pos.update(nx, y)
    f.state = state
    face = m.direction if speed > 0.5 else (1.0 if f.facing >= 0 else -1.0)
    # pitch follows the slope of what it walks on
    motion.animate(f, dt, m.burst, 1.0 if speed > 0.5 else 0.4, face,
                   math.atan(slope * face), 0.5)


def _shrimp_neighbour(sys: "BehaviorSystem", f: Fish, m: Mind) -> float | None:
    """Direction away from a shrimp that touches this one, if any."""
    for o in sys.fish:
        if o is not f and o.species.kind == "shrimp":
            dx = f.pos.x - o.pos.x
            if abs(dx) < m.length * 1.15 and abs(f.pos.y - o.pos.y) < 14.0:
                return 1.0 if dx > 0.0 or (dx == 0.0 and f.id > o.id) else -1.0
    return None


def shrimp(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    terrain = sys.world.terrain
    rng = sys.rng
    now = sys.now
    if not m.mode:
        m.mode, m.mode_until = "walk", now + rng.uniform(1.0, 5.0)
        f.pos.x = motion.clamp(f.pos.x, *senses.SAND_X)
        f.pos.y, _ = _stand_y(sys, m, f.pos.x)
        m.depth_target = rng.uniform(0.2, 0.92)

    if m.mode == "flick":
        if now < m.flee_until:
            v = m.flee_dir * (FLICK_LENGTHS * m.length / FLICK_TIME)
            face = -1.0 if m.flee_dir.x >= 0 else 1.0       # tail first
            _shrimp_air(sys, f, m, dt, v.x, v.y, 60.0, "flee", face, 2.0)
            return
        m.mode, m.target, m.mode_until = "sink", None, now + 30.0
        f.vel *= 0.15

    if m.mode == "swim":
        offset = m.target - f.pos
        dist = offset.length()
        if dist < 7.0 or now > m.mode_until:
            m.mode, m.target, m.mode_until = "sink", None, now + 30.0
        else:
            speed = min(m.cruise * 3.5, dist * 2.0 + 8.0)
            v = offset * (speed / dist)
            v.y -= min(34.0, dist * 0.3)        # arc upward, then drop in
            if not motion.free(terrain, f.pos.x + v.x * 0.25, f.pos.y + v.y * 0.25,
                               terrain.water_top + m.half_h):
                v.y = -abs(v.y) - 30.0
                v.x *= 0.3
            _shrimp_air(sys, f, m, dt, v.x, v.y, 4.0, "cruise", None, 1.6)
            return

    if m.mode == "sink":
        stand, _ = _stand_y(sys, m, f.pos.x)
        if f.pos.y >= stand - 3.0 or now > m.mode_until:
            m.mode, m.mode_until = "pick", now + rng.uniform(1.0, 3.0)
            f.pos.y = stand
            if terrain.solid(f.pos.x, f.pos.y):
                motion.unstick(terrain, f, terrain.water_top + m.half_h + 1.0)
        else:
            _shrimp_air(sys, f, m, dt, f.vel.x * 0.7, min(42.0, (stand - f.pos.y) * 3.0 + 8.0),
                        4.0, "cruise", 1.0 if f.facing >= 0 else -1.0, 0.8)
        return

    if sys.siphon_away(f) is not None:
        away = sys.siphon_away(f)
        m.direction = 1.0 if away.x >= 0 else -1.0
        _shrimp_walk(sys, f, m, dt, m.cruise * 3.0, "flee")
        return

    if now < m.hide_until:
        m.depth_target = 0.12
        hurry = m.hide_until - now > 7.0       # walk on for a while, then freeze
        _shrimp_walk(sys, f, m, dt, m.cruise * 1.8 if hurry else 0.0,
                     "cruise" if hurry else "rest")
        return

    food = None
    if sys.food_settled:
        reachable = [
            x for x in sys.food_settled
            if senses.SAND_X[0] <= x.pos.x <= senses.SAND_X[1]
            and abs(x.pos.y - sys.columns.y(x.pos.x)) < 14.0
        ]
        # Scavengers: a full shrimp still picks at a leftover right next to it.
        if f.hunger <= 0.05:
            reachable = [x for x in reachable if abs(x.pos.x - f.pos.x) < 90.0]
        food = sys.seek_food(f, m, reachable, scavenger=True)
    if food is not None:
        _shrimp_feed(sys, f, m, dt, food)
        return

    if now >= m.space_at:                   # look around now and then: do not queue up
        m.space_at = now + rng.uniform(0.6, 1.4)
        away = _shrimp_neighbour(sys, f, m)
        if away is not None:
            m.mode, m.mode_until, m.direction = "walk", now + rng.uniform(1.5, 3.0), away
    if now >= m.mode_until:
        roll = rng.random()
        if roll < 0.07:
            _shrimp_swim_to(sys, m, f.pos.x + rng.uniform(-200.0, 200.0), now)
            return
        if m.mode == "walk" or roll < 0.3:
            m.mode, m.mode_until = "pick", now + rng.uniform(1.5, 7.0)
        else:
            m.mode, m.mode_until = "walk", now + rng.uniform(1.0, 6.0)
            if rng.random() < 0.45:
                m.direction = -m.direction
            m.depth_target = motion.clamp(m.depth_target + rng.uniform(-0.15, 0.15), 0.15, 0.93)
    if m.mode == "walk":
        _shrimp_walk(sys, f, m, dt, m.cruise, "forage")
    else:
        if now >= m.act_at:                 # pick at the biofilm
            f.mouth_open = 0.6
            m.act_at = now + rng.uniform(0.25, 0.9)
        shuffle = m.cruise * 0.35 if math.sin(now * 2.1 + f.id * 4.0) > 0.85 else 0.0
        _shrimp_walk(sys, f, m, dt, shuffle, "forage")


def _shrimp_feed(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float, food: Food) -> None:
    terrain = sys.world.terrain
    dx = food.pos.x - f.pos.x
    dy = food.pos.y - f.pos.y
    half = m.length * 0.5
    if abs(dx) > 90.0 or abs(dy) > 40.0:
        _shrimp_swim_to(sys, m, food.pos.x - math.copysign(half, dx), sys.now)
        return
    side = 1.0 if dx >= 0 else -1.0
    m.direction = side
    mx, my = sys.mouth(f)
    gap = (food.pos.x - mx) * side
    if gap > 3.0:
        _shrimp_walk(sys, f, m, dt, m.cruise * 2.2, "feed")
    elif gap < -4.0:                       # walked past it: back up
        m.direction = -side
        _shrimp_walk(sys, f, m, dt, m.cruise, "feed")
        f.facing = side
    else:
        _shrimp_walk(sys, f, m, dt, 0.0, "feed")
        f.facing = side
        f.pitch = motion.clamp(math.asin(motion.clamp((food.pos.y - f.pos.y) / half, -0.9, 0.9)),
                               -0.5, 0.5)
    if sys.try_bite(f, m, food):
        m.mode, m.mode_until = "pick", sys.now + 1.5
