"""Procedural reef colonies and emersed mangrove foliage."""
from __future__ import annotations

import math
import random

import numpy as np
import pygame

from .plants_draw import Canvas, jitter, leaf, mix, shade

RGB = tuple[int, int, int]
Point = tuple[float, float]
PAD = 6                                # transparent margin; the contact shadow lives in it
PEACH = (178, 121, 111)
LAVENDER = (139, 120, 167)
OLIVE = (133, 150, 91)
ROSE = (161, 95, 128)
# Brighter muted tones for the small rock colonies.
ACCENTS = ((214, 150, 120), (150, 120, 170), (120, 128, 76), (190, 90, 110), (102, 151, 132))
PALE = (226, 211, 205)
GREEN = (88, 126, 70)
GREEN_LIGHT = (120, 150, 92)


def _smooth(points: list[Point]) -> list[Point]:
    """One Chaikin pass: removes the visible joints between segments."""
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        out.append((0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]))
        out.append((0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1]))
    out.append(points[-1])
    return out


def _tube(cv: Canvas, points: list[Point], width: float, color: RGB, edge: float = 0.58) -> None:
    """Round coral skeletons catch light along their upper sides."""
    points = _smooth(_smooth(points)) if len(points) > 4 else points
    cv.stroke(points, shade(color, edge), width, width * 0.45)
    cv.stroke([(x - width * 0.12, y - 0.6) for x, y in points],
              color, width * 0.70, width * 0.29)
    cv.stroke([(x - width * 0.22, y - 1.0) for x, y in points],
              mix(color, (223, 216, 205), 0.33), width * 0.22, 0.65)


def _branch(cv: Canvas, rng: random.Random, x: float, y: float,
            length: float, angle: float, width: float, color: RGB,
            depth: int, tips: list[Point] | None = None, tip_col: RGB | None = None,
            root: bool = True) -> None:
    bend = rng.uniform(-0.25, 0.25)
    points = [(x + math.cos(angle + bend * t) * length * t,
               y + math.sin(angle + bend * t) * length * t)
              for t in (i / 8 for i in range(9))]
    _tube(cv, points, width, color, 0.58 if root else 0.86)
    for a, b in zip(points, points[1:]):
        for _ in range(max(1, int(length / 30))):
            t = rng.random()
            px = a[0] + (b[0] - a[0]) * t
            py = a[1] + (b[1] - a[1]) * t
            px += rng.uniform(-width * 0.27, width * 0.27)
            cv.dot(px, py, 0.65, shade(color, rng.uniform(0.58, 0.88)))
            cv.dot(px - 0.4, py - 0.7, 0.4, mix(color, (221, 212, 203), 0.35))
    if depth:
        for side in (-1, 1):
            bx, by = points[6 if side == -1 else 8]
            a = angle + side * rng.uniform(0.33, 0.68)
            a = min(-0.25, max(-2.9, a))
            _branch(cv, rng, bx, by, length * rng.uniform(0.52, 0.69),
                    a, max(2.2, width * 0.7), jitter(color, rng, 0.07), depth - 1, tips, tip_col, False)
    else:
        tx, ty = points[-1]
        if tips is not None:
            tips.append((tx, ty))
        cv.dot(tx, ty, max(1.1, width * 0.35), tip_col or mix(color, (226, 211, 218), 0.65))


def branching(cv: Canvas, rng: random.Random, width: float, height: float) -> None:
    """Dense Acropora branches, shaded bases, and pale growing tips."""
    for i in range(11):
        f = i / 10
        x = width * (0.28 + f * 0.43)
        y = height - rng.uniform(0, height * 0.06)
        length = height * rng.uniform(0.30, 0.43)
        angle = -math.pi / 2 + (f - 0.5) * 1.12
        color = mix(LAVENDER, PEACH, 0.35 + f * 0.4)
        if i < 4:
            color = mix(shade(color, 0.79), (60, 94, 124), 0.14)
        _branch(cv, rng, x, y, length, angle, width * rng.uniform(0.075, 0.115),
                jitter(color, rng, 0.12), 3)


def _crust(cv: Canvas, rng: random.Random, cx: float, base: float, w: float, h: float,
           color: RGB, polyps: bool = True) -> None:
    """Irregular encrusting blob with wavy lobes, lit rim and polyp pits (no flat base)."""
    ph = [rng.uniform(0, math.tau) for _ in range(4)]
    cy = base - h * 0.5
    pts = []
    for i in range(48):
        a = i * math.tau / 48
        r = 1 + 0.17 * (math.sin(a * 3 + ph[0]) * 0.45 + math.sin(a * 5 + ph[1]) * 0.3
                        + math.sin(a * 9 + ph[2]) * 0.25) + 0.05 * math.sin(a * 15 + ph[3])
        pts.append((cx + math.cos(a) * w / 2 * r, cy + math.sin(a) * h / 2 * r * 1.05))
    cv.poly([(x + 0.5, y + 1.0) for x, y in pts], shade(color, 0.50))
    cv.poly(pts, shade(color, 0.80))
    cv.poly([(cx + (x - cx) * 0.82, cy + (y - cy) * 0.78 - 0.7) for x, y in pts],
            mix(color, (232, 215, 200), 0.10))
    cv.line([p for p in pts if p[1] < cy + h * 0.1], mix(color, (236, 220, 210), 0.40), 1.0)
    if polyps:
        for _ in range(max(4, int(w * h / 9))):
            a, r = rng.uniform(0, math.tau), math.sqrt(rng.random()) * 0.82
            px, py = cx + math.cos(a) * w / 2 * r, cy + math.sin(a) * h * 0.46 * r
            cv.dot(px, py, rng.uniform(0.5, 0.85), shade(color, rng.uniform(0.55, 0.78)))
            cv.dot(px - 0.3, py - 0.6, 0.38, mix(color, PALE, 0.48))


