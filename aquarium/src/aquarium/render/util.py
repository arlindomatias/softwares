"""Small numpy / pygame helpers for the render package."""

from __future__ import annotations

import numpy as np
import pygame


def surface_rgb(rgb: np.ndarray) -> pygame.Surface:
    """(H, W, 3) array -> opaque display surface."""
    img = np.clip(rgb, 0, 255).astype(np.uint8)
    surf = pygame.Surface((img.shape[1], img.shape[0]))
    pygame.surfarray.blit_array(surf, img.transpose(1, 0, 2))
    return surf.convert()


def surface_rgba(rgb: np.ndarray | tuple[int, int, int], alpha: np.ndarray) -> pygame.Surface:
    """RGB (array or flat colour) + alpha (H, W) in 0..255 -> per-pixel alpha surface."""
    h, w = alpha.shape
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    px = pygame.surfarray.pixels3d(surf)
    if isinstance(rgb, tuple):
        px[:, :] = rgb
    else:
        px[:, :] = np.clip(rgb, 0, 255).astype(np.uint8).transpose(1, 0, 2)
    del px
    a = pygame.surfarray.pixels_alpha(surf)
    a[:, :] = np.clip(alpha, 0, 255).astype(np.uint8).T
    del a
    return surf.convert_alpha()


def smoothstep(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    t = np.clip((x - lo) / (hi - lo), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def value_noise(rng: np.random.Generator, h: int, w: int, cell_y: float, cell_x: float) -> np.ndarray:
    """Smooth value noise in 0..1, tileable, with cells of about (cell_y, cell_x) px."""
    gh = max(1, int(round(h / cell_y)))
    gw = max(1, int(round(w / cell_x)))
    grid = rng.random((gh, gw)).astype(np.float32)
    ys = np.arange(h, dtype=np.float32) * gh / h
    xs = np.arange(w, dtype=np.float32) * gw / w
    y0, x0 = ys.astype(int), xs.astype(int)
    fy, fx = ys - y0, xs - x0
    fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
    y1, x1 = (y0 + 1) % gh, (x0 + 1) % gw
    a = grid[np.ix_(y0, x0)] * (1 - fx) + grid[np.ix_(y0, x1)] * fx
    b = grid[np.ix_(y1, x0)] * (1 - fx) + grid[np.ix_(y1, x1)] * fx
    return a * (1 - fy[:, None]) + b * fy[:, None]


def fbm(rng: np.random.Generator, h: int, w: int, cell: float, octaves: int = 3) -> np.ndarray:
    out = np.zeros((h, w), dtype=np.float32)
    total = 0.0
    for i in range(octaves):
        amp = 0.5 ** i
        out += amp * value_noise(rng, h, w, cell / 2 ** i, cell / 2 ** i)
        total += amp
    return out / total


def soft_dot(radius: float, color: tuple[int, int, int], alpha: float,
             softness: float = 0.6) -> pygame.Surface:
    """Round dot with a soft edge; softness 1 is a pure gaussian-like blob."""
    r = max(1.0, radius)
    n = int(np.ceil(r * 2 + 2))
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    d = np.hypot(xx - (n - 1) / 2, yy - (n - 1) / 2) / r
    a = 1.0 - smoothstep(d, 1.0 - softness, 1.0 + 0.15)
    return surface_rgba(color, a * alpha)
