"""HUD widgets: toolbar, info panel, help overlay, toasts, fish tag, progress pill.

Widgets cache their surfaces and only re-render when what they show changes.
"""

from __future__ import annotations

from dataclasses import dataclass

import pygame

from aquarium.core import config as C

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
]

HELP_LINES: list[tuple[str, str] | str] = [
    "Tools",
    ("1", "Look: hover a fish to identify it"),
    ("2", "Feed: click to drop a pinch of flakes"),
    ("3", "Scrub: drag over the glass to remove algae"),
    ("4", "Siphon: hold in the water to vacuum waste"),
    ("5", "Tap the glass (faster clicks, stronger tap)"),
    ("6", "Mist: click or hold above the water"),
    ("7", "Change 25 % of the water"),
    ("Right click", "back to Look"),
    "Tank",
    ("L", "lights: schedule / on / off"),
    ("Space", "pause"),
    ("+  −", "speed ×1, ×4, ×16, ×60"),
    ("M", "mute"),
    ("[  ]", "volume down / up"),
    "Screen",
    ("Tab", "expand or collapse the info panel"),
    ("F11", "full screen (Esc leaves)"),
    ("H  ?", "this help"),
    ("U", "hide or show all UI"),
    ("F3  F12", "debug overlay / screenshot"),
    ("Esc", "quit"),
]


class Toolbar:
    """Seven tool buttons and a full-screen button at the top right, above the water."""

    R = 16
    GAP = 6
    PAD = 6
    SEP = 8  # extra space before the full-screen button
    FS = "fullscreen"
    RIGHT = 1200  # right edge: clears the filter pipe at x ~1215-1260

    def __init__(self) -> None:
        d = self.R * 2
        n = len(TOOLS) + 1
        width = n * d + (n - 1) * self.GAP + self.SEP + self.PAD * 2
        self.rect = pygame.Rect(self.RIGHT - width, 12, width, d + self.PAD * 2)
        self.centers = [(self.rect.x + self.PAD + self.R + i * (d + self.GAP),
                         self.rect.y + self.PAD + self.R) for i in range(len(TOOLS))]
        self.fs_center = (self.rect.right - self.PAD - self.R, self.centers[0][1])
        self.back = S.panel(self.rect.width, self.rect.height, radius=self.rect.height // 2,
                       color=S.DARK, edge=S.DARK_EDGE)
        styles = {
            "normal": ((255, 255, 255, 12), (200, 222, 226, 40), 215),
            "hover": ((255, 255, 255, 34), (210, 230, 234, 90), 255),
            "active": ((150, 196, 202, 90), (206, 236, 240, 190), 255),
            "disabled": ((255, 255, 255, 6), (200, 222, 226, 20), 80),
        }
        self.buttons: dict[str, list[pygame.Surface]] = {}
        icons = [art.icon(tool) for tool, _, _ in TOOLS] + [art.icon("expand"), art.icon("collapse")]
        for state, (fill, edge, icon_alpha) in styles.items():
            self.buttons[state] = []
            for ic in icons:
                big = pygame.Surface((d * 4, d * 4), pygame.SRCALPHA)
                pygame.draw.circle(big, fill, (d * 2, d * 2), d * 2)
                pygame.draw.circle(big, edge, (d * 2, d * 2), d * 2, 5)
                btn = pygame.transform.smoothscale(big, (d, d)).convert_alpha()
                faded = ic.copy()
                faded.fill((255, 255, 255, icon_alpha), special_flags=pygame.BLEND_RGBA_MULT)
                btn.blit(faded, faded.get_rect(center=(self.R, self.R)))
                self.buttons[state].append(btn)

    def hit(self, pos) -> str | None:
        """Tool id of the button under pos (or "fullscreen")."""
        cx, cy = self.fs_center
        if (pos[0] - cx) ** 2 + (pos[1] - cy) ** 2 <= (self.R + 2) ** 2:
            return self.FS
        for (tool, _, _), (cx, cy) in zip(TOOLS, self.centers):
            if (pos[0] - cx) ** 2 + (pos[1] - cy) ** 2 <= (self.R + 2) ** 2:
                return tool
        return None

    def draw(self, screen: pygame.Surface, active: str, hover: str | None,
             change: float | None, fullscreen: bool = False) -> None:
        """change: water change progress 0..1, or None when idle."""
        screen.blit(self.back, self.rect)
        for i, ((tool, _, _), (cx, cy)) in enumerate(zip(TOOLS, self.centers)):
            if tool == "water_change" and change is not None:
                state = "disabled"
            elif tool == active:
                state = "active"
            elif tool == hover:
                state = "hover"
            else:
                state = "normal"
            screen.blit(self.buttons[state][i], (cx - self.R, cy - self.R))
        fs = len(TOOLS) + (1 if fullscreen else 0)
        screen.blit(self.buttons["hover" if hover == self.FS else "normal"][fs],
                    (self.fs_center[0] - self.R, self.fs_center[1] - self.R))
        if hover is not None:
            self._tooltip(screen, hover, change, fullscreen)

    def _tooltip(self, screen: pygame.Surface, tool: str, change: float | None,
                 fullscreen: bool = False) -> None:
        if tool == self.FS:
            i, key = len(TOOLS), "F11"
            name = "Leave full screen" if fullscreen else "Full screen"
            center = self.fs_center
        else:
            i = [t for t, _, _ in TOOLS].index(tool)
            _, key, name = TOOLS[i]
            center = self.centers[i]
        if tool == "water_change":
            name += " 25 %" + (" (running)" if change is not None else "")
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


