"""Free swimmers: schooling burst-and-glide fish and the hovering gourami."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import pygame

from ..core import config as C
from ..core.world import Fish, Food
from . import motion, senses
from .mind import Mind

if TYPE_CHECKING:
    from .brain import BehaviorSystem

V = pygame.Vector2

EXPLORERS = 2               # fish of one school away at the wreck at most


# ------------------------------------------------------------- shared drives
def _flee(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    desired = m.flee_dir.copy()
    # Scared schoolfish bunch up while they run.
    if m.tune.style == "burst_glide":
        row = sys.flock.rows.get(f.id)
        if row and row[7]:
            pull = V(row[5] - f.pos.x, row[6] - f.pos.y)
            if pull.length_squared() > 1.0:
                desired += pull.normalize() * 0.45
    sys.swim(f, m, dt, desired, m.burst * 0.9, "flee", response=22.0, current=0.0, beat=1.25)


def _hide(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    """Sit at the back and low, near where it is, until the fright wears off."""
    if m.hide_spot is None:
        terrain = sys.world.terrain
        col, top = senses.column(terrain), terrain.water_top
        hi = min(0.85, f.species.depth_band[1] + 0.25)
        x = motion.clamp(f.pos.x + sys.rng.uniform(-180.0, 180.0), 60.0, C.WIDTH - 60.0)
        m.hide_spot = senses.water_point(terrain, sys.rng, x - 50.0, x + 50.0,
                                         top + (hi - 0.2) * col, top + hi * col)
    m.depth_target = 0.12
    dist = f.pos.distance_to(m.hide_spot)
    speed = min(m.cruise * 1.5, dist * 1.2 + 3.0)
    sys.swim(f, m, dt, m.hide_spot - f.pos, speed, "rest" if dist < m.length else "cruise",
             response=4.0, current=0.1 if dist > m.length else 0.0,
             beat=0.5 if dist < m.length else 1.0)


def _rest(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    """Night: hold position low in the water, close to the rest of the species."""
    if m.rest_spot is None or sys.now > m.rest_until:
        anchor = sys.anchors.get(f.species.id)
        terrain = sys.world.terrain
        col, top = senses.column(terrain), terrain.water_top
        lo, hi = m.tune.rest_band
        if anchor is None:
            anchor = senses.water_point(terrain, sys.rng, 120.0, C.WIDTH - 120.0,
                                        top + lo * col, top + hi * col, 30.0)
            sys.anchors[f.species.id] = anchor
        rng = sys.rng
        m.rest_spot = senses.water_point(
            terrain, rng, anchor.x - 110.0, anchor.x + 110.0,
            max(top + lo * col, anchor.y - 45.0), min(top + hi * col, anchor.y + 45.0), 18.0)
        m.rest_until = sys.now + rng.uniform(40.0, 120.0)
    m.depth_target = m.tune.rest_depth
    offset = m.rest_spot - f.pos
    dist = offset.length()
    if dist > m.length * 0.6:
        speed = min(m.cruise * m.tune.night_speed + 6.0, dist * 0.8 + 3.0)
        sys.swim(f, m, dt, offset, speed, "rest", response=2.0, current=0.05, beat=0.5)
    else:
        bob = V(offset.x * 0.3 + f.facing * 0.5, offset.y * 0.3 + math.sin(sys.now * 0.7 + f.id))
        sys.swim(f, m, dt, bob, 2.0, "rest", response=1.5, current=0.0, beat=0.3, pitch=0.0)


def _asleep(sys: "BehaviorSystem", f: Fish, m: Mind) -> bool:
    return senses.activity(sys.world.light) < m.wake_level


def _feed(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float, food: Food) -> None:
    """Dart so that the mouth (not the body centre) reaches the flake."""
    half = m.length * 0.5
    dx = food.pos.x - f.pos.x
    side = 1.0 if dx >= 0.0 else -1.0
    if abs(dx) < half * 0.5:            # keep the current heading when nearly under it
        side = 1.0 if f.facing >= 0.0 else -1.0
    near = f.pos.distance_squared_to(food.pos) < (m.length * 2.0) ** 2
    pitch = None
    if near:
        rise = (food.pos.y - f.pos.y) / max(half, 1.0)
        pitch = motion.clamp(rise, -0.48, 0.48)
    ang = pitch if pitch is not None else 0.0
    goal = V(food.pos.x - side * math.cos(ang) * half, food.pos.y - math.sin(ang) * half)
    goal.y = max(goal.y, sys.world.terrain.water_top + sys.top_margin(m))
    offset = goal - f.pos
    dist = offset.length()
    excited = m.cruise * (2.0 + 1.4 * f.hunger)
    speed = min(excited, dist * 6.0 + 4.0)
    if sys.now < m.bite_at:              # snapped and missed: swing away, then come back
        offset = V(-side, 0.6 if food.pos.y < sys.world.terrain.water_top + 40 else 0.1)
        speed, near, pitch = m.cruise * 1.6, False, None
    m.depth_target = 0.5 + 0.3 * math.sin(f.id * 2.3)
    sys.swim(f, m, dt, offset, speed, "feed", response=9.0, current=0.15,
             avoid=not near, face=side if near else None, pitch=pitch, beat=1.15)
    sys.try_bite(f, m, food)


def _wait(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float, foods: list[Food]) -> None:
    """Hang below and beside the food, watching it, until there is room to dart in."""
    terrain = sys.world.terrain
    col, top = senses.column(terrain), terrain.water_top
    centre = sum(x.pos.x for x in foods) / len(foods)
    # A stable place of its own: an R2 sequence spreads the ids over the area.
    x = motion.clamp(centre + ((f.id * 0.7549) % 1.0 - 0.5) * 380.0, 30.0, C.WIDTH - 30.0)
    deepest = max(50.0, (f.species.depth_band[1] + 0.2) * col - 20.0)
    y = top + min(deepest, 40.0 + (f.id * 0.5698) % 1.0 * 140.0)
    sway = sys.now * 1.7 + f.id * 2.1
    offset = V(x + 14.0 * math.sin(sway) - f.pos.x, y + 7.0 * math.sin(sway * 1.6) - f.pos.y)
    dist = offset.length()
    face = None
    if dist < m.length * 1.5:
        face = 1.0 if centre >= f.pos.x else -1.0
    m.depth_target = 0.5 + 0.3 * math.sin(f.id * 2.3)
    sys.swim(f, m, dt, offset, min(m.cruise * 1.8, dist * 2.0 + 4.0), "feed", response=4.0,
             current=0.1, face=face, pitch=-0.15 if face else None, beat=0.8)


def _common(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float, hide=None, rest=None) -> bool:
    """Fear, hiding, feeding and sleep. True if one of them drove the fish.

    ``hide`` and ``rest`` replace the freshwater hiding and night-rest movements (reef fish)."""
    if sys.fleeing(m):
        _flee(sys, f, m, dt)
        return True
    if sys.now < m.hide_until:
        (hide or _hide)(sys, f, m, dt)
        return True
    awake = not _asleep(sys, f, m)
    if awake or f.hunger > 0.75:
        col = senses.column(sys.world.terrain)
        # Flakes that sank well below the species' band, and a few that drift past
        # unnoticed (unless starving), are left for the bottom dwellers.
        deepest = sys.world.terrain.water_top + (f.species.depth_band[1] + 0.2) * col
        foods = [x for x in sys.food_water
                 if x.pos.y < deepest and (x.seed % sys.bottom_share or f.hunger > 0.8)]
        if sys.food_settled:
            # Mid-water fish also pick at flakes resting on wood or rocks, not on the sand.
            limit = sys.world.terrain.water_top + 0.75 * col
            high = [x for x in sys.food_settled if x.pos.y < limit]
            if high:
                foods = foods + high
        if sys.seek_food(f, m, foods) is not None:       # noticed the food
            food = sys.rush.join(f, m, foods)
            if food is not None:
                _feed(sys, f, m, dt, food)
            else:
                _wait(sys, f, m, dt, foods)
            return True
    if not awake:
        (rest or _rest)(sys, f, m, dt)
        return True
    m.rest_spot = None
    return False


# --------------------------------------------------------------- exploration
def _wreck_point(sys: "BehaviorSystem", f: Fish, m: Mind) -> pygame.Vector2:
    """A spot among the wreck's masts and hull, or in the diver's bubble column."""
    terrain = sys.world.terrain
    if sys.rng.random() < 0.4:      # the diver's air-bubble column
        (bx, _), (_, top_y), _r = terrain.diver
        x = bx + sys.rng.uniform(-30.0, 30.0)
        y = sys.rng.uniform(terrain.water_top + 40.0, top_y - 25.0)
        if terrain.in_water(x, y):
            return V(x, y)
    x0, y0, x1, y1 = terrain.wreck_box
    lo, hi = f.species.depth_band
    col, top = senses.column(terrain), terrain.water_top
    y_lo = min(max(y0 + 20.0, top + lo * col), y1 - 120.0)
    y_hi = max(y_lo + 60.0, min(y1 - 30.0, top + (hi + 0.3) * col))
    return senses.water_point(terrain, sys.rng, x0 + m.length, x1 - m.length,
                              y_lo, y_hi, m.half_h + 6.0)


def _explore(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> bool:
    """Now and then a few fish leave the school to nose around the shipwreck."""
    now = sys.now
    rng = sys.rng
    if m.mode != "explore":
        if now < m.explore_at or now < m.alarm_until:
            return False
        busy = sum(om.mode == "explore" for o, om in zip(sys.fish, sys.minds)
                   if o.species.id == f.species.id)
        if busy >= EXPLORERS:
            m.explore_at = now + rng.uniform(5.0, 15.0)
            return False
        m.mode, m.mode_until = "explore", now + rng.uniform(14.0, 30.0)
        m.target = _wreck_point(sys, f, m)
        # Pick a side of the wreck; the depth can only change outside its box.
        m.depth_target = rng.uniform(0.2, 0.38) if rng.random() < 0.5 else rng.uniform(0.62, 0.85)
    if now >= m.mode_until or now < m.alarm_until:
        m.mode = ""
        m.explore_at = now + rng.uniform(20.0, 70.0)
        return False
    offset = m.target - f.pos
    dist = offset.length()
    if dist < m.length:
        m.target = _wreck_point(sys, f, m)
    row = sys.flock.rows.get(f.id)
    want = offset / max(dist, 1.0)
    if row:
        want += V(row[0], row[1]) * m.tune.sep
    want.y *= 0.7
    # slow, curious, in little spurts
    spurt = 0.5 + 0.7 * max(0.0, math.sin(now * 2.6 + f.id * 1.9))
    sys.swim(f, m, dt, want, m.cruise * spurt, "cruise", response=3.5,
             pitch_limit=0.3, beat=0.4 + 0.5 * spurt)
    return True


# ------------------------------------------------------------------- schools
def school(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    """Tetras and rasboras: burst-and-glide inside a loose school."""
    if _common(sys, f, m, dt):
        return
    if _explore(sys, f, m, dt):
        return
    school_move(sys, f, m, dt)


def school_move(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    """The cruising part of a school (no fear, feeding or sleep: see `_common`)."""
    t = m.tune
    rng = sys.rng
    alarm = sys.now < m.alarm_until
    px, py = f.pos.x, f.pos.y
    sid = f.species.id
    length = m.length

    sx, sy, hx, hy, n_al, cx, cy, n_co = sys.flock.rows.get(f.id, (0, 0, 0, 0, 0, 0, 0, 0))

    speed_now = f.vel.length()
    if speed_now > 3.0:
        heading = f.vel / speed_now
    else:
        heading = V(1.0 if f.facing >= 0 else -1.0, 0.0)
    want = heading * 0.7

    path = sys.paths.get(sid)
    far = 0.0
    if path is not None:
        tx = path.target.x + m.slot.x * (0.5 if alarm else 1.0) - px
        ty = path.target.y + m.slot.y * (0.5 if alarm else 1.0) - py
        dist = math.hypot(tx, ty)
        far = dist / length
        if dist > 1.0:
            w = t.school_seek * m.social * motion.clamp((far - 1.0) / 4.0, 0.05, 1.6)
            want.x += tx / dist * w
            want.y += ty / dist * w
    want.x += sx * t.sep * 1.8
    want.y += sy * t.sep * 1.8
    if n_al:
        want.x += hx * t.align * m.social
        want.y += hy * t.align * m.social
    if n_co:
        ox, oy = cx - px, cy - py
        dist = math.hypot(ox, oy)
        if dist > length:
            w = t.cohere * m.social * min(1.5, (dist - length) / (length * 3.0)) * (2.5 if alarm else 1.0)
            want.x += ox / dist * w
            want.y += oy / dist * w

    if sys.now >= m.slot_at:             # irregular, slowly shuffling formation
        m.slot_at = sys.now + rng.uniform(6.0, 18.0)
        sp = t.spacing * length
        m.slot = V(rng.gauss(0.0, 1.1) * sp, rng.gauss(0.0, 0.55) * sp)
        m.bias = rng.gauss(0.0, t.bias)
    m.wander = motion.clamp(
        m.wander * math.exp(-dt * 0.8) + rng.gauss(0.0, t.wander_rate * math.sqrt(dt)),
        -0.85, 0.85)
    want.rotate_rad_ip(m.wander * t.wander + m.bias)
    want.y *= 0.6                      # fish mostly swim level
    if m.shy > 0.05:                   # fry and sick animals keep low, among the plants
        low = sys.columns.y(px) - 40.0
        want.y += motion.clamp((low - py) / 90.0, -1.0, 1.0) * m.shy * 1.1

    act = senses.activity(sys.world.light)
    cruise = m.cruise * (t.night_speed + (1.0 - t.night_speed) * act)

    # Burst-and-glide: a few tail beats, then coast and slow down.
    m.pulse_left -= dt
    hurry = far > 6.0 or alarm
    if m.pulse_left <= 0.0:
        m.pulse_on = not m.pulse_on
        m.pulse_left = rng.uniform(*(t.pulse_on if m.pulse_on else t.pulse_off))
        if not m.pulse_on and hurry:
            m.pulse_left *= 0.4
        if m.pulse_on and rng.random() < 0.04:      # a little dart
            m.wander = rng.uniform(-0.85, 0.85)
    if not m.pulse_on and speed_now < cruise * 0.3:
        m.pulse_on = True
        m.pulse_left = rng.uniform(*t.pulse_on)
    m.depth_target = 0.5 + 0.34 * math.sin(sys.now * 0.05 + f.id * 1.7)
    state = "school" if n_co > 1 else "cruise"
    if m.pulse_on:
        gain = t.pulse_gain * (0.85 if hurry else 0.68)
        sys.swim(f, m, dt, want, cruise * gain, state, response=t.response, pitch_limit=0.28)
    else:
        aim = heading + (want - heading) * min(1.0, dt * 2.5)
        glide = max(cruise * 0.25, speed_now * math.exp(-dt * 1.4))
        sys.swim(f, m, dt, aim, glide, state, response=8.0, current=0.12, beat=0.25,
                 pitch_limit=0.28)


# ------------------------------------------------------------------- gourami
def _inspect_point(sys: "BehaviorSystem", y_lo: float, y_hi: float) -> pygame.Vector2 | None:
    """A spot just in front of the driftwood inside the gourami's depth band."""
    options = []
    for a, b, _radius in sys.world.terrain.driftwood:
        for k in (0.2, 0.5, 0.8):
            x, y = a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
            if y_lo <= y <= y_hi:
                options.append(V(x + 30.0, y - 10.0))
    return sys.rng.choice(options) if options else None


