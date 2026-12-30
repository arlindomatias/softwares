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
}
# Saltwater tables (selected by ``sys.marine``). ``per`` is a list of (kinds, mode, mean seconds between visits
# while awake, stay s[, group]); mode "half" sits at the rim, half out of its hole, facing out; ``group`` calls
# the mates of the same species along.
MARINE_USE: dict[str, dict] = {
    "royal_gramma": dict(per=[(("grotto", "hole", "nest"), "stay", 300.0, (25, 80)),
                              (("hole", "grotto", "nest"), "half", 220.0, (30, 90))],
                         night=("grotto", "hole", "nest"), startle=(("grotto", "hole", "nest"), 0.9)),
    "firefish": dict(per=[(("hole", "crevice"), "stay", 400.0, (10, 40))],
                     night=("hole", "crevice", "grotto"), startle=(("hole", "crevice", "grotto"), 0.95)),
    "ocellaris_clownfish": dict(per=[(("tunnel",), "pass", 640.0, (0, 0), True)],
                                startle=(("grotto",), 0.3)),
    "banggai_cardinal": dict(per=[(("tunnel",), "pass", 1200.0, (0, 0), True),
                                  (("grotto",), "stay", 1000.0, (20, 60), True)],
                             night=("grotto",), startle=(("grotto", "tunnel"), 0.6)),
    "cleaner_shrimp": dict(per=[(("nest", "hole"), "stay", 450.0, (15, 45))]),
    "blue_tang": dict(per=[(("grotto", "tunnel"), "stay", 420.0, (10, 35))],
                      night=("grotto",), startle=(("grotto",), 0.8)),
    "trochus_snail": dict(per=[(("hole",), "stay", 900.0, (40, 120))], startle=(("hole",), 0.2)),
}
FIT = 0.85                  # share of the drawn half height that must pass a mouth radius (saltwater)
CRAWL_UP = 140.0            # shrimp and snails only use mouths this close above the floor (saltwater)
REACH = {"trochus_snail": 250.0, "cleaner_shrimp": 450.0, "nerite_snail": 250.0, "dart_frog": 250.0, "cherry_shrimp": 450.0, "amano_shrimp": 450.0, "red_devil_crab": 400.0}
CAPACITY = {"grotto": 6, "tunnel": 2, "hole": 1, "crevice": 2, "nest": 5, "burrow": 1}
# places kept free for the species that own the cave (gourami/betta, ram pair)
KEEP_FREE = {("harlequin_rasbora", "grotto"): 4, ("panda_cory", "nest"): 2}
OPEN = V(1.0, 0.25).normalize()     # outside of a one-mouth cave, as seen from the front
APPROACH = 30.0                     # px outside the mouth where the visit starts / ends
APPROACH_REEF = 46.0                # the same in saltwater: the head just reaches the hole
RECESS_RATE = 2.2                   # 1/s, how fast an animal sinks into the dark of a hole (saltwater)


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
    near = APPROACH
    if terrain.tank_id == "saltwater":
        dirs.insert(1, V(-out.x, out.y))
        near = APPROACH_REEF
    for dist in (near, near * 1.7, near * 2.5):
        for cand in dirs:
            p = mouth + cand * dist
            if (6.0 < p.x < 1274.0 and p.y > 4.0 and not terrain.solid(p.x, p.y)
                    and terrain.cave_at(p.x, p.y) is None):
                if terrain.tank_id == "saltwater":      # well clear of the rim, so the shelter flag never flickers
                    q = p + cand * 14.0
                    if terrain.cave_at(q.x, q.y) is not None or terrain.solid(q.x, q.y):
                        continue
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
    f.shelter, f.rim, f.recess = -1, None, 0.0
    m.cave_plan, m.cave_pause = None, 0.0
    m.cave, m.cave_phase, m.cave_route = -1, "", []
    if active:
        _release(f, m)


def _release(f: Fish, m: Mind) -> None:
    """Hand the animal back to its style after a visit."""
    style = m.tune.style
    if style in ("snail", "crab", "frog", "grazer", "burst_glide", "pencil", "reef_school", "cleaner", "tang"):
        m.mode = ""
        m.target = None
    elif style in ("betta", "hover", "ram", "cory", "clown", "gramma", "firefish"):
        m.mode, m.target = "", None
    f.vel = V()


def _use(sys: "BehaviorSystem", f: Fish) -> dict | None:
    return (MARINE_USE if sys.marine else USE).get(f.species.id)


def fits(terrain, sp, length_px: float, cave: Cave) -> bool:
    """Saltwater: the drawn body passes the smallest mouth, and crawlers can reach the mouth over the rock."""
    half = length_px * sp.body_ratio * 0.5 * FIT
    if min(m[2] for m in cave.mouths) < half:
        return False
    if sp.kind in ("shrimp", "snail"):
        x, y = cave.mouths[0][:2]
        return y >= terrain.floor_y(x) - CRAWL_UP
    return True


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
        if c.kind not in kinds or (sys.marine and not fits(terrain, sp, f.length_px, c)):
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


