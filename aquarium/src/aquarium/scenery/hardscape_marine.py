"""Marine limestone, aragonite sand, mangrove roots, and hollows."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z
from aquarium.core.cache import cached_surfaces
from aquarium.core.layout import Layout
from aquarium.core.protocols import Module
from aquarium.core.terrain import Terrain

from . import hardscape_bed, hardscape_marine_roots, hardscape_marine_shells
from . import hardscape_paint as P

if TYPE_CHECKING:
    from aquarium.core.world import World

W, H = C.WIDTH, C.HEIGHT
FULL = (slice(0, H), slice(0, W))


def _bounds(poly: list | tuple, pad: int = 8) -> P.Window:
    """Return a clipped polygon window."""
    return P.window(min(p[0] for p in poly) - pad, min(p[1] for p in poly) - pad,
                    max(p[0] for p in poly) + pad, max(p[1] for p in poly) + pad)


def _mask(noise: P.Noise, poly: list | tuple, win: P.Window,
          offset: float, amp: float = 4.0) -> np.ndarray:
    """Soften geometry with small, eroded edge variations."""
    mask = P.mask_surface(poly, win).astype(np.float32)
    x, y = P.grid(win)
    h, w = mask.shape
    dx = (noise.at(x / 5 + offset, y / 5) - 0.5) * 4
    dy = (noise.at(x / 5, y / 5 + offset) - 0.5) * 4
    if amp > 4:
        dx += (noise.fbm(x, y, 46, 3, offset=offset + 3) - 0.5) * (amp - 4) * 5.5
        dy += (noise.fbm(x, y, 46, 3, offset=offset + 5) - 0.5) * (amp - 4) * 5.5
    sx = np.clip(np.arange(w)[None, :] + np.rint(dx).astype(int), 0, w - 1)
    sy = np.clip(np.arange(h)[:, None] + np.rint(dy).astype(int), 0, h - 1)
    return P.box_blur(mask[sy, sx], 1, 1)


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


def _sand(cv: P.Canvas, noise: P.Noise, terrain: Terrain) -> None:
    """Paint pale grains, shallow ripples, and front sediment."""
    top = min(p[1] for p in terrain.substrate_points)
    win = P.window(0, top - 4, W - 1, H - 1)
    x, y = P.grid(win)
    floor = np.array([terrain.substrate_y(float(xx)) for xx in x[0]], np.float32)[None, :]
    depth = y - floor
    grain = noise.rng.random(depth.shape, dtype=np.float32)
    broad = noise.fbm(x, y * 2, 55, 3, offset=47)
    ripple = np.sin(depth * 0.48 + x * 0.025 + broad * 5) * np.exp(-np.maximum(depth, 0) / 24)
    front = P.smoothstep(y, H - 25, H - 2)
    lit = 0.93 + 0.10 * broad + 0.027 * ripple - front * 0.27
    col = P.rgb(205, 199, 179) * lit[:, :, None]
    col += (grain - 0.5)[:, :, None] * P.rgb(32, 30, 28)
    col += (noise.at(x / 5, y / 0.8) - 0.5)[:, :, None] * front[:, :, None] * 12
    col *= (1 - 0.14 * np.exp(-np.maximum(depth, 0) / 3))[:, :, None]
    coverage = P.clip01(depth + 0.5 + (grain - 0.5) * 1.2)
    cv.over(win, col, coverage)
    for _ in range(900):
        px = float(noise.rng.uniform(2, W - 2))
        py = float(noise.rng.uniform(terrain.substrate_y(px) + 2, H - 3))
        r = float(noise.rng.uniform(0.45, 1.7))
        color = P.rgb(193, 184, 161) * float(noise.rng.uniform(0.66, 1.16))
        P.clump(cv, noise, px, py, r * 1.3, r * 0.60, color,
                rough=0.35, shadow=0.07, fuzz=0.20, only_on=True)


# Per-mound character: (cell width, dome height, darkening with depth, pink coralline).
_CHARACTER = {
    0: (130, 26, 0.70, 0.45),
    1: (105, 34, 0.80, 0.55),
    2: (92, 30, 0.74, 0.65),
    3: (82, 36, 0.76, 0.40),
}


def _limestone(cv: P.Canvas, noise: P.Noise, poly: list | tuple,
               terrain: Terrain, index: int, mound: bool = True) -> None:
    """Shade opaque, pale, porous limestone with ledges, pits and coralline."""
    win = _bounds(poly, 22)
    x, y = P.grid(win)
    x, y = np.broadcast_arrays(x, y)
    offset = 301 + index * 37
    cell, dome_h, depth_dark, pink = _CHARACTER.get(index, (82, 12, 0.45, 0.4))
    wt = float(terrain.water_top)
    cover = _mask(noise, poly, win, offset, 13.0 if mound else 5.0)
    floor = np.array([terrain.substrate_y(float(xx)) for xx in x[0]], np.float32)[None, :]
    cover *= P.clip01(floor + 4 - y)
    shadow = P.box_blur(cover, 8, 2)
    cv.darken(win, shadow * (1 - cover) * 0.40)

    coarse = noise.fbm(x, y, 67, 3, offset=offset)
    middle = noise.fbm(x, y, 17, 3, offset=offset + 9)
    fine = noise.fbm(x, y, 4.6, 2, offset=offset + 19)
    pore = P.smoothstep(fine, 0.55, 0.76)
    cavity = P.smoothstep(middle, 0.60, 0.77)
    seeds = P.jittered_seeds(noise.rng, win[1].start, win[0].start,
                             win[1].stop, win[0].stop, cell, cell * 0.68)
    wx = x + (middle - 0.5) * 50 + (coarse - 0.5) * 50
    wy = y + (coarse - 0.5) * 70 + (middle - 0.5) * 24
    f1, f2, ids = P.voronoi(wx, wy, seeds, cell, cell * 0.68,
                            (win[1].start, win[0].start))
    seam = np.exp(-np.maximum(f2 - f1, 0) / 2.6) if mound else np.zeros_like(cover)
    dome = np.sqrt(P.clip01(1 - (f1 / (cell * 0.46)) ** 2))
    edge = P.box_blur(cover, 6, 2)
    height = dome * (dome_h if mound else 5) + coarse * 13 + middle * 6
    height += fine * 1.8 - pore * 3.5 - cavity * 8 - seam * 7 + edge * 5
    lit = P.shade(height, ambient=0.42, diffuse=0.80)
    # Crevices and the undersides of stacked boulders stay dark.
    occlusion = P.clip01((P.box_blur(height, 9, 2) - height) / 9.0)
    dry_mask = 1 - P.smoothstep(y, wt - 8, wt + 2)
    lit *= 1 - (0.55 + 0.22 * dry_mask) * occlusion
    lit *= 1 - 0.22 * dry_mask * P.clip01(cavity + seam * 0.6)
    lit *= 0.90 + coarse * 0.20
    lit *= (1 - 0.40 * cavity) * (1 - 0.18 * pore) * (1 - 0.26 * seam)
    tint = noise.rng.uniform(0.90, 1.08, len(seeds)).astype(np.float32)[ids]
    depth = P.smoothstep(y, floor - 300, floor) * depth_dark
    dry_mask = 1 - P.smoothstep(y, wt - 8, wt + 2)
    base = P.mix(P.rgb(204, 190, 172), P.rgb(128, 122, 126), depth * 0.85)
    wet_comp = 1.0 + 0.20 * (1 - dry_mask)
    col = base * (lit * tint * 1.08 * wet_comp)[:, :, None]
    coral = P.smoothstep(noise.fbm(x, y, 29, 3, offset=offset + 51), 0.50, 0.68)
    col = P.mix(col, P.rgb(204, 160, 168) * (lit * 1.02)[:, :, None], coral * pink * 0.62)
    film = P.smoothstep(noise.fbm(x, y, 23, 2, offset=offset + 77), 0.58, 0.75) * depth
    col = P.mix(col, P.rgb(138, 142, 118) * lit[:, :, None], film * 0.30)
    # Pits stay tinted, never black.
    col = P.mix(col, P.rgb(74, 68, 78), P.clip01(cavity * 0.30 + pore * 0.10) * (1 - 0.3 * depth))
    # Slightly drier, lighter and warmer above the water.
    dry = 1 - P.smoothstep(y, wt - 8, wt + 2)
    col = col * (1 + 0.11 * dry)[:, :, None] + dry[:, :, None] * P.rgb(5, 2, -3)
    # Dark wet band just above the line.
    band = P.clip01((y - (wt - 10)) / 8.0) * (1 - P.smoothstep(y, wt - 0.5, wt + 2.5))
    col *= (1 - 0.30 * band)[:, :, None]
    cv.over(win, col, cover)

    # Pits of 3 to 14 px, some deep undercuts with a lit lower lip.
    valid = np.argwhere(cover > 0.96)
    count = min(len(valid), int(len(valid) / (230 if mound else 320)))
    for iy, ix in valid[noise.rng.choice(len(valid), count, replace=False)]:
        px, py = float(ix + win[1].start), float(iy + win[0].start)
        big = noise.rng.random() < 0.16
        rx = float(noise.rng.uniform(4.0, 7.0) if big else noise.rng.uniform(1.5, 4.0))
        ry = rx * float(noise.rng.uniform(0.40, 0.8))
        hole_win = P.window(px - rx - 3, py - ry - 3, px + rx + 3, py + ry + 4)
        hx, hy = P.grid(hole_win)
        d = np.sqrt(((hx - px) / rx) ** 2 + ((hy - py) / ry) ** 2)
        d += (noise.at(hx * 0.48, hy * 0.48) - 0.5) * 0.30
        a = P.clip01((1 - d) * 3)
        c = cv.color[hole_win]
        top = P.clip01(1 - (hy - py + ry) / (ry * 2.2))
        c *= (1 - a * (0.38 + 0.22 * top))[:, :, None]
        lip = P.clip01(1 - np.abs(d - 1) * 3.5) * P.clip01((hy - py) / ry)
        c += lip[:, :, None] * P.rgb(30, 27, 26)


def _caves(cv: P.Canvas, noise: P.Noise, terrain: Terrain) -> P.Canvas:
    """Carve hollows and copy occluding rims and bridges."""
    front = P.Canvas()
    for cave in terrain.caves:
        win = _bounds(cave.interior, 12)
        x, y = P.grid(win)
        whole = P.mask_surface(cave.interior, win).astype(np.float32)
        if cave.kind == "tunnel":
            opening = np.zeros_like(whole)
            for mx, my, r in cave.mouths:
                d = np.sqrt((x - mx) ** 2 + (y - my) ** 2)
                opening = np.maximum(opening, P.clip01(r - 1 - d))
            opening *= whole
        else:
            opening = _mask(noise, cave.interior, win, 800 + cave.id)
        if cave.kind in ("grotto", "nest"):
            top = min(p[1] for p in cave.interior)
            bottom = max(p[1] for p in cave.interior)
            lip = top + (bottom - top) * 0.27
            uneven = noise.at(x / 9, y * 0 + cave.id) * 3
            opening *= P.clip01(y - lip + uneven)
        top = min(p[1] for p in cave.interior)
        bottom = max(p[1] for p in cave.interior)
        v = P.clip01((y - top) / max(1, bottom - top))
        texture = noise.fbm(x, y, 9, 3, offset=820 + cave.id)
        floor = P.smoothstep(v, 0.48, 1)
        col = P.rgb(6, 10, 16) + floor[:, :, None] * P.rgb(47, 45, 41)
        col = col * (0.73 + texture * 0.48)[:, :, None]
        blurred = P.box_blur(opening, 2, 2)
        gy, gx = np.gradient(blurred)
        rim = P.clip01(P.box_blur(opening, 4, 2) * 2.4) * (1 - opening)
        cv.color[win] *= (1 - rim * P.clip01(gy * 3 + np.abs(gx)) * 0.60)[:, :, None]
        cv.color[win] += (rim * P.clip01(-gy * 4))[:, :, None] * P.rgb(36, 31, 32)
        cv.over(win, col, opening * cv.alpha[win])
        hidden = np.maximum(whole * (1 - opening), rim)
        front.alpha[win] = np.maximum(front.alpha[win], hidden * cv.alpha[win])
    front.color = cv.color.copy()
    return front


def _foot_shadow(cv: P.Canvas, terrain: Terrain, poly: list | tuple) -> None:
    """Soft contact shadow on the sand along the foot of a mound."""
    x0, x1 = min(p[0] for p in poly) - 20, max(p[0] for p in poly) + 20
    win = P.window(x0, 600, x1, 700)
    x, y = P.grid(win)
    floor = np.array([terrain.substrate_y(float(xx)) for xx in x[0]], np.float32)[None, :]
    rock = P.mask_surface(poly, win).astype(np.float32)
    near = P.box_blur(rock, 10, 2)
    d = y - floor
    sh = near * np.exp(-np.maximum(d, 0) / 11.0) * (d > -3) * 0.42
    cv.darken(win, P.clip01(sh))


def _banks(cv: P.Canvas, noise: P.Noise, terrain: Terrain, bed: np.ndarray) -> None:
    """Bank sand against the mound feet, then scatter shells and rubble."""
    rng = noise.rng
    for i, poly in enumerate([terrain.land_polygon, *terrain.reef_mounds]):
        left, right = min(p[0] for p in poly), max(p[0] for p in poly)
        base = [p for p in poly if p[1] > 640]
        lx = min(p[0] for p in base) if base else left
        rx = max(p[0] for p in base) if base else right
        humps = ((lx + 12, 26.0, 4.5 + rng.uniform(0, 2)), (rx - 10, 30.0, 5.0 + rng.uniform(0, 2)),
                 ((lx + rx) / 2 + rng.uniform(-40, 40), 34.0, 2.5))
        hardscape_bed.bank(cv, noise, terrain, bed, max(0, lx - 20), min(W - 1, rx + 20), humps,
                           0.5, 22.0, 940 + i)
    for poly in [terrain.land_polygon, *terrain.reef_mounds]:
        _foot_shadow(cv, terrain, poly)
    hardscape_marine_shells.paint_shells(cv, noise, terrain)


def _item_shadow(item: P.Canvas, terrain: Terrain, rock: list, left: float, right: float) -> None:
    """Translucent contact shadow on the sand around a movable stone (moves with it)."""
    win = P.window(left - 26, 600, right + 26, 712)
    x, y = P.grid(win)
    floor = np.array([terrain.substrate_y(float(xx)) for xx in x[0]], np.float32)[None, :]
    mask = P.mask_surface(rock, win).astype(np.float32)
    near = P.box_blur(mask, 9, 2)
    d = y - floor
    a = near * np.exp(-np.maximum(d, 0) / 9.0) * (d > -1) * 0.55
    a *= 1 - item.alpha[win]
    item.over(win, np.broadcast_to(P.rgb(36, 38, 40), a.shape + (3,)), P.clip01(a).astype(np.float32))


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


def _paint(world: World) -> dict[str, pygame.Surface]:
    """Paint layout-independent marine surfaces for disk caching."""
    noise = P.Noise(np.random.default_rng(world.seed + 7319))
    layout = Layout(tank_id=world.tank_id)
    terrain = Terrain(layout)
    cv = P.Canvas()
    _sand(cv, noise, terrain)
    bed = cv.color.copy()
    _limestone(cv, noise, terrain.land_polygon, terrain, 0)
    for i, poly in enumerate(terrain.reef_mounds):
        _limestone(cv, noise, poly, terrain, i + 1)
    _banks(cv, noise, terrain, bed)
    hardscape_marine_roots.paint_roots(cv, noise, terrain)
    front = _caves(cv, noise, terrain)
    surfaces = {
        "backdrop": _backdrop(noise),
        "terrain": P.to_surface(cv.color, cv.alpha).convert_alpha(),
        "wet": _wet(cv, terrain, noise),
        "front": P.to_surface(front.color, front.alpha).convert_alpha(),
    }
    stones = [p for p in layout.items.values() if p.kind == "stone"]
    for i, (placement, rock) in enumerate(zip(stones, terrain.rocks, strict=True)):
        item = P.Canvas()
        _limestone(item, noise, rock, terrain, i + 30, mound=False)
        left, right = min(p[0] for p in rock), max(p[0] for p in rock)
        hardscape_bed.bank(item, noise, terrain, bed, left - 14, right + 14,
                           ((left + 6, 20.0, 3.0), (right - 4, 22.0, 4.0)),
                           0.5, 18.0, 901 + i)
        _item_shadow(item, terrain, rock, left, right)
        surf = P.to_surface(item.color, item.alpha).convert_alpha()
        rect = surf.get_bounding_rect()
        surfaces[f"item_{placement.id}_{rect.x}_{rect.y}"] = surf.subsurface(rect).copy()
    return surfaces


def build(world: World) -> Module:
    """Build marine scenery without altering freshwater artwork."""
    from .hardscape import (ITEM_KEY, _BackdropLayer, _Item, _ItemLayer,
                            _RowLayer, _TerrainLayer, _tiles, _wet_blocks)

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
        _RowLayer(Z.ROCK_FRONT, surfaces["front"]),
    ])
