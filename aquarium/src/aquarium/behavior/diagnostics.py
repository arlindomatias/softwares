"""Headless behaviour check: several simulated minutes with scripted events.

Run from the project folder:
    PYTHONPATH=src python -m aquarium.behavior.diagnostics [--seed N]
"""

from __future__ import annotations

import argparse
import math
import os
import time
from collections import Counter, defaultdict

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from ..core import config as C
from ..core import events as E
from ..core.world import World
from . import build
from .brain import over_wreck

DT = 1.0 / C.FPS


class Probe:
    """Steps behaviour (and ecosystem food physics) and checks invariants."""

    def __init__(self, seed: int) -> None:
        self.world = World(seed=seed)
        self.systems = []
        try:
            from .. import ecosystem    # optional: real food physics
            self.systems += ecosystem.build(self.world).systems
        except Exception as exc:        # noqa: BLE001 - another agent's module
            print("ecosystem unavailable:", exc)
        self.behavior = build(self.world).systems[0]
        self.systems.append(self.behavior)
        self.violations: Counter = Counter()
        self.counts: Counter = Counter()
        self.times: list[float] = []
        self.cpu = 0.0                 # thread CPU seconds spent in behaviour
        for name in (E.FOOD_EATEN, E.STARTLED, E.SURFACE_GULP):
            self.world.events.on(name, lambda _n=name, **kw: self._event(_n, **kw))

    def _event(self, name: str, **kw) -> None:
        self.counts[name] += 1
        if name == E.FOOD_EATEN:
            eater = next((f for f in self.world.fish if f.id == kw["fish_id"]), None)
            if eater is not None:
                self.counts["eaten:" + eater.species.id] += 1

    def check_wreck(self, depths: list[float]) -> None:
        """No animal may swap sides of the shipwreck while overlapping it."""
        for f, before in zip(self.world.fish, depths):
            half_w = f.length_px * 0.5
            half_h = half_w * f.species.body_ratio
            if (over_wreck(self.world.terrain.wreck_box, f.pos.x, f.pos.y, half_w, half_h)
                    and (before >= C.PROP_DEPTH) != (f.depth >= C.PROP_DEPTH)):
                self.violations["wreck crossing:" + f.species.id] += 1

    def run(self, seconds: float, sample=None) -> None:
        world = self.world
        terrain = world.terrain
        for i in range(int(seconds * C.FPS)):
            depths = [f.depth for f in world.fish]
            world.advance_clock(DT)
            for s in self.systems:
                t0, c0 = time.perf_counter(), time.thread_time()
                s.update(world, DT)
                if s is self.behavior:
                    self.cpu += time.thread_time() - c0
                    self.times.append((time.perf_counter() - t0) * 1e3)
            self.check_wreck(depths)
            for f in world.fish:
                x, y = f.pos.x, f.pos.y
                if not (math.isfinite(x) and math.isfinite(y)):
                    self.violations["nan"] += 1
                    continue
                sid = f.species.id
                if terrain.solid(x, y):
                    self.violations["solid:" + sid] += 1
                if y <= terrain.water_top and f.state != "gulp":
                    self.violations["above water:" + sid] += 1
                if not (0.0 <= f.depth <= 1.0 and -1.0 <= f.facing <= 1.0 and abs(f.pitch) <= 0.91):
                    self.violations["field range:" + sid] += 1
            if sample and i % 30 == 0:
                sample(world)


def spread(world: World, sid: str) -> float:
    """Mean distance of a species to its centroid, px."""
    pts = [f.pos for f in world.fish if f.species.id == sid]
    c = sum(pts, pygame.Vector2()) / len(pts)
    return sum(p.distance_to(c) for p in pts) / len(pts)


def mean(values) -> float:
    values = list(values)
    return sum(values) / len(values) if values else float("nan")


def surface_gap(world: World, f) -> float:
    """Vertical distance from the belly to the nearest surface below."""
    y = f.pos.y
    while y < C.HEIGHT and not world.terrain.solid(f.pos.x, y):
        y += 1.0
    return y - f.pos.y - f.length_px * f.species.body_ratio * 0.5


