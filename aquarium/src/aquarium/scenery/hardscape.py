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

import re

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z
from aquarium.core import terrain as T
from aquarium.core.cache import cached_surfaces
from aquarium.core.layout import Layout
from aquarium.core.protocols import Module

from . import (hardscape_back_paint, hardscape_backdrop, hardscape_bed, hardscape_caves, hardscape_diver,
               hardscape_land, hardscape_wood, hardscape_wreck)
from . import hardscape_paint as P

W, H = C.WIDTH, C.HEIGHT
WY = C.WATER_TOP

TILE_W, TILE_H = 40, 24
WET_REFRESH_SECONDS = 0.25

Blit = tuple[pygame.Surface, tuple[int, int]]


def _tiles(surf: pygame.Surface) -> list[Blit]:
    """Split a full-size surface into opaque strips (cheap blits), translucent
    strips (edges) and nothing at all where it is empty."""
    alpha = pygame.surfarray.array_alpha(surf).T  # (h, w) uint8
    h, w = alpha.shape
    out: list[Blit] = []
    for y0 in range(0, h, TILE_H):
        y1 = min(h, y0 + TILE_H)
        kinds = []
        for x0 in range(0, w, TILE_W):
            a = alpha[y0:y1, x0:x0 + TILE_W]
            kinds.append(0 if a.max() < 1 else (2 if a.min() > 253 else 1))
        i = 0
        while i < len(kinds):
            j = i + 1
            while j < len(kinds) and kinds[j] == kinds[i]:
                j += 1
            x0, x1 = i * TILE_W, min(w, j * TILE_W)
            if kinds[i]:
                piece = surf.subsurface((x0, y0, x1 - x0, y1 - y0)).copy()
                out.append((piece.convert() if kinds[i] == 2 else piece.convert_alpha(), (x0, y0)))
            i = j
    return out


def _wet_overlay(noise: P.Noise, color: np.ndarray, alpha: np.ndarray) -> pygame.Surface:
    """Darker, richer, glinting copy of everything above the water (surface)."""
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
    return P.to_surface(wet, a * fade)


def _wet_blocks(surf: pygame.Surface) -> list[Blit]:
    alpha = pygame.surfarray.array_alpha(surf).T
    out: list[Blit] = []
    for ty in range(0, alpha.shape[0], 32):
        for tx in range(0, alpha.shape[1], 64):
            if alpha[ty:ty + 32, tx:tx + 64].max() > 2:
                out.append((surf.subsurface((tx, ty, min(64, alpha.shape[1] - tx),
                                             min(32, alpha.shape[0] - ty))).copy().convert_alpha(), (tx, ty)))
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

    def __init__(self, z: int, full: pygame.Surface) -> None:
        self.z = z
        rect = full.get_bounding_rect()
        self.surf = full.subsurface(rect).copy().convert_alpha()
        self.surf.set_alpha(255, pygame.RLEACCEL)
        self.pos = rect.topleft

    def draw(self, screen: pygame.Surface, world) -> None:
        screen.blit(self.surf, self.pos)


class _TerrainLayer:
    """Static tiles plus the wet copy blended by ``world.wetness`` (also used for ``ROCK_FRONT``)."""

    z = Z.TERRAIN

    def __init__(self, tiles: list[Blit], wet: list[Blit], z: int = Z.TERRAIN) -> None:
        self.z = z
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


ITEM_KEY = re.compile(r"^item_(.+)_(\d+)_(\d+)$")


class _Item:
    """One movable sprite (stone, diver, wreck) in both orientations.

    Painted once at its original place (anchor ``ax`` on the sand); drawing is a single blit at
    the layout x (or the drag preview), shifted along y by the sand profile and mirrored around
    the anchor when flipped. This is exactly what ``Terrain.rebuild`` does with the collision
    geometry, so picture and collision agree.
    """

    def __init__(self, item_id: str, surf: pygame.Surface, x: int, y: int, ax: float, rle: bool) -> None:
        self.id = item_id
        self.ax = ax
        self.rx, self.ry = x, y
        self.surfs = (surf, pygame.transform.flip(surf, True, False))
        if rle:
            for s in self.surfs:
                s.set_alpha(255, pygame.RLEACCEL)
        self.w = surf.get_width()
        self._key: tuple | None = None
        self._pos = (0, 0)

    def position(self, world, x: float, flip: bool) -> tuple[int, int]:
        key = (x, flip)
        if key != self._key:
            terr = world.terrain
            dy = int(round(terr.substrate_y(x) - terr.substrate_y(self.ax)))
            left = x - (self.rx + self.w - self.ax) if flip else x + (self.rx - self.ax)
            self._pos = (int(round(left)), self.ry + dy)
            self._key = key
        return self._pos

    def draw(self, screen: pygame.Surface, world) -> None:
        p = world.layout.items.get(self.id)
        if p is None:
            return
        x, flip = world.drag_preview.get(self.id, (p.x, p.flip))
        screen.blit(self.surfs[1 if flip else 0], self.position(world, x, flip))


