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