def panel_rows(world) -> tuple:
    """Everything the info panel shows, as a hashable tuple of display values."""
    hour = world.hour
    minutes = int(hour * 60)
    lit = "on" if world.light > 0.5 else "off"
    override = world.lights_override
    lights = f"auto ({lit})" if override is None else ("on" if override else "off")
    head = [("Lights", lights)]
    if world.paused:
        head.append(("Speed", "paused"))
    elif world.speed != 1:
        head.append(("Speed", f"×{world.speed:g}"))

    w = world.water
    algae = float(w.glass_algae.mean())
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
    clock = f"Day {world.day + 1} · {minutes // 60:02d}:{minutes % 60:02d}"
    return (clock, tuple(head), tuple(water), (fed, S.level_color(hunger, 0.55, 0.8)))


def summary_colors(water: tuple, fed_color) -> tuple:
    """The three dots of the compact line: water chemistry, cleanliness, fish."""
    rank = [S.OK, S.WARN, S.BAD].index
    colors = [row[2] for row in water]
    return max(colors[:5], key=rank), max(colors[5:], key=rank), fed_color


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
        label = clock
        speed = dict(head).get("Speed")
        if speed:  # only shown when the game is not at normal speed
            label += f" · {speed}"
        text = S.text(label, size=13)
        w = 12 + text.get_width() + 12 + 3 * 11 + 6
        surf = S.panel(w, 26, radius=13, color=self.BACK, edge=S.DARK_EDGE)
        surf.blit(text, (12, (26 - text.get_height()) // 2))
        for i, color in enumerate(summary_colors(water, fed[1])):
            pygame.draw.circle(surf, color, (12 + text.get_width() + 14 + i * 11, 13), 3)
        return surf

    def _render(self, clock, head, water, fed) -> pygame.Surface:
        h = 40 + len(head) * self.ROW + 10 + len(water) * self.ROW + 30
        surf = S.panel(self.W, h, color=self.BACK, edge=S.DARK_EDGE)
        surf.blit(S.text(clock, size=15, bold=True), (12, 9))
        y = 33
        for label, value in head:
            self._row(surf, y, label, value)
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


class HelpOverlay:
    """Centred list of every control."""

    def __init__(self) -> None:
        self.visible = False
        row, head = 20, 28
        h = 56 + sum(head if isinstance(line, str) else row for line in HELP_LINES) + 16
        surf = S.panel(430, h, radius=14, color=(10, 16, 20, 205))
        surf.blit(S.text("Controls", size=18, bold=True), (24, 16))
        hint = S.text("H to close", S.DIM, 12)
        surf.blit(hint, (430 - 24 - hint.get_width(), 22))
        y = 48
        for line in HELP_LINES:
            if isinstance(line, str):
                surf.blit(S.text(line.upper(), (140, 186, 190), 12, bold=True), (24, y + 9))
                y += head
            else:
                keys, what = line
                surf.blit(S.text(keys, size=13, bold=True), (24, y))
                surf.blit(S.text(what, S.DIM, 13), (122, y))
                y += row
        self.surf = surf
        self.rect = surf.get_rect(center=(C.WIDTH // 2, C.HEIGHT // 2))

    def draw(self, screen: pygame.Surface) -> None:
        if self.visible:
            screen.blit(self.surf, self.rect)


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

    def draw(self, screen: pygame.Surface, now: float, bottom: int) -> None:
        y = bottom
        for toast in reversed(self.items):
            left = self.LIFE - (now - toast.born)
            toast.surf.set_alpha(int(255 * min(1.0, max(0.0, left / self.FADE))))
            y -= toast.surf.get_height()
            screen.blit(toast.surf, ((C.WIDTH - toast.surf.get_width()) // 2, y))
            y -= 6


class ProgressPill:
    """Water change progress at the bottom centre."""

    W, H = 232, 40

    def __init__(self) -> None:
        self.back = S.panel(self.W, self.H, radius=12, color=(12, 19, 23, 175))
        self.pos = ((C.WIDTH - self.W) // 2, C.HEIGHT - self.H - 16)

    def draw(self, screen: pygame.Surface, value: float) -> None:
        x, y = self.pos
        screen.blit(self.back, (x, y))
        screen.blit(S.text("Changing water", size=13), (x + 16, y + 7))
        pct = S.text(f"{int(value * 20) * 5} %", S.DIM, 13)
        screen.blit(pct, (x + self.W - 16 - pct.get_width(), y + 7))
        S.bar(screen, pygame.Rect(x + 16, y + 28, self.W - 32, 4), value, (140, 190, 200))


class FishTag:
    """Name tag and hunger bar of the fish under the mouse (Look tool)."""

    RADIUS = 30.0

    def __init__(self) -> None:
        self.cards: dict[tuple[str, int], pygame.Surface] = {}

    def find(self, world, pos):
        """Nearest living fish within RADIUS px of pos, or None."""
        best, best_d = None, self.RADIUS ** 2
        for fish in world.fish:
            if not fish.alive:
                continue
            d = (fish.pos.x - pos[0]) ** 2 + (fish.pos.y - pos[1]) ** 2
            if d <= best_d:
                best, best_d = fish, d
        return best

    def _card(self, species, hunger: float) -> pygame.Surface:
        level = int(round(min(max(hunger, 0.0), 1.0) * 20))
        key = (species.id, level)
        if key not in self.cards:
            name = S.text(species.common_name, size=14, bold=True)
            latin = S.text(species.scientific_name, S.DIM, 12, italic=True)
            label = S.text("Hunger", S.DIM, 12)
            w = max(name.get_width(), latin.get_width(), label.get_width() + 70) + 24
            surf = S.panel(w, 64, radius=9, color=(12, 19, 23, 180))
            surf.blit(name, (12, 7))
            surf.blit(latin, (12, 25))
            surf.blit(label, (12, 42))
            x = 12 + label.get_width() + 8
            value = level / 20
            S.bar(surf, pygame.Rect(x, 48, w - x - 12, 5), value,
                  S.level_color(value, 0.55, 0.8))
            self.cards[key] = surf
        return self.cards[key]

    def draw(self, screen: pygame.Surface, fish) -> None:
        card = self._card(fish.species, fish.hunger)
        x = int(fish.pos.x) + 16
        y = int(fish.pos.y) - card.get_height() - 14
        if x + card.get_width() > C.WIDTH - 8:
            x = int(fish.pos.x) - 16 - card.get_width()
        if y < 8:
            y = int(fish.pos.y) + 18
        screen.blit(card, (x, y))
