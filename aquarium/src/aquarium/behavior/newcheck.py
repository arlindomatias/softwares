"""Headless checks of the milestone 2 species (snail, betta, ram, pencilfish, crab, frog).

Run from the project folder:
    PYTHONPATH=src python -m aquarium.behavior.newcheck [--minutes 15] [--seed N]

Steps the behaviour module with every new species stocked next to the default tank and
checks positions over a long run (land animals above the water and on the land, crab back on
land, snail on a surface, betta near the surface, rams just above the sand), then prints the
numbers and the behaviour time per frame. Exit status 1 if any check fails.
"""

from __future__ import annotations

import argparse
import math
import os
import sys
import time
from collections import Counter, defaultdict

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from ..core.world import World
from . import build, crawl

STOCK = [("panda_cory", 1), ("nerite_snail", 3), ("betta", 1), ("ramirezi", 2), ("pencilfish", 6),
         ("red_devil_crab", 2), ("dart_frog", 2),
         ("amano_shrimp", 3), ("java_loach", 4), ("glass_catfish", 5), ("goldstripe_rasbora", 6)]
DT = 0.05


def run(minutes: float, seed: int) -> int:
    pygame.init()
    pygame.display.set_mode((1280, 720))
    world = World(seed=seed)
    world.lights_override = True
    behavior = build(world).systems[0]
    for sid, n in STOCK:
        for _ in range(n):
            world.add_animal(sid)
    terrain, geo = world.terrain, behavior.geo
    top = terrain.water_top
    bad: Counter = Counter()
    modes: dict = defaultdict(Counter)
    series: dict = defaultdict(list)
    cpu = 0.0
    steps = int(minutes * 60 / DT)
    cave_time: dict = defaultdict(lambda: [0, 0, 0, 0])      # species -> [day in, day n, night in, night n]
    max_occ: Counter = Counter()
    for i in range(steps):
        world.lights_override = i < steps // 2                  # first half day, second half night
        world.advance_clock(DT)
        c0 = time.thread_time()
        behavior.update(world, DT)
        cpu += time.thread_time() - c0
        if i % 2:
            continue
        occ: Counter = Counter()
        for f in world.fish:
            sid, m = f.species.id, f.memory["mind"]
            x, y = f.pos.x, f.pos.y
            k = 0 if world.lights_override else 2
            cave_time[sid][k] += f.shelter >= 0
            cave_time[sid][k + 1] += 1
            if f.shelter >= 0:
                occ[f.shelter] += 1
                bad["sheltered outside its interior"] += not terrain.in_cave(
                    terrain.caves[f.shelter], x, y)
            elif m.cave_phase == "stay" and terrain.cave_at(x, y) is not None:
                bad["inside a hollow but not sheltered"] += 1
            if not (math.isfinite(x) and math.isfinite(y)):
                bad["not finite: " + sid] += 1
                continue
            modes[sid][m.mode or "-"] += 1
            if f.shelter >= 0 or m.cave_phase:
                continue                                # cave visits have their own checks
            if sid == "dart_frog":
                ground = crawl.stand_y(geo.land_surface, x, m.half_h)[0]
                bad["frog in the water"] += y > top - 6.0
                bad["frog off the land"] += not (crawl.FROG_X[0] - 1 <= x <= crawl.FROG_X[1] + 1)
                bad["frog floating"] += m.mode != "hop" and abs(y - ground) > 2.0
            elif sid == "red_devil_crab":
                ground = crawl.stand_y(geo.crab_surface, x, m.half_h)[0]
                bad["crab off its surface"] += abs(y - ground) > 14.0
                series["crab under water"].append(float(x > crawl.CRAB_LAND_X[1] + 4.0))
            elif sid == "nerite_snail":
                near = min(geo.floor_surface(x + d) for d in range(-100, 101, 10))   # walls and ledges
                bad["snail above the water"] += y <= top
                if m.mode == "floor" and y < near - 35.0:
                    bad["snail floating over the floor"] += 1
                    if os.environ.get("DEBUG_SNAIL"):
                        print("float", round(x), round(y), round(near), [round(geo.floor_surface(x + d)) for d in range(-40, 41, 20)])
                bad["snail in the sand"] += m.mode == "floor" and y > geo.floor_surface(x) + 6.0
                bad["snail off the glass area"] += m.mode == "glass" and not (
                    top < y <= terrain.substrate_y(x) and 0 < x < 1280)
                series["snail on a surface"].append(float(m.mode != ""))
            elif sid == "betta":
                series["betta depth (0 surface .. 1 sand)"].append(
                    (y - top) / (650.0 - top))
            elif sid == "ramirezi":
                series["ram height above the sand, px"].append(geo.floor_surface(x) - y)
            elif sid == "pencilfish":
                series["pencilfish depth"].append((y - top) / (650.0 - top))
            if f.species.habitat == "water" and f.species.kind != "snail":
                if terrain.solid(x, y):
                    bad["solid: " + sid] += 1
                    if os.environ.get("DEBUG_SOLID") and bad["solid: " + sid] < 4:
                        print("solid", sid, round(x), round(y), m.mode, m.cave_phase)
        for cid, n in occ.items():
            max_occ[cid] = max(max_occ[cid], n)
    print("  cave use (fraction of time inside, day / night):")
    for sid, (di, dn, ni, nn) in sorted(cave_time.items()):
        print(f"    {sid:18s} {di / max(dn, 1):.3f} / {ni / max(nn, 1):.3f}")
    print("  max occupancy per cave id:", dict(sorted(max_occ.items())))
    end_x = [f.pos.x for f in world.fish if f.species.id == "red_devil_crab"]
    print(f"{minutes:g} simulated minutes, seed {seed}, {len(world.fish)} animals, "
          f"behaviour {cpu / steps * 1000:.2f} ms/frame (budget 2)")
    for sid, count in modes.items():
        if sid in {s for s, _ in STOCK}:
            print(f"  {sid:15s}", dict(count))
    for name, values in series.items():
        print(f"  {name}: mean {sum(values) / len(values):.2f}  "
              f"min {min(values):.2f}  max {max(values):.2f}")
    print("  crab x at the end:", [round(x) for x in end_x])
    failed = {k: int(v) for k, v in bad.items() if v}
    if cpu / steps * 1000 > 2.0:
        failed["over the 2 ms budget"] = 1
    print("FAILED:" if failed else "all checks passed", failed or "")
    return 1 if failed else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=15.0)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    sys.exit(run(a.minutes, a.seed))
