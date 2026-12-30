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


def test_freeze_event_stops_simulated_time(world):
    from aquarium.core.app import bind_core_events
    bind_core_events(world, headless=True)
    world.events.emit(E.FREEZE, on=None)
    assert world.frozen and world.paused          # paused is the deprecated alias
    world.events.emit(E.FREEZE, on=False)
    assert not world.frozen


def test_real_clock_follows_the_pc(world, monkeypatch):
    import datetime as dt
    from aquarium.core import world as W
    world.use_real_clock()
    monkeypatch.setattr(W, "dt_now", lambda: dt.datetime(2026, 12, 20, 21, 30))
    world.created = dt.date(2026, 12, 17)
    world.advance_clock(1.0)
    assert abs(world.hour - 21.5) < 1e-6
    assert world.day == 3
    assert world.light < 1.0 or C.LIGHTS_OFF_HOUR > 21.5   # lamp follows the PC hour
    assert abs(world.sim_dt_minutes - 1.0 / 60.0) < 1e-9     # one real second = 1/60 sim minute


def test_save_round_trip_and_catch_up(tmp_path, monkeypatch):
    import time as _time
    from aquarium.core import save as S
    from aquarium.core.app import catch_up
    from aquarium.core.protocols import Module
    from aquarium.core.world import World

    class Probe:
        def __init__(self):
            self.minutes = None
            self.state = {"n": 0}
        def update(self, world, dt):
            pass
        def fast_forward(self, world, minutes):
            self.minutes = minutes
        def save_state(self, world):
            return dict(self.state)
        def load_state(self, world, state):
            self.state = dict(state)

    w = World(seed=3)
    w.use_real_clock()
    w.fish[0].hunger = 0.77
    w.water.nitrate = 23.0
    w.water.glass_algae[5, 7] = 0.5
    probe = Probe()
    probe.state = {"n": 42}
    path = tmp_path / "tank.json"
    S.save(w, {"ecosystem": Module(systems=[probe])}, path)

    data = S.read(path)
    w2 = World(seed=9)
    w2.use_real_clock()
    S.apply_core(w2, data)
    assert len(w2.fish) == len(w.fish)
    assert abs(w2.fish[0].hunger - 0.77) < 1e-4
    assert w2.water.nitrate == 23.0
    assert abs(float(w2.water.glass_algae[5, 7]) - 0.5) < 0.01
    probe2 = Probe()
    mods = {"ecosystem": Module(systems=[probe2])}
    S.apply_modules(w2, data, mods)
    assert probe2.state == {"n": 42}

    # Two hours later: catch-up calls fast_forward with the absence; frozen saves skip it.
    absence = S.absence_minutes(data, now=data["saved_at"] + 7200)
    assert abs(absence - 120) < 1e-6
    before = w2.sim_minutes
    assert catch_up(w2, mods, absence) == absence and probe2.minutes == absence
    assert abs(w2.sim_minutes - before - 120) < 1e-6
    data["frozen"] = True
    assert S.absence_minutes(data, now=data["saved_at"] + 7200) == 0.0


def test_damaged_save_starts_a_new_tank(tmp_path):
    from aquarium.core import save as S
    path = tmp_path / "tank.json"
    path.write_text("{not json")
    assert S.read(path) is None
    assert (tmp_path / "tank.json.bad").exists()


def test_frozen_tank_moves_but_parameters_stand_still():
    """Freeze: animals keep swimming (real dt), hunger/water/algae/clock do not change."""
    from aquarium.core.app import run
    from aquarium.core.world import World
    start = World(seed=0, start_hour=12)
    w = run(seconds=6, headless=True, start_hour=12, actions="0.0:freeze:1")
    assert w.frozen
    assert w.sim_dt_minutes == 0.0 and w.minutes_per_second == 0.0
    assert abs(w.sim_minutes - 12 * 60) < 1e-6          # tank time stood still
    assert w.time > 5.0                                  # the animation clock ran
    moved = [f for f in w.fish if f.vel.length() > 0.5]
    assert len(moved) > len(w.fish) // 2                 # most animals are swimming
    assert all(abs(a.hunger - b.hunger) < 1e-9 for a, b in zip(w.fish, start.fish))
    assert w.water.ammonia == start.water.ammonia and w.water.temperature == start.water.temperature


def test_add_and_remove_animals_by_habitat():
    """Dynamic population: shop/stock add animals where they live, with events and fresh ids."""
    from aquarium.core import events as E
    from aquarium.core.world import World
    w = World(seed=3, start_hour=12)
    seen = []
    w.events.on(E.ANIMAL_ADDED, lambda **k: seen.append(("add", k["species_id"], k["reason"])))
    w.events.on(E.ANIMAL_REMOVED, lambda **k: seen.append(("rm", k["species_id"], k["reason"])))
    n0, ids = len(w.fish), {f.id for f in w.fish}
    frog = w.add_animal("dart_frog")
    crab = w.add_animal("red_devil_crab", reason="stock")
    betta = w.add_animal("betta")
    assert frog.id not in ids and len({frog.id, crab.id, betta.id}) == 3
    lo, hi = w.terrain.land_walk_x
    for a in (frog, crab):                      # on the land surface, above the water
        assert lo <= a.pos.x <= hi and a.pos.y < w.terrain.water_top
        assert abs(a.pos.y - w.terrain.land_y(a.pos.x)) < 1.0
    assert w.terrain.in_water(betta.pos.x, betta.pos.y)
    w.remove_animal(betta, reason="sold")
    assert len(w.fish) == n0 + 2
    assert seen == [("add", "dart_frog", "shop"), ("add", "red_devil_crab", "stock"),
                    ("add", "betta", "shop"), ("rm", "betta", "sold")]


