"""Caves carved into the left rock (holes, crevice, grotto, tunnel, nest, burrows).

Owner: hardscape agent. Build time only. :func:`carve` paints the hollows into the terrain canvas
(dark depth, shaded inner walls, lit lower lips, moss on the rims, roots over the grotto, sand and
pebbles on the floors) and returns a second canvas for ``layers.ROCK_FRONT``: copies of the final
terrain pixels where rock must hide an animal that is inside a cave (a thin rim around every
opening, the grotto/nest overhang and the bridge over the tunnel passage). Because they are copies
of the terrain, ROCK_FRONT is invisible until an animal is behind it.
"""

from __future__ import annotations

import math

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core.terrain import Cave, Terrain

from . import hardscape_paint as P
from .hardscape_land import Palette

W, H = C.WIDTH, C.HEIGHT
WY = float(C.WATER_TOP)

# Per kind: edge irregularity (px), warp feature size (px), overhang fraction of the half height.
_WARP = {"grotto": (6.5, 15.0), "tunnel": (4.0, 9.0), "hole": (4.2, 7.0), "crevice": (1.8, 8.0),
         "nest": (4.5, 11.0), "burrow": (3.4, 8.0)}
_LIP = {"grotto": 0.40, "nest": 0.34}   # fraction of ry that stays as an overhanging lip

DEEP_WATER = P.rgb(1, 5, 6)       # back of an underwater hollow
FLOOR_WATER = P.rgb(34, 54, 48)     # lit floor near the mouth, underwater
DEEP_SOIL = P.rgb(6, 4, 3)
FLOOR_SOIL = P.rgb(58, 44, 30)


def _poly_bbox(poly, pad: int):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad


def _warped_mask(noise: P.Noise, poly, win: P.Window, amp: float, cell: float, seed: float) -> np.ndarray:
    """Polygon coverage sampled through a noise warp (irregular, eroded outline), soft edge."""
    x, y = P.grid(win)
    x, y = np.broadcast_arrays(x, y)
    big = P.mask_surface(poly, win).astype(np.float32)
    wx = (noise.fbm(x, y, cell, 3, offset=seed) - 0.5) * 2.0 * amp
    wy = (noise.fbm(x, y, cell, 3, offset=seed + 17.0) - 0.5) * 2.0 * amp
    h, w = big.shape
    sx = np.clip(np.arange(w)[None, :] + np.round(wx).astype(np.int32), 0, w - 1)
    sy = np.clip(np.arange(h)[:, None] + np.round(wy).astype(np.int32), 0, h - 1)
    return P.box_blur(big[sy, sx], 1, 1)


def _disc_poly(cx: float, cy: float, r: float, n: int = 20):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def _strokes(cv: P.Canvas, win: P.Window, lines, color: np.ndarray, width: int = 1) -> None:
    """Composite anti-aliased-ish polylines (roots, hairs) given as lists of (x, y, alpha)."""
    ys, xs = win
    surf = pygame.Surface((xs.stop - xs.start, ys.stop - ys.start), pygame.SRCALPHA, 32)
    for pts, a, wd in lines:
        pygame.draw.lines(surf, (255, 255, 255, int(a * 255)), False,
                          [(px - xs.start, py - ys.start) for px, py in pts], wd)
    alpha = pygame.surfarray.array_alpha(surf).T.astype(np.float32) / 255.0
    col = np.broadcast_to(color, alpha.shape + (3,))
    cv.over(win, col, alpha)


def _rim_points(mask: np.ndarray, win: P.Window, step: int, rng: np.random.Generator):
    """Points just outside the upper half of a hollow's outline (for moss and soil crumbs)."""
    ys, xs = win
    top = (mask > 0.5) & ~np.roll(mask > 0.5, 1, axis=0)   # first hollow pixel under solid rock
    yy, xx = np.nonzero(top)
    order = rng.permutation(len(yy))[:: max(1, step)]
    return [(float(xx[i] + xs.start), float(yy[i] + ys.start)) for i in order]


