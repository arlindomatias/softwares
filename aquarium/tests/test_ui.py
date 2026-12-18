"""UI module: keys and clicks become tools, events, freeze, rest mode, clock and lights."""

import datetime as dt

import pygame
import pytest

from aquarium.core import config as C
from aquarium.core import events as E
from aquarium.core import layers as Z
from aquarium.core.app import bind_core_events
from aquarium.core.protocols import Module
from aquarium.ui import build, hud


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
    before = (w.tool, w.frozen, w.rest_mode, w.volume, w.muted, w.lights_override, len(w.food),
              [(f.pos.x, f.pos.y) for f in w.fish], w.water.temperature)
    for l in rig.mod.layers:
        l.draw(pygame.display.get_surface(), w)
    after = (w.tool, w.frozen, w.rest_mode, w.volume, w.muted, w.lights_override, len(w.food),
             [(f.pos.x, f.pos.y) for f in w.fish], w.water.temperature)
    assert before == after


def test_zero_dt_emits_nothing(rig):
    rig.world.frozen = True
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


def test_space_emits_freeze_and_core_handler_toggles_frozen(rig):
    w = rig.world
    bind_core_events(w, headless=True)
    rig.key(pygame.K_SPACE, " ")
    assert rig.of(E.FREEZE) == [{"on": None}]
    assert w.frozen
    rig.key(pygame.K_SPACE, " ")
    assert len(rig.of(E.FREEZE)) == 2
    assert not w.frozen


def test_speed_keys_do_nothing(rig):
    w = rig.world
    before = (w.speed, w.minutes_per_second, w.frozen)
    for key, char in ((pygame.K_PLUS, "+"), (pygame.K_EQUALS, "="), (pygame.K_MINUS, "-"),
                      (pygame.K_KP_PLUS, "+"), (pygame.K_KP_MINUS, "-")):
        rig.key(key, char)
    assert (w.speed, w.minutes_per_second, w.frozen) == before
    assert not rig.of(E.FREEZE)


def test_frozen_state_shows_in_panel_and_toast(rig):
    w = rig.world
    bind_core_events(w, headless=True)
    assert ("Tank", "frozen") not in hud.panel_rows(w)[1]
    rig.key(pygame.K_SPACE, " ")
    rig.frame()
    assert ("Tank", "frozen") in hud.panel_rows(w)[1]
    assert any("frozen" in m.lower() for m in rig.ui.toasts.messages)


def test_clock_text_real_mode_shows_pc_date_time_and_day(world):
    world.use_real_clock()
    world.created = dt.date(2026, 12, 15)
    world.wall = dt.datetime(2026, 12, 17, 17, 45, 30)   # a Thursday
    assert world.clock_mode == "real"
    text = hud.clock_text(world, int(world.hour * 60))
    assert text == "Thu 17 Dec · 17:45 · Day 3"
    assert hud.panel_rows(world)[0] == text


def test_clock_text_sim_mode_is_demo_clock(world):
    world.sim_minutes = 24 * 60 + 9 * 60 + 5
    assert hud.clock_text(world, int(world.hour * 60)) == "Day 2 · 09:05"


def test_lights_button_cycles_like_the_key(rig):
    w = rig.world
    bind_core_events(w, headless=True)
    pos = rig.ui.toolbar.pos[hud.Toolbar.LIGHTS]
    seen = []
    for _ in range(3):
        rig.click(pos)
        seen.append(rig.of(E.LIGHTS)[-1]["on"])
    assert seen == [True, False, None]
    assert w.lights_override is None
    assert not rig.of(E.FEED)


def test_freeze_button_emits_freeze_and_keeps_tool(rig):
    w = rig.world
    bind_core_events(w, headless=True)
    rig.key(pygame.K_3, "3")
    rig.click(rig.ui.toolbar.pos[hud.Toolbar.FREEZE])
    assert len(rig.of(E.FREEZE)) == 1 and w.frozen
    assert w.tool == "scrub" and not rig.of(E.SCRUB)
    rig.click(rig.ui.toolbar.pos[hud.Toolbar.FREEZE])
    assert not w.frozen


def test_rest_button_enters_rest_mode(rig):
    rig.click(rig.ui.toolbar.pos[hud.Toolbar.REST])
    assert rig.world.rest_mode


def test_toolbar_buttons_do_not_overlap_and_hit_test(rig):
    tb = rig.ui.toolbar
    for name, pos in tb.pos.items():
        assert tb.hit(pos) == name
        assert tb.rect.collidepoint(pos)
    assert {"lights", "freeze", "rest", "fullscreen"} <= set(tb.pos)