def feeding_balance(seed: int, days: int = 3) -> None:
    """Two pinches of 16 flakes a day at x60: does the tank stay fed?"""
    p = Probe(seed)
    w = p.world
    w.speed = 60.0
    dt = w.speed / C.FPS
    fed: set = set()
    means = []
    print(f"== {days} days at x{w.speed:g}, 16 flakes at 09:00 and 17:00")
    while w.sim_minutes < (days * 24 + 10) * 60:
        for hour in (9, 17):
            key = (w.day, hour)
            if key not in fed and hour <= w.hour < hour + 1:
                fed.add(key)
                w.events.emit(E.FEED, pos=pygame.Vector2(950, 182), amount=16)
        depths = [f.depth for f in w.fish]
        w.advance_clock(dt)
        for s in p.systems:
            s.update(w, dt)
        p.check_wreck(depths)
        means.append(mean(f.hunger for f in w.fish))
        for f in w.fish:
            if w.terrain.solid(*f.pos) or f.pos.y <= w.terrain.water_top and f.state != "gulp":
                p.violations["balance:" + f.species.id] += 1
    by = defaultdict(list)
    for f in w.fish:
        by[f.species.id].append(f.hunger)
    print(f"  mean hunger: average {mean(means):.2f}, max {max(means):.2f}, end {means[-1]:.2f}"
          f"  (target < ~0.6); feeds {len(fed)}, flakes eaten {p.counts[E.FOOD_EATEN]},"
          f" uneaten {len(w.food)}")
    print("  end hunger:", {k: round(mean(v), 2) for k, v in by.items()})
    print("  violations:", dict(p.violations) or "none")


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("--seed", type=int, default=0)
    seed = args.parse_args().seed
    pygame.init()
    pygame.display.set_mode((C.WIDTH, C.HEIGHT))
    p = Probe(seed)
    w = p.world

    stats: dict = defaultdict(list)
    states: dict = defaultdict(Counter)

    xs: dict = defaultdict(list)

    wreck: dict = defaultdict(Counter)
    visitors: dict = defaultdict(set)

    def calm(world):
        for f in world.fish:
            xs[f.species.id].append(f.pos.x)
            sid = f.species.id
            wreck[sid]["all"] += 1
            half_w = f.length_px * 0.5
            if abs(f.pos.x - 760.0) < 40.0 and f.pos.y < 560.0 and f.species.kind == "fish":
                wreck[sid]["bubbles"] += 1
            if over_wreck(world.terrain.wreck_box, f.pos.x, f.pos.y, half_w, half_w * f.species.body_ratio):
                wreck[sid]["front" if f.depth >= C.PROP_DEPTH else "behind"] += 1
                visitors[sid].add(f.id)
        for sid in ("neon_tetra", "harlequin_rasbora"):
            stats[sid].append(spread(world, sid))
            stats["speed:" + sid].append(mean(f.vel.length() / f.length_px
                                             for f in world.fish if f.species.id == sid))
        for f in world.fish:
            sid = f.species.id
            states[sid][f.state] += 1
            if sid in ("panda_cory", "cherry_shrimp") and f.state != "gulp":
                stats["gap:" + sid].append(surface_gap(world, f))

    p.run(300, calm)
    print(f"== 5 min calm day (seed {seed})")
    for sid in ("neon_tetra", "harlequin_rasbora"):
        v = sorted(stats[sid])
        print(f"  {sid}: school spread median {v[len(v) // 2]:.0f} px, p95 "
              f"{v[int(.95 * len(v))]:.0f} px, mean speed {mean(stats['speed:' + sid]):.2f} BL/s")
    for sid in ("panda_cory", "cherry_shrimp"):
        g = sorted(stats["gap:" + sid])
        print(f"  {sid}: belly-to-surface gap median {g[len(g) // 2]:.1f} px, "
              f"p95 {g[int(.95 * len(g))]:.1f} px")
    for sid, c in states.items():
        tot = sum(c.values())
        print(f"  {sid}: " + ", ".join(f"{k} {100 * n / tot:.0f}%" for k, n in c.most_common()))
    print(f"  surface gulps: {p.counts[E.SURFACE_GULP]}")
    for sid, c in wreck.items():
        print(f"  {sid}: over the wreck {100 * c['behind'] / c['all']:.0f}% behind, "
              f"{100 * c['front'] / c['all']:.0f}% in front, {len(visitors[sid])} individuals, "
              f"in bubble column {100 * c['bubbles'] / c['all']:.1f}%")
    for sid, v in xs.items():
        print(f"  {sid}: x {min(v):.0f}..{max(v):.0f}, time left of x=640: "
              f"{100 * sum(x < 640 for x in v) / len(v):.0f}%")

    for f in w.fish:
        f.hunger = 0.6
    print("== feeding (3 pinches of 12 flakes)")
    for x in (750, 950, 1100):
        w.events.emit(E.FEED, pos=pygame.Vector2(x, 182), amount=12)
    for t in (3, 10, 30, 90, 200):
        p.run(t - p.counts["_t"])
        p.counts["_t"] = t
        print(f"  after {t:>3} s: eaten {p.counts[E.FOOD_EATEN]:>2}, flakes left {len(w.food)}"
              f" (settled {sum(x.settled for x in w.food)})")
    print("  by species:", {k[6:]: v for k, v in p.counts.items() if k.startswith("eaten:")})

    print("== tap")
    tap = pygame.Vector2(mean(f.pos.x for f in w.fish if f.species.id == "neon_tetra"),
                         mean(f.pos.y for f in w.fish if f.species.id == "neon_tetra"))
    near = [f for f in w.fish if f.pos.distance_to(tap) < 330]
    before = {f.id: f.pos.distance_to(tap) for f in near}
    start = p.counts[E.STARTLED]
    w.events.emit(E.TAP_GLASS, pos=tap, strength=1.0)
    p.run(0.15)
    shrimp = [f for f in near if f.species.kind == "shrimp"]
    p.run(0.35)
    moved = [f.pos.distance_to(tap) - before[f.id] for f in near]
    print(f"  {len(near)} animals near, startled {p.counts[E.STARTLED] - start}, shrimp {len(shrimp)};"
          f" mean distance gained in 0.5 s {mean(moved):.0f} px")
    w.events.emit(E.TAP_GLASS, pos=tap, strength=1.0)
    p.run(1.0)
    w.events.emit(E.TAP_GLASS, pos=tap, strength=1.0)
    p.run(5.0)
    hiding = sum(1 for f in w.fish if f.memory["mind"].hide_until > w.time)
    print(f"  after 3 taps: {hiding} hiding, their mean depth "
          f"{mean(f.depth for f in w.fish if f.memory['mind'].hide_until > w.time):.2f}")
    p.run(20.0)

    print("== siphon held for 3 s")
    victim = next(f for f in w.fish if f.species.id == "honey_gourami")
    tube = pygame.Vector2(victim.pos.x + 10, victim.pos.y)
    for _ in range(3 * C.FPS):
        w.events.emit(E.SIPHON, pos=tube, radius=30.0)
        p.run(DT)
    close = min(w.fish, key=lambda f: f.pos.distance_to(tube))
    print(f"  nearest animal to the tube: {close.pos.distance_to(tube):.0f} px "
          f"({close.species.id}, {close.state}); within 60 px: "
          f"{sum(f.pos.distance_to(tube) < 60 for f in w.fish)}")

    print("== night")
    w.lights_override = False
    p.run(60)
    nstates: dict = defaultdict(Counter)
    nspeed: dict = defaultdict(list)

    def night(world):
        for f in world.fish:
            nstates[f.species.id][f.state] += 1
            nspeed[f.species.id].append(f.vel.length())

    p.run(60, night)
    for sid, c in nstates.items():
        tot = sum(c.values())
        print(f"  {sid}: mean speed {mean(nspeed[sid]):.1f} px/s, "
              + ", ".join(f"{k} {100 * n / tot:.0f}%" for k, n in c.most_common(3)))
    w.lights_override = True
    p.run(20)
    print(f"  back to light: resting {sum(f.state == 'rest' for f in w.fish)} / {len(w.fish)}")

    print("== fast forward (dt = 1/6 s, 2 min)")
    for _ in range(720):
        depths = [f.depth for f in w.fish]
        w.advance_clock(1 / 6)
        for s in p.systems:
            s.update(w, 1 / 6)
        p.check_wreck(depths)
        for f in w.fish:
            if w.terrain.solid(*f.pos):
                p.violations["solid fast:" + f.species.id] += 1

    feeding_balance(seed)

    ts = sorted(p.times)
    print(f"== behaviour update: mean {mean(ts):.3f} ms, p95 {ts[int(.95 * len(ts))]:.3f} ms, "
          f"max {ts[-1]:.2f} ms over {len(ts)} frames; CPU {p.cpu / len(ts) * 1e3:.3f} ms/frame")
    print("== violations:", dict(p.violations) or "none")


if __name__ == "__main__":
    main()
