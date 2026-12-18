"""Turns mouse and keyboard input into events and draws the whole UI.

The UI keeps its own clock in real seconds (it keeps running while the tank is
frozen), so rate limits, toasts and animations behave the same in every mode and
in headless runs.
"""

from __future__ import annotations

import pygame

from aquarium.core import config as C
from aquarium.core import events as E
from aquarium.core import layers as Z

from . import art, editor, hud, shop, style as S

FEED_GAP, SCRUB_GAP, SIPHON_GAP, MIST_GAP = 0.4, 0.05, 0.1, 0.5
SCRUB_STILL_GAP = 0.2  # a motionless held scraper still reports (keeps the sound loop alive)
FEED_AMOUNT, SCRUB_RADIUS, SIPHON_RADIUS = 16, 40.0, 30.0
CHANGE_SECONDS, CHANGE_FRACTION = 4.0, 0.25
TAP_MEMORY = 1.2  # s; taps within this window make the next one stronger

# Where a tool cursor rests before the mouse has ever been seen (headless runs).
PARKED = {"mist": (330, 66), "feed": (860, 150)}
PARKED_DEFAULT = (780, 440)


def _surface_left(terrain) -> float:
    """x where the open water surface starts (right edge of the land at the water line)."""
    y = terrain.water_top
    edges = [0.0]
    pts = terrain.land_polygon
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        if y0 != y1 and min(y0, y1) <= y <= max(y0, y1):
            edges.append(x0 + (x1 - x0) * (y - y0) / (y1 - y0))
    return max(edges) + 10.0


