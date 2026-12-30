"""Saltwater movement: clownfish, royal gramma, firefish, banggai cardinal and the cleaner shrimp.

Everything is read from the world's own terrain, layout and flora (``terrain.water_top``, caves,
back_y, floor_y, rocks), so nothing here knows a wreck, a diver or the freshwater waterline. There
is no surface gulping: nobody leaves the water.

Styles (``Tuning.style``):
  clown        stays near a coral (its host), weaves around it, nuzzles it, short outings
  gramma       holds a territory by a reef ledge or a cave mouth, darts home when scared
  firefish     hovers above the rockwork facing one way, twitches forward, bolts to a cave
  reef_school  banggai cardinals drift together around the reef mounds
  cleaner      shrimp that perches on a rock or at a cave foot and picks at it
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import pygame

from ..core import config as C
from ..core.species import SPECIES_BY_ID
from ..core.world import Fish
from . import bottom, caves, motion, senses, swimmers
from .mind import Mind

if TYPE_CHECKING:
    from .brain import BehaviorSystem

V = pygame.Vector2

STYLES = ("clown", "gramma", "firefish", "reef_school", "cleaner")
HOST_REFRESH = 4.0          # s between looks at how tall the corals are
CLOWN_SWAP = (240.0, 600.0)  # s between a clown pair changing host coral


class Reef:
    """Shelter, hover and perch points of one marine tank (one per world, rebuilt on layout change)."""

    def __init__(self, world) -> None:
        self.world = world
        terrain = world.terrain
        wt = terrain.water_top
        #: mouth points of the caves each species can use (size and reach checked, see caves.fits)
        self.cave_pts: dict[str, list[V]] = {}
        for sid in ("royal_gramma", "firefish", "ocellaris_clownfish", "banggai_cardinal",
                    "cleaner_shrimp", "trochus_snail"):
            sp = SPECIES_BY_ID[sid]
            px = sp.length_cm * C.PX_PER_CM
            self.cave_pts[sid] = [V(c.mouths[0][0], c.mouths[0][1]) for c in terrain.caves
                                  if c.kind != "burrow" and sp.length_cm <= c.max_len_cm
                                  and caves.fits(terrain, sp, px, c)]
        self.caves = [V(c.mouths[0][0], c.mouths[0][1]) for c in terrain.caves]
        #: hover points above the rockwork (reef mounds, roots, stones) and ledge points on its flank
        self.cover: list[V] = []
        self.ledges: list[V] = []
        for x in range(50, C.WIDTH - 50, 24):
            top, floor = terrain.back_y(x), terrain.floor_y(x)
            if top < floor - 50.0 and floor > wt + 140.0:
                hi, lo = wt + 55.0, floor - 70.0
                self.cover.append(V(x, motion.clamp(top - 40.0, hi, lo)))
                ly = motion.clamp(top + 34.0, hi + 20.0, lo)
                if terrain.visual_solid(x, ly + 50.0):      # a ledge on a mass of rock, not a thin bridge
                    self.ledges.append(V(x, ly))
        centre = V(C.WIDTH * 0.5, wt + 0.5 * senses.column(terrain))
        if not self.cover:
            self.cover = [centre]
        if not self.ledges:
            self.ledges = [centre]
        #: homes of the gramma: the mouths of its caves, and ledges
        self.shelters = self.cave_pts["royal_gramma"] + self.ledges
        #: columns where a cleaner shrimp likes to sit: stones, and the low cave mouths it can reach
        self.perches: list[float] = []
        for rock in terrain.rocks:
            self.perches.append(sum(p[0] for p in rock) / len(rock))
        for c in self.cave_pts["cleaner_shrimp"]:
            self.perches.append(float(c.x))
        self.hosts: list[V] = []
        self._host_at = -1e9
        self.clown_host = 0
        self.clown_swap_at = 0.0
        self.refresh_hosts(world.time, force=True)

    # ---------------------------------------------------------------- corals
    def refresh_hosts(self, now: float, force: bool = False) -> None:
        """Where the corals are now (they grow, get pruned and move with the layout)."""
        if not force and now < self._host_at:
            return
        self._host_at = now + HOST_REFRESH
        world = self.world
        terrain = world.terrain
        hosts = []
        for pid, plant in world.flora.plants.items():
            item = world.layout.items.get(pid)
            if item is None or plant.kind != "coral":
                continue
            floor = terrain.substrate_y(item.x)
            y = motion.clamp(floor - 0.45 * plant.height_now, terrain.water_top + 70.0, floor - 24.0)
            hosts.append(V(item.x, y))
        self.hosts = sorted(hosts, key=lambda p: p.x) or [self.cover[len(self.cover) // 2]]

    def host(self, now: float, rng) -> V:
        """The coral the clownfish pair lives at (shared, changes rarely)."""
        if now >= self.clown_swap_at:
            self.clown_swap_at = now + rng.uniform(*CLOWN_SWAP)
            self.clown_host = rng.randrange(len(self.hosts))
        return self.hosts[self.clown_host % len(self.hosts)]


class ReefPath(senses.SchoolPath):
    """School target of the cardinals: drifts from one reef mound to the next, over its flank."""

    def __init__(self, world, species, rng) -> None:
        super().__init__(world, species, rng)
        terrain = world.terrain
        self.spots: list[V] = []
        for poly in terrain.reef_mounds:
            xs = [p[0] for p in poly]
            ys = [p[1] for p in poly]
            cx = sum(xs) / len(xs)
            if max(ys) - min(ys) < 150.0:        # a natural arch: swim under it, now and then over it
                self.spots.append(self._open(terrain, cx, max(ys) + 70.0))
                self.spots.append(self._open(terrain, cx, min(ys) - 60.0))
            else:
                top = min(max(y, terrain.water_top + 90.0) for y in ys)
                self.spots.append(self._open(terrain, cx, top + 60.0))
        if not self.spots:
            self.spots = [V(self.center)]
        self.ax, self.ay = 90.0, 28.0
        self.i = rng.randrange(len(self.spots))
        self.next_at = rng.uniform(60.0, 180.0)
        self.target = V(self.spots[self.i])

    @staticmethod
    def _open(terrain, x: float, y: float) -> V:
        """The nearest point to (x, y) in open water with room around it."""
        for r in range(0, 160, 20):
            for dx, dy in ((0, 0), (0, r), (0, -r), (r, 0), (-r, 0), (r, r), (-r, r), (r, -r), (-r, -r)):
                px, py = x + dx, max(y + dy, terrain.water_top + 60.0)
                if terrain.in_water(px, py) and terrain.clearance(px, py) > 34.0:
                    return V(px, py)
        return V(x, y)

    def update(self, world, t: float) -> None:
        terrain = world.terrain
        if t >= self.next_at:                     # a different mound every few minutes
            self.next_at = t + 150.0 + 120.0 * abs(math.sin(t))
            self.i = (self.i + 1) % len(self.spots)
        base = self.spots[self.i]
        x = base.x + self.ax * math.sin(self.w1 * t + self.p1)
        y = base.y + self.ay * math.sin(self.w2 * t + self.p2)
        for _ in range(3):
            if terrain.in_water(x, y) and terrain.clearance(x, y) > 30.0:
                break
            x, y = (x + base.x) * 0.5, (y + base.y) * 0.5
        goal = V(x, y)
        step = goal - self.target
        if step.length() > 1.5:                   # glide, never jump, between mounds
            self.target += step * min(1.0, 0.04)
        else:
            self.target.update(goal)


# ----------------------------------------------------------------- shared
def _free_point(sys: "BehaviorSystem", m: Mind, home: V, rx: float, ry: float) -> V:
    terrain = sys.world.terrain
    low = terrain.water_top + m.half_h + 14.0
    need = max(10.0, m.half_h * 2.5)
    for _ in range(10):
        x = home.x + sys.rng.uniform(-rx, rx)
        y = max(low, home.y + sys.rng.uniform(-ry, ry))
        if terrain.in_water(x, y) and terrain.clearance(x, y) >= need:
            return V(x, y)
    return V(home.x, max(low, home.y))


def _home(sys: "BehaviorSystem", f: Fish, m: Mind) -> V:
    """The place this animal belongs to now."""
    reef, style, rng = sys.reef, m.tune.style, sys.rng
    if style == "clown":
        return reef.host(sys.now, rng)
    if style == "gramma":
        if m.spot < 0:
            m.spot = (f.id * 5 + 1) % len(reef.shelters)
        return reef.shelters[m.spot % len(reef.shelters)]
    if style == "firefish":
        if m.spot < 0 or sys.now >= m.perch_at:
            m.spot = rng.randrange(len(reef.cover))
            m.perch_at = sys.now + rng.uniform(180.0, 420.0)
        return reef.cover[m.spot % len(reef.cover)]
    path = sys.paths.get(f.species.id)
    return path.target if path is not None else reef.cover[0]


def _hide(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    """Frightened: into a cave when one fits, else tucked against the nearest reef ledge."""
    if m.hide_spot is None:
        use = caves.MARINE_USE.get(f.species.id, {})
        kinds = use["startle"][0] if "startle" in use else ("grotto", "hole")
        cave = None if m.cave_phase else caves.pick_cave(sys, f, kinds)
        left = m.hide_until - sys.now
        if cave is not None and left > 4.0:
            sys.cave_use[cave.id] = sys.cave_use.get(cave.id, 0) + 1
            caves.start(sys, f, m, cave, "stay", left, sys.now, max(m.burst * 0.7, 60.0))
        spots = sys.reef.cave_pts.get(f.species.id, []) + sys.reef.ledges
        near = min(spots or sys.reef.shelters, key=lambda p: f.pos.distance_squared_to(p))
        m.hide_spot = _free_point(sys, m, near, 18.0, 10.0)
    m.depth_target = 0.2
    dist = f.pos.distance_to(m.hide_spot)
    speed = min(m.cruise * 2.0, dist * 1.4 + 3.0)
    sys.swim(f, m, dt, m.hide_spot - f.pos, speed, "rest" if dist < m.length else "cruise",
             response=5.0, current=0.1 if dist > m.length else 0.0,
             beat=0.5 if dist < m.length else 1.0)


def _rest(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    """Night (no free cave): hold position by the home spot."""
    sys.anchors[f.species.id] = V(_home(sys, f, m))
    swimmers._rest(sys, f, m, dt)


def _common(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> bool:
    return swimmers._common(sys, f, m, dt, hide=_hide, rest=_rest)


def _orbit(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float, home: V, rx: float, ry: float,
           speed: float, dwell: tuple[float, float], outing: float = 0.1, beat: float = 0.7,
           pitch: float | None = None, face: float | None = None) -> None:
    """Drift between random spots around ``home``; now and then a longer outing, then back."""
    now = sys.now
    if m.target is None or m.mode != "orbit" or now >= m.mode_until:
        m.mode = "orbit"
        far = sys.rng.random() < outing
        m.target = _free_point(sys, m, home, rx * (3.5 if far else 1.0), ry * (2.0 if far else 1.0))
        m.mode_until = now + sys.rng.uniform(*dwell)
    act = senses.activity(sys.world.light)
    scale = m.tune.night_speed + (1.0 - m.tune.night_speed) * act
    off = m.target - f.pos
    dist = off.length()
    row = sys.flock.rows.get(f.id)
    if row:
        off += V(row[0], row[1]) * (m.tune.sep * m.length * 0.4)
    if dist > m.length * 0.5:
        sys.swim(f, m, dt, off, min(speed * scale, dist * 0.9 + 3.0), "cruise",
                 response=m.tune.response, beat=beat, pitch=pitch, face=face, pitch_limit=0.4)
    else:
        bob = V(off.x * 0.02 + 0.4 * math.sin(now * 0.7 + f.id), off.y * 0.02 + 0.3 * math.sin(now * 1.1 + f.id * 3))
        sys.swim(f, m, dt, bob, 3.0, "cruise", response=2.5, current=0.08, beat=0.4,
                 pitch=0.0 if pitch is None else pitch, face=face)


# ------------------------------------------------------------------ clownfish
def clown(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    if _common(sys, f, m, dt):
        return
    now = sys.now
    home = _home(sys, f, m)
    m.depth_target = 0.45 + 0.2 * math.sin(f.id * 2.1 + now * 0.02)
    if now < m.dart_until:                    # nuzzling the host: a tight wriggling loop
        t = now * 3.2 + f.id
        want = V(math.sin(t), 0.6 * math.cos(t * 1.3)) + (home - f.pos) * 0.02
        sys.swim(f, m, dt, want, m.cruise * 0.55, "cruise", response=5.0, beat=1.1,
                 pitch=0.3 * math.sin(t * 1.7), current=0.0)
        return
    if now >= m.act_at:
        m.act_at = now + sys.rng.uniform(25.0, 70.0)
        if f.pos.distance_to(home) < 90.0 and senses.activity(sys.world.light) > 0.6:
            m.dart_until = now + sys.rng.uniform(2.0, 4.0)
    _orbit(sys, f, m, dt, home, 75.0, 40.0, m.cruise * 0.9, (3.0, 9.0), outing=0.12, beat=0.8)


# ---------------------------------------------------------------- royal gramma
def gramma(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    if _common(sys, f, m, dt):
        return
    now = sys.now
    home = _home(sys, f, m)
    m.depth_target = 0.3 + 0.15 * math.sin(f.id * 1.3 + now * 0.02)
    if now >= m.act_at:                       # sometimes picks another ledge or cave mouth
        m.act_at = now + sys.rng.uniform(60.0, 200.0)
        if sys.rng.random() < 0.35:
            m.spot = sys.rng.randrange(len(sys.reef.shelters))
    near = f.pos.distance_to(home) < 55.0
    # head slightly down while it sits at the ledge
    _orbit(sys, f, m, dt, home, 55.0, 26.0, m.cruise * 0.8, (4.0, 12.0), outing=0.08,
           beat=0.7, pitch=0.18 if near else None)


# -------------------------------------------------------------------- firefish
def firefish(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    if _common(sys, f, m, dt):
        return
    now = sys.now
    home = _home(sys, f, m)
    m.depth_target = 0.3 + 0.2 * math.sin(f.id * 1.9 + now * 0.02)
    side = m.direction
    if now < m.dart_until:                    # short twitch forward, then back to hovering
        sys.swim(f, m, dt, V(side, -0.25), m.cruise * 3.2, "cruise", response=10.0, beat=1.3,
                 face=side, pitch=-0.12, current=0.0)
        return
    if now >= m.act_at:
        m.act_at = now + sys.rng.uniform(4.0, 12.0)
        if senses.activity(sys.world.light) > 0.5 and f.pos.distance_to(home) < 70.0:
            m.dart_until = now + 0.28
        if sys.rng.random() < 0.15:           # turns to face the other way now and then
            m.direction = -side
    _orbit(sys, f, m, dt, home, 42.0, 14.0, m.cruise * 0.7, (6.0, 16.0), outing=0.05,
           beat=0.5, face=side if f.pos.distance_to(m.target or home) < m.length else None)


# ---------------------------------------------------------------------- cardinal
def cardinal(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    """Loose drifting school around the reef mounds (the shared path is a ``ReefPath``)."""
    if _common(sys, f, m, dt):
        return
    swimmers.school_move(sys, f, m, dt)


# ---------------------------------------------------------------- cleaner shrimp
def cleaner_flick(f: Fish, m: Mind, threat: pygame.Vector2, now: float) -> None:
    """Tap: a low tail-flick away from the threat along the surface, then straight back to the perch."""
    side = 1.0 if f.pos.x >= threat.x else -1.0
    m.flee_dir = V(side, -0.18).normalize()
    m.flee_at, m.flee_until = now, now + bottom.FLICK_TIME * 0.55
    m.mode = "flick"
    m.perch_hop_at = now + 0.6      # return as soon as it has landed
    m.alarm_until = max(m.alarm_until, now + 5.0)


def cleaner(sys: "BehaviorSystem", f: Fish, m: Mind, dt: float) -> None:
    """A bottom_shrimp that keeps to a perch (stone, cave foot) and hops over to a new one now and then."""
    now = sys.now
    reef = sys.reef
    if m.home_x < 0.0 or now >= m.perch_at:
        m.perch_at = now + sys.rng.uniform(240.0, 600.0)
        base = sys.rng.choice(reef.perches) if reef.perches else f.pos.x
        m.home_x = motion.clamp(base + sys.rng.uniform(-22.0, 22.0), *senses.SAND_X)
    away = m.home_x - f.pos.x
    scared_now = now < m.alarm_until and m.mode == "sink"      # just flicked off its rock: head straight back
    if (m.mode in ("walk", "pick") or scared_now) and now >= m.hide_until and not sys.fleeing(m):
        scared = now < m.alarm_until
        if abs(away) > (55.0 if scared else 130.0) and now >= m.perch_hop_at:   # hop over (it cannot climb a stone)
            m.perch_hop_at = now + (3.0 if scared else 12.0)
            bottom._shrimp_swim_to(sys, m, m.home_x, now)
        elif abs(away) > 40.0:
            m.direction = 1.0 if away > 0 else -1.0
            if m.mode == "pick" and sys.rng.random() < dt:
                m.mode, m.mode_until = "walk", now + sys.rng.uniform(2.0, 5.0)
        elif m.mode == "walk" and sys.rng.random() < dt * 0.8:   # arrived: settle and pick
            m.mode, m.mode_until = "pick", now + sys.rng.uniform(10.0, 30.0)
    bottom.shrimp(sys, f, m, dt)
