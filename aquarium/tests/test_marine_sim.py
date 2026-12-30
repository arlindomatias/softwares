"""Saltwater simulation: ecosystem chemistry and particles, behaviour, independence."""

import math

import pygame
import pytest

from aquarium.core import config as C
from aquarium.core import events as E
from aquarium.core.world import Food, World
from aquarium import behavior, ecosystem

V = pygame.Vector2
DT = 1 / 60


def marine():
    return World(seed=1, tank_id="saltwater")


def run(world, mods, steps, dt=DT):
    for _ in range(steps):
        world.advance_clock(dt)
        for mod in mods:
            for s in mod.systems:
                s.update(world, dt)


def assert_valid(world):
    top = world.terrain.water_top
    for f in world.fish:
        assert math.isfinite(f.pos.x) and math.isfinite(f.pos.y) and math.isfinite(f.vel.x), f.species.id
        assert f.pos.y >= top - 2, (f.species.id, f.pos, f.state)
        assert not world.terrain.solid(f.pos.x, f.pos.y), (f.species.id, f.pos)
        assert 0.0 <= f.hunger <= 1.0 and 0.0 <= f.depth <= 1.0


# ------------------------------------------------------------------ ecosystem
def test_marine_chemistry_holds_for_a_day():
    w = marine()
    eco = ecosystem.build(w)
    run(w, [eco], 60 * 60 * 3, dt=1 / 20)
    w.events.emit(E.FEED, pos=V(900, 180), amount=8)
    for _ in range(40):
        eco.systems[0].fast_forward(w, 30)
    assert w.water.salinity == pytest.approx(35.0, abs=1.0)
    assert w.water.tannin == 0.0
    assert 7.6 <= w.water.ph <= 8.6
    assert all(math.isfinite(v) for v in (w.water.nitrate, w.water.ammonia, w.water.nitrite))


def test_freshwater_is_unchanged_by_marine_defaults():
    w = World(seed=1)
    eco = ecosystem.build(w)
    run(w, [eco], 120)
    assert w.water.salinity == 0.0
    assert w.terrain.water_top == 180


def test_water_change_keeps_salinity_and_never_adds_tannin():
    w = marine()
    eco = ecosystem.build(w)
    w.water.nitrate = 40.0
    w.water.salinity = 33.0
    w.events.emit(E.WATER_CHANGE, fraction=0.5)
    assert w.water.nitrate < 30.0
    assert w.water.salinity == pytest.approx(35.0, abs=1.6)
    assert w.water.tannin == 0.0
    run(w, [eco], 120)
    assert w.water.tannin == 0.0


def test_marine_food_spawns_just_below_180_and_stays_in_water():
    w = marine()
    eco = ecosystem.build(w)
    w.events.emit(E.FEED, pos=V(900, 100), amount=12)
    assert len(w.food) == 12
    assert all(178 <= f.pos.y <= 192 for f in w.food), [f.pos.y for f in w.food]
    run(w, [eco], 60 * 60, dt=DT)
    for f in w.food:
        assert f.pos.y >= 178
        assert f.pos.y <= w.terrain.floor_y(f.pos.x) + 6
    assert any(f.settled for f in w.food)


def test_marine_particles_waste_and_draw_stay_inside_water():
    w = marine()
    mods = [ecosystem.build(w), behavior.build(w)]
    w.events.emit(E.FEED, pos=V(700, 180), amount=14)
    run(w, mods, 60 * 90)
    for item in list(w.waste) + list(w.food):
        assert item.pos.y >= 178 and math.isfinite(item.pos.x) and math.isfinite(item.pos.y)
        assert item.pos.y <= 720
    screen = pygame.Surface((C.WIDTH, C.HEIGHT))
    for layer in mods[0].layers:
        layer.draw(screen, w)


def test_marine_macroalgae_and_coral_grow_back_after_pruning():
    w = marine()
    eco = ecosystem.build(w)
    w.lights_override = True
    w.light = 1.0
    for p in w.flora.plants.values():
        p.growth = 0.4
    eco.systems[0].fast_forward(w, 60 * 24 * 20)
    kinds = {k: [p.growth for p in w.flora.plants.values() if p.kind == k]
             for k in ("macroalgae", "coral")}
    assert kinds["macroalgae"] and kinds["coral"]
    assert all(g > 0.4 and math.isfinite(g) for g in kinds["macroalgae"] + kinds["coral"]), kinds


