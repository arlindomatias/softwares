"""Relief rendering for marine rock and sunken wood: height fields lit like the corals.

Heights are in screen pixels towards the viewer. Fields are sampled ``SS`` times per pixel.
"""

from __future__ import annotations

import numpy as np

from . import hardscape_paint as P

F = np.float32
SS = 2
# Lamp from above, slightly left and in front: the direction the corals use, y down.
KEY = np.array([-0.26, -0.86, 0.44], F)
KEY /= np.linalg.norm(KEY)
LAMP = np.array([1.30, 1.20, 1.07], F)
SKY = np.array([0.40, 0.48, 0.62], F)


def lin(rgb) -> np.ndarray:
    return (np.asarray(rgb, F) / 255) ** F(2.2)


def up(a: np.ndarray, f: int, shape: tuple[int, int]) -> np.ndarray:
    """Bilinear enlargement of a field sampled once per ``f`` cells."""
    for ax, n in enumerate(shape):
        t = np.clip((np.arange(n, dtype=F) + 0.5) / f - 0.5, 0, a.shape[ax] - 1)
        i = np.minimum(t.astype(int), max(0, a.shape[ax] - 2))
        w = (t - i).astype(F)
        w = w[:, None] if ax == 0 else w[None, :]
        lo = a.take(i, ax)
        a = lo + (a.take(np.minimum(i + 1, a.shape[ax] - 1), ax) - lo) * w
    return a