def _edge(cave: Cave, out: V) -> V:
    """Inside the rim of the cave on the side ``out``: a body centred here is half out of the hole."""
    c = _centroid(cave)
    ext = max((_pt(p) - c).dot(out) for p in cave.interior)
    return c + out * ext * 0.8


def _set_rim(f: Fish, m: Mind, dt: float) -> None:
    """Saltwater: tell ``creatures`` which opening the animal is passing and how deep it is."""
    if m.cave_phase == "go" and m.cave_i == 0:
        return
    if m.cave_mode == "pass":
        leaving = m.cave_i >= len(m.cave_route) - 2
        gate, mouth = m.cave_route[-1 if leaving else 0], m.cave_route[-2 if leaving else 1]
    else:
        gate, mouth = m.cave_gate
    out = gate - mouth
    reach = out.length()
    if reach < 1.0:
        return
    out /= reach
    if m.cave_phase == "stay" and m.cave_mode != "half":
        goal = 1.0
    else:
        goal = motion.clamp(0.6 * (reach - (f.pos - mouth).dot(out)) / reach, 0.0, 1.0)
        if m.cave_mode == "half":
            goal *= 0.7
    step_ = RECESS_RATE * dt
    f.recess += motion.clamp(goal - f.recess, -step_, step_)
    f.rim = (m.cave, mouth.x, mouth.y, out.x, out.y)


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
        if sys.marine and mode != "half" and cave.kind in ("grotto", "hole", "nest"):
            side = f.pos - mouth             # come in from the side the animal is on, never across the hollow
            if side.length_squared() > 400.0:
                out = side.normalize()
        if sys.marine:                       # animals lie level: always in and out sideways
            out = V(math.copysign(1.0, f.pos.x - mouth.x), motion.clamp(out.y, -0.25, 0.25)).normalize()
        gate = _approach(sys.world.terrain, mouth, out)
        m.cave_gate = (gate, mouth)
        route = [gate, mouth]
        if cave.kind == "tunnel" or cave.kind == "crevice":     # in along the passage a little
            route += [_pt(cave.path[1])] if len(cave.path) > 1 else []
        if mode == "half":
            route = [gate, mouth, _edge(cave, (gate - mouth).normalize())]
        else:
            route.append(_inner(sys, cave))
        m.cave_exit = [gate] if mode == "half" else [mouth, gate]
        home = _home_point(sys, f, m, gate)
        if home is not None:
            m.cave_exit.append(home)
    m.cave, m.cave_phase, m.cave_route, m.cave_i = cave.id, "go", route, 0
    m.cave_mode, m.cave_stay, m.cave_speed, m.cave_night = mode, stay, speed, night
    m.cave_hold = now
    m.cave_dead = now + 150.0 + stay + (14000.0 if night else 0.0)


def _call_group(sys: "BehaviorSystem", f: Fish, cave: Cave, mode: str, stay: float, now: float) -> None:
    delay = 0.0
    for o, om in zip(sys.fish, sys.minds):
        if o is not f and o.species.id == f.species.id and om.cave_phase == "" and om.cave_plan is None:
            delay += sys.cave_rng.uniform(1.5, 4.5)
            om.cave_plan = (cave.id, mode, stay, now + delay)


def _can_visit(sys: "BehaviorSystem", f: Fish, m: Mind, now: float) -> bool:
    return (m.cave_phase == "" and not sys.fleeing(m)
            and now >= m.hide_until and f.hunger < 0.85 and f.state not in ("feed", "gulp", "flee"))


def startle(sys: "BehaviorSystem", f: Fish, m: Mind, now: float) -> None:
    """Tap on the glass: some animals dash to the nearest cave that fits."""
    use = _use(sys, f)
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


def _face(f: Fish, m: Mind, free: float | None = None) -> float | None:
    """Saltwater: into the hole head first, then turn round inside and look (or come) out."""
    if f.rim is None or abs(f.rim[3]) < 0.3:
        return free
    out = 1.0 if f.rim[3] > 0 else -1.0
    if m.cave_mode == "pass":
        return out if m.cave_i >= len(m.cave_route) - 2 else -out
    if m.cave_phase == "go":
        return out if m.cave_i >= 2 and m.cave_mode == "half" else -out
    if m.cave_phase == "stay" and m.cave_mode != "half" and f.recess < 0.95:
        return -out
    return out


