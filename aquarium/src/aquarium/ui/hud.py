"""HUD widgets: toolbar, info panel, help overlay, toasts, fish tag, progress pill.

Widgets cache their surfaces and only re-render when what they show changes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pygame

from aquarium.core import config as C
from aquarium.core import life

from . import art, style as S

# (tool id, key, name shown in tooltips)
TOOLS: list[tuple[str, str, str]] = [
    ("look", "1", "Look"),
    ("feed", "2", "Feed"),
    ("scrub", "3", "Scrub algae"),
    ("siphon", "4", "Siphon"),
    ("tap", "5", "Tap the glass"),
    ("mist", "6", "Mist"),
    ("water_change", "7", "Water change"),
    ("prune", "8", "Prune plants"),
]

HELP_COLUMNS: list[list[tuple[str, str] | str]] = [
    [
        "Tools",
        ("1", "Look: hover an animal for sex, age, health, eggs, illness"),
        ("2", "Feed: click to drop a pinch of flakes"),
        ("3", "Scrub: drag over the glass to remove algae"),
        ("4", "Siphon: hold in the water to vacuum waste"),
        ("5", "Tap the glass (faster clicks, stronger tap)"),
        ("6", "Mist: click or hold above the water"),
        ("7", "Change 25 % of the water"),
        ("8", "Prune: click a plant, the scissors snip it at that height"),
        ("Right click", "back to Look"),
        "Camera",
        ("Wheel", "zoom at the mouse"),
        ("Right drag", "pan (middle button works too)"),
        ("0  Home", "reset the view (or click the zoom pill)"),
        ("P", "photo mode: frame the tank and save a picture"),
        ("V", "go live: broadcast the tank (asks first)"),
    ],
    [
        "Tank",
        ("L", "lights: schedule / on / off"),
        ("T", "heater on / off (toolbar thermometer)"),
        ("B", "shop: buy animals, or sell them back"),
        ("E", "edit the layout: drag stones, plants, wreck; F flips"),
        ("Sell", "Shop > Sell tab, then click an animal"),
        ("+  \u2212", "heater setpoint up / down 0.5 \u00b0C"),
        ("Space", "freeze: the tank stops changing"),
        ("M", "mute"),
        ("[  ]", "volume down / up"),
        "Screen",
        ("Tab", "expand or collapse the info panel"),
        ("F2", "switch between the freshwater and saltwater tanks"),
        ("F11", "full screen (Esc leaves)"),
        ("H  ?", "this help"),
        ("R", "rest mode: hide all UI (R or Esc leaves)"),
        ("U", "hide or show the UI"),
        ("F3  F12", "debug overlay / screenshot"),
        ("Esc", "quit"),
    ],
]
HELP_LINES: list[tuple[str, str] | str] = [line for col in HELP_COLUMNS for line in col]

MARINE_HELP = {
    "Change 25 % of the water": ("7", "Change 25 % of the water, matched seawater"),
    "Prune: click": ("8", "Trim / frag: click algae or coral to cut it"),
    "edit the layout": ("E", "edit the layout: drag rocks, corals; F flips"),
}


def help_columns(tank_id: str) -> list[list[tuple[str, str] | str]]:
    """Help text of a tank: the saltwater tank words its water change, pruning and layout lines."""
    if tank_id != "saltwater":
        return HELP_COLUMNS
    out = []
    for col in HELP_COLUMNS:
        lines = []
        for line in col:
            if not isinstance(line, str):
                for start, new in MARINE_HELP.items():
                    if line[1].startswith(start):
                        line = new
            lines.append(line)
        out.append(lines)
    return out


class Toolbar:
    """Tool buttons, the lights / freeze / rest buttons and full screen, top right above the water."""

    R = 16
    GAP = 6
    PAD = 6
    SEP = 8  # extra space between the groups
    FS = "fullscreen"
    LIGHTS, FREEZE, REST, HEATER, SHOP, EDIT = "lights", "freeze", "rest", "heater", "shop", "edit"
    PHOTO = "photo"
    STREAM = "stream"
    TANK = "tank"
    RIGHT = 1200  # right edge: clears the filter pipe at x ~1215-1260
    EXTRAS: list[tuple[str, str, str]] = [
        (LIGHTS, "L", "Lights"),
        (FREEZE, "Space", "Freeze"),
        (REST, "R", "Rest mode"),
        (HEATER, "T", "Heater"),
        (SHOP, "B", "Shop"),
        (EDIT, "E", "Edit layout"),
        (PHOTO, "P", "Photo mode"),
        (STREAM, "V", "Go live"),
        (TANK, "F2", "Switch aquarium"),
    ]
    LAMPS = {None: "lamp_auto", True: "lamp_on", False: "lamp_off"}

    def __init__(self, tank_id: str = "freshwater") -> None:
        self.tank_id = tank_id
        d = self.R * 2
        groups = [[t for t, _, _ in TOOLS], [t for t, _, _ in self.EXTRAS], [self.FS]]
        n = sum(len(g) for g in groups)
        width = n * d + (n - len(groups)) * self.GAP + (len(groups) - 1) * (self.GAP + self.SEP) \
            + self.PAD * 2
        self.rect = pygame.Rect(self.RIGHT - width, 12, width, d + self.PAD * 2)
        cy = self.rect.y + self.PAD + self.R
        x = self.rect.x + self.PAD + self.R
        self.pos: dict[str, tuple[int, int]] = {}
        for gi, group in enumerate(groups):
            for tool in group:
                self.pos[tool] = (x, cy)
                x += d + self.GAP
            x += self.SEP
        self.centers = [self.pos[t] for t, _, _ in TOOLS]
        self.fs_center = self.pos[self.FS]
        self.back = S.panel(self.rect.width, self.rect.height, radius=self.rect.height // 2,
                       color=S.DARK, edge=S.DARK_EDGE)
        styles = {
            "normal": ((255, 255, 255, 12), (200, 222, 226, 40), 215),
            "hover": ((255, 255, 255, 34), (210, 230, 234, 90), 255),
            "active": ((150, 196, 202, 90), (206, 236, 240, 190), 255),
            "disabled": ((255, 255, 255, 6), (200, 222, 226, 20), 80),
        }
        self.buttons: dict[str, dict[str, pygame.Surface]] = {}
        names = [t for t, _, _ in TOOLS] + list(self.LAMPS.values()) + \
            ["freeze", "rest", "heater", "shop", "edit", "photo", "stream", "tank_swap", "expand", "collapse"]
        icons = {name: art.icon(name) for name in names}
        for state, (fill, edge, icon_alpha) in styles.items():
            self.buttons[state] = {}
            for name, ic in icons.items():
                big = pygame.Surface((d * 4, d * 4), pygame.SRCALPHA)
                pygame.draw.circle(big, fill, (d * 2, d * 2), d * 2)
                pygame.draw.circle(big, edge, (d * 2, d * 2), d * 2, 5)
                btn = pygame.transform.smoothscale(big, (d, d)).convert_alpha()
                faded = ic.copy()
                faded.fill((255, 255, 255, icon_alpha), special_flags=pygame.BLEND_RGBA_MULT)
                btn.blit(faded, faded.get_rect(center=(self.R, self.R)))
                self.buttons[state][name] = btn

    def hit(self, pos) -> str | None:
        """Id of the button under pos (a tool id, "lights", "freeze", "rest" or "fullscreen")."""
        for tool, (cx, cy) in self.pos.items():
            if (pos[0] - cx) ** 2 + (pos[1] - cy) ** 2 <= (self.R + 2) ** 2:
                return tool
        return None

    def draw(self, screen: pygame.Surface, active: str, hover: str | None,
             change: float | None, fullscreen: bool = False,
             lights: bool | None = None, frozen: bool = False,
             heater: tuple[bool, float, bool] = (True, 25.0, False),
             shop_open: bool = False, editing: bool = False,
             stream: str = "off") -> None:
        """change: water change progress 0..1, or None when idle; lights: world.lights_override;
        heater: (on, setpoint, element heating now)."""
        screen.blit(self.back, self.rect)
        for tool, _, _ in TOOLS:
            if editing or (tool == "water_change" and change is not None):
                state = "disabled"
            elif tool == active:
                state = "active"
            elif tool == hover:
                state = "hover"
            else:
                state = "normal"
            self._blit(screen, state, tool, tool)
        lamp = self.LAMPS[lights]
        self._blit(screen, "active" if lights is True else self._state(self.LIGHTS, hover),
                   lamp, self.LIGHTS)
        self._blit(screen, "active" if frozen else self._state(self.FREEZE, hover),
                   "freeze", self.FREEZE)
        self._blit(screen, self._state(self.REST, hover), "rest", self.REST)
        h_on, _, h_heating = heater
        self._blit(screen, "active" if h_on else self._state(self.HEATER, hover), "heater",
                   self.HEATER)
        if h_on and h_heating:  # small red dot: the element is on right now
            cx, cy = self.pos[self.HEATER]
            pygame.draw.circle(screen, (232, 70, 60), (cx + 10, cy - 10), 4)
            pygame.draw.circle(screen, (255, 170, 150), (cx + 10, cy - 10), 4, 1)
        self._blit(screen, "active" if shop_open else self._state(self.SHOP, hover), "shop",
                   self.SHOP)
        self._blit(screen, "active" if editing else self._state(self.EDIT, hover), "edit",
                   self.EDIT)
        self._blit(screen, self._state(self.PHOTO, hover), "photo", self.PHOTO)
        self._blit(screen, {"live": "active", "unavailable": "disabled"}.get(stream, self._state(self.STREAM, hover)),
                   "stream", self.STREAM)
        if stream == "live":
            cx, cy = self.pos[self.STREAM]
            pygame.draw.circle(screen, (232, 56, 50), (cx + 10, cy - 10), 4)
            pygame.draw.circle(screen, (255, 170, 150), (cx + 10, cy - 10), 4, 1)
        self._blit(screen, self._state(self.TANK, hover), "tank_swap", self.TANK)
        self._blit(screen, self._state(self.FS, hover), "collapse" if fullscreen else "expand",
                   self.FS)
        if hover is not None:
            self._tooltip(screen, hover, change, fullscreen, lights, frozen, heater, stream)

    @property
    def other_tank(self) -> str:
        return "freshwater" if self.tank_id == "saltwater" else "saltwater"

    @staticmethod
    def _state(button: str, hover: str | None) -> str:
        return "hover" if button == hover else "normal"

    def _blit(self, screen, state: str, icon: str, button: str) -> None:
        cx, cy = self.pos[button]
        screen.blit(self.buttons[state][icon], (cx - self.R, cy - self.R))

    def _tooltip(self, screen: pygame.Surface, tool: str, change: float | None,
                 fullscreen: bool = False, lights: bool | None = None,
                 frozen: bool = False, heater: tuple[bool, float, bool] = (True, 25.0, False),
                 stream: str = "off") -> None:
        if tool == self.FS:
            key = "F11"
            name = "Leave full screen" if fullscreen else "Full screen"
        elif tool == self.LIGHTS:
            key = "L"
            name = "Lights: " + {None: "schedule", True: "on", False: "off"}[lights]
        elif tool == self.FREEZE:
            key = "Space"
            name = "Unfreeze the tank" if frozen else "Freeze the tank"
        elif tool == self.REST:
            key, name = "R", "Rest mode (hide the controls)"
        elif tool == self.SHOP:
            key, name = "B", "Shop"
        elif tool == self.EDIT:
            key, name = "E", "Edit layout"
        elif tool == self.PHOTO:
            key, name = "P", "Photo mode"
        elif tool == self.STREAM:
            key = "V"
            name = {"live": "Stop the live stream", "unavailable": "Live stream unavailable"}.get(stream, "Go live")
        elif tool == self.TANK:
            key, name = "F2", f"Switch to {self.other_tank}"
        elif tool == self.HEATER:
            key = "T"
            name = f"Heater on · {heater[1]:.1f} °C (+/−)" if heater[0] else "Heater off"
        else:
            _, key, name = next(t for t in TOOLS if t[0] == tool)
            if tool == "water_change":
                name = "Saltwater change" if self.tank_id == "saltwater" else name
                name += " 25 %" + (" (running)" if change is not None else "")
            elif tool == "prune":
                name = "Trim algae / frag coral" if self.tank_id == "saltwater" else name
                name += " (click to cut)"
        center = self.pos[tool]
        label, hint = S.text(name), S.text(key, S.DIM, 13, bold=True)
        w, h = label.get_width() + hint.get_width() + 30, 26
        x = min(center[0] - w // 2, C.WIDTH - w - 8)
        y = self.rect.bottom + 8
        screen.blit(_pill(w, h), (x, y))
        screen.blit(label, (x + 10, y + (h - label.get_height()) // 2))
        screen.blit(hint, (x + w - 10 - hint.get_width(), y + (h - hint.get_height()) // 2))


_PILLS: dict[tuple[int, int], pygame.Surface] = {}


def _pill(w: int, h: int) -> pygame.Surface:
    if (w, h) not in _PILLS:
        _PILLS[w, h] = S.panel(w, h, radius=8, color=(12, 19, 23, 200), edge=S.DARK_EDGE)
    return _PILLS[w, h]


WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def clock_text(world, minutes: int) -> str:
    """Real mode: the PC date and time and the tank day; sim mode: the demo clock."""
    hhmm = f"{minutes // 60:02d}:{minutes % 60:02d}"
    if world.clock_mode == "real":
        w = world.wall
        return f"{WEEKDAYS[w.weekday()]} {w.day} {MONTHS[w.month - 1]} · {hhmm} · Day {world.day + 1}"
    return f"Day {world.day + 1} · {hhmm}"


def panel_rows(world) -> tuple:
    """Everything the info panel shows, as a hashable tuple of display values."""
    hour = world.hour
    minutes = int(hour * 60)
    lit = "on" if world.light > 0.5 else "off"
    override = world.lights_override
    lights = f"auto ({lit})" if override is None else ("on" if override else "off")
    head = [("Lights", lights)]
    if world.heater_on:
        state = "heating" if world.heater_heating else "idle"
        head.append(("Heater", f"{world.heater_setpoint:.1f} °C · {state}",
                     (232, 70, 60) if world.heater_heating else None))
    else:
        head.append(("Heater", "off", None))
    if world.frozen:
        head.append(("Tank", "frozen"))

    w = world.water
    algae = float(w.glass_algae.mean())
    marine = world.tank_id == "saltwater"
    if marine:
        head.insert(0, ("Aquarium", "Saltwater"))
        temp_ok = 23.0 <= w.temperature <= 28.5
        ph_ok = 7.9 <= w.ph <= 8.5
        water = [
            ("Temperature", f"{w.temperature:.1f} °C", S.OK if temp_ok else S.WARN),
            ("Salinity", f"{w.salinity:.1f} ppt", S.OK if 33.0 <= w.salinity <= 36.5 else S.WARN),
            ("pH", f"{w.ph:.2f}", S.OK if ph_ok else S.WARN),
            ("NH₃", f"{w.ammonia:.2f} ppm", S.level_color(w.ammonia, 0.05, 0.25)),
            ("NO₂", f"{w.nitrite:.2f} ppm", S.level_color(w.nitrite, 0.05, 0.25)),
            ("NO₃", f"{w.nitrate:.0f} ppm", S.level_color(w.nitrate, 20.0, 50.0)),
            ("Turbidity", f"{w.turbidity * 100:.0f} %", S.level_color(w.turbidity, 0.3)),
            ("Algae", f"{algae * 100:.0f} %", S.level_color(algae, 0.3)),
        ]
    else:
        head.insert(0, ("Aquarium", "Freshwater"))
        temp_ok = 22.0 <= w.temperature <= 28.0
        ph_ok = 6.0 <= w.ph <= 7.8
        water = [
            ("Temperature", f"{w.temperature:.1f} °C", S.OK if temp_ok else S.WARN),
            ("pH", f"{w.ph:.1f}", S.OK if ph_ok else S.WARN),
            ("NH₃", f"{w.ammonia:.2f} ppm", S.level_color(w.ammonia, 0.25, 0.25)),
            ("NO₂", f"{w.nitrite:.2f} ppm", S.level_color(w.nitrite, 0.25, 0.25)),
            ("NO₃", f"{w.nitrate:.0f} ppm", S.level_color(w.nitrate, 40.0, 80.0)),
            ("Turbidity", f"{w.turbidity * 100:.0f} %", S.level_color(w.turbidity, 0.3)),
            ("Algae", f"{algae * 100:.0f} %", S.level_color(algae, 0.3)),
        ]
    alive = [f.hunger for f in world.fish if f.alive]
    hunger = sum(alive) / len(alive) if alive else 0.0
    fed = round(min(max(1.0 - hunger, 0.0), 1.0), 2)
    clock = clock_text(world, minutes)
    return (clock, tuple(head), tuple(water), (fed, S.level_color(hunger, 0.55, 0.8)))


def summary_colors(water: tuple, fed_color) -> tuple:
    """The three dots of the compact line: water chemistry, cleanliness, fish."""
    rank = [S.OK, S.WARN, S.BAD].index
    colors = [row[2] for row in water]
    n = len(colors) - 2     # the last two rows (turbidity, algae) are cleanliness
    return max(colors[:n], key=rank), max(colors[n:], key=rank), fed_color


class InfoPanel:
    """Clock and water panel at the top left: one compact line, or the full list.

    It is collapsed by default so it does not cover the land; Tab pins it open
    and hovering it opens it for as long as the mouse stays on it.
    """

    W, ROW, PERIOD = 184, 19, 0.2
    POS = (12, 12)
    BACK = S.DARK

    def __init__(self) -> None:
        self.expanded = False   # pinned open with Tab
        self.hovered = False
        self.surf: pygame.Surface | None = None      # full panel
        self.compact: pygame.Surface | None = None   # one line
        self.key: tuple | None = None
        self.next_at = 0.0

    def refresh(self, world, now: float, force: bool = False) -> None:
        if not (force or now >= self.next_at):
            return
        self.next_at = now + self.PERIOD
        key = panel_rows(world)
        if key != self.key:
            self.key = key
            self.surf = self._render(*key)
            self.compact = self._render_compact(*key)

    @property
    def open(self) -> bool:
        return self.expanded or self.hovered

    @property
    def shown(self) -> pygame.Surface | None:
        return self.surf if self.open else self.compact

    def hover(self, pos) -> None:
        """pos: mouse position, or None when the mouse cannot open the panel."""
        surf = self.shown
        self.hovered = (pos is not None and surf is not None
                        and surf.get_rect(topleft=self.POS).collidepoint(pos))

    def _render_compact(self, clock, head, water, fed) -> pygame.Surface:
        name = next((v for l, v, *_ in head if l == "Aquarium"), "")
        text = S.text(f"{name} \u00b7 {clock}" if name else clock, size=13)
        flake = self._flake() if any(r[0] == "Tank" for r in head) else None
        x0 = 12 + (flake.get_width() + 6 if flake else 0)
        w = x0 + text.get_width() + 12 + 3 * 11 + 6
        surf = S.panel(w, 26, radius=13, color=self.BACK, edge=S.DARK_EDGE)
        if flake:
            surf.blit(flake, (12, (26 - flake.get_height()) // 2))
        surf.blit(text, (x0, (26 - text.get_height()) // 2))
        for i, color in enumerate(summary_colors(water, fed[1])):
            pygame.draw.circle(surf, color, (x0 + text.get_width() + 14 + i * 11, 13), 3)
        return surf

    _FLAKE: pygame.Surface | None = None

    @classmethod
    def _flake(cls) -> pygame.Surface:
        """Small ice-blue snowflake that marks the frozen state."""
        if cls._FLAKE is None:
            flake = pygame.transform.smoothscale(art.icon("freeze"), (16, 16))
            flake.fill((150, 215, 245, 255), special_flags=pygame.BLEND_RGBA_MULT)
            cls._FLAKE = flake.convert_alpha()
        return cls._FLAKE

    def _render(self, clock, head, water, fed) -> pygame.Surface:
        h = 40 + len(head) * self.ROW + 10 + len(water) * self.ROW + 30
        title = S.text(clock, size=15 if len(clock) < 20 else 13, bold=True)
        flake = self._flake() if any(r[0] == "Tank" for r in head) else None
        tx = 12 + (flake.get_width() + 6 if flake else 0)
        rows = [S.text(v, size=13).get_width() + S.text(l, S.DIM, 13).get_width() + 52
                for l, v, *_ in list(head) + list(water)]
        self.W = max(184, tx + title.get_width() + 12, *rows)
        surf = S.panel(self.W, h, color=self.BACK, edge=S.DARK_EDGE)
        if flake:
            surf.blit(flake, (12, 10))
        surf.blit(title, (tx, 9 + (15 - title.get_height()) // 2 + 2))
        y = 33
        for label, value, *extra in head:
            self._row(surf, y, label, value)
            dot = extra[0] if extra else None
            if dot is not None:
                pygame.draw.circle(surf, dot, (self.W - 16, y + 9), 3)
            y += self.ROW
        pygame.draw.line(surf, S.PANEL_EDGE, (12, y + 4), (self.W - 12, y + 4))
        y += 11
        for label, value, color in water:
            self._row(surf, y, label, value)
            pygame.draw.circle(surf, color, (self.W - 16, y + 9), 3)
            y += self.ROW
        y += 4
        value, color = fed
        label = S.text("Fish fed", S.DIM, 13)
        surf.blit(label, (12, y))
        S.bar(surf, pygame.Rect(82, y + label.get_height() // 2 - 2, 76, 5), value, color)
        pygame.draw.circle(surf, color, (self.W - 16, y + 9), 3)
        return surf

    def _row(self, surf, y: int, label: str, value: str) -> None:
        surf.blit(S.text(label, S.DIM, 13), (12, y + 1))
        v = S.text(value, size=13)
        surf.blit(v, (self.W - 28 - v.get_width(), y + 1))

    def draw(self, screen: pygame.Surface) -> None:
        if self.shown is not None:
            screen.blit(self.shown, self.POS)


class CoinPill:
    """Coin balance next to the info panel; counts to the new value and flashes on a change."""

    H = 26

    def __init__(self, balance: int) -> None:
        self.shown = float(balance)
        self.flash_at = -10.0
        self.flash_sign = 0
        self.coin = art.coin(14)
        self.back: dict[int, pygame.Surface] = {}
        self.last = 0.0

    def pulse(self, delta: int, now: float) -> None:
        self.flash_at, self.flash_sign = now, (1 if delta > 0 else -1)

    def update(self, balance: int, now: float) -> None:
        step = max(1.0, abs(balance - self.shown) * min(1.0, (now - self.last) * 8.0))
        self.last = now
        if abs(balance - self.shown) <= step:
            self.shown = float(balance)
        else:
            self.shown += step if balance > self.shown else -step

    def draw(self, screen: pygame.Surface, pos: tuple[int, int], now: float) -> None:
        age = now - self.flash_at
        flash = max(0.0, 1.0 - age / 0.8) if self.flash_sign else 0.0
        color = S.TEXT
        if flash > 0:
            tint = (140, 220, 150) if self.flash_sign > 0 else (236, 140, 120)
            color = tuple(int(a + (b - a) * flash) for a, b in zip(S.TEXT, tint))
        label = S.text(str(int(round(self.shown))), color, 13, bold=True)
        w = label.get_width() + 14 + 8 + self.coin.get_width() + 6
        if w not in self.back:
            self.back[w] = S.panel(w, self.H, radius=self.H // 2, color=S.DARK, edge=S.DARK_EDGE)
        x, y = pos
        screen.blit(self.back[w], (x, y))
        coin = self.coin
        if flash > 0.5:
            size = int(coin.get_width() * (1.0 + 0.3 * (flash - 0.5) * 2))
            coin = pygame.transform.smoothscale(coin, (size, size))
        screen.blit(coin, coin.get_rect(center=(x + 8 + self.coin.get_width() // 2, y + self.H // 2)))
        screen.blit(label, (x + 14 + self.coin.get_width() + 2, y + (self.H - label.get_height()) // 2))


class HelpOverlay:
    """Centred list of every control, in two columns."""

    COL_W = 420

    def __init__(self, tank_id: str = "freshwater") -> None:
        self.visible = False
        columns = help_columns(tank_id)
        row, head = 20, 28
        heights = [sum(head if isinstance(line, str) else row for line in col) for col in columns]
        h = 56 + max(heights) + 16
        w = self.COL_W * len(columns)
        surf = S.panel(w, h, radius=14, color=(10, 16, 20, 205))
        surf.blit(S.text("Controls", size=18, bold=True), (24, 16))
        hint = S.text("H to close", S.DIM, 12)
        surf.blit(hint, (w - 24 - hint.get_width(), 22))
        for ci, col in enumerate(columns):
            x0, y = ci * self.COL_W, 48
            for line in col:
                if isinstance(line, str):
                    surf.blit(S.text(line.upper(), (140, 186, 190), 12, bold=True), (x0 + 24, y + 9))
                    y += head
                else:
                    keys, what = line
                    surf.blit(S.text(keys, size=13, bold=True), (x0 + 24, y))
                    surf.blit(S.text(what, S.DIM, 13), (x0 + 112, y))
                    y += row
        self.surf = surf
        self.rect = surf.get_rect(center=(C.WIDTH // 2, C.HEIGHT // 2))

    def draw(self, screen: pygame.Surface) -> None:
        if self.visible:
            screen.blit(self.surf, self.rect)


class ZoomPill:
    """Small "2.3x" pill at the bottom right while the view is zoomed; a click resets the view."""

    H = 26
    MARGIN = 16

    def __init__(self) -> None:
        self.rect = pygame.Rect(0, 0, 0, 0)
        self._cache: dict[tuple[str, bool], pygame.Surface] = {}

    def hit(self, pos) -> bool:
        return self.rect.collidepoint(pos)

    def draw(self, screen: pygame.Surface, zoom: float, hover_pos=None) -> None:
        hovered = hover_pos is not None and self.rect.collidepoint(hover_pos)
        label = f"{zoom:.1f}x"
        key = (label, hovered)
        if key not in self._cache:
            a = S.text(label, S.TEXT, 13, bold=True)
            b = S.text("reset", S.DIM, 12) if hovered else None
            w = a.get_width() + (b.get_width() + 10 if b else 0) + 24
            surf = S.panel(w, self.H, radius=13, color=(12, 19, 23, 215 if hovered else 175),
                           edge=S.DARK_EDGE)
            surf.blit(a, (12, (self.H - a.get_height()) // 2))
            if b:
                surf.blit(b, (12 + a.get_width() + 10, (self.H - b.get_height()) // 2))
            if len(self._cache) > 200:
                self._cache.clear()
            self._cache[key] = surf
        surf = self._cache[key]
        self.rect = surf.get_rect(bottomright=(C.WIDTH - self.MARGIN, C.HEIGHT - self.MARGIN))
        screen.blit(surf, self.rect)


@dataclass
class _Toast:
    kind: str
    surf: pygame.Surface
    born: float


class Toasts:
    """Short messages at the bottom centre that fade out."""

    LIFE, FADE = 2.5, 0.6

    def __init__(self) -> None:
        self.items: list[_Toast] = []
        self.messages: list[str] = []  # history, for tests

    def add(self, message: str, now: float, kind: str = "") -> None:
        """A new toast replaces an older one of the same kind."""
        label = S.text(message)
        surf = S.panel(label.get_width() + 28, 28, radius=14, color=(12, 19, 23, 170))
        surf.blit(label, (14, (28 - label.get_height()) // 2))
        self.items = [t for t in self.items if not kind or t.kind != kind][-2:]
        self.items.append(_Toast(kind, surf, now))
        self.messages.append(message)
        del self.messages[:-50]

    def update(self, now: float) -> None:
        self.items = [t for t in self.items if now - t.born < self.LIFE]

    def draw(self, screen: pygame.Surface, now: float, bottom: int, only: str | None = None) -> None:
        """only: draw just the toasts of this kind (rest mode shows its own hint)."""
        y = bottom
        for toast in reversed(self.items):
            if only is not None and toast.kind != only:
                continue
            left = self.LIFE - (now - toast.born)
            toast.surf.set_alpha(int(255 * min(1.0, max(0.0, left / self.FADE))))
            y -= toast.surf.get_height()
            screen.blit(toast.surf, ((C.WIDTH - toast.surf.get_width()) // 2, y))
            y -= 6


class StreamPill:
    """Small LIVE badge (red dot, elapsed time) or "Connecting..."; always visible while streaming."""

    def __init__(self) -> None:
        self.cache: dict[tuple, pygame.Surface] = {}

    def draw(self, screen: pygame.Surface, status: str, seconds: float, now: float, discreet: bool = False) -> None:
        if status not in ("live", "connecting"):
            return
        if status == "live":
            t = int(seconds)
            label, dot = f"LIVE {t // 3600:02d}:{t // 60 % 60:02d}:{t % 60:02d}", (232, 56, 50)
        else:
            label, dot = "Connecting...", (226, 176, 80)
        key = (label, discreet)
        surf = self.cache.get(key)
        if surf is None:
            if len(self.cache) > 60:
                self.cache.clear()
            text = S.text(label, S.TEXT, 12 if discreet else 13, bold=True)
            surf = S.panel(text.get_width() + 34, 26, radius=13, color=(12, 19, 23, 150 if discreet else 205),
                           edge=S.DARK_EDGE)
            surf.blit(text, (26, (26 - text.get_height()) // 2))
            self.cache[key] = surf
        pulse = 0.65 + 0.35 * (0.5 + 0.5 * math.sin(now * 4.0)) if status == "live" else 1.0
        x, y = 14, C.HEIGHT - 14 - surf.get_height()
        screen.blit(surf, (x, y))
        r, g, b = dot
        pygame.draw.circle(screen, (int(r * pulse), int(g * pulse), int(b * pulse)), (x + 14, y + 13), 5)


class ProgressPill:
    """Water change progress at the bottom centre."""

    W, H = 232, 40

    def __init__(self) -> None:
        self.back = S.panel(self.W, self.H, radius=12, color=(12, 19, 23, 175))
        self.pos = ((C.WIDTH - self.W) // 2, C.HEIGHT - self.H - 16)

    def draw(self, screen: pygame.Surface, value: float, label: str = "Changing water") -> None:
        x, y = self.pos
        screen.blit(self.back, (x, y))
        screen.blit(S.text(label, size=13), (x + 16, y + 7))
        pct = S.text(f"{int(value * 20) * 5} %", S.DIM, 13)
        screen.blit(pct, (x + self.W - 16 - pct.get_width(), y + 7))
        S.bar(screen, pygame.Rect(x + 16, y + 28, self.W - 32, 4), value, (140, 190, 200))


def sex_icon(sex: str, color, size: int = 15) -> pygame.Surface:
    """Drawn male / female sign (circle with an arrow or a cross); fonts often lack the glyphs."""
    k = 4
    big = pygame.Surface((size * k, size * k), pygame.SRCALPHA)
    r = size * 0.27 * k
    lw = max(1, int(size * 0.11 * k))
    if sex == "m":
        c = (size * 0.40 * k, size * 0.62 * k)
        pygame.draw.circle(big, color, c, r, lw)
        tip = (size * 0.86 * k, size * 0.14 * k)
        a = (c[0] + r * 0.72, c[1] - r * 0.72)
        pygame.draw.line(big, color, a, tip, lw)
        pygame.draw.line(big, color, tip, (tip[0] - size * 0.30 * k, tip[1]), lw)
        pygame.draw.line(big, color, tip, (tip[0], tip[1] + size * 0.30 * k), lw)
    else:
        c = (size * 0.5 * k, size * 0.36 * k)
        pygame.draw.circle(big, color, c, r, lw)
        pygame.draw.line(big, color, (c[0], c[1] + r), (c[0], size * 0.94 * k), lw)
        pygame.draw.line(big, color, (size * 0.30 * k, size * 0.73 * k), (size * 0.70 * k, size * 0.73 * k), lw)
    return pygame.transform.smoothscale(big, (size, size)).convert_alpha()


SEX_COLOR = {"m": (128, 178, 226), "f": (232, 150, 178)}
STAGE_COLOR = {"young": (150, 206, 150), "adult": S.TEXT, "old": (206, 178, 130)}
EGG_COLOR = (226, 204, 120)


def cause_text(fish, world) -> str:
    """Main reason an animal is sick, in plain words."""
    causes = life.stress_of(fish, life.toxicity(world.water), world.water.temperature)
    main = max(causes, key=causes.get)
    if causes[main] <= 0.02:
        return "recovering"
    if main == "water":
        return "poor water quality"
    if main == "temperature":
        return "water too cold" if world.water.temperature < fish.species.temp_range[0] else "water too hot"
    if main == "hunger":
        return "starving"
    return "old age"


class FishTag:
    """Tag of the animal under the mouse (Look tool): name, sex, stage and age, health, hunger, eggs, illness."""

    RADIUS = 30.0

    def __init__(self) -> None:
        self.cards: dict[tuple, pygame.Surface] = {}

    def find(self, world, pos):
        """Nearest animal (living, or a dead body) within RADIUS px of pos, or None."""
        best, best_d = None, self.RADIUS ** 2
        for fish in world.fish:
            d = (fish.pos.x - pos[0]) ** 2 + (fish.pos.y - pos[1]) ** 2
            if d <= best_d:
                best, best_d = fish, d
        return best

    def _card(self, fish, world) -> pygame.Surface:
        sp = fish.species
        level = lambda v: int(round(min(max(v, 0.0), 1.0) * 20))
        age = life.age_text(fish)
        cause = cause_text(fish, world) if fish.sick and world is not None else ""
        key = (sp.id, fish.sex, fish.alive, fish.stage, age, level(fish.health), level(fish.hunger),
               fish.eggs > 0, cause)
        card = self.cards.get(key)
        if card is not None:
            return card
        if len(self.cards) > 300:
            self.cards.clear()
        name = S.text(sp.common_name, size=14, bold=True)
        latin = S.text(sp.scientific_name, S.DIM, 12, italic=True)
        lines: list[tuple[str, object]] = []
        if not fish.alive:
            lines.append(("text", S.text("Dead", S.BAD, 13, bold=True)))
            lines.append(("text", S.text("Remove it with the siphon", S.DIM, 12)))
        else:
            lines.append(("text", S.text(f"{fish.stage.capitalize()} \u00b7 {age}",
                                         STAGE_COLOR[fish.stage], 12)))
            lines.append(("bar", ("Health", fish.health, S.level_color(1.0 - level(fish.health) / 20, 0.25, 0.5))))
            lines.append(("bar", ("Hunger", fish.hunger, S.level_color(level(fish.hunger) / 20, 0.55, 0.8))))
            if fish.eggs > 0:
                lines.append(("text", S.text("Carrying eggs", EGG_COLOR, 12)))
            if cause:
                lines.append(("text", S.text(f"Sick: {cause}", S.BAD, 12)))
        label_w = S.text("Health", S.DIM, 12).get_width()
        w = max(name.get_width() + 24, latin.get_width(), label_w + 90,
                *(l.get_width() for t, l in lines if t == "text")) + 24
        h = 8 + 18 + 17 + sum(16 if t == "bar" else 15 for t, _ in lines) + 12
        surf = S.panel(w, h, radius=9, color=(12, 19, 23, 190))
        surf.blit(name, (12, 7))
        if fish.alive:
            surf.blit(sex_icon(fish.sex, SEX_COLOR[fish.sex]), (12 + name.get_width() + 6, 8))
        surf.blit(latin, (12, 25))
        y = 8 + 18 + 17 + 1
        for n, (kind, item) in enumerate(lines):
            first = n == 0
            if kind == "text":
                surf.blit(item, (12, y))
                y += 18 if first else 15
            else:
                title, value, color = item
                surf.blit(S.text(title, S.DIM, 12), (12, y - 2))
                x = 12 + label_w + 8
                S.bar(surf, pygame.Rect(x, y + 4, w - x - 12, 5), value, color)
                y += 16
        self.cards[key] = surf
        return surf

    def draw(self, screen: pygame.Surface, fish, at=None, world=None) -> None:
        """at: screen position of the fish (default: its tank position, i.e. no zoom)."""
        card = self._card(fish, world)
        fx, fy = (fish.pos.x, fish.pos.y) if at is None else at
        x = int(fx) + 16
        y = int(fy) - card.get_height() - 14
        if x + card.get_width() > C.WIDTH - 8:
            x = int(fx) - 16 - card.get_width()
        if y < 8:
            y = int(fy) + 18
        screen.blit(card, (x, y))
