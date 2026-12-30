"""Glass lily pipes of the canister filter, on the back glass behind the plants."""

from __future__ import annotations

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z

from .util import smoothstep, surface_rgba

S = 3   # supersampling


def _tube(xx, yy, points, radius) -> tuple[np.ndarray, np.ndarray]:
    """Clear glass along a polyline: faint core, thin lit edges and one highlight line."""
    dist = np.full(xx.shape, 1e9, np.float32)
    side = np.zeros(xx.shape, np.float32)
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        dx, dy = bx - ax, by - ay
        t = np.clip(((xx - ax) * dx + (yy - ay) * dy) / (dx * dx + dy * dy), 0.0, 1.0)
        px, py = xx - (ax + t * dx), yy - (ay + t * dy)
        d = np.hypot(px, py)
        near = d < dist
        dist = np.where(near, d, dist)
        # Positive towards the lamp side: left on a vertical run, top on a horizontal one.
        side = np.where(near, np.where(px * -dy + py * dx >= 0, d, -d), side)
    inside = 1.0 - smoothstep(dist, radius - 0.3, radius + 0.3)
    rim = np.exp(-(((dist - radius + 0.6) / 0.55) ** 2)) * np.where(side > 0, 145.0, 92.0)
    shine = np.exp(-(((side - 0.35 * radius) / 0.55) ** 2)) * 95.0
    alpha = (np.maximum(np.maximum(rim, shine), 28.0)) * inside
    white = np.clip(np.maximum(rim, shine) / 130.0, 0.0, 1.0)[:, :, None]
    rgb = np.array([132.0, 180, 180]) * (1 - white) + np.array([214.0, 238, 236]) * white
    return rgb, alpha


def _over(rgb, alpha, color, a) -> None:
    """Paint `color` with alpha map `a` (0..255) on top of (rgb, alpha), in place."""
    top = a / 255.0
    out = top + alpha / 255.0 * (1 - top)
    k = (top / np.maximum(out, 1e-6))[:, :, None]
    rgb += (np.array(color, np.float32) - rgb) * k
    alpha[:] = out * 255.0


def _cup(xx, yy, rgb, alpha, x, y) -> None:
    """Suction cup on the glass, seen face on."""
    d = np.hypot(xx - x, yy - y)
    _over(rgb, alpha, (120, 162, 160), (1 - smoothstep(d, 6.2, 7.2)) * 42)
    ring = np.exp(-(((d - 6.3) / 0.6) ** 2))
    _over(rgb, alpha, (200, 228, 224), ring * np.where(yy < y, 105.0, 55.0))


def _band(xx, yy, rgb, alpha, x, y, half_w, half_h) -> None:
    """Dark rubber clip or collar around a tube, with a lit top edge."""
    box = (1 - smoothstep(np.abs(xx - x), half_w - 0.4, half_w + 0.4)) * (
        1 - smoothstep(np.abs(yy - y), half_h - 0.4, half_h + 0.4))
    _over(rgb, alpha, (34, 48, 47), box * 190)
    _over(rgb, alpha, (150, 184, 180), box * np.exp(-(((yy - y + half_h - 0.7) / 0.6) ** 2)) * 130)


def _canvas(rect: pygame.Rect):
    yy, xx = np.mgrid[0:rect.h * S, 0:rect.w * S].astype(np.float32)
    return (xx + 0.5) / S + rect.x, (yy + 0.5) / S + rect.y


def _finish(rgb, alpha, rect: pygame.Rect) -> tuple[pygame.Surface, tuple[int, int]]:
    small = pygame.transform.smoothscale(surface_rgba(rgb, alpha), rect.size).convert_alpha()
    small.set_alpha(255, pygame.RLEACCEL)
    return small, rect.topleft


def _outlet(outlet: tuple[int, int] = C.FILTER_OUTLET) -> tuple[pygame.Surface, tuple[int, int]]:
    ox, oy = outlet
    top_x = ox + 40
    rect = pygame.Rect(ox - 4, 0, 56, oy + 16)
    xx, yy = _canvas(rect)
    bend = np.linspace(0, np.pi / 2, 9)
    path = [(top_x, -8)] + [(top_x - 22 * (1 - np.cos(a)), oy - 24 + 24 * np.sin(a)) for a in bend]
    path.append((ox + 8, oy))
    rgb, alpha = np.zeros((*xx.shape, 3), np.float32), np.zeros(xx.shape, np.float32)
    _cup(xx, yy, rgb, alpha, top_x, 112)
    glass_rgb, glass_a = _tube(xx, yy, path, 4.0)
    # Flared nozzle: half height grows towards the mouth.
    flare = 4.0 + 4.0 * np.clip((ox + 10 - xx) / 10, 0, 1) ** 2
    off = np.abs(yy - oy)
    mouth = smoothstep(xx, ox - 0.4, ox + 0.4) * (1 - smoothstep(xx, ox + 9, ox + 11))
    lip = mouth * np.maximum((1 - smoothstep(off, flare - 0.3, flare + 0.3)) * 22,
                             np.exp(-(((off - flare + 0.5) / 0.55) ** 2)) * 145)
    lip = np.maximum(lip, np.exp(-(((xx - ox - 0.7) / 0.6) ** 2)) * (off < 8) * 120)
    glass_a *= smoothstep(xx, ox + 6, ox + 10)
    for c, a in ((glass_rgb, glass_a), ((206, 234, 232), lip)):
        _over(rgb, alpha, c, a)
    _band(xx, yy, rgb, alpha, top_x, 112, 6.5, 2.4)
    return _finish(rgb, alpha, rect)


def _intake() -> tuple[pygame.Surface, tuple[int, int]]:
    ix, iy = C.FILTER_INTAKE
    rect = pygame.Rect(ix - 8, 0, 32, iy + 24)
    xx, yy = _canvas(rect)
    top_x = ix + 12
    rgb, alpha = np.zeros((*xx.shape, 3), np.float32), np.zeros(xx.shape, np.float32)
    for y in (300, iy - 90):
        _cup(xx, yy, rgb, alpha, top_x, y)
    _over(rgb, alpha, *_tube(xx, yy, [(top_x, -8), (top_x, iy - 62), (ix, iy - 44), (ix, iy - 14)], 3.6))
    for y in (300, iy - 90):
        _band(xx, yy, rgb, alpha, top_x, y, 6.0, 2.4)
    # Slotted strainer: a slightly wider sleeve with a rounded end.
    _over(rgb, alpha, *_tube(xx, yy, [(ix, iy - 11), (ix, iy + 14)], 5.0))
    body = (1 - smoothstep(np.abs(xx - ix), 3.0, 3.8)) * (yy > iy - 9) * (yy < iy + 13)
    _over(rgb, alpha, (18, 30, 30), body * ((yy - iy + 9) % 4.0 < 1.6) * 185)
    _band(xx, yy, rgb, alpha, ix, iy - 13, 5.8, 2.2)
    # Sinks into the shade among the stems.
    alpha *= 1.0 - 0.2 * smoothstep(yy, iy - 100, iy + 10)
    return _finish(rgb, alpha, rect)


class FilterPipes:
    """Behind the plants and fish, over the hardscape."""

    z = Z.CAUSTICS

    def __init__(self, outlet: tuple[int, int] = C.FILTER_OUTLET) -> None:
        self.pipes = [_outlet(outlet), _intake()]

    def draw(self, screen, world) -> None:
        screen.blits(self.pipes, False)
