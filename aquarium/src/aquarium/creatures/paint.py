"""Small numpy painting toolkit used to pre-render the creature sprites.

A :class:`Canvas` holds premultiplied RGB plus alpha at a supersampled
resolution. All coordinates given to it are *body units*: ``u`` runs along the
animal (0 = tail base, 1 = snout) and ``y`` is relative to the body axis,
positive down, both measured in body lengths.
"""

from __future__ import annotations

import math
from typing import Callable, Sequence

import numpy as np
import pygame

Point = tuple[float, float]
RGBf = Sequence[float]


def bbox(mask: np.ndarray) -> tuple[slice, slice] | None:
    """Smallest row/column slices holding the visible part of a mask."""
    seen = mask > 0.002
    rows = seen.any(axis=1)
    if not rows.any():
        return None
    cols = seen.any(axis=0)
    return (slice(int(rows.argmax()), len(rows) - int(rows[::-1].argmax())),
            slice(int(cols.argmax()), len(cols) - int(cols[::-1].argmax())))


def smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    """Hermite step from 0 (at ``e0``) to 1 (at ``e1``); ``e0 > e1`` reverses it."""
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def blend(base: np.ndarray, color: RGBf | np.ndarray, t: np.ndarray) -> np.ndarray:
    """Mix an (h, w, 3) colour field toward ``color`` by the weight field ``t``."""
    return base + (np.asarray(color, dtype=np.float32) - base) * t[..., None]


def curve(points: Sequence[Point], u: np.ndarray) -> np.ndarray:
    """Monotone cubic interpolation of ``(u, value)`` control points."""
    x = np.array([p[0] for p in points], dtype=np.float32)
    v = np.array([p[1] for p in points], dtype=np.float32)
    h = np.diff(x)
    d = np.diff(v) / h
    m = np.zeros_like(v)
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(v) - 1):
        if d[i - 1] * d[i] > 0:
            m[i] = 2.0 / (1.0 / d[i - 1] + 1.0 / d[i])
    uu = np.clip(u, x[0], x[-1])
    i = np.clip(np.searchsorted(x, uu, side="right") - 1, 0, len(h) - 1)
    t = (uu - x[i]) / h[i]
    t2, t3 = t * t, t * t * t
    return ((2 * t3 - 3 * t2 + 1) * v[i] + (t3 - 2 * t2 + t) * h[i] * m[i]
            + (-2 * t3 + 3 * t2) * v[i + 1] + (t3 - t2) * h[i] * m[i + 1])


def spline(points: Sequence[Point], steps: int = 8) -> list[Point]:
    """Catmull-Rom through ``points``; repeat a point to make a sharp corner."""
    p = [points[0], *points, points[-1]]
    out: list[Point] = []
    for i in range(1, len(p) - 2):
        for s in range(steps):
            t = s / steps
            t2, t3 = t * t, t * t * t
            out.append(tuple(
                0.5 * (2 * p[i][k] + (p[i + 1][k] - p[i - 1][k]) * t
                       + (2 * p[i - 1][k] - 5 * p[i][k] + 4 * p[i + 1][k] - p[i + 2][k]) * t2
                       + (3 * p[i][k] - p[i - 1][k] - 3 * p[i + 1][k] + p[i + 2][k]) * t3)
                for k in (0, 1)))
    out.append(points[-1])
    return out


