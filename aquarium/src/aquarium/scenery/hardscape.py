"""Backdrop, land/moss, substrate, rocks, driftwood (pre-rendered at build).

Owner: hardscape agent. Layers: ``BACKDROP`` (opaque cork/rock back wall) and
``TERRAIN`` (land + moss + substrate + Seiryu rocks + spider driftwood).
Everything is painted once in :func:`build` (numpy fBm textures + pygame detail
drawing), converted to display surfaces, and per frame only blitted (plus the
wet-moss variant cropped to the land above the waterline, blended by
``world.wetness``). Silhouettes and shapes follow ``core.terrain`` polygons,
with noisy / mossy edges so no long straight polygon edge survives.
"""

from __future__ import annotations

import math
import random

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z
from aquarium.core.protocols import Module

W, H = C.WIDTH, C.HEIGHT
WATER_Y = float(C.WATER_TOP)


# --------------------------------------------------------------------- helpers
def _resize(arr: np.ndarray, h: int, w: int) -> np.ndarray:
    """Bilinear resize of a 2-D float array to (h, w)."""
    sh, sw = arr.shape
    ys = np.clip((np.arange(h) + 0.5) * sh / h - 0.5, 0, sh - 1)
    y0 = np.floor(ys).astype(int)
    y1 = np.minimum(y0 + 1, sh - 1)
    fy = (ys - y0)[:, None]
    tmp = arr[y0] * (1.0 - fy) + arr[y1] * fy
    xs = np.clip((np.arange(w) + 0.5) * sw / w - 0.5, 0, sw - 1)
    x0 = np.floor(xs).astype(int)
    x1 = np.minimum(x0 + 1, sw - 1)
    fx = (xs - x0)[None, :]
    return tmp[:, x0] * (1.0 - fx) + tmp[:, x1] * fx


def _fbm(rng: np.random.Generator, h: int, w: int, cells: tuple[int, ...]) -> np.ndarray:
    """Fractal value noise in ~[0, 1]; ``cells`` are the noise cell sizes in px."""
    out = np.zeros((h, w), dtype=np.float32)
    total = 0.0
    for i, cell in enumerate(cells):
        weight = 0.55 ** i
        gh = max(2, int(round(h / cell)) + 1)
        gw = max(2, int(round(w / cell)) + 1)
        out += weight * _resize(rng.random((gh, gw), dtype=np.float32), h, w)
        total += weight
    return out / total


def _clip01(a: np.ndarray) -> np.ndarray:
    return np.clip(a, 0.0, 1.0)


def _smoothstep(a: np.ndarray, lo: float, hi: float) -> np.ndarray:
    t = _clip01((a - lo) / max(1e-6, hi - lo))
    return t * t * (3.0 - 2.0 * t)


def _surface_from_rgb(rgb: np.ndarray, alpha: np.ndarray | None = None) -> pygame.Surface:
    """Float RGB array (H, W, 3) (+ optional alpha 0..1) -> Surface."""
    img = np.clip(rgb, 0, 255).astype(np.uint8)
    hh, ww = img.shape[:2]
    if alpha is None:
        surf = pygame.Surface((ww, hh))
    else:
        surf = pygame.Surface((ww, hh), pygame.SRCALPHA)
        arr_a = pygame.surfarray.pixels_alpha(surf)
        arr_a[:, :] = (np.clip(alpha, 0.0, 1.0) * 255.0).astype(np.uint8).T
        del arr_a
    arr3 = pygame.surfarray.pixels3d(surf)
    arr3[:, :, :] = img.transpose(1, 0, 2)
    del arr3
    return surf


def _mask_surface(points, w: int = W, h: int = H, offset=(0, 0)) -> pygame.Surface:
    """Black surface with a white filled polygon (optionally offset coords)."""
    surf = pygame.Surface((w, h))
    surf.fill((0, 0, 0))
    ox, oy = offset
    pygame.draw.polygon(surf, (255, 255, 255),
                          [(int(x - ox), int(y - oy)) for x, y in points])
    return surf


def _mask_bool(points) -> np.ndarray:
    return pygame.surfarray.array_red(_mask_surface(points)).T > 0


def _softened_mask(points, blur: int) -> np.ndarray:
    """Polygon mask (H, W) float 0..1 with a few px of soft edge."""
    surf = _mask_surface(points)
    if blur > 0:
        surf = pygame.transform.box_blur(surf, blur)
    return pygame.surfarray.array_red(surf).T.astype(np.float32) / 255.0


def _smooth_polygon(points, rng: random.Random, jitter: float = 3.0,
                    iterations: int = 2) -> list[tuple[float, float]]:
    """Subdivide + jitter midpoints, then Chaikin corner-cutting: a rounded,
    irregular outline that stays within a few px of the original polygon."""
    pts: list[tuple[float, float]] = []
    n = len(points)
    for i in range(n):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        length = max(1.0, math.hypot(dx, dy))
        nx, ny = -dy / length, dx / length
        pts.append((float(x0), float(y0)))
        for t in (0.33, 0.66):
            off = rng.uniform(-jitter, jitter)
            pts.append((x0 + dx * t + nx * off, y0 + dy * t + ny * off))
    for _ in range(iterations):
        out: list[tuple[float, float]] = []
        m = len(pts)
        for i in range(m):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % m]
            out.append((x0 * 0.75 + x1 * 0.25, y0 * 0.75 + y1 * 0.25))
            out.append((x0 * 0.25 + x1 * 0.75, y0 * 0.25 + y1 * 0.75))
        pts = out
    return pts