def _tilted_disc(cv: Canvas, rng: random.Random, cx: float, cy: float, rx: float,
                 ry: float, tilt: float, rim: RGB, center: RGB) -> None:
    """Thin rippled plate: pale rim, darker centre, a visible lower edge."""
    ph = rng.uniform(0, math.tau)
    ct, st = math.cos(tilt), math.sin(tilt)

    def ring(f: float) -> list[Point]:
        out = []
        for i in range(97):
            a = i * math.tau / 96
            r = (1 + 0.055 * math.sin(a * 9 + ph) + 0.035 * math.sin(a * 17 - ph * 1.3)) * f
            ex, ey = math.cos(a) * rx * r, math.sin(a) * ry * r * (1 + 0.18 * math.sin(a * 5 + ph))
            out.append((cx + ex * ct - ey * st, cy + ex * st + ey * ct))
        return out

    outer = ring(1.0)
    thick = max(3, int(ry * 0.34))
    for k in range(thick, 0, -1):
        cv.poly([(x, y + k) for x, y in outer], shade(mix(rim, center, 0.5), 0.40 + 0.22 * (1 - k / thick)))
    steps = 10
    for s in range(steps):
        f = 1.0 - s * 0.092
        cv.poly(ring(f), mix(rim, center, (s / (steps - 1)) ** 0.85))
    for i in range(44):
        a = i * math.tau / 44 + rng.uniform(-0.03, 0.03)
        pts = []
        for f in (0.14, 0.45, 0.78, 0.97):
            ex, ey = math.cos(a) * rx * f, math.sin(a) * ry * f
            pts.append((cx + ex * ct - ey * st, cy + ex * st + ey * ct))
        cv.line(pts, shade(mix(rim, center, 0.55), 0.82), 0.7)
    cv.line([p for p in outer if p[1] < cy + ry * 0.25], mix(rim, (245, 232, 228), 0.55), 1.4)
    cv.dot(cx, cy, max(1.5, ry * 0.14), shade(center, 0.62))


def plates(cv: Canvas, rng: random.Random, width: float, height: float) -> None:
    """Plate coral: two or three wide, thin, tilted and rippled discs."""
    rim, center = (230, 200, 200), (176, 120, 130)
    foot = (width * 0.5, height)
    _tube(cv, [foot, (foot[0] + 4, height * 0.78), (foot[0] + 2, height * 0.58)],
          width * 0.04, shade(center, 0.6))
    _tilted_disc(cv, rng, width * 0.30, height * 0.72, width * 0.24, width * 0.055, -0.10,
                 mix(rim, (210, 190, 185), 0.3), shade(center, 0.9))
    _tilted_disc(cv, rng, width * 0.50, height * 0.44, width * 0.47, width * 0.10, 0.12,
                 rim, jitter(center, rng, 0.04))
    _tilted_disc(cv, rng, width * 0.74, height * 0.78, width * 0.20, width * 0.045, 0.16,
                 mix(rim, (200, 180, 190), 0.3), shade(center, 0.85))


def _polyp(cv: Canvas, rng: random.Random, x: float, y: float,
           radius: float, color: RGB, tentacles: int = 8) -> None:
    for j in range(tentacles):
        angle = j * math.tau / tentacles
        reach = radius * rng.uniform(0.83, 1.22)
        tx, ty = x + math.cos(angle) * reach, y + math.sin(angle) * reach * 0.58
        cv.stroke([(x, y + 1), ((x + tx) / 2, (y + ty) / 2 - radius * 0.22), (tx, ty)],
                  shade(color, 0.72), 1.3 if radius < 4 else 1.6, 0.9)
        cv.dot(tx - 0.3, ty - 0.5, 0.8 if radius < 4 else 1.0, mix(color, (224, 218, 193), 0.5))
    cv.dot(x, y, radius * 0.23, shade(color, 0.67))
    cv.dot(x - 0.5, y - 0.7, radius * 0.13, mix(color, (228, 210, 177), 0.5))


def soft(cv: Canvas, rng: random.Random, width: float, height: float) -> None:
    """Leather coral tree: stalks of unequal height with caps of 14-34 px."""
    count = 7
    for i in range(count):
        x = width * (0.14 + 0.72 * (i + rng.uniform(-0.2, 0.2)) / (count - 1))
        r = rng.choice((9, 10, 12, 15, 18, 22))
        top = height * (0.12 + 0.50 * abs(i - 3) / 3) + rng.uniform(-0.06, 0.12) * height
        bx = width * 0.5 + (x - width * 0.5) * 0.4
        col = jitter(mix(PEACH, OLIVE, i / 9), rng, 0.10)
        _tube(cv, [(bx, height), (x - 3, (height + top) * 0.5), (x, top + r * 0.3)],
              width * 0.075 + r * 0.16, shade(col, 0.8))
        cap = [(x + math.cos(j * math.tau / 24) * r, top + math.sin(j * math.tau / 24) * r * 0.5)
               for j in range(24)]
        cv.poly([(px, py + 2) for px, py in cap], shade(col, 0.62))
        cv.poly(cap, shade(col, 0.92))
        for j in range(int(r * 2.2)):
            a = rng.uniform(0, math.tau)
            d = (1.0 if j % 2 else math.sqrt(rng.random())) * r * 0.9
            _polyp(cv, rng, x + math.cos(a) * d, top + math.sin(a) * d * 0.5,
                   max(2.2, r * 0.24), jitter(col, rng, 0.12), 8)
        cv.line([(px, py - 0.4) for px, py in cap[16:] + cap[:2]],
                mix(col, (232, 224, 200), 0.55), 1.1)


def _disc(cv: Canvas, rng: random.Random, x: float, y: float,
          r: float, color: RGB, squash: float = 0.68) -> None:
    rim = []
    for i in range(49):
        a = i * math.tau / 48
        size = r * (1.0 + 0.055 * math.sin(a * 11))
        rim.append((x + math.cos(a) * size, y + math.sin(a) * size * squash))
    cv.poly([(px, py + 3) for px, py in rim], shade(color, 0.5))
    cv.poly(rim, color)
    count = max(12, int(r * 1.8))
    for i in range(count):
        a = i * math.tau / count
        pts = [(x + math.cos(a) * r * t,
                y + math.sin(a) * r * t * squash - math.sin(t * math.pi) * 2)
               for t in (0.16, 0.4, 0.65, 0.94)]
        cv.line(pts, shade(color, 0.72 if i % 2 else 1.15), 1.0)
    for _ in range(int(r * 1.5)):
        a, t = rng.uniform(0, math.tau), rng.uniform(0.3, 0.85)
        cv.dot(x + math.cos(a) * r * t, y + math.sin(a) * r * t * squash,
               rng.uniform(0.6, 1.0), mix(color, (194, 196, 145), 0.4))
    cv.line(rim, shade(color, 1.22), 1.0)
    cv.dot(x, y, r * 0.17, shade(color, 0.45))


