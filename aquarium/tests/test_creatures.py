"""Creatures module: sprites for every species, layer split at PROP_DEPTH, read-only drawing."""

import math

import pygame
import pytest

from aquarium.core import config as C
from aquarium.core import layers as Z
from aquarium.core.protocols import Module
from aquarium.core.species import SPECIES
from aquarium.core.world import World
from aquarium.creatures import build


@pytest.fixture(autouse=True, scope="module")
def _display_alive():
    """test_core's run() calls pygame.quit(); bring pygame and the display back if so."""
    if not pygame.get_init() or pygame.display.get_surface() is None:
        pygame.init()
        pygame.display.set_mode((1280, 720))
    yield

V = pygame.Vector2


@pytest.fixture(scope="module")
def built():
    world = World(seed=1)
    return world, build(world)


def snap(world):
    return [(f.pos.x, f.pos.y, f.vel.x, f.vel.y, f.facing, f.pitch, f.depth, f.state,
             f.mouth_open, f.swim_phase, f.health) for f in world.fish]


def blank():
    s = pygame.Surface((C.WIDTH, C.HEIGHT))
    s.fill((0, 0, 0))
    return s


def test_module_shape(built):
    _, mod = built
    assert isinstance(mod, Module)
    assert sorted(l.z for l in mod.layers) == [Z.CREATURES_CAVE, Z.CREATURES_BACK, Z.CREATURES]


def test_draw_is_read_only(built):
    world, mod = built
    before = snap(world)
    for l in mod.layers:
        l.draw(blank(), world)
    assert snap(world) == before


def test_every_animal_leaves_pixels_on_its_layer(built):
    world, mod = built
    for layer in mod.layers:
        if layer.z == Z.CREATURES_CAVE:      # nobody is in a cave here (see test_sheltered_animals_*)
            continue
        front = layer.z == Z.CREATURES
        for f in world.fish:
            on_layer = (f.depth >= C.PROP_DEPTH) == front
            others = [g for g in world.fish if g is not f
                      and g.pos.distance_to(f.pos) < 120]
            if not on_layer or others:
                continue
            s = blank()
            layer.draw(s, world)
            x, y = int(f.pos.x), int(f.pos.y)
            box = pygame.Rect(x - 40, y - 40, 80, 80).clip(s.get_rect())
            assert any(s.get_at((i, j))[:3] != (0, 0, 0)
                       for i in range(box.left, box.right, 2)
                       for j in range(box.top, box.bottom, 2)), (f.species.id, f.pos)


def test_layers_split_by_prop_depth(built):
    world, mod = built
    back = next(l for l in mod.layers if l.z == Z.CREATURES_BACK)
    front = next(l for l in mod.layers if l.z == Z.CREATURES)
    saved = [f.depth for f in world.fish]
    try:
        for f in world.fish:
            f.depth = 0.9
        s = blank()
        back.draw(s, world)
        assert pygame.mask.from_threshold(s, (0, 0, 0), (1, 1, 1, 255)).count() == C.WIDTH * C.HEIGHT
        for f in world.fish:
            f.depth = 0.1
        s = blank()
        front.draw(s, world)
        assert pygame.mask.from_threshold(s, (0, 0, 0), (1, 1, 1, 255)).count() == C.WIDTH * C.HEIGHT
    finally:
        for f, d in zip(world.fish, saved):
            f.depth = d


def test_extreme_poses_do_not_crash(built):
    world, mod = built
    saved = snap(world)
    try:
        for facing in (-1.0, -0.05, 0.0, 0.3, 1.0):
            for pitch in (-math.pi / 3, 0.0, math.pi / 3):
                for light in (0.0, 1.0):
                    world.light = light
                    for i, f in enumerate(world.fish):
                        f.facing, f.pitch = facing, pitch
                        f.mouth_open = 1.0 if i % 2 else 0.0
                        f.swim_phase = i * 0.7
                    for l in mod.layers:
                        l.draw(blank(), world)
    finally:
        world.light = 1.0
        for f, v in zip(world.fish, saved):
            f.facing, f.pitch, f.mouth_open, f.swim_phase = v[4], v[5], v[8], v[9]


def test_animals_off_screen_are_skipped(built):
    world, mod = built
    f = world.fish[0]
    old = f.pos.copy()
    f.pos = V(-500, -500)
    try:
        for l in mod.layers:
            l.draw(blank(), world)
    finally:
        f.pos = old