def test_r_toggles_rest_mode_and_shows_hint(rig):
    w = rig.world
    rig.key(pygame.K_r, "r")
    assert w.rest_mode
    assert any(t.kind == "rest" for t in rig.ui.toasts.items)
    rig.key(pygame.K_r, "r")
    assert not w.rest_mode
    assert not any(t.kind == "rest" for t in rig.ui.toasts.items)


def test_rest_mode_survives_mouse_moves_and_clicks_and_ignores_keys(rig):
    w = rig.world
    rig.key(pygame.K_r, "r")
    moves = [pygame.event.Event(pygame.MOUSEMOTION, pos=(100 + i, 300), rel=(1, 0), buttons=(0, 0, 0))
             for i in range(10)]
    rig.frame(moves, mouse=(110, 300))
    assert w.rest_mode
    rig.key(pygame.K_2, "2")          # tool keys are ignored in rest mode
    rig.key(pygame.K_SPACE, " ")
    rig.key(pygame.K_l, "l")
    rig.click((900, 400))
    assert w.rest_mode and w.tool == "look"
    assert not rig.log or all(n not in (E.FEED, E.FREEZE, E.LIGHTS) for n, _ in rig.log)


def test_esc_leaves_rest_mode_only(rig):
    w = rig.world
    rig.key(pygame.K_r, "r")
    rig.key(pygame.K_ESCAPE)
    assert not w.rest_mode


def test_rest_mode_draws_nothing_but_the_hint(rig):
    w = rig.world
    rig.key(pygame.K_2, "2")
    rig.key(pygame.K_h, "h")
    rig.key(pygame.K_h, "h")
    base = pygame.Surface((C.WIDTH, C.HEIGHT))
    base.fill((20, 60, 90))

    def render():
        s = base.copy()
        for l in rig.mod.layers:
            l.draw(s, w)
        return pygame.image.tobytes(s, "RGB")

    rig.frame(mouse=(700, 400), n=2)
    normal = render()
    assert normal != pygame.image.tobytes(base, "RGB")        # the ui does draw something
    rig.key(pygame.K_r, "r")
    rig.frame(mouse=(700, 400), n=2)
    with_hint = render()
    assert with_hint != normal
    rig.frame(mouse=(710, 400), n=int(10 / DT))               # hint toast expires
    rest = render()
    assert rest == pygame.image.tobytes(base, "RGB")          # nothing is drawn at all
    rig.key(pygame.K_r, "r")
    rig.frame(mouse=(700, 400), n=2)
    assert render() != pygame.image.tobytes(base, "RGB")


def test_leaving_rest_mode_restores_the_same_frame(rig):
    w = rig.world
    rig.frame(mouse=(700, 400), n=2)
    s1 = pygame.Surface((C.WIDTH, C.HEIGHT)); s1.fill((20, 60, 90))
    for l in rig.mod.layers:
        l.draw(s1, w)
    rig.key(pygame.K_r, "r")
    rig.key(pygame.K_ESCAPE)
    rig.frame(mouse=(700, 400), n=2)
    s2 = pygame.Surface((C.WIDTH, C.HEIGHT)); s2.fill((20, 60, 90))
    for l in rig.mod.layers:
        l.draw(s2, w)
    # same ui except possibly a fading toast; compare the toolbar and panel region
    area = rig.ui.toolbar.rect
    assert pygame.image.tobytes(s1.subsurface(area), "RGB") == pygame.image.tobytes(s2.subsurface(area), "RGB")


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


# ------------------------------------------------------------------ shop and coins
def _shop_rig(world, coins=60):
    from aquarium.core.economy import Economy
    world.coins = coins
    Economy(world)
    return Rig(world)


def _click_shop(rig, rect_in_panel):
    r = pygame.Rect(rect_in_panel).move(rig.ui.shop.rect.topleft)
    rig.click(r.center)


def test_b_opens_and_closes_the_shop_and_the_button_toggles(world):
    rig = _shop_rig(world)
    assert not rig.ui.shop.open
    rig.key(pygame.K_b, "b")
    assert rig.ui.shop.open and world.ui_modal
    rig.key(pygame.K_b, "b")
    assert not rig.ui.shop.open and not world.ui_modal
    rig.click(rig.ui.toolbar.pos[hud.Toolbar.SHOP])
    assert rig.ui.shop.open
    assert not rig.of(E.FEED)
    rig.click(rig.ui.toolbar.pos[hud.Toolbar.SHOP])
    assert not rig.ui.shop.open


