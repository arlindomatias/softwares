"""Visits to the caves of the left rock (``terrain.CAVES``).

A visit is a plan that takes over an animal completely: it swims (walks) along waypoints to a
mouth, goes in along the cave path, stays (or passes through a tunnel), comes out and gives the
animal back to its normal style. While the animal is inside the cave's interior polygon
``Fish.shelter`` is the cave id, otherwise -1 (so ``creatures`` draws it behind the rock rims).

Visits are occasional: each species has an interval, a stay and the kinds of cave it likes;
startled animals dash to the nearest cave that fits; some sleep in a cave at night.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import pygame

from ..core.terrain import Cave
from ..core.world import Fish
from . import crawl, motion, senses
from .mind import Mind

if TYPE_CHECKING:
    from .brain import BehaviorSystem

V = pygame.Vector2

# species id -> periodic visit (kinds, mode, mean seconds between visits while awake, stay s),
#               night rest (kinds), startle (kinds, probability per tap)
USE: dict[str, dict] = {
    "neon_tetra": dict(per=(("tunnel",), "pass", 700.0, (0, 0)), startle=(("hole", "tunnel"), 0.20)),
    "harlequin_rasbora": dict(per=(("tunnel",), "pass", 700.0, (0, 0)), night=("grotto",),
                              startle=(("tunnel", "grotto"), 0.20)),
    "panda_cory": dict(night=("nest",), startle=(("nest",), 0.25)),
    "otocinclus": dict(per=(("hole", "crevice"), "stay", 400.0, (30, 80)),
                       startle=(("hole", "crevice"), 0.40)),
    "honey_gourami": dict(per=(("grotto",), "stay", 900.0, (40, 100)), night=("grotto",),
                          startle=(("grotto",), 0.30)),
    "betta": dict(per=(("grotto",), "stay", 900.0, (40, 100)), night=("grotto",),
                  startle=(("grotto",), 0.30)),
    "ramirezi": dict(per=(("nest",), "stay", 300.0, (8, 25)), night=("nest",),
                     startle=(("nest",), 0.40)),
    "pencilfish": dict(per=(("tunnel",), "pass", 700.0, (0, 0)), startle=(("hole", "tunnel"), 0.20)),
    "cherry_shrimp": dict(per=(("hole", "crevice"), "stay", 500.0, (20, 60)),
                          startle=(("hole", "crevice"), 0.30)),
    "amano_shrimp": dict(per=(("hole",), "stay", 600.0, (20, 60)), startle=(("hole",), 0.30)),
    "goldstripe_rasbora": dict(per=(("tunnel",), "pass", 700.0, (0, 0)), startle=(("tunnel",), 0.20)),
    "nerite_snail": dict(per=(("hole", "crevice"), "stay", 600.0, (30, 90)),
                         startle=(("hole", "crevice"), 0.50)),
    "red_devil_crab": dict(per=(("burrow", "crevice"), "stay", 600.0, (30, 120)),
                           startle=(("burrow", "crevice"), 0.60)),
    "dart_frog": dict(per=(("burrow",), "stay", 500.0, (15, 45)), night=("burrow",)),
    # saltwater: every marine cave is a "grotto" (see core/terrain.py)
    "ocellaris_clownfish": dict(startle=(("grotto",), 0.35)),
    "royal_gramma": dict(per=(("grotto",), "stay", 240.0, (20, 70)), night=("grotto",),
                         startle=(("grotto",), 0.85)),
    "firefish": dict(per=(("grotto",), "stay", 420.0, (10, 40)), night=("grotto",),
                     startle=(("grotto",), 0.95)),
    "banggai_cardinal": dict(per=(("grotto",), "stay", 600.0, (20, 60)), night=("grotto",),
                             startle=(("grotto",), 0.5)),
    "cleaner_shrimp": dict(),     # a reef crawler: it tail-flicks along the rock, never crosses open water
    "trochus_snail": dict(startle=(("grotto",), 0.15)),
}
REACH = {"trochus_snail": 250.0, "cleaner_shrimp": 450.0, "nerite_snail": 250.0, "dart_frog": 250.0, "cherry_shrimp": 450.0, "amano_shrimp": 450.0, "red_devil_crab": 400.0}
CAPACITY = {"grotto": 6, "tunnel": 2, "hole": 1, "crevice": 2, "nest": 5, "burrow": 1}
# places kept free for the species that own the cave (gourami/betta, ram pair)
KEEP_FREE = {("harlequin_rasbora", "grotto"): 4, ("panda_cory", "nest"): 2}
OPEN = V(1.0, 0.25).normalize()     # outside of a one-mouth cave, as seen from the front
APPROACH = 30.0                     # px outside the mouth where the visit starts / ends


def _pt(p) -> V:
    return V(float(p[0]), float(p[1]))


def _centroid(cave: Cave) -> V:
    n = len(cave.interior)
    return V(sum(p[0] for p in cave.interior) / n, sum(p[1] for p in cave.interior) / n)


def _outward(cave: Cave, mouth: V, towards_inside: V | None) -> V:
    """Unit vector from the cave out through ``mouth``."""
    if cave.kind in ("tunnel", "crevice") and towards_inside is not None:
        d = mouth - towards_inside
        if d.length_squared() > 1.0:
            return d.normalize()
    d = mouth - _centroid(cave)
    return d.normalize() if d.length_squared() > 25.0 else V(OPEN)


def _approach(terrain, mouth: V, out: V) -> V:
    """A spot just outside a mouth: clear of the sand, of every hollow and of the screen edge."""
    dirs = [out, OPEN] + [V(1.0, 0.0).rotate(a) for a in range(0, 360, 45)]
    for dist in (APPROACH, APPROACH * 1.7, APPROACH * 2.5):
        for cand in dirs:
            p = mouth + cand * dist
            if (6.0 < p.x < 1274.0 and p.y > 4.0 and not terrain.solid(p.x, p.y)
                    and terrain.cave_at(p.x, p.y) is None):
                return p
    return V(mouth)


def _home_point(sys: "BehaviorSystem", f: Fish, m: Mind, gate: V) -> V | None:
    """Where a land crawler goes after leaving a cave: back onto its walking surface."""
    geo = sys.geo
    if f.species.kind == "crab":
        x = motion.clamp(gate.x, 20.0, geo.slope_x[1])
        return V(x, crawl.stand_y(geo.crab_surface, x, m.half_h)[0])
    if f.species.kind == "frog":
        x = motion.clamp(gate.x, *crawl.FROG_X)
        return V(x, crawl.stand_y(geo.land_surface, x, m.half_h)[0])
    return None


def occupancy(sys: "BehaviorSystem") -> dict[int, int]:
    """Animals that have booked (or are in) each cave."""
    use: dict[int, int] = {}
    for m in sys.minds:
        if m.cave >= 0 and m.cave_phase:
            use[m.cave] = use.get(m.cave, 0) + 1
    return use


def reset(f: Fish, m: Mind, terrain=None) -> None:
    """Forget any visit (save/load, long absence). A sheltered animal is put at its mouth."""
    active = f.shelter >= 0 or m.cave_phase != ""
    if terrain is not None and f.shelter >= 0:
        cave = terrain.caves[f.shelter]
        mouth = _pt(cave.mouths[0][:2])
        f.pos = _approach(terrain, mouth, _outward(cave, mouth, None))
    f.shelter = -1
    m.cave, m.cave_phase, m.cave_route = -1, "", []
    if active:
        _release(f, m)


def _release(f: Fish, m: Mind) -> None:
    """Hand the animal back to its style after a visit."""
    style = m.tune.style
    if style in ("snail", "crab", "frog", "grazer", "burst_glide", "pencil", "reef_school", "cleaner"):
        m.mode = ""
        m.target = None
    elif style in ("betta", "hover", "ram", "cory", "clown", "gramma", "firefish"):
        m.mode, m.target = "", None
    f.vel = V()


def pick_cave(sys: "BehaviorSystem", f: Fish, kinds: tuple[str, ...],
              far: bool = False) -> Cave | None:
    terrain = sys.world.terrain
    sp = f.species
    pool = terrain.caves_for(sp.length_cm, "land" if sp.habitat == "land" else "water")
    if sp.habitat == "amphibious":
        pool = pool + terrain.caves_for(sp.length_cm, "land")
    reach = REACH.get(sp.id, 700.0) * (1.8 if far else 1.0)     # night: it has time to get there
    use = sys.cave_use
    tiny = sp.length_cm <= 2.6
    best = []
    for c in pool:
        if c.kind not in kinds:
            continue
        cap = CAPACITY[c.kind] * (2 if tiny and c.kind in ("hole", "crevice") else 1)
        if use.get(c.id, 0) >= cap - KEEP_FREE.get((sp.id, c.kind), 0):
            continue
        d = f.pos.distance_to(_pt(c.mouths[0][:2]))
        if c.kind == "tunnel":
            d = min(d, f.pos.distance_to(_pt(c.mouths[-1][:2])))
        if d <= reach:
            best.append((d, c))
    if not best:
        return None
    best.sort(key=lambda t: t[0])
    top = best[:2]
    return sys.cave_rng.choice(top)[1] if len(top) > 1 and sys.cave_rng.random() < 0.3 else top[0][1]


def _inner(sys: "BehaviorSystem", cave: Cave) -> V:
    """A resting spot inside the cave (always inside the interior)."""
    terrain = sys.world.terrain
    good = [p for p in cave.path if terrain.in_cave(cave, p[0], p[1])] or list(cave.path)
    base = _pt(sys.cave_rng.choice(good))
    r = 8.0 if cave.kind in ("grotto", "nest") else 3.0
    for _ in range(6):
        p = base + V(sys.cave_rng.uniform(-r, r), sys.cave_rng.uniform(-r * 0.5, r * 0.5))
        if terrain.in_cave(cave, p.x, p.y):
            return p
    return base


def start(sys: "BehaviorSystem", f: Fish, m: Mind, cave: Cave, mode: str, stay: float,
          now: float, speed: float, night: bool = False) -> None:
    path = [_pt(p) for p in cave.path]
    mouths = [_pt(p[:2]) for p in cave.mouths]
    if mode == "pass" and len(path) >= 2:
        if f.pos.distance_to(path[-1]) < f.pos.distance_to(path[0]):
            path.reverse()
        terrain = sys.world.terrain
        a = _approach(terrain, path[0], _outward(cave, path[0], path[1]))
        b = _approach(terrain, path[-1], _outward(cave, path[-1], path[-2]))
        route = [a] + path + [b]
        m.cave_exit = []
    else:
        mouth = min(mouths, key=lambda p: f.pos.distance_to(p))
        inside = path[min(range(len(path)), key=lambda i: path[i].distance_to(mouth))]
        out = _outward(cave, mouth, inside if inside.distance_squared_to(mouth) > 1.0 else None)
        gate = _approach(sys.world.terrain, mouth, out)
        route = [gate, mouth]
        if cave.kind == "tunnel" or cave.kind == "crevice":     # in along the passage a little
            route += [_pt(cave.path[1])] if len(cave.path) > 1 else []
        route.append(_inner(sys, cave))
        m.cave_exit = [mouth, gate]
        home = _home_point(sys, f, m, gate)
        if home is not None:
            m.cave_exit.append(home)
    m.cave, m.cave_phase, m.cave_route, m.cave_i = cave.id, "go", route, 0
    m.cave_mode, m.cave_stay, m.cave_speed, m.cave_night = mode, stay, speed, night
    m.cave_hold = now
    m.cave_dead = now + 150.0 + stay + (14000.0 if night else 0.0)


def _can_visit(sys: "BehaviorSystem", f: Fish, m: Mind, now: float) -> bool:
    return (m.cave_phase == "" and not sys.fleeing(m)
            and now >= m.hide_until and f.hunger < 0.85 and f.state not in ("feed", "gulp", "flee"))


def startle(sys: "BehaviorSystem", f: Fish, m: Mind, now: float) -> None:
    """Tap on the glass: some animals dash to the nearest cave that fits."""
    use = USE.get(f.species.id)
    if not use or "startle" not in use or m.cave_phase or f.shelter >= 0:
        return
    kinds, prob = use["startle"]
    if sys.cave_rng.random() >= prob:
        return
    cave = pick_cave(sys, f, kinds)
    if cave is None:
        return
    sys.cave_use[cave.id] = sys.cave_use.get(cave.id, 0) + 1
    start(sys, f, m, cave, "stay", sys.cave_rng.uniform(8.0, 25.0), now, max(m.burst * 0.7, 60.0))
    m.cave_next = now + 60.0


def _speed_for(m: Mind, f: Fish, inside: bool) -> float:
    sid = f.species.id
    if sid in ("nerite_snail", "trochus_snail"):
        return 6.0
    if sid == "red_devil_crab":
        return 22.0
    if sid == "dart_frog":
        return 55.0
    base = max(m.cruise * (0.9 if inside else 1.6), 14.0 if inside else 30.0)
    if f.species.kind == "shrimp":
        base = max(base, 38.0)
    return base


def step(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> bool:
    """Run the visit plan of this animal. True if it controlled the animal this frame."""
    now = sys.now
    terrain = sys.world.terrain
    if not m.cave_phase:
        if f.shelter >= 0:                 # stale (loaded save): bring it out
            reset(f, m, terrain)
        if now < m.cave_next:
            return False
        use = USE.get(f.species.id)
        m.cave_next = now + sys.cave_rng.uniform(2.0, 6.0)
        if not use or not _can_visit(sys, f, m, now):
            return False
        act = senses.activity(sys.world.light)
        land = f.species.habitat == "land"
        asleep = act < (0.3 if land else m.wake_level)
        if asleep and use.get("night"):
            cave = pick_cave(sys, f, use["night"], far=True)
            if cave is not None:
                sys.cave_use[cave.id] = sys.cave_use.get(cave.id, 0) + 1
                start(sys, f, m, cave, "stay", 0.0, now, _speed_for(m, f, False), night=True)
            return False
        per = use.get("per")
        if per and not asleep:
            kinds, mode, every, (lo, hi) = per
            if sys.cave_rng.random() < 4.0 / every:
                cave = pick_cave(sys, f, kinds)
                if cave is not None:
                    sys.cave_use[cave.id] = sys.cave_use.get(cave.id, 0) + 1
                    start(sys, f, m, cave, mode, sys.cave_rng.uniform(lo, hi), now,
                          _speed_for(m, f, False))
        return False

    cave = terrain.caves[m.cave]
    sid = f.species.id
    if now > m.cave_dead:                  # safety net: something went wrong, cancel the visit
        sys.cave_use[m.cave] = max(0, sys.cave_use.get(m.cave, 1) - 1)
        reset(f, m, terrain)
        m.cave_next = now + 60.0
        return False
    if m.cave_phase == "stay":
        awake = (senses.activity(sys.world.light) >= m.wake_level if f.species.habitat != "land"
                 else senses.activity(sys.world.light) >= 0.3)
        done = (awake if m.cave_night else now >= m.cave_until) or f.hunger > 0.9
        if done:
            m.cave_phase, m.cave_route, m.cave_i = "out", list(m.cave_exit), 0
        elif now >= m.cave_hold:             # shift a little inside
            m.cave_hold = now + sys.cave_rng.uniform(5.0, 10.0)
            m.cave_route, m.cave_i = [_inner(sys, cave)], 0
    target = m.cave_route[m.cave_i] if m.cave_route else f.pos
    off = target - f.pos
    dist = off.length()
    inside = f.shelter >= 0
    speed = m.cave_speed if not inside else min(m.cave_speed, _speed_for(m, f, True))
    if m.cave_phase == "stay" and dist < 2.0:
        speed = 0.0
    if dist <= max(2.0, speed * dt):
        f.pos.update(target)
        if m.cave_i + 1 < len(m.cave_route):
            m.cave_i += 1
        elif m.cave_phase == "go":
            if m.cave_mode == "pass":
                m.cave_phase = "done"
            else:
                m.cave_phase, m.cave_until = "stay", now + m.cave_stay
                m.cave_hold = now + sys.cave_rng.uniform(4.0, 8.0)
        elif m.cave_phase == "out":
            m.cave_phase = "done"
        f.vel *= 0.5
    else:
        desired = off * (speed / dist)
        f.vel += (desired - f.vel) * min(1.0, 8.0 * dt)
        f.pos += f.vel * dt
    f.shelter = cave.id if terrain.in_cave(cave, f.pos.x, f.pos.y) else -1
    if m.cave_phase == "done":
        if f.shelter >= 0:               # ended inside (should not): leave through the mouth
            m.cave_phase, m.cave_route, m.cave_i = "out", list(m.cave_exit or [_pt(cave.mouths[0][:2])]), 0
            return True
        sys.cave_use[m.cave] = max(0, sys.cave_use.get(m.cave, 1) - 1)
        m.cave_phase, m.cave_route, m.cave = "", [], -1
        m.cave_next = now + sys.cave_rng.uniform(20.0, 60.0)
        _release(f, m)
        return True
    still = m.cave_phase == "stay" and dist < 3.0
    if sid in ("nerite_snail", "trochus_snail", "otocinclus"):
        f.state = "graze" if still or inside else "cruise"
    elif f.species.kind == "shrimp":
        f.state = "forage" if still else "cruise"
    elif still:
        f.state = "rest"
    else:
        f.state = "cruise"
    face = (1.0 if f.vel.x >= 0 else -1.0) if abs(f.vel.x) > 3.0 else None
    motion.animate(f, dt, m.burst, 0.3 if still else 0.9, face, None, 0.6)
    return True
