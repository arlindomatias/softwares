"""Plant growth stages and pruning in scenery/plants_growth.py (F12)."""

import hashlib
import json

import pygame
import pytest

from aquarium.core import config as C
from aquarium.core import events as E
from aquarium.core.app import bind_core_events
from aquarium.core.world import World
from aquarium.scenery import plants

V = pygame.Vector2
GROUPS = ("val_a", "val_b", "rotala_a", "rotala_b", "rotala_c", "crypt_a", "crypt_b", "crypt_c", "crypt_d")


@pytest.fixture(scope="module")
def tank():
    world = World(seed=1)
    bind_core_events(world, headless=True)
    mod = plants.build(world)
    growth = mod.systems[0]
    return world, mod, growth


def settle(world, growth, limit=600):
    """Run the system until every group shows what its growth asks for."""
    for _ in range(limit):
        growth.update(world, 0.016)
        growth.urgent = True
        if growth.active is None and all(growth.target(g) == growth.shown[g] for g in growth.rec):
            return
    raise AssertionError("growth never settled")


def reset(world, growth):
    for p in world.flora.plants.values():
        p.growth = 1.0
    growth.cut.clear()
    settle(world, growth)


def draw_hash(world, mod):
    world.time = 12.5
    h = hashlib.md5()
    for layer in mod.layers:
        if layer.z in (20, 40):
            s = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
            layer.draw(s, world)
            h.update(pygame.image.tobytes(s, "RGBA"))
    return h.hexdigest()


def top_of(growth, gid):
    """Highest opaque pixel row (tank y) of the group's sprites, and the row of the sand."""
    ys = []
    for i in growth.idx[gid]:
        s = growth.layer.sprites[i]
        r = s.surf.get_bounding_rect(min_alpha=4)
        if r.height:
            ys.append(s.y + r.y)
    return min(ys)


def test_growth_one_is_the_original_art(tank):
    world, mod, growth = tank
    reset(world, growth)
    before = draw_hash(world, mod)
    for p in world.flora.plants.values():
        p.growth = 0.5
    settle(world, growth)
    assert draw_hash(world, mod) != before
    reset(world, growth)
    assert draw_hash(world, mod) == before


def test_nothing_is_rebuilt_while_nothing_changes(tank):
    world, mod, growth = tank
    reset(world, growth)
    for _ in range(100):
        growth.update(world, 0.016)
        assert growth.active is None


@pytest.mark.parametrize("gid", GROUPS)
@pytest.mark.parametrize("g", (0.35, 0.6, 0.8))
def test_height_follows_growth(tank, gid, g):
    world, mod, growth = tank
    reset(world, growth)
    full = top_of(growth, gid)
    ground = world.terrain.substrate_y(world.layout.get(gid).x)
    world.flora.plants[gid].growth = g
    settle(world, growth)
    now = top_of(growth, gid)
    # the drawn plant is g times as tall as the original, within 14 px
    assert now > full
    assert abs((ground - now) - g * (ground - full)) <= 14


def test_overgrown_rotala_and_crypt_are_taller(tank):
    world, mod, growth = tank
    reset(world, growth)
    for gid in ("rotala_b", "crypt_c", "val_a"):
        full = top_of(growth, gid)
        world.flora.plants[gid].growth = 1.3
        settle(world, growth)
        now = top_of(growth, gid)
        assert now <= full if gid.startswith("val") else now < full
    reset(world, growth)


def test_prune_cuts_flat_and_shoots_regrow(tank):
    world, mod, growth = tank
    reset(world, growth)
    gid = "rotala_b"
    x = world.layout.get(gid).x
    floor = world.terrain.substrate_y(x)
    world.events.emit(E.PRUNE, pos=V(x, floor - 180))
    assert world.flora.plants[gid].growth == pytest.approx(180 / 335)
    settle(world, growth)
    line = floor - 180
    assert top_of(growth, gid) >= line - 2                    # nothing sticks out above the cut
    assert growth.shown[gid][0] == "c"
    p = world.flora.plants[gid]
    p.growth = 0.9                                            # regrown: side shoots above the cut
    settle(world, growth)
    assert growth.shown[gid][4] is not None
    assert top_of(growth, gid) < line - 40
    # a plant that shrinks below the cut by other means forgets it
    p.growth = 0.4
    settle(world, growth)
    assert growth.shown[gid][0] == "n"
    reset(world, growth)