def garden(cv: Canvas, rng: random.Random, width: float, height: float) -> None:
    """Mushroom corals and zoanthids pile into a low mound."""
    _crust(cv, rng, width * 0.5, height, width * 0.9, height * 0.28, (96, 100, 76), False)
    for row in range(3):
        for i in range(5 + row):
            x = width * (0.12 + (i + rng.uniform(-0.12, 0.12)) * 0.76 / (4 + row))
            y = height * (0.40 + row * 0.26) + rng.uniform(-height * 0.04, height * 0.04)
            r = min(width * 0.10, height * 0.22) * rng.uniform(0.8, 1.2)
            color = (OLIVE, ROSE, LAVENDER, (102, 151, 132))[(i + row * 2) % 4]
            _disc(cv, rng, x, y, r, jitter(color, rng, 0.13), 0.55)
    for _ in range(22):
        x, y = rng.uniform(width * 0.1, width * 0.9), rng.uniform(height * 0.8, height)
        _polyp(cv, rng, x, y, rng.uniform(2.5, 3.6), jitter((137, 150, 100), rng, 0.18), 10)


def macroalgae(cv: Canvas, rng: random.Random, width: float, height: float,
               red: bool, scale: float = 1.0, base: RGB | None = None) -> None:
    """Bushy Gracilaria (red) or vesicle-bearing brown Caulerpa-like algae."""
    base = base or ((150, 60, 70) if red else (110, 100, 50))
    tips: list[Point] = []
    count = 19 if red else 22
    for i in range(count):
        f = i / (count - 1)
        x = width * (0.22 + f * 0.56) + rng.uniform(-3, 3)
        angle = -math.pi / 2 + (f - 0.5) * 1.3 + rng.uniform(-0.15, 0.15)
        color = jitter(base, rng, 0.15)
        tip = mix(color, (214, 128, 120) if red else (160, 148, 78), 0.45)
        _branch(cv, rng, x, height - 1, height * rng.uniform(0.33, 0.45), angle,
                rng.uniform(4.6, 5.8) * scale, color, 3, tips, tip)
    if not red:
        for tx, ty in tips[::2]:
            col = jitter((146, 138, 70), rng, 0.12)
            cv.dot(tx, ty, rng.uniform(1.8, 2.6), shade(col, 0.8))
            cv.dot(tx - 0.5, ty - 0.6, 1.0, mix(col, (222, 214, 150), 0.5))


def _stalk_disc(cv: Canvas, rng: random.Random, x: float, y: float, r: float,
                base: float, color: RGB) -> None:
    _tube(cv, [(x, base), (x, (base + y) / 2), (x, y + 1)], max(2.0, r * 0.28), shade(color, 0.55))
    _disc(cv, rng, x, y, r, color, 0.5)


def _kind_crust(cv, rng, w, h, color, lean=0.0):
    _crust(cv, rng, w * 0.5, h, w, h, color)
    if w > 44:
        _crust(cv, rng, w * rng.uniform(0.25, 0.4), h, w * 0.4, h * 0.8, jitter(color, rng, 0.10))


def _kind_cluster(cv, rng, w, h, color, lean=0.0):
    _crust(cv, rng, w * 0.5, h + 3, w * 0.4, min(h * 0.2, 9), shade(color, 0.9), False)
    count = rng.randint(3, 6) + int(w / 60)
    for i in range(count):
        f = (i + 0.5) / count
        x = w * (0.30 + 0.40 * f)
        angle = -math.pi / 2 + lean + (f - 0.5) * 1.3 + rng.uniform(-0.15, 0.15)
        _branch(cv, rng, x, h - 2, h * rng.uniform(0.40, 0.55), angle,
                max(3.6, w * 0.115), jitter(color, rng, 0.10), 1)


def _kind_mushroom(cv, rng, w, h, color, lean=0.0):
    _crust(cv, rng, w * 0.5, h + 2, w * 0.6, 5, shade(color, 0.8), False)
    count = rng.randint(2, 4)
    for i in range(count):
        f = (i + 0.5) / count
        r = min(w / count * 0.62, h * 0.62) * rng.uniform(0.85, 1.1)
        y = h * (0.52 if i % 2 else 0.4) + rng.uniform(-1, 2)
        _stalk_disc(cv, rng, w * (0.12 + 0.76 * f), max(r * 0.5 + 2, y), r, h - 1,
                    jitter(color, rng, 0.12))


def _kind_zoa(cv, rng, w, h, color, lean=0.0):
    ph = [rng.uniform(0, math.tau) for _ in range(3)]
    pts = []
    for i in range(36):
        a = i * math.tau / 36
        r = 1 + 0.16 * math.sin(a * 3 + ph[0]) * 0.6 + 0.1 * math.sin(a * 6 + ph[1]) + 0.05 * math.sin(a * 11 + ph[2])
        pts.append((w * 0.5 + math.cos(a) * w * 0.5 * r, h * 0.5 + math.sin(a) * h * 0.5 * r))
    cv.poly([(x, y + 1) for x, y in pts], shade(color, 0.35))
    cv.poly(pts, shade(color, 0.55))
    cells = []
    step = 5.0
    y = step
    while y < h:
        x = step
        while x < w:
            px, py = x + rng.uniform(-1.4, 1.4), y + rng.uniform(-1.4, 1.4)
            if ((px - w / 2) / (w * 0.5)) ** 2 + ((py - h * 0.5) / (h * 0.5)) ** 2 < 0.9:
                cells.append((px, py))
            x += step
        y += step * 0.8
    other = ACCENTS[(ACCENTS.index(color) + 2) % 5] if color in ACCENTS else OLIVE
    for px, py in sorted(cells, key=lambda c: c[1]):
        col = jitter(mix(color, other, rng.random() * 0.4), rng, 0.12)
        _polyp(cv, rng, px, py, rng.uniform(2.3, 3.2), col, 10)
        cv.dot(px, py, 1.0, mix(other, (230, 190, 120), 0.5))


