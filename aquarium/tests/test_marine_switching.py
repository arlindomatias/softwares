"""Tank switching, saves and scripted actions for the saltwater milestone."""

import json

import pygame
import pytest

from aquarium.core import app, save
from aquarium.core import events as E
from aquarium.core.protocols import Module
from aquarium.core.world import World


def real_tanks(tmp_path, monkeypatch, modules=True):
    if not modules:
        monkeypatch.setattr(app, "load_modules", lambda world, strict: {})
    return app.Tanks(1, 12, True, True, True, tmp_path / "tank.json")


def test_repeated_switches_keep_independent_state(tmp_path, monkeypatch):
    tanks = real_tanks(tmp_path, monkeypatch, modules=False)
    fresh, _ = tanks.open("freshwater")
    fresh.coins, fresh.water.nitrate, fresh.camera.zoom = 17, 23.0, 2.0
    marine, _ = tanks.open("saltwater")
    marine.coins, marine.water.nitrate = 48, 3.0
    marine.camera.zoom = 1.5
    start_clock = (fresh.sim_minutes, marine.sim_minutes)
    for _ in range(4):
        tanks.elapsed += 5
        a, _ = tanks.open("freshwater")
        tanks.elapsed += 5
        b, _ = tanks.open("saltwater")
        assert a is fresh and b is marine
    assert (fresh.coins, fresh.water.nitrate, fresh.camera.zoom) == (17, 23.0, 2.0)
    assert (marine.coins, marine.water.nitrate, marine.camera.zoom) == (48, 3.0, 1.5)
    assert fresh.tank_id == "freshwater" and marine.tank_id == "saltwater"
    assert {f.species.tank_id for f in fresh.fish} == {"freshwater"}
    assert {f.species.tank_id for f in marine.fish} == {"saltwater"}
    assert fresh.terrain.water_top == 180 and marine.terrain.water_top == 180
    assert marine.water.salinity == 35 and fresh.water.salinity == 0


def test_inactive_tank_catches_up_and_frozen_one_does_not_change(tmp_path, monkeypatch):
    class Probe:
        def __init__(self):
            self.away = 0.0

        def fast_forward(self, world, minutes):
            self.away += minutes

    probes = {}

    def build(world, strict):
        probes[world.tank_id] = Probe()
        return {"ecosystem": Module(systems=[probes[world.tank_id]])}

    monkeypatch.setattr(app, "load_modules", build)
    tanks = app.Tanks(1, 12, True, True, False, tmp_path / "tank.json")
    fresh, _ = tanks.open("freshwater")
    marine, _ = tanks.open("saltwater")
    tanks.elapsed = 30
    tanks.open("freshwater")
    assert probes["freshwater"].away == pytest.approx(30 * fresh.minutes_per_second)
    marine_before = marine.sim_minutes
    tanks.elapsed = 90
    tanks.open("saltwater")
    assert probes["saltwater"].away == pytest.approx(60 * marine.minutes_per_second)
    assert marine.sim_minutes > marine_before
    marine.frozen = True
    fm = marine.sim_minutes
    tanks.open("freshwater")
    tanks.elapsed = 1000
    tanks.open("saltwater")
    assert marine.sim_minutes == fm, "a frozen inactive tank must skip catch-up"


def test_saves_are_separate_files_and_round_trip(tmp_path, monkeypatch):
    tanks = real_tanks(tmp_path, monkeypatch, modules=False)
    fresh, _ = tanks.open("freshwater")
    marine, _ = tanks.open("saltwater")
    fresh.coins, marine.coins = 11, 22
    tanks.save_all()
    assert (tmp_path / "tank.json").exists() and (tmp_path / "tank-saltwater.json").exists()
    assert save.read(tmp_path / "tank.json")["tank_id"] == "freshwater"
    assert save.read(tmp_path / "tank-saltwater.json")["tank_id"] == "saltwater"

    again = real_tanks(tmp_path, monkeypatch, modules=False)
    f2, _ = again.open("freshwater")
    m2, _ = again.open("saltwater")
    assert f2.coins == 11 and m2.coins == 22
    assert m2.water.salinity == 35 and m2.terrain.water_top == 180


def test_legacy_save_without_tank_id_loads_as_freshwater(tmp_path, monkeypatch):
    legacy = save.world_to_dict(World(seed=1))
    legacy.pop("tank_id")
    legacy["coins"] = 31
    (tmp_path / "tank.json").write_text(json.dumps(legacy))
    tanks = real_tanks(tmp_path, monkeypatch, modules=False)
    fresh, _ = tanks.open("freshwater")
    assert fresh.coins == 31 and fresh.tank_id == "freshwater"


def test_mismatched_save_is_rejected(tmp_path, monkeypatch):
    marine_data = save.world_to_dict(World(seed=1, tank_id="saltwater"))
    with pytest.raises(ValueError):
        save.apply_core(World(seed=1), marine_data)
    fresh_data = save.world_to_dict(World(seed=1))
    with pytest.raises(ValueError):
        save.apply_core(World(seed=1, tank_id="saltwater"), fresh_data)


def test_a_freshwater_save_in_the_marine_slot_does_not_corrupt_the_marine_tank(tmp_path, monkeypatch):
    slot = tmp_path / "tank-saltwater.json"
    slot.write_text(json.dumps(save.world_to_dict(World(seed=1))))
    tanks = real_tanks(tmp_path, monkeypatch, modules=False)
    marine, _ = tanks.open("saltwater")
    assert marine.tank_id == "saltwater"
    assert marine.terrain.water_top == 180 and marine.water.salinity == 35
    assert {f.species.tank_id for f in marine.fish} == {"saltwater"}
    assert not slot.exists()
    assert (tmp_path / "tank-saltwater.json.bad").exists()


def test_tank_actions_switch_between_frames():
    w = World(seed=1)
    seen = []
    w.events.on(E.SWITCH_TANK, lambda tank_id: seen.append(tank_id))
    for _, name, args in app.parse_actions("0:tank:saltwater;1:tank:freshwater"):
        app.fire_action(w, name, args)
    assert seen == ["saltwater", "freshwater"]


def test_tanks_request_toggles_and_rejects_unknown():
    t = app.Tanks(1, 12, True, True, False, None)
    t.active_id = "freshwater"
    t.request()
    assert t.requested == "saltwater"
    t.active_id = "saltwater"
    t.request(None)
    assert t.requested == "freshwater"
    with pytest.raises(ValueError):
        t.request("brackish")


def test_run_headless_saltwater_strict_smoke(tmp_path):
    w = app.run(seconds=1.5, headless=True, seed=1, strict=True, tank_id="saltwater",
                actions="0.2:feed:900,300;0.4:tap:700,450;0.6:water_change:0.25")
    assert w.tank_id == "saltwater" and w.terrain.water_top == 180
    assert (w.water.salinity, w.water.tannin) == (35, 0)


def test_run_headless_scripted_switches_with_saves(tmp_path):
    path = tmp_path / "tank.json"
    w = app.run(seconds=2.0, headless=True, seed=1, strict=True, save_path=path,
                actions="0.3:tank:saltwater;0.9:feed:900,300;1.2:tank:freshwater;1.6:tank")
    # freshwater -> saltwater -> freshwater -> toggle -> saltwater
    assert w.tank_id == "saltwater"
    assert path.exists() and (tmp_path / "tank-saltwater.json").exists()
    assert save.read(path)["tank_id"] == "freshwater"
    assert save.read(tmp_path / "tank-saltwater.json")["tank_id"] == "saltwater"
