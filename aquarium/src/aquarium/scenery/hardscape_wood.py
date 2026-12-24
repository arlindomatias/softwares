"""Spider / mopani driftwood painted as gnarled, lit cylinders with bark grain.

Owner: hardscape agent. The main limb follows ``terrain.driftwood`` (the
collision capsules); thin decorative twigs branch off it.
"""

from __future__ import annotations

import math

import numpy as np

from aquarium.core import config as C
from aquarium.core.terrain import Terrain

from . import hardscape_paint as P
from .hardscape_back import spline
from .hardscape_land import Palette, underwater

WY = float(C.WATER_TOP)


def _path(noise: P.Noise, points: list[tuple[float, float]], radii: list[float],
          gnarl: float, seed_off: float) -> tuple[np.ndarray, np.ndarray]:
    """Resample a control polyline every ~3 px, rounded and wobbled."""
    pts, rad = [], []
    for (a, b), (ra, rb) in zip(zip(points, points[1:]), zip(radii, radii[1:])):
        n = max(2, int(math.dist(a, b) / 3.0))
        for i in range(n):
            t = i / n
            pts.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            rad.append(ra + (rb - ra) * t)
    pts.append(points[-1])
    rad.append(radii[-1])
    p = np.array(pts, np.float32)
    r = np.array(rad, np.float32)
    if len(p) > 9:  # round the joints
        k = np.ones(7, np.float32) / 7.0
        for ax in (0, 1):
            padded = np.pad(p[:, ax], 3, mode="reflect", reflect_type="odd")
            p[:, ax] = np.convolve(padded, k, mode="valid")
    tang = np.gradient(p, axis=0)
    tang /= np.linalg.norm(tang, axis=1, keepdims=True) + 1e-6
    normal = np.stack([-tang[:, 1], tang[:, 0]], 1)
    s = np.arange(len(p), dtype=np.float32) * 3.0
    wob = (noise.fbm(s, s * 0 + seed_off, 34.0, 3) - 0.5) * 2.0 * gnarl
    p += normal * wob[:, None]
    r *= 0.66 + 0.68 * noise.fbm(s, s * 0 + seed_off + 50.0, 22.0, 2)
    return p, r


