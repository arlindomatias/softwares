"""Painted colonies of the distant reef sheets."""
from __future__ import annotations

import math
import random

import numpy as np
import pygame

from .plants_draw import Canvas, jitter, mix, shade

RGB = tuple[int, int, int]
Point = tuple[float, float]
PAD = 6                                # transparent margin around every painted colony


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


def _caulerpa(cv: Canvas, rng: random.Random, w: float, h: float, color: RGB) -> None:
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
        _caulerpa(cv, rng, width, height, color)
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