def test_esc_closes_the_shop_first_then_the_sell_popup_first(world):
    rig = _shop_rig(world)
    rig.key(pygame.K_b, "b")
    rig.key(pygame.K_ESCAPE)
    assert not rig.ui.shop.open
    rig.key(pygame.K_b, "b")
    rig.ui.shop.tab = "sell"
    fish = world.fish[0]
    rig.ui.shop.confirm = fish
    rig.key(pygame.K_ESCAPE)             # first Esc only drops the confirmation
    assert rig.ui.shop.open and rig.ui.shop.confirm is None
    rig.key(pygame.K_ESCAPE)
    assert not rig.ui.shop.open


def test_click_outside_the_buy_panel_closes_it_without_acting_on_the_tank(world):
    rig = _shop_rig(world)
    rig.key(pygame.K_2, "2")
    rig.key(pygame.K_b, "b")
    rig.click((100, 500))
    assert not rig.ui.shop.open and not rig.of(E.FEED)
    rig.key(pygame.K_b, "b")
    rig.click((640, 300))                # inside the panel: nothing happens to the tank
    assert rig.ui.shop.open and not rig.of(E.FEED)


def test_buying_emits_buy_and_the_balance_updates(world):
    rig = _shop_rig(world, coins=60)
    n0 = len(world.fish)
    rig.key(pygame.K_b, "b")
    shop = rig.ui.shop
    idx = next(i for i, it in enumerate(shop.items) if it.id == "pencilfish")
    rects = shop._row_rects(idx)
    shop.scroll = 0
    # scroll the pencilfish row into view, then raise the quantity to 3 and buy
    shop.scroll = min(shop._max_scroll(), idx * 84)
    rects = shop._row_rects(idx)
    for _ in range(2):
        _click_shop(rig, rects["plus"])
    assert shop.qty["pencilfish"] == 3
    _click_shop(rig, rects["buy"])
    assert rig.of(E.BUY) == [{"item_id": "pencilfish", "n": 3}]
    assert world.coins == 60 - 15 and len(world.fish) == n0 + 3
    assert rig.of(E.COINS)[-1]["delta"] == -15
    assert any("bought 3" in m for m in rig.ui.toasts.messages)
    assert shop.qty["pencilfish"] == 1


def test_buy_is_disabled_when_coins_are_short_and_says_why(world):
    rig = _shop_rig(world, coins=3)
    rig.key(pygame.K_b, "b")
    shop = rig.ui.shop
    item = next(it for it in shop.items if it.id == "neon_tetra")      # 4 coins
    ok, reason = shop.buy_state(world, item)
    assert not ok and "4 coins" in reason and "3" in reason
    _click_shop(rig, shop._row_rects(shop.items.index(item))["buy"])
    assert not rig.of(E.BUY) and world.coins == 3
    world.coins = 100                                                  # a limit, not money
    betta = next(it for it in shop.items if it.id == "betta")
    world.add_animal("betta")
    ok, reason = shop.buy_state(world, betta)
    assert not ok and "at most 1" in reason


def test_refusal_and_coin_events_show_toasts_and_pulse_the_hud(world):
    rig = _shop_rig(world, coins=10)
    world.events.emit(E.SHOP_REFUSED, item_id="betta", reason="needs 25 coins")
    assert rig.ui.toasts.messages[-1] == "Can't buy: needs 25 coins"
    world.events.emit(E.COINS, delta=3, balance=13, reason="water change")
    assert rig.ui.toasts.messages[-1] == "+3 \u00b7 water change"
    assert rig.ui.coins.flash_sign == 1


def test_sell_flow_asks_for_confirmation_then_emits_sell(world):
    rig = _shop_rig(world, coins=0)
    fish = next(f for f in world.fish if f.species.id == "neon_tetra")
    fish.pos = pygame.Vector2(600, 420)
    rig.key(pygame.K_b, "b")
    shop = rig.ui.shop
    _click_shop(rig, shop._tab_rects()["sell"])
    assert shop.tab == "sell"
    rig.click((604, 424))                                  # near the fish
    assert shop.confirm is fish and not rig.of(E.SELL)
    rig.click((100, 650))                                  # elsewhere cancels
    assert shop.confirm is None and not rig.of(E.SELL)
    rig.click((604, 424))
    sell, _ = shop._popup_buttons()
    rig.click(sell.center)
    assert rig.of(E.SELL) == [{"fish_id": fish.id}]
    assert fish not in world.fish and world.coins == 2     # half of 4 coins
    assert shop.confirm is None and shop.open


