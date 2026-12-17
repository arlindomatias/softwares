"""Zebra nerite snail (side view, facing right, crawling on its foot)."""

from __future__ import annotations

import math

import numpy as np
import pygame

from aquarium.core.species import Species

from .paint import Canvas, Noise, blend, smoothstep, spline
from .shade import paint_part, relief, smooth_grad

TAU = 2.0 * math.pi
EXTENT = (1.45, 1.0)

_FOOT = [(-0.04, 0.30), (0.02, 0.40), (0.45, 0.43), (0.85, 0.42), (0.99, 0.39), (1.05, 0.32),
         (1.04, 0.22), (0.96, 0.14), (0.70, 0.08), (0.30, 0.08), (0.02, 0.16)]
_SHELL = [(0.02, 0.30), (0.01, 0.12), (0.07, -0.06), (0.20, -0.20), (0.38, -0.26), (0.55, -0.22),
          (0.70, -0.10), (0.80, 0.06), (0.83, 0.22), (0.78, 0.32), (0.55, 0.35), (0.25, 0.35)]


def render_snail(sp: Species, frame: int, n_frames: int, out_len: float, ss: int,
                 noise: Noise) -> pygame.Surface:
    """One premultiplied frame; foot ripples and the tentacles sway with the phase."""
    ph = TAU * frame / n_frames
    c = Canvas(out_len, ss, EXTENT)
    U, Y = c.U, c.Y
    foot_c = np.array(sp.colors["foot"], dtype=np.float32)
    shell_c = np.array(sp.colors["shell"], dtype=np.float32)
    stripe_c = np.array(sp.colors["stripe"], dtype=np.float32)
    tent_c = np.array(sp.colors["tentacle"], dtype=np.float32)

    # Tentacles first (behind the head).
    for k, (x0, y0, dx, dy) in enumerate(((1.00, 0.20, 0.17, -0.10), (0.97, 0.24, 0.20, 0.01))):
        sw = 0.025 * math.sin(ph + k * 1.7)
        pts = spline([(x0, y0), (x0 + dx * 0.55, y0 + dy * 0.6 - 0.02 + sw), (x0 + dx, y0 + dy + sw * 1.4)])
        c.over(tent_c * (0.85 if k else 1.0), c.lines([pts], 0.040, taper=0.45) * 0.97)
    ex, ey = 1.075 + 0.008 * math.sin(ph), 0.10
    c.over((24, 22, 20), c.ellipse((ex + 0.065, ey + 0.015), 0.022, 0.022, 0.2))

    # Foot: sole ripples along its length.
    ripple = 0.5 + 0.5 * np.sin(U * 26.0 - ph * 2.0)
    mott = noise(U, Y, 30.0, 3)
    field = blend(np.broadcast_to(foot_c, (c.h, c.w, 3)), foot_c * 0.74, smoothstep(0.5, 0.85, mott) * 0.25)
    field = blend(field, (222, 214, 196), ripple * smoothstep(0.30, 0.40, Y) * 0.16)
    field = blend(field, foot_c * 0.70, smoothstep(0.17, 0.30, Y) * 0.0)
    paint_part(c, spline(_FOOT, 6), foot_c, soft=0.07, field=field, spec=0.18)
    # Head bulge with the mouth lobe.
    paint_part(c, spline([(0.84, 0.32), (0.88, 0.18), (0.98, 0.14), (1.06, 0.19), (1.08, 0.29), (1.02, 0.35)], 6),
               foot_c * 1.04, soft=0.05, spec=0.15)
    c.over((92, 84, 70), c.lines([spline([(1.00, 0.27), (1.05, 0.29)])], 0.012) * 0.55)

    # Shell: olive-gold dome with curved black zebra bands radiating from the apex.
    shell_pts = spline(_SHELL, 6)
    mask, lit, rim = relief(c, shell_pts, soft=0.10)
    ax, ay = 0.28, -0.22                      # apex
    ang = np.arctan2(Y - ay, U - ax)
    rad = np.hypot(U - ax, Y - ay)
    warp = (noise(U, Y, 9.0, 4) - 0.5) * 1.6
    bands = np.sin(ang * 17.0 + rad * 11.0 + warp * 1.4)
    zebra = smoothstep(0.30, 0.75, bands)
    zebra *= smoothstep(0.02, 0.10, rad)
    col = blend(np.broadcast_to(shell_c, (c.h, c.w, 3)), shell_c * 0.72, smoothstep(0.4, 0.8, noise(U, Y, 22.0, 5)) * 0.5)
    col = blend(col, (226, 196, 96), np.exp(-((rad - 0.36) / 0.20) ** 2) * 0.28)
    col = blend(col, stripe_c, zebra * 0.93)
    # Suture of the last whorl and the pale lip near the aperture.
    suture = np.exp(-((rad - 0.43 - 0.05 * np.sin(ang * 2.0)) / 0.011) ** 2)
    col = blend(col, (20, 18, 14), suture * 0.45)
    col = col * lit[..., None]
    lip = c.ellipse((0.50, 0.35), 0.33, 0.045, 1.0)
    col = blend(col, (216, 204, 176), lip * 0.55)
    gy, gx = smooth_grad(c.poly(shell_pts, soft=0.10))
    s = np.clip((-gx * -0.38 - gy * -0.92) * 0.10 * c.L * 4.0, 0.0, 1.0) ** 2
    col = blend(col, (255, 250, 232), s * smoothstep(0.25, 0.8, c.poly(shell_pts, soft=0.10)) * 0.55)
    c.over(col, mask)
    # Wet contact shadow where the shell meets the foot.
    c.over((30, 26, 20), c.ellipse((0.42, 0.355), 0.40, 0.020, 1.0) * 0.32 * (U > 0.0))
    return c.surface()
