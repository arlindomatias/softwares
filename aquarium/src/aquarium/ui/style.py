"""Shared look of the UI: colours, fonts, panels and cached text."""

from __future__ import annotations

from functools import lru_cache

import pygame

PANEL = (12, 19, 23, 150)
PANEL_EDGE = (190, 215, 220, 38)
TEXT = (220, 228, 228)
DIM = (150, 166, 170)
ICON = (214, 226, 228)
OK = (118, 176, 128)
WARN = (212, 168, 92)
BAD = (196, 98, 90)
DARK = (20, 30, 30, 170)       # pills over the busy backdrop
DARK_EDGE = (190, 215, 220, 90)
BAR_BG = (70, 84, 90, 170)


@lru_cache(maxsize=None)
def font(size: int = 14, bold: bool = False, italic: bool = False) -> pygame.font.Font:
    """Small clean system font (cached)."""
    return pygame.font.SysFont("dejavusans,arial", size, bold=bold, italic=italic)


@lru_cache(maxsize=512)
def text(value: str, color: tuple[int, int, int] = TEXT, size: int = 14,
         bold: bool = False, italic: bool = False) -> pygame.Surface:
    """Rendered text, re-rendered only for new strings."""
    return font(size, bold, italic).render(value, True, color).convert_alpha()


def clear_caches() -> None:
    """Drop fonts and surfaces (they die with pygame.quit)."""
    font.cache_clear()
    text.cache_clear()


def panel(w: int, h: int, radius: int = 10, color=PANEL, edge=PANEL_EDGE) -> pygame.Surface:
    """Translucent rounded panel with a faint edge."""
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(surf, color, surf.get_rect(), border_radius=radius)
    pygame.draw.rect(surf, edge, surf.get_rect(), 1, border_radius=radius)
    return surf.convert_alpha()


def bar(surf: pygame.Surface, rect: pygame.Rect, value: float, color) -> None:
    """Thin rounded value bar, value in 0..1."""
    r = rect.height // 2
    pygame.draw.rect(surf, BAR_BG, rect, border_radius=r)
    fill = int(round(rect.width * min(max(value, 0.0), 1.0)))
    if fill > 0:
        pygame.draw.rect(surf, color, (rect.x, rect.y, max(fill, rect.height), rect.height),
                         border_radius=r)


def level_color(value: float, warn: float, bad: float | None = None):
    """Status colour for a value where higher is worse."""
    if bad is not None and value > bad:
        return BAD
    return WARN if value > warn else OK