def test_enter_confirms_a_sale_and_far_clicks_find_nothing(world):
    rig = _shop_rig(world)
    fish = world.fish[0]
    fish.pos = pygame.Vector2(700, 500)
    rig.key(pygame.K_b, "b")
    rig.ui.shop.tab = "sell"
    rig.click((900, 650))
    assert rig.ui.shop.confirm is None
    rig.click((702, 503))
    rig.key(pygame.K_RETURN)
    assert rig.of(E.SELL)[0]["fish_id"] == fish.id


def test_shop_scrolls_with_the_wheel_and_rest_mode_hides_it(world):
    rig = _shop_rig(world)
    rig.key(pygame.K_b, "b")
    rig.frame([pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=-2)], mouse=(640, 300))
    assert rig.ui.shop.scroll > 0
    rig.frame([pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=50)], mouse=(640, 300))
    assert rig.ui.shop.scroll == 0
    rig.key(pygame.K_r, "r")
    assert not rig.ui.shop.open and world.rest_mode
    rig.key(pygame.K_b, "b")
    assert not rig.ui.shop.open


def test_shop_draws_in_every_state(world):
    rig = _shop_rig(world)
    screen = pygame.display.get_surface()
    rig.key(pygame.K_b, "b")
    for scroll in (0, 200, 9999):
        rig.ui.shop.scroll = scroll
        rig.frame(mouse=(640, 300))
        for l in rig.mod.layers:
            l.draw(screen, world)
    rig.ui.shop.tab = "sell"
    rig.ui.shop.confirm = world.fish[0]
    rig.frame(mouse=(640, 400))
    for l in rig.mod.layers:
        l.draw(screen, world)


# ------------------------------------------------------------------ layout editor
def _on_item(world, item_id, dy=20):
    """A point on the item that no other (smaller) footprint covers."""
    p = world.layout.get(item_id)
    dx = -20 if item_id == "stone_small" else 0
    return (int(p.x) + dx, int(world.terrain.substrate_y(p.x) - dy))


def _drag(rig, start, end, steps=6):
    w = rig.world
    rig.frame([pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=start, button=1)],
              mouse=start, buttons=(True, False, False))
    for i in range(1, steps + 1):
        pos = (int(start[0] + (end[0] - start[0]) * i / steps), int(start[1] + (end[1] - start[1]) * i / steps))
        rig.frame(mouse=pos, buttons=(True, False, False))
    rig.frame([pygame.event.Event(pygame.MOUSEBUTTONUP, pos=end, button=1)], mouse=end,
              buttons=(False, False, False))
    return w


def test_e_toggles_the_editor_and_esc_leaves_it_without_quitting(rig):
    w = rig.world
    rig.key(pygame.K_e, "e")
    assert w.edit_mode and w.ui_modal
    rig.key(pygame.K_ESCAPE)
    assert not w.edit_mode and not w.ui_modal
    rig.key(pygame.K_e, "e")
    rig.click(rig.ui.toolbar.pos[rig.ui.toolbar.EDIT])
    assert not w.edit_mode


def test_editor_and_shop_are_exclusive_and_rest_mode_leaves_the_editor(rig):
    w = rig.world
    rig.key(pygame.K_e, "e")
    rig.key(pygame.K_b, "b")
    assert rig.ui.shop.open and not w.edit_mode
    rig.key(pygame.K_e, "e")
    assert w.edit_mode and not rig.ui.shop.open
    rig.key(pygame.K_r, "r")
    assert w.rest_mode and not w.edit_mode


def test_tools_are_off_while_editing(rig):
    w = rig.world
    rig.key(pygame.K_e, "e")
    rig.key(pygame.K_2, "2")
    assert w.tool == "look"
    rig.click((600, 500))
    assert not rig.of(E.FEED) and not rig.of(E.TAP_GLASS)


def test_dragging_moves_the_preview_and_the_drop_emits_move_item(rig):
    w = rig.world
    rig.key(pygame.K_e, "e")
    x0 = w.layout.get("stone_big").x
    start = _on_item(w, "stone_big")
    rig.frame(mouse=start, n=2)
    assert rig.ui.editor.hover == "stone_big"
    rig.frame([pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=start, button=1)], mouse=start,
              buttons=(True, False, False))
    rig.frame(mouse=(start[0] - 60, start[1]), buttons=(True, False, False))
    assert w.drag_preview["stone_big"][0] == pytest.approx(x0 - 60)
    assert not rig.of(E.MOVE_ITEM)                   # nothing but the preview until the drop
    end = (start[0] - 60, start[1])
    rig.frame([pygame.event.Event(pygame.MOUSEBUTTONUP, pos=end, button=1)], mouse=end,
              buttons=(False, False, False))
    assert not w.drag_preview
    ev = rig.of(E.MOVE_ITEM)
    assert len(ev) == 1 and ev[0]["item_id"] == "stone_big" and ev[0]["x"] == pytest.approx(x0 - 60)


