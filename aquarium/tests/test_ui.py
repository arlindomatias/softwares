"""UI module: keys and clicks become tools, events, speed, pause and lights."""

import pygame
import pytest

from aquarium.core import config as C
from aquarium.core import events as E
from aquarium.core import layers as Z
from aquarium.core.protocols import Module
from aquarium.ui import build


@pytest.fixture(autouse=True, scope="module")
def _display_alive():
    """test_core's run() calls pygame.quit(); bring pygame and the display back if so."""
    if not pygame.get_init() or pygame.display.get_surface() is None:
        pygame.init()
        pygame.display.set_mode((1280, 720))
    yield

DT = 1 / 60
KEY = pygame.KEYDOWN


class Rig:
    """A world with the ui built and every event recorded."""

    def __init__(self, world):
        self.world = world
        self.mod = build(world)
        self.ui = self.mod.systems[0]
        self.log: list[tuple[str, dict]] = []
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

    def key(self, key, char=""):
        self.frame([pygame.event.Event(KEY, key=key, unicode=char, mod=0)])

    def click(self, pos, button=1, hold=0):
        self.frame([pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=button)],
                   mouse=pos, buttons=(button == 1, False, button == 3))
        if hold:
            self.frame(mouse=pos, buttons=(True, False, False), n=hold)
        self.frame([pygame.event.Event(pygame.MOUSEBUTTONUP, pos=pos, button=button)],
                   mouse=pos, buttons=(False, False, False))


@pytest.fixture
def rig(world):
    return Rig(world)


def test_build_and_layer(world):
    mod = build(world)
    assert isinstance(mod, Module) and mod.systems
    assert all(isinstance(l.z, int) for l in mod.layers)
    assert any(l.z == Z.UI for l in mod.layers)


def test_draw_does_not_change_world(rig):
    w = rig.world
    rig.frame(mouse=(500, 400), n=3)
    before = (w.tool, w.speed, w.paused, w.volume, w.muted, w.lights_override, len(w.food),
              [(f.pos.x, f.pos.y) for f in w.fish], w.water.temperature)
    for l in rig.mod.layers:
        l.draw(pygame.display.get_surface(), w)
    after = (w.tool, w.speed, w.paused, w.volume, w.muted, w.lights_override, len(w.food),
             [(f.pos.x, f.pos.y) for f in w.fish], w.water.temperature)
    assert before == after


def test_zero_dt_emits_nothing(rig):
    rig.world.paused = True
    rig.ui.update(rig.world, 0.0)
    assert not rig.log


@pytest.mark.parametrize("key,tool", [(pygame.K_1, "look"), (pygame.K_2, "feed"),
                                      (pygame.K_3, "scrub"), (pygame.K_4, "siphon"),
                                      (pygame.K_5, "tap"), (pygame.K_6, "mist")])
def test_number_keys_select_tools(rig, key, tool):
    rig.key(key, chr(key))
    assert rig.world.tool == tool


def test_key_7_starts_water_change_that_emits_after_about_4_s(rig):
    rig.key(pygame.K_7, "7")
    assert not rig.of(E.WATER_CHANGE)
    rig.frame(n=int(3.5 / DT))
    assert not rig.of(E.WATER_CHANGE)
    rig.frame(n=int(1.0 / DT))
    changes = rig.of(E.WATER_CHANGE)
    assert len(changes) == 1 and changes[0]["fraction"] == pytest.approx(0.25)
    rig.key(pygame.K_7, "7")  # can be started again afterwards
    assert rig.ui.change is not None


def test_water_change_cannot_run_twice_at_once(rig):
    rig.key(pygame.K_7, "7")
    rig.frame(n=60)
    rig.key(pygame.K_7, "7")
    rig.frame(n=int(5 / DT))
    assert len(rig.of(E.WATER_CHANGE)) == 1


def test_feed_click_emits_feed_at_water_line_with_rate_limit(rig):
    rig.key(pygame.K_2, "2")
    rig.click((900, 400))
    feeds = rig.of(E.FEED)
    assert len(feeds) == 1
    assert feeds[0]["amount"] == 16
    assert feeds[0]["pos"].y == pytest.approx(rig.world.terrain.water_top)
    assert abs(feeds[0]["pos"].x - 900) < 1
    rig.click((900, 400))                    # immediately again: limited (0.4 s)
    assert len(rig.of(E.FEED)) == 1
    rig.frame(n=int(0.5 / DT))
    rig.click((900, 400))
    assert len(rig.of(E.FEED)) == 2


