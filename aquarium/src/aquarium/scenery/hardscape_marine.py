"""Marine limestone, aragonite sand, mangrove roots, and hollows."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z
from aquarium.core.cache import cached_surfaces
from aquarium.core.layout import Layout
from aquarium.core.protocols import Module
from aquarium.core.terrain import Terrain

from . import hardscape_marine_rock as rock
from . import hardscape_marine_roots, hardscape_marine_shells
from . import hardscape_marine_sand as sand
from . import hardscape_marine_sunken as sunken
from . import hardscape_paint as P
from .hardscape import (ITEM_KEY, _BackdropLayer, _Item, _ItemLayer, _TerrainLayer, _tiles, _wet_blocks)

if TYPE_CHECKING:
    from aquarium.core.world import World

W, H = C.WIDTH, C.HEIGHT
FULL = (slice(0, H), slice(0, W))


def _backdrop(noise: P.Noise) -> pygame.Surface:
    """Paint charcoal glass with restrained cool reflected light."""
    x, y = P.grid(FULL)
    cloud = noise.fbm(x, y, 180, 3, offset=211)
    lamp = np.exp(-((x - W * 0.51) / (W * 0.58)) ** 2 - (y / 430) ** 2)
    side = 0.72 + 0.28 * np.sin(np.pi * x / W)
    col = P.rgb(12, 15, 20) + lamp[:, :, None] * P.rgb(12, 12, 18)
    col += (cloud - 0.5)[:, :, None] * P.rgb(6, 7, 9)
    col *= side[:, :, None]
    col += noise.rng.uniform(-0.65, 0.65, (H, W, 1)).astype(np.float32)
    return P.to_surface(col).convert()


def _wet(cv: P.Canvas, terrain: Terrain, noise: P.Noise) -> pygame.Surface:
    """Create a wet emersed variant with tiny reflected droplets."""
    height = int(terrain.water_top) + 1
    col = cv.color[:height].copy()
    alpha = cv.alpha[:height].copy()
    col *= P.rgb(0.77, 0.79, 0.83)
    dots = (noise.rng.random(alpha.shape) > 0.997) & (alpha > 0.98)
    col[dots] = col[dots] * 0.6 + P.rgb(165, 164, 177) * 0.4
    alpha *= P.clip01((height - np.arange(height)) / 6)[:, None]
    return P.to_surface(col, alpha).convert_alpha()


def _front(cv: P.Canvas, openings: list[rock.Opening]) -> P.Canvas:
    """Copy the rock around every opening: it hides whatever sticks out of a cave."""
    front = P.Canvas()
    for hole in openings:
        front.alpha[hole.win] = np.maximum(front.alpha[hole.win], hole.cover)
    for hole in openings:
        front.alpha[hole.win] = np.minimum(front.alpha[hole.win], 1 - hole.gap)
    front.alpha *= cv.alpha
    front.color = cv.color.copy()
    return front


def _paint(world: World) -> dict[str, pygame.Surface]:
    """Paint layout-independent marine surfaces for disk caching."""
    noise = P.Noise(np.random.default_rng(world.seed + 7319))
    layout = Layout(tank_id=world.tank_id)
    terrain = Terrain(layout)
    cv = P.Canvas()
    openings = rock.paint_piles(cv, noise, terrain)
    sunken.paint_sunken(cv, noise, terrain)
    bed = sand.paint_sand(cv, noise, terrain)
    hardscape_marine_shells.paint_shells(cv, noise, terrain)
    hardscape_marine_roots.paint_roots(cv, noise, terrain)
    front = _front(cv, openings)
    surfaces = {
        "backdrop": _backdrop(noise),
        "terrain": P.to_surface(cv.color, cv.alpha).convert_alpha(),
        "wet": _wet(cv, terrain, noise),
        "front": P.to_surface(front.color, front.alpha).convert_alpha(),
    }
    stones = [p for p in layout.items.values() if p.kind == "stone"]
    for i, (placement, outline) in enumerate(zip(stones, terrain.rocks, strict=True)):
        item = P.Canvas()
        rock.paint_stone(item, noise, outline, terrain, i)
        sand.bank_stone(item, noise, terrain, bed, outline, i)
        surf = P.to_surface(item.color, item.alpha).convert_alpha()
        rect = surf.get_bounding_rect()
        surfaces[f"item_{placement.id}_{rect.x}_{rect.y}"] = surf.subsurface(rect).copy()
    return surfaces


class _CaveFronts:
    """Rock around the caves, drawn only for caves that shelter an animal right now."""

    z = Z.ROCK_FRONT

    def __init__(self, front: pygame.Surface, caves: list, stones: list[_Item]) -> None:
        self.stones = stones
        self.blits = {}
        for cave in caves:
            xs, ys = [p[0] for p in cave.interior], [p[1] for p in cave.interior]
            area = pygame.Rect(min(xs) - 78, min(ys) - 78, max(xs) - min(xs) + 156, max(ys) - min(ys) + 156)
            area = area.clip(front.get_rect())
            surf = front.subsurface(area).copy().convert_alpha()
            surf.set_alpha(255, pygame.RLEACCEL)
            self.blits[cave.id] = (surf, area.topleft)

    def draw(self, screen: pygame.Surface, world: World) -> None:
        used = {f.shelter for f in world.fish if f.shelter >= 0} | {f.rim[0] for f in world.fish if f.rim}
        if not used:
            return
        screen.blits([self.blits[i] for i in sorted(used) if i in self.blits], doreturn=False)
        for stone in self.stones:       # stones stand in front of the cave rims
            stone.draw(screen, world)


def build(world: World) -> Module:
    """Build marine scenery without altering freshwater artwork."""
    surfaces = cached_surfaces("hardscape_saltwater", world.seed, lambda: _paint(world))
    items = []
    for key, surface in sorted(surfaces.items()):
        match = ITEM_KEY.match(key)
        if match:
            item_id, x, y = match.groups()
            placement = world.layout.items[item_id]
            items.append(_Item(item_id, surface, int(x), int(y), placement.default_x, True))
    return Module(layers=[
        _BackdropLayer(surfaces["backdrop"]),
        _TerrainLayer(_tiles(surfaces["terrain"]), _wet_blocks(surfaces["wet"])),
        _ItemLayer(Z.TERRAIN, items),
        _CaveFronts(surfaces["front"], world.terrain.caves, items),
    ])
