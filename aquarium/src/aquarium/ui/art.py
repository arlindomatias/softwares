"""Procedural icons, cursors and effects, pre-rendered at build time.

Everything is drawn at SS times the final size and smooth-scaled down.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import pygame

from .style import ICON

SS = 4


@dataclass
class Sprite:
    """A surface and the pixel inside it that sits on the mouse position."""
    surf: pygame.Surface
    hot: tuple[int, int]

    def blit(self, screen: pygame.Surface, pos) -> None:
        screen.blit(self.surf, (pos[0] - self.hot[0], pos[1] - self.hot[1]))


def _canvas(w: int, h: int, ss: int = SS) -> pygame.Surface:
    return pygame.Surface((w * ss, h * ss), pygame.SRCALPHA)


def _down(big: pygame.Surface, ss: int = SS) -> pygame.Surface:
    size = (big.get_width() // ss, big.get_height() // ss)
    return pygame.transform.smoothscale(big, size).convert_alpha()


def _s(*pts) -> list[tuple[float, float]]:
    return [(x * SS, y * SS) for x, y in pts]


def _line(surf, color, a, b, width: float) -> None:
    """Thick line with round caps (coordinates in final pixels)."""
    a, b = _s(a, b)
    w = max(1, int(width * SS))
    pygame.draw.line(surf, color, a, b, w)
    pygame.draw.circle(surf, color, a, w / 2)
    pygame.draw.circle(surf, color, b, w / 2)


def _with_shadow(sprite: pygame.Surface, hot: tuple[int, int], alpha: int = 90) -> Sprite:
    """Add a soft drop shadow so a cursor reads on bright and dark areas."""
    pad = 6
    out = pygame.Surface((sprite.get_width() + pad * 2, sprite.get_height() + pad * 2),
                         pygame.SRCALPHA)
    shadow = out.copy()
    dark = sprite.copy()
    dark.fill((0, 0, 0, alpha), special_flags=pygame.BLEND_RGBA_MULT)
    shadow.blit(dark, (pad + 2, pad + 3))
    out.blit(pygame.transform.gaussian_blur(shadow, 3), (0, 0))
    out.blit(sprite, (pad, pad))
    return Sprite(out.convert_alpha(), (hot[0] + pad, hot[1] + pad))


# ---------------------------------------------------------------- toolbar icons
def icon(name: str) -> pygame.Surface:
    """24 px light line icon for a tool."""
    s = _canvas(24, 24)
    c = ICON
    if name == "look":
        pygame.draw.circle(s, c, _s((10, 10))[0], 7 * SS, int(2 * SS))
        _line(s, c, (15, 15), (20.5, 20.5), 2.8)
    elif name == "feed":
        pygame.draw.rect(s, c, (6 * SS, 3 * SS, 12 * SS, 3.5 * SS), border_radius=SS)
        pygame.draw.rect(s, c, (7 * SS, 7.5 * SS, 10 * SS, 9 * SS), int(1.7 * SS),
                         border_radius=2 * SS)
        for x, y, r in ((7, 20, 1.5), (12.5, 21.5, 1.2), (17, 19.5, 1.5)):
            pygame.draw.circle(s, c, _s((x, y))[0], r * SS)
    elif name == "scrub":
        pygame.draw.rect(s, c, (3 * SS, 7 * SS, 18 * SS, 8 * SS), int(1.8 * SS),
                         border_radius=3 * SS)
        pygame.draw.rect(s, c, (3 * SS, 15.5 * SS, 18 * SS, 3 * SS), border_radius=SS)
        _line(s, c, (8, 4), (16, 4), 1.8)
    elif name == "siphon":
        pts = [(19, 2), (18, 7), (14, 10), (9, 11), (7, 13)]
        for a, b in zip(pts, pts[1:]):
            _line(s, c, a, b, 2.2)
        pygame.draw.rect(s, c, (4 * SS, 13 * SS, 6.5 * SS, 9 * SS), int(1.7 * SS),
                         border_radius=SS)
    elif name == "tap":
        _line(s, c, (9.5, 4), (9.5, 14), 3.4)
        _line(s, c, (13, 12), (13, 15), 3.2)
        _line(s, c, (16.5, 13), (16.5, 15.5), 3.2)
        pygame.draw.polygon(s, c, _s((8, 12), (18, 14), (16.5, 21), (10, 21), (5, 15)))
        pygame.draw.arc(s, c, (4.5 * SS, 1 * SS, 10 * SS, 10 * SS), math.radians(15),
                        math.radians(165), int(1.2 * SS))
    elif name == "mist":
        pygame.draw.rect(s, c, (11 * SS, 11 * SS, 9 * SS, 11 * SS), border_radius=3 * SS)
        pygame.draw.rect(s, c, (13 * SS, 7 * SS, 5 * SS, 4 * SS))
        pygame.draw.polygon(s, c, _s((10, 4), (19, 4), (19, 7.5), (10, 7)))
        _line(s, c, (14, 8), (11.5, 12), 1.5)
        for x, y in ((6.5, 4), (3, 3), (4, 7.5), (6, 10), (2.5, 11)):
            pygame.draw.circle(s, c, _s((x, y))[0], 1.0 * SS)
    elif name == "water_change":
        pygame.draw.polygon(s, c, _s((12, 6), (15.6, 12), (8.4, 12)))
        pygame.draw.circle(s, c, _s((12, 13.6))[0], 3.9 * SS)
        box = (2 * SS, 2 * SS, 20 * SS, 20 * SS)
        for start in (20, 200):
            pygame.draw.arc(s, c, box, math.radians(start), math.radians(start + 130),
                            int(1.7 * SS))
            end = math.radians(start)  # arrow head at the clockwise end
            tip = pygame.Vector2(12 + 9.2 * math.cos(end), 12 - 9.2 * math.sin(end))
            fwd = pygame.Vector2(math.sin(end), math.cos(end))
            side = pygame.Vector2(-fwd.y, fwd.x)
            pygame.draw.polygon(s, c, _s(tip + fwd * 3.2, tip + side * 2.4, tip - side * 2.4))
    elif name.startswith("lamp"):
        on = name == "lamp_on"
        bulb = _s((12, 9.5))[0]
        if on:
            pygame.draw.circle(s, c, bulb, 6.2 * SS)
            for ang in range(-150, 31, 45):  # rays above and to the sides
                a = math.radians(ang)
                _line(s, c, (12 + 8.6 * math.cos(a), 9.5 + 8.6 * math.sin(a)),
                      (12 + 10.8 * math.cos(a), 9.5 + 10.8 * math.sin(a)), 1.5)
        else:
            pygame.draw.circle(s, c, bulb, 6.8 * SS, int(1.7 * SS))
        if name == "lamp_auto":  # an "A" inside the bulb
            _line(s, c, (9.3, 12.6), (12, 6.3), 1.6)
            _line(s, c, (12, 6.3), (14.7, 12.6), 1.6)
            _line(s, c, (10.4, 10.6), (13.6, 10.6), 1.4)
        pygame.draw.rect(s, c, (9 * SS, 17 * SS, 6 * SS, 2.2 * SS), border_radius=SS)
        pygame.draw.rect(s, c, (10 * SS, 20 * SS, 4 * SS, 2 * SS), border_radius=SS)
    elif name == "freeze":
        for k in range(3):
            a = math.radians(90 + 60 * k)
            dx, dy = math.cos(a), math.sin(a)
            _line(s, c, (12 - 9.5 * dx, 12 - 9.5 * dy), (12 + 9.5 * dx, 12 + 9.5 * dy), 1.9)
            for sign in (1, -1):  # little branches near both tips
                bx, by = 12 + sign * 6.0 * dx, 12 + sign * 6.0 * dy
                for turn in (60, -60):
                    b = a + math.radians(turn) + (math.pi if sign < 0 else 0)
                    _line(s, c, (bx, by), (bx + 3.0 * math.cos(b), by + 3.0 * math.sin(b)), 1.5)
    elif name == "rest":  # crescent moon: the screen saver
        pygame.draw.circle(s, c, _s((12, 12))[0], 9 * SS)
        pygame.draw.circle(s, (0, 0, 0, 0), _s((17, 8.5))[0], 7.6 * SS)
    elif name == "heater":  # thermometer with a wavy heat line
        pygame.draw.circle(s, c, _s((9, 17.5))[0], 4.6 * SS)
        pygame.draw.rect(s, c, (7 * SS, 3 * SS, 4 * SS, 12 * SS), border_radius=2 * SS)
        pygame.draw.rect(s, (0, 0, 0, 0), (8.3 * SS, 4.5 * SS, 1.4 * SS, 9 * SS), border_radius=SS)
        pygame.draw.circle(s, c, _s((9, 17.5))[0], 2.8 * SS)
        _line(s, c, (9, 8), (9, 17), 1.6)
        for k in range(3):  # tick marks / heat waves on the right
            y = 5 + k * 4
            _line(s, c, (14.5, y), (20, y), 1.7)
    elif name == "shop":  # shopping bag: tapered body, two-sided handle
        pygame.draw.polygon(s, c, _s((4.5, 8.5), (19.5, 8.5), (21, 22), (3, 22)), int(1.8 * SS))
        pygame.draw.arc(s, c, (7.5 * SS, 2.5 * SS, 9 * SS, 10 * SS), math.radians(0),
                        math.radians(180), int(1.8 * SS))
        _line(s, c, (9, 12.5), (9, 14.5), 1.6)
        _line(s, c, (15, 12.5), (15, 14.5), 1.6)
    elif name == "edit":  # a stone with a four-way move arrow
        pygame.draw.polygon(s, c, _s((3, 20), (5, 14.5), (10.5, 12.5), (16, 14.5), (18, 20)),
                            int(1.7 * SS))
        _line(s, c, (12, 1.5), (12, 8.5), 1.6)
        _line(s, c, (8.8, 4.7), (12, 1.5), 1.6)
        _line(s, c, (15.2, 4.7), (12, 1.5), 1.6)
        _line(s, c, (17.5, 8), (22.5, 8), 1.6)
        _line(s, c, (20, 5.8), (22.5, 8), 1.6)
        _line(s, c, (20, 10.2), (22.5, 8), 1.6)
        _line(s, c, (1.5, 8), (6.5, 8), 1.6)
        _line(s, c, (4, 5.8), (1.5, 8), 1.6)
        _line(s, c, (4, 10.2), (1.5, 8), 1.6)
    elif name == "prune":  # scissors: two tapered blades crossing at a screw, two finger rings
        pygame.draw.polygon(s, c, _s((12.4, 12.4), (3.2, 1.8), (2.6, 3.2), (10.2, 13.2)))
        pygame.draw.polygon(s, c, _s((11.6, 12.4), (20.8, 1.8), (21.4, 3.2), (13.8, 13.2)))
        _line(s, c, (11.2, 12.8), (7.0, 18.2), 1.6)
        _line(s, c, (12.8, 12.8), (17.0, 18.2), 1.6)
        pygame.draw.ellipse(s, c, (2.6 * SS, 16.4 * SS, 7.2 * SS, 6.0 * SS), int(1.6 * SS))
        pygame.draw.ellipse(s, c, (14.2 * SS, 16.4 * SS, 7.2 * SS, 6.0 * SS), int(1.6 * SS))
        pygame.draw.circle(s, (0, 0, 0, 0), _s((12, 12.6))[0], 1.1 * SS)
    elif name == "photo":  # camera body, lens, viewfinder bump
        pygame.draw.rect(s, c, (2.5 * SS, 7 * SS, 19 * SS, 13 * SS), int(1.7 * SS), border_radius=3 * SS)
        pygame.draw.polygon(s, c, _s((8, 7), (9.5, 4), (14.5, 4), (16, 7)), int(1.6 * SS))
        pygame.draw.circle(s, c, _s((12, 13.5))[0], 3.8 * SS, int(1.7 * SS))
    elif name == "stream":  # broadcast: a dot radiating waves on both sides (not a camera)
        pygame.draw.circle(s, c, _s((12, 12))[0], 3.2 * SS)
        for r in (6.6, 10.4):
            for a0 in (-40, 140):
                pygame.draw.arc(s, c, ((12 - r) * SS, (12 - r) * SS, 2 * r * SS, 2 * r * SS),
                                math.radians(a0), math.radians(a0 + 80), int(1.7 * SS))
    elif name == "tank_swap":  # a tank outline with two opposing arrows
        pygame.draw.rect(s, c, (2.5 * SS, 3 * SS, 19 * SS, 18 * SS), int(1.7 * SS), border_radius=3 * SS)
        for y, d in ((9, 1), (15, -1)):          # top arrow points right, bottom arrow points left
            x0, x1 = (6.5, 17.5) if d == 1 else (17.5, 6.5)
            _line(s, c, (x0, y), (x1, y), 1.9)
            pygame.draw.polygon(s, c, _s((x1, y), (x1 - 3.6 * d, y - 3.0), (x1 - 3.6 * d, y + 3.0)))
    elif name in ("expand", "collapse"):
        for sx in (1, -1):
            for sy in (1, -1):
                cx, cy = (12 - 9 * sx, 12 - 9 * sy)       # outer corner of the bracket
                ix, iy = (12 - 3 * sx, 12 - 3 * sy)       # inner corner (collapse)
                if name == "expand":
                    a, b, c2 = (cx + 6 * sx, cy), (cx, cy), (cx, cy + 6 * sy)
                else:
                    a, b, c2 = (ix - 6 * sx, iy), (ix, iy), (ix, iy - 6 * sy)
                _line(s, c, a, b, 2.2)
                _line(s, c, b, c2, 2.2)
    return _down(s)


# ---------------------------------------------------------------------- cursors
def food_can() -> Sprite:
    """Small tilted can of flakes held just above the pinch point."""
    can = _canvas(30, 36)
    pygame.draw.rect(can, (126, 104, 80), (5 * SS, 7 * SS, 20 * SS, 27 * SS), border_radius=4 * SS)
    pygame.draw.rect(can, (196, 184, 150), (5 * SS, 14 * SS, 20 * SS, 13 * SS))
    pygame.draw.ellipse(can, (112, 134, 116), (9 * SS, 17 * SS, 12 * SS, 7 * SS))
    pygame.draw.rect(can, (164, 140, 110), (8 * SS, 8 * SS, 3 * SS, 25 * SS), border_radius=SS)
    pygame.draw.ellipse(can, (78, 66, 54), (6 * SS, 3 * SS, 18 * SS, 8 * SS))
    pygame.draw.ellipse(can, (152, 116, 76), (8 * SS, 4.5 * SS, 14 * SS, 4.5 * SS))
    tilted = _down(pygame.transform.rotozoom(can, 122, 1.0))  # mouth points down-left
    out = pygame.Surface((64, 60), pygame.SRCALPHA)
    out.blit(tilted, tilted.get_rect(center=(38, 20)))
    rng = random.Random(3)
    for x, y in ((20, 34), (14, 38), (10, 44), (15, 46), (8, 50)):
        col = rng.choice([(190, 120, 70), (170, 150, 80), (150, 90, 66)])
        pygame.draw.polygon(out, col, [(x, y - 2), (x + 3, y), (x, y + 2), (x - 2, y)])
    return _with_shadow(out, (11, 45))


def scraper() -> Sprite:
    """Magnetic algae scraper seen through the glass."""
    s = _canvas(64, 44)
    pygame.draw.rect(s, (48, 56, 60, 235), (2 * SS, 4 * SS, 60 * SS, 36 * SS), border_radius=11 * SS)
    pygame.draw.rect(s, (72, 82, 88, 235), (6 * SS, 7 * SS, 52 * SS, 14 * SS), border_radius=7 * SS)
    pygame.draw.rect(s, (104, 118, 124, 255), (2 * SS, 4 * SS, 60 * SS, 36 * SS), int(1.5 * SS),
                     border_radius=11 * SS)
    pygame.draw.rect(s, (92, 118, 110, 235), (6 * SS, 33 * SS, 52 * SS, 5 * SS), border_radius=2 * SS)
    pygame.draw.circle(s, (132, 146, 150), (32 * SS, 22 * SS), 7 * SS)
    pygame.draw.circle(s, (86, 98, 104), (32 * SS, 22 * SS), 4 * SS)
    return _with_shadow(_down(s), (32, 22))


def finger() -> Sprite:
    """Pointing hand; the index fingertip is the hotspot."""
    s = _canvas(40, 52)
    skin, shade = (206, 168, 142), (166, 128, 108)

    def hand(color, grow: float) -> None:
        _line(s, color, (10, 7), (15, 30), 9 + grow)
        _line(s, color, (21, 25), (23, 32), 8 + grow)
        _line(s, color, (27, 28), (28, 35), 7.5 + grow)
        _line(s, color, (32, 32), (31, 37), 6.5 + grow)
        _line(s, color, (8, 30), (15, 39), 7 + grow)  # thumb
        _line(s, color, (19, 36), (23, 41), 16 + grow)

    hand(shade, 1.8)
    hand(skin, 0.0)
    for a, b in (((18, 27), (20, 34)), ((24.5, 30), (25.5, 36))):
        _line(s, shade, a, b, 0.8)
    pygame.draw.ellipse(s, (224, 196, 176), (7 * SS, 4 * SS, 5 * SS, 7 * SS))
    return _with_shadow(_down(s), (9, 4))


def spray_bottle() -> Sprite:
    """Spray bottle; the nozzle (hotspot) points left."""
    s = _canvas(46, 62)
    pygame.draw.rect(s, (150, 184, 190, 120), (15 * SS, 24 * SS, 24 * SS, 36 * SS), border_radius=8 * SS)
    pygame.draw.rect(s, (112, 162, 174, 150), (17 * SS, 40 * SS, 20 * SS, 18 * SS), border_radius=6 * SS)
    pygame.draw.rect(s, (196, 222, 226, 210), (15 * SS, 24 * SS, 24 * SS, 36 * SS), int(1.4 * SS),
                     border_radius=8 * SS)
    _line(s, (222, 240, 242, 150), (20, 29), (20, 53), 2.2)
    pygame.draw.rect(s, (86, 100, 108), (21 * SS, 16 * SS, 12 * SS, 9 * SS), border_radius=2 * SS)
    pygame.draw.polygon(s, (112, 128, 136),
                        _s((4, 7), (12, 5), (33, 5), (36, 10), (34, 17), (20, 17), (13, 14), (4, 12)))
    pygame.draw.rect(s, (70, 82, 90), (2 * SS, 7 * SS, 4 * SS, 5.5 * SS), border_radius=SS)
    for a, b in (((22, 17), (17, 24)), ((17, 24), (17, 31))):
        _line(s, (96, 110, 118), a, b, 2.6)
    return _with_shadow(_down(s), (2, 9))


# Scissors geometry in a local frame: x runs from the pivot towards the blade tips, y is sideways.
_BLADE = 36.0                 # pivot -> tip
_CUT_AT = 0.74                # the hotspot sits at this fraction of the blade (where the cut happens)
_AXIS = math.radians(-135.0)  # screen direction of the tips (up and to the left)
_PIVOT = (46.0, 46.0)
_FRAME_ANGLES = (30, 25, 20, 15, 10, 6, 2, -2)    # total opening, degrees; first = idle
CUT_SECONDS = 0.26


def _blade_poly(s: int, inset: float = 0.0, taper: float = 1.0):
    """Outline of the blade of half `s` (+1 / -1): straight cutting edge, curved back, pointed tip."""
    pts = []
    n = 10
    for i in range(n + 1):                     # back edge, pivot -> tip
        x = 1.5 + (_BLADE - 1.5) * i / n
        t = i / n
        w = (7.4 * (1.0 - t ** 1.7) ** 0.9 + 0.2) * taper - inset
        pts.append((x, s * max(w, 0.05) - s * 0.5))
    pts.append((_BLADE + 1.2, -s * 0.5))        # tip, slightly beyond the edge
    pts.append((1.5, -s * 0.5))                 # edge back to the pivot
    return pts


def _ring_pts(cx: float, cy: float, rx: float, ry: float, tilt: float, a0=0.0, a1=360.0, n=36):
    c, sn = math.cos(tilt), math.sin(tilt)
    out = []
    for i in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append((cx + x * c - y * sn, cy + x * sn + y * c))
    return out


def _scissor_canvas(opening: float) -> pygame.Surface:
    """One frame of the aquascaping scissors, `opening` degrees between the blades."""
    big = _canvas(76, 76)
    ux, uy = math.cos(_AXIS), math.sin(_AXIS)           # tips direction on screen
    vx, vy = -uy, ux                                    # sideways
    px, py = _PIVOT

    def place(half: int, pts):
        """Local points -> canvas, rotating the whole half by half * opening / 2 about the pivot."""
        r = math.radians(half * opening / 2.0)
        c, sn = math.cos(r), math.sin(r)
        out = []
        for x, y in pts:
            rx, ry = x * c - y * sn, x * sn + y * c
            out.append(((px + ux * rx + vx * ry) * SS, (py + uy * rx + vy * ry) * SS))
        return out

    steel_dark, steel, steel_hi = (88, 102, 110), (196, 210, 216), (246, 252, 252)
    grip, grip_dark, grip_hi = (214, 104, 78), (132, 56, 44), (246, 168, 140)
    for half in (-1, 1):                                  # half -1 below, half +1 on top
        s = half
        # shank + finger ring, on the side opposite to the blade
        shank = [(2.0, -s * 1.4), (-9.0, -s * 3.6), (-16.5, -s * 6.6)]
        ring_c = (-21.5, -s * 8.2)
        tilt = math.radians(-s * 38.0)
        pygame.draw.lines(big, grip_dark, False, place(half, shank), int(5.4 * SS))
        pygame.draw.lines(big, grip, False, place(half, shank), int(3.6 * SS))
        outer = place(half, _ring_pts(*ring_c, 7.4, 5.4, tilt))
        inner = place(half, _ring_pts(*ring_c, 4.4, 2.7, tilt))
        pygame.draw.polygon(big, grip_dark, outer)
        pygame.draw.polygon(big, grip, place(half, _ring_pts(*ring_c, 6.7, 4.7, tilt)))
        pygame.draw.polygon(big, (0, 0, 0, 0), inner)
        pygame.draw.polygon(big, grip_dark, inner, max(1, int(0.7 * SS)))
        pygame.draw.lines(big, grip_hi, False,
                          place(half, _ring_pts(*ring_c, 5.9, 3.9, tilt, 200, 290, 10)), int(1.2 * SS))
        # blade: dark outline, steel body, light bevel along the back, bright cutting edge
        pygame.draw.polygon(big, steel_dark, place(half, _blade_poly(s)))
        pygame.draw.polygon(big, steel, place(half, _blade_poly(s, 0.8, 0.94)))
        bevel = [(4.0, s * 3.9), (_BLADE * 0.55, s * 2.3), (_BLADE - 5.0, s * 0.8)]
        pygame.draw.lines(big, steel_hi, False, place(half, bevel), max(1, int(1.1 * SS)))
        pygame.draw.lines(big, (150, 166, 172), False,
                          place(half, [(5.0, s * 1.6), (_BLADE - 4.0, s * 0.2)]), max(1, int(0.8 * SS)))
        pygame.draw.lines(big, (255, 255, 255), False,
                          place(half, [(3.0, -s * 0.5), (_BLADE + 0.6, -s * 0.5)]), max(1, int(0.7 * SS)))
    # pivot screw
    pygame.draw.circle(big, steel_dark, (px * SS, py * SS), 3.1 * SS)
    pygame.draw.circle(big, (172, 186, 192), (px * SS, py * SS), 2.3 * SS)
    pygame.draw.circle(big, steel_hi, ((px - 0.6) * SS, (py - 0.6) * SS), 1.0 * SS)
    ang = math.radians(-35.0)
    pygame.draw.line(big, steel_dark, ((px - 1.7 * math.cos(ang)) * SS, (py - 1.7 * math.sin(ang)) * SS),
                     ((px + 1.7 * math.cos(ang)) * SS, (py + 1.7 * math.sin(ang)) * SS), max(1, int(0.6 * SS)))
    return _down(big)


def scissor_frames() -> list[Sprite]:
    """Aquascaping scissors, pre-rendered from wide open (idle, first) to closed (last).

    The hotspot is where the blades cross while they cut."""
    hot = (_PIVOT[0] + math.cos(_AXIS) * _BLADE * _CUT_AT, _PIVOT[1] + math.sin(_AXIS) * _BLADE * _CUT_AT)
    return [_with_shadow(_scissor_canvas(a), (round(hot[0]), round(hot[1]))) for a in _FRAME_ANGLES]


def scissor_frame_at(age: float, frames: int) -> int:
    """Frame index `age` seconds after a click: close fast, hold a moment, open again."""
    if age < 0.0 or age >= CUT_SECONDS:
        return 0
    last = frames - 1
    close, hold = 0.085, 0.03
    if age < close:
        t = age / close
        k = t * t * (3 - 2 * t)                    # ease in and out
    elif age < close + hold:
        k = 1.0
    else:
        t = (age - close - hold) / (CUT_SECONDS - close - hold)
        k = (1.0 - t) ** 2                          # opens quickly, then settles
    return min(last, int(k * last + 0.5))


def scissors() -> Sprite:
    """Idle frame of the scissors (kept for callers that want a single sprite)."""
    return scissor_frames()[0]


def intake() -> Sprite:
    """Rigid clear siphon cylinder; the mouth (hotspot) is at the bottom."""
    s = _canvas(22, 50)
    pygame.draw.rect(s, (170, 204, 208, 80), (3 * SS, 2 * SS, 16 * SS, 46 * SS), border_radius=4 * SS)
    pygame.draw.rect(s, (206, 230, 234, 175), (3 * SS, 2 * SS, 16 * SS, 46 * SS), int(1.3 * SS),
                     border_radius=4 * SS)
    _line(s, (236, 248, 250, 130), (6.5, 8), (6.5, 40), 2.0)
    pygame.draw.rect(s, (96, 116, 122, 230), (6 * SS, 0, 10 * SS, 6 * SS), border_radius=2 * SS)
    pygame.draw.ellipse(s, (60, 76, 82, 200), (3 * SS, 43 * SS, 16 * SS, 7 * SS))
    pygame.draw.ellipse(s, (200, 224, 228, 210), (3 * SS, 43 * SS, 16 * SS, 7 * SS), int(1.2 * SS))
    return Sprite(_down(s), (11, 47))


class Tube:
    """Long translucent hose, pre-rendered once; its top runs off the screen."""

    LENGTH = 780
    BEND = 110

    def __init__(self) -> None:
        w = self.BEND + 24
        s = _canvas(w, self.LENGTH + 12, 2)
        left, mid, right = [], [], []
        for h in range(0, self.LENGTH + 1, 6):
            x = (12 + self.bend_x(h)) * 2
            y = (self.LENGTH + 6 - h) * 2
            left.append((x - 11, y))
            mid.append((x - 5, y))
            right.append((x + 11, y))
        pygame.draw.polygon(s, (158, 196, 200, 58), left + right[::-1])
        pygame.draw.lines(s, (188, 216, 222, 140), False, left, 3)
        pygame.draw.lines(s, (188, 216, 222, 140), False, right, 3)
        pygame.draw.lines(s, (232, 246, 248, 100), False, mid, 4)
        normal = _down(s, 2)
        hot = (12, self.LENGTH + 6)
        self.sprites = {1: Sprite(normal, hot),
                        -1: Sprite(pygame.transform.flip(normal, True, False).convert_alpha(),
                                   (w - 1 - hot[0], hot[1]))}
        bubble = _canvas(6, 6)
        pygame.draw.circle(bubble, (214, 236, 240, 110), (3 * SS, 3 * SS), 2.6 * SS)
        pygame.draw.circle(bubble, (244, 252, 255, 170), (2.4 * SS, 2.4 * SS), 1.0 * SS)
        self.bubble = Sprite(_down(bubble), (3, 3))

    def bend_x(self, h: float) -> float:
        """Sideways offset of the hose h px above its lower end."""
        return self.BEND * (1.0 - math.exp(-h / 240.0)) ** 1.4

    def draw(self, screen: pygame.Surface, end, side: int, flow_t: float | None) -> None:
        """Draw the hose ending at `end`; side is +1 to lean right, -1 left."""
        self.sprites[side].blit(screen, end)
        if flow_t is None:
            return
        for i in range(10):
            h = (flow_t * 260.0 + i * 47.0) % 470.0
            if end[1] - h > -6:
                self.bubble.blit(screen, (end[0] + side * self.bend_x(h) + math.sin(i * 2.1) * 2,
                                          end[1] - h))


# ---------------------------------------------------------------------- effects
def ring_frames(peak_alpha: int, max_r: int, count: int = 18) -> list[Sprite]:
    """Expanding ripple on the glass after a tap."""
    frames = []
    size = max_r * 2 + 8
    for i in range(count):
        t = i / count
        s = _canvas(size, size, 2)
        r = 5 + (max_r - 5) * (1 - (1 - t) ** 2)
        alpha = int(peak_alpha * (1 - t) ** 1.3)
        pygame.draw.circle(s, (220, 238, 242, alpha), (size, size), r * 2, 4)
        if r > 14:
            pygame.draw.circle(s, (220, 238, 242, alpha // 2), (size, size), (r - 9) * 2, 2)
        frames.append(Sprite(_down(s, 2), (size // 2, size // 2)))
    return frames


def spray_frames(seed: int, count: int = 14) -> list[Sprite]:
    """Short cone of droplets leaving the nozzle towards the lower left."""
    rng = random.Random(seed)
    drops = [(math.radians(rng.gauss(163, 9)), rng.uniform(0.35, 1.0), rng.uniform(0.7, 1.7),
              rng.uniform(0.0, 0.25)) for _ in range(90)]
    w, h = 110, 90
    apex = (w - 4, 22)
    frames = []
    for i in range(count):
        t = (i + 1) / count
        s = _canvas(w, h, 2)
        for ang, speed, size, delay in drops:
            age = (t - delay) / (1 - delay)
            if age <= 0:
                continue
            dist = 100 * speed * (1 - (1 - age) ** 2)
            x = apex[0] + math.cos(ang) * dist
            y = apex[1] + math.sin(ang) * dist + 14 * age * age  # screen y grows down
            alpha = int(190 * (1 - age) ** 0.8)
            pygame.draw.circle(s, (226, 240, 244, alpha), (x * 2, y * 2), size * 2 * (1 - 0.3 * age))
        frames.append(Sprite(_down(s, 2), apex))
    return frames


def coin(size: int = 14) -> pygame.Surface:
    """Small gold coin used by the HUD and the shop."""
    big = _canvas(size, size)
    r = size * SS / 2
    pygame.draw.circle(big, (150, 108, 34), (r, r), r)
    pygame.draw.circle(big, (236, 190, 74), (r, r), r * 0.84)
    pygame.draw.circle(big, (252, 226, 130), (r - r * 0.12, r - r * 0.12), r * 0.5)
    pygame.draw.circle(big, (196, 146, 50), (r, r), r * 0.84, max(1, int(r * 0.12)))
    return _down(big)
