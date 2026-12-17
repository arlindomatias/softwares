"""Render module: water, light and glass layers react to world state without changing it."""

import numpy as np
import pygame
import pytest

from aquarium.core import config as C
from aquarium.core import events as E
from aquarium.core import layers as Z
from aquarium.core.protocols import Module
from aquarium.core.world import World
from aquarium.render import build


@pytest.fixture(autouse=True, scope="module")
def _display_alive():
    """test_core's run() calls pygame.quit(); bring pygame and the display back if so."""
    if not pygame.get_init() or pygame.display.get_surface() is None:
        pygame.init()
        pygame.display.set_mode((1280, 720))
    yield

V = pygame.Vector2
EXPECTED = {Z.ROOM, Z.WATER_BACK, Z.CAUSTICS, Z.WATER_FRONT, Z.SURFACE, Z.MIST, Z.LIGHTING, Z.GLASS}


def fresh():
    world = World(seed=1)
    return world, build(world)


@pytest.fixture(scope="module")
def built():
    return fresh()


def gray():
    s = pygame.Surface((C.WIDTH, C.HEIGHT))
    s.fill((120, 130, 125))
    return s


def full_frame(mod, world, base=None, settle=4):
    """Draw a few frames: the light map and glass film refresh lazily over several frames."""
    for _ in range(settle):
        s = base.copy() if base is not None else gray()
        for l in sorted(mod.layers, key=lambda l: l.z):
            l.draw(s, world)
    return s


def mean_rgb(s):
    return np.asarray(pygame.surfarray.array3d(s), dtype=np.float32).mean()


def world_snap(world):
    w = world.water
    return ([(f.pos.x, f.pos.y, f.depth, f.hunger) for f in world.fish], len(world.food),
            len(world.waste), world.wetness, world.light, world.time, w.turbidity, w.tannin,
            w.temperature, float(w.glass_algae.sum()))


def test_module_shape(built):
    _, mod = built
    assert isinstance(mod, Module) and mod.systems
    zs = {l.z for l in mod.layers}
    assert EXPECTED <= zs
    assert all(isinstance(l.z, int) for l in mod.layers)


def test_draw_does_not_change_world(built):
    world, mod = built
    for _ in range(30):
        world.advance_clock(1 / 60)
        for s in mod.systems:
            s.update(world, 1 / 60)
    before = world_snap(world)
    full_frame(mod, world)
    assert world_snap(world) == before


def test_zero_dt_changes_nothing():
    world, mod = fresh()
    for _ in range(10):
        for s in mod.systems:
            s.update(world, 1 / 60)
    a = pygame.image.tobytes(full_frame(mod, world), "RGB")
    for s in mod.systems:
        s.update(world, 0.0)
    assert pygame.image.tobytes(full_frame(mod, world), "RGB") == a


def test_night_is_darker_than_day():
    world, mod = fresh()
    world.light = 1.0
    day = mean_rgb(full_frame(mod, world))
    world.light = 0.0
    night = mean_rgb(full_frame(mod, world))
    assert night < day * 0.8


def test_light_changes_are_monotonic():
    world, mod = fresh()
    levels = []
    for light in (0.0, 0.25, 0.5, 0.75, 1.0):
        world.light = light
        levels.append(mean_rgb(full_frame(mod, world)))
    assert levels == sorted(levels)


def test_glass_algae_is_visible():
    world, mod = fresh()
    clean = full_frame(mod, world)
    world.water.glass_algae[:] = 0.0
    world.water.glass_algae[40:60, 40:90] = 1.0   # a heavy patch low on the glass
    world.time += 0.5                             # the glass film refreshes every 0.25 s
    dirty = full_frame(mod, world)
    x0, x1 = 40 * C.ALGAE_CELL, 90 * C.ALGAE_CELL
    y0, y1 = 40 * C.ALGAE_CELL, 60 * C.ALGAE_CELL
    a = np.asarray(pygame.surfarray.array3d(clean))[x0:x1, y0:y1].astype(np.float32)
    b = np.asarray(pygame.surfarray.array3d(dirty))[x0:x1, y0:y1].astype(np.float32)
    assert np.abs(a - b).mean() > 3.0
    # far from the patch nothing changes much
    far = (slice(0, 100), slice(300, 400))
    aa = np.asarray(pygame.surfarray.array3d(clean))[far].astype(np.float32)
    bb = np.asarray(pygame.surfarray.array3d(dirty))[far].astype(np.float32)
    assert np.abs(aa - bb).mean() < 3.0


