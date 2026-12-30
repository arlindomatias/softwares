"""Saltwater UI: F2 and the tank button, modal reset, shop filter, panel rows, toast wording."""

import pygame
import pytest

from aquarium.core import events as E
from aquarium.core.economy import Economy, catalogue
from aquarium.core.world import World
from aquarium.ui import build, hud

DT = 1 / 60
MARINE = {"ocellaris_clownfish", "royal_gramma", "firefish", "banggai_cardinal",
          "cleaner_shrimp", "trochus_snail", "blue_tang", "red_starfish"}


class Rig:
    def __init__(self, world):
        self.world = world
        self.mod = build(world)
        self.ui = self.mod.systems[0]
        self.log = []
        for name in E.ALL:
            world.events.on(name, lambda _n=name, **kw: self.log.append((_n, kw)))

    def of(self, name):
        return [kw for n, kw in self.log if n == name]

    def frame(self, events=(), mouse=None, buttons=(False, False, False), n=1):
        w = self.world
        for _ in range(n):
            w.input.events = list(events)
            if mouse is not None:
                w.input.mouse_pos = mouse
            w.input.mouse_buttons = buttons
            self.ui.update(w, DT)
            events = ()

    def key(self, key):
        self.frame([pygame.event.Event(pygame.KEYDOWN, key=key, unicode="", mod=0)])

    def click(self, pos):
        self.frame([pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1)],
                   mouse=pos, buttons=(True, False, False))
        self.frame([pygame.event.Event(pygame.MOUSEBUTTONUP, pos=pos, button=1)],
                   mouse=pos, buttons=(False, False, False))


@pytest.fixture(params=["freshwater", "saltwater"])
def rig(request):
    w = World(seed=1, tank_id=request.param)
    w.coins = 60
    Economy(w)
    r = Rig(w)
    r.frame(n=3)
    return r


def test_f2_requests_a_toggle(rig):
    rig.key(pygame.K_F2)
    assert rig.of(E.SWITCH_TANK) == [{"tank_id": None}]


def test_tank_button_requests_a_toggle(rig):
    pos = rig.ui.toolbar.pos[rig.ui.toolbar.TANK]
    rig.click(pos)
    assert rig.of(E.SWITCH_TANK) == [{"tank_id": None}]


def test_f2_closes_the_shop_and_modal_state(rig):
    rig.key(pygame.K_b)
    assert rig.ui.shop.open and rig.world.ui_modal
    rig.key(pygame.K_F2)
    assert not rig.ui.shop.open and not rig.world.ui_modal
    assert rig.of(E.SWITCH_TANK)


def test_set_active_resets_modal_shop_editor_and_labels_tank(rig):
    w = rig.world
    rig.key(pygame.K_e)
    assert rig.ui.editor.active
    rig.ui.set_active(w, False)
    assert not rig.ui.editor.active and not w.ui_modal and not rig.ui.shop.open
    rig.key(pygame.K_b)
    assert rig.ui.shop.open
    rig.ui.set_active(w, False)
    assert not rig.ui.shop.open and not w.ui_modal and not w.drag_preview
    rig.ui.set_active(w, True)
    label = rig.ui.toasts.messages[-1]
    if w.tank_id == "saltwater":
        assert "saltwater" in label.lower() and "35" in label
    else:
        assert "freshwater" in label.lower()


def test_toolbar_points_to_the_other_tank(rig):
    assert rig.ui.toolbar.other_tank == ("saltwater" if rig.world.tank_id == "freshwater" else "freshwater")


def test_saltwater_shop_lists_only_the_marine_species():
    w = World(seed=1, tank_id="saltwater")
    w.coins = 100
    Economy(w)
    r = Rig(w)
    assert {i.id for i in r.ui.shop.items} == MARINE
    assert [i.id for i in r.ui.shop.items] == [i.id for i in catalogue("saltwater")]
    assert len(r.ui.shop.items) == 8
    r.key(pygame.K_b)
    r.frame(n=3)
    screen = pygame.Surface((1280, 720))
    for layer in r.mod.layers:
        layer.draw(screen, w)


def test_freshwater_shop_is_unchanged():
    w = World(seed=1)
    Economy(w)
    r = Rig(w)
    ids = {i.id for i in r.ui.shop.items}
    assert ids == {i.id for i in catalogue("freshwater")}
    assert not ids & MARINE and "neon_tetra" in ids


def test_marine_panel_has_salinity_row_and_freshwater_does_not():
    def labels(tank):
        rows = hud.panel_rows(World(seed=1, tank_id=tank))
        flat = []
        for item in rows:
            flat.extend(item if isinstance(item, (list, tuple)) and item and isinstance(item[0], (list, tuple)) else [item])
        return {str(r[0]): str(r[1]) for r in flat if isinstance(r, (list, tuple)) and len(r) >= 2}

    marine = labels("saltwater")
    assert "Salinity" in marine and "35" in marine["Salinity"]
    assert "Salinity" not in labels("freshwater")


def test_marine_water_change_and_prune_toasts():
    w = World(seed=1, tank_id="saltwater")
    r = Rig(w)
    w.events.emit(E.WATER_CHANGE, fraction=0.25)
    assert any("saltwater" in m.lower() and "35" in m for m in r.ui.toasts.messages)
    w.events.emit(E.PRUNED, plant_id="coral_plate", pos=pygame.Vector2(570, 400), amount=0.3)
    w.events.emit(E.PRUNED, plant_id="macroalgae_a", pos=pygame.Vector2(418, 400), amount=0.3)
    msgs = " | ".join(r.ui.toasts.messages).lower()
    assert "frag" in msgs and "trim" in msgs


def test_freshwater_toasts_keep_their_wording():
    w = World(seed=1)
    r = Rig(w)
    w.events.emit(E.WATER_CHANGE, fraction=0.25)
    assert r.ui.toasts.messages[-1] == "Water change 25 % done"
    assert "salt" not in r.ui.toasts.messages[-1].lower()
