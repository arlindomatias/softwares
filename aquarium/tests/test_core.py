"""Tests of the shared contracts (owned by the orchestrator)."""

import pygame
import pytest

from aquarium.core import config as C
from aquarium.core import events as E
from aquarium.core.species import SPECIES


def test_terrain_basic_queries(world):
    t = world.terrain
    assert t.visual_solid(100, 400)     # the land mass is painted there...
    assert not t.solid(100, 400)        # ...but it stands at the back: fish swim in front of it
    assert t.in_water(100, 400)
    assert t.solid(940, 640)            # rocks on the sand block
    assert not t.solid(950, 450)        # open water
    assert t.in_water(950, 450)
    assert not t.in_water(950, 100)     # air above the water
    assert t.solid(950, 700)            # under the substrate
    assert C.WATER_TOP < t.floor_y(1200) < C.HEIGHT
    assert t.top_y(100) < C.WATER_TOP   # land rises above the water on the left
    assert t.back_y(300) < t.floor_y(300)  # rock slope painted above the sand floor
    assert abs(t.floor_y(300) - t.substrate_y(300)) < 2


def test_clearance_and_repel(world):
    t = world.terrain
    assert t.clearance(950, 450) > t.clearance(1270, 450)
    r = t.repel(990, 590)               # just above the big rock: pushed up
    assert r.y < 0


def test_every_fish_starts_in_water(world):
    expected = sum(s.count for s in SPECIES)
    assert len(world.fish) == expected
    for f in world.fish:
        assert world.terrain.in_water(f.pos.x, f.pos.y), (f.species.id, f.pos)


def test_events_validate_names(world):
    got = []
    world.events.on(E.FEED, lambda pos, amount: got.append(amount))
    world.events.emit(E.FEED, pos=pygame.Vector2(1, 2), amount=3)
    assert got == [3]
    with pytest.raises(ValueError):
        world.events.emit("not_an_event")


def test_light_schedule(world):
    world.sim_minutes = 12 * 60
    assert world.scheduled_light() == 1.0
    world.sim_minutes = 2 * 60
    assert world.scheduled_light() == 0.0
    world.sim_minutes = (C.LIGHTS_ON_HOUR + 0.25) * 60
    assert 0.0 < world.scheduled_light() < 1.0


def test_modules_build(world):
    from aquarium.core.app import MODULE_ORDER, load_modules
    modules = load_modules(world, strict=True)
    assert set(modules) == set(MODULE_ORDER)


def test_fullscreen_event_and_action(world):
    """FULLSCREEN toggles world.fullscreen (headless: no real display change); scripted action too."""
    from aquarium.core.app import bind_core_events, fire_action, parse_actions
    bind_core_events(world, headless=True)
    assert world.fullscreen is False
    world.events.emit(E.FULLSCREEN, on=None)
    assert world.fullscreen is True
    world.events.emit(E.FULLSCREEN, on=True)
    assert world.fullscreen is True
    for _, name, args in parse_actions("0.1:fullscreen;0.2:fullscreen:1;0.3:fullscreen:0"):
        fire_action(world, name, args)
    assert world.fullscreen is False
