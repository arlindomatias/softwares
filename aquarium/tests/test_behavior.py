"""Behaviour module: movement invariants, schooling, feeding, tap reaction, darkness."""

import math

import pygame
import pytest

from aquarium.behavior import build
from aquarium.core import events as E
from aquarium.core.protocols import Module
from aquarium.core.world import Food


@pytest.fixture(autouse=True, scope="module")
def _display_alive():
    """test_core's run() calls pygame.quit(); bring pygame and the display back if so."""
    if not pygame.get_init() or pygame.display.get_surface() is None:
        pygame.init()
        pygame.display.set_mode((1280, 720))
    yield

DT = 1 / 60
V = pygame.Vector2


def snapshot(world):
    return ([(f.pos.x, f.pos.y, f.vel.x, f.vel.y, f.depth, f.hunger, f.state) for f in world.fish],
            len(world.food))


def run(world, mod, steps, dt=DT):
    for _ in range(steps):
        world.advance_clock(dt)
        for s in mod.systems:
            s.update(world, dt)


def test_build_returns_module_without_layers(world):
    mod = build(world)
    assert isinstance(mod, Module)
    assert mod.systems and not mod.layers


def test_zero_dt_changes_nothing(world):
    mod = build(world)
    run(world, mod, 30)
    before = snapshot(world)
    for s in mod.systems:
        s.update(world, 0.0)
    assert snapshot(world) == before


def test_invariants_over_600_steps(world):
    mod = build(world)
    top = world.terrain.water_top
    for step in range(600):
        run(world, mod, 1)
        for f in world.fish:
            assert math.isfinite(f.pos.x) and math.isfinite(f.pos.y)
            if f.state != "gulp":
                assert f.pos.y >= top - 2, (step, f.species.id, f.pos, f.state)
            assert not world.terrain.solid(f.pos.x, f.pos.y), (step, f.species.id, f.pos)
            assert -1.0 <= f.facing <= 1.0
            assert abs(f.pitch) <= math.pi / 2 + 1e-6
            assert 0.0 <= f.depth <= 1.0
            assert 0.0 <= f.hunger <= 1.0
            assert 0.0 <= f.mouth_open <= 1.0


def test_schooling_species_stay_close_to_own_species(world):
    mod = build(world)
    run(world, mod, 600)
    tetras = [f for f in world.fish if f.species.id == "neon_tetra"]
    others = [f for f in world.fish if f.species.id != "neon_tetra" and not f.species.bottom_dweller]

    def mean_nn(group, pool):
        total = 0.0
        for f in group:
            total += min(f.pos.distance_to(g.pos) for g in pool if g is not f)
        return total / len(group)

    own = mean_nn(tetras, tetras)
    rand = sum(min(f.pos.distance_to(g.pos) for g in others) for f in tetras) / len(tetras)
    assert own < rand
    spread = [f.pos.distance_to(sum((g.pos for g in tetras), V()) / len(tetras)) for f in tetras]
    assert sum(spread) / len(spread) < 500  # a school, not scattered over the whole tank


def test_feeding_food_is_eaten_and_hunger_drops(world):
    mod = build(world)
    for f in world.fish:
        f.hunger = 0.8
    run(world, mod, 60)
    before = sum(f.hunger for f in world.fish if not f.species.grazer)
    surface_y = world.terrain.water_top + 2
    for i in range(16):
        world.food.append(Food(pos=V(900 + i * 6, surface_y), vel=V(0, 0), seed=i))
    world.events.emit(E.FEED, pos=V(930, surface_y), amount=16)
    run(world, mod, 60 * 40)
    eaten = sum(1 for fd in world.food if fd.eaten)
    after = sum(f.hunger for f in world.fish if not f.species.grazer)
    assert eaten > 0
    assert after < before


def test_tap_makes_fish_move_away(world):
    mod = build(world)
    run(world, mod, 120)
    tap = V(900, 420)
    near = [f for f in world.fish if f.pos.distance_to(tap) < 300 and not f.species.bottom_dweller]
    if len(near) < 2:
        pytest.skip("not enough fish near the tap point with this seed")
    d0 = sum(f.pos.distance_to(tap) for f in near) / len(near)
    startled = []
    world.events.on(E.STARTLED, lambda pos, fish_id: startled.append(fish_id))
    world.events.emit(E.TAP_GLASS, pos=tap, strength=1.0)
    run(world, mod, 45)
    d1 = sum(f.pos.distance_to(tap) for f in near) / len(near)
    assert startled
    assert d1 > d0


def test_darkness_slows_the_school(world):
    def mean_speed(light):
        w = type(world)(seed=1)
        w.lights_override = bool(light)
        w.light = float(light)
        mod = build(w)
        run(w, mod, 300)
        speeds = []
        for _ in range(300):
            run(w, mod, 1)
            speeds.extend(f.vel.length() for f in w.fish)
        return sum(speeds) / len(speeds)

    assert mean_speed(0) < mean_speed(1)