# ------------------------------------------------------------------ behaviour
def test_marine_invariants_over_900_steps():
    w = marine()
    mod = behavior.build(w)
    for step in range(900):
        run(w, [mod], 1)
        if step % 5 == 0:
            assert_valid(w)


def test_every_marine_species_feeds():
    w = marine()
    mod = behavior.build(w)
    for f in w.fish:
        f.hunger = 0.9
    run(w, [mod], 60)
    start = {f.id: f.hunger for f in w.fish}
    w.events.emit(E.FEED, pos=V(640, 181), amount=0)
    for i in range(40):
        w.food.append(Food(pos=V(380 + i * 18, 182), vel=V(0, 0), seed=i))
    run(w, [mod], 60 * 60)
    assert any(fd.eaten for fd in w.food)
    for sid in {f.species.id for f in w.fish}:
        group = [f for f in w.fish if f.species.id == sid]
        assert sum(f.hunger for f in group) / len(group) < sum(start[f.id] for f in group) / len(group) + 0.05, sid


def test_tap_glass_startles_marine_fish():
    w = marine()
    mod = behavior.build(w)
    run(w, [mod], 120)
    startled = []
    w.events.on(E.STARTLED, lambda pos, fish_id: startled.append(fish_id))
    tap = min((f for f in w.fish if not f.species.bottom_dweller), key=lambda f: f.pos.x).pos.copy()
    w.events.emit(E.TAP_GLASS, pos=tap, strength=1.0)
    run(w, [mod], 45)
    assert startled
    assert_valid(w)


def test_lights_off_slows_marine_fish():
    def speed(on):
        w = marine()
        w.lights_override = on
        w.light = 1.0 if on else 0.0
        mod = behavior.build(w)
        run(w, [mod], 300)
        total = 0.0
        for _ in range(300):
            run(w, [mod], 1)
            total += sum(f.vel.length() for f in w.fish)
        return total

    assert speed(False) < speed(True)


def test_frozen_marine_tank_keeps_parameters_but_animals_move():
    w = marine()
    mods = [ecosystem.build(w), behavior.build(w)]
    run(w, mods, 120)
    w.frozen = True
    hunger = [f.hunger for f in w.fish]
    water = (w.water.nitrate, w.water.ph, w.water.salinity, w.water.temperature)
    pos = [f.pos.copy() for f in w.fish]
    for _ in range(300):
        w.advance_clock(DT)
        for mod in mods:
            for s in mod.systems:
                s.update(w, DT)
    assert [f.hunger for f in w.fish] == hunger
    assert (w.water.nitrate, w.water.ph, w.water.salinity, w.water.temperature) == water
    assert any(f.pos.distance_to(p) > 0.5 for f, p in zip(w.fish, pos))
    assert_valid(w)


def test_marine_fast_forward_restores_valid_positions():
    w = marine()
    mod = behavior.build(w)
    run(w, [mod], 60)
    for i, f in enumerate(w.fish):
        f.pos = V(120, 20) if i % 3 == 0 else V(f.pos.x, 5000) if i % 3 == 1 else V(f.pos.x, 100)
    mod.systems[0].fast_forward(w, 5 * 24 * 60)
    for f in w.fish:
        # bottom dwellers rest on the surface of the substrate (floor_y itself is a solid pixel)
        assert w.terrain.in_water(f.pos.x, min(f.pos.y, w.terrain.floor_y(f.pos.x) - 2)), (f.species.id, f.pos)
        assert f.pos.y <= w.terrain.floor_y(f.pos.x) + 1, (f.species.id, f.pos)
    run(w, [mod], 120)
    assert_valid(w)


