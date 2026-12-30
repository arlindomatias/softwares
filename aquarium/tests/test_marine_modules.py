"""Saltwater: geometry, module build/draw on both tanks, independence of module instances."""

import hashlib

import pygame
import pytest

from aquarium.core import config as C
from aquarium.core import layers as Z
from aquarium.core.protocols import Module
from aquarium.core.species import TANK_SPECIES
from aquarium.core.world import World

MODULES = ["scenery", "creatures", "render", "ecosystem", "behavior", "ui", "audio"]
MARINE_FLORA = {"macroalgae_a", "macroalgae_b", "coral_branch", "coral_plate", "coral_soft",
                "coral_garden"}
MARINE_IDS = {"ocellaris_clownfish", "royal_gramma", "firefish", "banggai_cardinal",
              "cleaner_shrimp", "trochus_snail", "blue_tang", "red_starfish"}


def build_all(world):
    import importlib
    out = {}
    for name in MODULES:
        out[name] = importlib.import_module(f"aquarium.{name}").build(world)
    return out


def digest(world):
    w = world.water
    return (len(world.fish), len(world.food), len(world.waste), world.coins, w.ph, w.salinity,
            w.nitrate, w.tannin, float(w.glass_algae.sum()), world.frame, world.sim_minutes,
            [(f.pos.x, f.pos.y, f.health, f.hunger) for f in world.fish])


@pytest.fixture(scope="module")
def marine():
    world = World(seed=1, tank_id="saltwater")
    return world, build_all(world)


@pytest.fixture(scope="module")
def fresh():
    world = World(seed=1)
    return world, build_all(world)


def test_marine_morphology_and_layout():
    m = World(seed=1, tank_id="saltwater")
    f = World(seed=1)
    assert m.terrain.water_top == 180
    assert f.terrain.water_top == 180 == C.WATER_TOP
    assert not m.terrain.has_diver and not m.terrain.has_waterfall
    assert f.terrain.has_waterfall
    assert not {"diver", "waterfall", "wreck"} & set(m.layout.items)
    assert "wreck" in f.layout.items
    assert set(m.flora.plants) == MARINE_FLORA
    assert not MARINE_FLORA & set(f.flora.plants)
    assert {sp.id for sp in m.species} == MARINE_IDS
    assert MARINE_IDS.isdisjoint({sp.id for sp in f.species})
    assert {sp.id for sp in TANK_SPECIES["saltwater"]} == MARINE_IDS
    assert {p.kind for p in m.flora.plants.values()} == {"macroalgae", "coral"}


def test_marine_modules_build_and_layers_are_valid(marine):
    world, mods = marine
    all_z = {v for k, v in vars(Z).items() if k.isupper() and isinstance(v, int)}
    for name, mod in mods.items():
        assert isinstance(mod, Module), name
        for layer in mod.layers:
            assert isinstance(layer.z, int) and min(all_z) <= layer.z <= max(all_z), (name, layer.z)
    assert mods["scenery"].layers and mods["creatures"].layers and mods["render"].layers


def test_marine_draw_does_not_mutate_world(marine):
    world, mods = marine
    for _ in range(3):
        world.advance_clock(1 / 60)
        for mod in mods.values():
            for s in mod.systems:
                s.update(world, 1 / 60)
    before = digest(world)
    screen = pygame.Surface((C.WIDTH, C.HEIGHT))
    layers = sorted((l for mod in mods.values() for l in mod.layers), key=lambda l: l.z)
    for _ in range(3):
        screen.fill((20, 30, 40))
        for layer in layers:
            layer.draw(screen, world)
    assert digest(world) == before


def test_marine_frame_has_content_below_the_marine_waterline(marine):
    world, mods = marine
    screen = pygame.Surface((C.WIDTH, C.HEIGHT))
    for _ in range(4):
        screen.fill((0, 0, 0))
        for layer in sorted((l for m in mods.values() for l in m.layers), key=lambda l: l.z):
            layer.draw(screen, world)
    water = screen.subsurface((0, 200, C.WIDTH, C.HEIGHT - 220))
    assert pygame.mask.from_threshold(water, (0, 0, 0), (6, 6, 6, 255)).count() < water.get_width() * water.get_height() * 0.02


def test_tanks_do_not_share_module_instances(marine, fresh):
    for name in MODULES:
        a, b = marine[1][name], fresh[1][name]
        assert a is not b
        assert not {id(s) for s in a.systems} & {id(s) for s in b.systems}
        assert not {id(l) for l in a.layers} & {id(l) for l in b.layers}


def test_marine_and_freshwater_frames_differ_and_freshwater_still_draws(marine, fresh):
    def frame(world, mods):
        screen = pygame.Surface((C.WIDTH, C.HEIGHT))
        for _ in range(3):
            screen.fill((0, 0, 0))
            for layer in sorted((l for m in mods.values() for l in m.layers), key=lambda l: l.z):
                layer.draw(screen, world)
        return hashlib.md5(pygame.image.tobytes(screen, "RGB")).hexdigest()

    a, b = frame(*marine), frame(*fresh)
    assert a != b


def test_updating_one_tank_leaves_the_other_untouched(marine, fresh):
    mw, mm = marine
    fw, fm = fresh
    before = digest(fw)
    for _ in range(60):
        mw.advance_clock(1 / 60)
        for mod in mm.values():
            for s in mod.systems:
                s.update(mw, 1 / 60)
    assert digest(fw) == before
    assert fw.terrain.water_top == 180 and mw.terrain.water_top == 180


def test_no_freshwater_species_in_marine_world_or_creature_layers(marine):
    world, mods = marine
    assert all(f.species.tank_id == "saltwater" for f in world.fish)
    assert {f.species.id for f in world.fish} <= MARINE_IDS
    screen = pygame.Surface((C.WIDTH, C.HEIGHT))
    for layer in mods["creatures"].layers:
        layer.draw(screen, world)   # must not raise on a marine-only population


def test_marine_portraits_and_sprites_render():
    world = World(seed=1, tank_id="saltwater")
    build_all(world)
    for sp in world.species:
        img = world.portrait(sp.id, 120, 80)
        assert img.get_width() > 0 and img.get_height() > 0
        assert pygame.mask.from_surface(img, 10).count() > 50, sp.id


def test_full_grown_corals_leave_every_cave_open():
    from aquarium import scenery
    from aquarium.core import flora
    from aquarium.scenery import plants_marine as P
    world = World(tank_id="saltwater")                # the seed of the app: it shapes the corals
    for plant in world.flora.plants.values():
        plant.growth = flora.GROWTH_MAX
    corals = [layer for layer in scenery.build(world).layers if isinstance(layer, P._Colonies)]
    assert corals
    screen = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
    for t in range(0, 40, 2):                          # they sway
        world.time = float(t)
        screen.fill((0, 0, 0, 0))
        for layer in corals:
            layer.draw(screen, world)
        for cave in world.terrain.caves:
            for x, y, r in cave.mouths:
                spots = [(round(x + dx * r), round(y + dy * r)) for dx in (-0.6, 0, 0.6) for dy in (-0.6, 0, 0.6)]
                hidden = sum(screen.get_at(spot).a > 200 for spot in spots)
                assert hidden <= 1, (cave.kind, x, y, hidden)