def step(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> bool:
    """Run the visit plan of this animal. True if it controlled the animal this frame."""
    now = sys.now
    terrain = sys.world.terrain
    if not m.cave_phase:
        if f.rim is not None:              # just out of a hole
            f.recess -= RECESS_RATE * dt
            if f.recess <= 0.0:
                f.rim, f.recess = None, 0.0
        if f.shelter >= 0:                 # stale (loaded save): bring it out
            reset(f, m, terrain)
        if m.cave_plan is not None and now >= m.cave_plan[3]:      # called along by a mate
            cid, mode, stay, _ = m.cave_plan
            m.cave_plan = None
            c = terrain.caves[cid] if cid < len(terrain.caves) else None
            if (c is not None and _can_visit(sys, f, m, now) and fits(terrain, f.species, f.length_px, c)
                    and sys.cave_use.get(cid, 0) < CAPACITY[c.kind]
                    and senses.activity(sys.world.light) >= m.wake_level):
                sys.cave_use[cid] = sys.cave_use.get(cid, 0) + 1
                start(sys, f, m, c, mode, stay, now, _speed_for(m, f, False))
                return False
        if now < m.cave_next:
            return False
        use = _use(sys, f)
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
            for entry in (per if isinstance(per, list) else [per]):
                kinds, mode, every, (lo, hi) = entry[:4]
                if sys.cave_rng.random() < 4.0 / every:
                    cave = pick_cave(sys, f, kinds)
                    if cave is None:
                        continue
                    stay = sys.cave_rng.uniform(lo, hi)
                    sys.cave_use[cave.id] = sys.cave_use.get(cave.id, 0) + 1
                    start(sys, f, m, cave, mode, stay, now, _speed_for(m, f, False))
                    if len(entry) > 4 and entry[4]:                # the group comes along, one after another
                        _call_group(sys, f, cave, mode, stay, now)
                    break
        return False

    cave = terrain.caves[m.cave]
    sid = f.species.id
    if now > m.cave_dead:                  # safety net: something went wrong, cancel the visit
        sys.cave_use[m.cave] = max(0, sys.cave_use.get(m.cave, 1) - 1)
        reset(f, m, terrain)
        m.cave_next = now + 60.0
        return False
    if sys.marine and now < m.cave_pause:        # turning in at the gate / peeking out of the mouth
        f.vel *= math.exp(-8.0 * dt)
        f.pos += f.vel * dt
        f.shelter = cave.id if terrain.in_cave(cave, f.pos.x, f.pos.y) else -1
        _set_rim(f, m, dt)
        motion.animate(f, dt, m.burst, 0.3, _face(f, m), None, 0.6)
        f.state = "rest"
        return True
    if m.cave_phase == "stay":
        awake = (senses.activity(sys.world.light) >= m.wake_level if f.species.habitat != "land"
                 else senses.activity(sys.world.light) >= 0.3)
        done = (awake if m.cave_night else now >= m.cave_until) or f.hunger > 0.9
        if done:
            m.cave_phase, m.cave_route, m.cave_i = "out", list(m.cave_exit), 0
        elif now >= m.cave_hold and m.cave_mode != "half":             # shift a little inside
            m.cave_hold = now + sys.cave_rng.uniform(5.0, 10.0)
            m.cave_route, m.cave_i = [_inner(sys, cave)], 0
    target = m.cave_route[m.cave_i] if m.cave_route else f.pos
    off = target - f.pos
    dist = off.length()
    inside = f.shelter >= 0
    speed = m.cave_speed if not inside else min(m.cave_speed, _speed_for(m, f, True))
    if sys.marine:
        speed = min(speed, dist * 3.0 + 9.0)     # ease into each waypoint
    if m.cave_phase == "stay" and dist < 2.0:
        speed = 0.0
    if dist <= max(2.0, speed * dt):
        f.pos.update(target)
        if m.cave_i + 1 < len(m.cave_route):
            if sys.marine and m.cave_mode == "stay" and m.cave_i == 0 and m.cave_phase in ("go", "out"):
                span = (0.5, 1.2) if m.cave_phase == "go" else (1.0, 2.6)    # turn in / peek out
                m.cave_pause = now + sys.cave_rng.uniform(*span)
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
        nxt = f.pos + f.vel * dt
        if sys.marine and terrain.solid(nxt.x, nxt.y):     # a stone in the way: climb over it
            f.vel.update(0.0, -max(speed, 20.0))
            nxt = f.pos + f.vel * dt
        f.pos.update(nxt)
    f.shelter = cave.id if terrain.in_cave(cave, f.pos.x, f.pos.y) else -1
    if sys.marine and m.cave_phase == "go" and m.cave_i == 0:      # still in front of the rock, on its way
        f.shelter = -1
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
    if sys.marine:
        _set_rim(f, m, dt)
        face = _face(f, m, face)
    elif still and m.cave_mode == "half":
        face = 1.0                          # head out of the hole
    motion.animate(f, dt, m.burst, 0.3 if still else 0.9, face, None, 0.6)
    return True
