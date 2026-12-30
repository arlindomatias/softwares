"""Red starfish seen from above: five slender, slightly curled arms covered with small knobs."""

from __future__ import annotations

import math

import numpy as np
import pygame

from aquarium.core.species import Species

from .paint import Canvas, Noise, blend, smoothstep
from .shade import relief

ARM = 0.53                   # length of an arm, share of the span
_WIDTH = ((0.0, 0.120), (0.16, 0.092), (0.40, 0.064), (0.70, 0.047), (0.90, 0.034), (1.0, 0.014))   # half width


def _arm(k: int, phase: float) -> list[tuple[float, float, float]]:
    """Centre line of an arm: (x, y, half width); the tips lift and curl a little while it walks."""
    angle = -math.pi / 2 + k * math.tau / 5 + 0.07 * math.sin(k * 2.4)
    curl = 0.30 * math.sin(k * 1.9 + 0.7) + 0.13 * math.sin(phase + k * math.tau / 5 * 2)
    x, y, out = 0.5, 0.0, []
    n = 22
    for i in range(n + 1):
        t = i / n
        out.append((x, y, float(np.interp(t, *zip(*_WIDTH)))))
        a = angle + curl * t * t
        x, y = x + math.cos(a) * ARM / n, y + math.sin(a) * ARM / n
    return out


def render_star(sp: Species, frame: int, n_frames: int, out_len: float, ss: int, noise: Noise) -> pygame.Surface:
    c = Canvas(out_len, ss, (1.24, 1.24))
    colors = sp.colors
    arms = [_arm(k, math.tau * frame / n_frames) for k in range(5)]
    outline: list[tuple[float, float]] = []
    for arm in arms:
        left, right = [], []
        for (ax, ay, w), (bx, by, _) in zip(arm[5:], arm[6:] + [(2 * arm[-1][0] - arm[-2][0], 2 * arm[-1][1] - arm[-2][1], 0)]):
            d = math.hypot(bx - ax, by - ay) or 1.0
            nx, ny = (by - ay) / d, -(bx - ax) / d
            left.append((ax + nx * w, ay + ny * w))
            right.append((ax - nx * w, ay - ny * w))
        outline += left + right[::-1]
    mask, lit, rim = relief(c, outline, soft=0.030)
    ridge = np.zeros_like(mask)                 # height along the middle of every arm
    for arm in arms:
        ridge = np.maximum(ridge, c.lines([[p[:2] for p in arm]], 0.055, soft=0.012, taper=0.35))
    grain = noise(c.U, c.Y, 40.0, 3)
    col = np.broadcast_to(np.array(colors["body"], np.float32), (c.h, c.w, 3))
    col = blend(col, colors["dark"], smoothstep(0.35, 1.0, rim) * 0.60)
    col = blend(col, colors["light"], ridge * 0.30 + smoothstep(0.55, 0.85, grain) * 0.18)
    col = col * lit[..., None]
    c.over(col, mask)
    # Rows of rounded knobs with a lit top and a shadow below, as on the living animal.
    rng = np.random.default_rng(77)
    for arm in arms:
        for i, (x, y, w) in enumerate(arm[1:-1]):
            ax, ay = arm[i + 2][0] - arm[i][0], arm[i + 2][1] - arm[i][1]
            d = math.hypot(ax, ay) or 1.0
            for side in ((-0.62, 0.0, 0.62) if w > 0.05 else (-0.42, 0.42)):
                s = side + rng.uniform(-0.12, 0.12)
                q = (x + ay / d * w * s, y - ax / d * w * s)
                r = 0.0085 + 0.0035 * rng.random()
                c.over(colors["dark"], c.ellipse((q[0] + 0.002, q[1] + 0.005), r * 1.2, r * 1.2, 0.8) * mask * 0.45)
                c.over(colors["light"], c.ellipse(q, r, r, 0.7) * mask * 0.72)
    c.over((250, 214, 190), c.ellipse((0.487, -0.030), 0.050, 0.030, 1.2) * mask * 0.20)
    return c.surface()