class UI:
    """The `ui` system and its single layer."""

    z = Z.UI

    def __init__(self, world) -> None:
        self.toolbar = hud.Toolbar()
        self.panel = hud.InfoPanel()
        self.help = hud.HelpOverlay()
        self.toasts = hud.Toasts()
        self.pill = hud.ProgressPill()
        self.tag = hud.FishTag()
        self.coins = hud.CoinPill(world.coins)
        self.shop = shop.Shop(world)
        self.editor = editor.Editor()
        self.cursors = {"feed": art.food_can(), "scrub": art.scraper(), "tap": art.finger(),
                        "mist": art.spray_bottle()}
        self.intake = art.intake()
        self.tube = art.Tube()
        self.rings = (art.ring_frames(130, 28), art.ring_frames(210, 46))
        self.spray = art.spray_frames(world.seed + 71)
        self.water_left = _surface_left(world.terrain)

        self.now = 0.0
        self.was_fullscreen = world.fullscreen
        self.hidden = False
        self.was_frozen = world.frozen
        self.was_rest = world.rest_mode
        self.pressed = False            # left button gesture that started on the tank
        self.tube_side = 1
        self.change: float | None = None  # seconds into a water change
        self.next_at = {"feed": 0.0, "scrub": 0.0, "siphon": 0.0, "mist": 0.0}
        self.last_scrub: tuple[int, int] | None = None
        self.taps: list[float] = []
        self.ring_fx: list[tuple[float, tuple[int, int], int]] = []  # born, pos, strong
        self.spray_at = -10.0
        self.pinch_at = -10.0
        self.mouse = (0, 0)
        self.mouse_seen = False
        self.mouse_inside = True
        self.cursor_visible: bool | None = None

        world.events.on(E.LIGHTS, self._on_lights)
        world.events.on(E.WATER_CHANGE, self._on_water_change)
        world.events.on(E.MIST, self._on_mist)
        world.events.on(E.TAP_GLASS, self._on_tap)
        world.events.on(E.COINS, self._on_coins)
        world.events.on(E.SHOP_REFUSED, self._on_refused)
        world.events.on(E.LAYOUT_REFUSED, self._on_layout_refused)
        world.events.on(E.LAYOUT_CHANGED, self._on_layout_changed)
        world.edit_mode = False
        world.drag_preview.clear()
        world.ui_modal = False          # core: Esc must not quit while a ui modal is open

    # ----------------------------------------------------------------- events
    def _on_lights(self, on=None) -> None:
        message = "Lights: schedule" if on is None else ("Lights on" if on else "Lights off")
        self.toasts.add(message, self.now, "lights")

    def _on_water_change(self, fraction: float) -> None:
        self.toasts.add(f"Water change {fraction * 100:.0f} % done", self.now, "water")

    def _on_mist(self, pos) -> None:
        self.spray_at = self.now

    def _on_tap(self, pos, strength: float) -> None:
        self.ring_fx.append((self.now, (int(pos[0]), int(pos[1])), int(strength > 0.6)))
        del self.ring_fx[:-6]

    def _on_coins(self, delta: int, balance: int, reason: str) -> None:
        sign = "+" if delta >= 0 else "\u2212"
        self.toasts.add(f"{sign}{abs(delta)} \u00b7 {reason}", self.now, "coins")
        self.coins.pulse(delta, self.now)

    def _on_refused(self, item_id: str, reason: str) -> None:
        verb = "sell" if reason.startswith("the shop only takes") else "buy"
        self.toasts.add(f"Can't {verb}: {reason}", self.now, "shop")

    def _on_layout_refused(self, item_id: str, reason: str) -> None:
        self.toasts.add(f"Can't place the {editor.name_of(item_id).lower()}: {reason}", self.now, "layout")

    def _on_layout_changed(self, item_id: str) -> None:
        if item_id == "*":
            self.toasts.add("Layout reset", self.now, "layout")

    # ----------------------------------------------------------------- update
    def update(self, world, dt: float) -> None:
        # dt is simulated seconds (0 while frozen): dt / speed is the real frame time, else one frame.
        real = dt / world.speed if dt > 0 and world.speed > 0 else 1.0 / C.FPS
        self.now += min(real, 0.1)
        inp = world.input
        force = False

        if tuple(inp.mouse_pos) != (0, 0):
            self.mouse_seen = True
        self.mouse = tuple(inp.mouse_pos)

        for ev in inp.events:
            if world.rest_mode:  # rest mode: only R and Esc do anything
                if ev.type == pygame.KEYDOWN and (ev.key in (pygame.K_r, pygame.K_ESCAPE)):
                    self._set_rest(world, False)
                continue
            if ev.type == pygame.KEYDOWN:
                force |= self._key(world, ev)
            elif ev.type == pygame.MOUSEBUTTONDOWN:
                self.mouse_seen = True
                if ev.button == 1:
                    self._left_down(world, ev.pos)
                elif ev.button == 3:
                    if self.editor.active:
                        self.editor.flip_item(world, ev.pos)
                    else:
                        world.tool = "look"
                        self.pressed = False
            elif ev.type == pygame.MOUSEWHEEL:
                self.shop.wheel(ev.y)
            elif ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
                self.pressed = False
                self._drop(world)
            elif ev.type == pygame.WINDOWLEAVE:
                self.mouse_inside = False
            elif ev.type in (pygame.WINDOWENTER, pygame.MOUSEMOTION):
                self.mouse_inside = True

        if world.fullscreen != self.was_fullscreen:
            self.was_fullscreen = world.fullscreen
            self.toasts.add("Full screen (Esc or F11 to leave)" if world.fullscreen
                            else "Windowed", self.now, "fullscreen")

        if world.frozen != self.was_frozen:
            self.was_frozen = world.frozen
            self.toasts.add("Tank frozen: nothing changes until you unfreeze it" if world.frozen
                            else "Tank unfrozen", self.now, "freeze")
        if world.rest_mode != self.was_rest:  # changed outside ui (e.g. loaded or scripted)
            self._set_rest(world, world.rest_mode)

        if not inp.mouse_buttons[0] or world.rest_mode:
            self.pressed = False
            if self.editor.drag is not None:   # the button went up without an event
                self._drop(world)
        if self.editor.active:
            if world.rest_mode:
                self.editor.leave(world)
            else:
                free = (self.mouse_seen and self.mouse_inside and not self.help.visible
                        and not self._over_toolbar(self.mouse) and not self.editor.over_banner(self.mouse))
                self.editor.update(world, self.mouse, free)
        if self.pressed and not self.help.visible:
            self._hold(world, self.mouse)

        if self.change is not None and not world.frozen:
            self.change += min(real, 0.1)
            if self.change >= CHANGE_SECONDS - 1e-6:
                self.change = None
                world.events.emit(E.WATER_CHANGE, fraction=CHANGE_FRACTION)

        if self.mouse[0] > C.WIDTH - 170:
            self.tube_side = -1
        elif self.mouse[0] < C.WIDTH - 230:
            self.tube_side = 1

        self.toasts.update(self.now)
        self.coins.update(world.coins, self.now)
        world.ui_modal = self.shop.open or self.editor.active
        self.ring_fx = [r for r in self.ring_fx if self.now - r[0] < 0.6]
        if not (self.hidden or world.rest_mode):
            self.panel.refresh(world, self.now, force)
        # Hover opens the panel, but not while a tool is being used over it (misting the land).
        can_hover = (self.mouse_seen and self.mouse_inside and not self.pressed
                     and not self.hidden and not self.help.visible and not world.rest_mode)
        self.panel.hover(self.mouse if can_hover else None)

        visible = not (self._custom_cursor(world) or world.rest_mode)
        if visible != self.cursor_visible:
            self.cursor_visible = visible
            pygame.mouse.set_visible(visible)

    def _key(self, world, ev) -> bool:
        """Handle a key; True when the info panel should refresh at once."""
        key, char = ev.key, getattr(ev, "unicode", "")
        if key == pygame.K_ESCAPE:
            if self.editor.active:
                self.editor.escape(world)
            else:
                self.shop.escape()
            return False
        if self.editor.active:
            if self.editor.confirm and key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.editor.confirm_reset(world)
                return False
            if key == pygame.K_f:
                self.editor.flip_item(world, self.mouse)
                return False
            if key == pygame.K_e:
                self.editor.toggle(world)
                return False
            if key == pygame.K_b:
                self.editor.leave(world)
                self.shop.toggle()
                return False
            if char in "1234567" and char:   # the tank tools are off while editing
                return False
        if self.shop.confirm is not None and key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.shop.confirm_sell(world)
            return False
        for tool, digit, _ in hud.TOOLS:
            if char == digit or key in (getattr(pygame, f"K_{digit}"), getattr(pygame, f"K_KP{digit}")):
                self._select(world, tool)
                return False
        if key == pygame.K_b:
            self.shop.toggle()
        elif key == pygame.K_e:
            self._toggle_editor(world)
        elif key == pygame.K_l:
            self._cycle_lights(world)
        elif key == pygame.K_SPACE:
            world.events.emit(E.FREEZE, on=None)
        elif key == pygame.K_r:
            self._set_rest(world, True)
        elif key == pygame.K_t:
            self._toggle_heater(world)
        elif key in (pygame.K_PLUS, pygame.K_KP_PLUS, pygame.K_EQUALS) or char == "+":
            self._setpoint(world, 0.5)
        elif key in (pygame.K_MINUS, pygame.K_KP_MINUS) or char in ("-", "\u2212"):
            self._setpoint(world, -0.5)
        elif key == pygame.K_m:
            world.muted = not world.muted
            self.toasts.add("Sound muted" if world.muted else "Sound on", self.now, "volume")
        elif char == "[" or key == pygame.K_LEFTBRACKET:
            self._volume(world, -0.1)
        elif char == "]" or key == pygame.K_RIGHTBRACKET:
            self._volume(world, 0.1)
        elif key == pygame.K_TAB:
            self.panel.expanded = not self.panel.expanded
        elif key == pygame.K_h or char == "?":
            self.help.visible = not self.help.visible
            self.hidden = False
            self.pressed = False
        elif key == pygame.K_u:
            self.hidden = not self.hidden
            self.editor.leave(world)
            self.help.visible = False
            self.shop.close()
        else:
            return False
        return True

    def _cycle_lights(self, world) -> None:
        order = {None: True, True: False, False: None}
        world.events.emit(E.LIGHTS, on=order[world.lights_override])

    def _toggle_editor(self, world) -> None:
        if not self.editor.active:
            self.shop.close()
            self.help.visible = False
            self.pressed = False
        self.editor.toggle(world)

    def _drop(self, world) -> None:
        """The button went up: drop the dragged item (or refuse it with a toast)."""
        if self.editor.drag is None:
            return
        item = self.editor.drag
        reason = self.editor.release(world)
        if reason:
            self.toasts.add(f"Can't place the {editor.name_of(item).lower()}: {reason}", self.now, "layout")

    def _toggle_heater(self, world) -> None:
        world.heater_on = not world.heater_on
        self.toasts.add(f"Heater on · {world.heater_setpoint:.1f} °C" if world.heater_on
                        else "Heater off", self.now, "heater")

    def _setpoint(self, world, step: float) -> None:
        lo, hi = C.HEATER_RANGE_C
        world.heater_setpoint = round(min(max(world.heater_setpoint + step, lo), hi) * 2) / 2
        self.toasts.add(f"Heater {world.heater_setpoint:.1f} °C", self.now, "heater")

    def _set_rest(self, world, on: bool) -> None:
        """Enter or leave rest mode (every ui element hidden, clicks ignored)."""
        world.rest_mode = on
        self.was_rest = on
        self.pressed = False
        self.help.visible = False
        if on:
            self.shop.close()
            self.editor.leave(world)
            self.toasts.add("Press R to show the controls", self.now, "rest")
        else:
            self.toasts.items = [t for t in self.toasts.items if t.kind != "rest"]

    def _volume(self, world, step: float) -> None:
        world.volume = round(min(max(world.volume + step, 0.0), 1.0), 2)
        muted = " (muted)" if world.muted else ""
        self.toasts.add(f"Volume {world.volume * 100:.0f} %{muted}", self.now, "volume")

    def _select(self, world, tool: str) -> None:
        if self.editor.active:
            return
        self.shop.close()
        if tool == "water_change":
            if self.change is None:
                self.change = 0.0
            return
        if tool != world.tool:
            world.tool = tool
            self.pressed = False

    # ------------------------------------------------------------------ mouse
    def _over_toolbar(self, pos) -> bool:
        return not self.hidden and self.toolbar.rect.collidepoint(pos)

    def _left_down(self, world, pos) -> None:
        if self.help.visible:
            self.help.visible = False
            return
        if self._over_toolbar(pos):
            tool = self.toolbar.hit(pos)
            if tool == hud.Toolbar.FS:
                world.events.emit(E.FULLSCREEN, on=None)
            elif tool == hud.Toolbar.LIGHTS:
                self._cycle_lights(world)
            elif tool == hud.Toolbar.FREEZE:
                world.events.emit(E.FREEZE, on=None)
            elif tool == hud.Toolbar.REST:
                self._set_rest(world, True)
            elif tool == hud.Toolbar.HEATER:
                self._toggle_heater(world)
            elif tool == hud.Toolbar.SHOP:
                self.editor.leave(world)
                self.shop.toggle()
                self.pressed = False
            elif tool == hud.Toolbar.EDIT:
                self._toggle_editor(world)
            elif tool is not None and self.editor.active:
                pass                      # the tank tools are off while editing
            elif tool is not None:
                self._select(world, tool)
            return
        if self.editor.active:
            if self.editor.banner_click(world, pos) is None and not self.editor.over_banner(pos):
                self.editor.press(world, pos)
            return
        if self.shop.open:               # clicks belong to the shop (panel, outside, sell pick)
            self.shop.click(world, pos)
            return
        self.pressed = True
        self.last_scrub = None
        if world.tool == "tap":
            self.taps = [t for t in self.taps if self.now - t < TAP_MEMORY]
            strength = min(1.0, 0.35 + 0.22 * len(self.taps))
            self.taps.append(self.now)
            world.events.emit(E.TAP_GLASS, pos=pygame.Vector2(pos), strength=strength)
        elif world.tool == "feed":
            self._feed(world, pos)
        else:
            self._hold(world, pos)

    def _feed(self, world, pos) -> None:
        if not self._ready("feed", FEED_GAP):
            return
        x = min(max(float(pos[0]), self.water_left), C.WIDTH - 10.0)
        self.pinch_at = self.now
        world.events.emit(E.FEED, pos=pygame.Vector2(x, world.terrain.water_top), amount=FEED_AMOUNT)

    def _ready(self, name: str, gap: float) -> bool:
        if self.now < self.next_at[name] - 1e-6:
            return False
        self.next_at[name] = self.now + gap
        return True

    def _hold(self, world, pos) -> None:
        """Repeated action of the tools used by holding the button."""
        if self._over_toolbar(pos):
            return
        in_water = pos[1] > world.terrain.water_top
        if world.tool == "scrub":
            # next_at is one SCRUB_GAP after the last event; a still scraper waits longer.
            still = 0.0 if pos != self.last_scrub else SCRUB_STILL_GAP - SCRUB_GAP
            if in_water and self.now >= self.next_at["scrub"] + still - 1e-6:
                self.next_at["scrub"] = self.now + SCRUB_GAP
                self.last_scrub = pos
                world.events.emit(E.SCRUB, pos=pygame.Vector2(pos), radius=SCRUB_RADIUS)
        elif world.tool == "siphon":
            if in_water and self._ready("siphon", SIPHON_GAP):
                world.events.emit(E.SIPHON, pos=pygame.Vector2(pos), radius=SIPHON_RADIUS)
        elif world.tool == "mist":
            if not in_water and self._ready("mist", MIST_GAP):
                world.events.emit(E.MIST, pos=pygame.Vector2(pos))

    # ------------------------------------------------------------------- draw
    def _custom_cursor(self, world) -> bool:
        """True when a tool cursor replaces the system arrow."""
        if world.tool not in self.cursors and world.tool != "siphon":
            return False
        if self.editor.active:
            return False
        if self.help.visible or not self.mouse_inside or world.rest_mode or self.shop.open:
            return False
        return not (self.mouse_seen and self._over_toolbar(self.mouse))

    def draw(self, screen: pygame.Surface, world) -> None:
        if world.rest_mode:  # nothing but the entry hint
            self.toasts.draw(screen, self.now, C.HEIGHT - 16, only="rest")
            return
        for born, pos, strong in self.ring_fx:
            frames = self.rings[strong]
            i = int((self.now - born) / 0.6 * len(frames))
            if i < len(frames):
                frames[i].blit(screen, pos)

        tool = world.tool
        pos = self.mouse if self.mouse_seen else PARKED.get(tool, PARKED_DEFAULT)
        custom = self._custom_cursor(world)
        if custom:
            self._draw_cursor(screen, world, tool, pos)
        elif self.spray_at + 0.4 > self.now and tool == "mist":
            self._draw_spray(screen, pos)

        change = None if self.change is None else min(1.0, self.change / CHANGE_SECONDS)
        if not self.hidden:
            hover = self.toolbar.hit(self.mouse) if self.mouse_seen and self.mouse_inside else None
            if tool == "look" and self.mouse_seen and self.mouse_inside and hover is None \
                    and not self.help.visible and not self.shop.open and not self.editor.active:
                fish = self.tag.find(world, pos)
                if fish is not None:
                    self.tag.draw(screen, fish)
            self.panel.draw(screen)
            shown = self.panel.shown
            self.coins.draw(screen, (self.panel.POS[0] + (shown.get_width() if shown else 0) + 8,
                                     self.panel.POS[1]), self.now)
            self.shop.draw(screen, world, self.mouse, self.now)
            self.toolbar.draw(screen, tool, hover, change, world.fullscreen,
                              world.lights_override, world.frozen,
                              (world.heater_on, world.heater_setpoint, world.heater_heating),
                              self.shop.open, self.editor.active)
            if self.editor.active:
                self.editor.draw(screen, world, self.mouse, self.toolbar.rect.x - 10)
            if change is not None:
                self.pill.draw(screen, change)
            bottom = C.HEIGHT - (66 if change is not None else 16)
            if not self.help.visible:
                self.toasts.draw(screen, self.now, bottom)
        self.help.draw(screen)

    def _draw_cursor(self, screen, world, tool: str, pos) -> None:
        if tool == "siphon":
            sucking = self.pressed and pos[1] > world.terrain.water_top
            top = (pos[0], pos[1] - 45)
            self.tube.draw(screen, top, self.tube_side, self.now if sucking else None)
            self.intake.blit(screen, pos)
            return
        if tool == "mist":
            self._draw_spray(screen, pos)
        if tool == "feed" and self.now - self.pinch_at < 0.25:  # little shake of the can
            pos = (pos[0], pos[1] + (3 if int((self.now - self.pinch_at) * 24) % 2 == 0 else 0))
        elif tool == "tap" and self.pressed:
            pos = (pos[0], pos[1] - 2)
        self.cursors[tool].blit(screen, pos)

    def _draw_spray(self, screen, pos) -> None:
        age = (self.now - self.spray_at) / 0.4
        if 0.0 <= age < 1.0:
            self.spray[int(age * len(self.spray))].blit(screen, pos)


def clear_caches() -> None:
    """Forget fonts and surfaces from a previous pygame session."""
    S.clear_caches()
    hud._PILLS.clear()
    shop.clear_caches()
