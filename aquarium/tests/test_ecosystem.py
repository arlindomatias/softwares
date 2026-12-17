"""Ecosystem module: food, waste, algae, water chemistry, wetness, fish health."""

import math

import numpy as np
import pygame
import pytest

from aquarium.core import config as C
from aquarium.core import events as E
from aquarium.core import layers as Z
from aquarium.core.protocols import Module
from aquarium.core.world import Waste, World
from aquarium.ecosystem import build


@pytest.fixture(autouse=True, scope="module")
def _display_alive():
    """test_core's run() calls pygame.quit(); bring pygame and the display back if so."""
    if not pygame.get_init() or pygame.display.get_surface() is None:
        pygame.init()
        pygame.display.set_mode((1280, 720))
    yield

V = pygame.Vector2
DT = 1 / 60


def step(world, mod, n, dt=DT):
    for _ in range(n):
        world.advance_clock(dt)
        for s in mod.systems:
            s.update(world, dt)


def snap(world):
    w = world.water
    return (len(world.food), len(world.waste), w.nitrate, w.ammonia, w.turbidity,
            float(w.glass_algae.sum()), world.wetness, [f.health for f in world.fish])


@pytest.fixture
def eco(world):
    return world, build(world)


def test_build_and_layers(eco):
    world, mod = eco
    assert isinstance(mod, Module) and mod.systems
    zs = {l.z for l in mod.layers}
    assert Z.FOOD in zs and Z.BOTTOM_PARTICLES in zs
    for l in mod.layers:
        assert isinstance(l.z, int)


def test_draw_does_not_change_world(eco):
    world, mod = eco
    world.events.emit(E.FEED, pos=V(900, 200), amount=12)
    step(world, mod, 120)
    before = snap(world)
    pos = [(f.pos.x, f.pos.y) for f in world.food]
    screen = pygame.display.get_surface()
    for l in mod.layers:
        l.draw(screen, world)
    assert snap(world) == before
    assert [(f.pos.x, f.pos.y) for f in world.food] == pos


def test_zero_dt_changes_nothing(eco):
    world, mod = eco
    world.events.emit(E.FEED, pos=V(900, 200), amount=12)
    step(world, mod, 60)
    before = snap(world)
    for s in mod.systems:
        s.update(world, 0.0)
    assert snap(world) == before


def test_feed_adds_requested_flakes_and_they_settle(eco):
    world, mod = eco
    world.events.emit(E.FEED, pos=V(1000, C.WATER_TOP), amount=12)
    assert len(world.food) == 12
    step(world, mod, 60 * 90)
    for fd in world.food:
        assert math.isfinite(fd.pos.x) and math.isfinite(fd.pos.y)
        assert fd.pos.y >= C.WATER_TOP - 5
        assert fd.pos.y <= world.terrain.floor_y(fd.pos.x) + 6
    assert any(fd.settled for fd in world.food)


def test_food_sinks_downward(eco):
    world, mod = eco
    world.events.emit(E.FEED, pos=V(1000, C.WATER_TOP), amount=8)
    y0 = sum(f.pos.y for f in world.food) / 8
    step(world, mod, 60 * 20)
    y1 = sum(f.pos.y for f in world.food) / len(world.food)
    assert y1 > y0


