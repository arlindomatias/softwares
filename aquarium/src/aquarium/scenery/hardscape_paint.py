"""Numpy painting toolkit for the hardscape (build time only).

Noise, cellular (Voronoi) patterns, heightfield lighting and a float RGBA
canvas with "over" compositing on bounding-box windows.

Owner: hardscape agent.
"""

from __future__ import annotations

import numpy as np
import pygame

from aquarium.core import config as C

W, H = C.WIDTH, C.HEIGHT

# Direction towards the lamp (screen coords: -y is up), normalised.
LIGHT = np.array([-0.30, -0.78, 0.55], dtype=np.float32)
LIGHT /= np.linalg.norm(LIGHT)

Window = tuple[slice, slice]


class Noise:
    """Smooth, seeded value noise sampled at arbitrary coordinates."""

    SIZE = 256

    def __init__(self, rng: np.random.Generator) -> None:
        self.rng = rng
        self.table = rng.random((self.SIZE, self.SIZE), dtype=np.float32)
        # Pre-sampled tiles for the many tiny blobs (cheap integer lookups).
        t = np.arange(self.SIZE, dtype=np.float32)
        self.soft_tile = self.at(t[None, :] * 0.55, t[:, None] * 0.55)
        self.grain_tile = self.at(t[None, :] * 0.93 + 11.0, t[:, None] * 0.93 + 5.0)

    def at(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """Noise in [0, 1] at lattice coordinates (one feature per unit).

        Plain pixel grids (rows of x, columns of y) take a much faster
        separable path.
        """
        x, y = np.broadcast_arrays(np.asarray(x, np.float32), np.asarray(y, np.float32))
        separable = x.ndim == 2 and x.strides[0] == 0 and y.strides[1] == 0
        if separable:
            x, y = x[:1], y[:, :1]
        fx, fy = np.floor(x), np.floor(y)
        xi = fx.astype(np.int32) & 255
        yi = fy.astype(np.int32) & 255
        tx, ty = x - fx, y - fy
        tx = tx * tx * (3.0 - 2.0 * tx)
        ty = ty * ty * (3.0 - 2.0 * ty)
        x1, y1 = (xi + 1) & 255, (yi + 1) & 255
        t = self.table
        if separable:
            rows0, rows1 = t.take(yi[:, 0], 0), t.take(y1[:, 0], 0)
            top = rows0.take(xi[0], 1)
            top += (rows0.take(x1[0], 1) - top) * tx
            bottom = rows1.take(xi[0], 1)
            bottom += (rows1.take(x1[0], 1) - bottom) * tx
        else:
            flat = t.ravel()
            r0, r1 = yi * self.SIZE, y1 * self.SIZE
            top = flat.take(r0 + xi)
            top += (flat.take(r0 + x1) - top) * tx
            bottom = flat.take(r1 + xi)
            bottom += (flat.take(r1 + x1) - bottom) * tx
        return top + (bottom - top) * ty

    def fbm(self, x: np.ndarray, y: np.ndarray, cell: float, octaves: int = 3,
            gain: float = 0.55, offset: float = 0.0) -> np.ndarray:
        """Fractal noise in [0, 1]; ``cell`` is the largest feature size in px.

        Large smooth fields are evaluated at half resolution and interpolated.
        """
        x, y = np.broadcast_arrays(np.asarray(x, np.float32), np.asarray(y, np.float32))
        if x.ndim == 2 and x.size > 60_000 and cell / 2.0 ** (octaves - 1) >= 8.0:
            coarse = self._octaves(x[::2, ::2], y[::2, ::2], cell, octaves, gain, offset)
            return _double(coarse, x.shape)
        return self._octaves(x, y, cell, octaves, gain, offset)

    def _octaves(self, x: np.ndarray, y: np.ndarray, cell: float, octaves: int,
                 gain: float, offset: float) -> np.ndarray:
        out = 0.0
        total = 0.0
        amp = 1.0
        for i in range(octaves):
            f = (2.0 ** i) / cell
            shift = offset + 37.7 * i
            out = out + amp * self.at(x * f + shift, y * f + shift * 1.31)
            total += amp
            amp *= gain
        return out / total


def _double(a: np.ndarray, shape: tuple[int, ...]) -> np.ndarray:
    """Linear 2x upsampling of a field sampled at every second pixel."""
    h, w = shape
    out = np.empty((h, w), np.float32)
    out[::2, ::2] = a
    n_odd = w // 2
    right = out[::2, 2::2]
    out[::2, 1:2 * right.shape[1] + 1:2] = (out[::2, 0:2 * right.shape[1]:2] + right) * 0.5
    if right.shape[1] < n_odd:
        out[::2, -1] = out[::2, -2]
    below = out[2::2]
    out[1:2 * below.shape[0] + 1:2] = (out[0:2 * below.shape[0]:2] + below) * 0.5
    if below.shape[0] < h // 2:
        out[-1] = out[-2]
    return out


def grid(win: Window) -> tuple[np.ndarray, np.ndarray]:
    """Broadcastable (x, y) pixel coordinates of a window."""
    ys, xs = win
    x = np.arange(xs.start, xs.stop, dtype=np.float32)[None, :]
    y = np.arange(ys.start, ys.stop, dtype=np.float32)[:, None]
    return x, y


def window(x0: float, y0: float, x1: float, y1: float) -> Window:
    """Screen-clipped array window covering the rectangle."""
    xa, xb = max(0, int(x0)), min(W, int(x1) + 1)
    ya, yb = max(0, int(y0)), min(H, int(y1) + 1)
    return slice(ya, max(ya, yb)), slice(xa, max(xa, xb))


def clip01(a):
    return np.clip(a, 0.0, 1.0)


def smoothstep(a, lo: float, hi: float):
    t = clip01((a - lo) / (hi - lo))
    return t * t * (3.0 - 2.0 * t)


def mix(a: np.ndarray, b, t) -> np.ndarray:
    """Blend colour arrays (..., 3) with a scalar or (...) weight."""
    t = np.asarray(t, np.float32)
    if t.ndim == 2:
        t = t[:, :, None]
    return a + (np.asarray(b, np.float32) - a) * t


def rgb(*c: float) -> np.ndarray:
    return np.array(c, dtype=np.float32)


def shade(height: np.ndarray, ambient: float = 0.48, diffuse: float = 0.85) -> np.ndarray:
    """Lambert lighting factor of a heightfield given in pixels."""
    gy, gx = np.gradient(height.astype(np.float32))
    lam = (-gx * LIGHT[0] - gy * LIGHT[1] + LIGHT[2]) / np.sqrt(gx * gx + gy * gy + 1.0)
    return ambient + diffuse * np.clip(lam, 0.0, 1.0)


def voronoi(wx: np.ndarray, wy: np.ndarray, seeds: np.ndarray, sx: float, sy: float,
            origin: tuple[int, int], margin: int = 24, weights: np.ndarray | None = None,
            step: int = 1):
    """Nearest (F1), second (F2) distance and cell id for warped coordinates.

    ``wx``/``wy`` are (h, w) warped pixel coordinates of a window starting at
    ``origin``; ``sx``/``sy`` are the typical cell width/height in px. Distances
    are returned in "px of the cell height". ``weights`` (px) enlarge some cells
    (additively weighted diagram, curved borders); ``step`` is the pixel pitch
    of the arrays.
    """
    h, w = wx.shape
    f1 = np.full((h, w), 1e9, np.float32)
    f2 = f1.copy()
    idx = np.zeros((h, w), np.int32)
    k = sy / sx
    rx, ry = int(sx * 2.0) + margin, int(sy * 2.0) + margin
    ox, oy = origin
    for i, (px, py) in enumerate(seeds):
        cx, cy = (int(px) - ox) // step, (int(py) - oy) // step
        x0, x1 = max(0, cx - rx // step), min(w, cx + rx // step)
        y0, y1 = max(0, cy - ry // step), min(h, cy + ry // step)
        if x0 >= x1 or y0 >= y1:
            continue
        win = (slice(y0, y1), slice(x0, x1))
        d = np.hypot((wx[win] - px) * k, wy[win] - py)
        if weights is not None:
            d -= weights[i]
        near = d < f1[win]
        f2[win] = np.where(near, f1[win], np.minimum(f2[win], d))
        idx[win] = np.where(near, i, idx[win])
        f1[win] = np.minimum(f1[win], d)
    return f1, f2, idx


def jittered_seeds(rng: np.random.Generator, x0: float, y0: float, x1: float, y1: float,
                   sx: float, sy: float) -> np.ndarray:
    """Staggered, jittered lattice of cell centres covering the rectangle."""
    out = []
    row = 0
    y = y0 - sy * 0.5
    while y < y1 + sy:
        x = x0 - sx + (row % 2) * sx * 0.5
        while x < x1 + sx:
            out.append((x + rng.uniform(-0.38, 0.38) * sx, y + rng.uniform(-0.38, 0.38) * sy))
            x += sx
        y += sy
        row += 1
    return np.array(out, np.float32)


class Canvas:
    """Float colour (H, W, 3) + coverage (H, W) painted back to front."""

    def __init__(self) -> None:
        self.color = np.zeros((H, W, 3), np.float32)
        self.alpha = np.zeros((H, W), np.float32)

    def over(self, win: Window, color: np.ndarray, alpha: np.ndarray) -> None:
        """Composite a straight-alpha patch on top of the canvas."""
        a = clip01(alpha).astype(np.float32)
        if a.size == 0:
            return
        below = self.alpha[win]
        out = a + below * (1.0 - a)
        # Weight of the new colour relative to the resulting coverage.
        wgt = np.where(out > 1e-4, a / np.maximum(out, 1e-4), 0.0)[:, :, None]
        dst = self.color[win]
        dst += (color - dst) * wgt
        self.alpha[win] = out

    def darken(self, win: Window, amount: np.ndarray) -> None:
        """Multiply already painted pixels by (1 - amount): shadows."""
        self.color[win] *= (1.0 - amount)[:, :, None]


def mask_surface(points, win: Window) -> np.ndarray:
    """Boolean mask of a polygon restricted to a window."""
    ys, xs = win
    surf = pygame.Surface((xs.stop - xs.start, ys.stop - ys.start))
    pygame.draw.polygon(surf, (255, 255, 255),
                        [(int(x) - xs.start, int(y) - ys.start) for x, y in points])
    return pygame.surfarray.array_red(surf).T > 0


def box_blur(a: np.ndarray, radius: int, passes: int = 2) -> np.ndarray:
    """Fast separable box blur of a 2-D float array (edge clamped)."""
    out = a.astype(np.float32)
    k = 2 * radius + 1
    for _ in range(passes):
        for axis in (0, 1):
            pad = [(radius + 1, radius) if ax == axis else (0, 0) for ax in (0, 1)]
            c = np.cumsum(np.pad(out, pad, mode="edge"), axis=axis, dtype=np.float64)
            n = out.shape[axis]
            hi = c.take(range(k, k + n), axis=axis)
            lo = c.take(range(0, n), axis=axis)
            out = ((hi - lo) / k).astype(np.float32)
    return out


def to_surface(color: np.ndarray, alpha: np.ndarray | None = None) -> pygame.Surface:
    """Float RGB (h, w, 3) plus optional alpha (h, w) in 0..1 to a Surface."""
    img = np.clip(color, 0, 255).astype(np.uint8)
    h, w = img.shape[:2]
    surf = pygame.Surface((w, h), pygame.SRCALPHA if alpha is not None else 0, 32)
    pix = pygame.surfarray.pixels3d(surf)
    pix[:] = img.transpose(1, 0, 2)
    del pix
    if alpha is not None:
        pa = pygame.surfarray.pixels_alpha(surf)
        pa[:] = (clip01(alpha) * 255.0 + 0.5).astype(np.uint8).T
        del pa
    return surf


# ------------------------------------------------------------------ small props
def clump(cv: Canvas, noise: Noise, cx: float, cy: float, rx: float, ry: float,
          color: np.ndarray, rough: float = 0.35, shadow: float = 0.30,
          fuzz: float = 0.22, only_on: bool = False) -> None:
    """A small domed blob (moss cushion, pebble, lump), lit from above.

    ``rough`` breaks the outline, ``fuzz`` adds grain, ``shadow`` darkens what
    lies just underneath, ``only_on`` keeps the blob on already painted pixels.
    """
    win = window(cx - rx * 1.5, cy - ry * 1.5, cx + rx * 1.5, cy + ry * 2.0)
    if win[0].start >= win[0].stop or win[1].start >= win[1].stop:
        return
    x, y = grid(win)
    dx, dy = (x - cx) / rx, (y - cy) / ry
    h, w = win[0].stop - win[0].start, win[1].stop - win[1].start
    ox, oy = int(cx * 7.0 + cy * 3.0) % (256 - min(w, 255)), int(cy * 5.0 + cx) % (256 - min(h, 255))
    tile = (slice(oy, oy + h), slice(ox, ox + w))
    n = noise.soft_tile[tile]
    d = np.sqrt(dx * dx + dy * dy) + (n - 0.5) * rough * 2.0
    if shadow > 0:
        sd = np.sqrt(dx * dx + (dy - 0.55) ** 2)
        cv.darken(win, shadow * clip01((1.35 - sd) / 0.7))
    a = clip01((1.0 - d) * max(rx, ry) * 0.7 + 0.35)
    if only_on:
        a = a * cv.alpha[win]
    dome = np.sqrt(clip01(1.0 - d * d))
    lit = 0.66 + 0.30 * dome - 0.34 * np.clip(dy, -1, 1) - 0.10 * np.clip(dx, -1, 1)
    grain = noise.grain_tile[tile]
    lit = lit * (1.0 + (grain - 0.5) * fuzz * 2.0)
    cv.over(win, color * lit[:, :, None], a)


def dots(cv: Canvas, x: np.ndarray, y: np.ndarray, color: np.ndarray,
         alpha: float = 0.9, size: int = 1) -> None:
    """Scatter many tiny square specks (leaflets, grains); colour (n, 3)."""
    xi = x.astype(np.int32)
    yi = y.astype(np.int32)
    for ox in range(size):
        for oy in range(size):
            px, py = xi + ox, yi + oy
            ok = (px >= 0) & (py >= 0) & (px < W) & (py < H)
            px, py = px[ok], py[ok]
            col = color[ok]
            cv.color[py, px] += (col - cv.color[py, px]) * np.where(
                cv.alpha[py, px] > 0.05, alpha, 1.0)[:, None]
            cv.alpha[py, px] = np.maximum(cv.alpha[py, px], alpha)
