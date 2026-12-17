"""The shop panel: buy animals, sell them back, plus the sell confirmation popup.

The panel is a modal-ish overlay (the tank stays visible around it). Everything is
drawn into one cached surface that is rebuilt only when something it shows changes.
"""

from __future__ import annotations

import math

import pygame

from aquarium.core import config as C
from aquarium.core import economy as Ec
from aquarium.core import events as E

from . import art, style as S

W = 700
HEAD = 46
ROW = 84
TOP = 64
BUY_H = 536
MAX_QTY = 20
SELL_RADIUS = 30.0
TEXT_W = 382                      # width of the text column of a shop row
NOTE = (170, 184, 186)
BLUE = (126, 176, 214)
BTN_ON = ((86, 150, 160, 170), (176, 220, 224, 210), (240, 248, 248))
BTN_HOVER = ((110, 176, 186, 205), (210, 238, 240, 240), (255, 255, 255))
BTN_OFF = ((255, 255, 255, 12), (200, 222, 226, 36), (112, 126, 130))


def fit(value: str, width: int, size: int = 12, italic: bool = False) -> str:
    """Shorten `value` with an ellipsis so it is at most `width` px wide."""
    font = S.font(size, False, italic)
    if font.size(value)[0] <= width:
        return value
    while value and font.size(value + "\u2026")[0] > width:
        value = value[:-1]
    return value.rstrip() + "\u2026"


# ------------------------------------------------------------------ silhouettes
_CHIPS: dict[tuple[str, float], pygame.Surface] = {}


def silhouette(sp, scale: float = 1.0) -> pygame.Surface:
    """Small procedural colour chip of a species (no sprites from other modules)."""
    key = (sp.id, scale)
    if key in _CHIPS:
        return _CHIPS[key]
    w, h, k = 56, 40, 4
    s = pygame.Surface((w * k, h * k), pygame.SRCALPHA)
    pygame.draw.rect(s, (255, 255, 255, 16), s.get_rect(), border_radius=10 * k)
    cols = list(sp.colors.values()) or [(180, 180, 180)]
    base = sp.colors.get("body") or sp.colors.get("shell") or cols[0]
    accent = max(cols, key=lambda c: max(c) - min(c))
    dark = (22, 24, 28)
    cx, cy = 28 * k, 20 * k

    def ell(color, x, y, ww, hh):
        pygame.draw.ellipse(s, color, (int((x - ww / 2) * k), int((y - hh / 2) * k),
                                       int(ww * k), int(hh * k)))

    def circ(color, x, y, r):
        pygame.draw.circle(s, color, (x * k, y * k), r * k)

    if sp.kind == "fish":
        length = 12 + min(sp.length_cm, 7) * 3.0
        bh = max(6.0, min(20.0, length * sp.body_ratio * 1.5))
        fin = sp.colors.get("fin", base)
        x0 = 28 - length / 2 + 3
        pygame.draw.polygon(s, fin, [(int((x0 + 1) * k), int(20 * k)),
                                     (int((x0 - 8) * k), int((20 - bh * 0.6) * k)),
                                     (int((x0 - 8) * k), int((20 + bh * 0.6) * k))])
        ell(base, x0 + length / 2, 20, length, bh)
        ell(accent, x0 + length / 2 + 1, 20, length * 0.8, bh * 0.28)
        circ(dark, x0 + length - 4, 20 - bh * 0.12, 1.4)
    elif sp.kind == "shrimp":
        for i in range(7):
            a = -0.4 + i * 0.42
            circ(base if i % 2 else accent, 16 + i * 4.2, 24 - math.sin(a) * 9, 4.6 - i * 0.25)
        circ(dark, 14, 21, 1.2)
    elif sp.kind == "snail":
        ell(sp.colors.get("foot", (186, 176, 156)), 28, 28, 34, 9)
        circ(base, 26, 20, 11)
        circ(sp.colors.get("stripe", dark), 26, 20, 7)
        circ(base, 26, 20, 3.4)
        circ(dark, 41, 24, 1.1)
    elif sp.kind == "crab":
        for sx in (-1, 1):
            for j in range(3):
                pygame.draw.line(s, dark, (cx + sx * 8 * k, cy + (j - 1) * 4 * k),
                                 (cx + sx * 19 * k, cy + (j - 1) * 7 * k + 4 * k), 2 * k)
            circ(accent, 28 + sx * 18, 12, 4.2)
        ell(base, 28, 22, 26, 17)
        circ(dark, 24, 14, 1.3)
        circ(dark, 32, 14, 1.3)
    else:  # frog and any future land animal
        for sx in (-1, 1):
            ell(dark, 28 + sx * 12, 29, 9, 6)
        ell(base, 28, 23, 24, 16)
        ell(accent, 28, 23, 18, 5)
        circ(base, 28, 14, 8)
        circ(dark, 24, 11, 1.8)
        circ(dark, 32, 11, 1.8)
    chip = pygame.transform.smoothscale(s, (w, h)).convert_alpha()
    if scale != 1.0:
        chip = pygame.transform.smoothscale(chip, (int(w * scale), int(h * scale)))
    _CHIPS[key] = chip
    return chip


