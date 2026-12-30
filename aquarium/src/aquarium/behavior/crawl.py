"""Surface crawlers: zebra nerite snail, red devil crab (amphibious) and dart frog (land).

None of them swims. They stand on a surface profile (sand and rocks, the land and its
underwater slope, the driftwood, the front glass) and walk, hop or glide along it, so they
never float and the land animals never enter the water (except the crab, by design).

States written to ``Fish.state`` (for ``creatures``):
  snail  graze (moving or rasping), rest (retracted / still)
  crab   cruise (walking), forage (picking at the ground), rest (hiding), flee, feed
  frog   rest (sitting), forage (crouching before a hop), cruise (in the air), feed (tongue flick)
``Fish.pitch`` follows the surface angle (snail: any angle up to +-90 degrees on rocks and glass).
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import pygame

from ..core import config as C
from ..core.terrain import Terrain
from ..core.world import Fish
from . import motion, senses
from .mind import Mind

if TYPE_CHECKING:
    from .brain import BehaviorSystem

V = pygame.Vector2

K = 0.9                       # how deep the body centre sits into its own half height
HALF_PI = math.pi / 2.0
FROG_X = (24.0, 370.0)        # hop range: left of the waterfall ledge
CRAB_LAND_X = (20.0, 436.0)   # land above the water
CRAB_SAND_X = (460.0, 725.0)  # where it forages after walking down the slope (not the diver)


class Geometry:
    """Surface profiles (rebuilt when the layout changes)."""

    def __init__(self, terrain: Terrain) -> None:
        width = C.WIDTH
        self.land = [terrain.land_y(x) for x in range(width)]
        self.floor = [terrain.floor_y(x) for x in range(width)]
        wt = terrain.water_top
        under = [x for x in range(width) if wt + 24.0 < self.land[x] < self.floor[x] - 8.0]
        # the underwater slope of the land: from the water line down to the sand
        self.slope_x = (float(min(under)), float(max(under))) if under else (460.0, 680.0)
        self.shore_x = self.slope_x[0]
        self.wood = list(terrain.driftwood)
        self.seg_len = [math.dist(a, b) for a, b, _ in self.wood]
        self.wood_len = sum(self.seg_len)
        lo = 0.0
        while lo < self.wood_len and self.wood_at(lo, 0.0)[1] < wt + 14.0:
            lo += 4.0
        self.wood_lo = lo
        self.wood_hi = max(lo, self.wood_len - 6.0)

    def land_surface(self, x: float) -> float:
        i = int(x)
        return float(self.land[0 if i < 0 else (len(self.land) - 1 if i >= len(self.land) else i)])

    def crab_surface(self, x: float) -> float:
        """Land (above and under water) down to the sand, then the sand beyond."""
        i = int(x)
        i = 0 if i < 0 else (len(self.land) - 1 if i >= len(self.land) else i)
        return float(self.land[i]) if x <= self.slope_x[1] else float(self.floor[i])

    def near_sand(self, x: float) -> float:
        """The floor a little nearer to the viewer (saltwater snails pass in front of the corals)."""
        return self.floor_surface(x) + SAND_NEAR

    def floor_surface(self, x: float) -> float:
        i = int(x)
        return float(self.floor[0 if i < 0 else (len(self.floor) - 1 if i >= len(self.floor) else i)])

    def wood_at(self, u: float, lift: float) -> tuple[float, float, float]:
        """(x, y, slope dy/dx) of the top of the branch at arc length ``u``, ``lift`` px above it."""
        for (a, b, r), ln in zip(self.wood, self.seg_len):
            if u <= ln or (a, b, r) == self.wood[-1]:
                t = min(1.0, max(0.0, u / max(ln, 1e-6)))
                tx, ty = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
                if tx < 0.0:
                    tx, ty = -tx, -ty
                nx, ny = ty, -tx                       # up-pointing normal
                cx, cy = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                return cx + nx * (r + lift), cy + ny * (r + lift), ty / max(tx, 1e-3)
            u -= ln
        return 0.0, 0.0, 0.0


# ------------------------------------------------------------------ helpers
def stand_y(surf, x: float, half_h: float) -> tuple[float, float]:
    """(centre y of a body standing on ``surf`` at x, surface slope dy/dx)."""
    s = motion.clamp((surf(x + 6.0) - surf(x - 6.0)) / 12.0, -3.0, 3.0)
    return surf(x) - half_h * K * math.sqrt(1.0 + s * s), s


def beat_scale(f: Fish, m: Mind, base: float) -> float:
    """Animation scale that gives ``base`` cycles per second whatever the walking speed."""
    return base / (1.5 + 7.0 * f.vel.length() / max(m.burst, 1.0))


def walk(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float, speed: float, surf,
         lo: float, hi: float, state: str, *, face: float | None = None,
         base_beat: float = 0.6) -> None:
    """Step along ``surf`` in ``m.direction``; climbs walls and steps down edges."""
    x, cy = f.pos.x, f.pos.y
    d = m.direction
    sy, s0 = stand_y(surf, x, m.half_h)
    # under water animals never stand above the waterline of their own tank (steep spikes lift the body)
    cap = sys.world.terrain.water_top + m.half_h + 8.0 if f.species.habitat == "water" else -1e9
    sy = max(sy, cap)
    climbing = 0
    nx, y = x, cy
    if speed > 0.0:
        nx = x + d * speed * dt / math.sqrt(1.0 + s0 * s0)
        if nx < lo or nx > hi:
            m.direction = -d
            nx = x
        ty = max(stand_y(surf, nx, m.half_h)[0], cap)
        if ty < cy - 4.0:                      # a wall ahead: climb it before going on
            nx, y, climbing = x, cy - speed * dt, -1
        elif ty > cy + 4.0:                    # a ledge: walk off it, then slide down the wall
            if abs(sy - cy) >= 4.0:
                nx = x
            y, climbing = cy + speed * dt, 1
        else:
            y = cy + (ty - cy) * min(1.0, dt * 10.0)
    else:
        y = cy + (sy - cy) * min(1.0, dt * 10.0)
    if climbing < 0 and cap > -1e8:              # on a wall: sit in front of it, never inside the stone
        terrain = sys.world.terrain
        for _ in range(6):
            if not terrain.solid(nx, y):
                break
            nx -= d * 1.5                      # the wall is ahead, in the walking direction
    f.vel.update((nx - x) / dt, (y - cy) / dt)
    f.pos.update(nx, y)
    f.state = state
    if face is None:
        face = m.direction if speed > 0.05 else (1.0 if f.facing >= 0 else -1.0)
    if climbing:
        pitch = climbing * HALF_PI
    else:
        pitch = math.atan(stand_y(surf, nx, m.half_h)[1] * face)
    motion.animate(f, dt, m.burst, beat_scale(f, m, base_beat if speed > 0.05 else 0.15),
                   face, pitch, HALF_PI)


def _snap_depth(sys: "BehaviorSystem", f: Fish, m: Mind, depth: float) -> None:
    """Put a freshly placed animal at its depth (unless that would swap sides of the wreck)."""
    m.depth_target = depth
    if not (m.half_h and sys.has_wreck and over_wreck_box(sys.world.terrain.wreck_box, f, m)):
        f.depth = depth


def over_wreck_box(box: tuple[int, int, int, int], f: Fish, m: Mind) -> bool:
    x0, y0, x1, y1 = box
    return (f.pos.x + m.length * 0.5 > x0 and f.pos.x - m.length * 0.5 < x1
            and f.pos.y + m.half_h > y0 and f.pos.y - m.half_h < y1)


# ===================================================================== snail
SNAIL_WEIGHTS = {"glass": 0.45, "floor": 0.25, "slope": 0.18, "wood": 0.12}
SNAIL_DEPTH = {"glass": 1.0, "floor": 0.88, "slope": 0.7, "wood": 0.6}
# Saltwater snails keep to surfaces seen edge-on, where a side view looks right: sand, stones and the end panes.
SIDE_X = 6.0                  # px, inner face of an end pane
SAND_NEAR = 7.0               # px nearer to the viewer than the back edge of the sand


def _snail_speed(m: Mind) -> float:
    return max(m.cruise * 4.0, 3.0)


def _glass_limits(sys: "BehaviorSystem", m: Mind, x: float) -> tuple[float, float]:
    return sys.world.terrain.water_top + m.half_h + 6.0, sys.geo.floor_surface(x) - m.half_h * K


def glass_point(sys: "BehaviorSystem", f: Fish, m: Mind, near: float = 0.0) -> V:
    """A spot on the front glass, preferring green glass and places not too far away."""
    rng = sys.rng
    algae = sys.world.water.glass_algae
    cell = C.ALGAE_CELL
    best, best_score = V(f.pos), -1e9
    for _ in range(6):
        if near > 0.0:
            x = motion.clamp(f.pos.x + rng.uniform(-near, near), 30.0, C.WIDTH - 30.0)
        else:
            x = motion.clamp(f.pos.x + rng.uniform(-420.0, 420.0), 30.0, C.WIDTH - 30.0)
        y_lo, y_hi = _glass_limits(sys, m, x)
        if y_hi <= y_lo:
            continue
        y = rng.uniform(y_lo, y_hi)
        green = 0.0
        if algae.size:
            row = min(algae.shape[0] - 1, int(y) // cell)
            col = min(algae.shape[1] - 1, int(x) // cell)
            green = float(algae[row, col])
        score = green - math.hypot(x - f.pos.x, y - f.pos.y) / 1500.0 + rng.random() * 0.2
        if score > best_score:
            best, best_score = V(x, y), score
    return best


def _choose_destination(sys: "BehaviorSystem", f: Fish, m: Mind) -> None:
    """Pick the next surface and walk to it over the glass."""
    rng, geo, now = sys.rng, sys.geo, sys.now
    kinds = [k for k in SNAIL_WEIGHTS if k != m.mode or k == "glass"]
    kind = rng.choices(kinds, [SNAIL_WEIGHTS[k] for k in kinds])[0]
    m.kind = kind
    if kind == "floor":
        x = motion.clamp(f.pos.x + rng.uniform(-450.0, 450.0), *senses.SAND_X)
        m.target = V(x, geo.floor_surface(x) - m.half_h * K)
    elif kind == "slope":
        x = rng.uniform(geo.slope_x[0] + 10.0, geo.slope_x[1] - 10.0)
        m.target = V(x, stand_y(geo.land_surface, x, m.half_h)[0])
    elif kind == "wood":
        m.u = rng.uniform(geo.wood_lo, geo.wood_hi)
        wx, wy, _ = geo.wood_at(m.u, m.half_h * 0.7)
        m.target = V(wx, wy)
    else:
        m.target = glass_point(sys, f, m)
        m.mode_until = now + rng.uniform(60.0, 200.0)
    m.mode = "glass"
    m.depth_target = SNAIL_DEPTH["glass"]


def _snail_init(sys: "BehaviorSystem", f: Fish, m: Mind) -> None:
    terrain, geo, rng, now = sys.world.terrain, sys.geo, sys.rng, sys.now
    x = motion.clamp(f.pos.x, *senses.SAND_X)
    ground = geo.floor_surface(x) - m.half_h * K
    m.direction = 1.0 if rng.random() < 0.5 else -1.0
    if not sys.marine and terrain.water_top + 12.0 < f.pos.y < ground - 10.0:     # saved on the glass
        f.pos.x = x
        m.mode = m.kind = "glass"
        m.target = glass_point(sys, f, m, near=150.0)
        m.mode_until = now + rng.uniform(30.0, 120.0)
    else:
        f.pos.update(x, ground)
        m.mode = "floor"
        m.mode_until = now + rng.uniform(20.0, 90.0)
    f.vel.update(0.0, 0.0)
    _snap_depth(sys, f, m, SNAIL_DEPTH[m.mode])


def _reef_snail(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float, speed: float) -> None:
    """Saltwater: along the sand and over the stones; at an end pane it may climb the glass and come back."""
    rng, geo = sys.rng, sys.geo
    bend = m.length * 0.55                 # radius of the way round the corner
    wall = SIDE_X + m.half_h * K
    lo, hi = wall + bend, C.WIDTH - wall - bend
    m.depth_target = SNAIL_DEPTH["floor"]
    if m.mode != "side":
        ahead = f.pos.x + m.direction * speed * dt
        if lo < ahead < hi:
            walk(sys, f, m, dt, speed, geo.near_sand, lo, hi, "graze")
            return
        if rng.random() < 0.4:             # turns back
            m.direction = 1.0 if f.pos.x < C.WIDTH * 0.5 else -1.0
            f.pos.x = motion.clamp(f.pos.x, lo + 0.5, hi - 0.5)
            return
        m.mode, m.u, m.wander = "side", 0.0, rng.uniform(90.0, 380.0)
        m.kind = "up"
    inward = 1.0 if f.pos.x < C.WIDTH * 0.5 else -1.0
    m.u += speed * dt if m.kind == "up" else -speed * dt
    if m.u >= m.wander:                    # rasps a while, then down again
        m.kind, m.act_at, m.pause_state = "down", sys.now + rng.uniform(10.0, 60.0), "graze"
    arc = bend * HALF_PI
    turn = motion.clamp(m.u / arc, 0.0, 1.0) * HALF_PI
    corner = lo if inward > 0 else hi
    ground = stand_y(geo.near_sand, corner, m.half_h)[0]
    x = corner - inward * bend * math.sin(turn)
    y = ground - bend * (1.0 - math.cos(turn)) - max(0.0, m.u - arc)
    f.vel.update((x - f.pos.x) / dt, (y - f.pos.y) / dt)
    f.pos.update(x, y)
    f.state = "graze"
    up = m.kind == "up"
    motion.animate(f, dt, m.burst, beat_scale(f, m, 0.5), -inward if up else inward, -turn if up else turn, HALF_PI)
    if m.u <= 0.0:
        m.mode, m.direction = "floor", inward
        f.pos.x += inward


def snail(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    rng, geo, now = sys.rng, sys.geo, sys.now
    if not m.mode:
        _snail_init(sys, f, m)
    still = now < m.hide_until or now < m.act_at
    if still:                              # retracted after a fright, or a pause to rasp
        f.vel.update(0.0, 0.0)
        f.state = "rest" if now < m.hide_until else m.pause_state
        if f.state == "graze" and rng.random() < dt * 1.5:
            f.mouth_open = 0.5
        motion.animate(f, dt, m.burst, beat_scale(f, m, 0.15 if f.state == "graze" else 0.0),
                       None, f.pitch, HALF_PI)
        return
    speed = _snail_speed(m) * (0.8 + 0.4 * (1.0 - senses.activity(sys.world.light)))
    if rng.random() < dt / 30.0:           # pauses now and then
        m.act_at = now + rng.uniform(5.0, 25.0)
        m.pause_state = "graze" if rng.random() < 0.7 else "rest"
    if sys.marine:
        _reef_snail(sys, f, m, dt, speed)
        return

    if m.mode == "glass":
        off = m.target - f.pos
        dist = off.length()
        if dist < 2.5:
            if m.kind == "glass":
                if now > m.mode_until:
                    _choose_destination(sys, f, m)
                else:                      # graze here a while, then a nearby patch
                    m.target = glass_point(sys, f, m, near=140.0)
                    m.act_at = now + rng.uniform(4.0, 20.0)
                    m.pause_state = "graze"
            else:                          # step onto the chosen surface
                m.mode = m.kind
                m.mode_until = now + rng.uniform(40.0, 150.0)
                m.direction = 1.0 if rng.random() < 0.5 else -1.0
                m.depth_target = SNAIL_DEPTH[m.mode]
            return
        step = off * (min(speed * dt, dist) / dist)
        nx, ny = f.pos.x + step.x, f.pos.y + step.y
        y_lo, y_hi = _glass_limits(sys, m, nx)
        if ny > y_hi:                      # stay off the sand; rise gently over rocks
            ny = max(y_hi, f.pos.y - 3.0 * speed * dt) if f.pos.y > y_hi else f.pos.y
        ny = max(ny, y_lo)
        f.vel.update((nx - f.pos.x) / dt, (ny - f.pos.y) / dt)
        f.pos.update(nx, ny)
        f.state = "graze"
        face = (1.0 if f.vel.x >= 0 else -1.0) if abs(f.vel.x) > 0.2 * speed else None
        pitch = math.atan2(f.vel.y, abs(f.vel.x) + 1e-6)
        motion.animate(f, dt, m.burst, beat_scale(f, m, 0.5), face, pitch, HALF_PI)
        return

    if now > m.mode_until:
        _choose_destination(sys, f, m)
        return
    m.depth_target = SNAIL_DEPTH[m.mode]
    if m.mode == "floor":
        walk(sys, f, m, dt, speed, geo.floor_surface, senses.SAND_X[0], senses.SAND_X[1], "graze")
    elif m.mode == "slope":
        walk(sys, f, m, dt, speed, geo.land_surface, geo.slope_x[0] + 6.0, geo.slope_x[1] - 6.0,
             "graze")
    else:                                  # wood
        step = m.direction * speed * dt
        u = m.u + step
        if u < geo.wood_lo or u > geo.wood_hi:
            m.direction = -m.direction
            u = m.u
        m.u = u
        wx, wy, s = geo.wood_at(u, m.half_h * 0.7)
        y = f.pos.y + (wy - f.pos.y) * min(1.0, dt * 8.0)
        f.vel.update((wx - f.pos.x) / dt, (y - f.pos.y) / dt)
        f.pos.update(wx, y)
        f.state = "graze"
        motion.animate(f, dt, m.burst, beat_scale(f, m, 0.5), m.direction,
                       math.atan(s * m.direction), HALF_PI)


# ====================================================================== crab
def _crab_init(sys: "BehaviorSystem", f: Fish, m: Mind) -> None:
    geo, rng, now = sys.geo, sys.rng, sys.now
    x = f.pos.x
    if not (CRAB_LAND_X[0] <= x <= geo.slope_x[1]):
        x = rng.uniform(*CRAB_LAND_X)
    f.pos.update(x, stand_y(geo.crab_surface, x, m.half_h)[0])
    f.vel.update(0.0, 0.0)
    m.direction = 1.0 if rng.random() < 0.5 else -1.0
    m.mode, m.mode_until = "hide", now + rng.uniform(4.0, 40.0)
    _snap_depth(sys, f, m, rng.uniform(0.62, 0.9))


def _crab_decide(sys: "BehaviorSystem", f: Fish, m: Mind) -> None:
    """Choose what to do next (called when the current activity is over)."""
    rng, geo, now = sys.rng, sys.geo, sys.now
    night = senses.activity(sys.world.light) < 0.4
    if f.pos.x > CRAB_LAND_X[1] + 4.0:                    # in the water: always back to the land
        m.mode, m.target = "return", V(rng.uniform(300.0, CRAB_LAND_X[1]), 0.0)
        m.mode_until = now + 400.0
        return
    roll = rng.random()
    trip = 0.05 + 0.25 * max(0.0, f.hunger - 0.3) + (0.05 if night else 0.0)
    if roll < trip:                                       # down the slope to the sand
        m.mode = "trip"
        m.target = V(rng.uniform(*CRAB_SAND_X), 0.0)
        m.mode_until = now + 240.0
    elif roll < 0.45:                                     # wander on the land
        m.mode = "walk"
        m.target = V(motion.clamp(f.pos.x + rng.uniform(-140.0, 140.0), *CRAB_LAND_X), 0.0)
        m.mode_until = now + 40.0
    elif roll < 0.65:
        m.mode, m.mode_until = "pick", now + rng.uniform(3.0, 10.0)
    else:                                                 # hides, still, for a long while
        m.mode, m.mode_until = "hide", now + rng.uniform(30.0, 150.0) * (1.0 if night else 1.4)


def crab(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    rng, geo, now = sys.rng, sys.geo, sys.now
    surf = geo.crab_surface
    if not m.mode:
        _crab_init(sys, f, m)
    face = 1.0 if f.facing >= 0 else -1.0                 # crabs keep facing the same way
    lo, hi = CRAB_LAND_X[0], CRAB_SAND_X[1]

    if sys.fleeing(m):                                    # scuttles sideways, away from the tap
        m.direction = 1.0 if m.flee_dir.x >= 0 else -1.0
        walk(sys, f, m, dt, m.burst * 0.55, surf, lo, hi, "flee", face=face, base_beat=2.5)
        m.mode, m.mode_until = "hide", now + rng.uniform(10.0, 40.0)
        m.hide_until = max(m.hide_until, m.flee_until + rng.uniform(4.0, 14.0))
        return
    if now < m.hide_until:
        walk(sys, f, m, dt, 0.0, surf, lo, hi, "rest")
        return

    # food that settled near the shore
    food = None
    if sys.food_settled:
        near = [x for x in sys.food_settled
                if geo.slope_x[0] - 10.0 <= x.pos.x <= CRAB_SAND_X[1]
                and abs(x.pos.y - surf(x.pos.x)) < 16.0]
        food = sys.seek_food(f, m, near)
    if food is not None:
        _crab_feed(sys, f, m, dt, food)
        return

    if m.mode in ("hide", "pick", "dwell") and now >= m.mode_until:
        if m.mode == "dwell":                             # done at the sand: back to the land
            m.mode, m.target = "return", V(rng.uniform(300.0, CRAB_LAND_X[1]), 0.0)
            m.mode_until = now + 400.0
        else:
            _crab_decide(sys, f, m)
    if m.mode in ("walk", "trip", "return"):
        dx = m.target.x - f.pos.x
        stuck = now > m.mode_until
        if abs(dx) < 6.0 or stuck:
            if m.mode == "trip" and not stuck:
                m.mode, m.mode_until = "dwell", now + rng.uniform(15.0, 45.0)
                m.act_at = now
            else:
                m.mode, m.mode_until = "hide", now + rng.uniform(8.0, 50.0)
            walk(sys, f, m, dt, 0.0, surf, lo, hi, "rest")
            return
        m.direction = 1.0 if dx > 0 else -1.0
        quick = 2.2 if m.mode != "walk" else 1.6
        walk(sys, f, m, dt, m.cruise * quick, surf, lo, hi, "cruise", face=face)
        return
    if m.mode == "dwell":                                 # forages on the sand
        if now >= m.act_at:
            roll = rng.random()
            if roll < 0.5:
                m.act_at = now + rng.uniform(2.0, 6.0)
                m.target = V(f.pos.x, 0.0)
            else:
                m.act_at = now + rng.uniform(1.5, 4.0)
                m.direction = 1.0 if rng.random() < 0.5 else -1.0
                m.target = V(motion.clamp(f.pos.x + m.direction * rng.uniform(15.0, 50.0),
                                          *CRAB_SAND_X), 0.0)
        dx = m.target.x - f.pos.x
        if abs(dx) > 4.0:
            m.direction = 1.0 if dx > 0 else -1.0
            walk(sys, f, m, dt, m.cruise * 1.2, surf, lo, hi, "cruise", face=face)
        else:
            walk(sys, f, m, dt, 0.0, surf, lo, hi, "forage")
            if rng.random() < dt * 3.0:
                f.mouth_open = 0.6
        return
    if m.mode == "pick":
        walk(sys, f, m, dt, 0.0, surf, lo, hi, "forage")
        if rng.random() < dt * 3.0:
            f.mouth_open = 0.6
        return
    walk(sys, f, m, dt, 0.0, surf, lo, hi, "rest")        # hide


def _crab_feed(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float, food) -> None:
    """Walk to a flake on the shore and pick it up (the claws reach it, so no bite distance)."""
    surf = sys.geo.crab_surface
    lo, hi = CRAB_LAND_X[0], CRAB_SAND_X[1]
    half = m.length * 0.5
    side = 1.0 if food.pos.x >= f.pos.x else -1.0
    m.direction = side
    gap = (food.pos.x - (f.pos.x + side * half * 0.55)) * side
    if gap > 3.0:
        walk(sys, f, m, dt, m.cruise * 2.4, surf, lo, hi, "feed", face=side)
        return
    walk(sys, f, m, dt, 0.0, surf, lo, hi, "feed", face=side)
    f.facing = side
    if sys.now >= m.bite_at and not food.eaten:
        f.mouth_open = 1.0
        sys._swallow(f, m, food)
        m.mode, m.mode_until = "pick", sys.now + 1.5


# ====================================================================== frog
HOP_HEIGHT = 22.0


def _frog_ground(geo: Geometry, m: Mind, x: float) -> float:
    return stand_y(geo.land_surface, x, m.half_h)[0]


def _frog_init(sys: "BehaviorSystem", f: Fish, m: Mind) -> None:
    geo, rng, now = sys.geo, sys.rng, sys.now
    x = f.pos.x
    if not (FROG_X[0] <= x <= FROG_X[1]) or f.pos.y > sys.world.terrain.water_top - 10.0:
        x = rng.uniform(*FROG_X)
    f.pos.update(x, _frog_ground(geo, m, x))
    f.vel.update(0.0, 0.0)
    m.mode, m.mode_until = "sit", now + rng.uniform(1.0, 8.0)
    m.direction = 1.0 if rng.random() < 0.5 else -1.0
    _snap_depth(sys, f, m, rng.uniform(0.6, 0.9))


def _frog_start_hop(sys: "BehaviorSystem", f: Fish, m: Mind, dist: float, quick: bool) -> None:
    lo, hi = FROG_X
    x1 = f.pos.x + m.direction * dist
    if x1 < lo or x1 > hi:
        m.direction = -m.direction
        x1 = f.pos.x + m.direction * dist
    m.hop_from, m.hop_to = f.pos.x, motion.clamp(x1, lo, hi)
    m.hop_t = 0.0
    m.hop_len = (0.26 if quick else 0.34) + abs(m.hop_to - m.hop_from) / 260.0
    m.mode = "hop"


def frog(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    rng, geo, now = sys.rng, sys.geo, sys.now
    if not m.mode:
        _frog_init(sys, f, m)
    face = m.direction

    if m.mode == "hop":
        m.hop_t += dt
        t = min(1.0, m.hop_t / m.hop_len)
        x = m.hop_from + (m.hop_to - m.hop_from) * t
        dist = abs(m.hop_to - m.hop_from)
        y = _frog_ground(geo, m, x) - 4.0 * t * (1.0 - t) * min(HOP_HEIGHT, 8.0 + dist * 0.22)
        f.vel.update((x - f.pos.x) / dt, (y - f.pos.y) / dt)
        f.pos.update(x, y)
        f.state = "cruise"
        pitch = math.atan2(f.vel.y, abs(f.vel.x) + 1.0)
        motion.animate(f, dt, m.burst, beat_scale(f, m, 0.5), m.direction, pitch, 1.0)
        if t >= 1.0:
            f.vel.update(0.0, 0.0)
            f.pos.y = _frog_ground(geo, m, f.pos.x)
            m.hops_left -= 1
            if m.hops_left <= 0:
                m.u = 0.0
            if m.hops_left > 0:
                m.mode, m.mode_until = "crouch", now + rng.uniform(0.08, 0.3)
            else:
                m.mode, m.mode_until = "sit", now + rng.uniform(2.0, 14.0)
        return
    if m.mode == "crouch":                                # gathers itself before a hop
        if m.u:
            m.direction = m.u                             # running away from a tap
        f.state = "forage"
        f.vel.update(0.0, 0.0)
        motion.animate(f, dt, m.burst, 0.0, m.direction, 0.0, 1.0)
        if now >= m.mode_until:
            scared = sys.fleeing(m) or now < m.alarm_until
            dist = rng.uniform(60.0, 100.0) if scared else rng.uniform(26.0, 70.0)
            _frog_start_hop(sys, f, m, dist, quick=scared)
        return
    if m.mode == "flick":                                 # tongue flick at tiny prey (visual)
        f.state = "feed"
        f.mouth_open = 1.0
        motion.animate(f, dt, m.burst, 0.0, m.direction, 0.0, 1.0)
        if now >= m.mode_until:
            m.mode, m.mode_until = "sit", now + rng.uniform(3.0, 12.0)
        return

    # sitting still
    f.state = "rest"
    f.vel.update(0.0, 0.0)
    f.pos.y += (_frog_ground(geo, m, f.pos.x) - f.pos.y) * min(1.0, dt * 10.0)
    motion.animate(f, dt, m.burst, 0.12, m.direction, 0.0, 1.0)     # throat pulsing
    if now < m.mode_until or now < m.hide_until:
        return
    awake = senses.activity(sys.world.light) > 0.3
    if not awake:
        m.mode_until = now + rng.uniform(30.0, 90.0)
        return
    # reaction to mist: hops toward the wet spot
    stamp = sys.mist_at
    if stamp > m.mist_seen and now - stamp < 90.0:
        m.mist_seen = stamp
        if rng.random() < 0.65:
            dx = motion.clamp(sys.mist_x, *FROG_X) - f.pos.x
            if abs(dx) > 24.0:
                m.direction = 1.0 if dx > 0 else -1.0
                m.hops_left = max(1, min(5, int(abs(dx) / 55.0) + 1))
                m.mode, m.mode_until = "crouch", now
                return
    roll = rng.random()
    if roll < 0.38:
        if rng.random() < 0.35:
            m.direction = -m.direction
        m.hops_left = rng.randint(1, 3)
        m.mode, m.mode_until = "crouch", now
    elif roll < 0.62 and f.hunger > 0.08:
        m.direction = 1.0 if rng.random() < 0.5 else -1.0
        m.mode, m.mode_until = "flick", now + 0.4
        f.hunger = max(0.0, f.hunger - 0.07)
        f.gut += 0.03
    else:
        m.mode_until = now + rng.uniform(4.0, 25.0)


def frog_startle(sys: "BehaviorSystem", f: Fish, m: Mind, now: float) -> None:
    """Tapped glass: a quick series of long hops away from the tap."""
    if not m.mode:
        return
    m.u = 1.0 if m.flee_dir.x >= 0 else -1.0
    if m.mode == "hop":                                   # already in the air: more hops after landing
        m.hops_left = max(m.hops_left, sys.rng.randint(2, 4))
        return
    m.direction = m.u
    m.hops_left = sys.rng.randint(2, 4)
    m.mode, m.mode_until = "crouch", now + 0.05