def _kind_fan(cv, rng, w, h, color, lean=0.0):
    _crust(cv, rng, w * 0.5, h + 3, w * 0.3, min(7, h * 0.15), shade(color, 0.9), False)
    for k in range(3):
        angle = -math.pi / 2 + lean + (k - 1) * 0.5 + rng.uniform(-0.1, 0.1)
        _branch(cv, rng, w * (0.42 + 0.08 * k), h - 2, h * 0.40, angle,
                max(3.2, w * 0.065), jitter(color, rng, 0.08), 3)


def _kind_plate(cv, rng, w, h, color, lean=0.0):
    rim = mix(color, (236, 214, 210), 0.5)
    _tube(cv, [(w * 0.5, h), (w * 0.5 + 1, h * 0.7), (w * 0.5, h * 0.55)], max(2.0, w * 0.05),
          shade(color, 0.6))
    _tilted_disc(cv, rng, w * 0.5, h * 0.42, w * 0.48, h * 0.2, rng.uniform(-0.15, 0.15),
                 rim, shade(color, 0.85))


def _kind_hero(cv, rng, w, h, color, lean=0.0):
    _crust(cv, rng, w * 0.5, h + 3, w * 0.45, 12, shade(color, 0.85), False)
    branching(cv, rng, w, h)


SPONGES = ((196, 112, 62), (204, 172, 72), (150, 124, 170), (92, 122, 164), (170, 84, 60))


def _pores(cv: Canvas, rng: random.Random, x0: float, x1: float, y0: float, y1: float,
           color: RGB, count: int) -> None:
    for _ in range(count):
        px, py = rng.uniform(x0, x1), rng.uniform(y0, y1)
        r = rng.uniform(0.5, 1.1)
        cv.dot(px, py, r, shade(color, rng.uniform(0.38, 0.6)))
        cv.dot(px - 0.4, py - 0.5, r * 0.6, mix(color, (240, 226, 200), 0.3))


def _kind_tube(cv, rng, w, h, color, lean=0.0):
    """Two to five hollow vertical tubes with a dark throat."""
    _crust(cv, rng, w * 0.5, h + 2, w * 0.6, 5, shade(color, 0.8), False)
    _crust(cv, rng, w * 0.5, h + 2, w * 0.6, 8, shade(color, 0.9), False)
    count = rng.randint(2, 5) + int(w / 70)
    for i in range(count):
        f = (i + 0.5) / count
        tw = max(6.0, w / count * rng.uniform(0.9, 1.25))
        th = h * rng.uniform(0.55, 1.0)
        x, base = w * (0.1 + 0.8 * f), h - 1 - rng.uniform(0, h * 0.06)
        top = base - th
        for k in range(7):
            u0, u1 = -1 + k * 2 / 7, -1 + (k + 1) * 2 / 7
            col = shade(jitter(color, rng, 0.03), 1.18 - 0.5 * (u0 + 1) / 2)
            cv.poly([(x + u0 * tw * 0.45, top), (x + u1 * tw * 0.45, top),
                     (x + u1 * tw * 0.5, base), (x + u0 * tw * 0.5, base)], col)
        for u in (-0.55, 0.0, 0.5):
            cv.line([(x + u * tw * 0.42, top + tw * 0.2), (x + u * tw * 0.47, base)],
                    shade(color, 0.72 if u else 1.2), 1.0)
        ry = max(2.0, tw * 0.2)
        rim = [(x + math.cos(a * math.tau / 24) * tw * 0.47, top + math.sin(a * math.tau / 24) * ry)
               for a in range(24)]
        cv.poly(rim, mix(color, (240, 220, 190), 0.35))
        cv.poly([(x + (px - x) * 0.7, top + (py - top) * 0.72 + 0.4) for px, py in rim], shade(color, 0.22))
        _pores(cv, rng, x - tw * 0.4, x + tw * 0.4, top + ry, base, color, int(tw * th / 14))


def _kind_vase(cv, rng, w, h, color, lean=0.0):
    """Irregular ridged vase sponge: lumpy walls, a wavy rim and a dark open throat."""
    p1, p2, p3 = (rng.uniform(0, math.tau) for _ in range(3))
    _crust(cv, rng, w * 0.45, h + 2, w * 0.4, 6, shade(color, 0.8), False)
    ry = w * 0.15
    top = ry + 1
    sway = max(-1.0, min(1.0, lean)) * w * 0.18

    def cx(t: float) -> float:
        return w / 2 + sway * (1 - t)

    def half(t: float) -> float:
        return w * 0.5 * (0.62 + 0.38 * math.sin(math.pi * (0.12 + 0.72 * t))) * (
            1 + 0.10 * math.sin(t * 4 + p1) + 0.07 * math.sin(t * 9 + p2))

    for k in range(12):
        u0, u1 = -1 + k / 6, -1 + (k + 1) / 6
        pts = [(cx(t) + u * half(t), top + t * (h - top)) for t in (0.0, 0.5, 1.0) for u in (u0,)]
        pts += [(cx(t) + u1 * half(t), top + t * (h - top)) for t in (1.0, 0.5, 0.0)]
        col = shade(jitter(color, rng, 0.04), 1.16 - 0.5 * (u0 + 1) / 2 - (0.06 if k % 2 else 0))
        cv.poly(pts, col)
    rim = [(cx(0) + math.cos(a * math.tau / 36) * half(0) * (1 + 0.07 * math.sin(a * math.tau / 36 * 3 + p3)),
            top + math.sin(a * math.tau / 36) * ry) for a in range(36)]
    cv.poly(rim, mix(color, (240, 220, 190), 0.3))
    cv.poly([(cx(0) + (px - cx(0)) * 0.84, top + (py - top) * 0.82 + 1) for px, py in rim], shade(color, 0.28))
    _pores(cv, rng, w * 0.15, w * 0.85, top + ry, h - 2, color, int(w * h / 11))


