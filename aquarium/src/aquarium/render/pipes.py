"""Glass lily pipes of the canister filter and, in the marine tank, the circulation pump."""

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


def _pump(outlet: tuple[int, int]) -> tuple[pygame.Surface, tuple[int, int]]:
    """Small circulation pump held by a magnet on the right pane: its cage is where the current starts."""
    ox, oy = outlet
    rect = pygame.Rect(ox - 16, 0, C.WIDTH - 5 - ox + 16, oy + 44)
    xx, yy = _canvas(rect)
    rgb, alpha = np.zeros((*xx.shape, 3), np.float32), np.zeros(xx.shape, np.float32)
    pane = rect.right

    def part(x0: float, x1: float, half: np.ndarray | float, corner: float) -> tuple[np.ndarray, np.ndarray]:
        """Coverage and light of a round part lying along x."""
        v = (yy - oy) / half
        ends = np.minimum(xx - x0, x1 - xx)
        inset = corner - np.sqrt(np.clip(corner ** 2 - np.clip(corner - ends, 0, corner) ** 2, 0, None))
        cover = smoothstep(half - inset - np.abs(yy - oy), -0.4, 0.4) * smoothstep(ends, -0.3, 0.3)
        lit = 0.30 + 0.85 * np.clip(0.80 * -v + 0.55 * np.sqrt(np.clip(1 - v * v, 0, 1)), 0, 1)
        return cover, lit + 0.55 * np.exp(-(((v + 0.52) / 0.13) ** 2))

    cone = 9.0 + 6.0 * np.clip((ox + 17 - xx) / 13, 0, 1) ** 0.6
    parts = [(*part(pane - 24, pane - 8, 3.6, 1.0), (58, 60, 66)),          # ball joint
             (*part(pane - 9, pane + 6, 12.5, 3.0), (50, 53, 59)),         # magnet
             (*part(ox + 14, pane - 19, 9.0, 5.0), (66, 70, 77)),          # motor
             (*part(ox, ox + 17, cone, 4.5), (60, 64, 71))]                 # cage
    shape = np.max([c for c, _, _ in parts], axis=0)
    pad = 14 * S
    drop = np.pad(shape, pad)
    drop[:, -pad:] = drop[:, -pad - 1:-pad]                      # the magnet goes on into the pane
    drop = np.roll(drop, (8 * S, 3 * S), (0, 1))
    for _ in range(3):
        for ax in (0, 1):
            drop = np.mean([np.roll(drop, k, ax) for k in range(-2 * S, 2 * S + 1)], axis=0)
    drop = drop[pad:-pad, pad:-pad] * smoothstep(xx, rect.x, rect.x + 6)
    _over(rgb, alpha, (8, 12, 24), drop * 165)
    cable = np.where(yy < oy - 22, pane - 6.0, pane - 6.0 - 14 * np.clip((yy - oy + 22) / 14, 0, 1) ** 2)
    line = (1 - smoothstep(np.abs(xx - cable), 0.8, 1.5)) * (yy < oy - 8)
    _over(rgb, alpha, (34, 36, 41), line * 235)
    for cover, lit, color in parts:
        shade = np.clip(np.array(color, np.float32) * lit[..., None], 0, 255)
        a = cover[..., None]
        rgb[:] = rgb * (1 - a) + shade * a
        alpha[:] = np.maximum(alpha, cover * 255)
    slots = ((xx - ox) % 3.0 < 1.4) * (xx > ox + 2.5) * (xx < ox + 14) * (np.abs(yy - oy) < cone - 2.0)
    _over(rgb, alpha, (10, 12, 16), slots * 215.0)
    seam = np.exp(-(((xx - ox - 24) / 0.6) ** 2)) * parts[2][0]
    _over(rgb, alpha, (14, 16, 20), seam * 170)
    # Coralline algae have started to settle on it.
    rng = np.random.default_rng(23)
    for x, dy, size in zip(rng.uniform(ox + 15, pane - 2, 9), rng.uniform(-8, 6, 9), rng.uniform(0.9, 2.6, 9)):
        spot = 1 - smoothstep(np.hypot((xx - x) * 0.8, yy - oy - dy), size - 0.7, size + 0.7)
        _over(rgb, alpha, (128, 84, 108), spot * shape * 130)
    return _finish(rgb, alpha, rect)


class FilterPipes:
    """Behind the plants and fish, over the hardscape."""

    z = Z.CAUSTICS

    def __init__(self, outlet: tuple[int, int] = C.FILTER_OUTLET, marine: bool = False) -> None:
        self.pipes = [_intake(), _pump(outlet)] if marine else [_outlet(outlet), _intake()]

    def draw(self, screen, world) -> None:
        screen.blits(self.pipes, False)