def test_tap_emits_and_strength_grows_with_repeated_clicks(rig):
    rig.key(pygame.K_5, "5")
    for _ in range(4):
        rig.click((800, 450))
        rig.frame(n=5)
    taps = rig.of(E.TAP_GLASS)
    assert len(taps) == 4
    strengths = [t["strength"] for t in taps]
    assert all(0.0 <= s <= 1.0 for s in strengths)
    assert strengths[-1] > strengths[0]
    assert abs(taps[0]["pos"].x - 800) < 1 and abs(taps[0]["pos"].y - 450) < 1


def test_scrub_while_held_emits_radius_40_rate_limited(rig):
    rig.key(pygame.K_3, "3")
    rig.click((800, 450), hold=60)           # held still for 1 s
    scrubs = rig.of(E.SCRUB)
    assert 3 <= len(scrubs) <= 25            # at least every 0.2 s, never every frame
    assert all(s["radius"] == 40.0 for s in scrubs)


def test_scrub_over_air_does_nothing(rig):
    rig.key(pygame.K_3, "3")
    rig.click((800, 100), hold=30)
    assert not rig.of(E.SCRUB)


def test_siphon_held_in_water(rig):
    rig.key(pygame.K_4, "4")
    rig.click((700, 500), hold=30)
    s = rig.of(E.SIPHON)
    assert 2 <= len(s) <= 8                  # one per 0.1 s
    assert all(x["radius"] == 30.0 for x in s)


def test_mist_only_above_water_max_twice_a_second(rig):
    rig.key(pygame.K_6, "6")
    rig.click((300, 500), hold=10)           # in the water: nothing
    assert not rig.of(E.MIST)
    rig.click((300, 90), hold=60)
    assert 1 <= len(rig.of(E.MIST)) <= 3


def test_right_click_returns_to_look(rig):
    rig.key(pygame.K_5, "5")
    assert rig.world.tool == "tap"
    rig.click((600, 400), button=3)
    assert rig.world.tool == "look"


def test_toolbar_click_selects_tool_and_does_not_act_on_tank(rig):
    tb = rig.ui.toolbar
    cx, cy = tb.centers[1]                   # feed button
    rig.click((cx, cy))
    assert rig.world.tool == "feed"
    assert not rig.of(E.FEED)


def test_lights_key_cycles_on_off_schedule(rig):
    w = rig.world
    w.events.on(E.LIGHTS, lambda on=None: setattr(w, "lights_override", on))  # core's handler
    seen = []
    for _ in range(3):
        rig.key(pygame.K_l, "l")
        seen.append(rig.of(E.LIGHTS)[-1]["on"])
    assert seen == [True, False, None]


def test_space_toggles_pause(rig):
    rig.key(pygame.K_SPACE, " ")
    assert rig.world.paused
    rig.key(pygame.K_SPACE, " ")
    assert not rig.world.paused


def test_speed_steps_and_clamps(rig):
    w = rig.world
    seq = []
    for _ in range(5):
        rig.key(pygame.K_PLUS, "+")
        seq.append(w.speed)
    assert seq == [4.0, 16.0, 60.0, 60.0, 60.0]
    for _ in range(6):
        rig.key(pygame.K_MINUS, "-")
    assert w.speed == 1.0


def test_mute_and_volume(rig):
    w = rig.world
    rig.key(pygame.K_m, "m")
    assert w.muted
    rig.key(pygame.K_m, "m")
    assert not w.muted
    v = w.volume
    rig.key(pygame.K_LEFTBRACKET, "[")
    assert w.volume < v
    for _ in range(20):
        rig.key(pygame.K_RIGHTBRACKET, "]")
    assert w.volume == pytest.approx(1.0)
    for _ in range(20):
        rig.key(pygame.K_LEFTBRACKET, "[")
    assert w.volume == pytest.approx(0.0)


def test_help_and_hide_toggles(rig):
    rig.key(pygame.K_h, "h")
    assert rig.ui.help.visible
    rig.key(pygame.K_h, "h")
    assert not rig.ui.help.visible
    rig.key(pygame.K_u, "u")
    assert rig.ui.hidden
    rig.key(pygame.K_u, "u")
    assert not rig.ui.hidden


def test_fullscreen_button_emits_event_and_keeps_tool(rig):
    rig.key(pygame.K_2, "2")
    pos = rig.ui.toolbar.fs_center
    rig.click(pos)
    ev = rig.of(E.FULLSCREEN)
    assert len(ev) == 1 and ev[0]["on"] is None
    assert rig.world.tool == "feed"
    assert not rig.of(E.FEED)


def test_ui_draws_full_frame_in_all_states(rig):
    screen = pygame.display.get_surface()
    for key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4, pygame.K_5, pygame.K_6):
        rig.key(key, chr(key))
        rig.frame(mouse=(700, 400), n=2)
        for l in rig.mod.layers:
            l.draw(screen, rig.world)
    rig.key(pygame.K_h, "h")
    for l in rig.mod.layers:
        l.draw(screen, rig.world)