def test_neons_differ_at_night(built):
    world, mod = built
    neons = [f for f in world.fish if f.species.id == "neon_tetra"]
    book = mod.layers[0].book
    day = book.get(neons[0], 1.0).surf
    night = book.get(neons[0], 0.0).surf
    assert pygame.image.tobytes(day, "RGBA") != pygame.image.tobytes(night, "RGBA")


def test_sprite_size_follows_species_length(built):
    world, mod = built
    book = mod.layers[0].book
    widths = {}
    for sp in SPECIES:                 # species sold in the shop start with count 0
        if not any(x.species is sp for x in world.fish):
            world.add_animal(sp.id, reason="stock")
    for f in world.fish:
        f.facing, f.pitch, f.size, f.depth = 1.0, 0.0, 1.0, 0.9
    for sp in SPECIES:
        f = next(x for x in world.fish if x.species is sp)
        widths[sp.id] = book.get(f, 1.0).surf.get_width()
    assert widths["honey_gourami"] > widths["neon_tetra"] > 0
    expected = {sp.id: sp.length_cm * C.PX_PER_CM for sp in SPECIES}
    for sid, w in widths.items():
        # long veil fins (betta) and legs/claws (crab, frog) make some sprites much wider than the body
        assert 0.8 * expected[sid] <= w <= 3.2 * expected[sid], (sid, w, expected[sid])


def test_sheltered_animals_draw_only_in_the_cave_layer_darker_inside(built):
    world, mod = built
    cave = world.terrain.caves[2]                     # small hole at (236, 318)
    neon = next(f for f in world.fish if f.species.id == "neon_tetra")
    saved = (V(neon.pos), neon.shelter, neon.depth)
    others = [(f, V(f.pos)) for f in world.fish if f is not neon]
    try:
        for f, _ in others:                             # move everyone else away
            f.pos.update(1200, 300)
        neon.shelter = cave.id
        layers = {l.z: l for l in mod.layers}

        def brightness(pos):
            neon.pos.update(pos)
            total = {}
            for z, layer in layers.items():
                s = blank()
                layer.draw(s, world)
                arr = pygame.surfarray.array3d(s)[:900]   # the others were moved to x=1200
                total[z] = int(arr.sum())
            return total

        at_mouth = brightness(cave.mouths[0][:2])
        assert at_mouth[Z.CREATURES_CAVE] > 0
        assert at_mouth[Z.CREATURES] == 0 and at_mouth[Z.CREATURES_BACK] == 0
        tunnel = world.terrain.caves[1]                 # darker in the middle of the tunnel than at a mouth
        neon.shelter = tunnel.id
        near = brightness(tunnel.mouths[0][:2])[Z.CREATURES_CAVE]
        deep = brightness(tunnel.path[2])[Z.CREATURES_CAVE]
        assert 0 < deep < near
    finally:
        neon.pos.update(saved[0])
        neon.shelter, neon.depth = saved[1], saved[2]
        for f, p in others:
            f.pos.update(p)


# ---------------------------------------------------------------- life: size, health, death, eggs, portraits
def _lone(world, species_id, **kw):
    """A fresh animal outside the world's list so other tests are not disturbed."""
    f = world.add_animal(species_id, pos=V(600, 400), reason="test", emit=False)
    world.fish.remove(f)
    f.facing, f.pitch, f.size, f.depth, f.vel = 1.0, 0.0, 1.0, 0.95, V()
    for k, v in kw.items():
        setattr(f, k, v)
    return f


def _bytes(surf):
    return pygame.image.tobytes(surf, "RGBA")


def test_young_animals_are_drawn_small_and_growth_is_continuous(built):
    world, mod = built
    book = mod.layers[0].book
    f = _lone(world, "honey_gourami", age=0.0)
    widths = []
    for i in range(0, 131, 10):
        f.age = float(i)
        widths.append(book.get(f, 1.0).surf.get_width())
    assert widths == sorted(widths)
    assert widths[0] < 0.35 * widths[-1]
    assert max(b - a for a, b in zip(widths, widths[1:])) < 0.2 * widths[-1]   # no popping


def test_size_cache_stays_bounded(built):
    world, mod = built
    book = mod.layers[0].book
    f = _lone(world, "neon_tetra")
    for i in range(4000):
        f.age = i * 0.05
        f.size = 0.85 + (i % 7) * 0.05
        book.get(f, 1.0)
    assert len(book._cache) <= 3000