def test_pruned_ribbons_and_crypts(tank):
    world, mod, growth = tank
    reset(world, growth)
    for gid, cut in (("val_a", 300), ("crypt_c", 30)):
        x = world.layout.get(gid).x
        floor = world.terrain.substrate_y(x)
        world.events.emit(E.PRUNE, pos=V(x, floor - cut))
        settle(world, growth)
        assert top_of(growth, gid) >= floor - cut - 2
    reset(world, growth)


def test_cut_pieces_drift_and_vanish(tank):
    world, mod, growth = tank
    reset(world, growth)
    world.time = 100.0
    x = world.layout.get("val_b").x
    floor = world.terrain.substrate_y(x)
    world.events.emit(E.PRUNE, pos=V(x, floor - 200))
    assert growth.debris.items
    top = next(l for l in mod.layers if l.z == 40 and type(l).__name__ == "_Droplets")
    s = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
    world.time = 100.5
    top.draw(s, world)
    assert pygame.mask.from_surface(s, 1).count() > 0
    world.time = 110.0
    top.draw(s, world)
    assert not growth.debris.items
    reset(world, growth)


def test_moved_and_flipped_groups_follow_the_layout(tank):
    world, mod, growth = tank
    reset(world, growth)
    gid = "rotala_a"
    item = world.layout.get(gid)
    world.flora.plants[gid].growth = 0.7
    settle(world, growth)
    layer = growth.layer
    surf = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)

    def bounds():
        surf.fill((0, 0, 0, 0))
        world.time = 3.0
        layer.draw(surf, world)
        mask = pygame.mask.from_surface(surf, 1)
        return mask

    old_x, old_flip = item.x, item.flip
    item.x, item.flip = old_x - 120, True
    bounds()
    idx = layer.gpieces[gid]
    assert (layer.xs[idx] < layer.xs0[idx] - 60).all()
    world.flora.plants[gid].growth = 0.9                      # growing while moved still works
    settle(world, growth)
    bounds()
    item.x, item.flip = old_x, old_flip
    reset(world, growth)


def test_planting_record_does_not_depend_on_the_layout():
    a = World(seed=5)
    b = World(seed=5)
    b.layout.get("rotala_a").x = 700.0
    b.terrain.rebuild(b.layout) if hasattr(b.terrain, "rebuild") else None
    ra = plants._unpack(plants._paint_all(a)["meta"])
    rb = plants._unpack(plants._paint_all(b)["meta"])
    assert json.dumps(ra["growth"], sort_keys=True) == json.dumps(rb["growth"], sort_keys=True)
    assert ra["ground"] == rb["ground"]


def test_the_cut_survives_a_reload(tmp_path):
    from aquarium import scenery
    from aquarium.core import events as Ev
    from aquarium.core import save as Sv
    from aquarium.core.app import bind_core_events
    from aquarium.core.world import World
    pygame.display.set_mode((1280, 720))

    def tank():
        w = World(seed=1, start_hour=12)
        w.use_real_clock()
        return w

    def growth_of(mod):
        return next(s for s in mod.systems if type(s).__name__ == "Growth")

    w = tank()
    bind_core_events(w, headless=True)
    mod = scenery.build(w)
    x = w.layout.get("rotala_b").x
    w.events.emit(Ev.PRUNE, pos=pygame.Vector2(x, w.terrain.substrate_y(x) - 200))
    Sv.save(w, {"scenery": mod}, tmp_path / "t.json")
    data = Sv.read(tmp_path / "t.json")
    w2 = tank()
    Sv.apply_core(w2, data)
    mod2 = scenery.build(w2)
    Sv.apply_modules(w2, data, {"scenery": mod2})
    for system, world in ((growth_of(mod), w), (growth_of(mod2), w2)):
        for _ in range(60):
            system.update(world, 1 / 60)
    assert growth_of(mod2).shown["rotala_b"] == growth_of(mod).shown["rotala_b"]
    assert growth_of(mod2).shown["rotala_b"][0] == "c"