def hover(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    """Honey gourami: slow, near the surface, gentle turns, probing forward."""
    if _common(sys, f, m, dt):
        return
    hover_move(sys, f, m, dt)


def hover_move(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    """Slow wandering near the surface (no fear, feeding or sleep: see `_common`)."""
    terrain = sys.world.terrain
    rng = sys.rng
    now = sys.now
    if m.target is None or now >= m.mode_until:
        lo, hi = f.species.depth_band
        col = senses.column(terrain)
        y_lo = terrain.water_top + max(0.04, lo) * col + m.length * 0.3
        y_hi = terrain.water_top + hi * col
        target = _inspect_point(sys, y_lo, y_hi) if rng.random() < 0.35 else None
        if target is None:
            x = motion.clamp(f.pos.x + rng.uniform(-550.0, 550.0), 90.0, C.WIDTH - 90.0)
            target = senses.water_point(terrain, rng, x - 60.0, x + 60.0, y_lo, y_hi, 28.0)
        m.target = target
        m.mode_until = now + rng.uniform(8.0, 20.0)
    m.depth_target = 0.5 + 0.25 * math.sin(now * 0.03 + f.id * 2.0)
    offset = m.target - f.pos
    dist = offset.length()
    if now >= m.act_at + 0.6:
        m.act_at = now + rng.uniform(3.0, 8.0)
    probing = now >= m.act_at
    if dist > m.length * 0.8:
        speed = min(m.cruise * (0.5 + 0.4 * senses.activity(sys.world.light)), dist * 0.7)
        sys.swim(f, m, dt, offset, speed, "cruise", beat=0.8)
    elif probing:
        side = 1.0 if f.facing >= 0 else -1.0
        if f.mouth_open <= 0.0 and now < m.act_at + 0.1:
            f.mouth_open = 0.8
        sys.swim(f, m, dt, V(side, 0.35), m.cruise * 0.45, "cruise",
                 response=4.0, pitch=0.22, face=side, beat=0.7)
    else:
        drift = V(offset.x * 0.02 + 0.4 * math.sin(now * 0.6 + f.id),
                  offset.y * 0.02 + 0.3 * math.sin(now * 0.9 + f.id * 3))
        sys.swim(f, m, dt, drift, 3.0, "cruise", current=0.08, beat=0.45, pitch=0.0)
