"""Backdrop, background aquascape, land/moss, substrate, rocks and driftwood.

Owner: hardscape agent. Layers: ``BACKDROP`` (opaque back wall, from
``assets/backdrop.png`` or procedural), ``BACK_FAR`` / ``BACK_MID`` (roots and
stones behind the fish, geometry in :mod:`hardscape_back`), ``PROPS`` (the
sunken shipwreck) and ``TERRAIN`` (land wall, moss,
waterfall stones, sand, Seiryu rocks, spider wood, diver ornament). Everything is painted once
in :func:`build`; per frame only tiles are blitted, plus the wet version of the
emersed land blended by ``world.wetness``.
"""

from __future__ import annotations

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z
from aquarium.core.protocols import Module

from . import (hardscape_back_paint, hardscape_backdrop, hardscape_diver, hardscape_land, hardscape_wood,
               hardscape_wreck)
from . import hardscape_paint as P

W, H = C.WIDTH, C.HEIGHT
WY = C.WATER_TOP

TILE_W, TILE_H = 40, 24
WET_REFRESH_SECONDS = 0.25

Blit = tuple[pygame.Surface, tuple[int, int]]


def _tiles(color: np.ndarray, alpha: np.ndarray) -> list[Blit]:
    """Split the foreground into opaque strips (cheap blits), translucent
    strips (edges) and nothing at all where it is empty."""
    h, w = alpha.shape
    out: list[Blit] = []
    for y0 in range(0, h, TILE_H):
        y1 = min(h, y0 + TILE_H)
        kinds = []
        for x0 in range(0, w, TILE_W):
            a = alpha[y0:y1, x0:x0 + TILE_W]
            kinds.append(0 if a.max() < 0.004 else (2 if a.min() > 0.996 else 1))
        i = 0
        while i < len(kinds):
            j = i + 1
            while j < len(kinds) and kinds[j] == kinds[i]:
                j += 1
            x0, x1 = i * TILE_W, min(w, j * TILE_W)
            if kinds[i] == 2:
                out.append((P.to_surface(color[y0:y1, x0:x1]).convert(), (x0, y0)))
            elif kinds[i] == 1:
                surf = P.to_surface(color[y0:y1, x0:x1], alpha[y0:y1, x0:x1])
                out.append((surf.convert_alpha(), (x0, y0)))
            i = j
    return out


def _wet_overlay(noise: P.Noise, color: np.ndarray, alpha: np.ndarray) -> list[Blit]:
    """Darker, richer, glinting copy of everything above the water."""
    x0, y0, x1, y1 = 0, 0, 640, WY + 2
    col = color[y0:y1, x0:x1]
    a = alpha[y0:y1, x0:x1]
    lum = col @ P.rgb(0.30, 0.59, 0.11)
    wet = lum[:, :, None] + (col - lum[:, :, None]) * 1.22
    wet = wet * 0.74
    rnd = noise.rng.random(lum.shape, dtype=np.float32)
    # Droplets glint where the surface already catches light.
    glint = (rnd > 0.982) & (a > 0.9) & (lum > 58)
    wet[glint] = wet[glint] * 0.4 + P.rgb(178, 192, 184) * 0.6
    halo = np.roll(glint, 1, axis=1) & (a > 0.9)
    wet[halo] += 30.0
    sheen = P.clip01((lum - 92.0) / 60.0)
    wet += (sheen * 26.0)[:, :, None]
    fade = P.clip01((WY + 1.0 - np.arange(y0, y1, dtype=np.float32)) / 8.0)[:, None]
    wet_a = a * fade
    out: list[Blit] = []
    step_x, step_y = 64, 32
    for ty in range(0, y1 - y0, step_y):
        for tx in range(0, x1 - x0, step_x):
            block = wet_a[ty:ty + step_y, tx:tx + step_x]
            if block.max() > 0.01:
                surf = P.to_surface(wet[ty:ty + step_y, tx:tx + step_x], block).convert_alpha()
                out.append((surf, (x0 + tx, y0 + ty)))
    return out


class _BackdropLayer:
    z = Z.BACKDROP

    def __init__(self, surf: pygame.Surface) -> None:
        self.surf = surf

    def draw(self, screen: pygame.Surface, world) -> None:
        screen.blit(self.surf, (0, 0))


class _RowLayer:
    """One static sparse layer (``BACK_FAR``, ``BACK_MID`` or ``PROPS``).

    A single run-length encoded surface: thin roots are mostly empty space,
    which RLE skips (about twice as fast as tiles here).
    """

    def __init__(self, z: int, color: np.ndarray, alpha: np.ndarray) -> None:
        self.z = z
        full = P.to_surface(color, alpha).convert_alpha()
        rect = full.get_bounding_rect()
        self.surf = full.subsurface(rect).copy()
        self.surf.set_alpha(255, pygame.RLEACCEL)
        self.pos = rect.topleft

    def draw(self, screen: pygame.Surface, world) -> None:
        screen.blit(self.surf, self.pos)


class _TerrainLayer:
    z = Z.TERRAIN

    def __init__(self, tiles: list[Blit], wet: list[Blit]) -> None:
        self.tiles = tiles
        self.wet = wet
        self._level = -1   # wetness in 1/32 steps currently applied
        self._time = -1e9

    def draw(self, screen: pygame.Surface, world) -> None:
        screen.blits(self.tiles, doreturn=False)
        level = int(round(min(max(world.wetness, 0.0), 1.0) * 32))
        # world.time is in simulated minutes: convert to real seconds.
        now = world.time / C.SIM_MINUTES_PER_SECOND
        if level != self._level and (self._level < 0 or abs(now - self._time) >= WET_REFRESH_SECONDS):
            self._level = level
            self._time = now
            for surf, _pos in self.wet:
                surf.set_alpha(level * 255 // 32)
        if self._level > 0:
            screen.blits(self.wet, doreturn=False)


def build(world) -> Module:
    noise = P.Noise(np.random.default_rng(world.seed + 1009))
    backdrop, palette = hardscape_backdrop.build_backdrop(noise)

    terrain = world.terrain
    canvas = P.Canvas()
    hardscape_land.paint_land(canvas, noise, terrain, palette)
    hardscape_land.paint_boulders(canvas, noise, terrain, palette)
    hardscape_land.paint_roots(canvas, noise, terrain, palette)
    hardscape_land.paint_moss_cushions(canvas, noise, terrain, palette)
    hardscape_land.paint_waterfall(canvas, noise, terrain)
    hardscape_wood.paint_driftwood(canvas, noise, terrain, palette)
    hardscape_land.paint_substrate(canvas, noise, terrain, palette)
    hardscape_land.paint_rocks(canvas, noise, terrain, palette)
    hardscape_diver.paint_diver(canvas, noise, terrain, palette)

    far = hardscape_back_paint.paint_row(noise, palette, "far")
    mid = hardscape_back_paint.paint_row(noise, palette, "mid")
    wreck = hardscape_wreck.paint_wreck(noise, terrain, palette)

    return Module(layers=[
        _BackdropLayer(backdrop.convert()),
        _RowLayer(Z.BACK_FAR, far.color, far.alpha),
        _RowLayer(Z.BACK_MID, mid.color, mid.alpha),
        _RowLayer(Z.PROPS, wreck.color, wreck.alpha),
        _TerrainLayer(_tiles(canvas.color, canvas.alpha),
                      _wet_overlay(noise, canvas.color, canvas.alpha)),
    ])
