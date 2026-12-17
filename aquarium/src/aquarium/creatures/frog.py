"""Yellow-banded dart frog (Dendrobates leucomelas), side view facing right.

``variant``: 0 sitting (the throat breathes with the frame), 1 mid-hop with the legs stretched,
2 sitting with the tongue flicked out. Hands and feet are on the ground line ``GROUND``.
"""

from __future__ import annotations

import math

import numpy as np
import pygame

from aquarium.core.species import Species

from .crab import ell
from .paint import Canvas, Noise, Point, blend, smoothstep, spline
from .shade import paint_part, relief, smooth_grad

TAU = 2.0 * math.pi
EXTENT = (2.1, 0.90)
GROUND = 0.33

_BODY = [(0.02, 0.27), (-0.01, 0.12), (0.07, -0.05), (0.24, -0.15), (0.44, -0.18), (0.62, -0.17),
         (0.76, -0.14), (0.90, -0.09), (1.005, -0.01), (1.01, 0.06), (0.93, 0.13), (0.80, 0.19),
         (0.55, 0.25), (0.30, 0.29)]


def render_frog(sp: Species, frame: int, n_frames: int, out_len: float, ss: int,
                noise: Noise, variant: int = 0) -> pygame.Surface:
    ph = TAU * frame / n_frames
    c = Canvas(out_len, ss, EXTENT)
    U, Y = c.U, c.Y
    black = np.array(sp.colors["black"], dtype=np.float32) * 1.7
    yellow = np.array(sp.colors["yellow"], dtype=np.float32)
    breath = 0.5 + 0.5 * math.sin(ph)
    jump = variant == 1

    def skin(warp_scale: float = 1.0) -> np.ndarray:
        """Black ground with irregular yellow bands across the body and limbs."""
        w = (noise(U, Y, 10.0, 1) - 0.5) * 0.20 * warp_scale + (noise(U, Y, 24.0, 3) - 0.5) * 0.06
        t = U + w + (Y - 0.05) * 0.35
        band = np.maximum(smoothstep(0.80, 0.84, t) * smoothstep(1.2, 1.05, t),
                          smoothstep(0.35, 0.39, t) * smoothstep(0.62, 0.58, t))
        band = np.maximum(band, smoothstep(0.10, 0.06, t) * 0.9)
        dots = smoothstep(0.80, 0.86, noise(U, Y, 30.0, 4)) * (1.0 - band)
        base = blend(np.broadcast_to(black, (c.h, c.w, 3)), black * 1.6, smoothstep(0.5, 0.9, noise(U, Y, 18.0, 2)) * 0.5)
        col = blend(base, yellow, band)
        col = blend(col, yellow * 0.95, dots * 0.9 * smoothstep(0.3, -0.1, Y))
        col = blend(col, (220, 160, 24), smoothstep(0.55, 0.9, noise(U, Y, 15.0, 8)) * band * 0.35)
        return col

    def limb(pts: list[Point], width: float, taper: float = 0.6, tone: float = 1.0) -> None:
        field = skin(1.3) * tone
        line = spline(pts)
        mask = c.lines([line], width, taper=taper)
        h = c.lines([line], width, soft=width * 0.35, taper=taper)
        gy, gx = smooth_grad(h)
        lit = np.clip(0.9 + (gx * 0.38 + gy * 0.92) * -2.0 * width * 0.35 * c.L * 2.0, 0.55, 1.4)
        c.over(field * lit[..., None], mask)

    def toes(pos: Point, n: int, dirx: float, spread: float, size: float = 0.026) -> None:
        for k in range(n):
            a = (k - (n - 1) / 2.0) * spread
            tip = (pos[0] + dirx * 0.05 * math.cos(a), pos[1] + 0.05 * math.sin(a) * 0.8 + 0.01)
            c.over(black * 0.9, c.lines([[pos, tip]], 0.020, taper=0.8) * 0.95)
            c.over((236, 224, 140), c.ellipse(tip, size, size * 0.85, 0.4) * 0.9)

    # Far-side limbs, a touch darker.
    if jump:
        limb([(0.80, 0.10), (0.98, 0.17), (1.10, 0.16)], 0.050, 0.6, 0.72)
    else:
        limb([(0.76, 0.12), (0.80, 0.24), (0.88, GROUND - 0.02)], 0.050, 0.7, 0.72)

    # Body.
    pts = spline(_BODY, 6)
    field = skin()
    mask, lit, rim = relief(c, pts, soft=0.10)
    col = field * lit[..., None]
    gy, gx = smooth_grad(c.poly(pts, soft=0.10))
    s = np.clip((-gx * -0.38 - gy * -0.92) * 0.10 * c.L * 4.2, 0.0, 1.0) ** 2
    col = blend(col, (255, 255, 240), s * smoothstep(0.2, 0.7, c.poly(pts, soft=0.10)) * 0.60)
    # Belly and throat shade darker blue-black; throat pulses with the breath.
    col = blend(col, (26, 30, 52), smoothstep(0.10, 0.27, Y) * 0.55)
    c.over(col, mask)
    throat = c.ellipse((0.90, 0.145 + 0.01 * breath), 0.095 + 0.018 * breath, 0.055 + 0.012 * breath, 0.5) * mask
    c.over((60, 64, 92), throat * 0.35)
    # Mouth line, nostril and tympanum.
    c.over((10, 10, 12), c.lines([spline([(1.0, 0.075), (0.88, 0.115), (0.70, 0.118)])], 0.010, taper=0.4) * 0.8)
    c.over((12, 12, 14), c.ellipse((0.975, -0.008), 0.014, 0.010, 0.5) * 0.85)
    c.over((30, 26, 22), c.ellipse((0.665, -0.040), 0.036, 0.036, 0.4) * 0.55)

    # Eye: big, dark, wet.
    ex, ey = 0.81, -0.095
    c.over(black * 0.6, c.ellipse((ex, ey), 0.092, 0.092, 0.2) * 0.9)
    c.over((58, 40, 26), c.ellipse((ex + 0.006, ey), 0.075, 0.075, 0.25))
    c.over((6, 6, 8), c.ellipse((ex + 0.012, ey + 0.002), 0.057, 0.057, 0.15))
    c.over((196, 214, 226), c.ellipse((ex - 0.012, ey + 0.022), 0.034, 0.016, 0.8) * 0.28)
    c.over((255, 255, 252), c.ellipse((ex + 0.020, ey - 0.026), 0.017, 0.015, 0.4) * 0.97)

    # Near-side hind leg and arm.
    if jump:
        limb([(0.22, 0.04), (-0.05, 0.12), (-0.40, 0.24)], 0.13, 0.35)
        limb([(-0.40, 0.24), (-0.60, 0.32)], 0.040, 0.8)
        toes((-0.62, 0.33), 4, -1.0, 0.45)
        limb([(0.72, 0.10), (0.94, 0.18), (1.07, 0.14)], 0.060, 0.6)
        toes((1.08, 0.14), 4, 1.0, 0.45)
    else:
        thigh = spline([(0.08, 0.04), (0.20, -0.06), (0.40, -0.03), (0.54, 0.10), (0.54, 0.24), (0.38, 0.31), (0.16, 0.25), (0.07, 0.15)], 6)
        paint_part(c, thigh, black, soft=0.07, field=skin(1.1), spec=0.4)
        limb([(0.52, 0.20), (0.34, 0.285), (0.17, GROUND - 0.02)], 0.062, 0.7)
        limb([(0.17, GROUND - 0.02), (0.40, GROUND - 0.015), (0.60, GROUND - 0.015)], 0.040, 0.7)
        toes((0.60, GROUND - 0.015), 4, 1.0, 0.42)
        limb([(0.72, 0.10), (0.77, 0.23), (0.86, GROUND - 0.02)], 0.058, 0.7)
        toes((0.87, GROUND - 0.02), 4, 1.0, 0.45)
    if variant == 2:
        flick = [(1.0, 0.085), (1.22, 0.075), (1.42, 0.050 + 0.012 * math.sin(ph))]
        c.over((226, 110, 124), c.lines([spline(flick)], 0.034, taper=0.9) * 0.95)
        c.over((244, 150, 160), c.ellipse(flick[-1], 0.036, 0.030, 0.4) * 0.95)
    return c.surface()