def test_drag_is_clamped_to_the_limits(rig):
    w = rig.world
    rig.key(pygame.K_e, "e")
    lo, hi = w.layout.limits("stone_small")
    _drag(rig, _on_item(w, "stone_small"), (C.WIDTH + 400, 600))
    ev = rig.of(E.MOVE_ITEM)
    assert len(ev) == 1 and ev[0]["x"] == pytest.approx(hi)
    assert hi >= w.layout.get("stone_small").x  # nothing moved: the test world has no core handler


def test_drop_on_a_problem_cancels_with_a_toast(rig):
    w = rig.world
    rig.key(pygame.K_e, "e")
    big, small = w.layout.get("stone_big"), w.layout.get("stone_small")
    start = _on_item(w, "stone_small")
    _drag(rig, start, (int(big.x), start[1]))
    assert not rig.of(E.MOVE_ITEM) and not w.drag_preview
    assert any("Can't place the small stone" in m for m in rig.ui.toasts.messages)
    assert small.x == 1134.0


def test_flip_with_f_and_right_click_emits_move_item(rig):
    w = rig.world
    rig.key(pygame.K_e, "e")
    pos = _on_item(w, "wreck", 60)
    rig.frame(mouse=pos, n=2)
    rig.key(pygame.K_f, "f")
    ev = rig.of(E.MOVE_ITEM)
    assert ev[-1]["item_id"] == "wreck" and ev[-1]["flip"] is True
    rig.click(pos, button=3)
    assert len(rig.of(E.MOVE_ITEM)) == 2 and w.tool == "look"


def test_flip_while_dragging_applies_on_drop(rig):
    w = rig.world
    rig.key(pygame.K_e, "e")
    start = _on_item(w, "diver", 40)
    rig.frame([pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=start, button=1)], mouse=start,
              buttons=(True, False, False))
    rig.frame([pygame.event.Event(KEY, key=pygame.K_f, unicode="f", mod=0)], mouse=start,
              buttons=(True, False, False))
    assert w.drag_preview["diver"][1] is True
    rig.frame([pygame.event.Event(pygame.MOUSEBUTTONUP, pos=start, button=1)], mouse=start)
    assert rig.of(E.MOVE_ITEM)[-1]["flip"] is True


def test_esc_cancels_a_drag_first(rig):
    w = rig.world
    rig.key(pygame.K_e, "e")
    start = _on_item(w, "stone_big")
    rig.frame([pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=start, button=1)], mouse=start,
              buttons=(True, False, False))
    assert w.drag_preview
    rig.frame([pygame.event.Event(KEY, key=pygame.K_ESCAPE, unicode="", mod=0)], mouse=start,
              buttons=(True, False, False))
    assert not w.drag_preview and w.edit_mode


def test_reset_asks_for_confirmation_then_emits_layout_reset(rig):
    w = rig.world
    rig.key(pygame.K_e, "e")
    rig.frame(mouse=(600, 300))
    rig.ui.draw(pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA), w)
    rig.click(rig.ui.editor.rects["reset"].center)
    assert rig.ui.editor.confirm and not rig.of(E.LAYOUT_RESET)
    rig.ui.draw(pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA), w)
    rig.click(rig.ui.editor.rects["no"].center)
    assert not rig.ui.editor.confirm and not rig.of(E.LAYOUT_RESET)
    rig.ui.draw(pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA), w)
    rig.click(rig.ui.editor.rects["reset"].center)
    rig.key(pygame.K_RETURN)
    assert len(rig.of(E.LAYOUT_RESET)) == 1 and not rig.ui.editor.confirm and w.edit_mode


def test_layout_refused_shows_a_toast(rig):
    rig.world.events.emit(E.LAYOUT_REFUSED, item_id="diver", reason="too close to the big stone")
    assert any("diver" in m and "too close" in m for m in rig.ui.toasts.messages)


def test_toolbar_still_clears_the_pipe_with_the_edit_button(rig):
    tb = rig.ui.toolbar
    assert tb.rect.right <= 1200 and tb.rect.x > 330