class _ItemLayer:
    """A layer drawing movable items (in list order) at their layout positions."""

    def __init__(self, z: int, items: list[_Item]) -> None:
        self.z = z
        self.items = items

    def draw(self, screen: pygame.Surface, world) -> None:
        for it in self.items:
            it.draw(screen, world)


def _paint(world) -> dict[str, pygame.Surface]:
    """All the static art, full size (this is what gets cached)."""
    noise = P.Noise(np.random.default_rng(world.seed + 1009))
    backdrop, palette = hardscape_backdrop.build_backdrop(noise)

    terrain = T.Terrain(Layout())   # the cached art never depends on the current layout
    canvas = P.Canvas()
    hardscape_land.paint_land(canvas, noise, terrain, palette)
    hardscape_land.paint_boulders(canvas, noise, terrain, palette)
    hardscape_land.paint_roots(canvas, noise, terrain, palette)
    hardscape_land.paint_moss_cushions(canvas, noise, terrain, palette)
    hardscape_land.paint_waterfall(canvas, noise, terrain)
    hardscape_wood.paint_driftwood(canvas, noise, terrain, palette)
    hardscape_land.paint_substrate(canvas, noise, terrain, palette)
    front = hardscape_caves.carve(canvas, noise, terrain, palette)

    far = hardscape_back_paint.paint_row(noise, palette, "far")
    mid = hardscape_back_paint.paint_row(noise, palette, "mid")

    def full(cv: P.Canvas) -> pygame.Surface:
        return P.to_surface(cv.color, cv.alpha).convert_alpha()

    # Movable items: each painted alone at its ORIGINAL place (never the current layout) into
    # its own canvas and cropped; the crop offset is encoded in the cache key.
    sprites: dict[str, pygame.Surface] = {}

    def sprite(item_id: str, cv: P.Canvas) -> None:
        surf = full(cv)
        rect = surf.get_bounding_rect()
        sprites[f"item_{item_id}_{rect.x}_{rect.y}"] = surf.subsurface(rect).copy().convert_alpha()

    for item_id, ri in (("stone_big", 0), ("stone_small", 1)):
        cv = P.Canvas()
        hardscape_land.paint_rock(cv, noise, terrain, palette, T.ROCKS[ri], ri)
        left, right = min(p[0] for p in T.ROCKS[ri]), max(p[0] for p in T.ROCKS[ri])
        hardscape_bed.bank(cv, noise, terrain, canvas.color, left - 24, right + 28,
                           ((left + 4, 22.0, 4.0), (right - 2, 26.0, 5.0)), 0.5, 20.0, 471.0 + ri)
        sprite(item_id, cv)
    cv = P.Canvas()
    hardscape_diver.paint_diver(cv, noise, terrain, palette)
    fx = float(C.DIVER_BASE[0])
    hardscape_bed.bank(cv, noise, terrain, canvas.color, fx - 48, fx + 52,
                       ((fx - 30, 18.0, 4.0), (fx + 28, 20.0, 5.0)), 2.0, 20.0, 481.0)
    sprite("diver", cv)
    cv = hardscape_wreck.paint_wreck(noise, terrain, palette)
    hardscape_bed.bank(cv, noise, terrain, canvas.color, C.WRECK_BOX[0], C.WRECK_BOX[2],
                       ((124.0, 46.0, 5.0), (332.0, 74.0, 6.0), (508.0, 52.0, 8.0)), 5.0, 46.0, 491.0,
                       limit=C.WRECK_BOX[3] + 11.0)
    sprite("wreck", cv)

    return {"backdrop": backdrop.convert(), "terrain": full(canvas),
            "wet": _wet_overlay(noise, canvas.color, canvas.alpha).convert_alpha(),
            "front": full(front), "front_wet": _wet_overlay(noise, front.color, front.alpha).convert_alpha(),
            "far": full(far), "mid": full(mid), **sprites}


def build(world) -> Module:
    if world.tank_id == "saltwater":
        from . import hardscape_marine
        return hardscape_marine.build(world)
    surfs = cached_surfaces("hardscape", world.seed, lambda: _paint(world))
    anchors = {"stone_big": 943.0, "stone_small": 1134.0, "diver": float(C.DIVER_BASE[0]),
               "wreck": (C.WRECK_BOX[0] + C.WRECK_BOX[2]) / 2}
    items: dict[str, _Item] = {}
    for key, surf in surfs.items():
        m = ITEM_KEY.match(key)
        if m:
            iid = m.group(1)
            items[iid] = _Item(iid, surf, int(m.group(2)), int(m.group(3)), anchors[iid], iid == "wreck")
    return Module(layers=[
        _BackdropLayer(surfs["backdrop"]),
        _RowLayer(Z.BACK_FAR, surfs["far"]),
        _RowLayer(Z.BACK_MID, surfs["mid"]),
        _ItemLayer(Z.PROPS, [items["wreck"]]),
        _TerrainLayer(_tiles(surfs["terrain"]), _wet_blocks(surfs["wet"])),
        _ItemLayer(Z.TERRAIN, [items["stone_big"], items["stone_small"], items["diver"]]),
        _TerrainLayer(_tiles(surfs["front"]), _wet_blocks(surfs["front_wet"]), z=Z.ROCK_FRONT),
    ])
