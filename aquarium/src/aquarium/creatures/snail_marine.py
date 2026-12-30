"""Trochus with a ridged conical shell and rippling foot."""

from __future__ import annotations

import math

import numpy as np
import pygame

from aquarium.core.species import Species

from .paint import Canvas, Noise, blend, smoothstep, spline
from .shade import paint_part, relief

_FOOT = [(-0.05, 0.29), (0.03, 0.36), (0.49, 0.38), (0.90, 0.37),
         (1.06, 0.32), (1.03, 0.23), (0.91, 0.18), (0.61, 0.15),
         (0.18, 0.15), (-0.03, 0.20)]
_SHELL = [(0.02, 0.22), (0.09, 0.07), (0.19, -0.12), (0.29, -0.29),
          (0.36, -0.43), (0.40, -0.47), (0.44, -0.43), (0.51, -0.29),
          (0.61, -0.11), (0.72, 0.06), (0.82, 0.23), (0.73, 0.28),
          (0.50, 0.30), (0.23, 0.29), (0.02, 0.22)]


def render_trochus(sp: Species, frame: int, n_frames: int, out_len: float, ss: int,
                   noise: Noise) -> pygame.Surface:
    """Paint shell whorls, mottling, tentacles, and the sole."""
    ph = 2.0 * math.pi * frame / n_frames
    c = Canvas(out_len, ss, (1.6, 1.16))
    U, Y = c.U, c.Y
    colors = sp.colors
    foot = np.array(colors["foot"], dtype=np.float32)
    tentacle = np.array(colors["tentacle"], dtype=np.float32)
    for k in range(2):
        sway = 0.025 * math.sin(ph + k * 1.8)
        points = [(0.94, 0.23 + k * 0.025), (1.08, 0.13 + k * 0.12 + sway),
                  (1.22, 0.06 + k * 0.23 + sway)]
        c.over(tentacle, c.lines([spline(points)], 0.027, taper=0.35) * 0.95)
    for i in range(5):
        u = 0.06 + i * 0.16
        tip = (u - 0.12, 0.25 + 0.018 * math.sin(ph + i))
        c.over(tentacle, c.lines([[(u, 0.27), tip]], 0.019, taper=0.3) * 0.8)
    ripple = 0.5 + 0.5 * np.sin(U * 32.0 - ph)
    field = blend(np.broadcast_to(foot, (c.h, c.w, 3)), (228, 220, 196),
                  ripple * smoothstep(0.22, 0.37, Y) * 0.28)
    paint_part(c, spline(_FOOT), foot, soft=0.045, spec=0.18, field=field)
    paint_part(c, spline([(0.81, 0.29), (0.87, 0.19), (0.98, 0.18),
                         (1.06, 0.23), (1.07, 0.29), (0.99, 0.33)]),
               foot, soft=0.035, spec=0.12)
    c.over(colors["eye"], c.ellipse((1.025, 0.217), 0.014, 0.014, 0.3))
    c.over((116, 103, 86), c.lines([[(1.01, 0.291), (1.06, 0.285)]], 0.009) * 0.65)

    shell = spline(_SHELL, 5)
    mask, lit, _ = relief(c, shell, soft=0.065)
    height = np.clip((Y + 0.47) / 0.76, 0.0, 1.0)
    radius = 0.035 + height * 0.39
    side = np.clip((U - 0.41) / radius, -1.0, 1.0)
    arc = 0.035 * (1.0 - side * side)
    whorl = (Y + 0.47 - arc) * 9.4
    ribs = 0.5 + 0.5 * np.cos(whorl * math.tau)
    pattern = np.sin(np.arcsin(side) * 10.0 + np.floor(whorl) * 1.7)
    mott = noise(U, Y, 23.0, 4)
    patches = smoothstep(0.20, 0.64, pattern + (mott - 0.5) * 1.4)
    col = np.broadcast_to(np.array(colors["shell"], dtype=np.float32), (c.h, c.w, 3))
    col = blend(col, colors["stripe"], patches * 0.84)
    col = blend(col, (220, 211, 184), smoothstep(0.63, 0.84, mott) * 0.55)
    col *= (0.83 + 0.17 * ribs)[..., None]
    suture = np.exp(-((whorl % 1.0 - 0.13) / 0.060) ** 2)
    col = blend(col, (91, 75, 66), suture * 0.62)
    col = blend(col, (223, 215, 192), np.exp(-((whorl % 1.0 - 0.27) / 0.075) ** 2) * 0.30)
    col *= (lit * (0.84 + 0.16 * np.sqrt(1.0 - side * side)))[..., None]
    col *= (1.0 - 0.22 * smoothstep(0.0, 0.30, Y) - 0.16 * smoothstep(0.35, 0.95, side))[..., None]
    col = blend(col, (255, 246, 226), np.exp(-((side + 0.48) / 0.20) ** 2) * smoothstep(-0.45, 0.0, Y) * 0.16)
    c.over(col, mask)
    c.over((224, 214, 188), c.lines([spline([(0.07, 0.235), (0.35, 0.275),
                                                          (0.63, 0.273), (0.77, 0.240)])],
                                  0.020) * mask * 0.65)
    c.over((63, 52, 42), c.ellipse((0.42, 0.302), 0.36, 0.018, 0.8) * 0.43)
    return c.surface()
