"""Core layout editor contracts: placements, limits, terrain rebuild, events, save (orchestrator)."""

from aquarium.core import events as E
from aquarium.core import save as S
from aquarium.core.app import bind_core_events, parse_actions
from aquarium.core.world import World


def make():
    w = World(seed=0, start_hour=12)
    bind_core_events(w, headless=True)
    log = {"changed": [], "refused": []}
    w.events.on(E.LAYOUT_CHANGED, lambda item_id: log["changed"].append(item_id))
    w.events.on(E.LAYOUT_REFUSED, lambda item_id, reason: log["refused"].append(reason))
    return w, log


def test_default_layout_matches_original_terrain():
    from aquarium.core import terrain as T
    w = World(seed=0, start_hour=12)
    assert [list(r) for r in w.terrain.rocks] == [list(r) for r in T.ROCKS]
    assert tuple(w.terrain.diver) == tuple(T.DIVER)


def test_moving_a_stone_moves_its_collision_and_follows_the_sand():
    w, log = make()
    t = w.terrain
    assert t.solid(943, 640)                       # inside the big stone
    w.events.emit(E.MOVE_ITEM, item_id="stone_big", x=1040.0, flip=None)
    assert log["changed"] == ["stone_big"]
    assert not t.solid(943, 630) and t.solid(1040, 630)
    xs = [p[0] for p in t.rocks[0]]
    assert abs((min(xs) + max(xs)) / 2 - 1040) < 15
    bottom = max(p[1] for p in t.rocks[0])
    assert abs(bottom - t.substrate_y(1040)) < 14   # rests on the sand


def test_solid_items_may_not_overlap_and_refusals_change_nothing():
    w, log = make()
    before = [list(r) for r in w.terrain.rocks]
    w.events.emit(E.MOVE_ITEM, item_id="stone_big", x=770.0, flip=None)   # onto the diver
    assert log["refused"] and "diver" in log["refused"][-1]
    assert [list(r) for r in w.terrain.rocks] == before and not log["changed"]


def test_diver_and_wreck_derived_fields_and_flip():
    w, _ = make()
    w.events.emit(E.MOVE_ITEM, item_id="diver", x=1200.0, flip=None)
    assert abs(w.terrain.air_outlet[0] - 1200) < 1 and abs(w.terrain.diver_base[0] - 1200) < 1
    w.events.emit(E.MOVE_ITEM, item_id="wreck", x=900.0, flip=True)
    x0, _, x1, _ = w.terrain.wreck_box
    assert abs((x0 + x1) / 2 - 900) < 2 and w.terrain.wreck_flip


def test_reset_and_save_round_trip(tmp_path):
    w, log = make()
    w.use_real_clock()
    w.events.emit(E.MOVE_ITEM, item_id="crypt_b", x=1000.0, flip=True)
    S.save(w, {}, tmp_path / "t.json")
    w2 = World(seed=0, start_hour=12)
    S.apply_core(w2, S.read(tmp_path / "t.json"))
    assert w2.layout.get("crypt_b").x == 1000.0 and w2.layout.get("crypt_b").flip
    w.events.emit(E.LAYOUT_RESET)
    assert log["changed"][-1] == "*" and w.layout.get("crypt_b").x == 852.0


def test_item_picking_and_move_action():
    w, _ = make()
    t = w.terrain
    assert w.layout.item_at(943, t.substrate_y(943) - 30, t).id == "stone_big"
    assert w.layout.item_at(760, 600, t).id == "diver"
    assert parse_actions("1:move:diver,1000,1") == [(1.0, "move", ("diver", 1000.0, 1.0))]