def _dist_to_segment(yy: np.ndarray, xx: np.ndarray, a, b) -> np.ndarray:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    t = _clip01(((xx - ax) * dx + (yy - ay) * dy) / max(1.0, denom))
    px, py = ax + t * dx, ay + t * dy
    return np.hypot(xx - px, yy - py)


def _leaf_points(cx: float, cy: float, length: float, width: float, ang: float):
    """Pointed-ellipse leaf outline."""
    pts = []
    for i in range(13):
        t = i / 12.0
        along = (t - 0.5) * length
        half = width * 0.5 * math.sin(math.pi * min(1.0, t * 1.15))
        ca, sa = math.cos(ang), math.sin(ang)
        pts.append((cx + along * ca - half * sa, cy + along * sa + half * ca))
    for i in range(11, -1, -1):
        t = i / 12.0
        along = (t - 0.5) * length
        half = width * 0.5 * math.sin(math.pi * min(1.0, t * 1.15))
        ca, sa = math.cos(ang), math.sin(ang)
        pts.append((cx + along * ca + half * sa, cy + along * sa - half * ca))
    return pts


def _make_tiles(surf: pygame.Surface, band_h: int = 72, gap_min: int = 28):
    """Trimmed alpha tiles of a surface: horizontal bands split at wide
    transparent column gaps, each tile cropped to its alpha bounding box.
    Blitting these never touches fully transparent open-water areas."""
    w_s, h_s = surf.get_size()
    alpha_xy = pygame.surfarray.array_alpha(surf)  # (W, H)
    tiles = []
    for by0 in range(0, h_s, band_h):
        by1 = min(h_s, by0 + band_h)
        occ = alpha_xy[:, by0:by1].max(axis=1) > 0
        if not occ.any():
            continue
        segs: list[tuple[int, int]] = []
        start = None
        gap = 0
        last = None
        for x in range(w_s):
            if occ[x]:
                if start is None:
                    start = x
                last = x
                gap = 0
            elif start is not None:
                gap += 1
                if gap >= gap_min:
                    segs.append((start, last + 1))
                    start = None
                    gap = 0
        if start is not None:
            segs.append((start, last + 1))
        for sx0, sx1 in segs:
            rows = np.where(alpha_xy[sx0:sx1, by0:by1].max(axis=0) > 0)[0]
            if len(rows) == 0:
                continue
            ry0, ry1 = by0 + int(rows[0]), by0 + int(rows[-1]) + 1
            tile = surf.subsurface((sx0, ry0, sx1 - sx0, ry1 - ry0)).copy().convert_alpha()
            tiles.append((tile, (sx0, ry0)))
    return tiles


def _lerp_color(c0, c1, t: float):
    return tuple(int(round(a + (b - a) * t)) for a, b in zip(c0, c1))


# --------------------------------------------------------------------- backdrop
def _build_backdrop(world) -> pygame.Surface:
    rng = np.random.default_rng(world.seed + 101)
    py_rng = random.Random(world.seed + 202)

    fbm_low = _fbm(rng, H, W, (160, 80))
    fbm_mid = _fbm(rng, H, W, (48, 24, 12))
    grain = rng.random((H, W), dtype=np.float32)
    streak = _resize(rng.random((24, 220), dtype=np.float32), H, W)  # vertical fissures

    base = np.array([114.0, 101.0, 86.0], dtype=np.float32)
    rgb = base[None, None, :] * (0.78 + 0.42 * fbm_low)[:, :, None]
    rgb *= (0.90 + 0.20 * fbm_mid)[:, :, None]
    rgb *= (0.97 + 0.06 * (grain - 0.5))[:, :, None]

    # Cork bark plates read through the low/mid fBm contrast above; only the
    # fissures between them are drawn explicitly (soft, broken, never rings).
    # Vertical fissures: short dark streaks where the stretched noise is low.
    fissure = _clip01((0.30 - streak) / 0.22) * _smoothstep(fbm_mid, 0.48, 0.78)
    rgb *= (1.0 - 0.30 * fissure)[:, :, None]

    # Patches of dark moss, stronger low / in the plate hollows.
    moss_n = _fbm(rng, H, W, (110, 55, 26))
    moss_mask = _smoothstep(moss_n, 0.63, 0.83) * (0.35 + 0.65 * _clip01((streak - 0.25) / 0.5))
    moss_col = np.array([64.0, 76.0, 54.0], dtype=np.float32) * (0.8 + 0.4 * fbm_mid)[:, :, None]
    rgb = rgb * (1.0 - moss_mask[:, :, None] * 0.55) + moss_col * (moss_mask[:, :, None] * 0.55)

    # Lamp from the top: brighter at the top, darker at the bottom; slight cool
    # distance tint deep down (render adds the real water tint later).
    ygrad = (1.18 - 0.46 * (np.arange(H, dtype=np.float32) / H))[:, None]
    rgb *= ygrad[:, :, None]
    cool = np.array([92.0, 100.0, 100.0], dtype=np.float32)
    deep = (0.16 * _clip01((np.arange(H, dtype=np.float32)[:, None] - WATER_Y) / 300.0))[:, :, None]
    rgb = rgb * (1.0 - deep) + cool[None, None, :] * deep
    # Gentle side shading so the wall does not feel flat.
    xgrad = 1.0 - 0.10 * np.abs(np.arange(W, dtype=np.float32)[None, :] - W / 2.0) / (W / 2.0)
    rgb *= xgrad[:, :, None]

    surf = _surface_from_rgb(rgb).convert()

    # Far, blurred, dim plant silhouettes (background plants behind the water).
    sil = pygame.Surface((W, H), pygame.SRCALPHA)
    sil.fill((0, 0, 0, 0))
    for cx in (730, 900, 1060, 1200):
        base_y = H - py_rng.uniform(10, 40)
        top_y = base_y - py_rng.uniform(200, 330)
        sway = py_rng.uniform(-24, 24)
        stem = [(cx, base_y), (cx + sway * 0.4, (base_y + top_y) / 2), (cx + sway, top_y)]
        pygame.draw.lines(sil, (80, 92, 70, 80), False, stem, 4)
        for k in range(5):
            t = (k + 1) / 6.0
            lx = cx + sway * t + py_rng.uniform(-12, 12)
            ly = base_y + (top_y - base_y) * t
            ang = py_rng.uniform(-1.2, 1.2) + (0.9 if py_rng.random() < 0.5 else -0.9)
            leaf_col = (84, 100, 74, py_rng.randint(55, 90))
            pygame.draw.polygon(sil, leaf_col,
                                  _leaf_points(lx, ly, py_rng.uniform(55, 95),
                                               py_rng.uniform(15, 26), ang))
    sil = pygame.transform.gaussian_blur(sil, 7)
    surf.blit(sil, (0, 0))
    return surf


