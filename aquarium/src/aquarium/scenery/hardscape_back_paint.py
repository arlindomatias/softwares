"""Paint the background aquascape of :mod:`hardscape_back` (build time only).

One straight-alpha image per layer, pre-hazed. Owner: hardscape agent.
"""

from __future__ import annotations

import math

import numpy as np

from aquarium.core import config as C

from . import hardscape_back as D
from . import hardscape_paint as P
from .hardscape_land import Palette
from .hardscape_wood import _limb

W, H = C.WIDTH, C.HEIGHT
WY = float(C.WATER_TOP)

WATER_COLOR = P.rgb(30, 70, 64)
# (blend towards the water colour, darkening, extra darkening at the bottom)
HAZE = {"far": (0.18, 0.18, 0.16), "mid": (0.26, 0.19, 0.12)}


def paint_row(noise: P.Noise, pal: Palette, layer: str) -> P.Canvas:
    """Canvas of one row ("far" or "mid"), hazed and, for the far row, softened."""
    cv = P.Canvas()
    boulders = [b for b in D.BACK_BOULDERS if b.layer == layer]
    roots = [r for r in D.BACK_ROOTS if r.layer == layer]
    for i, boulder in enumerate(boulders):
        _boulder(cv, noise, pal, boulder, 31.0 + i * 7.0 + (50.0 if layer == "mid" else 0.0))
    for i, root in enumerate(roots):
        _wood(cv, noise, pal, root, 101.0 + i * 3.1)
    if layer == "mid":
        _pebbles(cv, noise, pal)
    _moss(cv, noise, pal, layer)
    _haze(cv, layer)
    if layer == "far":
        _soften(cv)
    return cv


def _wood(cv: P.Canvas, noise: P.Noise, pal: Palette, root: D.Root, seed_off: float) -> None:
    pts = np.array(root.points, np.float32)
    rad = np.array(root.radii, np.float32)
    # Shadow cast on whatever is already behind this root.
    for i in range(0, len(pts), 3):
        px, py, r = float(pts[i, 0]) + 7.0, float(pts[i, 1]) + 14.0, float(rad[i]) * 1.6 + 3.0
        win = P.window(px - r, py - r, px + r, py + r)
        gx, gy = P.grid(win)
        cv.darken(win, 0.14 * P.clip01(1.0 - np.hypot(gx - px, gy - py) / r) * cv.alpha[win])
    wood = Palette(tint=pal.tint, wood=pal.wood * P.rgb(1.00, 0.86, 0.82), moss=pal.moss)
    _limb(cv, noise, pts, rad, wood, seed_off)
    if float(rad[-1]) <= 3.6 and not root.name.startswith("rootlet"):
        _tip(cv, noise, wood, pts, rad, seed_off)


