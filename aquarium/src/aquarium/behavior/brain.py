"""The behaviour system: events, shared drives and per-style dispatch.

Species movement lives in `swimmers` (tetras, rasboras, gourami), `bottom`
(corydoras, shrimp) and `grazer` (otocinclus). This package never draws.
"""

from __future__ import annotations

import math
import random

import numpy as np
import pygame

from ..core import config as C
from ..core import events as E
from ..core.world import Fish, Food, World
from . import bodies, bottom, caves, crawl, fishnew, grazer, motion, reef, senses, swimmers, vitals
from .flock import Flock
from .mind import Mind, mind_of
from .rush import Rush

V = pygame.Vector2

FULL = 0.05                 # hunger below this: food is ignored
HUNGER_PER_MINUTE = 1.0 / (72.0 * 60.0)     # per simulated minute: 0 -> 1 in 72 h (orchestrator 2026-12-13)
FLAKE_HUNGER = 0.35         # hunger removed (and gut added) by one flake
GRAZE_PER_MINUTE = 0.05 / 60.0              # per simulated minute spent grazing (shrimp, otocinclus)
GRAZE_SHARE_MIN = 0.10      # fast_forward: share of the absence a grazer spends eating
GRAZE_SHARE_MAX = 0.50
MOTION_DT = 0.1             # s, longest movement step (time-lapse moves at most this)
TIMELAPSE_DT = 0.2          # s, above this feeding is resolved statistically
TIMELAPSE_BITE = 6.0        # s, mean time for a flake to be found in time-lapse
BOTTOM_SHARE = 3            # one flake in this many drifts past the school and sinks
BITE_PX = 6.0               # mouth-to-flake bite distance
MISS_CHANCE = 0.35          # a snap at a floating flake that fails
TAP_RADIUS = 350.0
TAP_WINDOW = 6.0            # s, taps counted for hiding
SIPHON_RADIUS = 60.0        # animals keep this far from the tube
SIPHON_LIFE = 0.35          # s an emitted SIPHON keeps pushing animals
MARINE_TOP = 14.0           # px: marine fish keep their centre at least this far under the waterline
SPACE_GAP = 20.0            # px of clear water kept between two marine swimmers (silhouette edges)
SPACE_SPEED = 90.0          # px/s, how fast overlapping marine swimmers ease apart
PROP_MARGIN = 0.03          # depth gap kept from the wreck plane while overlapping it
YIELD_SPEED = 140.0         # px/s, how fast feeding fish that fully overlap move apart
TURN_YIELD = 0.35           # share of it for the fish whose turn it is

STYLES = {
    "burst_glide": swimmers.school,
    "hover": swimmers.hover,
    "cory": bottom.cory,
    "shrimp": bottom.shrimp,
    "grazer": grazer.otocinclus,
    "snail": crawl.snail,
    "crab": crawl.crab,
    "frog": crawl.frog,
    "betta": fishnew.betta,
    "ram": fishnew.ram,
    "pencil": fishnew.pencil,
    "clown": reef.clown,
    "gramma": reef.gramma,
    "firefish": reef.firefish,
    "reef_school": reef.cardinal,
    "cleaner": reef.cleaner,
    "tang": reef.tang,
    "star": reef.star,
}
CRAWLERS = ("snail", "crab", "frog", "star")
SCHOOL_STYLES = ("burst_glide", "pencil", "reef_school")     # follow a shared school path
SELF_FEEDING = ("frog", "crab")               # find their own tiny prey (not fed from the tank)


def over_wreck(box: tuple[int, int, int, int], x: float, y: float, half_w: float, half_h: float) -> bool:
    """True if a body centred at (x, y) overlaps the shipwreck's box
    (``terrain.wreck_box``)."""
    x0, y0, x1, y1 = box
    return x + half_w > x0 and x - half_w < x1 and y + half_h > y0 and y - half_h < y1

CROWDED = 45                # animals above which the neighbour sums are refreshed every other frame
FLOCK_REUSE_DT = 0.06       # s, longest frame that may reuse them


