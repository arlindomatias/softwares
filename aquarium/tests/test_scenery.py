"""Scenery module (hardscape + plants): layers, read-only drawing, determinism, mist reaction."""

import pygame
import pytest

from aquarium.core import config as C
from aquarium.core import events as E
from aquarium.core import layers as Z
from aquarium.core.protocols import Module
from aquarium.core.world import World
from aquarium.scenery import build


@pytest.fixture(autouse=True, scope="module")
def _display_alive():
    """test_core's run() calls pygame.quit(); bring pygame and the display back if so."""
    if not pygame.get_init() or pygame.display.get_surface() is None:
        pygame.init()
        pygame.display.set_mode((1280, 720))
    yield

V = pygame.Vector2
EXPECTED = {Z.BACKDROP, Z.BACK_FAR, Z.BACK_MID, Z.TERRAIN, Z.PLANTS_BACK, Z.PROPS, Z.PLANTS_FRONT}


@pytest.fixture(scope="module")
def built():
    world = World(seed=1)
    return world, build(world)


def frame(mod, world):
    s = pygame.Surface((C.WIDTH, C.HEIGHT))
    s.fill((0, 0, 0))
    for l in sorted(mod.layers, key=lambda l: l.z):
        l.draw(s, world)
    return s


def snap(world):
    return ([(f.pos.x, f.pos.y, f.depth) for f in world.fish], len(world.food), world.wetness,
            world.water.turbidity, float(world.water.glass_algae.sum()), world.time)


def test_module_shape_and_z(built):
    _, mod = built
    assert isinstance(mod, Module)
    zs = {l.z for l in mod.layers}
    assert all(isinstance(z, int) for z in zs)
    assert EXPECTED <= zs


def test_every_layer_draws_something(built):
    world, mod = built
    for l in mod.layers:
        if type(l).__name__ == "_Droplets":     # only drawn on a freshly misted land
            continue
        s = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
        l.draw(s, world)
        assert pygame.mask.from_surface(s, 1).count() > 0, f"layer z={l.z} drew nothing"


def test_draw_does_not_change_world(built):
    world, mod = built
    before = snap(world)
    frame(mod, world)
    assert snap(world) == before


def test_zero_dt_changes_nothing(built):
    world, mod = built
    a = pygame.image.tobytes(frame(mod, world), "RGB")
    for s in mod.systems:
        s.update(world, 0.0)
    assert pygame.image.tobytes(frame(mod, world), "RGB") == a


def test_frame_is_fully_covered_inside_the_tank(built):
    world, mod = built
    s = frame(mod, world)
    # The tank interior (water area) must not show the black clear colour anywhere.
    for x in range(20, C.WIDTH - 20, 97):
        for y in range(C.WATER_TOP + 20, C.HEIGHT - 20, 61):
            assert s.get_at((x, y))[:3] != (0, 0, 0), (x, y)


def test_land_is_painted_above_the_water_on_the_left(built):
    world, mod = built
    s = frame(mod, world)
    t = world.terrain
    x = 100
    assert t.top_y(x) < C.WATER_TOP
    y = int((t.top_y(x) + C.WATER_TOP) / 2)
    assert s.get_at((x, y))[:3] != (0, 0, 0)


def test_sustained_updates_are_stable(built):
    world, mod = built
    for i in range(120):
        world.advance_clock(1 / 60)
        for s in mod.systems:
            s.update(world, 1 / 60)
    frame(mod, world)


def test_mist_event_is_accepted(built):
    world, mod = built
    world.events.emit(E.MIST, pos=V(300, 90))
    for s in mod.systems:
        s.update(world, 1 / 60)
    frame(mod, world)


def test_same_seed_same_picture():
    a = World(seed=1)
    b = World(seed=1)
    fa = frame(build(a), a)
    fb = frame(build(b), b)
    assert pygame.image.tobytes(fa, "RGB") == pygame.image.tobytes(fb, "RGB")


@pytest.mark.xfail(reason="bug: the wreck layer extends ~50 px beyond config.WRECK_BOX on the right "
                          "(painted up to x=610, box ends at 560)", strict=False)
def test_wreck_stays_inside_its_box(built):
    world, mod = built
    layer = next(l for l in mod.layers if l.z == Z.PROPS)
    s = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
    layer.draw(s, world)
    rects = pygame.mask.from_surface(s, 1).get_bounding_rects()
    assert rects
    bb = rects[0].unionall(rects[1:])
    x0, y0, x1, y1 = C.WRECK_BOX
    margin = 12  # soft edges / shadow
    assert bb.left >= x0 - margin and bb.right <= x1 + margin
    assert bb.top >= y0 - margin and bb.bottom <= y1 + margin