def _kind_sponge(cv, rng, w, h, color, lean=0.0):
    """Encrusting sponge: lumpy porous patch with raised oscula."""
    _crust(cv, rng, w * 0.5, h, w, h, color, False)
    _pores(cv, rng, w * 0.1, w * 0.9, h * 0.25, h - 1, color, int(w * h / 6))
    for _ in range(max(2, int(w / 14))):
        x, y = rng.uniform(w * 0.2, w * 0.8), rng.uniform(h * 0.35, h * 0.7)
        cv.dot(x, y, 1.9, mix(color, (240, 226, 200), 0.4))
        cv.dot(x, y + 0.3, 1.2, shade(color, 0.25))


_KINDS = {"tube": _kind_tube, "vase": _kind_vase, "sponge": _kind_sponge, "crust": _kind_crust, "cluster": _kind_cluster, "mushroom": _kind_mushroom,
          "zoa": _kind_zoa, "fan": _kind_fan, "plate": _kind_plate, "hero": _kind_hero}


def shadow(image: pygame.Surface, alpha: int = 85, blur: int = 2) -> pygame.Surface:
    """Soft, low-contrast contact shadow that follows the sprite silhouette."""
    mask = pygame.mask.from_surface(image, 60)
    soft_shadow = mask.to_surface(setcolor=(8, 12, 24, alpha), unsetcolor=(0, 0, 0, 0))
    return pygame.transform.gaussian_blur(soft_shadow, blur)


def drop_shadow(image: pygame.Surface, blur: int = 6, alpha: int = 118) -> tuple[pygame.Surface, int]:
    """Soft cast shadow, darkest near the base of the sprite. Returns it and its padding."""
    pad = blur * 2
    mask = pygame.mask.from_surface(image, 60)
    out = pygame.Surface((image.get_width() + pad * 2, image.get_height() + pad * 2), pygame.SRCALPHA)
    out.blit(mask.to_surface(setcolor=(8, 12, 24, alpha), unsetcolor=(0, 0, 0, 0)), (pad, pad))
    out = pygame.transform.gaussian_blur(out, blur)
    fade = np.linspace(0.2, 1.0, out.get_height(), dtype=np.float32)[None, :]
    a = pygame.surfarray.pixels_alpha(out)
    a[:] = (a * fade).astype(np.uint8)
    del a
    return out, pad


def _finish(cv: Canvas, seed: int, w: float, h: float, grain: float = 0.12,
            top: float = 1.10, bottom: float = 0.84) -> pygame.Surface:
    """Bake a group colony and put a soft contact shadow under it."""
    image = cv.bake(np.random.default_rng(seed), grain=grain, top=top, bottom=bottom)[0]
    out = pygame.Surface(image.get_size(), pygame.SRCALPHA)
    out.blit(shadow(image, 90, 2), (1, 3))
    out.blit(image, (0, 0))
    return out.convert_alpha()


ALGAE = ((140, 44, 62), (176, 80, 100), (122, 104, 48), (96, 120, 54))


def _kind_blob(cv, rng, w, h, color, lean=0.0):
    """Merged encrusting lobes: an irregular patch that wraps the rock."""
    _crust(cv, rng, w * 0.5, h, w * 0.72, h * 0.85, color)
    for _ in range(rng.randint(2, 4)):
        sw, sh = w * rng.uniform(0.3, 0.5), h * rng.uniform(0.45, 0.75)
        _crust(cv, rng, rng.uniform(sw / 2, w - sw / 2), rng.uniform(sh, h),
               sw, sh, jitter(color, rng, 0.10))


def _kind_tuft(cv, rng, w, h, color, lean=0.0):
    macroalgae(cv, rng, w, h, color[0] > color[1] + 30, max(0.7, h / 90), color)


def _kind_caulerpa(cv, rng, w, h, color, lean=0.0):
    """Grape-like green vesicles on slender stolons."""
    for i in range(8):
        f = (i + 0.5) / 8
        x = w * (0.15 + 0.7 * f) + rng.uniform(-4, 4)
        length = h * rng.uniform(0.55, 1.0)
        bend = (f - 0.5) * w * 0.5
        pts = [(x + bend * t + math.sin(t * 3 + i) * w * 0.04, h - length * t)
               for t in (j / 12 for j in range(13))]
        col = jitter(color, rng, 0.12)
        cv.stroke(pts, shade(col, 0.6), max(2.0, w * 0.02), 1.0)
        r0 = max(2.4, w * 0.034)
        for j in range(2, 13):
            px, py = pts[j]
            r = r0 * (1.15 - 0.5 * j / 12) * rng.uniform(0.8, 1.2)
            for side in (-1, 1):
                cv.dot(px + side * r * 1.3, py, r, shade(col, 0.82))
                cv.dot(px + side * r * 1.3 - 0.4, py - 0.5, r * 0.55, mix(col, (190, 214, 140), 0.45))
        cv.dot(pts[-1][0], pts[-1][1], r0, mix(col, (190, 214, 140), 0.3))


def _kind_film(cv, rng, w, h, color, lean=0.0):
    """Thin coralline film: merged flat lobes with a pale speckle."""
    for _ in range(rng.randint(3, 5)):
        lw, lh = w * rng.uniform(0.35, 0.7), h * rng.uniform(0.55, 0.9)
        _crust(cv, rng, rng.uniform(lw / 2, w - lw / 2), rng.uniform(lh, h), lw, lh,
               jitter(color, rng, 0.07), False)
    for _ in range(int(w * h / 10)):
        cv.dot(rng.uniform(w * 0.1, w * 0.9), rng.uniform(h * 0.2, h * 0.9), 0.5,
               mix(color, (236, 214, 220), rng.uniform(0.2, 0.55)))


