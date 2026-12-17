"""Shared shading helpers for the non-fish animals (snail, crab, frog).

Everything works in the body units of :class:`paint.Canvas`. Volume comes from the
gradient of a blurred coverage mask, so any outline gets a believable bulge.
"""

from __future__ import annotations

import numpy as np

from .paint import Canvas, Point, blend, smoothstep

def smooth_grad(h: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Gradient (gy, gx) of a coverage field, smoothed to hide the 8-bit banding of the blur."""
    gy, gx = np.gradient(h)
    k = np.array([1, 4, 6, 4, 1], dtype=np.float32) / 16.0
    out = []
    for g in (gy, gx):
        for ax in (0, 1):
            g = np.apply_along_axis(lambda v: np.convolve(v, k, mode="same"), ax, g)
        out.append(g.astype(np.float32))
    return out[0], out[1]


LIGHT = (-0.38, -0.92)       # unit-ish vector toward the lamp (up, slightly left)


def relief(c: Canvas, pts: list[Point], soft: float = 0.06,
           light: tuple[float, float] = LIGHT) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (mask, lit, rim) for the polygon ``pts``.

    ``lit`` is a brightness multiplier (about 0.55 .. 1.35), ``rim`` is 0..1 near the edge.
    """
    mask = c.poly(pts)
    h = c.poly(pts, soft=soft)
    gy, gx = smooth_grad(h)
    sigma = soft * c.L
    nx, ny = -gx * sigma * 2.2, -gy * sigma * 2.2
    facing = nx * light[0] + ny * light[1]
    inner = smoothstep(0.0, 0.55, h)
    lit = (0.86 + 0.95 * facing) * (0.60 + 0.40 * inner) + 0.10
    rim = 1.0 - inner
    return mask, np.clip(lit, 0.42, 1.45).astype(np.float32), rim.astype(np.float32)


def paint_part(c: Canvas, pts: list[Point], colour, soft: float = 0.06, alpha: float = 1.0,
               spec: float = 0.0, field: np.ndarray | None = None,
               light: tuple[float, float] = LIGHT) -> np.ndarray:
    """Fill a polygon with a lit colour (flat colour or an (h, w, 3) field); return its mask."""
    mask, lit, rim = relief(c, pts, soft, light)
    base = np.asarray(colour, dtype=np.float32)
    col = np.broadcast_to(base, (c.h, c.w, 3)) if base.ndim == 1 else base
    if field is not None:
        col = field
    col = col * lit[..., None]
    if spec > 0:
        # Wet highlight on the lit side.
        gy, gx = smooth_grad(c.poly(pts, soft=soft))
        s = np.clip((-gx * light[0] - gy * light[1]) * soft * c.L * 4.0, 0.0, 1.0)
        s = s * s * smoothstep(0.25, 0.8, c.poly(pts, soft=soft))
        col = blend(col, (250, 250, 244), np.clip(s * spec, 0, 1))
    c.over(col, mask * alpha)
    return mask