def _carve_hollow(cv: P.Canvas, noise: P.Noise, cave: Cave, m: np.ndarray, win: P.Window,
                  pal: Palette, land: bool) -> np.ndarray:
    """Shade one hollow described by coverage ``m``; returns the rim zone weight (0..1)."""
    x, y = P.grid(win)
    x, y = np.broadcast_arrays(x, y)
    rng = noise.rng
    deep_c, floor_c = (DEEP_SOIL, FLOOR_SOIL) if land else (DEEP_WATER, FLOOR_WATER)

    solid = m > 0.5
    ys_, xs_ = np.nonzero(solid)
    if len(ys_) == 0:
        return np.zeros_like(m)
    top, bot = ys_.min() + win[0].start, ys_.max() + win[0].start
    # Normalised height inside the hollow: 0 at the ceiling, 1 at the floor.
    v = P.clip01((y - top) / max(bot - top, 1.0))
    e = P.box_blur(m, 6, 2)
    deep = P.clip01((e - 0.35) / 0.5)
    floor = P.smoothstep(v, 0.50, 1.0)
    # Light only reaches the floor near the mouth: darker towards the middle, strongest low.
    lit = floor * (0.35 + 0.65 * (1.0 - deep * 0.55))
    col = P.mix(np.broadcast_to(deep_c, m.shape + (3,)).astype(np.float32), floor_c, lit * 0.85)
    # Rough back wall, with a faint vertical gradient of the lit rock behind.
    wall = noise.fbm(x, y, 7.0, 3, offset=210.0 + cave.id * 13.0)
    col *= (0.70 + 0.65 * wall)[:, :, None]
    col *= (1.0 - 0.7 * P.smoothstep(v, 0.0, 0.40) * (1.0 - floor))[:, :, None]  # ceiling shadow

    # Outer rim: the lower lip catches light, the upper lip and the sides fall into shadow.
    b = P.box_blur(m, 2, 2)
    gy, gx = np.gradient(b)
    zone = P.clip01(P.box_blur(m, 5, 2) * 2.4) * (1.0 - m)          # outside, a few px wide
    lip_lit = P.clip01(-gy * 5.0)
    lip_dark = P.clip01(gy * 4.0 + np.abs(gx) * 1.2)
    ground = cv.color[win]
    rim = ground * (1.0 + 1.05 * lip_lit * zone - 0.70 * lip_dark * zone)[:, :, None]
    # A thin dark seam where rock meets the opening.
    seam = P.clip01((b - 0.12) * 2.5) * (1.0 - m)
    rim *= (1.0 - 0.65 * seam)[:, :, None]

    mm = m[:, :, None]
    cv.color[win] = rim * (1.0 - mm) + col * mm
    # Inside the hollow also take the (dimmed) rock texture of the inner wall: keeps it a cut in
    # the same stone instead of a flat gradient.
    cv.color[win] += ground * 0.42 * (mm * (1.0 - deep[:, :, None]) ** 2)
    return zone


def _moss_on_rim(cv: P.Canvas, noise: P.Noise, m: np.ndarray, win: P.Window, pal: Palette,
                 land: bool, count_step: int, rmax: float) -> None:
    rng = noise.rng
    pts = _rim_points(m, win, count_step, rng)
    for px, py in pts:
        r = float(rng.uniform(2.0, rmax))
        k = float(rng.uniform(0.0, 1.0))
        col = P.mix(pal.moss_dark, pal.moss, k)
        if not land:
            col = col * P.rgb(0.90, 0.82, 0.78)
        if rng.random() < 0.25:
            col = P.mix(col, pal.moss_light, 0.5)
        P.clump(cv, noise, px + float(rng.uniform(-2, 2)), py - r * 0.35, r * 1.5, r * 0.8,
                col.astype(np.float32), rough=0.5, shadow=0.0, fuzz=0.35)


