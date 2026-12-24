"""Every module follows the layout editor: stones, diver, wreck and plants moved at run time."""

import math

import pygame

from aquarium import ecosystem
from aquarium.behavior import build as build_behavior
from aquarium.core import config as C
from aquarium.core import events as E
from aquarium.core.app import bind_core_events
from aquarium.core.layout import Layout
from aquarium.core.species import SPECIES
from aquarium.core.world import Waste, World
from aquarium.render.state import AIR, RenderState
from aquarium.render.water import Caustics

V = pygame.Vector2
DT = 1 / 60


def make():
    w = World(seed=1, start_hour=12)
    bind_core_events(w, headless=True)
    return w


def move(w, item, x, flip=None):
    refused = []
    w.events.on(E.LAYOUT_REFUSED, lambda item_id, reason: refused.append(reason))
    w.events.emit(E.MOVE_ITEM, item_id=item, x=float(x), flip=flip)
    assert not refused, refused


def run(w, systems, seconds, check=None):
    for _ in range(int(seconds / DT)):
        w.advance_clock(DT)
        for s in systems:
            s.update(w, DT)
        if check:
            check()


def test_default_positions_are_allowed_and_survive_a_save():
    lay = Layout()
    for p in lay.items.values():
        assert lay.problem(p.id, p.default_x) is None, p.id
    other = Layout()
    other.load(lay.to_dict())
    assert all(other.get(i).x == p.x for i, p in lay.items.items())


def test_solid_items_may_not_block_the_nest_cave():
    lay = Layout()
    assert "cave" in lay.problem("stone_small", 60.0)
    assert lay.problem("crypt_a", 60.0) is None     # plants and the wreck are not solid


def test_no_animal_is_left_inside_a_moved_item():
    w = make()
    for species in SPECIES:
        if species.count == 0:           # the shop species too
            w.add_animal(species.id, reason="stock")
    behavior = build_behavior(w).systems
    run(w, behavior, 3)
    # Drop the big stone right onto some animals, then the diver, then go back.
    victims = [f for f in w.fish if f.species.habitat == "water"][:6]
    for f in victims:
        f.pos = V(700.0, w.terrain.floor_y(700.0) - 30.0)

    def nobody_inside():
        for f in w.fish:
            if f.species.habitat == "land" or f.pos.y < C.WATER_TOP:
                continue
            assert math.isfinite(f.pos.x) and math.isfinite(f.pos.y)
            assert not w.terrain.solid(f.pos.x, f.pos.y), (f.species.id, f.pos)

    move(w, "diver", 1060)
    move(w, "stone_big", 700)
    nobody_inside()
    run(w, behavior, 6, nobody_inside)
    move(w, "wreck", 900, True)
    w.events.emit(E.LAYOUT_RESET)
    nobody_inside()
    run(w, behavior, 6, nobody_inside)


def test_otos_cling_to_the_stone_where_it_is_now():
    w = make()
    system = build_behavior(w).systems[0]
    move(w, "stone_big", 600)
    rock = [s for s in system.spots if s.kind == "rock"]
    assert any(abs(s.pos[0] - 600) < 80 for s in rock) and not any(abs(s.pos[0] - 943) < 70 for s in rock)


def test_nobody_swaps_sides_of_the_wreck_at_its_new_place():
    w = make()
    behavior = build_behavior(w).systems
    move(w, "wreck", 900, True)
    from aquarium.behavior.brain import over_wreck
    box = w.terrain.wreck_box
    before = {}

    def sides():
        for f in w.fish:
            if f.species.habitat == "land":
                continue
            side = f.depth >= C.PROP_DEPTH
            half = f.length_px * 0.5
            if f.id in before and over_wreck(box, f.pos.x, f.pos.y, half, half * f.species.body_ratio):
                assert side == before[f.id], f.species.id
            before[f.id] = side
    run(w, behavior, 8, sides)


def test_waste_is_swept_beside_the_stone_and_falls_when_it_leaves():
    w = make()
    systems = ecosystem.build(w).systems
    t = w.terrain
    covered = Waste(pos=V(660, t.substrate_y(660) + 8), vel=V(), size=2.5, settled=True, seed=3)
    on_top = Waste(pos=V(943, t.floor_y(943) - 1), vel=V(), size=2.5, settled=True, seed=5)
    far = Waste(pos=V(1230, t.substrate_y(1230) + 8), vel=V(), size=2.5, settled=True, seed=7)
    w.waste.extend([covered, on_top, far])
    move(w, "stone_big", 660)
    assert far.settled and far.pos.x == 1230
    run(w, systems, 12)
    for p in (covered, on_top):
        assert p.settled and p.pos.y >= t.substrate_y(p.pos.x) - 2
    xs = [p[0] for p in t.rocks[0]]
    assert not min(xs) <= covered.pos.x <= max(xs)


def test_bubbles_and_light_follow_the_diver():
    w = make()
    state = RenderState(w)
    move(w, "diver", 1230)
    for _ in range(90):
        w.advance_clock(DT)
        state.update(w, DT)
    air = state.b_pos[state.b_alive & (state.b_kind == AIR)]
    assert len(air) and abs(air[:, 0] - 1230).max() < 45


def test_caustics_mask_matches_the_current_stones():
    w = make()
    move(w, "stone_big", 660)
    moved = Caustics.weight_surface(w.terrain, w.seed)
    default = Caustics.make(w)["cweight"]      # cached art: always the original layout
    y = int(w.terrain.substrate_y(660)) - 45
    assert moved.get_at((660, y))[0] > 0
    assert default.get_at((943, y))[0] > 0 and moved.get_at((943, y))[0] == 0