def test_marine_dynamic_add_and_remove():
    w = marine()
    mod = behavior.build(w)
    run(w, [mod], 30)
    added = [w.add_animal(s) for s in ("ocellaris_clownfish", "cleaner_shrimp", "trochus_snail",
                                       "firefish", "royal_gramma", "banggai_cardinal")]
    run(w, [mod], 120)
    assert_valid(w)
    for fish in added:
        w.remove_animal(fish)
    run(w, [mod], 120)
    assert_valid(w)
    for fish in list(w.fish):
        w.remove_animal(fish)
    run(w, [mod], 60)
    assert not w.fish


def test_marine_behaviour_identical_when_interleaved_with_freshwater():
    solo = marine()
    solo_mod = behavior.build(solo)
    run(solo, [solo_mod], 400)

    a, b = marine(), World(seed=1)
    am, bm = behavior.build(a), behavior.build(b)
    for _ in range(400):
        run(a, [am], 1)
        run(b, [bm], 1)
    assert [(f.pos.x, f.pos.y, f.state) for f in a.fish] == [(f.pos.x, f.pos.y, f.state) for f in solo.fish]
    assert all(b.terrain.water_top == 180 and f.pos.y >= 178 for f in b.fish if f.state != "gulp")


# ------------------------------------------------------------------ caves
@pytest.mark.parametrize("sid, kind, mode", [("royal_gramma", "grotto", "stay"), ("royal_gramma", "hole", "half"),
                                             ("ocellaris_clownfish", "tunnel", "pass")])
def test_cave_visit_slides_in_and_out_without_jumps(sid, kind, mode):
    from aquarium.behavior import caves
    w = marine()
    mod = behavior.build(w)
    run(w, [mod], 5)
    brain = next(s for s in mod.systems if hasattr(s, "minds"))
    i = next(i for i, f in enumerate(w.fish) if f.species.id == sid)
    f, m = w.fish[i], brain.minds[i]
    caves.reset(f, m, w.terrain)
    cave = next(c for c in w.terrain.caves if c.kind == kind and caves.fits(w.terrain, f.species, f.length_px, c))
    caves.start(brain, f, m, cave, mode, 2.0, brain.now, 40.0)
    deepest, last = 0.0, 0.0
    for _ in range(60 * 60):
        run(w, [mod], 1)
        assert abs(f.recess - last) < 0.06                      # sinks in smoothly
        assert not (f.shelter >= 0 and f.rim is None)           # never cut off by a rim it did not reach
        last = f.recess
        deepest = max(deepest, last)
        if not m.cave_phase and f.rim is None:
            break
    assert f.rim is None and f.recess == 0.0 and f.shelter == -1
    assert (0.15 < deepest < 0.75) if mode == "half" else deepest > 0.9


def test_contact_shadow_starts_at_the_foot():
    np = pytest.importorskip("numpy")
    from aquarium.scenery import plants_marine as P
    mask = np.zeros((60, 80), np.float32)
    mask[10:50, 30:50] = 1.0
    dark = P._contact(mask, 20, 49)[:, 60]                      # the column through the middle of the foot
    below = dark[20 + 50:]
    assert below[0] > 0.35 and below[0] == below.max()          # darkest where it touches the sand
    assert below[10:].max() < 0.1                               # and gone a few pixels further


def test_rock_closes_over_the_foot_and_the_shadow_joins_it():
    np = pytest.importorskip("numpy")
    from aquarium.scenery import plants_marine as P
    img = np.zeros((80, 90, 4), np.float32)
    img[..., :3] = 0.8
    img[10:70, 25:65, 3] = 1.0
    crest = P._root(img, 69, 5, 7.0)
    mask = img[..., 3]
    assert (mask[69, 25:65] < 0.5).all()                        # the clean lower edge is gone
    assert np.ptp(crest[25:65]) > 1.5                           # under an uneven line
    assert mask[55, 25:65].min() == 1.0 and mask[60:, 25:65].max() == 1.0      # not much deeper
    assert img[62, 45, 0] < img[30, 45, 0]                      # contact shadow lies on the colony
    dark = P._lay(mask, 26, 69, True)
    assert dark[26 + 66, 26 + 45] > 0.35                        # the thrown one starts at the foot
    assert dark[26 + 69 + 8:].max() < 0.05                      # and never hangs below it