class BehaviorSystem:
    """Updates every animal once per frame."""

    def __init__(self, world: World) -> None:
        self.world = world
        self.marine = world.tank_id == "saltwater"
        # The wreck is a freshwater ornament: marine layouts have none (no depth rule around it).
        self.has_wreck = "wreck" in world.layout.items
        self.reef = reef.Reef(world) if self.marine else None
        self.rng = random.Random(world.seed * 7919 + 17)
        self.now = world.time
        self.bottom_share = BOTTOM_SHARE
        self.columns = senses.Columns(world.terrain)
        self.spots = senses.cling_spots(world.terrain, world.seed)
        self.geo = crawl.Geometry(world.terrain)
        self.cave_rng = random.Random(world.seed * 104729 + 31)    # own stream: visits do not shift the rest
        self.cave_use: dict[int, int] = {}      # cave id -> animals booked / inside
        self.mist_x = 0.0           # where the land was last misted, and when (frogs go there)
        self.mist_at = -1e9
        self.paths: dict[str, senses.SchoolPath] = {}
        self.anchors: dict[str, pygame.Vector2] = {}
        #: animals alive this frame, their minds and neighbour sums
        self.fish: list[Fish] = []
        self.minds: list[Mind] = []
        self.flock = Flock()
        self.rush = Rush()
        self._flock_key: list[int] = []     # animals of the last neighbour update
        self._flock_skip = False
        #: food split by where it is: in the water column / resting on a surface
        self.food_water: list[Food] = []
        self.food_settled: list[Food] = []
        #: (x, y, id) of the animals feeding last frame
        self.feeders: list[tuple[float, float, int]] = []
        self._siphon: tuple[pygame.Vector2, float] | None = None
        self._siphon_until = -1.0

        world.events.on(E.MIST, self._on_mist)
        world.events.on(E.FEED, self._on_feed)
        world.events.on(E.TAP_GLASS, self._on_tap)
        world.events.on(E.SIPHON, self._on_siphon)
        world.events.on(E.LAYOUT_CHANGED, self._on_layout)

    # ----------------------------------------------------------------- events
    def _on_mist(self, pos: pygame.Vector2) -> None:
        self.mist_x, self.mist_at = float(pos.x), self.world.time

    def _on_feed(self, pos: pygame.Vector2, amount: int) -> None:
        """Each hungry animal starts noticing the new food after its own delay."""
        now = self.world.time
        surface = V(pos.x, self.world.terrain.water_top)
        for f in self.world.fish:
            if not f.alive or f.hunger <= FULL or f.species.habitat == "land":
                continue
            m = mind_of(f, self.rng, now)
            at = now + senses.notice_delay(f, surface, self.rng)
            if m.notice_at is None or m.notice_at > at:
                m.notice_at = at

    def _on_tap(self, pos: pygame.Vector2, strength: float) -> None:
        world = self.world
        now = world.time
        radius = TAP_RADIUS * max(0.4, min(1.0, strength))
        for f in world.fish:
            if not f.alive or f.pos.distance_to(pos) > radius:
                continue
            m = mind_of(f, self.rng, now)
            m.taps = [t for t in m.taps if now - t < TAP_WINDOW]
            m.taps.append(now)
            m.flee_at = now + self.rng.uniform(0.0, 0.08)
            m.flee_until = m.flee_at + self.rng.uniform(0.4, 1.2)
            m.alarm_until = m.flee_until + self.rng.uniform(2.0, 4.0)
            if f.species.habitat != "water":          # on the land: just left or right
                m.flee_dir = V(1.0 if f.pos.x >= pos.x else -1.0, 0.0)
            else:
                m.flee_dir = senses.escape_direction(
                    world.terrain, f.pos, f.pos - pos, min(170.0, m.length * 4.0), self.rng)
            if len(m.taps) >= 3 or (len(m.taps) == 2 and self.rng.random() < 0.6):
                m.hide_until = now + self.rng.uniform(8.0, 16.0)
                m.hide_spot = None
            if m.tune.style == "cleaner":
                reef.cleaner_flick(f, m, pos, now)
            elif m.tune.style == "shrimp":
                bottom.start_flick(f, m, pos, self.rng, now)
            elif m.tune.style == "grazer":
                grazer.disturb(m)
            elif m.tune.style == "snail":             # pulls in and stays put for a while
                m.hide_until = max(m.hide_until, now + self.rng.uniform(15.0, 45.0))
            elif m.tune.style == "frog":
                crawl.frog_startle(self, f, m, now)
            caves.startle(self, f, m, now)
            world.events.emit(E.STARTLED, pos=V(f.pos), fish_id=f.id)

    def _on_siphon(self, pos: pygame.Vector2, radius: float) -> None:
        self._siphon = (V(pos), max(SIPHON_RADIUS, float(radius)))
        self._siphon_until = self.world.time + SIPHON_LIFE

    def _on_layout(self, item_id: str) -> None:
        """A stone, the diver, the wreck or a plant moved: new surfaces, nobody stays inside."""
        world = self.world
        terrain = world.terrain
        self.columns = senses.Columns(terrain)
        self.spots = senses.cling_spots(terrain, world.seed)
        self.geo = crawl.Geometry(terrain)
        if self.marine:
            self.reef = reef.Reef(world)
        for f in world.fish:
            if not f.alive:
                bodies.forget(f)                   # the floor under a body may have moved
                continue
            if f.species.habitat == "land":
                continue
            m = mind_of(f, self.rng, world.time)
            if m.tune.style == "grazer":
                grazer.disturb(m)                  # spots are numbered: choose again
            if m.target is not None and terrain.solid(m.target.x, m.target.y):
                m.target, m.mode = None, ""
            if f.pos.y > terrain.water_top and terrain.solid(f.pos.x, f.pos.y):
                motion.unstick(terrain, f, terrain.water_top + m.half_h + 1.5)
                f.vel = V()
                m.target, m.mode = None, ""

    # ----------------------------------------------------------------- update
    def update(self, world: World, dt: float) -> None:
        if dt <= 0.0:
            return
        self.world = world
        self.now = now = world.time
        if now >= self._siphon_until:
            self._siphon = None
        self.fish, dead = [], []
        for f in world.fish:
            if f.alive:
                self.fish.append(f)
            elif "rest" not in f.memory:
                dead.append(f)
        self.minds = [mind_of(f, self.rng, now) for f in self.fish]
        for f, m in zip(self.fish, self.minds):       # animals can appear at any frame
            if m.tune.style in SCHOOL_STYLES and f.species.id not in self.paths:
                make = reef.ReefPath if m.tune.style == "reef_school" else senses.SchoolPath
                self.paths[f.species.id] = make(world, f.species, self.rng)
        for path in self.paths.values():
            path.update(world, now)
        if self.marine:
            self.reef.refresh_hosts(now)
        self.cave_use = caves.occupancy(self)
        # Crawlers (snail, crab, frog) have no neighbours to school with or avoid in depth.
        # In a crowded tank the neighbour sums (n x n) are reused for one frame, unless the animals changed.
        key = [f.id for f in self.fish]
        self._flock_skip = (not self._flock_skip and len(key) > CROWDED and dt < FLOCK_REUSE_DT
                            and key == self._flock_key)
        if not self._flock_skip:
            self._flock_key = key
            swimmers_ = [i for i, m in enumerate(self.minds) if m.tune.style not in CRAWLERS]
            self.flock.update([self.fish[i] for i in swimmers_], [self.minds[i] for i in swimmers_], now)
            if len(swimmers_) != len(self.fish):
                self.flock.overlaps = [(swimmers_[i], swimmers_[j]) for i, j in self.flock.overlaps]
        self.feeders = [(f.pos.x, f.pos.y, f.id) for f in self.fish if f.state == "feed"]
        self.rush.assign(now, world.terrain)
        self.food_water, self.food_settled = [], []
        for food in world.food:
            if not food.eaten:
                (self.food_settled if food.settled else self.food_water).append(food)

        # Slow processes run in simulated minutes (0 while frozen); motion stays in real seconds.
        minutes = world.sim_dt_minutes
        hunger_step = minutes * HUNGER_PER_MINUTE
        forage_min = minutes if minutes > 0.0 else 0.0
        graze_step = minutes * GRAZE_PER_MINUTE
        timelapse = dt > TIMELAPSE_DT
        move_dt = min(dt, MOTION_DT)
        mouth_step = move_dt * 5.0
        for f, m in zip(self.fish, self.minds):
            vitals.refresh(f, m, self.now)
            f.hunger = min(1.0, f.hunger + hunger_step * (1.0 - 0.4 * m.young))
            if m.young > 0.0:
                vitals.forage(f, m, forage_min, HUNGER_PER_MINUTE)
            if m.shy > 0.05 or m.shy_hiding:
                vitals.hiding_spells(self, f, m, move_dt)
            f.mouth_open = max(0.0, f.mouth_open - mouth_step)
            if not caves.step(self, f, m, move_dt):
                STYLES[m.tune.style](self, f, m, move_dt)
            if (f.species.grazer or m.tune.style == "crab") and f.state in ("graze", "forage"):
                grazed = min(graze_step, f.hunger)
                f.hunger -= grazed
                f.gut += grazed
        self._make_room(move_dt)
        if self.marine:
            self._personal_space(move_dt)
        for f in dead:
            bodies.sink(self, f, move_dt)
        if timelapse and (self.food_water or self.food_settled):
            self._timelapse_feeding(dt)
        self._spread_depth(move_dt)

    # ------------------------------------------------------------ catch-up
    def fast_forward(self, world: World, minutes: float) -> None:
        """The game was closed for ``minutes`` simulated minutes: nobody was fed.

        Hunger rises for the whole absence. Grazers also eat algae part of the time
        (more when the glass is green), so their hunger rises more slowly. Positions are
        left as saved, but any animal in a solid or out of the water is put back in water.
        """
        if minutes <= 0.0:
            return
        algae = float(world.water.glass_algae.mean()) if world.water.glass_algae.size else 0.0
        share = min(GRAZE_SHARE_MAX, GRAZE_SHARE_MIN + 2.0 * algae)
        rise = minutes * HUNGER_PER_MINUTE
        grazed_total = minutes * share * GRAZE_PER_MINUTE
        for f in world.fish:
            if not f.alive:
                bodies.drop(self, f)                 # a body rests on the floor after an absence
                continue
            m = mind_of(f, self.rng, world.time)
            young = m.young
            before = f.hunger
            if f.species.grazer or f.species.kind in SELF_FEEDING:
                grazed = min(grazed_total, f.hunger + rise)
                f.hunger = min(1.0, max(0.0, f.hunger + rise - grazed))
                f.gut += grazed
            else:
                f.hunger = min(1.0, f.hunger + rise * (1.0 - 0.4 * young))
            if young > 0.0:                          # picks microfauna all along
                f.hunger = min(f.hunger, max(before, 0.5))
            caves.reset(f, m, world.terrain)        # nobody is in a cave after an absence
            self._make_valid(world, f)
            m.food = None
            m.notice_at = None

    def _make_valid(self, world: World, f: Fish) -> None:
        terrain = world.terrain
        x, y = f.pos.x, f.pos.y
        if f.species.habitat != "water" or f.species.kind in ("snail", "star"):
            # crawlers re-find their surface from wherever they are (a snail on the glass stays)
            if f.species.habitat != "water":
                lo, hi = crawl.FROG_X if f.species.kind == "frog" else crawl.CRAB_LAND_X
                if not (lo <= x <= hi and y < terrain.water_top - 6.0):     # the crab walked home
                    f.pos = terrain.random_land_point(self.rng)
            elif not (terrain.in_water(x, y) and y > terrain.water_top + 6.0):
                f.pos = V(min(max(x, 40.0), C.WIDTH - 40.0), terrain.floor_y(x))
            f.vel = V()
            f.pitch = 0.0
            mind_of(f, self.rng, world.time).mode = ""
            return
        if f.species.bottom_dweller:
            if terrain.in_water(x, y) and terrain.clearance(x, y) >= 1.0:
                return
            x = min(max(x, 40.0), C.WIDTH - 40.0)
            f.pos = V(x, terrain.floor_y(x) - 6.0)
        else:
            if terrain.in_water(x, y) and terrain.clearance(x, y) >= 4.0 and y > terrain.water_top + 6.0:
                return
            f.pos = terrain.random_water_point(self.rng, terrain.water_top + 20.0)
        f.vel = V()
        f.pitch = 0.0

    def _make_room(self, dt: float) -> None:
        """Feeding fish that crowd each other ease apart, never into solids or out of the water."""
        room = self.flock.room
        if not room:
            return
        terrain = self.world.terrain
        for f, m in zip(self.fish, self.minds):
            push = room.get(f.id)
            if push is None or f.state != "feed":
                continue
            step = YIELD_SPEED * dt * (TURN_YIELD if f.id in self.rush.turns else 1.0)
            x, y = f.pos.x + push[0] * step, f.pos.y + push[1] * step
            top = min(f.pos.y, terrain.water_top + self.top_margin(m))
            if motion.free(terrain, x, y, top):
                f.pos.update(x, y)

    def _spread_depth(self, dt: float) -> None:
        """Animals that overlap on screen separate in depth, then depth is applied."""
        push = min(0.25 * dt, 0.02)
        for i, j in self.flock.overlaps:
            fa, fb = self.fish[i], self.fish[j]
            if abs(fa.depth - fb.depth) < 0.12:
                sign = 1.0 if (fa.depth, fa.id) > (fb.depth, fb.id) else -1.0
                ma, mb = self.minds[i], self.minds[j]
                ma.depth_bias = motion.clamp(ma.depth_bias + push * sign, -0.25, 0.25)
                mb.depth_bias = motion.clamp(mb.depth_bias - push * sign, -0.25, 0.25)
        keep = math.exp(-dt * 0.08)
        ease = min(1.0, dt * 0.7)
        box = self.world.terrain.wreck_box if self.has_wreck else None
        for f, m in zip(self.fish, self.minds):
            m.depth_bias *= keep
            if m.depth_target >= 0.99:      # stuck on the front glass
                goal = 1.0
            else:
                goal = motion.clamp(m.depth_target + m.depth_bias, 0.1, 0.95)
            front = f.depth >= C.PROP_DEPTH     # side of the wreck it was drawn on
            f.depth += (goal - f.depth) * ease
            # The wreck has no collision, so never swap sides while overlapping it.
            if box is not None and over_wreck(box, f.pos.x, f.pos.y, m.length * 0.5, m.half_h):
                if front:
                    f.depth = max(f.depth, C.PROP_DEPTH + PROP_MARGIN)
                else:
                    f.depth = min(f.depth, C.PROP_DEPTH - PROP_MARGIN)

    def top_margin(self, m: Mind) -> float:
        """Depth under the waterline (px) above which the body centre may not go."""
        return max(m.half_h + 1.5, MARINE_TOP) if self.marine else m.half_h + 1.5

    def _personal_space(self, dt: float) -> None:
        """Marine swimmers never sit on each other: overlapping silhouettes (plus a gap) ease apart."""
        idx = [i for i, (f, m) in enumerate(zip(self.fish, self.minds))
               if m.tune.style not in CRAWLERS and m.tune.style != "cleaner"
               and f.species.kind == "fish" and f.shelter < 0 and not m.cave_phase]
        n = len(idx)
        if n < 2:
            return
        terrain = self.world.terrain
        x = np.array([self.fish[i].pos.x for i in idx])
        y = np.array([self.fish[i].pos.y for i in idx])
        hl = np.array([self.minds[i].length * 0.5 for i in idx]) * 0.8
        hh = np.array([self.minds[i].half_h for i in idx])
        dx = x[:, None] - x[None, :]
        dy = y[:, None] - y[None, :]
        ux = dx / (hl[:, None] + hl[None, :] + SPACE_GAP)
        uy = dy / (hh[:, None] + hh[None, :] + SPACE_GAP)
        q = np.hypot(ux, uy)
        np.fill_diagonal(q, 9.0)
        hit = q < 1.0
        if not hit.any():
            return
        w = np.where(hit, (1.0 - q) / np.maximum(q, 0.05), 0.0)
        # exactly stacked: split along x by id
        order = np.sign(np.arange(n)[:, None] - np.arange(n)[None, :])
        px = (ux * w).sum(axis=1) + np.where(hit & (q < 0.05), order, 0.0).sum(axis=1)
        py = (uy * w).sum(axis=1)
        norm = np.maximum(np.hypot(px, py), 1.0)
        px, py = (px / norm).tolist(), (py / norm).tolist()
        mag = np.minimum(1.0, w.sum(axis=1)).tolist()
        for k, i in enumerate(idx):
            if not mag[k]:
                continue
            f, m = self.fish[i], self.minds[i]
            step = SPACE_SPEED * dt * min(1.0, mag[k] * 2.0)
            nx, ny = f.pos.x + px[k] * step, f.pos.y + py[k] * step * 0.6
            if motion.free(terrain, nx, ny, terrain.water_top + self.top_margin(m)):
                f.pos.update(nx, ny)
                if terrain.clearance(nx, ny) < m.half_h:
                    f.pos.update(nx - px[k] * step, ny - py[k] * step * 0.6)

    # ----------------------------------------------------------- shared drives
    def fleeing(self, m: Mind) -> bool:
        return m.flee_at <= self.now < m.flee_until

    def siphon_away(self, f: Fish) -> pygame.Vector2 | None:
        """Unit vector away from the siphon tube when it is too close."""
        siphon = self._siphon
        if siphon is None:
            world = self.world
            if not (world.tool == "siphon" and world.input.mouse_buttons[0]):
                return None
            siphon = (V(world.input.world_pos), SIPHON_RADIUS)
        tube, radius = siphon
        away = f.pos - tube
        if away.length_squared() >= (radius + 12.0) ** 2:
            return None
        if away.length_squared() < 1.0:
            away = V(-f.facing or 1.0, 0.0)
        away = away.normalize()
        terrain = self.world.terrain
        for turn in (0.0, 60.0, -60.0, 110.0, -110.0):
            d = away.rotate(turn)
            x, y = f.pos.x + d.x * 36.0, f.pos.y + d.y * 36.0
            if terrain.in_water(x, y) and terrain.clearance(x, y) >= 8.0:
                return d
        return away

    def seek_food(self, f: Fish, m: Mind, foods: list[Food],
                  scavenger: bool = False) -> Food | None:
        """The flake this animal is after, once it has noticed the food.

        ``scavenger``: shrimp pick at leftovers even when they are not hungry.
        """
        full = f.hunger <= FULL and not scavenger
        if full or not foods:
            m.food = None
            if full or not (self.food_water or self.food_settled):
                if m.notice_at is not None and self.now > m.notice_at:
                    m.notice_at = None
            return None
        if m.notice_at is None:
            m.notice_at = self.now + senses.notice_delay(f, foods[0].pos, self.rng)
        if self.now < m.notice_at:
            return None
        food = m.food
        if food is None or food.eaten or self.now >= m.retarget_at:
            food = m.food = senses.pick_food(f, foods, self.feeders)
            m.retarget_at = self.now + self.rng.uniform(0.25, 0.6)
        return food

    def mouth(self, f: Fish) -> tuple[float, float]:
        half = f.length_px * 0.5
        return (f.pos.x + f.facing * math.cos(f.pitch) * half,
                f.pos.y + math.sin(f.pitch) * half)

    def try_bite(self, f: Fish, m: Mind, food: Food) -> bool:
        if food.eaten:
            return False
        mx, my = self.mouth(f)
        dx, dy = food.pos.x - mx, food.pos.y - my
        d2 = dx * dx + dy * dy
        reach = BITE_PX + food.size * 0.5
        if d2 < 20.0 * 20.0:
            f.mouth_open = max(f.mouth_open, 0.5)
        if d2 > reach * reach or self.now < m.bite_at:
            return False
        if food.floating and self.rng.random() < MISS_CHANCE:
            m.bite_at = self.now + self.rng.uniform(0.3, 0.7)     # snapped and missed
            m.food = None
            f.mouth_open = 1.0
            return False
        self._swallow(f, m, food)
        return True

    def _swallow(self, f: Fish, m: Mind, food: Food) -> None:
        food.eaten = True
        m.food = None
        self.rush.turns.pop(f.id, None)
        # Chews before the next one; the less hungry, the longer.
        m.bite_at = self.now + self.rng.uniform(1.2, 3.0) * (1.6 - f.hunger)
        f.hunger = max(0.0, f.hunger - FLAKE_HUNGER)
        f.gut += FLAKE_HUNGER
        f.mouth_open = 1.0
        self.world.events.emit(E.FOOD_EATEN, pos=V(food.pos), fish_id=f.id)

    def _timelapse_feeding(self, dt: float) -> None:
        """At high game speed the flakes change faster than anyone can swim to
        them, so the hungriest animal that could reach each one simply eats it."""
        chance = 1.0 - math.exp(-dt / TIMELAPSE_BITE)
        limit = self.world.terrain.water_top + 0.75 * senses.column(self.world.terrain)
        for food in self.food_water + self.food_settled:
            if self.rng.random() >= chance:
                continue
            on_bottom = food.settled and food.pos.y >= limit
            best, best_hunger = None, FULL
            for f, m in zip(self.fish, self.minds):
                sp = f.species
                if (f.hunger <= best_hunger or sp.grazer and not sp.bottom_dweller
                        or sp.kind in ("snail", "frog", "crab", "star")):
                    continue
                if on_bottom != sp.bottom_dweller:
                    continue
                if not on_bottom and food.seed % BOTTOM_SHARE == 0:    # drifts past, sinks
                    continue
                best, best_hunger = (f, m), f.hunger
            if best is not None:
                self._swallow(best[0], best[1], food)

    def swim(self, f: Fish, m: Mind, dt: float, desired: pygame.Vector2, speed: float,
             state: str, *, response: float | None = None, surface_ok: bool = False,
             current: float = 0.25, avoid: bool = True, face: float | None = None,
             pitch: float | None = None, pitch_limit: float = 0.5,
             beat: float = 1.0) -> None:
        """Turn a desired direction and speed into safe motion and animation."""
        world = self.world
        terrain = world.terrain
        away = self.siphon_away(f)
        if away is not None:
            desired = away.copy()
            speed = max(speed, m.cruise * 2.5, 60.0)
            face, avoid, response = None, True, 14.0
        elif desired.length_squared() > 1e-9:
            desired = desired.normalize() * max(speed, 1e-3)
        if avoid:
            desired = motion.avoid(terrain, f, desired, max(speed, 8.0), m.tune.look,
                                   m.half_h, m.length, surface_ok)
        if desired.length_squared() > 1e-9:
            desired.scale_to_length(speed)
        if current > 0.0:
            desired += world.current(f.pos.x, f.pos.y) * current
        rate = m.tune.response if response is None else response
        f.vel += (desired - f.vel) * min(1.0, rate * dt)
        top = terrain.water_top + (1.0 if surface_ok else self.top_margin(m))
        motion.move_safe(terrain, f, dt, top)
        f.state = state
        motion.animate(f, dt, m.burst, beat, face, pitch, pitch_limit)