def test_turbid_water_looks_different():
    world, mod = fresh()
    world.water.turbidity = 0.02
    clear = full_frame(mod, world)
    world.water.turbidity = 0.9
    world.time += 0.5
    murky = full_frame(mod, world)
    region = (slice(300, 900), slice(300, 600))
    a = np.asarray(pygame.surfarray.array3d(clear))[region].astype(np.float32)
    b = np.asarray(pygame.surfarray.array3d(murky))[region].astype(np.float32)
    assert np.abs(a - b).mean() > 2.0


def test_events_are_accepted_and_change_picture():
    world, mod = fresh()
    base = pygame.image.tobytes(full_frame(mod, world), "RGB")
    world.events.emit(E.MIST, pos=V(300, 90))
    world.events.emit(E.FEED, pos=V(900, C.WATER_TOP), amount=16)
    world.events.emit(E.SIPHON, pos=V(700, 500), radius=30.0)
    world.events.emit(E.WATER_CHANGE, fraction=0.25)
    world.events.emit(E.SPLASH, pos=V(800, C.WATER_TOP), size=6.0)
    world.events.emit(E.SURFACE_GULP, pos=V(1000, C.WATER_TOP))
    for _ in range(30):
        world.advance_clock(1 / 60)
        for s in mod.systems:
            s.update(world, 1 / 60)
    assert pygame.image.tobytes(full_frame(mod, world), "RGB") != base


def test_animation_moves_over_time():
    world, mod = fresh()
    a = pygame.image.tobytes(full_frame(mod, world), "RGB")
    for _ in range(90):
        world.advance_clock(1 / 60)
        for s in mod.systems:
            s.update(world, 1 / 60)
    assert pygame.image.tobytes(full_frame(mod, world), "RGB") != a


def test_big_time_steps_stay_stable():
    world, mod = fresh()
    world.speed = 60.0
    for _ in range(60):
        world.advance_clock(1.0)
        for s in mod.systems:
            s.update(world, 1.0)
        full_frame(mod, world)


def test_water_tint_below_surface_differs_from_air():
    world, mod = fresh()
    s = full_frame(mod, world)
    air = np.array(s.get_at((900, 40))[:3], dtype=np.int32)
    water = np.array(s.get_at((900, 500))[:3], dtype=np.int32)
    assert np.abs(air - water).sum() > 20


# --------------------------------------------------------------------------- whole game
slow = getattr(pytest.mark, "slow")


@slow
def test_full_game_mean_frame_time_under_60fps_budget():
    """Run the whole game headless for 300 frames in a subprocess (it calls pygame.quit)."""
    import os
    import re
    import subprocess
    import sys
    import time
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    t0 = time.perf_counter()
    acc = 0
    for i in range(2_000_000):
        acc += i * i
    calib = time.perf_counter() - t0
    if calib > 0.6:   # a normal machine needs ~0.15 s
        pytest.skip(f"machine too slow for a timing test (calibration {calib:.2f}s)")
    env = dict(os.environ, PYTHONPATH=str(root / "src"), SDL_VIDEODRIVER="dummy",
               SDL_AUDIODRIVER="dummy")
    out = subprocess.run([sys.executable, str(root / "run.py"), "--headless", "--seconds", "5",
                          "--strict", "--report"], cwd=root, env=env, capture_output=True,
                         text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]
    m = re.search(r"frames (\d+)\s+mean ([\d.]+) ms", out.stdout)
    assert m, out.stdout
    assert int(m.group(1)) >= 300
    assert float(m.group(2)) < 16.7