# ------------------------------------------------------------------ blue tang and starfish
def test_blue_tang_tours_the_tank_and_the_starfish_stays_on_bare_rock():
    from aquarium import scenery
    w = marine()
    scenery.build(w)
    mod = behavior.build(w)
    tang = next(f for f in w.fish if f.species.id == "blue_tang")
    star = next(f for f in w.fish if f.species.id == "red_starfish")
    xs, spots = [], []
    for _ in range(60 * 60 * 4 // 3):
        run(w, [mod], 1, dt=1 / 20)
        xs.append(tang.pos.x)
        spots.append(V(star.pos))
        assert w.bare_rock.get_at((int(star.pos.x), int(star.pos.y)))
        assert star.depth < min(f.depth for f in w.fish if f.species.kind == "fish") + 1e-6
    assert max(xs) - min(xs) > 500.0
    assert max(a.distance_to(b) for a, b in zip(spots, spots[1:])) < 1.0      # it never jumps
    assert max(p.distance_to(spots[0]) for p in spots) > 10.0                 # but it does walk
    assert_valid(w)


def test_marine_snails_stay_on_sand_stones_or_the_end_panes():
    w = marine()
    mod = behavior.build(w)
    snails = [f for f in w.fish if f.species.id == "trochus_snail"]
    run(w, [mod], 5)
    snails[0].pos.x = 90.0
    last = [V(f.pos) for f in snails]
    for _ in range(20 * 900):
        run(w, [mod], 1, dt=1 / 20)
        for f, q in zip(snails, last):
            assert f.pos.distance_to(q) < 4.0                       # no jumps
            q.update(f.pos)
            on_pane = min(f.pos.x, C.WIDTH - f.pos.x) < 60.0
            ground = min(w.terrain.floor_y(f.pos.x + d) for d in (-14, 0, 14))   # the stone it climbs
            assert on_pane or f.pos.y > ground - 40.0, f.pos


# ------------------------------------------------------------------ clownfish and their anemone
def _clowns(w):
    x, y, wide, high = w.terrain.anemone
    pair = [f for f in w.fish if f.species.id == "ocellaris_clownfish"]
    home = pygame.Rect(x - wide * 0.7, y - 1.2 * high, wide * 1.4, 1.2 * high)
    return pair, home


def test_clownfish_come_and_go_from_their_anemone():
    w = marine()
    mod = behavior.build(w)
    pair, home = _clowns(w)
    assert len(pair) == 2
    run(w, [mod], 20 * 30, dt=1 / 20)
    inside = steps = 0
    far = 0.0
    for _ in range(20 * 600):
        before = [(V(f.pos), f.depth) for f in pair]
        run(w, [mod], 1, dt=1 / 20)
        for f, (pos, depth) in zip(pair, before):
            steps += 1
            inside += home.collidepoint(f.pos)
            far = max(far, abs(f.pos.x - home.centerx))
            assert f.pos.distance_to(pos) < 30.0
            if home.collidepoint(f.pos) and home.collidepoint(pos) and f.shelter < 0:
                assert f.depth < C.PROP_DEPTH                       # among the tentacles, never over them
    assert 0.35 < inside / steps < 0.97 and far > 100.0


def test_clownfish_hide_and_sleep_in_their_anemone():
    w = marine()
    mod = behavior.build(w)
    pair, home = _clowns(w)
    run(w, [mod], 60 * 5)
    w.events.emit(E.TAP_GLASS, pos=V(pair[0].pos), strength=1.0)
    run(w, [mod], 60 * 3)
    for _ in range(60 * 4):
        run(w, [mod], 1)
        assert all(home.collidepoint(f.pos) for f in pair), [f.pos for f in pair]
    night = World(seed=1, start_hour=23.5, tank_id="saltwater")
    mod = behavior.build(night)
    pair, home = _clowns(night)
    run(night, [mod], 20 * 90, dt=1 / 20)
    for _ in range(20 * 60):
        run(night, [mod], 1, dt=1 / 20)
        assert all(home.collidepoint(f.pos) for f in pair)