def test_sick_old_and_dead_look_different(built):
    world, mod = built
    book = mod.layers[0].book
    well = _bytes(book.get(_lone(world, "neon_tetra"), 1.0).surf)
    sick = book.get(_lone(world, "neon_tetra", health=0.3), 1.0).surf
    old = _lone(world, "neon_tetra")
    old.age = 5000.0
    dead = _lone(world, "neon_tetra", alive=False, state="dead", decay=0.1)
    assert _bytes(sick) != well
    assert _bytes(book.get(old, 1.0).surf) != well
    assert _bytes(book.get(dead, 1.0).surf) != well
    assert sick.get_height() < book.get(_lone(world, "neon_tetra"), 1.0).surf.get_height()


def test_dead_animals_do_not_swim_and_fade_with_decay(built):
    world, mod = built
    book = mod.layers[0].book
    d = _lone(world, "harlequin_rasbora", alive=False, state="dead", decay=0.0)
    shots = set()
    for ph in (0.0, 1.0, 2.5, 4.0):
        d.swim_phase = ph
        shots.add(_bytes(book.get(d, 1.0).surf))
    assert len(shots) == 1
    def alpha_sum(surf):
        return int(pygame.surfarray.array_alpha(surf).astype("int64").sum())
    fresh = alpha_sum(book.get(d, 1.0).surf)
    d.decay = 0.95
    assert alpha_sum(book.get(d, 1.0).surf) < 0.8 * fresh


def test_every_species_can_die_and_draw(built):
    world, mod = built
    book = mod.layers[0].book
    for sp in SPECIES:
        for decay in (0.0, 0.5, 1.0):
            f = _lone(world, sp.id, alive=False, state="dead", decay=decay)
            f.id = 1000 + int(decay * 10)
            assert book.get(f, 1.0).surf.get_width() > 1


def test_egg_clusters_show_on_shrimp_and_crab(built):
    world, mod = built
    book = mod.layers[0].book
    for sid in ("cherry_shrimp", "red_devil_crab", "amano_shrimp"):
        plain = _bytes(book.get(_lone(world, sid), 1.0).surf)
        carrying = _bytes(book.get(_lone(world, sid, eggs=3), 1.0).surf)
        assert plain != carrying, sid
    fish = _lone(world, "neon_tetra")
    base = _bytes(book.get(fish, 1.0).surf)
    fish.eggs = 2
    assert _bytes(book.get(fish, 1.0).surf) == base          # fish do not carry their eggs


def test_drawing_dead_and_young_does_not_change_the_world(built):
    world, mod = built
    f = _lone(world, "panda_cory", alive=False, state="dead", decay=0.3)
    world.fish.append(f)
    try:
        before = snap(world)
        for l in mod.layers:
            l.draw(blank(), world)
        assert snap(world) == before
    finally:
        world.fish.remove(f)


def test_portraits_fit_face_left_and_use_straight_alpha(built):
    world, _ = built
    assert callable(world.portrait)
    for sp in SPECIES:
        for w, h in ((56, 40), (112, 80)):
            img = world.portrait(sp.id, w, h)
            assert img.get_size() == (w, h) and img.get_flags() & pygame.SRCALPHA
            r = img.get_bounding_rect()
            assert r.w >= w * 0.55 or r.h >= h * 0.55, (sp.id, r)
            assert r.left >= 1 and r.top >= 1 and r.right <= w - 1 and r.bottom <= h - 1, (sp.id, r)
            assert img.get_at((0, 0)).a == 0
    # straight alpha: no pixel has colour channels brighter than a premultiplied surface would allow
    # being darker than alpha; in straight alpha opaque pixels keep their full colour
    img = world.portrait("cherry_shrimp", 112, 80)
    opaque = [img.get_at((x, y)) for x in range(112) for y in range(80) if img.get_at((x, y)).a == 255]
    assert opaque and max(max(c[:3]) for c in opaque) > 150
    assert world.portrait("cherry_shrimp", 112, 80) is img     # memory cache
    assert world.portrait("not_a_species", 40, 30).get_bounding_rect().w == 0


def test_portrait_does_not_depend_on_the_tank(built):
    world, _ = built
    other = World(seed=5)
    other_mod = build(other)
    a = _bytes(world.portrait("neon_tetra", 56, 40))
    b = _bytes(other.portrait("neon_tetra", 56, 40))
    assert a == b