def test_new_species_survive_save_round_trip(tmp_path):
    from aquarium.core import save as S
    from aquarium.core.world import World
    w = World(seed=1, start_hour=12)
    w.use_real_clock()
    frog = w.add_animal("dart_frog")
    path = tmp_path / "tank.json"
    S.save(w, {}, path)
    w2 = World(seed=1, start_hour=12)
    w2.use_real_clock()
    S.apply_core(w2, S.read(path))
    frogs = [f for f in w2.fish if f.species.id == "dart_frog"]
    assert len(frogs) == 1 and frogs[0].pos.distance_to(frog.pos) < 0.1   # not moved into the water
    assert w2.next_animal_id == w.next_animal_id
    assert w2.add_animal("nerite_snail").id == w.next_animal_id


def test_stock_action_parses():
    from aquarium.core.app import parse_actions
    assert parse_actions("0:stock:betta,2;1:feed:10,20") == [(0.0, "stock", ("betta", 2.0)),
                                                            (1.0, "feed", (10.0, 20.0))]


def test_marine_world_has_independent_geometry_and_stock(world):
    from aquarium.core.world import World
    marine = World(seed=1, tank_id="saltwater")
    assert marine.terrain.water_top == world.terrain.water_top == C.WATER_TOP == 180
    assert marine.terrain.land_polygon != world.terrain.land_polygon
    assert marine.terrain.reef_mounds and not world.terrain.reef_mounds
    assert not marine.terrain.has_diver and not marine.terrain.has_waterfall
    assert "diver" not in marine.layout.items and "wreck" not in marine.layout.items
    assert marine.water.salinity == 35 and marine.water.ph == 8.2
    assert marine.water.tannin == 0 and world.water.salinity == 0
    assert len(marine.fish) == 14
    assert all(f.species.tank_id == "saltwater" for f in marine.fish)
    assert all(marine.terrain.in_water(*f.pos) for f in marine.fish)
    marine.layout.move("stone_big", 850)
    marine.terrain.rebuild(marine.layout)
    assert world.layout.get("stone_big").x == 943
    assert marine.flora.plants.keys() <= marine.layout.items.keys()
    with pytest.raises(ValueError):
        marine.add_animal("neon_tetra")
    with pytest.raises(ValueError):
        world.add_animal("ocellaris_clownfish")


def test_tank_switch_retains_state_and_catches_up(tmp_path, monkeypatch):
    from aquarium.core import app
    from aquarium.core.protocols import Module

    class Probe:
        def __init__(self):
            self.away = 0
            self.active = []

        def fast_forward(self, world, minutes):
            self.away += minutes

        def set_active(self, world, active):
            self.active.append(active)

    probes = {}

    def build(world, strict):
        probe = probes[world.tank_id] = Probe()
        return {"ecosystem": Module(systems=[probe])}

    monkeypatch.setattr(app, "load_modules", build)
    tanks = app.Tanks(1, 12, True, True, False, tmp_path / "tank.json")
    fresh, _ = tanks.open("freshwater")
    fresh.coins = 17
    fresh.water.nitrate = 23
    fresh.camera.zoom = 2
    fresh.events.emit(E.SWITCH_TANK, tank_id=None)
    assert tanks.requested == "saltwater"
    marine, _ = tanks.open(tanks.requested)
    marine.coins = 48
    marine.frozen = True
    tanks.elapsed = 120
    restored, _ = tanks.open("freshwater")
    assert restored is fresh
    assert fresh.coins == 17 and fresh.water.nitrate == 23
    assert fresh.camera.zoom == 2
    assert probes["freshwater"].away == 120
    assert probes["freshwater"].active == [True, False, True]
    tanks.elapsed = 240
    restored, _ = tanks.open("saltwater")
    assert restored is marine and marine.coins == 48
    assert probes["saltwater"].away == 0


def test_tank_saves_are_separate_and_legacy_compatible(tmp_path, monkeypatch):
    from aquarium.core import app, save
    from aquarium.core.world import World
    monkeypatch.setattr(app, "load_modules", lambda world, strict: {})
    path = tmp_path / "tank.json"
    legacy = save.world_to_dict(World(seed=1))
    legacy.pop("tank_id")
    legacy["coins"] = 19
    import json
    path.write_text(json.dumps(legacy))
    tanks = app.Tanks(1, 12, True, True, True, path)
    fresh, _ = tanks.open("freshwater")
    marine, _ = tanks.open("saltwater")
    marine.coins = 37
    tanks.save_all()
    assert fresh.coins == 19
    assert save.read(path)["tank_id"] == "freshwater"
    marine_data = save.read(tmp_path / "tank-saltwater.json")
    assert marine_data["tank_id"] == "saltwater"
    assert marine_data["coins"] == 37
    assert marine_data["water"]["salinity"] == 35
    with pytest.raises(ValueError):
        save.apply_core(fresh, marine_data)


def test_tank_action_parses_and_requests():
    from aquarium.core.app import parse_actions, fire_action
    from aquarium.core.world import World
    world = World()
    requested = []
    world.events.on(E.SWITCH_TANK, lambda tank_id: requested.append(tank_id))
    for _, name, args in parse_actions("0:tank:saltwater;1:tank:freshwater;2:tank"):
        fire_action(world, name, args)
    assert requested == ["saltwater", "freshwater", None]