def _limb(cv: P.Canvas, noise: P.Noise, p: np.ndarray, r: np.ndarray, pal: Palette,
          seed_off: float, dim: float = 1.0) -> None:
    """Rasterise one branch: distance field -> height -> lit bark."""
    pad = float(r.max()) + 4
    win = P.window(p[:, 0].min() - pad, p[:, 1].min() - pad, p[:, 0].max() + pad, p[:, 1].max() + pad)
    h = win[0].stop - win[0].start
    w = win[1].stop - win[1].start
    if h <= 0 or w <= 0:
        return
    best = np.full((h, w), 1e9, np.float32)   # distance minus radius
    vv = np.zeros((h, w), np.float32)         # signed offset / radius
    uu = np.zeros((h, w), np.float32)         # arc length
    rr = np.ones((h, w), np.float32)
    ox, oy = win[1].start, win[0].start
    length = 0.0
    for i in range(len(p) - 1):
        (ax, ay), (bx, by) = p[i], p[i + 1]
        ra, rb = float(r[i]), float(r[i + 1])
        dx, dy = float(bx - ax), float(by - ay)
        seg = math.hypot(dx, dy) + 1e-6
        m = max(ra, rb) + 2
        x0, x1 = max(0, int(min(ax, bx) - m) - ox), min(w, int(max(ax, bx) + m) - ox + 2)
        y0, y1 = max(0, int(min(ay, by) - m) - oy), min(h, int(max(ay, by) + m) - oy + 2)
        if x0 < x1 and y0 < y1:
            gx = np.arange(x0, x1, dtype=np.float32)[None, :] + ox - ax
            gy = np.arange(y0, y1, dtype=np.float32)[:, None] + oy - ay
            t = P.clip01((gx * dx + gy * dy) / (seg * seg))
            qx, qy = gx - t * dx, gy - t * dy
            d = np.hypot(qx, qy)
            rad = ra + (rb - ra) * t
            sl = (best[y0:y1, x0:x1] > d - rad)
            best[y0:y1, x0:x1] = np.where(sl, d - rad, best[y0:y1, x0:x1])
            side = np.sign(dx * qy - dy * qx)
            vv[y0:y1, x0:x1] = np.where(sl, side * d / rad, vv[y0:y1, x0:x1])
            uu[y0:y1, x0:x1] = np.where(sl, length + t * seg, uu[y0:y1, x0:x1])
            rr[y0:y1, x0:x1] = np.where(sl, rad, rr[y0:y1, x0:x1])
        length += seg

    alpha = P.clip01(0.5 - best)
    if not alpha.any():
        return
    x, y = P.grid(win)
    x, y = np.broadcast_arrays(x, y)
    v = np.clip(vv, -1.0, 1.0)
    ang = np.arcsin(v)                      # wraps the grain around the cylinder
    twist = ang * 2.1 + uu * 0.018 + (noise.fbm(uu, ang * 20.0, 60.0, 2, offset=seed_off) - 0.5) * 2.6
    grain = noise.at(uu / 46.0 + seed_off, twist * 2.0)
    fine = noise.at(uu / 13.0 + seed_off, twist * 8.0)
    furrow = 1.0 - np.abs(2.0 * grain - 1.0)
    height = rr * np.sqrt(P.clip01(1.0 - v * v)) * 1.1
    bumps = (grain - 0.5) * np.minimum(rr, 9.0) * 0.55 + (fine - 0.5) * 2.0
    height = height + bumps * alpha
    height += (noise.fbm(x, y, 9.0, 2, offset=seed_off + 7.0) - 0.5) * 3.0 * alpha
    light = P.shade(height.astype(np.float32), ambient=0.38, diffuse=0.90)

    col = pal.wood * (0.66 + 0.68 * noise.fbm(uu, ang * 40.0, 55.0, 3, offset=seed_off + 3.0))[:, :, None]
    col = P.mix(col, pal.wood * P.rgb(1.62, 1.62, 1.55), P.smoothstep(grain, 0.60, 0.88) * 0.55)
    col = P.mix(col, pal.wood * P.rgb(0.42, 0.40, 0.42), P.smoothstep(furrow, 0.84, 0.99) * 0.65)
    col *= (0.84 + 0.32 * fine)[:, :, None]
    col = col * light[:, :, None] * dim
    col *= (1.0 - 0.22 * P.smoothstep(np.abs(v), 0.70, 1.0))[:, :, None]
    # Sheen on the upper side of the worn wood.
    col += (P.clip01((light - 1.05) * 4.0) * 16.0)[:, :, None]
    # Algae and moss stain where it is submerged, on the upper side.
    drown = P.smoothstep(y, WY - 4.0, WY + 20.0)
    stain = P.smoothstep(noise.fbm(x, y, 20.0, 3, offset=291.0), 0.46, 0.70) * drown
    col = P.mix(col, col * P.rgb(0.78, 1.05, 0.68), stain)
    col = underwater(col * pal.tint, y, 0.16)
    cv.over(win, col.astype(np.float32), alpha)