def _pebbles(cv: P.Canvas, noise: P.Noise, m: np.ndarray, win: P.Window, pal: Palette,
             n: int, sand: bool) -> None:
    """Sand and a few pebbles on the floor of a hollow (lowest solid pixel of each column)."""
    rng = noise.rng
    ys, xs = win
    solid = m > 0.5
    cols = np.nonzero(solid.any(axis=0))[0]
    if len(cols) == 0:
        return
    floor_y = {int(c): int(np.nonzero(solid[:, c])[0].max()) for c in cols}
    if sand:
        # A soft sand bed along the floor: thicker towards the middle, matching the substrate.
        h, w = m.shape
        fy = np.full(w, -1000.0, np.float32)
        for c, f in floor_y.items():
            fy[c] = f

        yy = np.arange(h, dtype=np.float32)[:, None]
        x, y = P.grid(win)
        x, y = np.broadcast_arrays(x, y)
        depth = fy[None, :] - yy                                   # px above the floor line
        thick = 3.0 + 4.0 * noise.fbm(x, y * 0.0, 20.0, 2, offset=233.0)
        a_ = P.clip01(1.0 - depth / thick) * P.clip01(depth + 1.0) * P.clip01((m - 0.5) * 2.0)
        n_ = noise.fbm(x, y, 4.0, 2, offset=241.0)
        tone = pal.sand[None, None, :] * (0.34 + 0.22 * P.clip01(1.0 - depth / thick))[:, :, None] \
            * (0.8 + 0.4 * n_)[:, :, None]
        tone = tone * P.rgb(0.92, 1.0, 0.92)
        cv.over(win, tone.astype(np.float32), a_ * 0.92)
    for _ in range(n):
        c = int(rng.choice(cols))
        fy = floor_y[c]
        r = float(rng.uniform(1.6, 3.4))
        tone = (P.rgb(70, 74, 68) * float(rng.uniform(0.6, 1.1))).astype(np.float32)
        P.clump(cv, noise, c + xs.start, fy + ys.start - r * 0.5, r * 1.3, r * 0.8, tone,
                rough=0.35, shadow=0.0, fuzz=0.3)


def _roots(cv: P.Canvas, noise: P.Noise, win: P.Window, x0: float, x1: float, y: float, land: bool) -> None:
    """Thin roots and plant strands hanging over the lip of the grotto."""
    rng = noise.rng
    lines = []
    for _ in range(9):
        sx = float(rng.uniform(x0, x1))
        ln = float(rng.uniform(10, 34))
        sway = float(rng.uniform(-6, 6))
        pts = [(sx + sway * (t / ln) ** 1.5 + math.sin(t * 0.7 + sx) * 0.8, y - 3 + t) for t in np.arange(0, ln, 3.0)]
        lines.append((pts, 0.9, 1))
    _strokes(cv, win, lines, P.rgb(70, 54, 38) if land else P.rgb(58, 52, 36))
    hair = []
    for _ in range(14):
        sx = float(rng.uniform(x0, x1))
        ln = float(rng.uniform(5, 14))
        hair.append(([(sx, y - 2), (sx + float(rng.uniform(-3, 3)), y - 2 + ln)], 0.55, 1))
    _strokes(cv, win, hair, P.rgb(92, 112, 54))