def test_scrub_is_local(eco):
    world, mod = eco
    g = world.water.glass_algae
    g[:] = 0.8
    cell = C.ALGAE_CELL
    cx, cy = 640, 400
    far = (int(cy // cell), int(100 // cell))
    mid = (int(cy // cell), int(cx // cell))
    world.events.emit(E.SCRUB, pos=V(cx, cy), radius=40.0)
    assert g[mid] < 0.8
    assert g[far] == pytest.approx(0.8)
    assert g.min() >= 0.0


def test_siphon_removes_nearby_waste_only(eco):
    world, mod = eco
    floor = world.terrain.floor_y(600)
    near = [Waste(pos=V(600 + i, floor - 2), vel=V(0, 0), settled=True, seed=i) for i in range(5)]
    far = [Waste(pos=V(1100 + i, world.terrain.floor_y(1100) - 2), vel=V(0, 0), settled=True, seed=i)
           for i in range(5)]
    world.waste.extend(near + far)
    world.events.emit(E.SIPHON, pos=V(602, floor), radius=30.0)
    step(world, mod, 60 * 3)
    assert not any(w in world.waste for w in near)
    assert all(w in world.waste for w in far)


def test_water_change_halves_nitrate(eco):
    world, mod = eco
    world.water.nitrate = 40.0
    world.events.emit(E.WATER_CHANGE, fraction=0.5)
    assert world.water.nitrate == pytest.approx(20.0, rel=0.02)


def test_mist_wets_the_land(eco):
    world, mod = eco
    world.wetness = 0.1
    world.events.emit(E.MIST, pos=V(200, 100))
    assert world.wetness > 0.1
    w = world.wetness
    step(world, mod, 60 * 120)
    assert world.wetness < w  # dries again


def test_algae_grows_with_light_not_in_dark():
    dark = World(seed=1)
    dark.lights_override = False
    dark.light = 0.0
    dark.water.glass_algae[:] = 0.0
    lit = World(seed=1)
    lit.lights_override = True
    lit.light = 1.0
    lit.water.glass_algae[:] = 0.0
    # Same clock hour so the only difference is the lamp.
    for w_ in (dark, lit):
        w_.sim_minutes = 12 * 60
    md, ml = build(dark), build(lit)
    for _ in range(300):
        for w_, m in ((dark, md), (lit, ml)):
            w_.sim_minutes = 12 * 60  # pin the hour: only the lamp differs
            for s in m.systems:
                s.update(w_, 1.0)  # 1 s step, 1 sim min each
    assert lit.water.glass_algae.mean() > 0.0
    assert dark.water.glass_algae.mean() <= lit.water.glass_algae.mean()
    assert dark.water.glass_algae.mean() < 0.5 * lit.water.glass_algae.mean() + 1e-9


def test_seven_days_stay_in_realistic_ranges(world):
    mod = build(world)
    world.events.emit(E.FEED, pos=V(900, C.WATER_TOP), amount=16)
    dt = 1.0 / world.minutes_per_second            # one simulated minute per step
    steps = 7 * 24 * 60
    for i in range(steps):
        world.advance_clock(dt)
        for s in mod.systems:
            s.update(world, dt)
        if i % 5000 == 0 and i:
            world.events.emit(E.FEED, pos=V(900, C.WATER_TOP), amount=4)
    w = world.water
    for name in ("temperature", "ph", "ammonia", "nitrite", "nitrate", "turbidity", "tannin",
                 "surface_film"):
        v = getattr(w, name)
        assert math.isfinite(v), name
    assert 15 <= w.temperature <= 35
    assert 4.5 <= w.ph <= 9.0
    assert 0 <= w.ammonia <= 10 and 0 <= w.nitrite <= 10
    assert 0 <= w.nitrate <= 400
    assert 0 <= w.turbidity <= 1 and 0 <= w.tannin <= 1 and 0 <= w.surface_film <= 1
    assert np.isfinite(w.glass_algae).all()
    assert w.glass_algae.min() >= 0.0 and w.glass_algae.max() <= 1.0
    assert 0.0 <= world.wetness <= 1.0
    assert all(0.0 <= f.health <= 1.0 for f in world.fish)


# ------------------------------------------------------------ catch-up and saves
def _ff_world(seed=1):
    w = World(seed=seed)
    w.water.glass_algae[:] = 0.0
    return w, build(w)


def _ecosystem(mod):
    return mod.systems[0]


def test_fast_forward_grows_algae_and_makes_waste_and_stays_finite():
    w, mod = _ff_world()
    eco = _ecosystem(mod)
    algae0 = float(w.water.glass_algae.mean())
    nitrate0 = w.water.nitrate
    eco.fast_forward(w, 5 * 24 * 60)
    wa = w.water
    assert wa.glass_algae.mean() > algae0 + 0.01
    assert wa.glass_algae.min() >= 0.0 and wa.glass_algae.max() <= 1.0
    assert wa.nitrate > nitrate0 or len(w.waste) > 0
    assert len(w.waste) > 0
    for name in ("temperature", "ph", "ammonia", "nitrite", "nitrate", "turbidity", "tannin",
                 "surface_film"):
        assert math.isfinite(getattr(wa, name)), name
    assert np.isfinite(wa.glass_algae).all()
    assert 0.0 <= w.wetness <= 1.0
    assert all(math.isfinite(f.health) and 0.0 <= f.health <= 1.0 for f in w.fish)


def test_fast_forward_dries_the_land_and_longer_means_more_algae():
    short, m1 = _ff_world()
    long_, m2 = _ff_world()
    short.wetness = long_.wetness = 1.0
    _ecosystem(m1).fast_forward(short, 24 * 60)
    _ecosystem(m2).fast_forward(long_, 6 * 24 * 60)
    assert long_.wetness <= short.wetness < 1.0
    assert long_.water.glass_algae.mean() > short.water.glass_algae.mean()


def test_fast_forward_60_days_is_fast_and_valid():
    import time
    w, mod = _ff_world()
    t0 = time.perf_counter()
    _ecosystem(mod).fast_forward(w, 60 * 24 * 60)
    assert time.perf_counter() - t0 < 2.0
    assert np.isfinite(w.water.glass_algae).all()
    assert all(math.isfinite(f.health) for f in w.fish)
    assert 0.0 <= w.wetness <= 1.0


def test_fast_forward_zero_or_negative_changes_nothing():
    w, mod = _ff_world()
    before = snap(w)
    _ecosystem(mod).fast_forward(w, 0.0)
    _ecosystem(mod).fast_forward(w, -30.0)
    assert snap(w) == before


def test_frozen_time_changes_no_simulated_quantity(world):
    mod = build(world)
    world.events.emit(E.FEED, pos=V(900, C.WATER_TOP), amount=8)
    step(world, mod, 120)                       # let some state build up
    world.frozen = True
    world.advance_clock(0.0)
    before = snap(world)
    hunger = [f.hunger for f in world.fish]
    water = (world.water.temperature, world.water.ph, world.water.surface_film, world.water.tannin)
    for _ in range(300):
        world.advance_clock(0.0)
        assert world.sim_dt_minutes == 0.0
        for s in mod.systems:
            s.update(world, 0.0)
    assert snap(world) == before
    assert [f.hunger for f in world.fish] == hunger
    assert (world.water.temperature, world.water.ph, world.water.surface_film,
            world.water.tannin) == water


def test_save_state_load_state_round_trip():
    w1, m1 = _ff_world(seed=3)
    e1 = _ecosystem(m1)
    w1.events.emit(E.FEED, pos=V(900, C.WATER_TOP), amount=16)
    step(w1, m1, 600)
    e1.fast_forward(w1, 3 * 24 * 60)
    state = e1.save_state(w1)
    assert isinstance(state, dict) and state
    import json
    state = json.loads(json.dumps(state))       # must be JSON-serialisable (save file)
    w2, m2 = _ff_world(seed=3)
    e2 = _ecosystem(m2)
    e2.load_state(w2, state)
    assert json.loads(json.dumps(e2.save_state(w2))) == state


def test_load_state_is_robust_to_empty_and_garbage():
    w, mod = _ff_world()
    eco = _ecosystem(mod)
    before = eco.save_state(w)
    eco.load_state(w, {})
    assert eco.save_state(w) == before
    eco.load_state(w, {"digest": "x", "mulm": None, "lit_minutes": [], "particles": 5, "extra": 1})
    step(w, mod, 30)                            # still runs
    eco.load_state(w, {"particles": {}})
    eco.load_state(w, {"digest": -5.0})
    assert eco.model.digest >= 0.0
    step(w, mod, 30)