def paint_driftwood(cv: P.Canvas, noise: P.Noise, terrain: Terrain, pal: Palette) -> None:
    rng = noise.rng
    segs = terrain.driftwood
    main_pts = [segs[0][0]] + [s[1] for s in segs]
    main_rad = [segs[0][2] + 2.0, (segs[0][2] + segs[1][2]) / 2.0,
                (segs[1][2] + segs[2][2]) / 2.0 + 0.5, segs[2][2] * 0.55]
    main_p, main_r = _path(noise, main_pts, main_rad, gnarl=5.5, seed_off=1.0)

    def on_main(seg: int, t: float) -> tuple[float, float]:
        a, b, _ = segs[seg]
        return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t

    def twig(seg: int, t: float, path: list[tuple[float, float]], radius: float,
             seed_off: float, dim: float) -> None:
        """A curved, tapering branch from the main limb through ``path`` offsets."""
        x, y = on_main(seg, t)
        control = [(x, y)] + [(x + dx, y + dy) for dx, dy in path]
        points, radii = spline(control, (radius, 1.3), step=4.0, gnarl=2.2, phase=seed_off, belly=0.75)
        _limb(cv, noise, np.array(points, np.float32), np.array(radii, np.float32), pal, seed_off, dim)

    # Soft shadow of the whole limb on the stones behind it.
    for i in range(0, len(main_p), 4):
        px, py = float(main_p[i, 0]) + 9.0, float(main_p[i, 1]) + 17.0
        rad = float(main_r[i]) * 1.7
        win = P.window(px - rad, py - rad, px + rad, py + rad)
        gx, gy = P.grid(win)
        cv.darken(win, 0.11 * P.clip01(1.0 - np.hypot(gx - px, gy - py) / rad))

    # Branches behind the main limb (dimmer: further back). Emersed fork
    # arching over, one reaching along the surface, one hooking downwards.
    twig(0, 0.08, [(16, -34), (44, -55), (78, -61), (106, -48)], 10.0, 2.0, 0.80)
    twig(0, 0.62, [(30, -24), (66, -30), (92, -16), (108, 6)], 7.5, 3.0, 0.78)
    twig(1, 0.55, [(-12, 30), (-6, 60), (14, 82), (40, 90)], 5.5, 5.0, 0.68)

    _limb(cv, noise, main_p, main_r, pal, 7.0)

    # In front: a thick root gripping the stones and one low side branch.
    twig(0, 0.02, [(6, 30), (20, 52), (40, 68)], 9.0, 8.0, 0.95)
    twig(1, 0.40, [(34, -14), (58, -38), (64, -66)], 6.0, 10.0, 0.96)

    # Knots.
    for seg, t in ((0, 0.42), (1, 0.55), (2, 0.5)):
        kx, ky = on_main(seg, t)
        c = underwater((pal.wood * 0.62)[None, None, :], np.float32(ky)[None, None], 0.16)[0, 0]
        P.clump(cv, noise, kx, ky, 5.0, 3.8, c.astype(np.float32), rough=0.2, shadow=0.35, fuzz=0.3)

    # Burls and hollows break the regular grain.
    for i in rng.choice(len(main_p) - 8, 9, replace=False):
        px = float(main_p[i, 0] + rng.uniform(-0.4, 0.4) * main_r[i])
        py = float(main_p[i, 1] + rng.uniform(-0.4, 0.4) * main_r[i])
        hollow = rng.uniform() < 0.4
        c = underwater((pal.wood * (0.30 if hollow else 0.95))[None, None, :],
                       np.float32(py)[None, None], 0.16)[0, 0]
        r = float(rng.uniform(2.5, 5.5))
        P.clump(cv, noise, px, py, r, r * 0.7, c.astype(np.float32), rough=0.45, shadow=0.3,
                fuzz=0.3, only_on=True)

    # Moss tufts tied onto the wood, and moss where it leaves the land.
    leaf_x, leaf_y, leaf_c = [], [], []
    # Moss along the side branches.
    for seg, t, dx, dy, count in ((0, 0.08, 44, -57, 14), (0, 0.08, 70, -62, 9),
                                  (0, 0.62, 58, -31, 10), (1, 0.40, 40, -20, 7)):
        bx, by = on_main(seg, t)
        for _ in range(count):
            px = bx + dx + float(rng.normal(0, 8.0))
            py = by + dy - 2.0 + float(rng.normal(0, 2.2))
            r = float(rng.uniform(2.2, 4.6))
            base = pal.moss * float(rng.uniform(0.70, 1.15))
            c = underwater((base * pal.tint)[None, None, :], np.float32(py)[None, None], 0.2)[0, 0]
            P.clump(cv, noise, px, py, r, r * 0.75, c.astype(np.float32), rough=0.6, shadow=0.18,
                    fuzz=0.7)
    spots = [(0, 0.04, 16), (0, 0.13, 9), (0, 0.66, 7), (1, 0.12, 9), (1, 0.66, 5), (2, 0.55, 4)]
    for seg, t, count in spots:
        cx, cy = on_main(seg, t)
        rad = segs[seg][2]
        for _ in range(count):
            px = cx + float(rng.normal(0, 8.0))
            py = cy - rad * 0.65 + float(rng.normal(0, 2.5)) + (px - cx) * 0.9
            r = float(rng.uniform(2.5, 5.5))
            base = pal.moss * float(rng.uniform(0.72, 1.12))
            c = underwater((base * pal.tint)[None, None, :], np.float32(py)[None, None], 0.2)[0, 0]
            P.clump(cv, noise, px, py, r, r * 0.75, c.astype(np.float32), rough=0.4, shadow=0.22,
                    fuzz=0.5)
            k = int(r * r)
            lx = px + rng.normal(0, r * 0.65, k)
            ly = py + rng.normal(0, r * 0.45, k)
            v = P.clip01(0.6 - (ly - py) / r * 0.5) * rng.uniform(0.4, 1.0, k)
            leaf_x.append(lx)
            leaf_y.append(ly)
            leaf_c.append((c[None, :] * (0.65 + 0.75 * v)[:, None]).astype(np.float32))
    P.dots(cv, np.concatenate(leaf_x), np.concatenate(leaf_y), np.concatenate(leaf_c), alpha=0.85)