def carve(cv: P.Canvas, noise: P.Noise, terrain: Terrain, pal: Palette) -> P.Canvas:
    """Carve every cave into ``cv`` (terrain canvas) and return the ROCK_FRONT canvas."""
    front = P.Canvas()
    front_alpha = np.zeros((H, W), np.float32)
    rng = noise.rng

    for cave in terrain.caves:
        land = cave.habitat == "land"
        amp, cell = _WARP[cave.kind]
        seed = 300.0 + cave.id * 29.0

        if cave.kind == "tunnel":
            # Only the two mouths are carved; the passage between them stays rock (the bridge).
            polys = [_disc_poly(mx, my, r - 1.5) for mx, my, r in cave.mouths]
            tube_bbox = _poly_bbox(cave.interior, 6)
        else:
            polys = [list(cave.interior)]
            tube_bbox = None

        for k, poly in enumerate(polys):
            x0, y0, x1, y1 = _poly_bbox(poly, 14)
            win = P.window(x0, y0, x1, y1)
            m = _warped_mask(noise, poly, win, amp, cell, seed + k * 7.0)
            if cave.kind in _LIP:
                # The upper part stays solid: an overhanging lip with a wavy lower edge.
                xx, yy = P.grid(win)
                xx, yy = np.broadcast_arrays(xx, yy)
                cx = sum(p[0] for p in cave.interior) / len(cave.interior)
                cy = sum(p[1] for p in cave.interior) / len(cave.interior)
                ry = (max(p[1] for p in cave.interior) - min(p[1] for p in cave.interior)) / 2.0
                edge = cy - _LIP[cave.kind] * ry + (noise.fbm(xx, yy * 0.0, 22.0, 3, offset=seed + 5.0) - 0.5) * 9.0 \
                    + 0.0 * xx
                lip = P.clip01((edge - yy) + 0.5)          # 1 above the edge
                lip = P.box_blur(lip, 1, 1)
                m = m * (1.0 - lip)
                lipmask = lip * (P.box_blur(P.mask_surface(poly, win).astype(np.float32), 2, 1) > 0.05)
            else:
                lipmask = None

            if cave.kind == "burrow":
                # Bare dug earth around the opening, with crumbs, before the hollow is cut.
                bx, by = sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)
                for _ in range(5):
                    P.clump(cv, noise, bx + float(rng.uniform(-9, 9)), by + float(rng.uniform(-3, 7)),
                            float(rng.uniform(9, 15)), float(rng.uniform(6, 10)),
                            (P.rgb(84, 62, 42) * float(rng.uniform(0.7, 1.05))).astype(np.float32),
                            rough=0.55, shadow=0.0, fuzz=0.45)
            zone = _carve_hollow(cv, noise, cave, m, win, pal, land)
            if cave.nest:
                # Sand drifted out of the nest over the rock foot.
                for dx, rx_, ry_ in ((-16, 16, 6), (4, 26, 8), (26, 18, 6)):
                    P.clump(cv, noise, 36 + dx, 640, rx_, ry_,
                            (pal.sand * 0.55 * P.rgb(0.86, 1.0, 0.92)).astype(np.float32),
                            rough=0.4, shadow=0.0, fuzz=0.35)

            # Floors: sand and pebbles for the grotto and the nest, a few stones elsewhere.
            if cave.kind in ("grotto", "nest"):
                _pebbles(cv, noise, m, win, pal, 6 if cave.kind == "grotto" else 9, sand=True)
            elif cave.kind in ("hole", "burrow"):
                _pebbles(cv, noise, m, win, pal, 2, sand=False)

            # Moss and soil crumbs along the upper rim; more on the land, less underwater.
            step = 7 if land else 7
            _moss_on_rim(cv, noise, m, win, pal, land, step, 5.0 if land else 4.0)
            if cave.kind == "grotto":
                _roots(cv, noise, win, cx - 50, cx + 54, cy - _LIP["grotto"] * ry + 2.0, False)
                _moss_on_rim(cv, noise, np.where(lipmask > 0.5, 1.0, 0.0).astype(np.float32), win, pal,
                             False, 3, 5.5)

            # Rim ring in front: a few px of rock around the opening (plus the lip/overhang).
            ring = P.clip01(P.box_blur(m, 3, 2) * 2.6) * (1.0 - m)
            ring = np.minimum(ring, 1.0) * (1.0 - P.clip01(m * 2.0))
            fa = ring * (0.0 + 1.0)
            if cave.kind == "crevice":
                fa = fa * 0.7
            if lipmask is not None:
                fa = np.maximum(fa, lipmask)
            front_alpha[win] = np.maximum(front_alpha[win], fa.astype(np.float32))

        if cave.kind == "tunnel":
            # The bridge: the whole passage, except the mouths. Same pixels as the terrain below.
            x0, y0, x1, y1 = tube_bbox
            win = P.window(x0, y0, x1, y1)
            tube = P.box_blur(P.mask_surface(cave.interior, win).astype(np.float32), 1, 1)
            holes = np.zeros_like(tube)
            for mx, my, r in cave.mouths:
                holes = np.maximum(holes, P.box_blur(P.mask_surface(_disc_poly(mx, my, r + 1.0), win)
                                                      .astype(np.float32), 1, 1))
            bridge = tube * (1.0 - holes)
            front_alpha[win] = np.maximum(front_alpha[win], bridge.astype(np.float32))

    # Copy the final terrain pixels (rim shading, moss, roots included) where the front covers.
    front.color = cv.color.copy()
    front.alpha = front_alpha * cv.alpha
    return front
