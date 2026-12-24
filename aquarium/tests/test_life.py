"""Health, ageing, reproduction, death (orchestrator)."""

import pygame
import pytest

from aquarium.core import economy as Ec
from aquarium.core import events as E
from aquarium.core import life as L
from aquarium.core import save as S
from aquarium.core.species import SPECIES
from aquarium.core.world import World

DAY = 1440.0


def tank(*stock):
    """A tank with only the given (species, sex) animals, adults ready to breed at some point."""
    w = World(seed=3, start_hour=12)
    w.fish.clear()
    log = {"died": [], "eggs": [], "added": []}
    w.events.on(E.ANIMAL_DIED, lambda **k: log["died"].append(k))
    w.events.on(E.EGGS, lambda **k: log["eggs"].append(k))
    w.events.on(E.ANIMAL_ADDED, lambda **k: log["added"].append(k))
    for sid, sex in stock:
        f = w.add_animal(sid, emit=False)
        f.sex, f.hunger = sex, 0.3
    return w, L.Life(w), log


def days(life, n, tox=0.0, temp=25.0, step=60.0):
    for _ in range(int(n * DAY / step)):
        life.step(step, tox, temp)


def test_every_species_has_a_life_spec_and_growth_is_monotonic():
    for sp in SPECIES:
        assert sp.id in L.LIFE
        g = [L.growth(sp.id, a) for a in range(0, 400, 10)]
        assert g[0] == pytest.approx(L.BIRTH_SIZE) and g[-1] == 1.0 and g == sorted(g)


def test_starting_animals_are_adults_at_full_size():
    for f in World(seed=1).fish:
        assert f.stage == "adult" and f.length_px == pytest.approx(f.species.length_cm * 14 * f.size)


def test_bad_water_makes_sick_then_kills_and_clean_water_heals():
    w, life, log = tank(("neon_tetra", "m"), ("neon_tetra", "m"))
    days(life, 2.5, tox=1.0)
    assert all(f.sick for f in w.fish) and not log["died"]
    days(life, 2.5)
    assert all(f.health > 0.95 for f in w.fish)
    days(life, 5, tox=1.0)
    assert [d["cause"] for d in log["died"]] == ["water", "water"]
    assert len(w.fish) == 2 and not any(f.alive for f in w.fish)       # the bodies stay


def test_a_long_weekend_is_safe_and_three_weeks_without_food_is_not():
    w, life, log = tank(("neon_tetra", "m"))
    f = w.fish[0]
    f.hunger = 1.0
    days(life, 3)
    assert f.health == 1.0
    days(life, 5)
    assert f.alive and f.health < 1.0
    days(life, 12)
    assert not f.alive and log["died"][0]["cause"] == "hunger"


def test_land_animals_ignore_the_water():
    w, life, _ = tank(("dart_frog", "m"))
    days(life, 5, tox=3.0, temp=10.0)
    assert w.fish[0].health == 1.0


def test_old_age():
    w, life, log = tank(("cherry_shrimp", "m"))
    w.fish[0].age = L.lifespan(w.fish[0]) - 1
    assert w.fish[0].stage == "old"
    days(life, 10)
    assert log["died"][0]["cause"] == "old age"


def test_shrimp_carry_eggs_then_young_are_born_small_and_grow_up():
    w, life, log = tank(("cherry_shrimp", "f"), ("cherry_shrimp", "m"))
    for _ in range(150):
        days(life, 1)
        if log["added"]:
            break
    assert log["eggs"] and len(log["added"]) == log["eggs"][0]["n"]
    young = [f for f in w.fish if f.stage == "young"]
    assert young and all(f.length_px < 0.45 * w.fish[0].length_px for f in young)
    assert Ec.sell_problem(young[0]) == "grown animals"
    days(life, 80)
    assert all(f.stage != "young" for f in young)


def test_no_brood_without_a_male_or_in_bad_conditions_or_for_species_that_cannot():
    for stock, temp in (((("cherry_shrimp", "f"),), 25.0),
                        ((("cherry_shrimp", "f"), ("cherry_shrimp", "m")), 16.0),
                        ((("amano_shrimp", "f"), ("amano_shrimp", "m")), 24.0)):
        _, life, log = tank(*stock)
        days(life, 60, temp=temp)
        assert not log["eggs"]


def test_population_levels_off_below_the_caps():
    w, life, _ = tank(*[("cherry_shrimp", s) for s in "ffffmmmm"], *[("neon_tetra", s) for s in "ffffffmmmmmm"])
    for _ in range(120):
        days(life, 4, step=480.0)
        for sid in ("cherry_shrimp", "neon_tetra"):
            assert sum(f.alive and f.species.id == sid for f in w.fish) <= L.spec(sid).cap
    assert sum(f.alive for f in w.fish) > 20


def test_absence_matches_playing():
    results = []
    for away in (False, True):
        w, life, _ = tank(("panda_cory", "m"), ("neon_tetra", "m"))
        for f in w.fish:
            f.hunger = 0.4
        if away:
            life.begin_absence()
            for f in w.fish:
                f.hunger = 1.0
            life.end_absence(9 * DAY) if w.water_log else (w.water_log.extend([(20.0, 0.0, 25.0)] * 648),
                                                          life.end_absence(9 * DAY))
        else:
            for _ in range(9 * 24):
                for f in w.fish:
                    f.hunger = min(1.0, f.hunger + 1 / 72)
                life.step(60.0, 0.0, 25.0)
        results.append([(f.health, f.energy, f.age) for f in w.fish])
    for a, b in zip(*results):
        assert a == pytest.approx(b, abs=0.03)


def test_siphon_removes_the_body_only():
    w, life, _ = tank(("neon_tetra", "m"), ("neon_tetra", "m"))
    w.fish[0].pos = w.fish[1].pos = pygame.Vector2(700, 400)
    life._die(w.fish[0], "hunger")
    w.events.emit(E.SIPHON, pos=pygame.Vector2(705, 405), radius=30.0)
    assert len(w.fish) == 1 and w.fish[0].alive


def test_life_fields_are_saved_and_old_saves_load(tmp_path):
    w, _, _ = tank(("cherry_shrimp", "f"))
    w.use_real_clock()
    f = w.fish[0]
    f.age, f.energy, f.breed, f.eggs = 99.5, 0.6, 0.4, 3
    data = S.world_to_dict(w)
    w2 = World(seed=3)
    S.apply_core(w2, data)
    g = w2.fish[0]
    assert (g.age, g.sex, g.energy, g.breed, g.eggs) == (99.5, "f", 0.6, 0.4, 3)
    for key in ("age", "sex", "energy", "breed", "eggs"):
        del data["fish"][0][key]
    S.apply_core(w2, data)
    assert w2.fish[0].stage == "adult" and w2.fish[0].energy == 1.0


def test_age_in_words():
    w, _, _ = tank(("neon_tetra", "m"))
    f = w.fish[0]
    for age, text in ((1.5, "1 day"), (59, "59 days"), (300, "9 months"), (913.2, "2.5 years")):
        f.age = age
        assert L.age_text(f) == text
