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


# ------------------------------------------------------------------ life stages (2026-12-18)
def _kill(f):
    f.alive, f.state, f.health = False, "dead", 0.0


def test_bodies_sink_and_come_to_rest(world):
    """Every kind of animal, dead, ends on a valid place and then stops costing anything."""
    from aquarium.core.species import SPECIES
    for sp in SPECIES:
        if sp.id not in {f.species.id for f in world.fish}:
            world.add_animal(sp.id)
    mod = build(world)
    run(world, mod, 120)
    seen, bodies = set(), []
    for f in world.fish:
        if f.species.id not in seen:
            seen.add(f.species.id)
            bodies.append(f)
    for f in bodies:
        _kill(f)
    run(world, mod, 60 * 70, dt=1 / 30)
    terrain = world.terrain
    for f in bodies:
        assert f.memory.get("rest"), f.species.id
        assert not terrain.solid(f.pos.x, f.pos.y), f.species.id
        assert f.vel.length() == 0.0
        if f.species.habitat == "water":
            assert terrain.in_water(f.pos.x, f.pos.y)
            assert terrain.solid(f.pos.x, f.pos.y + f.memory["mind"].half_h + 1.5), f.species.id
        else:
            assert f.pos.y < terrain.water_top
    # at rest they never move again
    before = [tuple(f.pos) for f in bodies]
    run(world, mod, 120)
    assert before == [tuple(f.pos) for f in bodies]


