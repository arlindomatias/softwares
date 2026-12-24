"""Milestone 2 fish: betta (display and rest), ram cichlid (pair above the sand) and
golden pencilfish (loose surface group, nose-up picking).

States written to ``Fish.state`` (for ``creatures``): betta ``display`` (fins spread, while
flaring or chasing), ``rest`` (perched or asleep), ``cruise``; pencilfish ``forage`` while
picking nose-up at the surface (``pitch`` < 0, ``mouth_open`` pulses); ram ``forage`` while
picking at the sand (nose down), ``feed`` at a flake, ``cruise`` hovering.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import pygame

from . import bottom, motion, senses, swimmers
from ..core.world import Fish
from .mind import Mind

if TYPE_CHECKING:
    from .brain import BehaviorSystem

V = pygame.Vector2

LONG_FINNED = {"betta", "honey_gourami"}    # what a betta takes for a rival
RIVAL_RANGE = 300.0
CHASE_TIME = 1.3


def _find(sys: "BehaviorSystem", fish_id: int) -> tuple[Fish, Mind] | None:
    for o, om in zip(sys.fish, sys.minds):
        if o.id == fish_id:
            return o, om
    return None


def _scare(sys: "BehaviorSystem", rival: Fish, rm: Mind, away: V, now: float) -> None:
    """A mild shove: the rival swims off for a moment (no harm)."""
    rm.flee_at = now + sys.rng.uniform(0.0, 0.15)
    rm.flee_until = rm.flee_at + sys.rng.uniform(0.5, 0.9)
    rm.alarm_until = rm.flee_until + 1.0
    rm.flee_dir = senses.escape_direction(sys.world.terrain, rival.pos, away,
                                          min(170.0, rm.length * 4.0), sys.rng)


# ===================================================================== betta
def _rival(sys: "BehaviorSystem", f: Fish) -> tuple[Fish, Mind] | None:
    best, best_d = None, RIVAL_RANGE
    for o, om in zip(sys.fish, sys.minds):
        if o is f or o.species.id not in LONG_FINNED or abs(o.depth - f.depth) > 0.6:
            continue
        d = o.pos.distance_to(f.pos)
        if d < best_d:
            best, best_d = (o, om), d
    return best


def _perch_point(sys: "BehaviorSystem", f: Fish, m: Mind) -> V | None:
    """A resting place on the driftwood, inside the betta's depth band."""
    terrain = sys.world.terrain
    col = senses.column(terrain)
    lo, hi = f.species.depth_band
    return swimmers._inspect_point(sys, terrain.water_top + max(0.05, lo) * col + m.length * 0.3,
                                   terrain.water_top + hi * col)