def resample(points: Sequence[Point], n: int) -> list[Point]:
    """``n`` points evenly spaced along a polyline."""
    xy = np.array(points, dtype=np.float32)
    seg = np.hypot(*np.diff(xy, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    at = np.linspace(0.0, s[-1], n)
    return list(zip(np.interp(at, s, xy[:, 0]).tolist(), np.interp(at, s, xy[:, 1]).tolist()))


class Noise:
    """Smooth value noise over body coordinates (fixed pattern, frame independent)."""

    def __init__(self, seed: int) -> None:
        self.grid = np.random.default_rng(seed).random((64, 64)).astype(np.float32)

    def __call__(self, u: np.ndarray, y: np.ndarray, freq: float, salt: int = 0) -> np.ndarray:
        x = u * freq + salt * 17.3
        z = y * freq + salt * 31.7
        ix, iz = np.floor(x).astype(np.int32), np.floor(z).astype(np.int32)
        fx, fz = x - ix, z - iz
        fx, fz = fx * fx * (3 - 2 * fx), fz * fz * (3 - 2 * fz)
        g = self.grid
        a, b = g[ix & 63, iz & 63], g[(ix + 1) & 63, iz & 63]
        c, d = g[ix & 63, (iz + 1) & 63], g[(ix + 1) & 63, (iz + 1) & 63]
        return (a + (b - a) * fx) * (1 - fz) + (c + (d - c) * fx) * fz


class Canvas:
    """Supersampled drawing surface in body units with premultiplied colour."""

    def __init__(self, out_len: float, ss: int, extent: tuple[float, float],
                 wave: Callable[[np.ndarray], np.ndarray] | None = None,
                 fore: float = 1.0) -> None:
        """``out_len`` is the body length in output px, ``extent`` the canvas size in
        body lengths, ``wave`` the vertical bend of the spine and ``fore`` the
        foreshortening of everything behind the tail base."""
        self.ss = ss
        self.L = out_len * ss
        self.out_w = int(math.ceil(out_len * extent[0] / 2.0)) * 2
        self.out_h = int(math.ceil(out_len * extent[1] / 2.0)) * 2
        self.w, self.h = self.out_w * ss, self.out_h * ss
        self.wave = wave or (lambda u: np.zeros_like(u))
        self.fore = fore
        self.rgb = np.zeros((self.h, self.w, 3), dtype=np.float32)
        self.a = np.zeros((self.h, self.w), dtype=np.float32)
        xs = (np.arange(self.w, dtype=np.float32) + 0.5 - self.w / 2) / self.L + 0.5
        u = np.where(xs < 0, xs / fore, xs)
        ys = (np.arange(self.h, dtype=np.float32) + 0.5 - self.h / 2) / self.L
        self.U = np.broadcast_to(u, (self.h, self.w))
        self.Y = ys[:, None] - self.wave(u)[None, :]

    # ------------------------------------------------------------- geometry
    def px(self, pts: Sequence[Point]) -> list[Point]:
        """Body units to canvas pixels, following the spine wave."""
        u = np.array([p[0] for p in pts], dtype=np.float32)
        y = np.array([p[1] for p in pts], dtype=np.float32) + self.wave(u)
        x = np.where(u < 0, u * self.fore, u)
        return list(zip(((x - 0.5) * self.L + self.w / 2).tolist(),
                        (y * self.L + self.h / 2).tolist()))

    # ---------------------------------------------------------------- masks
    def _raster(self, shapes: list[list[Point]], pad: float,
                draw: Callable[[pygame.Surface, list[list[Point]]], None],
                soft: float) -> np.ndarray:
        """Run ``draw`` on a surface just big enough for the pixel-space ``shapes``."""
        out = np.zeros((self.h, self.w), dtype=np.float32)
        r = int(round(soft * self.L))
        margin = pad + 2 * r + 2
        xs = [q[0] for s in shapes for q in s]
        ys = [q[1] for s in shapes for q in s]
        x0, x1 = max(0, int(min(xs) - margin)), min(self.w, int(max(xs) + margin) + 1)
        y0, y1 = max(0, int(min(ys) - margin)), min(self.h, int(max(ys) + margin) + 1)
        if x1 <= x0 or y1 <= y0:
            return out
        surf = pygame.Surface((x1 - x0, y1 - y0), 0, 24)
        draw(surf, [[(x - x0, y - y0) for x, y in s] for s in shapes])
        if r >= 1:
            surf = pygame.transform.gaussian_blur(surf, r)
        out[y0:y1, x0:x1] = pygame.surfarray.pixels_red(surf).T * np.float32(1.0 / 255.0)
        return out

    def poly(self, pts: Sequence[Point], soft: float = 0.0) -> np.ndarray:
        """Coverage mask of a polygon; ``soft`` is a blur radius in body lengths."""
        def draw(surf: pygame.Surface, shapes: list[list[Point]]) -> None:
            pygame.draw.polygon(surf, (255, 255, 255), shapes[0])
        return self._raster([self.px(pts)], 0, draw, soft)

    def lines(self, polylines: Sequence[Sequence[Point]], width: float,
              soft: float = 0.0, taper: float = 1.0) -> np.ndarray:
        """Mask of thick polylines; ``width`` in body lengths, ``taper`` = end/start."""
        def draw(surf: pygame.Surface, shapes: list[list[Point]]) -> None:
            for pts in shapes:
                n = len(pts) - 1
                for i, (a, b) in enumerate(zip(pts, pts[1:])):
                    k = 1.0 + (taper - 1.0) * (i / max(1, n - 1))
                    wd = max(1, int(round(width * k * self.L)))
                    pygame.draw.line(surf, (255, 255, 255), a, b, wd)
                    if wd > 2:
                        pygame.draw.circle(surf, (255, 255, 255), b, wd / 2)
        return self._raster([self.px(line) for line in polylines], width * self.L, draw, soft)

    def ellipse(self, c: Point, rx: float, ry: float, edge: float = 0.0) -> np.ndarray:
        """Analytic ellipse mask; ``edge`` is the soft border as a fraction of radius."""
        e = max(edge, 1.0 / (self.L * min(rx, ry)))
        reach = 1.0 + e
        cx, cy = self.px([c])[0]
        x0, x1 = max(0, int(cx - rx * reach * self.L) - 1), min(self.w, int(cx + rx * reach * self.L) + 2)
        y0, y1 = max(0, int(cy - ry * reach * self.L) - 2), min(self.h, int(cy + ry * reach * self.L) + 3)
        out = np.zeros((self.h, self.w), dtype=np.float32)
        box = (slice(y0, y1), slice(x0, x1))
        d = np.hypot((self.U[box] - c[0]) / rx, (self.Y[box] - c[1]) / ry)
        out[box] = smoothstep(1.0 + e * 0.5, 1.0 - e * 0.5, d)
        return out

    # ---------------------------------------------------------- compositing
    def over(self, color: RGBf | np.ndarray, alpha: np.ndarray | float,
             box: tuple[slice, slice] | None = None) -> None:
        """Alpha-composite a flat colour or colour field over the canvas.

        With ``box`` the colour and alpha arrays cover only that region."""
        if box is None:
            al = np.broadcast_to(np.asarray(alpha, dtype=np.float32), self.a.shape)
            box = bbox(al)
            if box is None:
                return
            al = al[box]
            c = np.asarray(color, dtype=np.float32)
            if c.ndim == 3:
                c = c[box]
        else:
            al, c = alpha, np.asarray(color, dtype=np.float32)
        al = np.clip(al, 0.0, 1.0).astype(np.float32)
        rest = 1.0 - al
        self.rgb[box] = c * al[..., None] + self.rgb[box] * rest[..., None]
        self.a[box] = al + self.a[box] * rest

    def surface(self) -> pygame.Surface:
        """Box-filter down to output size as a premultiplied-alpha Surface."""
        s, h, w = self.ss, self.out_h, self.out_w
        rgb = self.rgb.reshape(h, s, w, s, 3).mean(axis=(1, 3))
        a = self.a.reshape(h, s, w, s).mean(axis=(1, 3))
        # SRCALPHA gives pygame's native channel order, which has the fast blitters.
        out = pygame.Surface((w, h), pygame.SRCALPHA)
        alpha = np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8)
        pygame.surfarray.pixels_alpha(out)[...] = alpha.T
        colour = np.minimum(np.clip(rgb + 0.5, 0, 255).astype(np.uint8), alpha[..., None])
        pygame.surfarray.pixels3d(out)[...] = colour.swapaxes(0, 1)
        return out