def _kind_turf(cv, rng, w, h, color, lean=0.0):
    """Short turf algae: dense little upright filaments on a dark mat."""
    _crust(cv, rng, w * 0.5, h, w * 0.9, h * 0.9, shade(color, 0.85), False)
    for _ in range(int(w * h / 3.2)):
        a, r = rng.uniform(0, math.tau), math.sqrt(rng.random()) * 0.9
        x, y = w * 0.5 + math.cos(a) * w * 0.5 * r, h * 0.55 + math.sin(a) * h * 0.4 * r
        length = rng.uniform(3, 6.5)
        col = jitter(color, rng, 0.14)
        cv.stroke([(x, y + 1), (x + rng.uniform(-1.5, 1.5), y - length)], col, 1.3, 0.6)



def _kind_table(cv, rng, w, h, color, lean=0.0):
    """Table coral: a wide, thin, rippled plate rising out of the rock, with a lower tier."""
    side = 1 if lean >= 0 else -1
    rim, center = mix(color, (244, 230, 222), 0.62), mix(color, (120, 90, 90), 0.12)
    root = w * 0.5 - side * w * 0.33
    _crust(cv, rng, root, h + 3, w * 0.22, min(11, h * 0.2), shade(color, 0.85), False)
    _tilted_disc(cv, rng, w * 0.5 - side * w * 0.13, h * 0.80, w * 0.30, w * 0.06, -side * 0.05,
                 mix(rim, color, 0.3), shade(center, 0.95))
    _tube(cv, [(root, h), (root + side * w * 0.015, h * 0.78), (root + side * w * 0.03, h * 0.58)],
          max(3.5, w * 0.032), shade(color, 0.7))
    _tilted_disc(cv, rng, w * 0.5 + side * w * 0.02, h * 0.40, w * 0.48, max(8.0, w * 0.105),
                 side * (0.20 + 0.12 * min(1.0, abs(lean))), rim, center)


def _kind_brain(cv, rng, w, h, color, lean=0.0):
    """Boulder brain coral: a shaded dome with meandering grooves and pale ridges."""
    ph, cx = rng.uniform(0, math.tau), w * 0.5

    base = h * 0.86

    def dome(f: float, dx: float = 0.0) -> list[Point]:
        pts = []
        for i in range(72):
            a = i * math.tau / 72
            up = math.sin(a)
            reach = (0.95 * base if up > 0 else 0.16 * h) * f
            pts.append((cx + dx + math.cos(a) * w * 0.5 * f * (1 + 0.04 * math.sin(a * 5 + ph)),
                        base - up * reach))
        return pts

    cv.poly(dome(1.0), shade(color, 0.50))
    for k in range(1, 9):
        cv.poly(dome(1 - k * 0.095, -k * w * 0.012),
                mix(shade(color, 0.62), mix(color, (236, 222, 200), 0.25), k / 8))
    for _ in range(int(w * 0.9)):
        a, r = rng.uniform(0.15, math.pi - 0.15), math.sqrt(rng.random()) * 0.9
        x, y = cx + math.cos(a) * w * 0.5 * r, base - math.sin(a) * base * 0.9 * r
        ang, pts = rng.uniform(0, math.tau), [(x, y)]
        for _ in range(rng.randint(5, 10)):
            ang += rng.uniform(-0.9, 0.9)
            x, y = x + math.cos(ang) * 3.2, y + math.sin(ang) * 3.2
            if ((x - cx) / (w * 0.475)) ** 2 + ((y - base) / (base * 0.92)) ** 2 > 1 or y > base:
                break
            pts.append((x, y))
        if len(pts) > 2:
            cv.line(pts, shade(color, 0.46), 1.5)
            cv.line([(px - 0.5, py - 0.8) for px, py in pts], mix(color, (240, 226, 206), 0.32), 0.8)


def _cap(cv, rng, x, y, rx, ry, color):
    ph = rng.uniform(0, math.tau)
    rim = [(x + math.cos(a * math.tau / 56) * rx * (1 + 0.10 * math.sin(7 * a * math.tau / 56 + ph)
                                                   + 0.05 * math.sin(13 * a * math.tau / 56 - ph)),
            y + math.sin(a * math.tau / 56) * ry) for a in range(56)]
    depth = max(3, int(ry * 0.55))
    for d in range(depth, 0, -1):
        cv.poly([(px, py + d) for px, py in rim], shade(color, 0.42 + 0.3 * (1 - d / depth)))
    cv.poly(rim, shade(color, 0.96))
    cv.poly([(x + (px - x) * 0.8, y + (py - y) * 0.8 - 0.8) for px, py in rim], mix(color, (236, 226, 200), 0.14))
    for i in range(18):
        a = i * math.tau / 18 + rng.uniform(-0.05, 0.05)
        cv.line([(x + math.cos(a) * rx * 0.15, y + math.sin(a) * ry * 0.15),
                 (x + math.cos(a) * rx * 0.94, y + math.sin(a) * ry * 0.94)],
                shade(color, 0.72 if i % 2 else 1.14), 1.0)
    for _ in range(int(rx * ry / 14)):
        a, r = rng.uniform(0, math.tau), math.sqrt(rng.random()) * 0.92
        cv.dot(x + math.cos(a) * rx * r, y + math.sin(a) * ry * r, rng.uniform(0.5, 0.9),
               mix(color, (232, 224, 190), rng.uniform(0.3, 0.6)))
    cv.line([p for p in rim if p[1] < y], mix(color, (240, 230, 206), 0.5), 1.2)
    for px, py in rim[::2]:                       # pale polyp fringe
        ox, oy = px - x, py - y
        n = max(1.0, math.hypot(ox, oy))
        cv.stroke([(px, py), (px + ox / n * 2.5, py + oy / n * 2.0 - 0.8)],
                  mix(color, (238, 230, 200), 0.6), 1.2, 0.7)