def betta(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    if swimmers._common(sys, f, m, dt):
        m.mode = "" if m.mode in ("display", "chase") else m.mode
        return
    now, rng = sys.now, sys.rng
    if m.act_at == 0.0:
        m.act_at = now + rng.uniform(10.0, 40.0)
        m.perch_at = now + rng.uniform(20.0, 90.0)

    if m.mode in ("display", "chase"):
        found = _find(sys, m.partner)
        if found is None or now >= m.mode_until:
            if found is not None and m.mode == "display" and m.kind == "chase":
                m.mode, m.mode_until = "chase", now + CHASE_TIME
                _scare(sys, found[0], found[1], found[0].pos - f.pos, now)
                return
            m.mode, m.partner = "", -1
            m.act_at = now + rng.uniform(45.0, 110.0)
        else:
            rival = found[0]
            off = rival.pos - f.pos
            side = 1.0 if off.x >= 0 else -1.0
            if m.mode == "display":      # fins spread, small shivers, edging closer
                want = off.normalize() * 0.4 if off.length() > m.length * 3.0 else V()
                want.y += 0.25 * math.sin(now * 5.0 + f.id)
                sys.swim(f, m, dt, want, m.cruise * 0.7, "display", response=3.0, face=side,
                         pitch=0.0, beat=1.1)
            else:
                sys.swim(f, m, dt, off, m.burst * 0.5, "display", response=7.0, face=side,
                         beat=1.4)
            return

    if m.mode == "perch":
        if m.target is None or now >= m.mode_until:
            m.mode, m.target, m.u = "", None, 0.0
            m.perch_at = now + rng.uniform(40.0, 150.0)
        else:
            off = m.target - f.pos
            if m.u == 0.0 and off.length() < m.length * 0.5:       # arrived: stay a while
                m.u, m.mode_until = 1.0, now + rng.uniform(15.0, 45.0)
            if m.u == 0.0:
                sys.swim(f, m, dt, off, m.cruise * 0.6, "cruise", response=2.0, beat=0.7)
            else:                        # almost still, fins fanning
                drift = V(off.x * 0.04 + 0.2 * math.sin(now * 0.5 + f.id),
                          off.y * 0.04 + 0.15 * math.sin(now * 0.8 + f.id * 2.0))
                sys.swim(f, m, dt, drift, 2.0, "rest", current=0.0, beat=0.3, pitch=0.0)
            return
    elif (now >= m.perch_at and m.mode == "" and senses.activity(sys.world.light) > 0.3):
        point = _perch_point(sys, f, m)
        m.perch_at = now + rng.uniform(30.0, 100.0)
        if point is not None and rng.random() < 0.6:
            m.mode, m.target, m.u = "perch", point, 0.0
            m.mode_until = now + 90.0
            return

    if (m.mode == "" and now >= m.act_at and now >= m.alarm_until
            and senses.activity(sys.world.light) > 0.5):
        found = _rival(sys, f)
        if found is not None:
            best = found[0]
            m.mode, m.partner = "display", best.id
            m.mode_until = now + rng.uniform(3.0, 6.0)
            m.kind = "chase" if best.species.id != f.species.id and rng.random() < 0.7 else ""
            return
        m.act_at = now + rng.uniform(8.0, 20.0)
    swimmers.hover_move(sys, f, m, dt)


# ======================================================================== ram
DEFEND_RANGE = 150.0
DEFEND_TIME = 0.9


def _partner_x(sys: "BehaviorSystem", f: Fish) -> float | None:
    best, best_d = None, 1e9
    for o in sys.fish:
        if o is not f and o.species.id == f.species.id:
            d = abs(o.pos.x - f.pos.x)
            if d < best_d:
                best, best_d = o.pos.x, d
    return best


def _guard_x(sys: "BehaviorSystem", m: Mind) -> float | None:
    """x in front of the nest cave the pair claims (None if the tank has no nest)."""
    for c in sys.world.terrain.caves:
        if c.nest and c.habitat == "water":
            return c.mouths[0][0] + 60.0
    return None


def ram(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    """Ram cichlid: hovers a hand above the sand beside its mate, picks at the sand,
    chases bottom dwellers out of its spot."""
    now, rng = sys.now, sys.rng
    columns = sys.columns
    busy = sys.fleeing(m) or now < m.hide_until
    awake = senses.activity(sys.world.light) >= m.wake_level
    if not busy and awake:
        sand = [x for x in sys.food_settled if x.pos.y > columns.y(x.pos.x) - 16.0]
        food = sys.seek_food(f, m, sand) if sand else None
        if food is not None:
            bottom._cory_feed(sys, f, m, dt, food)
            return
    if swimmers._common(sys, f, m, dt):
        return
    if m.target is None:
        m.target = V(f.pos.x, 0.0)
        m.mode, m.mode_until = "hover", now + rng.uniform(1.0, 4.0)
        m.depth_target = rng.uniform(0.5, 0.9)
        m.perch_at = now + rng.uniform(10.0, 40.0)
    side = 1.0 if f.facing >= 0 else -1.0
    m.depth_target = 0.55 + 0.3 * math.sin(now * 0.03 + f.id * 1.9)

    if m.mode == "defend":               # dart at the intruder, then back to the spot
        found = _find(sys, m.partner)
        if found is None or now >= m.mode_until:
            m.mode, m.mode_until, m.partner = "hover", now + rng.uniform(1.0, 3.0), -1
            m.perch_at = now + rng.uniform(25.0, 60.0)
        else:
            tx = found[0].pos.x
            bottom._cory_move(sys, f, m, dt, tx, m.burst * 0.6, "cruise", lift=8.0,
                              response=10.0, beat=1.3)
            return
    elif now >= m.perch_at and now >= m.act_at:
        m.act_at = now + 0.5
        guard = _guard_x(sys, m)
        home = guard if guard is not None else m.target.x
        for o, om in zip(sys.fish, sys.minds):
            sp = o.species
            if (o is f or sp.id == f.species.id or not sp.bottom_dweller or sp.kind != "fish"
                    or abs(o.pos.x - home) > DEFEND_RANGE or abs(o.pos.y - f.pos.y) > 70.0):
                continue
            if rng.random() < f.species.territorial * 0.8:
                m.mode, m.partner = "defend", o.id
                m.mode_until = now + DEFEND_TIME
                om.flee_at = now + rng.uniform(0.0, 0.15)
                om.flee_until = om.flee_at + rng.uniform(0.4, 0.8)
                om.flee_dir = V(1.0 if o.pos.x >= f.pos.x else -1.0, 0.0)
                om.alarm_until = om.flee_until + 1.5
                return
            m.perch_at = now + rng.uniform(5.0, 15.0)
            break

    if now >= m.mode_until:
        roll = rng.random()
        mate = _partner_x(sys, f)
        guard = _guard_x(sys, m)
        if roll < 0.40 and m.mode != "pick":
            m.mode, m.mode_until = "pick", now + rng.uniform(3.0, 8.0)
        elif roll < 0.85:
            m.mode, m.mode_until = "move", now + rng.uniform(2.0, 6.0)
            if guard is not None and rng.random() < 0.55:    # patrols in front of its nest
                m.target = V(guard + rng.uniform(-90.0, 160.0), 0.0)
            elif mate is not None and rng.random() < 0.8:      # stays with its mate
                m.target = V(mate + rng.choice((-1.0, 1.0)) * rng.uniform(2.0, 4.0) * m.length, 0.0)
            else:
                m.target = V(f.pos.x + rng.uniform(-260.0, 260.0), 0.0)
            m.target.x = motion.clamp(m.target.x, *senses.SAND_X)
        else:
            m.mode, m.mode_until = "hover", now + rng.uniform(3.0, 9.0)
    if m.mode == "pick":
        if rng.random() < dt * 4.0:
            f.mouth_open = 0.7
        bottom._cory_move(sys, f, m, dt, f.pos.x, 0.0, "forage", lift=3.0,
                          pitch=0.55 + 0.1 * math.sin(now * 7.0 + f.id), face=side, beat=0.5)
    elif m.mode == "move":
        if abs(m.target.x - f.pos.x) < 12.0:
            m.mode_until = min(m.mode_until, now)
        bottom._cory_move(sys, f, m, dt, m.target.x, m.cruise * 1.1, "cruise", lift=12.0,
                          pitch=0.0, beat=0.8)
    else:
        guard = _guard_x(sys, m)
        hx = f.pos.x
        if guard is not None and abs(f.pos.x - guard) > 40.0:     # hovers at the mouth of its nest
            hx = guard
        bottom._cory_move(sys, f, m, dt, hx, m.cruise * 0.9 if hx != f.pos.x else 0.0, "cruise",
                          lift=11.0 + 3.0 * math.sin(now * 0.7 + f.id), pitch=0.0, face=side,
                          beat=0.4)


# ================================================================== pencilfish
def pencil(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    """Loose group just under the surface; now and then one tilts nose-up to pick at it."""
    if swimmers._common(sys, f, m, dt):
        m.mode = ""
        return
    now, rng = sys.now, sys.rng
    terrain = sys.world.terrain
    if m.act_at == 0.0:
        m.act_at = now + rng.uniform(3.0, 20.0)
    if m.mode == "pick":
        if now >= m.mode_until or now < m.alarm_until:
            m.mode, m.act_at = "", now + rng.uniform(8.0, 25.0)
        else:
            side = m.direction
            want = V(side * 0.3, motion.clamp((terrain.water_top + m.half_h + 10.0 - f.pos.y) / 25.0,
                                              -1.0, 1.0))
            if math.sin(now * 9.0 + f.id) > 0.5:
                f.mouth_open = 0.6
            sys.swim(f, m, dt, want, m.cruise * 0.4, "forage", response=3.0, face=side,
                     pitch=-0.6, pitch_limit=0.7, beat=0.6)
            return
    elif (now >= m.act_at and now >= m.alarm_until and f.pos.y < terrain.water_top + 110.0
          and senses.activity(sys.world.light) > 0.4):
        m.mode, m.mode_until = "pick", now + rng.uniform(1.5, 3.5)
        m.direction = 1.0 if f.facing >= 0 else -1.0
        return
    swimmers.school_move(sys, f, m, dt)