def test_deterministic_for_same_seed():
    from aquarium.core.world import World

    def final(seed):
        w = World(seed=seed)
        mod = build(w)
        run(w, mod, 240)
        return [(round(f.pos.x, 3), round(f.pos.y, 3)) for f in w.fish]

    assert final(3) == final(3)


# ------------------------------------------------------------------ catch-up
HUNGER_FULL_MIN = 72 * 60.0


def _inside_water(world):
    t = world.terrain
    for f in world.fish:
        assert math.isfinite(f.pos.x) and math.isfinite(f.pos.y), f.id
        assert 0 <= f.pos.x <= 1280 and t.in_water(f.pos.x, f.pos.y), (f.species.id, f.pos)
        assert not t.solid(f.pos.x, f.pos.y), (f.species.id, f.pos)


def test_fast_forward_raises_hunger_about_minutes_over_72_hours(world):
    mod = build(world)
    brain = mod.systems[0]
    for f in world.fish:
        f.hunger = 0.0
    minutes = 24 * 60
    brain.fast_forward(world, minutes)
    for f in world.fish:
        if f.species.grazer:
            assert 0.0 <= f.hunger <= minutes / HUNGER_FULL_MIN + 1e-6   # grazers eat algae
        else:
            assert f.hunger == pytest.approx(minutes / HUNGER_FULL_MIN, abs=0.02)
    mean_h = sum(f.hunger for f in world.fish if not f.species.grazer) / \
        max(1, sum(1 for f in world.fish if not f.species.grazer))
    assert mean_h == pytest.approx(1 / 3, abs=0.02)


def test_fast_forward_hunger_saturates_and_stays_finite(world):
    mod = build(world)
    mod.systems[0].fast_forward(world, 60 * 24 * 60)
    for f in world.fish:
        assert math.isfinite(f.hunger) and 0.0 <= f.hunger <= 1.0
        assert math.isfinite(f.gut)
    assert any(f.hunger == 1.0 for f in world.fish)


def test_fast_forward_keeps_animals_in_valid_places_even_from_bad_ones(world):
    mod = build(world)
    run(world, mod, 60)
    for i, f in enumerate(world.fish):      # put some in solids / out of the water
        if i % 3 == 0:
            f.pos = V(120, 20)               # air
        elif i % 3 == 1:
            f.pos = V(f.pos.x, 5000)         # far below the floor
    mod.systems[0].fast_forward(world, 5 * 24 * 60)
    for f in world.fish:
        assert math.isfinite(f.pos.x) and math.isfinite(f.pos.y)
        assert world.terrain.in_water(f.pos.x, f.pos.y), (f.species.id, f.pos)
    run(world, mod, 120)                     # and the simulation continues fine
    _inside_water(world)


def test_fast_forward_60_days_is_fast_and_clean(world):
    import time
    mod = build(world)
    t0 = time.perf_counter()
    mod.systems[0].fast_forward(world, 60 * 24 * 60)
    assert time.perf_counter() - t0 < 2.0
    run(world, mod, 60)
    for f in world.fish:
        assert all(math.isfinite(v) for v in (f.pos.x, f.pos.y, f.vel.x, f.vel.y, f.depth, f.hunger))


def test_fast_forward_zero_minutes_changes_nothing(world):
    mod = build(world)
    run(world, mod, 30)
    before = snapshot(world)
    mod.systems[0].fast_forward(world, 0.0)
    mod.systems[0].fast_forward(world, -10.0)
    assert snapshot(world) == before


def test_frozen_time_does_not_raise_hunger(world):
    mod = build(world)
    run(world, mod, 30)
    world.frozen = True
    hunger = [f.hunger for f in world.fish]
    for _ in range(300):
        world.advance_clock(0.0)
        for s in mod.systems:
            s.update(world, 0.0)
    assert [f.hunger for f in world.fish] == hunger
    assert all(math.isfinite(f.pos.x) and math.isfinite(f.pos.y) for f in world.fish)


def test_simulated_time_drives_hunger_not_real_dt(world):
    """Hunger follows world.sim_dt_minutes (clock mode), not dt * a constant."""
    mod = build(world)
    for f in world.fish:
        f.hunger = 0.0
    world.minutes_per_second = 1 / 60            # real-clock rate
    n = 600
    run(world, mod, n)                           # 10 real seconds
    slow = max(f.hunger for f in world.fish if not f.species.grazer)
    assert slow == pytest.approx(10 / 60 / HUNGER_FULL_MIN, abs=1e-4)   # ~4e-5, not 10 min's worth
