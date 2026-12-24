"""Hard-hat diver ornament (the air stone), painted into the TERRAIN canvas.

Owner: hardscape agent. Sculpted at 4x from lit primitives (domes, tubes,
plates) and averaged down. Bubbles leaving the helmet valve at
``config.AIR_OUTLET`` are drawn by ``render``.
"""

from __future__ import annotations

import math

import numpy as np

from aquarium.core import config as C
from aquarium.core.terrain import Terrain

from . import hardscape_paint as P
from .hardscape_land import Palette, _stone, underwater

SS = 4                    # supersampling
HALF_W, TOP, BOTTOM = 44, 118, 12   # local box around the feet, in screen px

COPPER = P.rgb(178, 112, 66)
BRASS = P.rgb(184, 148, 76)
CANVAS = P.rgb(160, 146, 114)
LEATHER = P.rgb(86, 62, 44)
RUBBER = P.rgb(62, 56, 50)
LEAD = P.rgb(104, 108, 108)
PATINA = P.rgb(86, 142, 116)


class _Sculpt:
    """Supersampled patch; all coordinates are screen px relative to the feet
    centre (x right, y negative upwards)."""

    def __init__(self, noise: P.Noise) -> None:
        self.noise = noise
        h, w = (TOP + BOTTOM) * SS, HALF_W * 2 * SS
        self.color = np.zeros((h, w, 3), np.float32)
        self.alpha = np.zeros((h, w), np.float32)
        self.x = ((np.arange(w, dtype=np.float32) + 0.5) / SS - HALF_W)[None, :]
        self.y = ((np.arange(h, dtype=np.float32) + 0.5) / SS - TOP)[:, None]

    def part(self, dist: np.ndarray, color: np.ndarray, bevel: float, gloss: float = 0.0,
             bumps: np.ndarray | None = None, occlude: float = 0.30, metal: bool = False) -> None:
        """Add a solid: ``dist`` is the signed distance (px, >0 inside), rounded
        over ``bevel`` px. ``gloss`` adds a highlight, ``metal`` a patina."""
        mask = P.clip01(dist * SS + 0.5)
        if not mask.any():
            return
        t = P.clip01(dist / bevel)
        height = bevel * np.sqrt(t * (2.0 - t))
        if bumps is not None:
            height = height + bumps * mask
        gy, gx = np.gradient(height.astype(np.float32))
        gx, gy = gx * SS, gy * SS
        norm = np.sqrt(gx * gx + gy * gy + 1.0)
        nx, ny, nz = -gx / norm, -gy / norm, 1.0 / norm
        lx, ly, lz = P.LIGHT
        lam = np.clip(nx * lx + ny * ly + nz * lz, 0.0, 1.0)
        col = color * (0.34 + 0.92 * lam)[:, :, None]
        x, y = np.broadcast_arrays(self.x, self.y)
        col = col * (0.86 + 0.28 * self.noise.fbm(x, y, 7.0, 3, offset=501.0))[:, :, None]
        if metal:
            stain = P.smoothstep(self.noise.fbm(x, y, 11.0, 3, offset=511.0), 0.56, 0.74)
            col = P.mix(col, PATINA * (0.35 + 0.75 * lam)[:, :, None], stain * 0.65)
        if gloss > 0:
            half = np.array([lx, ly, lz + 1.0], np.float32)
            half /= np.linalg.norm(half)
            spec = np.clip(nx * half[0] + ny * half[1] + nz * half[2], 0.0, 1.0) ** 24
            col = col + P.rgb(255, 236, 196) * (spec * gloss)[:, :, None]
        if occlude > 0:  # soft shadow on what lies behind / below
            soft = P.box_blur(mask, 2 * SS, 2)
            cast = np.roll(soft, (2 * SS, SS), axis=(0, 1))
            self.color *= (1.0 - occlude * cast * (1.0 - mask))[:, :, None]
        a = mask
        out = a + self.alpha * (1.0 - a)
        wgt = np.where(out > 1e-4, a / np.maximum(out, 1e-4), 0.0)[:, :, None]
        self.color += (col.astype(np.float32) - self.color) * wgt
        self.alpha = out

    # -- distance fields
    def ellipse(self, cx: float, cy: float, rx: float, ry: float) -> np.ndarray:
        d = np.sqrt(((self.x - cx) / rx) ** 2 + ((self.y - cy) / ry) ** 2)
        return (1.0 - d) * min(rx, ry)

    def tube(self, points: list[tuple[float, float]], radii: list[float]) -> np.ndarray:
        best = np.full(self.alpha.shape, -1e9, np.float32)
        for (a, b), (ra, rb) in zip(zip(points, points[1:]), zip(radii, radii[1:])):
            dx, dy = b[0] - a[0], b[1] - a[1]
            t = P.clip01(((self.x - a[0]) * dx + (self.y - a[1]) * dy) / max(1e-3, dx * dx + dy * dy))
            d = np.hypot(self.x - a[0] - t * dx, self.y - a[1] - t * dy)
            best = np.maximum(best, ra + (rb - ra) * t - d)
        return best

    def box(self, cx: float, cy: float, hw: float, hh: float, r: float) -> np.ndarray:
        qx = np.abs(self.x - cx) - (hw - r)
        qy = np.abs(self.y - cy) - (hh - r)
        outside = np.hypot(np.maximum(qx, 0.0), np.maximum(qy, 0.0))
        return r - outside - np.minimum(np.maximum(qx, qy), 0.0)

    def bolt(self, x: float, y: float, r: float = 1.25) -> None:
        self.part(self.ellipse(x, y, r, r), BRASS * 1.15, r, gloss=0.7, occlude=0.35)

    def folds(self, period: float, angle: float, seed: float) -> np.ndarray:
        """Creases of heavy canvas, as a height field."""
        x, y = np.broadcast_arrays(self.x, self.y)
        u = x * math.cos(angle) + y * math.sin(angle)
        v = y * math.cos(angle) - x * math.sin(angle)
        return (self.noise.fbm(u * 0.45, v, period, 2, offset=seed) - 0.5) * 3.4

    def downsample(self) -> tuple[np.ndarray, np.ndarray]:
        h, w = self.alpha.shape
        a = self.alpha.reshape(h // SS, SS, w // SS, SS)
        pm = (self.color * self.alpha[:, :, None]).reshape(h // SS, SS, w // SS, SS, 3)
        alpha = a.mean(axis=(1, 3))
        color = pm.mean(axis=(1, 3)) / np.maximum(alpha, 1e-4)[:, :, None]
        return color.astype(np.float32), alpha.astype(np.float32)


def _figure(s: _Sculpt) -> None:
    # Air hose, behind everything: from the back of the helmet to the base.
    hose = [(12.0, -96.0), (24.0, -90.0), (28.0, -74.0), (24.0, -56.0), (27.0, -38.0), (30.0, -20.0),
            (24.0, -6.0), (14.0, -3.0)]
    s.part(s.tube(hose, [3.1] * len(hose)), RUBBER * 1.1, 3.0, gloss=0.25)
    for (ax, ay), (bx, by) in zip(hose, hose[1:]):
        for t in (0.25, 0.75):
            s.part(s.ellipse(ax + (bx - ax) * t, ay + (by - ay) * t, 3.5, 1.3), RUBBER * 0.85, 1.3,
                   occlude=0.0)

    # Legs and boots with brass toe caps and lead soles.
    for side, seed in ((-1.0, 521.0), (1.0, 531.0)):
        s.part(s.tube([(7.0 * side, -42.0), (9.5 * side, -27.0), (11.0 * side, -13.0)], [8.6, 7.4, 6.6]),
               CANVAS * 0.92, 7.0, bumps=s.folds(5.0, 0.25 * side, seed))
        s.part(s.box(11.5 * side, -8.0, 8.8, 6.6, 4.5), LEATHER, 5.0, gloss=0.2)
        s.part(s.ellipse(14.0 * side, -6.0, 6.6, 4.6), BRASS * 0.85, 4.0, gloss=0.5, metal=True)
        s.part(s.box(12.0 * side, -2.0, 10.0, 2.4, 1.6), LEAD * 0.8, 1.6, gloss=0.3)
        s.part(s.box(9.6 * side, -14.5, 7.4, 1.9, 1.4), LEATHER * 0.8, 1.6)

    # Torso.
    s.part(s.tube([(0.0, -66.0), (0.0, -45.0)], [16.0, 13.5]), CANVAS, 11.0,
           bumps=s.folds(6.0, 1.45, 541.0))

    # Arms (a little asymmetric) and gloves.
    for pts, seed in (([(-13.0, -68.0), (-22.0, -52.0), (-22.0, -37.0)], 551.0),
                      ([(13.0, -68.0), (23.0, -56.0), (21.0, -43.0)], 561.0)):
        s.part(s.tube(pts, [7.4, 6.2, 4.8]), CANVAS * 1.02, 5.5, bumps=s.folds(4.0, 1.2, seed))
        hx, hy = pts[-1]
        s.part(s.box(hx, hy + 0.5, 5.4, 2.1, 1.5), BRASS * 0.9, 1.8, gloss=0.5, metal=True)
        s.part(s.ellipse(hx, hy + 6.0, 4.6, 5.4), LEATHER * 1.05, 4.0, gloss=0.25)
        s.part(s.tube([(hx - 2.5, hy + 4.0), (hx - 4.6, hy + 8.0)], [1.9, 1.5]), LEATHER, 1.6)

    # Weight belt.
    s.part(s.box(0.0, -44.0, 15.5, 4.2, 2.0), LEATHER * 0.85, 2.0, gloss=0.15)
    for x in (-10.5, 10.5):
        s.part(s.box(x, -43.0, 4.2, 5.0, 2.0), LEAD, 2.6, gloss=0.35)
    s.part(s.box(0.0, -44.0, 4.0, 3.4, 1.0), BRASS, 1.6, gloss=0.6)
    s.part(s.box(0.0, -44.0, 1.9, 1.5, 0.6), LEATHER * 0.6, 0.8, occlude=0.0)

    # Breastplate (corselet) with its row of bolts.
    plate = np.minimum(s.ellipse(0.0, -71.0, 21.0, 15.5), s.box(0.0, -69.0, 20.0, 11.0, 6.0))
    s.part(plate, COPPER, 8.0, gloss=0.55, metal=True, occlude=0.45)
    for i in range(9):
        t = -1.0 + i / 4.0
        s.bolt(17.0 * t, -60.6 - 3.4 * t * t)
    s.part(s.box(0.0, -77.5, 13.0, 3.4, 2.4), BRASS, 2.4, gloss=0.7, metal=True)

    # Helmet, side ports, front porthole, top valve.
    s.part(s.ellipse(0.0, -90.0, 17.5, 17.0), COPPER * 1.06, 17.0, gloss=0.85, metal=True, occlude=0.45)
    s.part(s.box(0.0, -103.4, 9.0, 1.5, 1.2), BRASS * 0.95, 1.5, gloss=0.5)
    for side in (-1.0, 1.0):
        s.part(s.ellipse(14.0 * side, -92.0, 4.0, 6.0), BRASS, 2.6, gloss=0.6, metal=True)
        s.part(s.ellipse(14.4 * side, -92.0, 2.2, 3.9), P.rgb(22, 38, 42), 2.0, gloss=0.9, occlude=0.0)
    s.part(s.ellipse(0.0, -87.5, 10.4, 10.4), BRASS * 1.05, 3.2, gloss=0.7, metal=True, occlude=0.45)
    s.part(s.ellipse(0.0, -87.5, 7.3, 7.3), P.rgb(20, 36, 40), 6.0, gloss=0.55, occlude=0.0)
    for off in (-2.6, 2.6):  # guard bars
        s.part(s.tube([(off, -94.6), (off, -80.4)], [0.75, 0.75]), BRASS * 0.95, 0.8, gloss=0.4,
               occlude=0.2)
    s.part(s.tube([(-4.8, -90.6), (-2.4, -93.0)], [0.9, 0.5]), P.rgb(190, 214, 214), 0.8, occlude=0.0)
    for i in range(8):
        a = (i + 0.5) / 8.0 * math.tau
        s.bolt(8.9 * math.cos(a), -87.5 + 8.9 * math.sin(a), 1.05)
    s.part(s.box(0.0, -107.0, 3.6, 2.8, 1.2), BRASS, 2.0, gloss=0.6, metal=True)
    s.part(s.ellipse(0.0, -109.3, 5.0, 1.9), BRASS * 1.1, 1.8, gloss=0.8)


def paint_diver(cv: P.Canvas, noise: P.Noise, terrain: Terrain, pal: Palette) -> None:
    """Rocky base, the figure and moss tufts, straight into the terrain canvas."""
    rng = noise.rng
    fx, fy = C.DIVER_BASE
    scale_y = C.DIVER_HEIGHT / 112.0

    swin = P.window(fx - 60, fy - 14, fx + 70, fy + 20)
    sx, sy = P.grid(swin)
    d = np.sqrt(((sx - fx - 5) / 46.0) ** 2 + ((sy - fy - 3) / 11.0) ** 2)
    shade = (0.48 * P.clip01((1.45 - d) / 0.8)).astype(np.float32)
    cv.over(swin, np.zeros(shade.shape + (3,), np.float32), shade)

    base = [(fx - 30, fy + 8), (fx - 27, fy - 1), (fx - 13, fy - 4), (fx + 6, fy - 2),
            (fx + 24, fy - 5), (fx + 31, fy + 2), (fx + 28, fy + 10)]
    _stone(cv, noise, base, pal, pal.rock * 0.95, pal.rock * P.rgb(1.2, 1.05, 0.9), veins=0.0,
           seed_off=77.0, wet=0.16)

    sculpt = _Sculpt(noise)
    _figure(sculpt)
    color, alpha = sculpt.downsample()
    # Soften the hard silhouette: a ~1 px feather, premultiplied so the colour does not bleed.
    soft = P.box_blur(alpha, 1, 1)
    alpha = np.where(alpha > 0.97, alpha, np.minimum(soft * 1.1, 1.0) * 0.88).astype(np.float32)
    x0 = int(fx - HALF_W)
    y0 = int(fy - 1 - TOP * scale_y)
    win = (slice(y0, y0 + alpha.shape[0]), slice(x0, x0 + alpha.shape[1]))
    # Contrast and tint of a painted resin ornament seen through the water.
    y = np.arange(y0, y0 + alpha.shape[0], dtype=np.float32)[:, None]
    grain = 0.93 + 0.14 * rng.random(alpha.shape, dtype=np.float32)
    color = color * (grain * (1.14 - 0.24 * P.clip01((y - (fy - 100.0)) / 100.0)))[:, :, None]
    color = underwater(color * pal.tint, y, 0.12)
    # Tint 10-18 % towards the water, more towards the feet (tank haze).
    haze = (0.05 + 0.08 * P.clip01((y - (fy - 100.0)) / 100.0))
    color = P.mix(color, P.rgb(60, 110, 110), np.broadcast_to(haze, color.shape[:2]))
    cv.over(win, color.astype(np.float32), alpha)

    # Grit banked over the base and moss tufts on stone and boots.
    for _ in range(34):
        px = fx + float(rng.uniform(-36, 36))
        py = fy + float(rng.uniform(3, 11))
        r = float(rng.uniform(1.4, 3.4))
        c = pal.sand * float(rng.uniform(0.55, 0.95))
        P.clump(cv, noise, px, py, r, r * 0.65, c.astype(np.float32), rough=0.25, shadow=0.25, fuzz=0.3)
    for dx, dy, count, spread in ((-24, -2, 12, 6.0), (24, -3, 9, 5.0), (-6, 2, 5, 5.0), (16, -1, 4, 3.0)):
        for _ in range(count):
            px = fx + dx + float(rng.normal(0, spread))
            py = fy + dy + float(rng.normal(0, 1.8))
            r = float(rng.uniform(1.8, 4.2))
            c = underwater((pal.moss * float(rng.uniform(0.7, 1.25)) * pal.tint)[None, None, :],
                           np.float32(py)[None, None], 0.16)[0, 0]
            P.clump(cv, noise, px, py, r, r * 0.75, c.astype(np.float32), rough=0.6, shadow=0.2,
                    fuzz=0.7)