# ----------------------------------------------------------------------- terrain
class _BackdropLayer:
    z = Z.BACKDROP

    def __init__(self, surf: pygame.Surface) -> None:
        self.surf = surf

    def draw(self, screen, world) -> None:
        screen.blit(self.surf, (0, 0))


class _TerrainLayer:
    z = Z.TERRAIN

    def __init__(self, parts, wet_tiles, wetness: float) -> None:
        self.parts = parts            # list of (surf, (x, y)) dry tiles
        self.wet_tiles = wet_tiles    # list of (surf, (x, y)) wet tiles
        self._wet_q = round(float(np.clip(wetness, 0.0, 1.0)) * 16) / 16.0
        for surf, _pos in self.wet_tiles:
            surf.set_alpha(int(self._wet_q * 235))
        self._wet_time = -1.0

    def draw(self, screen, world) -> None:
        for surf, pos in self.parts:
            screen.blit(surf, pos)
        # Wet variant: re-alpha at most 4x/s, in 1/16 steps of world.wetness.
        q = round(float(np.clip(world.wetness, 0.0, 1.0)) * 16) / 16.0
        if q != self._wet_q and world.time - self._wet_time >= 0.25:
            self._wet_q = q
            self._wet_time = world.time
            for surf, _pos in self.wet_tiles:
                surf.set_alpha(int(q * 235))
        if self._wet_q > 0.01:
            for surf, pos in self.wet_tiles:
                screen.blit(surf, pos)