def box(surf: pygame.Surface, rect, fill, edge=None, radius: int = 8) -> None:
    """Alpha-blended rounded rectangle (pygame.draw alone would overwrite the pixels)."""
    rect = pygame.Rect(rect)
    tmp = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(tmp, fill, tmp.get_rect(), border_radius=radius)
    if edge is not None:
        pygame.draw.rect(tmp, edge, tmp.get_rect(), 1, border_radius=radius)
    surf.blit(tmp, rect)


def clear_caches() -> None:
    _CHIPS.clear()
    Shop.COIN = None


# ------------------------------------------------------------------------- shop
class Shop:
    """State, input handling and drawing of the shop panel."""

    COIN: pygame.Surface | None = None

    def __init__(self, world) -> None:
        self.items = Ec.catalogue()
        self.open = False
        self.tab = "buy"
        self.scroll = 0.0
        self.qty = {it.id: 1 for it in self.items}
        self.confirm = None                 # the Fish the player is about to sell
        self.rect = pygame.Rect((C.WIDTH - W) // 2, TOP, W, BUY_H)
        self._key: tuple | None = None
        self._surf: pygame.Surface | None = None
        self.counts: dict[str, int] = {}
        self.tip: tuple[str, tuple[int, int]] | None = None  # (reason, button centre) of a disabled button
        if Shop.COIN is None:
            Shop.COIN = art.coin(13)

    # ------------------------------------------------------------ open / close
    def toggle(self) -> None:
        self.close() if self.open else self._open()

    def _open(self) -> None:
        self.open = True
        self.tab = "buy"
        self.confirm = None

    def close(self) -> None:
        self.open = False
        self.confirm = None
        self._key = None

    def escape(self) -> None:
        """Esc: drop the sell confirmation first, then close the shop."""
        if self.confirm is not None:
            self.confirm = None
        else:
            self.close()

    # ------------------------------------------------------------------ state
    def _refresh(self, world) -> None:
        counts: dict[str, int] = {}
        for f in world.fish:
            if f.alive:
                counts[f.species.id] = counts.get(f.species.id, 0) + 1
        self.counts = counts
        for it in self.items:
            self.qty[it.id] = min(max(1, self.qty[it.id]), self._max_qty(it))
        h = BUY_H if self.tab == "buy" else self._sell_height()
        self.rect = pygame.Rect((C.WIDTH - W) // 2, TOP, W, h)
        self.scroll = min(max(0.0, self.scroll), self._max_scroll())

    @staticmethod
    def _max_qty(item) -> int:
        return min(MAX_QTY, max(1, item.max_in_tank))

    def _max_scroll(self) -> float:
        if self.tab != "buy":
            return 0.0
        return max(0.0, len(self.items) * ROW + 8 - (BUY_H - HEAD - 6))

    def _sell_species(self) -> list:
        return [it for it in self.items if self.counts.get(it.id, 0) > 0]

    def _sell_height(self) -> int:
        rows = max(1, math.ceil(len(self._sell_species()) / 6))
        return HEAD + 34 + rows * 36 + 14

    def buy_state(self, world, item) -> tuple[bool, str]:
        """(can buy the chosen quantity, reason when not)."""
        n = self.qty[item.id]
        cost = item.price * n
        if cost > world.coins:
            return False, f"needs {cost} coins (you have {world.coins})"
        problem = Ec.stock_problems(world, item, n)
        if problem:
            return False, problem
        return True, ""

    # ------------------------------------------------------------------- input
    def wheel(self, dy: float) -> None:
        if self.open and self.tab == "buy":
            self.scroll = min(max(0.0, self.scroll - dy * 48.0), self._max_scroll())

    def find(self, world, pos):
        """Nearest live animal within SELL_RADIUS px of pos."""
        best, best_d = None, SELL_RADIUS ** 2
        for f in world.fish:
            if f.alive:
                d = (f.pos.x - pos[0]) ** 2 + (f.pos.y - pos[1]) ** 2
                if d <= best_d:
                    best, best_d = f, d
        return best

    def sell_value(self, fish) -> int:
        return int(fish.species.price * Ec.SELL_FRACTION)

    def confirm_sell(self, world) -> None:
        fish, self.confirm = self.confirm, None
        if fish is not None and fish in world.fish and fish.alive:
            world.events.emit(E.SELL, fish_id=fish.id)

    def _popup_rect(self) -> pygame.Rect:
        return pygame.Rect(0, 0, 330, 96).move((C.WIDTH - 330) // 2, 250)

    def _popup_buttons(self) -> tuple[pygame.Rect, pygame.Rect]:
        r = self._popup_rect()
        return (pygame.Rect(r.x + 24, r.bottom - 40, 134, 28),
                pygame.Rect(r.right - 24 - 134, r.bottom - 40, 134, 28))

    def click(self, world, pos) -> None:
        """A left click while the shop is open (the controller already ruled out the toolbar)."""
        self._refresh(world)
        if self.confirm is not None:
            sell, _ = self._popup_buttons()
            if sell.collidepoint(pos):
                self.confirm_sell(world)
            else:
                self.confirm = None   # Keep, or a click anywhere else, cancels
            return
        if self.rect.collidepoint(pos):
            self._panel_click(world, (pos[0] - self.rect.x, pos[1] - self.rect.y))
        elif self.tab == "buy":
            self.close()
        else:
            fish = self.find(world, pos)
            if fish is not None:
                self.confirm = fish

    def _tab_rects(self) -> dict[str, pygame.Rect]:
        return {"buy": pygame.Rect(96, 10, 62, 26), "sell": pygame.Rect(164, 10, 62, 26)}

    def _row_rects(self, i: int) -> dict[str, pygame.Rect]:
        y = HEAD + 4 + i * ROW - int(self.scroll)
        return {"row": pygame.Rect(10, y, W - 32, ROW - 6),
                "minus": pygame.Rect(486, y + 38, 24, 24),
                "plus": pygame.Rect(538, y + 38, 24, 24),
                "buy": pygame.Rect(572, y + 38, 98, 24)}

    def _panel_click(self, world, p) -> None:
        for name, r in self._tab_rects().items():
            if r.collidepoint(p):
                if name != self.tab:
                    self.tab, self.scroll = name, 0.0
                    self._key = None
                return
        if self.tab != "buy" or p[1] < HEAD:
            return
        for i, item in enumerate(self.items):
            rects = self._row_rects(i)
            if not rects["row"].collidepoint(p):
                continue
            if rects["minus"].collidepoint(p):
                self.qty[item.id] = max(1, self.qty[item.id] - 1)
            elif rects["plus"].collidepoint(p):
                self.qty[item.id] = min(self._max_qty(item), self.qty[item.id] + 1)
            elif rects["buy"].collidepoint(p) and self.buy_state(world, item)[0]:
                world.events.emit(E.BUY, item_id=item.id, n=self.qty[item.id])
                self.qty[item.id] = 1
            return

    # ------------------------------------------------------------------- draw
    def draw(self, screen: pygame.Surface, world, mouse, now: float) -> None:
        if not self.open:
            return
        self._refresh(world)
        p = (mouse[0] - self.rect.x, mouse[1] - self.rect.y)
        over = self.rect.collidepoint(mouse) and self.confirm is None
        hover = self._hover(world, p) if over else None
        key = (self.tab, int(self.scroll), tuple(self.qty.values()), world.coins,
               tuple(sorted(self.counts.items())), hover, round(world.water.temperature, 1),
               world.heater_on, world.heater_setpoint, len(world.fish), self.rect.h)
        if key != self._key or self._surf is None:
            self._key = key
            self._surf = self._render(world, hover)
        screen.blit(self._surf, self.rect)
        self._draw_extras(screen, world, mouse, hover)

    def _hover(self, world, p):
        """What the mouse is over inside the panel: a tab, or (row, part)."""
        for name, r in self._tab_rects().items():
            if r.collidepoint(p):
                return ("tab", name)
        if self.tab != "buy" or p[1] < HEAD:
            return None
        for i, item in enumerate(self.items):
            rects = self._row_rects(i)
            if rects["row"].collidepoint(p):
                for part in ("minus", "plus", "buy"):
                    if rects[part].collidepoint(p):
                        return (item.id, part)
                return (item.id, "row")
        return None

    def _render(self, world, hover) -> pygame.Surface:
        w, h = self.rect.size
        surf = S.panel(w, h, radius=14, color=(10, 16, 20, 214), edge=(190, 215, 220, 70))
        surf.blit(S.text("Shop", size=18, bold=True), (20, 12))
        for name, r in self._tab_rects().items():
            active = name == self.tab
            fill = (150, 196, 202, 90) if active else (255, 255, 255, 34 if hover == ("tab", name) else 12)
            edge = (206, 236, 240, 190) if active else (200, 222, 226, 50)
            box(surf, r, fill, edge, 13)
            label = S.text(name.capitalize(), S.TEXT if active else S.DIM, 13, bold=active)
            surf.blit(label, label.get_rect(center=r.center))
        hint = S.text("B or Esc to close", S.DIM, 12)
        surf.blit(hint, (w - 20 - hint.get_width(), 16))
        bal = S.text(str(world.coins), (244, 214, 120), 14, bold=True)
        bx = w - 20 - hint.get_width() - 18 - bal.get_width()
        surf.blit(bal, (bx, 14))
        surf.blit(Shop.COIN, (bx - 18, 15))
        pygame.draw.line(surf, S.PANEL_EDGE, (14, HEAD - 1), (w - 14, HEAD - 1))
        if self.tab == "buy":
            self._render_buy(surf, world, hover)
        else:
            self._render_sell(surf, world)
        return surf

    # -- buy tab
    def _render_buy(self, surf, world, hover) -> None:
        w, h = surf.get_size()
        surf.set_clip(pygame.Rect(0, HEAD, w, h - HEAD - 6))
        for i, item in enumerate(self.items):
            rects = self._row_rects(i)
            r = rects["row"]
            if r.bottom < HEAD or r.top > h:
                continue
            self._render_row(surf, world, item, rects, hover)
        surf.set_clip(None)
        top = self._max_scroll()
        if top > 0:  # scrollbar
            track = pygame.Rect(w - 14, HEAD + 6, 4, h - HEAD - 18)
            box(surf, track, (255, 255, 255, 22), None, 2)
            size = max(24, int(track.h * (h - HEAD - 6) / (len(self.items) * ROW + 8)))
            y = track.y + int((track.h - size) * self.scroll / top)
            box(surf, (track.x, y, 4, size), (200, 222, 226, 120), None, 2)

    def _render_row(self, surf, world, item, rects, hover) -> None:
        sp = item.species
        r = rects["row"]
        row_hover = hover is not None and hover[0] == item.id
        box(surf, r, (255, 255, 255, 20 if row_hover else 9))
        surf.blit(silhouette(sp), (r.x + 8, r.y + (r.h - 40) // 2))
        x, y = r.x + 78, r.y
        name = S.text(sp.common_name, size=14, bold=True)
        surf.blit(name, (x, y + 7))
        bx = x + name.get_width() + 8
        badges = []
        if Ec.GROUP_MIN.get(sp.id):
            badges.append((f"group of {Ec.GROUP_MIN[sp.id]}+", S.DIM))
        if sp.habitat == "land":
            badges.append(("land", (150, 200, 140)))
        elif sp.habitat == "amphibious":
            badges.append(("amphibious", (150, 200, 140)))
        have = self.counts.get(item.id, 0)
        if have:
            badges.append((f"in tank: {have}", BLUE))
        for text, color in badges:
            label = S.text(text, color, 11)
            box(surf, (bx, y + 9, label.get_width() + 12, 16), (255, 255, 255, 18))
            surf.blit(label, (bx + 6, y + 10))
            bx += label.get_width() + 18
        lo, hi = sp.temp_range
        sci = S.text(fit(sp.scientific_name, 200, 12, True), S.DIM, 12, italic=True)
        surf.blit(sci, (x, y + 27))
        surf.blit(S.text(f"{lo:.0f}\u2013{hi:.0f} \u00b0C", S.DIM, 12), (x + sci.get_width() + 12, y + 27))
        surf.blit(S.text(fit(sp.notes.split(";")[0].rstrip("."), TEXT_W - 4), NOTE, 12), (x, y + 44))
        warn = Ec.temperature_warning(world, sp)
        problem = Ec.stock_problems(world, item, 1)
        text = " \u00b7 ".join(t for t in (warn, problem) if t)
        if text:
            surf.blit(S.text(fit(text, TEXT_W), S.WARN, 12), (x, y + 61))
        # price, quantity, buy
        price = S.text(f"{item.price}  each", S.TEXT, 13)
        surf.blit(Shop.COIN, (486, y + 9))
        surf.blit(price, (504, y + 7))
        qty = self.qty[item.id]
        for part, sym in (("minus", "\u2212"), ("plus", "+")):
            can = qty > 1 if part == "minus" else qty < self._max_qty(item)
            self._button(surf, rects[part], sym, can, hover == (item.id, part), size=15)
        q = S.text(str(qty), S.TEXT, 14, bold=True)
        surf.blit(q, q.get_rect(center=((rects["minus"].right + rects["plus"].left) // 2,
                                        rects["minus"].centery)))
        ok, _ = self.buy_state(world, item)
        self._button(surf, rects["buy"], f"Buy \u00b7 {item.price * qty}", ok,
                     hover == (item.id, "buy"), size=13, bold=True)

    @staticmethod
    def _button(surf, rect, label, enabled, hovered, size=13, bold=False) -> None:
        fill, edge, color = (BTN_HOVER if hovered else BTN_ON) if enabled else BTN_OFF
        box(surf, rect, fill, edge)
        text = S.text(label, color, size, bold=bold)
        surf.blit(text, text.get_rect(center=rect.center))

    # -- sell tab
    def _render_sell(self, surf, world) -> None:
        w = surf.get_width()
        surf.blit(S.text("Click an animal in the tank to sell it. The shop pays half the price.",
                         S.TEXT, 13), (20, HEAD + 10))
        mine = self._sell_species()
        if not mine:
            surf.blit(S.text("Nothing to sell yet.", S.DIM, 13), (20, HEAD + 40))
            return
        cell = (w - 32) // 6
        for i, item in enumerate(mine):
            x, y = 16 + (i % 6) * cell, HEAD + 34 + (i // 6) * 36
            box(surf, (x, y, cell - 6, 32), (255, 255, 255, 10))
            surf.blit(silhouette(item.species, 0.7), (x + 3, y + 2))
            label = S.text(f"\u00d7{self.counts[item.id]}", S.TEXT, 13, bold=True)
            surf.blit(label, (x + 44, y + 3))
            value = S.text(f"{int(item.price * Ec.SELL_FRACTION)}", (244, 214, 120), 12)
            surf.blit(value, (x + 44, y + 17))
            surf.blit(Shop.COIN, (x + 46 + value.get_width(), y + 18))

    # -- overlays drawn every frame (not cached)
    def _draw_extras(self, screen, world, mouse, hover) -> None:
        if hover is not None and hover[1] == "buy":
            item = next(it for it in self.items if it.id == hover[0])
            ok, reason = self.buy_state(world, item)
            if not ok:
                r = self._row_rects(self.items.index(item))["buy"].move(self.rect.topleft)
                label = S.text(reason, (240, 214, 160), 12)
                tw, th = label.get_width() + 20, 24
                x = min(max(r.centerx - tw // 2, 8), self.rect.right - tw - 6)
                y = r.y - th - 6
                pill = S.panel(tw, th, radius=8, color=(12, 19, 23, 235), edge=S.DARK_EDGE)
                screen.blit(pill, (x, y))
                screen.blit(label, (x + 10, y + (th - label.get_height()) // 2))
        if self.tab == "sell" and self.confirm is None and not self.rect.collidepoint(mouse):
            fish = self.find(world, mouse)
            if fish is not None:
                self._ring(screen, fish, 1)
                label = S.text(f"{fish.species.common_name} \u00b7 sell for {self.sell_value(fish)}",
                               S.TEXT, 12)
                tw, th = label.get_width() + 20, 24
                x = min(max(int(fish.pos.x) - tw // 2, 8), C.WIDTH - tw - 8)
                y = max(int(fish.pos.y) - 40, 8)
                screen.blit(S.panel(tw, th, radius=8, color=(12, 19, 23, 215), edge=S.DARK_EDGE), (x, y))
                screen.blit(label, (x + 10, y + (th - label.get_height()) // 2))
        if self.confirm is not None:
            self._draw_confirm(screen, mouse)

    @staticmethod
    def _ring(screen, fish, width) -> None:
        pos = (int(fish.pos.x), int(fish.pos.y))
        pygame.draw.circle(screen, (244, 214, 120), pos, 20, width)

    def _draw_confirm(self, screen, mouse) -> None:
        fish = self.confirm
        self._ring(screen, fish, 2)
        r = self._popup_rect()
        screen.blit(S.panel(r.w, r.h, radius=12, color=(10, 16, 20, 235), edge=(190, 215, 220, 90)), r)
        value = self.sell_value(fish)
        coins = "coin" if value == 1 else "coins"
        text = S.text(f"Sell {fish.species.common_name} for {value} {coins}?", S.TEXT, 14, bold=True)
        screen.blit(text, text.get_rect(center=(r.centerx, r.y + 24)))
        sell, keep = self._popup_buttons()
        for rect, label, on in ((sell, "Sell (Enter)", True), (keep, "Keep (Esc)", False)):
            hovered = rect.collidepoint(mouse)
            fill, edge, color = (BTN_HOVER if hovered else BTN_ON) if on else (
                (255, 255, 255, 40 if hovered else 18), (200, 222, 226, 70), S.TEXT)
            box(screen, rect, fill, edge)
            t = S.text(label, color, 13, bold=on)
            screen.blit(t, t.get_rect(center=rect.center))