def down(a: np.ndarray, f: int) -> np.ndarray:
    """Mean over f by f cells (edges padded)."""
    h, w = a.shape[:2]
    pad = [(0, -h % f), (0, -w % f)] + [(0, 0)] * (a.ndim - 2)
    a = np.pad(a, pad, mode="edge")
    s = (a.shape[0] // f, f, a.shape[1] // f, f) + a.shape[2:]
    return a.reshape(s).mean((1, 3), dtype=F)


def soften(a: np.ndarray, radius: float) -> np.ndarray:
    """Blur by ``radius`` screen pixels; wide blurs run on a reduced copy."""
    r = radius * SS
    f = 4 if r >= 16 else 2 if r >= 6 else 1
    if f == 1:
        return P.box_blur(a, max(1, round(r / 1.6)), 2)
    return up(P.box_blur(down(a, f), max(1, round(r / f / 1.6)), 2), f, a.shape)


class Patch:
    """A window of the screen sampled ``ss`` times per pixel."""

    def __init__(self, win: P.Window, ss: int = SS) -> None:
        self.win = win
        self.ss = ss
        ys, xs = win
        self.shape = ((ys.stop - ys.start) * ss, (xs.stop - xs.start) * ss)
        self.x = ((np.arange(self.shape[1], dtype=F) + 0.5) / ss + xs.start - 0.5)[None, :]
        self.y = ((np.arange(self.shape[0], dtype=F) + 0.5) / ss + ys.start - 0.5)[:, None]

    def sub(self, x0: float, y0: float, x1: float, y1: float) -> tuple[slice, slice]:
        """Index window of a screen rectangle."""
        ys, xs = self.win
        a = [int((v - o) * SS) for v, o in ((y0, ys.start), (y1, ys.start), (x0, xs.start), (x1, xs.start))]
        h, w = self.shape
        a = [min(max(v, 0), n) for v, n in zip(a, (h, h, w, w))]
        return slice(a[0], a[1]), slice(a[2], a[3])

    def fbm(self, noise: P.Noise, cell: float, octaves: int = 3, offset: float = 0.0,
            gain: float = 0.55, win: tuple[slice, slice] | None = None) -> np.ndarray:
        """Fractal noise in 0..1; broad octaves are sampled coarsely and enlarged."""
        x, y = (self.x, self.y) if win is None else (self.x[:, win[1]], self.y[win[0]])
        shape = (y.shape[0], x.shape[1])
        sums: dict[int, np.ndarray] = {}
        amp, total = 1.0, 0.0
        for i in range(octaves):
            size = cell / 2 ** i * self.ss / SS
            f = 8 if size >= 32 else 4 if size >= 12 else 2 if size >= 4 else 1
            f = min(f, *shape)
            xs, ys = (a[:, :a.shape[1] // f * f] if a.shape[0] == 1 else a[:a.shape[0] // f * f] for a in (x, y))
            xs, ys = xs.reshape(-1, f).mean(1)[None, :], ys.reshape(-1, f).mean(1)[:, None]
            shift = offset + 37.7 * i
            layer = noise.at(*np.broadcast_arrays(xs * 2 ** i / cell + shift, ys * 2 ** i / cell + shift * 1.31)) * F(amp)
            sums[f] = sums[f] + layer if f in sums else layer
            total += amp
            amp *= gain
        out = 0.0
        for f, a in sums.items():
            out = out + (up(a, f, shape) if f > 1 else a)
        return (out / F(total)).astype(F)

    def over(self, cv: P.Canvas, col: np.ndarray, alpha: np.ndarray) -> None:
        """Reduce to screen pixels and composite."""
        a = down(alpha.astype(F), SS)
        c = down(col * alpha[..., None], SS) / np.maximum(a, 1e-3)[..., None]
        cv.over(self.win, c, a)


def _shift(a: np.ndarray, dy: int, dx: int) -> np.ndarray:
    h, w = a.shape
    return a.take(np.clip(np.arange(h) + dy, 0, h - 1), 0).take(np.clip(np.arange(w) + dx, 0, w - 1), 1)


def cast(z: np.ndarray, reach: float = 90.0) -> np.ndarray:
    """Soft shadow (0..1) a height field throws on itself."""
    flat = float(np.hypot(KEY[0], KEY[1]))
    ux, uy, rise = KEY[0] / flat, KEY[1] / flat, KEY[2] / flat
    small = down(z, 4)
    near, far = np.zeros(z.shape, F), np.zeros(small.shape, F)
    for t in (1.5, 3.0, 5.0, 8.0, 12.0, 17.0, 24.0, 33.0, 45.0, 60.0, 78.0, 100.0):
        if t > reach:
            break
        fine = t < 11
        src, step = (z, SS) if fine else (small, SS / 4)
        gap = _shift(src, round(uy * t * step), round(ux * t * step)) - src - rise * t
        occ = P.clip01(gap / (1.0 + 0.22 * t))
        if fine:
            np.maximum(near, occ, out=near)
        else:
            np.maximum(far, occ, out=far)
    far = up(P.box_blur(far, 1, 2), 4, z.shape)
    return np.maximum(P.box_blur(near, 1, 1), far)


def light(z: np.ndarray, reach: float = 90.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(lamp, sky, slope up) of a height field, all about 0..1."""
    gy, gx = np.gradient(z)
    gx, gy = gx * SS, gy * SS
    steep = np.sqrt(gx * gx + gy * gy)
    keep = 1 / (1 + steep * 0.30)          # soft skin: pits never flash like metal
    gx, gy = gx * keep, gy * keep
    inv = 1 / np.sqrt(gx * gx + gy * gy + 1)
    c = (-gx * KEY[0] - gy * KEY[1] + KEY[2]) * inv
    lamp = P.clip01((c + 0.3) / 1.3) ** F(1.3) * (1 - 0.86 * cast(z, reach))
    ao = np.ones(z.shape, F)
    for r, k in ((2.0, 0.16), (6.0, 0.24), (17.0, 0.34), (42.0, 0.34)):
        hollow = (soften(z, r) - z) / (r * 0.75)
        ao *= 1 - k * P.clip01(hollow) * 1.5
    upward = gy * inv                      # 1 on faces that look at the lamp
    sky = ao * (0.62 + 0.38 * np.clip(upward, -1, 1))
    return lamp * (0.45 + 0.55 * ao), sky, upward


def develop(albedo: np.ndarray, lamp: np.ndarray, sky: np.ndarray, gain: float = 1.0) -> np.ndarray:
    """Linear albedo and light to screen colour 0..255, with a soft shoulder."""
    e = lamp[..., None] * LAMP + sky[..., None] * SKY + F(0.035)
    c = albedo * e * F(gain)
    c = c / (1 + 0.42 * c)
    return np.clip(c, 0, 1) ** F(1 / 2.2) * 255