def _kind_leather(cv, rng, w, h, color, lean=0.0):
    """Leather or toadstool coral: a thick trunk under a folded, ridged cap."""
    cx = w * 0.5
    color = mix(color, (196, 184, 130), 0.5)
    _crust(cv, rng, cx, h + 3, w * 0.3, min(12, h * 0.18), shade(color, 0.78), False)
    _cap(cv, rng, cx - w * 0.22, h * 0.55, w * 0.27, h * 0.15, jitter(shade(color, 0.9), rng, 0.05))
    _cap(cv, rng, cx + w * 0.25, h * 0.60, w * 0.24, h * 0.14, jitter(shade(color, 0.85), rng, 0.05))
    _tube(cv, [(cx, h), (cx + lean * 4, h * 0.72), (cx, h * 0.44)], w * 0.13, shade(color, 0.72))
    _cap(cv, rng, cx, h * 0.34, w * 0.46, h * 0.20, color)


def _kind_seafan(cv, rng, w, h, color, lean=0.0):
    """Gorgonian sea fan: many fine branches in one plane with pale polyp tips."""
    for k in range(8):
        f = k / 7
        _branch(cv, rng, w * (0.40 + 0.20 * f), h - 2 - h * 0.05 * rng.random(), h * 0.36,
                -math.pi / 2 + lean * 0.5 + (f - 0.5) * 1.5, max(3.2, h * 0.026),
                jitter(color, rng, 0.08), 5)


def _kind_acro(cv, rng, w, h, color, lean=0.0):
    """Branching colony: many forked branches grow out and up from a small foot."""
    _crust(cv, rng, w * 0.5, h + 2, w * 0.34, min(9, h * 0.05), shade(color, 0.92), False)
    count = int(8 + w / 16)
    for i in range(count):
        f = (i + 0.5) / count
        _branch(cv, rng, w * (0.30 + 0.40 * f), h - 2 - h * 0.09 * (1 - abs(2 * f - 1)) ** 0.7 * rng.uniform(0.5, 1), h * rng.uniform(0.30, 0.40),
                -math.pi / 2 + lean * 0.8 + (f - 0.5) * 2.1 + rng.uniform(-0.15, 0.15),
                max(4.6, w * 0.05), jitter(mix(color, shade(color, 0.7), 0.4 * abs(f - 0.5)), rng, 0.08), 3)


_KINDS.update({"table": _kind_table, "brain": _kind_brain, "leather": _kind_leather,
               "seafan": _kind_seafan, "acro": _kind_acro})


_KINDS.update({"film": _kind_film, "turf": _kind_turf, "blob": _kind_blob, "tuft": _kind_tuft, "caulerpa": _kind_caulerpa})
CENTER_KINDS = {"blob", "zoa", "sponge", "crust", "film", "turf"}


def sprite(kind: str, seed: int, width: int, height: int, color: RGB,
           lean: float = 0.0, rot: float = 0.0) -> tuple[pygame.Surface, int, int]:
    """One rock colony and its anchor. Flat kinds anchor at the centre and may be rotated
    to the local slope; upright kinds anchor at the base and lean outward."""
    rng = random.Random(seed)
    cv = Canvas(-PAD, -PAD, width + PAD * 2, height + PAD * 2, mix(color, (124, 115, 133), 0.4))
    _KINDS[kind](cv, rng, width, height, color, lean)
    big = max(width, height) >= 70 and kind not in ('film', 'turf')
    image = cv.bake(np.random.default_rng(seed + 1), grain=0.12, top=1.14,
                    bottom=0.72 if big else 0.84)[0]
    if kind in CENTER_KINDS:
        if rot:
            image = pygame.transform.rotozoom(image, -math.degrees(rot), 1.0)
        return image.convert_alpha(), image.get_width() // 2, image.get_height() // 2
    return image.convert_alpha(), PAD + width // 2, PAD + height


def _bg_fan(cv: Canvas, rng: random.Random, w: float, h: float, color: RGB,
            roots: int = 7, spread: float = 1.7) -> None:
    for k in range(roots):
        f = k / (roots - 1)
        _branch(cv, rng, w * (0.36 + 0.28 * f), h - 2, h * 0.41, -math.pi / 2 + (f - 0.5) * spread,
                max(5.5, h * 0.058), jitter(color, rng, 0.12), 5 if h > 200 else 4)


def backdrop(kind: str, seed: int, width: int, height: int, color: RGB) -> pygame.Surface:
    """Tall rear colony; depth (haze, blur) is applied per sheet by `depth`."""
    rng = random.Random(seed)
    cv = Canvas(-PAD, -PAD, width + PAD * 2, height + PAD * 2, mix(color, (96, 110, 130), 0.5))
    if kind == "fan":
        _bg_fan(cv, rng, width, height, color)
    elif kind == "bush":
        _bg_fan(cv, rng, width, height, color, 10, 2.5)
    elif kind == "caulerpa":
        _kind_caulerpa(cv, rng, width, height, color)
    else:
        macroalgae(cv, rng, width, height, color[0] > color[1] + 30,
                   max(1.0, min(2.4, height / 90)), color)
    return cv.bake(np.random.default_rng(seed + 1), grain=0.10, top=1.08, bottom=0.80)[0].convert_alpha()


def depth(sheet: pygame.Surface, haze: float, dark: float, blur: int,
          water: RGB = (34, 70, 108)) -> pygame.Surface:
    """Push a rear sheet back: darker, bluer, lower contrast, softer."""
    keep = int(255 * (1 - haze) * dark)
    sheet.fill((keep, keep, keep, 255), special_flags=pygame.BLEND_RGBA_MULT)
    sheet.fill((int(water[0] * haze), int(water[1] * haze), int(water[2] * haze), 0),
               special_flags=pygame.BLEND_RGBA_ADD)
    return pygame.transform.gaussian_blur(sheet, blur) if blur else sheet


