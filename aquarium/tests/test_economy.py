"""Core economy: buying, selling, limits, care rewards and the daily bonus (orchestrator)."""

import pygame

from aquarium.core import config as C
from aquarium.core import economy as Ec
from aquarium.core import events as E
from aquarium.core.world import World


def make(coins=100):
    w = World(seed=2, start_hour=12)
    w.coins = coins
    eco = Ec.Economy(w)
    log = {"coins": [], "refused": []}
    w.events.on(E.COINS, lambda **k: log["coins"].append(k))
    w.events.on(E.SHOP_REFUSED, lambda **k: log["refused"].append(k["reason"]))
    return w, eco, log


def test_catalogue_has_every_priced_species():
    ids = {i.id for i in Ec.catalogue()}
    assert {"betta", "dart_frog", "nerite_snail", "neon_tetra", "red_devil_crab"} <= ids
    assert all(i.price > 0 for i in Ec.catalogue())


def test_buy_adds_animals_and_charges():
    w, _, log = make(100)
    n0 = len(w.fish)
    w.events.emit(E.BUY, item_id="pencilfish", n=5)
    assert len(w.fish) == n0 + 5 and w.coins == 100 - 25
    assert log["coins"][-1]["delta"] == -25


def test_buy_refused_without_coins_or_over_limit():
    w, _, log = make(10)
    w.events.emit(E.BUY, item_id="betta", n=1)
    assert w.coins == 10 and "coins" in log["refused"][-1]
    w.coins = 100
    w.events.emit(E.BUY, item_id="betta", n=1)
    w.events.emit(E.BUY, item_id="betta", n=1)          # one male only
    assert sum(f.species.id == "betta" for f in w.fish) == 1
    assert "at most 1" in log["refused"][-1]
    w.events.emit(E.BUY, item_id="unicorn", n=1)
    assert log["refused"][-1] == "not sold here"


def test_sell_pays_half_price():
    w, _, _ = make(0)
    gourami = next(f for f in w.fish if f.species.id == "honey_gourami")
    w.events.emit(E.SELL, fish_id=gourami.id)
    assert gourami not in w.fish and w.coins == gourami.species.price // 2


def test_care_rewards_are_capped_per_day():
    w, _, _ = make(0)
    for f in w.fish:
        f.hunger = 0.8
    for _ in range(6):
        w.events.emit(E.FEED, pos=pygame.Vector2(900, 300), amount=16)
    assert w.coins == Ec.DAILY_CAP["feed"] * Ec.REWARD_FEED
    w.events.emit(E.WATER_CHANGE, fraction=0.25)
    w.events.emit(E.WATER_CHANGE, fraction=0.25)
    assert w.coins == Ec.DAILY_CAP["feed"] + Ec.REWARD_WATER_CHANGE


def test_feeding_full_fish_pays_nothing():
    w, _, _ = make(0)
    for f in w.fish:
        f.hunger = 0.05
    w.events.emit(E.FEED, pos=pygame.Vector2(900, 300), amount=16)
    assert w.coins == 0


def test_daily_bonus_once_after_20h_and_not_when_frozen():
    w, eco, _ = make(0)
    w.sim_minutes = w.day * 1440 + 19 * 60
    eco.update(w, 1 / 60)
    assert w.coins == 0
    w.sim_minutes = w.day * 1440 + 20.5 * 60
    eco.update(w, 1 / 60)
    eco.update(w, 1 / 60)
    assert w.coins == Ec.DAILY_BONUS
    w.water.ammonia = 1.0                                 # next day, dirty water: no bonus
    w.sim_minutes += 1440
    eco.update(w, 1 / 60)
    assert w.coins == Ec.DAILY_BONUS


def test_new_tank_starts_with_coins_and_saves_them(tmp_path):
    from aquarium.core import save as S
    w = World(seed=1, start_hour=12)
    assert w.coins == C.START_COINS
    w.use_real_clock()
    w.coins = 123
    S.save(w, {}, tmp_path / "t.json")
    w2 = World(seed=1, start_hour=12)
    S.apply_core(w2, S.read(tmp_path / "t.json"))
    assert w2.coins == 123


def test_every_shop_species_has_its_own_art_and_tuning_and_can_be_bought():
    from aquarium.behavior.tuning import TUNING
    from aquarium.creatures import sprites  # noqa: F401  (registers every painter)
    from aquarium.creatures.fish import _PAINTERS, ANATOMY
    for item in Ec.catalogue():
        assert item.id in TUNING, item.id
        if item.species.kind == "fish":
            assert item.id in _PAINTERS and item.id in ANATOMY, item.id
    w, _, log = make(100)
    for sid, n in (("amano_shrimp", 1), ("java_loach", 2), ("glass_catfish", 2), ("goldstripe_rasbora", 2)):
        w.events.emit(E.BUY, item_id=sid, n=n)
        assert sum(f.species.id == sid for f in w.fish) == n
    assert not log["refused"] and w.coins == 100 - (5 + 16 + 18 + 10)
