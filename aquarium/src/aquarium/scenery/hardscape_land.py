"""Land wall (stacked lava stones + moss), waterfall stones, sand and Seiryu rocks.

Owner: hardscape agent. Everything is painted once into a :class:`Canvas`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from aquarium.core import config as C
from aquarium.core.terrain import Terrain

from . import hardscape_paint as P

W, H = C.WIDTH, C.HEIGHT
WY = float(C.WATER_TOP)


@dataclass
class Palette:
    """Base colours, optionally nudged towards the backdrop image."""

    tint: np.ndarray = field(default_factory=lambda: P.rgb(1.0, 1.0, 1.0))
    moss_dark: np.ndarray = field(default_factory=lambda: P.rgb(34, 50, 26))
    moss: np.ndarray = field(default_factory=lambda: P.rgb(78, 103, 44))
    moss_light: np.ndarray = field(default_factory=lambda: P.rgb(136, 154, 72))
    rock: np.ndarray = field(default_factory=lambda: P.rgb(91, 81, 71))
    wood: np.ndarray = field(default_factory=lambda: P.rgb(112, 80, 54))
    sand: np.ndarray = field(default_factory=lambda: P.rgb(169, 148, 113))


def underwater(color: np.ndarray, y: np.ndarray, strength: float) -> np.ndarray:
    """Bake the look of seeing something through water: bluer and dimmer."""
    below = P.smoothstep(y, WY - 2.0, WY + 3.0)
    depth = P.clip01((y - WY) / (H - WY))
    t = below * strength * (0.55 + 0.75 * depth)
    t = np.broadcast_to(t, color.shape[:2])
    out = P.mix(color, P.rgb(30, 66, 62), t)
    return out * (1.0 - 0.22 * strength * np.broadcast_to(depth, color.shape[:2]))[:, :, None]


# ---------------------------------------------------------------------- the land
def paint_land(cv: P.Canvas, noise: P.Noise, terrain: Terrain, pal: Palette) -> None:
    rng = noise.rng
    poly = terrain.land_polygon
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    win = P.window(0, min(ys) - 8, max(xs) + 10, H - 1)
    x, y = P.grid(win)
    x, y = np.broadcast_arrays(x, y)

    # Silhouette: the collision polygon sampled through a small noise warp, so
    # the outline wobbles by about +-4 px and never shows straight edges.
    base = P.mask_surface(poly, P.window(0, 0, W, H))
    edge_x = (noise.fbm(x, y, 22.0, 3, offset=3.0) - 0.5) * 13.0
    edge_y = (noise.fbm(x, y, 22.0, 3, offset=9.0) - 0.5) * 13.0
    sx = np.clip(x + edge_x, 0, W - 1).astype(np.int32)
    sy = np.clip(y + edge_y, 0, H - 1).astype(np.int32)
    inside = P.box_blur(base[sy, sx].astype(np.float32), 1, 1)

    # Stacked stones: warped, weighted cellular pattern (mixed sizes), each
    # cell a rounded boulder.
    cw, ch = 104.0, 60.0
    seeds = P.jittered_seeds(rng, 0, min(ys), max(xs), H, cw, ch)
    n = len(seeds)
    weights = (rng.uniform(0, 1, n) ** 2 * 30.0).astype(np.float32)
    wx = x + (noise.fbm(x, y, 75.0, 4, offset=21.0) - 0.5) * 62.0
    wy = y + (noise.fbm(x, y, 75.0, 4, offset=43.0) - 0.5) * 46.0
    f1, f2, idx = P.voronoi(wx.astype(np.float32), wy.astype(np.float32), seeds, cw, ch,
                            (win[1].start, win[0].start), margin=50, weights=weights)
    gap = f2 - f1
    cell_h = rng.uniform(5.0, 20.0, n).astype(np.float32)
    tilt_x = rng.uniform(-0.40, 0.40, n).astype(np.float32)
    tilt_y = rng.uniform(-0.42, 0.14, n).astype(np.float32)
    round_t = P.clip01(gap / 30.0)
    dome = np.sqrt(round_t * (2.0 - round_t))
    height = cell_h[idx] * dome
    height += dome * np.clip(tilt_x[idx] * (wx - seeds[idx, 0]) + tilt_y[idx] * (wy - seeds[idx, 1]),
                             -16, 16) * 0.6
    height += (noise.fbm(x, y, 130.0, 2, offset=25.0) - 0.5) * 30.0
    lumps = noise.fbm(x, y, 24.0, 4, offset=5.0)
    fine = noise.fbm(x, y, 6.0, 2, offset=15.0)
    height += (lumps - 0.5) * 17.0 + (fine - 0.5) * 3.6
    light = P.shade(height, ambient=0.34, diffuse=0.96)

    # Albedo: dark lava rock / weathered stone, every boulder a bit different.
    tones = np.stack([pal.rock, pal.rock * P.rgb(1.10, 1.02, 0.92), pal.rock * P.rgb(0.80, 0.83, 0.88),
                      pal.rock * P.rgb(1.16, 1.14, 1.10)])
    col = tones[rng.integers(0, len(tones), n)][idx]
    col = col * (0.72 + 0.56 * noise.fbm(x, y, 70.0, 3, offset=61.0))[:, :, None]
    speck = rng.random(x.shape, dtype=np.float32)
    col *= (1.0 + (speck - 0.5) * 0.20)[:, :, None]
    pits = P.smoothstep(noise.at(x / 3.6 + 90.0, y / 3.1), 0.70, 0.90)
    col *= (1.0 - 0.32 * pits)[:, :, None]
    lichen = P.smoothstep(noise.fbm(x, y, 18.0, 3, offset=71.0), 0.66, 0.82)
    col = P.mix(col, P.rgb(136, 134, 112), lichen * 0.35 * P.clip01((WY + 30 - y) / 60.0))
    col = col * light[:, :, None]
    crack_w = 2.0 + 17.0 * P.smoothstep(noise.fbm(x, y, 46.0, 2, offset=75.0), 0.25, 0.75)
    crevice = P.clip01(1.0 - gap / crack_w)
    col *= (1.0 - 0.52 * crevice)[:, :, None]

    # Moss settles on upward facing sides of the stones.
    gy = np.gradient(height, axis=0)
    upward = P.clip01(gy * 1.1 + 0.15)
    colony = noise.fbm(x, y, 85.0, 4, offset=81.0)
    above = P.clip01((WY - y) / 40.0)
    amount = P.smoothstep(colony + 0.20 * upward + 0.30 * above, 0.60, 0.73)
    amount = amount * (1.0 - 0.35 * crevice)
    tuft = noise.fbm(x, y, 8.0, 3, offset=91.0)
    amount = P.clip01(amount * (0.35 + 1.6 * P.smoothstep(tuft, 0.30, 0.62)))
    m_light = P.shade(height * 0.6 + tuft * 9.0, ambient=0.50, diffuse=0.72)
    m_col = P.mix(np.broadcast_to(pal.moss_dark, col.shape).astype(np.float32), pal.moss,
                  P.smoothstep(tuft, 0.35, 0.70))
    m_col = P.mix(m_col, pal.moss_light, P.clip01((speck - 0.72) * 3.0) * (0.3 + 0.7 * upward))
    m_col = m_col * (m_light * (0.85 + 0.3 * speck))[:, :, None]
    # Submerged growth is duller, olive-brown.
    drown = P.smoothstep(y, WY - 6.0, WY + 26.0)
    m_col = P.mix(m_col, m_col * P.rgb(0.90, 0.80, 0.78), drown)
    col = P.mix(col, m_col, amount)
    # Thin brown-green algae film everywhere under water.
    algae = drown * P.smoothstep(noise.fbm(x, y, 34.0, 3, offset=101.0), 0.45, 0.75)
    col = P.mix(col, col * P.rgb(0.92, 1.08, 0.72), algae * 0.7)

    # Wet, darker stone at the splash line.
    splash = np.exp(-(((y - (WY - 3.0)) / 13.0) ** 2))
    col *= (1.0 - 0.24 * splash)[:, :, None]
    glint = (speck > 0.975) & (splash > 0.35)
    col[glint] += 46.0
    # Large scale lighting: lamp above, the foot of the wall sinks into shadow.
    col *= (1.16 - 0.28 * P.clip01((y - 40.0) / 620.0))[:, :, None]
    side = P.clip01((150.0 - x) / 150.0)
    col *= (1.0 - 0.22 * side)[:, :, None]
    col = underwater(col * pal.tint * 1.08, y, 0.26)
    # Light through water: brighter just under the surface, darker and bluer towards the sand.
    sub = P.smoothstep(y, WY - 1.0, WY + 5.0)
    depth = P.clip01((y - WY) / (660.0 - WY))
    glow = 1.0 + 0.16 * np.exp(-np.clip(y - WY, 0.0, None) / 70.0)
    fall = 1.0 - 0.30 * depth ** 0.85
    gain = np.stack([glow * (1.0 - 0.38 * depth ** 0.85), glow * fall, glow * (1.0 - 0.17 * depth ** 0.85) + 0.02 * depth],
                    axis=-1)
    col = col * (1.0 + (gain - 1.0) * sub[..., None])
    cv.over(win, col.astype(np.float32), inside.astype(np.float32))


def paint_moss_cushions(cv: P.Canvas, noise: P.Noise, terrain: Terrain, pal: Palette) -> None:
    """Cushion and java moss: carpet on the top surface, tufts down the face."""
    rng = noise.rng
    leaf_x: list[np.ndarray] = []
    leaf_y: list[np.ndarray] = []
    leaf_c: list[np.ndarray] = []

    def tones(y: float) -> np.ndarray:
        wet = float(np.clip((y - WY) / 30.0, 0.0, 1.0))
        k = rng.uniform()
        c = (pal.moss_dark * (1 - k) + pal.moss * k) if rng.uniform() < 0.45 else (
            pal.moss * (1 - k) + pal.moss_light * k)
        if rng.uniform() < 0.10:
            c = c * P.rgb(1.20, 0.98, 0.70)  # a few yellow-brown, older cushions
        c = c * pal.tint
        if wet > 0:
            c = c * (1 - 0.40 * wet) + P.rgb(30, 52, 40) * 0.25 * wet
        return c.astype(np.float32)

    def cushion(cx: float, cy: float, r: float, shadow: float = 0.34, flat: float = 0.78,
                leaves: float = 1.0) -> None:
        col = tones(cy)
        P.clump(cv, noise, cx, cy, r, r * flat, col * 0.90, rough=0.30, shadow=shadow, fuzz=0.45)
        k = int(r * r * 1.15 * leaves)
        if k <= 0:
            return
        ang = rng.uniform(0, 2 * math.pi, k)
        rad = np.sqrt(rng.uniform(0, 1, k)) * r * 1.12
        lx = cx + np.cos(ang) * rad
        ly = cy + np.sin(ang) * rad * flat
        lift = np.clip(0.55 - (ly - cy) / (r * flat + 1e-3) * 0.55, 0.0, 1.0)
        v = lift * rng.uniform(0.3, 1.0, k)
        c = col * (0.62 + 0.55 * v)[:, None] + (pal.moss_light - pal.moss)[None, :] * (
            np.clip(v - 0.55, 0, 1) * 0.9 * (1.0 if cy < WY else 0.35))[:, None]
        leaf_x.append(lx)
        leaf_y.append(ly)
        leaf_c.append(c.astype(np.float32))

    def flush() -> None:
        if leaf_x:
            P.dots(cv, np.concatenate(leaf_x), np.concatenate(leaf_y),
                   np.concatenate(leaf_c), alpha=0.85)
        leaf_x.clear()
        leaf_y.clear()
        leaf_c.clear()

    # Tufts on the exposed face above the water (rock still shows through).
    for _ in range(900):
        cx = float(rng.uniform(0, 455))
        top = terrain.top_y(cx)
        cy = float(top + rng.uniform(8, 120))
        if cy > WY - 6 or not _on(cv, cx, cy):
            continue
        if noise.fbm(np.float32(cx), np.float32(cy), 48.0, 2, offset=111.0) < 0.47:
            continue
        cushion(cx, cy, float(rng.uniform(3.5, 10.0)), shadow=0.28)
    flush()

    # Continuous carpet along the top surface, small cushions back to front.
    for row, (dy, rmin, rmax, step) in enumerate([(19.0, 6.0, 13.0, 10.0), (9.0, 5.0, 14.0, 9.0),
                                                  (3.0, 3.0, 8.0, 6.0)]):
        x = -4.0
        while x < 440.0:
            x += step * float(rng.uniform(0.6, 1.4))
            top = terrain.top_y(x)
            r = float(rng.uniform(rmin, rmax))
            cy = top + dy * float(rng.uniform(0.5, 1.5)) * (0.6 + 0.4 * rng.uniform())
            if row == 2:
                cy = top + float(rng.uniform(0.5, 4.0))
                r = min(r, 6.0)
            if cy > WY - 10:
                continue
            # The waterfall channel stays bare stone.
            if abs(x - terrain.waterfall_top[0]) < 17:
                continue
            cushion(x, cy + r * 0.25, r, shadow=0.28)
        flush()

    # Java moss under water: ragged, dark, in colonies on the stones.
    for _ in range(70):
        cx = float(rng.uniform(0, 640))
        cy = float(rng.uniform(WY + 20, H - 80))
        # Keep colonies near the visible face of the slope.
        if rng.uniform() < 0.6:
            face = _face_x(terrain, cy)
            cx = float(face - abs(rng.normal(0, 55)) - 5)
        if not _on(cv, cx, cy):
            continue
        spread = float(rng.uniform(9, 26))
        for _k in range(int(rng.integers(4, 11))):
            px = cx + float(rng.normal(0, spread * 0.6))
            py = cy + float(rng.normal(0, spread * 0.3))
            if _on(cv, px, py):
                cushion(px, py, float(rng.uniform(2.5, 6.0)), shadow=0.20, leaves=1.3)
        flush()

    # Ragged fringe over the submerged edge of the slope.
    for y in np.arange(WY + 14, H - 90, 7.0):
        y = float(y)
        if noise.fbm(np.float32(3.0), np.float32(y), 60.0, 2, offset=131.0) < 0.52:
            continue
        face = _face_x(terrain, y)
        for _k in range(3):
            cushion(face - float(rng.uniform(1, 9)), y + float(rng.uniform(-4, 4)),
                    float(rng.uniform(2.0, 4.5)), shadow=0.15, leaves=1.6)
    flush()


def _on(cv: P.Canvas, x: float, y: float) -> bool:
    xi, yi = int(x), int(y)
    return 0 <= xi < W and 0 <= yi < H and cv.alpha[yi, xi] > 0.9


def _face_x(terrain: Terrain, y: float) -> float:
    """x of the right-hand face of the land polygon at height y."""
    poly = terrain.land_polygon
    best = 0.0
    for (x0, y0), (x1, y1) in zip(poly, poly[1:]):
        if min(y0, y1) <= y <= max(y0, y1) and y0 != y1:
            best = max(best, x0 + (x1 - x0) * (y - y0) / (y1 - y0))
    return best


def paint_roots(cv: P.Canvas, noise: P.Noise, terrain: Terrain, pal: Palette) -> None:
    """Thin aerial roots hanging from the mossy top and into the water."""
    rng = noise.rng
    starts = [(40, 62), (92, 70), (168, 66), (236, 84), (300, 106), (352, 122),
              (432, 164), (446, 190), (466, 240), (494, 318)]
    for sx, sy in starts:
        for _ in range(int(rng.integers(2, 5))):
            x = sx + rng.uniform(-10, 10)
            y = max(terrain.top_y(x) + 5, sy + rng.uniform(-8, 8))
            length = int(rng.uniform(22, 70))
            vx = rng.uniform(-0.35, 0.55)
            px, py = [], []
            for _i in range(length):
                vx = float(np.clip(vx + rng.uniform(-0.18, 0.18), -0.8, 0.8))
                x += vx
                y += rng.uniform(0.6, 1.1)
                px.append(x)
                py.append(y)
            xs, ys = np.array(px), np.array(py)
            fade = np.linspace(1.0, 0.7, length)[:, None]
            base = P.rgb(142, 116, 82) * pal.tint
            col = np.where((ys > WY)[:, None], base * P.rgb(0.62, 0.74, 0.62), base) * fade
            P.dots(cv, xs + 1.0, ys + 1.0, np.broadcast_to(P.rgb(24, 22, 16), (length, 3)), alpha=0.55)
            P.dots(cv, xs, ys, col.astype(np.float32), alpha=0.9)


# -------------------------------------------------------------- waterfall stones
def paint_waterfall(cv: P.Canvas, noise: P.Noise, terrain: Terrain) -> None:
    """Glossy dark channel and lip stone behind the ribbon drawn by ``render``."""
    rng = noise.rng
    fx, fy = terrain.waterfall_top
    half = terrain.waterfall_width / 2.0

    # Stream bed coming along the top towards the lip.
    for i in range(11):
        t = i / 10.0
        px = fx - 66 + 66 * t + float(rng.uniform(-4, 4))
        py = terrain.top_y(px) + 7 + float(rng.uniform(-4, 7))
        _wet_stone(cv, noise, px, py, float(rng.uniform(4, 12)), float(rng.uniform(3, 6.5)))
    # Moss creeping between and over the stream stones.
    for _ in range(46):
        px = fx - float(rng.uniform(8, 72))
        py = terrain.top_y(px) + float(rng.uniform(1, 15))
        r = float(rng.uniform(2.0, 4.2))
        c = P.rgb(62, 86, 36) * float(rng.uniform(0.7, 1.35))
        P.clump(cv, noise, px, py, r, r * 0.7, c.astype(np.float32), rough=0.6, shadow=0.2, fuzz=0.7)

    # The chute: wet rock face from the lip down to the pool.
    win = P.window(fx - 34, fy - 2, fx + 34, WY + 16)
    x, y = P.grid(win)
    x, y = np.broadcast_arrays(x, y)
    wob = (noise.fbm(x, y, 18.0, 3, offset=141.0) - 0.5) * 16.0
    widen = half + 6.0 + 9.0 * P.clip01((y - fy) / (WY - fy))
    d = np.abs(x - fx + wob) / widen
    a = P.clip01((1.15 - d) * 2.2) * P.smoothstep(y, fy + 1.0, fy + 7.0) * cv.alpha[win]
    height = noise.fbm(x * 2.2, y * 0.6, 20.0, 3, offset=151.0) * 16.0 + noise.fbm(x, y, 7.0, 2) * 3.0
    light = P.shade(height, ambient=0.35, diffuse=0.9)
    col = P.rgb(56, 60, 50) * light[:, :, None]
    streak = P.smoothstep(noise.at(x / 2.3, y / 19.0 + 4.0), 0.70, 0.95)
    col = P.mix(col, P.rgb(152, 170, 160), streak * 0.55 * P.clip01(1.2 - d))
    green = P.smoothstep(noise.fbm(x, y, 12.0, 2, offset=161.0), 0.55, 0.75)
    col = P.mix(col, P.rgb(44, 62, 30), green * P.clip01(d * 1.3 - 0.2))
    cv.over(win, col.astype(np.float32), a.astype(np.float32))

    # Lip stone the water pours over, plus stones flanking the splash.
    _wet_stone(cv, noise, fx - 3, fy + 6, 20.0, 6.5, shadow=0.45)
    for px, py, rx, ry in ((fx - 24, fy + 27, 11, 14), (fx + 23, fy + 36, 9, 15),
                           (fx - 21, WY - 8, 15, 11), (fx + 25, WY - 2, 17, 10),
                           (fx + 2, WY + 7, 20, 9)):
        _wet_stone(cv, noise, px, py, rx, ry, shadow=0.40)


def _wet_stone(cv: P.Canvas, noise: P.Noise, cx: float, cy: float, rx: float, ry: float,
               shadow: float = 0.25) -> None:
    rng = noise.rng
    tone = P.rgb(56, 57, 49) * float(rng.uniform(0.8, 1.15))
    if cy > WY:
        tone = tone * P.rgb(0.78, 0.92, 0.82)
    P.clump(cv, noise, cx, cy, rx, ry, tone.astype(np.float32), rough=0.42, shadow=shadow, fuzz=0.20)
    if cy < WY + 3:
        k = 5
        gx = cx + rng.uniform(-rx * 0.6, rx * 0.2, k)
        gy = cy - ry * 0.55 + rng.uniform(-1.5, 1.5, k)
        col = np.broadcast_to(P.rgb(184, 196, 188), (k, 3))
        P.dots(cv, gx, gy, col, alpha=0.75)
        P.dots(cv, gx + 1, gy, col, alpha=0.40)


# --------------------------------------------------------------------- substrate
def paint_substrate(cv: P.Canvas, noise: P.Noise, terrain: Terrain, pal: Palette) -> None:
    rng = noise.rng
    surface = np.array([terrain.substrate_y(x) for x in range(W)], np.float32)
    top = int(surface.min()) - 5
    win = P.window(0, top, W - 1, H - 1)
    x, y = P.grid(win)
    x, y = np.broadcast_arrays(x, y)
    wobble = (noise.fbm(x[:1], y[:1] * 0, 46.0, 3, offset=171.0) - 0.5) * 4.0
    # Gentle dunes (+-2.5 px) on top of the fine wobble.
    xr = x[:1]
    dunes = 1.6 * np.sin(xr / 118.0 + 0.7) + 1.1 * np.sin(xr / 47.0 + 2.1) + 0.5 * np.sin(xr / 23.0)
    # Irregular back edge: without it the sand meets the wall in a ruled line.
    wobble = wobble * 1.5 + (noise.fbm(x[:1], y[:1] * 0, 13.0, 2, offset=173.0) - 0.5) * 4.0
    surf_y = surface[None, :] + wobble + dunes
    grain_n = rng.random(x.shape, dtype=np.float32)
    d = y - surf_y
    alpha = P.clip01(d + (grain_n - 0.5) * 2.2 + 0.5)

    patch = noise.fbm(x, y * 2.5, 110.0, 3, offset=181.0)
    col = pal.sand * (0.80 + 0.40 * patch)[:, :, None]
    mid = noise.at(x / 2.6, y / 2.2 + 30.0)
    col *= (0.86 + 0.28 * mid)[:, :, None]
    col *= (0.82 + 0.36 * grain_n)[:, :, None]
    mineral = rng.random(x.shape, dtype=np.float32)
    col = P.mix(col, P.rgb(62, 52, 40), ((mineral < 0.07) * 0.75).astype(np.float32))
    col = P.mix(col, P.rgb(216, 204, 176), ((mineral > 0.965) * 0.8).astype(np.float32))

    # Ripples: soft diagonal ridges with a lit crest and a shaded trough.
    warp = (noise.fbm(x, y, 70.0, 3, offset=211.0) - 0.5) * 9.0
    rip = np.sin((x * 0.35 + y * 1.35 + warp * 3.0) / 3.2)
    rip_mask = P.smoothstep(noise.fbm(x, y * 2.0, 90.0, 3, offset=221.0), 0.30, 0.55)
    col *= (1.0 + 0.15 * rip * rip_mask)[:, :, None]
    # Dune crests catch light, troughs fall into shade.
    col *= (1.0 + 0.05 * np.sin(x / 118.0 + 0.7 - 1.5) * np.exp(-np.clip(d, 0, None) / 30.0))[:, :, None]
    # Surface seen at a grazing angle: shaded back edge, then a lit crest.
    col *= (1.0 - 0.18 * np.exp(-np.clip(d, 0, None) / 3.0))[:, :, None]
    col *= (1.0 + 0.16 * np.exp(-(((d - 9.0) / 7.0) ** 2)))[:, :, None]
    # Front glass cross-section: darker coarse layer, then dark soil.
    line1 = 700.0 + (noise.fbm(x[:1], y[:1] * 0, 90.0, 3, offset=191.0) - 0.5) * 16.0
    coarse = noise.at(x / 4.5, y / 3.5)
    sec = P.smoothstep(y - line1, -2.0, 3.0)
    col = P.mix(col, col * (0.45 + 0.55 * coarse)[:, :, None], sec)
    line2 = 712.0 + (noise.fbm(x[:1], y[:1] * 0, 60.0, 3, offset=201.0) - 0.5) * 9.0
    soil = P.smoothstep(y - line2, -1.5, 2.0)
    col = P.mix(col, P.rgb(46, 37, 29) * (0.6 + 0.9 * coarse)[:, :, None], soil)
    col *= (1.0 - 0.14 * P.clip01(np.abs(x - W * 0.62) / (W * 0.6)))[:, :, None]
    col = underwater(col * pal.tint, y, 0.16)

    # The bed also covers the foot of the land wall.
    cv.over(win, col.astype(np.float32), alpha.astype(np.float32))

    # Leaf litter: a few flat dry leaves on the sand.
    for _ in range(30):
        px = float(rng.uniform(40, W - 40))
        py = float(surface[int(px)]) + 6.0 + float(rng.uniform(0, 1) ** 1.2 * 44.0)
        r = float(rng.uniform(2.6, 5.0))
        c = P.rgb(*(132, 92, 52)) * float(rng.uniform(0.7, 1.15))
        c = underwater(c[None, None, :] * pal.tint, np.float32(py)[None, None], 0.16)[0, 0]
        P.clump(cv, noise, px, py, r, r * float(rng.uniform(0.28, 0.42)), c.astype(np.float32),
                rough=0.2, shadow=0.3, fuzz=0.2)

    # Pebbles: many tiny ones, few larger, smaller towards the back edge.
    tones = [(150, 136, 112), (112, 104, 92), (176, 160, 130), (98, 82, 64), (132, 134, 130),
             (158, 122, 90), (196, 186, 164), (78, 74, 68)]
    for i in range(520):
        px = float(rng.uniform(0, W))
        depth = float(rng.uniform(0, 1) ** 1.5 * 54.0)
        py = float(surface[int(px)]) + 1.0 + depth
        if py > H - 9:
            continue
        r = float(1.2 + rng.uniform(0, 1) ** 3 * (4.6 if depth > 6 else 2.0))
        c = P.rgb(*tones[int(rng.integers(len(tones)))]) * float(rng.uniform(0.85, 1.1))
        c = underwater(c[None, None, :] * pal.tint, np.float32(py)[None, None], 0.16)[0, 0]
        P.clump(cv, noise, px, py, r, r * float(rng.uniform(0.55, 0.8)), c.astype(np.float32),
                rough=0.14, shadow=0.34, fuzz=0.16)
    # Loose grains across the back edge.
    for _ in range(300):
        px = float(rng.uniform(0, W))
        py = float(surface[int(px)]) + float(rng.uniform(-2.5, 4.0))
        r = float(rng.uniform(1.0, 2.6))
        c = P.rgb(*tones[int(rng.integers(len(tones)))]) * float(rng.uniform(0.6, 0.95))
        c = underwater(c[None, None, :] * pal.tint, np.float32(py)[None, None], 0.16)[0, 0]
        P.clump(cv, noise, px, py, r, r * 0.65, c.astype(np.float32), rough=0.14, shadow=0.3,
                fuzz=0.16)
    # A scatter of rubble where the wall meets the sand.
    for i in range(26):
        px = float(rng.uniform(420, 730)) if i % 3 else float(rng.uniform(0, 640))
        py = terrain.substrate_y(px) + float(rng.uniform(-1, 14))
        r = float(rng.uniform(3.5, 10.0))
        c = pal.rock * float(rng.uniform(0.9, 1.5))
        c = underwater(c[None, None, :], np.float32(py)[None, None], 0.22)[0, 0]
        P.clump(cv, noise, px, py, r, r * 0.66, c.astype(np.float32), rough=0.30, shadow=0.40,
                fuzz=0.3)


# ------------------------------------------------------------------ Seiryu rocks
Polygon = list[tuple[float, float]]


def paint_rock(cv: P.Canvas, noise: P.Noise, terrain: Terrain, pal: Palette, rock: Polygon,
               ri: int) -> None:
    """One collision stone on the sand (grey-blue Seiryu with white veins), painted alone into
    its own canvas so it can be moved: contact shadow and banked sand are part of the sprite."""
    rng = noise.rng
    xs = [p[0] for p in rock]
    x0, x1, y1 = min(xs), max(xs), max(p[1] for p in rock)

    # Contact shadow on the sand, falling slightly away from the lamp (translucent black).
    swin = P.window(x0 - 34, y1 - 30, x1 + 40, y1 + 24)
    sx, sy = P.grid(swin)
    sd = np.sqrt(((sx - (x0 + x1) / 2 - 7) / ((x1 - x0) * 0.60)) ** 2 + ((sy - y1 + 1) / 11.0) ** 2)
    shade = (0.45 * P.clip01((1.45 - sd) / 0.75)).astype(np.float32)
    cv.over(swin, np.broadcast_to(P.rgb(14, 22, 18), shade.shape + (3,)), shade)

    _stone(cv, noise, rock, pal, P.rgb(108, 117, 124), P.rgb(126, 118, 104),
           veins=1.0, seed_off=float(ri), wet=0.16)

    # Sand and grit banked against the base.
    for _ in range(int((x1 - x0) / 3)):
        px = float(rng.uniform(x0 - 8, x1 + 8))
        py = terrain.substrate_y(px) + float(rng.uniform(3, 12))
        py = max(py, y1 - 3 + float(rng.uniform(-1, 5)))
        r = float(rng.uniform(1.6, 4.2))
        base = pal.sand * 0.90 if rng.uniform() < 0.6 else P.rgb(104, 112, 118)
        c = underwater(base[None, None, :] * pal.tint, np.float32(py)[None, None], 0.16)[0, 0]
        P.clump(cv, noise, px, py, r, r * 0.65, c.astype(np.float32), rough=0.18,
                shadow=0.25, fuzz=0.25)


def paint_boulders(cv: P.Canvas, noise: P.Noise, terrain: Terrain, pal: Palette) -> None:
    """Protruding lava boulders on the submerged wall, to give it depth."""
    rng = noise.rng
    specs = [(70, 290, 74, 42), (272, 252, 58, 34), (392, 388, 66, 44), (176, 440, 92, 50),
             (488, 500, 56, 40), (58, 560, 80, 56), (330, 576, 74, 46), (566, 606, 58, 38),
             (640, 652, 40, 24), (232, 648, 66, 34)]
    for i, (cx, cy, rx, ry) in enumerate(specs):
        cx = min(cx, _face_x(terrain, cy) - rx * 0.75)
        poly = []
        for k in range(11):
            a = k / 11.0 * 2.0 * math.pi
            r = float(rng.uniform(0.74, 1.12))
            poly.append((cx + math.cos(a) * rx * r, cy + math.sin(a) * ry * r))
        swin = P.window(cx - rx * 1.6, cy - ry, cx + rx * 1.7, cy + ry * 2.2)
        sx, sy = P.grid(swin)
        sd = np.hypot((sx - cx - 9) / (rx * 1.05), (sy - cy - ry * 0.55) / ry)
        cv.darken(swin, 0.55 * P.clip01((1.3 - sd) / 0.6) * cv.alpha[swin])
        tone = pal.rock * float(rng.uniform(0.82, 1.15))
        _stone(cv, noise, poly, pal, tone * 1.08, tone * P.rgb(1.26, 1.16, 0.99), veins=0.0,
               seed_off=20.0 + i, wet=0.22)
        # Moss draped over the top of some of them.
        if i % 3 != 2:
            for _ in range(int(rx * 0.8)):
                px = cx + float(rng.normal(0, rx * 0.36))
                py = cy - ry * 0.72 * math.sqrt(max(0.0, 1.0 - ((px - cx) / rx) ** 2)) + float(rng.normal(3, 3.5))
                r = float(rng.uniform(2.0, 5.5))
                base = pal.moss_dark * 0.4 + pal.moss * float(rng.uniform(0.45, 0.85))
                c = underwater((base * pal.tint)[None, None, :], np.float32(py)[None, None], 0.30)[0, 0]
                P.clump(cv, noise, px, py, r, r * 0.75, c.astype(np.float32), rough=0.55,
                        shadow=0.15, fuzz=0.6)


def _stone(cv: P.Canvas, noise: P.Noise, rock: Polygon, pal: Palette, tone: np.ndarray,
           tone2: np.ndarray, veins: float, seed_off: float, wet: float) -> None:
    """One faceted, lit stone filling a polygon (with a slightly noisy edge)."""
    rng = noise.rng
    xs = [p[0] for p in rock]
    ys = [p[1] for p in rock]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    win = P.window(x0 - 7, y0 - 7, x1 + 7, y1 + 9)
    x, y = P.grid(win)
    x, y = np.broadcast_arrays(x, y)
    wx = x + (noise.fbm(x, y, 16.0, 3, offset=211.0 + seed_off) - 0.5) * 11.0
    wy = y + (noise.fbm(x, y, 16.0, 3, offset=223.0 + seed_off) - 0.5) * 11.0

    # Signed distance to the warped outline (positive inside).
    inside = P.mask_surface(rock, P.window(0, 0, W, H))[
        np.clip(wy, 0, H - 1).astype(np.int32), np.clip(wx, 0, W - 1).astype(np.int32)]
    dist = np.full(x.shape, 1e9, np.float32)
    for (ax, ay), (bx, by) in zip(rock, rock[1:] + rock[:1]):
        vx, vy = bx - ax, by - ay
        t = P.clip01(((wx - ax) * vx + (wy - ay) * vy) / max(1.0, vx * vx + vy * vy))
        dist = np.minimum(dist, np.hypot(wx - ax - t * vx, wy - ay - t * vy))
    dist = np.where(inside, dist, -dist)
    alpha = P.clip01(dist + 0.6)

    # Angular facets: each cell is a tilted plane.
    size = 34.0 if x1 - x0 > 90 else 24.0
    seeds = P.jittered_seeds(rng, x0, y0, x1, y1, size, size * 0.85)
    _f1, _f2, idx = P.voronoi(wx.astype(np.float32), wy.astype(np.float32), seeds, size,
                              size * 0.85, (win[1].start, win[0].start), margin=20)
    n = len(seeds)
    tx = rng.uniform(-0.55, 0.55, n).astype(np.float32)
    ty = rng.uniform(-0.55, 0.55, n).astype(np.float32)
    facet = np.clip(tx[idx] * (wx - seeds[idx, 0]) + ty[idx] * (wy - seeds[idx, 1]), -12, 12)
    roundness = P.clip01(dist / 24.0)
    height = 22.0 * np.sqrt(roundness * (2.0 - roundness)) + facet * 0.55 * P.clip01(dist / 8.0)
    height += (noise.fbm(x, y, 14.0, 4, offset=231.0) - 0.5) * 9.0
    groove = 1.0 - np.abs(2.0 * noise.fbm(x * 0.8 + y * 0.6, y - x * 0.3, 17.0, 3, offset=241.0) - 1.0)
    height -= P.smoothstep(groove, 0.86, 1.0) * 3.0
    light = P.shade(height.astype(np.float32), ambient=0.40, diffuse=0.90)

    col = tone * (0.72 + 0.56 * noise.fbm(x, y, 40.0, 3, offset=251.0 + seed_off))[:, :, None]
    col = P.mix(col, tone2, P.smoothstep(noise.fbm(x, y, 28.0, 2, offset=253.0), 0.55, 0.8))
    col *= (0.88 + 0.24 * rng.random(x.shape, dtype=np.float32))[:, :, None]
    col = col * light[:, :, None]
    col *= (1.0 - 0.30 * P.smoothstep(groove, 0.88, 1.0))[:, :, None]
    # White calcite veins: thin, broken iso-lines of a sheared noise field.
    if veins > 0:
        for cell, angle, width, strength, off in ((46.0, 0.55, 0.014, 0.75, 261.0),
                                                  (27.0, -0.30, 0.012, 0.45, 271.0)):
            u = wx * math.cos(angle) + wy * math.sin(angle)
            v = (wy * math.cos(angle) - wx * math.sin(angle)) * 2.2
            vein = P.clip01(1.0 - np.abs(noise.fbm(u, v, cell, 3, offset=off) - 0.5) / width)
            broken = P.smoothstep(noise.fbm(x, y, 22.0, 2, offset=off + 3.0), 0.40, 0.66)
            col = P.mix(col, P.rgb(196, 201, 200) * (0.55 + 0.45 * light)[:, :, None],
                        vein * broken * strength * veins)
    col *= (1.12 - 0.42 * P.clip01((y - y0) / max(1, y1 - y0)))[:, :, None]
    # A skin of algae/moss near the foot.
    foot = P.clip01((y - (y1 - 20)) / 18.0) * P.smoothstep(noise.fbm(x, y, 11.0, 3, offset=281.0), 0.48, 0.70)
    col = P.mix(col, pal.moss_dark * 1.25, foot * 0.8)
    col = underwater(col * pal.tint, y, wet)
    cv.over(win, col.astype(np.float32), alpha.astype(np.float32))