def colony(kind: str, seed: int, width: int, height: int) -> pygame.Surface:
    """Draggable group art: baked at its natural size, base PAD px above the bottom."""
    rng = random.Random(seed)
    cv = Canvas(-PAD, -PAD, width + PAD * 2, height + PAD * 2, (124, 115, 133))
    if kind.startswith("macroalgae"):
        macroalgae(cv, rng, width, height, kind.endswith("_a"))
        return _finish(cv, seed + 1, width * 0.7, height, 0.13)
    if kind != "coral_garden":
        mat = {"coral_branch": ROSE, "coral_plate": (150, 100, 112), "coral_soft": (110, 104, 80)}[kind]
        _crust(cv, rng, width * 0.5, height, width * (0.34 if kind != "coral_plate" else 0.14),
               9, shade(mat, 0.75), False)
    painters = {"coral_branch": branching, "coral_plate": plates,
                "coral_soft": soft, "coral_garden": garden}
    painters[kind](cv, rng, width, height)
    return _finish(cv, seed + 1, width * 0.8 if kind != "coral_plate" else width * 0.3, height, 0.13,
                   top=1.12, bottom=0.79)


# ------------------------------------------------------------------ mangroves
def _crown_leaf(t: float) -> float:
    """Broad, leathery oval with a slightly pointed tip."""
    return math.sin(math.pi * min(1.0, t ** 0.85)) ** 0.7


def _wood(cv: Canvas, rng: random.Random, x: float, y: float, ang: float,
          length: float, wd: float) -> list[Point]:
    bend = rng.uniform(-0.22, 0.22)
    pts = [(x + math.cos(ang + bend * t) * length * t, y + math.sin(ang + bend * t) * length * t)
           for t in (0.0, 0.3, 0.6, 1.0)]
    cv.stroke(pts, (74, 60, 48), wd + 1.0, max(1.0, wd * 0.7) + 0.6)
    cv.stroke([(px - wd * 0.15, py) for px, py in pts], (112, 92, 68), wd, max(0.9, wd * 0.7))
    cv.stroke([(px - wd * 0.3, py - 0.3) for px, py in pts], (146, 126, 96), wd * 0.3, 0.6)
    return pts


def _twig(cv, rng, x, y, ang, length, wd, depth, spread, tips, nodes) -> None:
    pts = _wood(cv, rng, x, y, ang, length, wd)
    ex, ey = pts[-1]
    nodes.append((ex, ey, depth))
    if depth == 0:
        tips.append((ex, ey, ang))
        return
    n = 3 if depth == 1 and rng.random() < 0.4 else 2
    for k in range(n):
        s = (k / (n - 1) - 0.5) * spread * rng.uniform(0.85, 1.15) + rng.uniform(-0.1, 0.1)
        _twig(cv, rng, ex, ey, ang + s, length * rng.uniform(0.62, 0.78),
              max(1.0, wd * 0.68), depth - 1, spread, tips, nodes)


def _propagule(cv: Canvas, rng: random.Random, x: float, y: float) -> None:
    size = rng.uniform(11, 17)
    lean = rng.uniform(-2, 2)
    cv.dot(x, y + 1, 1.7, (104, 90, 60))
    cv.stroke([(x, y + 1), (x + lean * 0.5, y + size * 0.5), (x + lean, y + size)],
              (138, 154, 70), 2.6, 1.6)
    cv.stroke([(x - 0.5, y + 2), (x + lean * 0.5 - 0.5, y + size * 0.5)], (176, 188, 98), 0.9, 0.7)
    cv.dot(x + lean, y + size, 1.0, (112, 120, 62))


def mangrove(seed: int, style: int = 0) -> pygame.Surface:
    """Forked woody stems carrying whorls of broad, leathery oval leaves.

    The trunk base is centred horizontally on the returned surface.
    """
    # target height, branch spread, depth, leaves per whorl, leaf length
    height, spread, depth, trunk, leaf_len = (
        (158, 1.15, 3, 0.26, 36), (80, 1.6, 3, 0.16, 34),
        (118, 1.3, 3, 0.22, 34), (138, 1.1, 3, 0.24, 37))[style % 4]
    rng = random.Random(seed)
    w, h = 340, 330
    cv = Canvas(0, 0, w, h, GREEN)
    bx, by = w / 2, h - 6
    tips: list[tuple[float, float, float]] = []
    nodes: list[tuple[float, float, int]] = []
    top = height * trunk
    _twig(cv, rng, bx, by, -math.pi / 2 + rng.uniform(-0.05, 0.05), top * 1.3, 7.0 - style * 0.3,
          depth, spread, tips, nodes)
    for ex, ey, d in nodes:
        if d == 1:
            for side in (-1, 1):
                _whorl(cv, rng, ex, ey, -math.pi / 2 + side * 1.0, 4, leaf_len * 0.9)
    rng.shuffle(tips)
    for ex, ey, ang in tips:
        _whorl(cv, rng, ex, ey, ang, rng.randint(6, 9), leaf_len)
    for ex, ey, d in rng.sample(nodes, min(len(nodes), 4)):
        if d <= 1:
            _propagule(cv, rng, ex + rng.uniform(-4, 4), ey + 3)
    image = cv.bake(np.random.default_rng(seed), grain=0.10, top=1.10, bottom=0.88)[0]
    bounds = image.get_bounding_rect(min_alpha=3)
    half = int(max(bx - bounds.left, bounds.right - bx)) + 2
    out = pygame.Surface((half * 2, bounds.height), pygame.SRCALPHA)
    out.blit(image, (round(half - bx) + 0, -bounds.top))
    scale = height / out.get_height()
    size = (max(8, round(out.get_width() * scale)), height)
    return pygame.transform.smoothscale(out, size).convert_alpha()


def _whorl(cv: Canvas, rng: random.Random, x: float, y: float, ang: float,
           count: int, length: float) -> None:
    for k in range(count):
        a = ang + ((k + 0.5) / count - 0.5) * rng.uniform(2.5, 3.1) + rng.uniform(-0.12, 0.12)
        size = length * rng.uniform(0.82, 1.12)
        col = jitter(GREEN, rng, 0.10)
        if rng.random() < 0.4:
            col = mix(col, GREEN_LIGHT, rng.uniform(0.3, 0.7))
        leaf(cv, x, y, a, size, size * rng.uniform(0.46, 0.55), col, profile=_crown_leaf,
             curve=rng.uniform(-0.3, 0.3), gloss=0.22, tip_col=GREEN_LIGHT,
             midrib=mix(col, (160, 172, 112), 0.35), n=9)