def test_dead_snail_falls_off_the_glass_and_dead_in_cave_comes_out(world):
    snail = world.add_animal("nerite_snail", pos=V(1000, 300))
    snail.depth = 1.0
    mod = build(world)
    run(world, mod, 60)
    cave = [c for c in world.terrain.caves if c.habitat == "water" and c.max_len_cm >= 4][0]
    tetra = next(f for f in world.fish if f.species.id == "neon_tetra")
    p = cave.path[len(cave.path) // 2]
    tetra.pos, tetra.shelter = V(p[0], p[1]), cave.id
    for f in (snail, tetra):
        _kill(f)
    run(world, mod, 60 * 40, dt=1 / 30)
    assert snail.pos.y > 600 and snail.memory.get("rest") and snail.depth <= 0.9 + 1e-9
    assert tetra.shelter == -1 and tetra.memory.get("rest")
    assert not world.terrain.solid(tetra.pos.x, tetra.pos.y)


def test_dead_are_ignored_by_the_school_and_foods(world):
    mod = build(world)
    run(world, mod, 30)
    victim = world.fish[0]
    _kill(victim)
    run(world, mod, 30)
    assert victim not in mod.systems[0].fish
    world.food.append(Food(pos=V(victim.pos), vel=V(), seed=1))
    h = victim.hunger
    run(world, mod, 120)
    assert victim.hunger == h


def test_absence_puts_bodies_on_the_floor(world):
    mod = build(world)
    run(world, mod, 30)
    f = next(x for x in world.fish if x.species.id == "harlequin_rasbora")
    f.pos = V(300, 250)
    _kill(f)
    mod.systems[0].fast_forward(world, 600.0)
    assert f.memory.get("rest")
    assert world.terrain.solid(f.pos.x, f.pos.y + f.memory["mind"].half_h + 1.5)


def test_layout_change_makes_bodies_look_again(world):
    mod = build(world)
    run(world, mod, 30)
    f = next(x for x in world.fish if x.species.id == "panda_cory")
    _kill(f)
    mod.systems[0].fast_forward(world, 10.0)
    assert f.memory.get("rest")
    mod.systems[0]._on_layout("rock")
    assert "rest" not in f.memory
    run(world, mod, 120)
    assert f.memory.get("rest")


def test_lengths_and_speeds_follow_growth_and_health(world):
    fry = world.add_animal("neon_tetra", age=0.0)
    adult = world.add_animal("neon_tetra", age=400.0)
    mod = build(world)
    run(world, mod, 5)
    m, a = fry.memory["mind"], adult.memory["mind"]
    assert m.length == pytest.approx(fry.length_px) and m.length < 0.4 * a.length
    assert m.shy > 0.9 and m.social < 0.4 and a.shy == 0.0 and a.social == 1.0
    fry.age = 60.0                                      # grows up
    adult.health = 0.2
    run(world, mod, 60)
    assert m.length == pytest.approx(fry.length_px) and m.length > 0.7 * a.length
    assert a.cruise < 0.7 * adult.species.cruise_speed * a.length
    assert a.shy > 0.5


def test_sick_animals_hide_more_than_healthy_ones(world):
    mod = build(world)
    tetras = [f for f in world.fish if f.species.id == "neon_tetra"]
    sick, well = tetras[:4], tetras[4:8]
    for f in sick:
        f.health = 0.25
    hiding = {"sick": 0, "well": 0}
    for _ in range(60 * 120):
        run(world, mod, 1, dt=1 / 30)
        now = world.time
        hiding["sick"] += sum(now < f.memory["mind"].hide_until for f in sick)
        hiding["well"] += sum(now < f.memory["mind"].hide_until for f in well)
    assert hiding["sick"] > 3 * max(1, hiding["well"])


def test_young_stay_fed_with_normal_feeding(world):
    """Fry eat flakes and pick microfauna: hunger stays under 0.7 over a simulated day."""
    from aquarium.behavior import vitals
    fry = [world.add_animal(s, age=0.0) for s in ("neon_tetra", "panda_cory", "cherry_shrimp", "ramirezi")]
    mod = build(world)
    sysb = mod.systems[0]
    peak = 0.0
    for _ in range(144):                                # 10 simulated minutes per step
        run(world, mod, 1, dt=0.1)
        world.sim_dt_minutes = 10.0
        sysb.update(world, 0.1)
        peak = max(peak, *(f.hunger for f in fry))
    assert peak < 0.7
    adult = next(f for f in world.fish if f.species.id == "neon_tetra" and f not in fry)
    assert vitals.progress(adult) == 1.0


def _seconds_on_diver(world, species_id: str, seconds: float) -> float:
    """Longest stay (s) of one animal of a species above the diver's column."""
    module = build(world)
    (bx, _), _, r = world.terrain.diver
    animals = [f for f in world.fish if f.species.id == species_id]
    stay = dict.fromkeys((f.id for f in animals), 0.0)
    longest = 0.0
    dt = 1.0 / 30.0
    for _ in range(int(seconds / dt)):
        world.advance_clock(dt)
        for system in module.systems:
            system.update(world, dt)
        for f in animals:
            stay[f.id] = stay[f.id] + dt if abs(f.pos.x - bx) < r + 8 else 0.0
            longest = max(longest, stay[f.id])
    return longest


def test_corys_do_not_linger_on_the_diver(world):
    """They may swim over the helmet, but never rest, sift or get stuck there."""
    for f in world.fish:                    # full: only the wandering is under test
        f.hunger = 0.0
    assert _seconds_on_diver(world, "panda_cory", 180.0) < 8.0


def test_shrimp_do_not_stay_end_to_end(world):
    module = build(world)
    shrimp = [f for f in world.fish if f.species.id == "cherry_shrimp"]
    for f in shrimp:
        f.hunger = 0.0
    dt = 1.0 / 30.0
    close = 0
    for i in range(int(90 / dt)):
        world.advance_clock(dt)
        for system in module.systems:
            system.update(world, dt)
        if i * dt > 10:
            close += sum(abs(p.pos.x - q.pos.x) < p.length_px * 0.9 and abs(p.pos.y - q.pos.y) < 12
                         for n, p in enumerate(shrimp) for q in shrimp[n + 1:])
    pairs = len(shrimp) * (len(shrimp) - 1) / 2
    assert close / (80 / dt) < 0.02 * pairs


def _pinches(world, hunger: float, seconds: float):
    """Two pinches on the still surface; returns the upper-water fish, their bites and,
    per frame after the first second, the number of body pairs that merge on screen."""
    module = build(world)
    fish = [f for f in world.fish if not f.species.bottom_dweller and not f.species.grazer]
    for f in fish:
        f.hunger = hunger
    bites = dict.fromkeys((f.id for f in fish), 0)

    def bitten(pos, fish_id):
        if fish_id in bites:
            bites[fish_id] += 1

    world.events.on(E.FOOD_EATEN, bitten)
    y = world.terrain.water_top + 2
    for x in (880, 1000):
        world.food.extend(Food(pos=V(x - 24 + i * 3, y), vel=V(), seed=x + i) for i in range(16))
        world.events.emit(E.FEED, pos=V(x, y), amount=16)
    merged = []
    for step in range(int(seconds * 30)):
        world.advance_clock(1 / 30)
        for system in module.systems:
            system.update(world, 1 / 30)
        if step >= 30:
            merged.append(sum((a.pos.x - b.pos.x) ** 2 + (a.pos.y - b.pos.y) ** 2
                              < (0.36 * (a.length_px + b.length_px) / 2) ** 2
                              for i, a in enumerate(fish) for b in fish[i + 1:]))
        assert all(f.pos.y > world.terrain.water_top and not world.terrain.solid(*f.pos) for f in fish)
    return fish, bites, merged


def test_feeding_rush_keeps_bodies_apart(world):
    fish, _, merged = _pinches(world, 0.75, 8.0)
    assert sum(merged) / len(merged) < 1.2              # 1.6 and more when everyone piles up
    assert max(merged) < 7


def test_taking_turns_still_feeds_the_school(world):
    fish, bites, _ = _pinches(world, 0.75, 12.0)
    assert sum(bites.values()) >= 16                    # half of the flakes within 12 s
    assert sum(n > 0 for n in bites.values()) >= 0.5 * len(fish)
    for species in {f.species.id for f in fish}:
        assert any(bites[f.id] for f in fish if f.species.id == species)
