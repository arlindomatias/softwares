"""Turns mouse and keyboard input into events and draws the whole UI.

The UI keeps its own clock in real seconds (it keeps running while the tank is
frozen), so rate limits, toasts and animations behave the same in every mode and
in headless runs.
"""

from __future__ import annotations

import math

import pygame

from aquarium.core import config as C
from aquarium.core import events as E
from aquarium.core import layers as Z

from . import art, editor, hud, news, shop, style as S

FEED_GAP, SCRUB_GAP, SIPHON_GAP, MIST_GAP = 0.4, 0.05, 0.1, 0.5
SCRUB_STILL_GAP = 0.2  # a motionless held scraper still reports (keeps the sound loop alive)
FEED_AMOUNT, SCRUB_RADIUS, SIPHON_RADIUS = 16, 40.0, 30.0
CHANGE_SECONDS, CHANGE_FRACTION = 4.0, 0.25
TAP_MEMORY = 1.2  # s; taps within this window make the next one stronger
ZOOM_STEP = 1.15  # per wheel notch
DRAG_PX = 5       # a press that moves less than this is a click, not a drag
FLASH = 0.15      # s, white flash of a photo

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
        self.tank_id = world.tank_id
        self.toolbar = hud.Toolbar(world.tank_id)
        self.panel = hud.InfoPanel()
        self.help = hud.HelpOverlay(world.tank_id)
        self.photo_hint = S.text("Wheel: zoom   \u00b7   drag: move   \u00b7   click or Enter: take the photo"
                                 "   \u00b7   Esc or P: leave", S.TEXT, 13).copy()
        self.photo_hint.set_alpha(140)
        self.toasts = hud.Toasts()
        self.pill = hud.ProgressPill()
        self.tag = hud.FishTag()
        self.stream_pill = hud.StreamPill()
        self.stream_ask = False                 # the "Start the live stream?" popup is open
        self.stream_seen: tuple = ("off", "", "")
        self.news = news.LifeNews(world, self.toasts)
        self.coins = hud.CoinPill(world.coins)
        self.zoom_pill = hud.ZoomPill()
        self.shop = shop.Shop(world)
        self.editor = editor.Editor(world.tank_id)
        self.scissors = art.scissor_frames()     # idle (open) .. closed
        self.cut_at = -10.0                      # time of the last snip
        self.cursors = {"feed": art.food_can(), "scrub": art.scraper(), "tap": art.finger(),
                        "mist": art.spray_bottle(), "prune": self.scissors[0]}
        self.intake = art.intake()
        self.tube = art.Tube()
        self.rings = (art.ring_frames(130, 28), art.ring_frames(210, 46))
        self.spray = art.spray_frames(world.seed + 71)
        self.water_left = _surface_left(world.terrain)
        self.flora = world.flora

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
        self.drag_btn: int | None = None   # button of a pan / click gesture (1 only in photo mode, 2, 3)
        self.drag_last = self.drag_start = (0, 0)
        self.drag_panning = False
        self.drag_moved = 0.0
        self.drag_frame = 0
        self.frame = 0
        self.flash_at = -10.0
        self.flash = pygame.Surface((C.WIDTH, C.HEIGHT))
        self.flash.fill((255, 255, 255))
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
        world.events.on(E.PRUNED, self._on_pruned)
        world.events.on(E.PHOTO, self._on_photo)
        world.events.on(E.PHOTO_SAVED, self._on_photo_saved)
        world.edit_mode = False
        world.photo_mode = False
        world.drag_preview.clear()
        world.ui_modal = False          # core: Esc must not quit while a ui modal is open

    # ----------------------------------------------------------------- events
    def _on_lights(self, on=None) -> None:
        message = "Lights: schedule" if on is None else ("Lights on" if on else "Lights off")
        self.toasts.add(message, self.now, "lights")

    def _on_water_change(self, fraction: float) -> None:
        if self.tank_id == "saltwater":
            self.toasts.add(f"Saltwater change {fraction * 100:.0f} % done (35 ppt)", self.now, "water")
        else:
            self.toasts.add(f"Water change {fraction * 100:.0f} % done", self.now, "water")

    def _on_mist(self, pos) -> None:
        self.spray_at = self.now

    def _on_tap(self, pos, strength: float) -> None:
        # Stored in tank coordinates: the ring follows the glass when the view moves.
        self.ring_fx.append((self.now, (float(pos[0]), float(pos[1])), int(strength > 0.6)))
        del self.ring_fx[:-6]

    def _on_coins(self, delta: int, balance: int, reason: str) -> None:
        sign = "+" if delta >= 0 else "\u2212"
        self.toasts.add(f"{sign}{abs(delta)} \u00b7 {reason}", self.now, "coins")
        self.coins.pulse(delta, self.now)

    def _on_refused(self, item_id: str, reason: str) -> None:
        verb = "sell" if reason.startswith("the shop only takes") else "buy"
        self.toasts.add(f"Can't {verb}: {reason}", self.now, "shop")

    def _on_layout_refused(self, item_id: str, reason: str) -> None:
        self.toasts.add(f"Can't place the {editor.name_of(item_id, self.tank_id).lower()}: {reason}", self.now, "layout")

    def _on_pruned(self, plant_id: str, pos, amount: float) -> None:
        name = editor.name_of(plant_id, self.tank_id).lower()
        plant = self.flora.plants.get(plant_id)
        if self.tank_id != "saltwater":
            text = f"Pruned the {name}"
        elif plant is not None and plant.kind == "coral":
            text = f"Fragged the {name}"
        else:
            text = f"Trimmed the {name}"
        self.toasts.add(text, self.now, "prune")

    def _on_photo(self) -> None:
        self.flash_at = self.now

    def _on_photo_saved(self, path: str) -> None:
        self.toasts.add("Photo saved" if path else "Could not save the photo", self.now, "photo")

    def _on_layout_changed(self, item_id: str) -> None:
        if item_id == "*":
            self.toasts.add("Layout reset", self.now, "layout")

    # ----------------------------------------------------------------- update
    def update(self, world, dt: float) -> None:
        # dt is simulated seconds (0 while frozen): dt / speed is the real frame time, else one frame.
        real = dt / world.speed if dt > 0 and world.speed > 0 else 1.0 / C.FPS
        self.now += min(real, 0.1)
        self.news.update(self.now)
        inp = world.input
        force = False

        if tuple(inp.mouse_pos) != (0, 0):
            self.mouse_seen = True
        self.mouse = tuple(inp.mouse_pos)

        self.frame += 1
        self._drag_step(world)
        for ev in inp.events:
            t = ev.type
            if t == pygame.MOUSEWHEEL:
                self.mouse_seen = True
                self._wheel(world, ev.y)
            elif t == pygame.MOUSEBUTTONDOWN and (ev.button in (2, 3)
                                                  or (ev.button == 1 and world.photo_mode)):
                self.mouse_seen = True
                self._drag_start(ev.button, ev.pos)
            elif t == pygame.MOUSEBUTTONUP and ev.button == self.drag_btn:
                self._drag_end(world, ev.pos)
            elif world.rest_mode:  # rest mode: only R and Esc do anything
                if t == pygame.KEYDOWN and (ev.key in (pygame.K_r, pygame.K_ESCAPE)):
                    self._set_rest(world, False)
            elif world.photo_mode:
                if t == pygame.KEYDOWN:
                    self._photo_key(world, ev)
            elif t == pygame.KEYDOWN:
                force |= self._key(world, ev)
            elif t == pygame.MOUSEBUTTONDOWN:
                self.mouse_seen = True
                if ev.button == 1:
                    self._left_down(world, ev.pos)
            elif t == pygame.MOUSEBUTTONUP and ev.button == 1:
                self.pressed = False
                self._drop(world)
            elif t == pygame.WINDOWLEAVE:
                self.mouse_inside = False
            elif t in (pygame.WINDOWENTER, pygame.MOUSEMOTION):
                self.mouse_inside = True

        if self.drag_btn is not None and self.frame > self.drag_frame \
                and not inp.mouse_buttons[{1: 0, 2: 1, 3: 2}[self.drag_btn]]:
            self._drag_end(world, self.mouse)   # the release event never came (focus change)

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
                self.editor.update(world, world.camera.to_world(self.mouse), free)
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
        self._stream_watch(world)
        world.ui_modal = self.shop.open or self.editor.active or world.photo_mode or self.stream_ask
        self.ring_fx = [r for r in self.ring_fx if self.now - r[0] < 0.6]
        if not (self.hidden or world.rest_mode or world.photo_mode):
            self.panel.refresh(world, self.now, force)
        # Hover opens the panel, but not while a tool is being used over it (misting the land).
        can_hover = (self.mouse_seen and self.mouse_inside and not self.pressed
                     and not self.hidden and not self.help.visible and not world.rest_mode
                     and not world.photo_mode)
        self.panel.hover(self.mouse if can_hover else None)

        visible = not (self._custom_cursor(world) or world.rest_mode)
        if visible != self.cursor_visible:
            self.cursor_visible = visible
            pygame.mouse.set_visible(visible)

    def _key(self, world, ev) -> bool:
        """Handle a key; True when the info panel should refresh at once."""
        key, char = ev.key, getattr(ev, "unicode", "")
        if self.stream_ask:                 # the popup owns the keyboard
            if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.stream_ask = False
                world.events.emit(E.STREAM, on=True)
            elif key in (pygame.K_ESCAPE, pygame.K_n):
                self.stream_ask = False
            return False
        if key == pygame.K_F2:
            self._switch_tank(world)
            return False
        if key == pygame.K_ESCAPE:
            if self.editor.active:
                self.editor.escape(world)
            else:
                self.shop.escape()
            return False
        if key in (pygame.K_0, pygame.K_KP0, pygame.K_HOME):
            world.camera.reset()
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
            if char in "12345678" and char:   # the tank tools are off while editing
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
        elif key == pygame.K_p:
            self._set_photo(world, True)
        elif key == pygame.K_v:
            self._toggle_stream(world)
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

    # ----------------------------------------------------------------- camera
    def _wheel(self, world, dy: float) -> None:
        """The wheel scrolls the open shop, else zooms at the mouse (not over the help)."""
        if self.shop.open:
            self.shop.wheel(dy)
        elif not self.help.visible and dy:
            world.camera.zoom_at(self.mouse, ZOOM_STEP ** dy)

    def _drag_start(self, button: int, pos) -> None:
        if self.drag_btn is None:
            self.drag_btn, self.drag_frame = button, self.frame
            self.drag_start = self.drag_last = tuple(pos)
            self.drag_moved, self.drag_panning = 0.0, False

    def _drag_step(self, world) -> None:
        """Pan with the mouse while a drag button is held (after DRAG_PX it is a drag, not a click)."""
        if self.drag_btn is None:
            return
        cur = self.mouse
        self.drag_moved = max(self.drag_moved, math.hypot(cur[0] - self.drag_start[0],
                                                           cur[1] - self.drag_start[1]))
        if not self.drag_panning and self.drag_moved >= DRAG_PX:
            self.drag_panning = True
            self.drag_last = self.drag_start
        if self.drag_panning:
            world.camera.pan(cur[0] - self.drag_last[0], cur[1] - self.drag_last[1])
            self.drag_last = cur

    def _drag_end(self, world, pos) -> None:
        """Button released: a drag ends, a click without movement acts (photo, flip, back to Look)."""
        self._drag_step(world)
        btn, panned = self.drag_btn, self.drag_panning
        self.drag_btn, self.drag_panning = None, False
        if panned or world.rest_mode:
            return
        if world.photo_mode:
            if btn == 1:
                world.events.emit(E.PHOTO)
        elif btn == 3:
            if self.editor.active:
                self.editor.flip_item(world, world.camera.to_world(pos))
            else:
                world.tool = "look"
                self.pressed = False

    def _set_photo(self, world, on: bool) -> None:
        """Enter or leave photo mode (ui hidden, wheel and drag frame the picture)."""
        if on == world.photo_mode:
            return
        world.photo_mode = on
        self.pressed = False
        self.drag_btn = None
        if on:
            self.shop.close()
            self.editor.leave(world)
            self.help.visible = False

    def _photo_key(self, world, ev) -> None:
        if ev.key in (pygame.K_ESCAPE, pygame.K_p):
            self._set_photo(world, False)
        elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            world.events.emit(E.PHOTO)
        elif ev.key in (pygame.K_0, pygame.K_KP0, pygame.K_HOME):
            world.camera.reset()

    def _reset_modals(self, world) -> None:
        """Close every panel and gesture, so nothing stale is waiting when this tank returns."""
        self.shop.close()
        self.editor.leave(world)
        self.help.visible = False
        self.stream_ask = False
        self.pressed = False
        self.change = None
        self.drag_btn, self.drag_panning = None, False
        world.drag_preview.clear()
        world.ui_modal = False
        self.cursor_visible = None

    def _switch_tank(self, world) -> None:
        """F2 / button: leave this tank (modals closed); core switches between frames."""
        self._reset_modals(world)
        world.events.emit(E.SWITCH_TANK, tank_id=None)

    def set_active(self, world, active: bool) -> None:
        """Called by core on a tank switch: clean state on leaving, a label toast on arriving."""
        self._reset_modals(world)
        self.mouse_seen = False
        if active:
            self.toasts.items = []
            text = ("Saltwater aquarium \u00b7 35 ppt" if self.tank_id == "saltwater"
                    else "Freshwater aquarium")
            self.toasts.add(text, self.now, "tank")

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
            self.toasts.add(f"Can't place the {editor.name_of(item, self.tank_id).lower()}: {reason}", self.now, "layout")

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
            self._set_photo(world, False)
            self.shop.close()
            self.editor.leave(world)
            self.toasts.add("Press R to show the controls", self.now, "rest")
        else:
            self.toasts.items = [t for t in self.toasts.items if t.kind != "rest"]

    # ------------------------------------------------------------ live stream
    @staticmethod
    def _stream_state(world) -> str:
        """"unavailable" | "off" | "connecting" | "live" | "error" for the toolbar and the pill."""
        st = world.stream
        if st is None or not st.available():
            return "unavailable"
        return st.status

    def _toggle_stream(self, world) -> None:
        """Button / V: stop while live (no question), else ask before going public."""
        state = self._stream_state(world)
        if state == "unavailable":
            why = ("Live stream is off in this run" if world.stream is None
                   else "Live stream needs ffmpeg, which was not found")
            self.toasts.add(why, self.now, "stream")
        elif state in ("live", "connecting"):
            world.events.emit(E.STREAM, on=False)
        else:
            self.shop.close()
            self.stream_ask = True
            self.pressed = False

    def _stream_ask_click(self, world, pos) -> None:
        start, cancel = self._stream_buttons()
        self.stream_ask = False
        if start.collidepoint(pos):
            world.events.emit(E.STREAM, on=True)

    @staticmethod
    def _stream_rect() -> pygame.Rect:
        return pygame.Rect(0, 0, 400, 112).move((C.WIDTH - 400) // 2, 250)

    def _stream_buttons(self) -> tuple[pygame.Rect, pygame.Rect]:
        r = self._stream_rect()
        return (pygame.Rect(r.x + 30, r.bottom - 42, 150, 30), pygame.Rect(r.right - 30 - 150, r.bottom - 42, 150, 30))

    def _draw_stream_ask(self, screen, mouse) -> None:
        r = self._stream_rect()
        screen.blit(S.panel(r.w, r.h, radius=12, color=(10, 16, 20, 238), edge=(190, 215, 220, 90)), r)
        title = S.text("Start the live stream?", S.TEXT, 15, bold=True)
        screen.blit(title, title.get_rect(center=(r.centerx, r.y + 24)))
        sub = S.text("Viewers see the tank, without the controls.", S.DIM, 12)
        screen.blit(sub, sub.get_rect(center=(r.centerx, r.y + 48)))
        start, cancel = self._stream_buttons()
        for rect, label, on in ((start, "Start (Enter)", True), (cancel, "Cancel (Esc)", False)):
            hovered = rect.collidepoint(mouse)
            fill, edge, color = (shop.BTN_HOVER if hovered else shop.BTN_ON) if on else (
                (255, 255, 255, 40 if hovered else 18), (200, 222, 226, 70), S.TEXT)
            shop.box(screen, rect, fill, edge)
            t = S.text(label, color, 13, bold=on)
            screen.blit(t, t.get_rect(center=rect.center))

    def _stream_watch(self, world) -> None:
        """One toast per change of the stream state, error or notice."""
        st = world.stream
        if st is None:
            return
        seen = (st.status, st.error or "", st.notice or "")
        if seen == self.stream_seen:
            return
        old, self.stream_seen = self.stream_seen, seen
        status, error, notice = seen
        if status != old[0]:
            if status == "live":
                self.toasts.add("Live stream started", self.now, "stream")
            elif status == "off" and old[0] in ("live", "connecting", "error"):
                self.toasts.add("Live stream stopped", self.now, "stream")
            elif status == "error":
                text = f"Stream error: {error}" if error else "Stream error"
                if "key" in error.lower() and "stream-setup" not in error:
                    text += " (run: python run.py --stream-setup)"
                self.toasts.add(text, self.now, "stream")
        if notice and notice != old[2]:
            self.toasts.add(notice, self.now, "stream_notice")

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
        if self.stream_ask:
            self._stream_ask_click(world, pos)
            return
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
            elif tool == hud.Toolbar.STREAM:
                self._toggle_stream(world)
            elif tool == hud.Toolbar.TANK:
                self._switch_tank(world)
            elif tool is not None and self.editor.active:
                pass                      # the tank tools are off while editing
            elif tool == hud.Toolbar.PHOTO:
                self._set_photo(world, True)
            elif tool is not None:
                self._select(world, tool)
            return
        if self._over_zoom_pill(world, pos):
            world.camera.reset()
            return
        wpos = world.camera.to_world(pos)    # tank coordinates for everything below
        if self.editor.active:
            if self.editor.banner_click(world, pos) is None and not self.editor.over_banner(pos):
                self.editor.press(world, wpos)
            return
        if self.shop.open:               # clicks belong to the shop (panel, outside, sell pick)
            self.shop.click(world, pos, wpos)
            return
        self.pressed = True
        self.last_scrub = None
        if world.tool == "prune":
            self.pressed = False         # one cut per click, not repeated while held
            self.cut_at = self.now       # the blades close and open again, cut or no cut
            world.events.emit(E.PRUNE, pos=pygame.Vector2(wpos))
        elif world.tool == "tap":
            self.taps = [t for t in self.taps if self.now - t < TAP_MEMORY]
            strength = min(1.0, 0.35 + 0.22 * len(self.taps))
            self.taps.append(self.now)
            world.events.emit(E.TAP_GLASS, pos=pygame.Vector2(wpos), strength=strength)
        elif world.tool == "feed":
            self._feed(world, wpos)
        else:
            self._hold(world, pos)       # screen position: _hold converts it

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

    def _over_zoom_pill(self, world, pos) -> bool:
        return (world.camera.zoomed and not (self.hidden or world.rest_mode or world.photo_mode)
                and self.zoom_pill.hit(pos))

    def _hold(self, world, screen_pos) -> None:
        """Repeated action of the tools used by holding the button (pos: screen pixels)."""
        if self._over_toolbar(screen_pos) or self._over_zoom_pill(world, screen_pos):
            return
        pos = world.camera.to_world(screen_pos)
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
        state = self._stream_state(world)
        seconds = getattr(world.stream, "seconds", 0.0) or 0.0
        if world.rest_mode:  # nothing but the entry hint (and the LIVE badge: nobody forgets they are live)
            self.toasts.draw(screen, self.now, C.HEIGHT - 16, only="rest")
            self.stream_pill.draw(screen, state, seconds, self.now, True)
            self._draw_flash(screen)
            return
        if world.photo_mode:  # only a discreet hint and the saved-photo toast
            self.stream_pill.draw(screen, state, seconds, self.now, True)
            screen.blit(self.photo_hint, self.photo_hint.get_rect(midbottom=(C.WIDTH // 2, C.HEIGHT - 12)))
            self.toasts.draw(screen, self.now, C.HEIGHT - 44, only="photo")
            self._draw_flash(screen)
            return
        cam = world.camera
        for born, pos, strong in self.ring_fx:
            frames = self.rings[strong]
            i = int((self.now - born) / 0.6 * len(frames))
            if i < len(frames):
                sx, sy = cam.to_screen(pos)
                frames[i].blit(screen, (int(sx), int(sy)))

        tool = world.tool
        pos = self.mouse if self.mouse_seen else PARKED.get(tool, PARKED_DEFAULT)
        custom = self._custom_cursor(world)
        if custom:
            self._draw_cursor(screen, world, tool, pos)
        elif self.spray_at + 0.4 > self.now and tool == "mist":
            self._draw_spray(screen, pos)

        self.stream_pill.draw(screen, state, seconds, self.now)      # also when the UI is hidden
        change = None if self.change is None else min(1.0, self.change / CHANGE_SECONDS)
        if not self.hidden:
            hover = self.toolbar.hit(self.mouse) if self.mouse_seen and self.mouse_inside else None
            if tool == "look" and self.mouse_seen and self.mouse_inside and hover is None \
                    and not self.help.visible and not self.shop.open and not self.editor.active:
                fish = self.tag.find(world, cam.to_world(pos))
                if fish is not None:
                    self.tag.draw(screen, fish, cam.to_screen(fish.pos), world)
            self.panel.draw(screen)
            shown = self.panel.shown
            self.coins.draw(screen, (self.panel.POS[0] + (shown.get_width() if shown else 0) + 8,
                                     self.panel.POS[1]), self.now)
            self.shop.draw(screen, world, self.mouse, self.now)
            self.toolbar.draw(screen, tool, hover, change, world.fullscreen,
                              world.lights_override, world.frozen,
                              (world.heater_on, world.heater_setpoint, world.heater_heating),
                              self.shop.open, self.editor.active,
                              "live" if state in ("live", "connecting") else state)
            if tool == "prune" and custom:
                self._draw_cut_line(screen, world, pos)
            if self.editor.active:
                self.editor.draw(screen, world, self.mouse, self.toolbar.rect.x - 10)
            if cam.zoomed:
                self.zoom_pill.draw(screen, cam.zoom, self.mouse if self.mouse_seen else None)
            if change is not None:
                self.pill.draw(screen, change, "Changing seawater" if self.tank_id == "saltwater"
                               else "Changing water")
            bottom = C.HEIGHT - (66 if change is not None else 16)
            if not self.help.visible:
                self.toasts.draw(screen, self.now, bottom)
        if self.stream_ask:
            self._draw_stream_ask(screen, self.mouse)
        self.help.draw(screen)
        self._draw_flash(screen)

    def _draw_flash(self, screen) -> None:
        age = self.now - self.flash_at
        if 0.0 <= age < FLASH:
            self.flash.set_alpha(int(210 * (1.0 - age / FLASH)))
            screen.blit(self.flash, (0, 0))

    def _draw_cut_line(self, screen, world, pos) -> None:
        """Dashed line across the plant group under the scissors, at the height of the cut."""
        cam = world.camera
        wx, wy = cam.to_world(pos)
        plant = world.flora.plant_at(wx, wy, world)
        if plant is None:
            return
        item = world.layout.get(plant.id)
        reach = item.half_width + 6
        (x0, y), (x1, _) = cam.to_screen((item.x - reach, wy)), cam.to_screen((item.x + reach, wy))
        y = int(y)
        x = max(int(x0), -20)
        end = min(int(x1), C.WIDTH + 20)
        while x < end:
            e = min(x + 9, end)
            pygame.draw.line(screen, (20, 30, 30), (x, y + 1), (e, y + 1), 3)
            pygame.draw.line(screen, (244, 246, 238), (x, y), (e, y), 2)
            x += 15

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
        if tool == "prune":
            self.scissors[art.scissor_frame_at(self.now - self.cut_at, len(self.scissors))].blit(screen, pos)
            return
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