def _tip(cv: P.Canvas, noise: P.Noise, wood: Palette, pts: np.ndarray, rad: np.ndarray,
         seed_off: float) -> None:
    """Thin tapering sub-forks, a broken splintered stub with a pale cut end, a little moss."""
    rng = noise.rng
    n = len(pts)
    i0 = max(1, int(n * 0.80))
    base = pts[i0]
    head = pts[min(n - 1, i0 + 3)] - pts[max(0, i0 - 3)]
    ang0 = math.atan2(float(head[1]), float(head[0]))
    for k, side in enumerate((-1.0, 1.0)):
        ang = ang0 + side * float(rng.uniform(0.45, 0.8))
        length = float(rng.uniform(20.0, 34.0))
        m = max(4, int(length / 3.0))
        sub = []
        for j in range(m + 1):
            t = j / m
            a = ang + side * 0.5 * t * t + float(rng.normal(0, 0.05))
            sub.append((float(base[0]) + math.cos(a) * length * t, float(base[1]) + math.sin(a) * length * t))
        r0 = max(1.6, float(rad[i0]) * 0.62)
        radii = np.linspace(r0, 0.6, m + 1).astype(np.float32)
        _limb(cv, noise, np.array(sub, np.float32), radii, wood, seed_off + 13.0 + k)
        # A second-order twig and moss on the fork.
        mx, my = sub[m // 2]
        for _ in range(3):
            c = wood.moss * float(rng.uniform(0.6, 1.1)) * wood.tint
            r = float(rng.uniform(1.8, 3.2))
            P.clump(cv, noise, mx + float(rng.normal(0, 3)), my - 1.0, r, r * 0.75, c.astype(np.float32),
                    rough=0.6, shadow=0.15, fuzz=0.7)
    # Broken stub at the very tip: pale flat cut end plus splinters.
    tip = pts[-1]
    back = pts[max(0, n - 5)]
    ang = math.atan2(float(tip[1] - back[1]), float(tip[0] - back[0]))
    r = max(1.6, float(rad[-1]))
    cut = wood.wood * P.rgb(1.45, 1.38, 1.22)
    for sx in (0.0, 1.0, 2.0):
        a = ang + float(rng.uniform(-0.5, 0.5))
        L = r * float(rng.uniform(1.4, 3.0)) + sx
        p = np.array([(float(tip[0]) + math.cos(a) * L * q / 3.0, float(tip[1]) + math.sin(a) * L * q / 3.0)
                      for q in range(4)], np.float32)
        _limb(cv, noise, p, np.array([r * 0.8, r * 0.55, r * 0.35, 0.5], np.float32), wood, seed_off + 29.0 + sx,
              dim=1.0)
    P.clump(cv, noise, float(tip[0]), float(tip[1]), r * 1.15, r * 0.8, cut.astype(np.float32),
            rough=0.3, shadow=0.1, fuzz=0.1)


def _boulder(cv: P.Canvas, noise: P.Noise, pal: Palette, boulder: D.Boulder,
             seed_off: float) -> None:
    """A large rounded, wet, dark stone with a mossy crown."""
    rng = noise.rng
    x0, y0, x1, y1 = boulder.bbox
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    rx, ry = (x1 - x0) / 2.0, (y1 - y0) / 2.0
    win = P.window(x0 - 3, y0 - 3, x1 + 3, y1 + 3)
    x, y = P.grid(win)
    x, y = np.broadcast_arrays(x, y)
    inside = P.mask_surface(boulder.polygon, win).astype(np.float32)
    alpha = P.box_blur(inside, 1, 1)
    # Rounded volume from the blurred silhouette plus lumps, pits and seams.
    bevel = P.box_blur(np.pad(inside, 24), max(3, int(min(rx, ry) * 0.22)), 3)[24:-24, 24:-24]
    ex, ey = (x - cx) / rx, (y - cy) / ry
    dome = np.sqrt(P.clip01(1.0 - (ex * ex + ey * ey) * 0.80))
    height = dome * min(rx, ry) * 0.85 + bevel * 26.0
    height += (noise.fbm(x, y, 46.0, 3, offset=seed_off) - 0.5) * 20.0
    height += (noise.fbm(x, y, 9.0, 2, offset=seed_off + 5.0) - 0.5) * 3.5
    seam_n = noise.fbm(x * 0.7 + y * 0.35, y * 1.7 - x * 0.2, 44.0, 3, offset=seed_off + 9.0)
    seam = P.clip01(1.0 - np.abs(seam_n - 0.5) / 0.11)
    seam *= P.smoothstep(noise.fbm(x, y, 30.0, 2, offset=seed_off + 11.0), 0.45, 0.70)
    height -= seam * 2.5
    light = P.shade(height.astype(np.float32), ambient=0.18, diffuse=1.12)

    col = P.rgb(74, 73, 66) * (0.62 + 0.76 * noise.fbm(x, y, 58.0, 4, offset=seed_off + 13.0))[:, :, None]
    col = P.mix(col, P.rgb(98, 80, 60), P.smoothstep(noise.fbm(x, y, 34.0, 3, offset=seed_off + 17.0), 0.52, 0.74))
    speck = rng.random(x.shape, dtype=np.float32)
    col *= (0.86 + 0.28 * speck)[:, :, None]
    col = col * light[:, :, None]
    col *= (1.0 - 0.18 * seam)[:, :, None]
    # Wet sheen on the upper flank.
    col += (P.clip01((light - 0.98) * 3.0) * P.smoothstep(speck, 0.55, 1.0) * 40.0)[:, :, None]
    col *= (1.24 - 0.78 * P.clip01((y - y0) / (y1 - y0)))[:, :, None]
    # Moss crown, ragged.
    tuft = noise.fbm(x, y, 9.0, 3, offset=seed_off + 21.0)
    crown = P.smoothstep(noise.fbm(x, y, 40.0, 3, offset=seed_off + 25.0) - 0.55 * (ey + 0.35), 0.52, 0.70)
    crown *= P.smoothstep(tuft, 0.30, 0.58)
    moss = P.mix(np.broadcast_to(pal.moss_dark, col.shape).astype(np.float32), pal.moss,
                 P.smoothstep(tuft, 0.42, 0.70))
    col = P.mix(col, moss * (0.45 + 0.60 * light + 0.3 * speck)[:, :, None], crown)
    cv.over(win, (col * pal.tint).astype(np.float32), alpha)


def _pebbles(cv: P.Canvas, noise: P.Noise, pal: Palette) -> None:
    rng = noise.rng
    tones = [(128, 122, 108), (92, 94, 88), (156, 128, 92), (62, 66, 66), (116, 92, 70), (104, 112, 100)]
    for pebble in D.BACK_PEBBLES:
        col = P.rgb(*tones[int(rng.integers(len(tones)))]) * float(rng.uniform(0.85, 1.1))
        P.clump(cv, noise, pebble.x, pebble.y, pebble.rx, pebble.ry, (col * pal.tint).astype(np.float32),
                rough=0.04, shadow=0.45, fuzz=0.10)


def _moss(cv: P.Canvas, noise: P.Noise, pal: Palette, layer: str) -> None:
    """Cushions on the wood with wispy strands hanging below them."""
    rng = noise.rng
    for patch in D.BACK_MOSS:
        if patch.layer != layer:
            continue
        size = patch.length / 30.0
        # Cushions sitting along the branch.
        for _ in range(int(14 + 10 * size)):
            px = patch.x + float(rng.normal(0, 10.0 + 5.0 * size))
            py = patch.y + float(rng.normal(1.0, 2.6)) + (px - patch.x) * _slope(patch)
            r = float(rng.uniform(2.2, 5.0))
            base = pal.moss * float(rng.uniform(0.60, 1.20))
            P.clump(cv, noise, px, py, r, r * 0.75, (base * pal.tint).astype(np.float32),
                    rough=0.6, shadow=0.18, fuzz=0.7)
        # Hanging wisps.
        xs: list[float] = []
        ys: list[float] = []
        cols: list[np.ndarray] = []
        for _ in range(int(9 + 8 * size)):
            x = patch.x + float(rng.normal(0, 8.0 + 4.0 * size))
            y = patch.y + 4.0 + (x - patch.x) * _slope(patch)
            length = int(patch.length * float(rng.uniform(0.3, 1.1)))
            shade = float(rng.uniform(0.55, 1.05))
            drift = float(rng.uniform(-0.25, 0.25))
            for i in range(length):
                x += drift + float(rng.uniform(-0.6, 0.6))
                y += 1.0
                fade = 1.0 - 0.35 * i / max(1, length)
                col = pal.moss * pal.tint * shade * fade
                xs.append(x)
                ys.append(y)
                cols.append(col)
                if i % 3 == 0:  # side leaflets
                    side = 1.0 if (i // 3) % 2 else -1.0
                    xs.extend((x + side, x + side * 2.0))
                    ys.extend((y, y + 1.0))
                    cols.extend((col * 1.25, col * 1.1))
        P.dots(cv, np.array(xs), np.array(ys), np.array(cols, np.float32), alpha=0.85)


def _slope(patch: D.MossPatch) -> float:
    """dy/dx of the root under a moss patch (clamped), so moss follows it."""
    root = next(r for r in D.BACK_ROOTS if r.name == patch.root)
    pts = root.points
    i = min(range(len(pts)), key=lambda k: math.dist(pts[k], (patch.x, patch.y)))
    (ax, ay), (bx, by) = pts[max(0, i - 3)], pts[min(len(pts) - 1, i + 3)]
    if abs(bx - ax) < 1.0:
        return 0.0
    return min(max((by - ay) / (bx - ax), -1.0), 1.0)


def _haze(cv: P.Canvas, layer: str) -> None:
    """Blend towards the water colour and darken: it sits behind the fish."""
    blend, dark, low = HAZE[layer]
    y = np.arange(H, dtype=np.float32)[:, None, None]
    depth = P.clip01((y - WY) / (650.0 - WY))
    above = cv.color * (1.0 - blend) + WATER_COLOR * blend
    cv.color = (above * (1.0 - dark - low * depth)).astype(np.float32)
    # Roots dissolve a little towards the bright surface.
    top = 1.0 - 0.25 * P.clip01((250.0 - y[:, :, 0]) / 60.0)
    cv.alpha *= top


def _soften(cv: P.Canvas) -> None:
    """About 1.3 px of depth-of-field blur, done with premultiplied alpha."""
    alpha = P.box_blur(cv.alpha, 1, 2)
    for i in range(3):
        cv.color[:, :, i] = P.box_blur(cv.color[:, :, i] * cv.alpha, 1, 2) / np.maximum(alpha, 1e-4)
    cv.alpha = alpha