def build(world) -> Module:
    terrain = world.terrain
    rng = np.random.default_rng(world.seed + 303)
    py_rng = random.Random(world.seed + 404)

    yy = np.arange(H, dtype=np.float32)[:, None]
    xx = np.arange(W, dtype=np.float32)[None, :]
    top_col = np.array([terrain.top_y(x) for x in range(W)], dtype=np.float32)
    sub_col = np.array([terrain.substrate_y(x) for x in range(W)], dtype=np.float32)
    depth_below_top = yy - top_col[None, :]          # <0 above the land surface
    depth_below_sub = yy - sub_col[None, :]

    land_mask = _mask_bool(terrain.land_polygon)
    sub_pts = [(x, int(terrain.substrate_y(x))) for x in range(0, W + 1, 4)]
    sub_mask = _mask_bool(sub_pts + [(W, H), (0, H)])

    # ------------------------------------------------------------ substrate
    sub = np.zeros((H, W, 3), dtype=np.float32)
    sand_base = np.array([174.0, 157.0, 121.0], dtype=np.float32)
    sand_patch = _fbm(rng, H, W, (90, 45))
    grain = rng.random((H, W), dtype=np.float32)
    sand_factor = (0.90 + 0.18 * sand_patch) * (0.94 + 0.12 * grain)
    sub[:] = sand_base[None, None, :] * sand_factor[:, :, None]
    darker_sand = np.array([148.0, 130.0, 100.0], dtype=np.float32)
    pmask = _smoothstep(sand_patch, 0.55, 0.8)[:, :, None] * 0.35
    sub = sub * (1.0 - pmask) + darker_sand[None, None, :] * pmask
    # Shadow hugging the back edge of the sand bed.
    back_shadow = np.exp(-np.clip(depth_below_sub, 0.0, None) / 9.0)
    sub *= (1.0 - 0.30 * back_shadow)[:, :, None]
    # Darker front-glass band at the very bottom, with faint layer lines.
    band = _clip01((yy - (H - 32)) / 22.0)
    sub = sub * (1.0 - (band * 0.35)[:, :, None]) + np.array([126.0, 110.0, 86.0], dtype=np.float32)[None, None, :] * (band * 0.35)[:, :, None]
    for line_y in (H - 22, H - 12, H - 4):
        sub *= (1.0 - 0.07 * np.exp(-((yy - line_y) / 1.6) ** 2))[:, :, None]
    # Sparkle / dark grains.
    spark = _clip01((grain - 0.93) / 0.07)
    sub += (spark * 26.0)[:, :, None]
    sub -= (_clip01((0.06 - grain) / 0.06) * 22.0)[:, :, None]

    # ------------------------------------------------------------ land rock
    rock_n = _fbm(rng, H, W, (64, 32, 16, 8))
    strata_n = _fbm(rng, H, W, (180, 90))
    base_rock = np.array([108.0, 99.0, 86.0], dtype=np.float32)
    land = base_rock[None, None, :] * (0.80 + 0.38 * rock_n)[:, :, None]
    strata = 0.97 + 0.04 * np.sin(yy * 0.05 + strata_n * 2.5) + 0.02 * np.sin(yy * 0.018 + strata_n * 3.0)
    land *= strata[:, :, None]
    # Angular cracks: sparse ridged-noise lines, kept faint.
    ridge = 1.0 - np.abs(2.0 * _fbm(rng, H, W, (90, 45, 24)) - 1.0)
    crack = _clip01((ridge - 0.97) / 0.03)
    land *= (1.0 - 0.07 * crack)[:, :, None]
    # Ambient occlusion just below the surface lip and deep inside the mass.
    land *= (1.0 - 0.22 * np.exp(-np.clip(depth_below_top, 0, None) / 14.0))[:, :, None]
    land *= (1.0 - 0.20 * _clip01(depth_below_top / 260.0))[:, :, None]

    # Wet dark band just above the waterline, slimy brown-green below it.
    wet_band = np.exp(-(((yy - (WATER_Y - 9.0)) / 30.0) ** 2))
    land *= (1.0 - 0.14 * wet_band)[:, :, None]
    below = _clip01((yy - WATER_Y) / 90.0)[:, :, None]
    slime = np.array([82.0, 92.0, 64.0], dtype=np.float32) * (0.82 + 0.35 * rock_n)[:, :, None]
    land = land * (1.0 - below * 0.72) + slime * (below * 0.72)
    algae_n = _fbm(rng, H, W, (40, 20))
    algae = (_smoothstep(algae_n, 0.6, 0.85) * below[:, :, 0])[:, :, None]
    land = land * (1.0 - algae * 0.4) + np.array([58.0, 78.0, 46.0], dtype=np.float32)[None, None, :] * (algae * 0.4)
    # Extra rock relief underwater so the submerged face is not flat green.
    land *= (1.0 - below * (0.22 - 0.28 * rock_n)[:, :, None])

    # Moss carpets (main carpet follows the top surface; mottled patches all
    # over the exposed face above the water, denser higher up).
    patch = _fbm(rng, H, W, (46, 23, 12))
    patch_big = _fbm(rng, H, W, (120, 60))
    patch_mix = patch * 0.55 + patch_big * 0.45
    carpet = 10.0 + 44.0 * _smoothstep(patch_mix, 0.30, 0.72)
    moss_alpha = _clip01((carpet - depth_below_top) / 7.0)
    moss_alpha *= _clip01((WATER_Y - 3.0 - yy) / 12.0)
    height_f = 0.35 + 0.65 * _clip01((WATER_Y - yy) / 110.0)
    face_patch = _smoothstep(patch_mix, 0.34, 0.58) * height_f
    face_patch *= _clip01((WATER_Y - 6.0 - yy) / 16.0)
    moss_alpha = np.maximum(moss_alpha, face_patch * 0.95)
    moss_alpha = np.where(land_mask, moss_alpha, 0.0)

    moss_dark = np.array([38.0, 56.0, 32.0], dtype=np.float32)
    moss_mid = np.array([74.0, 104.0, 54.0], dtype=np.float32)
    moss_tip = np.array([104.0, 132.0, 74.0], dtype=np.float32)
    moss_n2 = _fbm(rng, H, W, (20, 10, 5))
    speck = rng.random((H, W), dtype=np.float32)
    tip_amt = _clip01(0.55 * moss_n2 + 0.45 * speck - 0.08)
    # Tips are brightest at the carpet surface, but face patches keep some.
    tip_amt *= 0.30 + 0.70 * _clip01(1.0 - depth_below_top / 20.0)
    tip_amt *= 0.45 + 0.55 * patch_mix
    moss_col = moss_dark[None, None, :] + (moss_mid - moss_dark)[None, None, :] * moss_n2[:, :, None]
    moss_col = moss_col * (1.0 - tip_amt[:, :, None] * 0.7) + moss_tip[None, None, :] * (tip_amt[:, :, None] * 0.7)
    # Darker under-layer at the bottom of the carpet.
    under = _clip01((depth_below_top - carpet * 0.55) / 8.0) * _clip01(carpet / 20.0)
    moss_col *= (1.0 - 0.35 * under)[:, :, None]
    land = land * (1.0 - moss_alpha[:, :, None]) + moss_col * moss_alpha[:, :, None]

    # Waterfall ledge: wet glossy dark stone + the little channel feeding it.
    chan_d = _dist_to_segment(yy, xx, (296, 138), terrain.waterfall_top)
    ledge_e = ((xx - 408.0) / 38.0) ** 2 + ((yy - 171.0) / 18.0) ** 2
    ledge_mask = np.clip(1.0 - ledge_e, 0.0, 1.0)
    glossy = np.array([54.0, 58.0, 50.0], dtype=np.float32) * (0.85 + 0.3 * rock_n)[:, :, None]
    chan_amt = (np.exp(-(chan_d / 6.5) ** 2) * 0.75)[:, :, None]
    land = land * (1.0 - chan_amt) + glossy * chan_amt
    lm = (ledge_mask * 0.85)[:, :, None]
    land = land * (1.0 - lm) + glossy * lm

    canvas = np.zeros((H, W, 3), dtype=np.float32)
    canvas[sub_mask] = sub[sub_mask]
    canvas[land_mask] = land[land_mask]
    # Sand settles against the foot of the land mass: where the substrate
    # polygon runs underneath the land, let sand dust over the rock base.
    dust = (_clip01((depth_below_sub - 3.0) / 12.0) * (sub_mask & land_mask))[:, :, None]
    canvas = canvas * (1.0 - dust * 0.92) + sub * (dust * 0.92)
    rock_any_mask = np.zeros((H, W), dtype=bool)
    for _rock in terrain.rocks:
        rock_any_mask |= _mask_bool(_rock)

    # ------------------------------------------------------------ Seiryu rocks
    rock_smooth: list[list[tuple[float, float]]] = []
    for rock in terrain.rocks:
        smooth = _smooth_polygon(rock, py_rng, jitter=4.0, iterations=1)
        rock_smooth.append(smooth)
        xs_r = [p[0] for p in smooth]
        ys_r = [p[1] for p in smooth]
        x0, x1 = int(max(0, min(xs_r) - 3)), int(min(W, max(xs_r) + 4))
        y0, y1 = int(max(0, min(ys_r) - 3)), int(min(H, max(ys_r) + 4))
        bw, bh = x1 - x0, y1 - y0
        # Soft contact shadow on the sand (expanded mask nudged down).
        sh_surf = _mask_surface(smooth, W, H)
        sh_surf = pygame.transform.box_blur(sh_surf, 5)
        sh_arr = pygame.surfarray.array_red(sh_surf).T.astype(np.float32) / 255.0
        sh_arr = np.roll(sh_arr, 5, axis=0) * sub_mask
        canvas *= (1.0 - 0.38 * sh_arr)[:, :, None]
        # Rock texture: grey-blue, top-lit vertical gradient, faint strata.
        rn = _fbm(rng, bh, bw, (28, 14, 7))
        vgrad = (1.16 - 0.38 * (np.arange(bh, dtype=np.float32) / max(1, bh)))[:, None]
        tex = np.array([120.0, 129.0, 135.0], dtype=np.float32)[None, None, :] \
            * (0.82 + 0.34 * rn)[:, :, None] * vgrad[:, :, None]
        tex *= (0.95 + 0.07 * np.sin(np.arange(bh, dtype=np.float32)[:, None] * 0.35 + rn * 5.0))[:, :, None]
        # Slight blue-grey depth toward the back (top of the bbox) is already
        # darkened by the gradient; keep colours muted.
        mask_surf = _mask_surface(smooth, bw, bh, offset=(x0, y0))
        mask_surf = pygame.transform.box_blur(mask_surf, 2)
        m = (pygame.surfarray.array_red(mask_surf).T.astype(np.float32) / 255.0)[:, :, None]
        region = canvas[y0:y1, x0:x1]
        canvas[y0:y1, x0:x1] = region * (1.0 - m) + tex * m

    # ------------------------------------------------------------ alpha + surface
    solid = pygame.surfarray.array_red(terrain.solid_surface).T > 0
    solid_surf = pygame.transform.box_blur(terrain.solid_surface, 1)
    alpha = pygame.surfarray.array_red(solid_surf).T.astype(np.float32) / 255.0
    for smooth in rock_smooth:
        rm = _softened_mask(smooth, 2)
        alpha = np.maximum(alpha, rm)
    alpha = np.where(solid, np.maximum(alpha, 0.92), alpha)  # no holes inside solids
    alpha = np.clip(alpha, 0.0, 1.0)

    dry = _surface_from_rgb(canvas, alpha)

    # ============================================================ detail pass
    # (pygame drawing on the SRCALPHA surface: opaque colours only, so the
    # alpha channel built above is never punched with translucent paint.)
    # -- Land edge bumps: break the long polygon edges (rock below, moss above).
    rock_cols = [(104, 96, 84), (92, 84, 72), (116, 106, 92), (84, 90, 68)]
    moss_cols = [(70, 98, 50), (88, 118, 62), (58, 84, 44), (96, 122, 66)]
    centroid = (330.0, 420.0)
    poly = terrain.land_polygon
    for i in range(len(poly)):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % len(poly)]
        seg_len = math.hypot(bx - ax, by - ay)
        steps = max(1, int(seg_len / 17))
        for s in range(steps + 1):
            t = s / steps
            px = ax + (bx - ax) * t + py_rng.uniform(-2, 2)
            py = ay + (by - ay) * t + py_rng.uniform(-2, 2)
            # Skip the outer screen borders.
            if px < 4 or py < 4 or px > W - 4 or py > H - 4:
                continue
            if py > WATER_Y + 10 and py_rng.random() < 0.55:
                continue  # sparser bumps on the submerged slope
            is_top = py < WATER_Y - 6 and (py - terrain.top_y(px)) < 26
            col = py_rng.choice(moss_cols if is_top else rock_cols)
            r = py_rng.uniform(3.5, 7.0)
            # Centre slightly inside the polygon so only a soft lobe crosses
            # the edge (no scalloped bead chain).
            ox = (centroid[0] - px) / max(1.0, math.hypot(centroid[0] - px, centroid[1] - py))
            oy = (centroid[1] - py) / max(1.0, math.hypot(centroid[0] - px, centroid[1] - py))
            cx, cy = px + ox * r * 0.35, py + oy * r * 0.35
            pygame.draw.ellipse(dry, col, (cx - r, cy - r * 0.75, r * 2, r * 1.5))

    # -- Moss clumps overhanging the top edge (tiny dots / cushions).
    for x in range(2, 485, 5):
        ty = terrain.top_y(x)
        if ty >= WATER_Y - 5:
            continue
        if patch[int(ty), x] < 0.22 and py_rng.random() < 0.6:
            continue
        cx = x + py_rng.uniform(-3, 3)
        cy = ty + py_rng.uniform(-4, 3)
        col = py_rng.choice(moss_cols + moss_cols + [(110, 138, 78)])
        r = py_rng.uniform(1.8, 3.8)
        pygame.draw.ellipse(dry, col, (cx - r, cy - r * 0.8, r * 2, r * 1.6))

    # -- Hanging roots from the mossy front edge.
    for sx in (452, 468, 440, 482, 420, 392, 358, 306):
        sy = terrain.top_y(sx) + py_rng.uniform(2, 6)
        length = py_rng.uniform(20, 44)
        sway = py_rng.uniform(-7, 7)
        pts = []
        for k in range(7):
            t = k / 6.0
            pts.append((sx + sway * t + py_rng.uniform(-1.5, 1.5), sy + length * t))
        pygame.draw.lines(dry, (104, 92, 66), False, pts, 2)
        pygame.draw.lines(dry, (78, 70, 50), False,
                          [(p[0] + 1, p[1]) for p in pts], 1)

    # -- Waterfall ledge gloss: pale flow streaks + specular dots.
    for _ in range(8):
        t = py_rng.random()
        sx = 372 + 44 * t + py_rng.uniform(-3, 3)
        sy = 160 + 18 * t + py_rng.uniform(-3, 3)
        pygame.draw.line(dry, (156, 166, 154), (sx, sy),
                         (sx + py_rng.uniform(6, 14), sy + py_rng.uniform(3, 7)), 1)
    for _ in range(6):
        cx = py_rng.uniform(384, 432)
        cy = py_rng.uniform(160, 182)
        pygame.draw.circle(dry, (190, 198, 188), (int(cx), int(cy)), 1)

    # -- Cracks on the exposed front face.
    for _ in range(4):
        sx = py_rng.uniform(430, 540)
        sy = terrain.top_y(sx) + py_rng.uniform(18, 60)
        pts = [(sx, sy)]
        for k in range(5):
            sx += py_rng.uniform(-6, 14)
            sy += py_rng.uniform(8, 20)
            pts.append((sx, sy))
        pygame.draw.lines(dry, (76, 72, 64), False, pts, 1)

    # -- Pebbles scattered on the sand (denser near the surface line).
    pebble_cols = [(156, 144, 122), (140, 130, 112), (168, 156, 134), (128, 120, 108),
                   (150, 134, 114), (118, 112, 104), (160, 146, 126), (136, 124, 108)]
    for _ in range(500):
        x = py_rng.uniform(20, W - 8)
        depth = py_rng.random() ** 1.8 * 54.0
        y = terrain.substrate_y(x) + 2.0 + depth
        if y > H - 10:
            continue
        # Only on visible sand: not on the land face (above its sand-dusted
        # foot) and not on the Seiryu rocks.
        if land_mask[int(y), int(x)] and depth < 4.0:
            continue
        if rock_any_mask[int(y), int(x)]:
            continue
        r = py_rng.uniform(1.4, 3.4)
        col = py_rng.choice(pebble_cols)
        pygame.draw.ellipse(dry, _lerp_color(col, (60, 52, 42), 0.35),
                            (x - r, y - r * 0.4 + 1, r * 2, r * 1.4))
        pygame.draw.ellipse(dry, col, (x - r, y - r * 0.62, r * 2, r * 1.4))

    # -- Rock veins, cracks and edge light (Seiryu white veins: short, pale,
    # mostly diagonal mineral lines, never bright lightning bolts).
    for rock, smooth in zip(terrain.rocks, rock_smooth):
        xs_r = [p[0] for p in rock]
        ys_r = [p[1] for p in rock]
        x0, x1 = min(xs_r), max(xs_r)
        y0, y1 = min(ys_r), max(ys_r)
        for _ in range(4):
            vx = py_rng.uniform(x0 + 10, x1 - 30)
            vy = y0 + py_rng.uniform(6, (y1 - y0) * 0.5)
            pts = [(vx, vy)]
            for _k in range(py_rng.randint(2, 4)):
                vx += py_rng.uniform(6, 14)
                vy += py_rng.uniform(-3, 8)
                pts.append((vx, vy))
            # Broken mineral dashes rather than one continuous line.
            for _i in range(len(pts) - 1):
                if py_rng.random() < 0.25:
                    continue
                pygame.draw.line(dry, (164, 172, 176), pts[_i], pts[_i + 1], 1)
            if py_rng.random() < 0.6:  # short branch
                bx, by = pts[py_rng.randrange(len(pts))]
                pygame.draw.line(dry, (162, 170, 174), (bx, by),
                                 (bx + py_rng.uniform(6, 16), by + py_rng.uniform(-2, 8)), 1)
            # Mineral speckle clustered along the vein.
            for _s in range(5):
                px_, py_ = pts[py_rng.randrange(len(pts))]
                pygame.draw.circle(dry, (172, 179, 181),
                                   (int(px_ + py_rng.uniform(-3, 3)),
                                    int(py_ + py_rng.uniform(-3, 3))), 1)
        for _ in range(2):
            vx = py_rng.uniform(x0 + 10, x1 - 20)
            vy = y0 + py_rng.uniform(8, (y1 - y0) * 0.4)
            pts = [(vx, vy)]
            for _k in range(3):
                vx += py_rng.uniform(4, 12)
                vy += py_rng.uniform(2, 10)
                pts.append((vx, vy))
            pygame.draw.lines(dry, (86, 94, 100), False, pts, 1)
        # Top edge light: short strokes just inside the upper polygon edges.
        cen = (sum(xs_r) / len(xs_r), sum(ys_r) / len(ys_r))
        for i in range(len(rock)):
            ax_, ay_ = rock[i]
            bx_, by_ = rock[(i + 1) % len(rock)]
            if ay_ > y0 + (y1 - y0) * 0.45 or by_ > y0 + (y1 - y0) * 0.45:
                continue
            pa = (ax_ + (cen[0] - ax_) * 0.10, ay_ + (cen[1] - ay_) * 0.10)
            pb = (bx_ + (cen[0] - bx_) * 0.10, by_ + (cen[1] - by_) * 0.10)
            pygame.draw.line(dry, (150, 158, 162), pa, pb, 1)

    # -- Driftwood: stepped cylinders, cylinder shading, bark grain, twigs.
    twig_specs = [  # (segment index, t along, absolute angle deg, length, radius)
        (0, 0.30, -28, 44, 4), (0, 0.58, -8, 34, 3), (0, 0.78, -38, 28, 3),
        (1, 0.35, -15, 38, 3), (1, 0.65, -35, 30, 3), (2, 0.40, -20, 24, 2),
    ]

    def wood_color(y: float, kind: str):
        wet_t = min(1.0, max(0.0, (y - WATER_Y) / 35.0))
        dry_c = {"base": (106, 82, 56), "hi": (142, 112, 78),
                 "dark": (72, 54, 38)}[kind]
        sub_c = {"base": (78, 80, 56), "hi": (104, 104, 74),
                 "dark": (52, 54, 40)}[kind]
        return _lerp_color(dry_c, sub_c, wet_t)

    def draw_branch(a, b, radius: float, taper_to: float | None = None) -> None:
        ax, ay = a
        bx, by = b
        dx, dy = bx - ax, by - ay
        length = max(1.0, math.hypot(dx, dy))
        ux, uy = dx / length, dy / length
        nx, ny = -uy, ux
        if ny > 0:  # normal pointing up-screen (light side)
            nx, ny = -nx, -ny
        steps = max(2, int(length / 4))
        r_end = radius if taper_to is None else taper_to
        for s in range(steps + 1):
            t = s / steps
            px, py = ax + dx * t, ay + dy * t
            r = radius + (r_end - radius) * t
            pygame.draw.circle(dry, wood_color(py, "dark"),
                               (int(px + nx * r * 0.38), int(py + ny * r * 0.38)), max(1, int(r * 0.62)))
            pygame.draw.circle(dry, wood_color(py, "base"), (int(px), int(py)), max(1, int(r)))
            pygame.draw.circle(dry, wood_color(py, "hi"),
                               (int(px + nx * r * 0.34), int(py + ny * r * 0.34)), max(1, int(r * 0.55)))
        # Bark grain along the branch.
        for off in (-0.55, -0.2, 0.18, 0.5):
            pts = []
            for s in range(9):
                t = s / 8.0
                wob = math.sin(t * 9.0 + off * 12.0) * radius * 0.12
                pts.append((ax + dx * t + nx * (off * radius + wob),
                            ay + dy * t + ny * (off * radius + wob)))
            base_col = wood_color((ay + by) / 2, "base")
            col = _lerp_color(base_col, (52, 44, 34), 0.45) if off < 0 else \
                _lerp_color(base_col, (170, 140, 104), 0.4)
            pygame.draw.lines(dry, col, False, pts, 1)

    for a, b, r in terrain.driftwood:
        draw_branch(a, b, float(r))
    for seg_i, t, ang_deg, length, rad in twig_specs:
        a, b, _r = terrain.driftwood[seg_i]
        sx = a[0] + (b[0] - a[0]) * t
        sy = a[1] + (b[1] - a[1]) * t
        ang1 = math.radians(ang_deg)
        mx = sx + math.cos(ang1) * length * 0.55
        my = sy + math.sin(ang1) * length * 0.55
        ang2 = ang1 + py_rng.uniform(-0.45, 0.45)  # bent second half
        ex = mx + math.cos(ang2) * length * 0.55
        ey = my + math.sin(ang2) * length * 0.55
        draw_branch((sx, sy), (mx, my), float(rad),
                    taper_to=max(1.2, rad * 0.6))
        draw_branch((mx, my), (ex, ey), max(1.2, rad * 0.6), taper_to=1.0)
    # Tuck the driftwood base into the moss where it leaves the land.
    for _ in range(10):
        cx = py_rng.uniform(434, 468)
        cy = py_rng.uniform(208, 236)
        col = py_rng.choice(moss_cols)
        r = py_rng.uniform(3.0, 6.5)
        pygame.draw.ellipse(dry, col, (cx - r, cy - r * 0.8, r * 2, r * 1.6))
    # Knots + submerged algae speckle on the wood.
    for kx, ky in [(520, 266), (668, 388), (786, 500)]:
        pygame.draw.circle(dry, (86, 68, 50), (kx, ky), 4)
        pygame.draw.circle(dry, (122, 98, 72), (kx - 1, ky - 1), 2)
    for _ in range(90):
        seg = py_rng.choice(terrain.driftwood)
        t = py_rng.random()
        px = seg[0][0] + (seg[1][0] - seg[0][0]) * t + py_rng.uniform(-seg[2], seg[2]) * 0.5
        py = seg[0][1] + (seg[1][1] - seg[0][1]) * t + py_rng.uniform(-seg[2], seg[2]) * 0.5
        if py > WATER_Y:
            pygame.draw.circle(dry, (88, 104, 62), (int(px), int(py)), py_rng.randint(1, 3))

    dry = dry.convert_alpha()

    # ------------------------------------------------------------ wet variant
    # Darker / more saturated copy of the land above the waterline (+ glints),
    # cropped tight so its per-frame blit is cheap.
    wx0, wy0, wx1, wy1 = 0, 52, 530, 266
    rgb_all = pygame.surfarray.array3d(dry).transpose(1, 0, 2).astype(np.float32)
    alpha_all = pygame.surfarray.array_alpha(dry).T.astype(np.float32) / 255.0
    crop_rgb = rgb_all[wy0:wy1, wx0:wx1].copy()
    crop_a = alpha_all[wy0:wy1, wx0:wx1].copy()
    cy = np.arange(wy0, wy1, dtype=np.float32)[:, None]
    land_crop = land_mask[wy0:wy1, wx0:wx1]
    gray = (0.299 * crop_rgb[:, :, 0] + 0.587 * crop_rgb[:, :, 1]
            + 0.114 * crop_rgb[:, :, 2])[:, :, None]
    wet_rgb = gray + (crop_rgb - gray) * 1.16
    wet_rgb *= 0.82
    glint_n = rng.random(crop_rgb.shape[:2], dtype=np.float32)
    glint = (_clip01((glint_n - 0.965) / 0.035) * land_crop)[:, :, None]
    wet_rgb += glint * 58.0
    ledge_g = np.clip(1.0 - (((np.arange(wx0, wx1, dtype=np.float32)[None, :] - 408.0) / 40.0) ** 2
                             + ((cy - 171.0) / 20.0) ** 2), 0.0, 1.0)
    wet_rgb += (ledge_g * 26.0)[:, :, None]
    above_fade = _clip01((WATER_Y + 8.0 - cy) / 10.0)
    wet_alpha = crop_a * above_fade * land_crop
    # Driftwood/roots above water also darken a little when misted.
    wet_alpha = np.maximum(wet_alpha, crop_a * above_fade * _clip01((crop_a - 0.5) * 2.0) * 0.35 *
                           (np.arange(wy0, wy1, dtype=np.float32)[:, None] < WATER_Y))
    wet = _surface_from_rgb(np.clip(wet_rgb, 0, 255), np.clip(wet_alpha, 0, 1))
    wet = wet.convert_alpha()

    # Trimmed tiles for both surfaces: open water is never alpha-blended.
    parts = _make_tiles(dry)
    wet_tiles = [(surf, (pos[0] + wx0, pos[1] + wy0))
                 for surf, pos in _make_tiles(wet, band_h=54)]

    backdrop = _build_backdrop(world)
    return Module(layers=[
        _BackdropLayer(backdrop),
        _TerrainLayer(parts, wet_tiles, world.wetness),
    ])
