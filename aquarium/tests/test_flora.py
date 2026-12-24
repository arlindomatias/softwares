"""Plant growth state and pruning (orchestrator)."""

import pygame
import pytest

from aquarium.core import events as E
from aquarium.core import flora as F
from aquarium.core import save as S
from aquarium.core.app import bind_core_events
from aquarium.core.world import World


def test_ids_match_the_layout():
    w = World(seed=1)
    assert set(w.flora.plants) == {p.id for p in w.layout.items.values() if p.kind == "plant"}


def test_prune_cuts_at_the_height_and_reports_once():
    w = World(seed=1)
    bind_core_events(w, headless=True)
    log = []
    w.events.on(E.PRUNED, lambda **k: log.append(k))
    x = w.layout.get("rotala_b").x
    floor = w.terrain.substrate_y(x)
    pos = pygame.Vector2(x, floor - 200)
    w.events.emit(E.PRUNE, pos=pos)
    w.events.emit(E.PRUNE, pos=pos)                       # already at that height
    assert len(log) == 1 and log[0]["plant_id"] == "rotala_b"
    assert w.flora.plants["rotala_b"].growth == pytest.approx(200 / 335)
    w.events.emit(E.PRUNE, pos=pygame.Vector2(x, floor - 70))   # above the crypt next to it
    assert w.flora.plants["rotala_b"].growth == F.GROWTH_MIN
    w.events.emit(E.PRUNE, pos=pygame.Vector2(1000, 300))  # open water
    assert len(log) == 2


def test_growth_is_saved(tmp_path):
    w = World(seed=1)
    w.use_real_clock()
    w.flora.plants["val_a"].growth = 0.6
    S.save(w, {}, tmp_path / "t.json")
    w2 = World(seed=1)
    S.apply_core(w2, S.read(tmp_path / "t.json"))
    assert w2.flora.plants["val_a"].growth == 0.6 and w2.flora.plants["val_b"].growth == 1.0
    w2.flora.load({"val_a": "bad", "unknown": 1, "val_b": 99})
    assert w2.flora.plants["val_b"].growth == F.GROWTH_MAX
