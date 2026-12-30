"""Readable marine shells for the sand, mound feet and rock ledges (baked art)."""

from __future__ import annotations

import math

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core.terrain import Terrain

from . import hardscape_paint as P

SS = 4
W, H = C.WIDTH, C.HEIGHT

CREAM = (240, 228, 208)
BLUSH = (226, 150, 144)
AMBER = (200, 128, 66)
SANDY = (176, 150, 112)
BLUEGREY = (86, 100, 122)
PINK = (222, 184, 178)
WHITE = (234, 228, 214)


def _dark(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


def _scallop(s: pygame.Surface, r: float, c, rng) -> None:
    cx, cy = s.get_width() / 2, s.get_height() / 2 + r * 0.25
    R = r * SS
    pts = [(cx, cy + R * 0.12)]
    for k in range(25):
        a = math.radians(-178 + 176 * k / 24)
        pts.append((cx + math.cos(a + math.pi) * R * -1 * 0 + math.cos(a) * R,
                    cy + math.sin(a) * R * 1.0))
    pygame.draw.polygon(s, c, pts)
    for k in range(9):
        a = math.radians(-175 + 170 * k / 8)
        tone = _dark(c, 0.62) if k % 2 == 0 else _dark(c, 1.1)
        pygame.draw.line(s, tone, (cx, cy + R * 0.1),
                         (cx + math.cos(a) * R * 0.98, cy + math.sin(a) * R * 0.98), int(SS * 1.5))
    pygame.draw.arc(s, _dark(c, 0.6), (cx - R, cy - R, R * 2, R * 2), math.radians(185), math.radians(355), SS)
    pygame.draw.polygon(s, _dark(c, 0.86), [(cx - R * 0.34, cy + R * 0.16), (cx + R * 0.34, cy + R * 0.16),
                                          (cx + R * 0.2, cy - R * 0.05), (cx - R * 0.2, cy - R * 0.05)])


def _conch(s: pygame.Surface, r: float, c, rng) -> None:
    cx, cy = s.get_width() / 2, s.get_height() / 2
    R = r * SS
    n = 5
    for i in range(n):
        t = i / (n - 1)
        rad = R * (0.62 - 0.46 * t)
        x = cx - R * 0.55 + t * R * 1.35
        col = _dark(c, 1.06 - 0.12 * (i % 2))
        pygame.draw.ellipse(s, col, (x - rad * 0.9, cy - rad, rad * 1.8, rad * 2))
        pygame.draw.arc(s, _dark(c, 0.7), (x - rad * 0.9, cy - rad, rad * 1.8, rad * 2),
                        math.radians(60), math.radians(300), SS // 2 + 1)
    pygame.draw.ellipse(s, _dark(PINK, 1.0), (cx - R * 0.62, cy - R * 0.2, R * 0.55, R * 0.42))
    pygame.draw.ellipse(s, _dark(c, 0.62), (cx - R * 0.5, cy - R * 0.1, R * 0.36, R * 0.22))


def _cowrie(s: pygame.Surface, r: float, c, rng) -> None:
    cx, cy = s.get_width() / 2, s.get_height() / 2
    R = r * SS
    pygame.draw.ellipse(s, c, (cx - R, cy - R * 0.62, R * 2, R * 1.24))
    for _ in range(7):
        px, py = cx + rng.uniform(-0.6, 0.6) * R, cy + rng.uniform(-0.35, 0.3) * R
        pygame.draw.circle(s, _dark(c, 0.8), (px, py), R * 0.08)
    pygame.draw.line(s, _dark(c, 0.38), (cx - R * 0.8, cy + R * 0.12), (cx + R * 0.8, cy + R * 0.12), SS)
    for k in range(-4, 5):
        x = cx + k * R * 0.17
        pygame.draw.line(s, (240, 232, 218), (x, cy + R * 0.02), (x, cy + R * 0.22), 1)


def _clam(s: pygame.Surface, r: float, c, rng) -> None:
    cx, cy = s.get_width() / 2, s.get_height() / 2
    R = r * SS
    for dx, dy, f in ((-0.1, 0.12, 0.84), (0.1, -0.1, 1.0)):
        x, y = cx + dx * R, cy + dy * R
        col = _dark(c, f)
        pygame.draw.ellipse(s, col, (x - R * 0.82, y - R * 0.58, R * 1.64, R * 1.16))
        for k in range(1, 5):
            pygame.draw.arc(s, _dark(col, 0.78), (x - R * (0.8 - k * 0.14), y - R * (0.56 - k * 0.1),
                            R * (1.6 - k * 0.28), R * (1.12 - k * 0.2)),
                            math.radians(30), math.radians(330), max(1, SS // 3))


_KINDS = (("scallop", _scallop, (CREAM, BLUSH, PINK, SANDY)),
          ("conch", _conch, (CREAM, BLUSH, AMBER, SANDY)),
          ("cowrie", _cowrie, (AMBER, BLUSH, CREAM)),
          ("clam", _clam, (BLUEGREY, _dark(BLUEGREY, 1.15), SANDY)))


def _place(cv: P.Canvas, kind, size: float, color, x: float, y: float, angle: float,
           rng: np.random.Generator) -> None:
    dim = int(size * 2.6 * SS)
    big = pygame.Surface((dim, dim), pygame.SRCALPHA)
    kind(big, size, color, rng)
    big = pygame.transform.rotate(big, angle)
    w, h = max(2, big.get_width() // SS), max(2, big.get_height() // SS)
    small = pygame.transform.smoothscale(big, (w, h))
    rgb = pygame.surfarray.array3d(small).transpose(1, 0, 2).astype(np.float32)
    a = pygame.surfarray.array_alpha(small).T.astype(np.float32) / 255.0
    x0, y0 = int(x - w / 2), int(y - h / 2)
    win = P.window(x0, y0, x0 + w - 1, y0 + h - 1)
    if win[0].stop - win[0].start != h or win[1].stop - win[1].start != w:
        return
    # Sunk a little into the sand, with a tight contact shadow; then domed light on the shell.
    row = np.arange(h, dtype=np.float32)[:, None]
    low = np.where((a > 0.4).any(0), h - 1 - (a > 0.4)[::-1].argmax(0), -9)
    line = np.minimum(low, low.max() - 2.0 + np.linspace(*rng.uniform(-0.8, 0.8, 2), w))
    a *= P.clip01(line - row + 0.5)
    sh = np.roll(P.box_blur(a, 1, 2), 1, axis=0)
    cv.darken(win, sh * (1 - a) * 0.6)
    height = P.box_blur(a, 1, 2) * size * 1.2
    lit = P.shade(height, ambient=0.6, diffuse=0.62)
    rim = P.clip01(a - P.box_blur(a, 1, 1)) * 2.0
    col = rgb * (lit * 1.25 * (1 - 0.3 * rim))[:, :, None]
    cv.over(win, col, a)


def paint_shells(cv: P.Canvas, noise: P.Noise, terrain: Terrain) -> None:
    """Shells on the sand and mound feet, hash, and bits on rock ledges."""
    rng = np.random.default_rng(97531)
    spots: list[tuple[float, float]] = []

    def free(x: float, y: float, gap: float = 38.0) -> bool:
        return all(math.hypot(x - sx, (y - sy) * 1.6) > gap for sx, sy in spots)

    target = 20
    tries = 0
    while len(spots) < target and tries < 600:
        tries += 1
        foot = rng.random() < 0.4
        if foot:
            poly = [terrain.land_polygon, *terrain.reef_mounds][int(rng.integers(4))]
            xs = [p[0] for p in poly if p[1] > 640]
            if not xs:
                continue
            x = float(rng.choice([min(xs), max(xs)]) + rng.uniform(-14, 22))
            y = terrain.substrate_y(x) + rng.uniform(2, 9)
        else:
            x = float(rng.uniform(30, W - 60))
            y = terrain.substrate_y(x) + rng.uniform(12, 36)
        if x < 20 or x > W - 24 or not free(x, y):
            continue
        spots.append((x, y))
        _, fn, colors = _KINDS[len(spots) % 4 if len(spots) < 8 else int(rng.integers(4))]
        color = colors[int(rng.integers(len(colors)))]
        size = float(rng.uniform(5.6, 7.0))
        _place(cv, fn, size, color, x, y, float(rng.uniform(-35, 35)), rng)

    # Shell hash: tiny bright fragments.
    for _ in range(40):
        x = float(rng.uniform(10, W - 10))
        y = terrain.substrate_y(x) + float(rng.uniform(4, 38))
        r = float(rng.uniform(0.9, 1.8))
        tone = np.array(CREAM if rng.random() < 0.6 else BLUSH, np.float32) * float(rng.uniform(0.9, 1.05))
        P.clump(cv, noise, x, y, r * 1.5, r * 0.8, tone, rough=0.3, shadow=0.15, fuzz=0.1)

    # Calcareous bits and small barnacle-like shells on emersed ledges near the line.
    wt = float(terrain.water_top)
    for x, lo, hi in ((60, 120, 168), (150, 130, 170), (215, 150, 172), (676, 130, 170), (700, 150, 174)):
        for _ in range(3):
            px = x + float(rng.uniform(-26, 26))
            py = float(rng.uniform(lo, hi))
            if cv.alpha[int(py), int(px)] < 0.98 or py > wt - 3:
                continue
            r = float(rng.uniform(1.3, 2.6))
            P.clump(cv, noise, px, py, r * 1.3, r, np.array(WHITE, np.float32) * 0.95,
                    rough=0.25, shadow=0.35, fuzz=0.1, only_on=True)
