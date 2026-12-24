"""Sunken shipwreck ornament (layer PROPS), painted once at build time.

Owner: hardscape agent. A small wooden sailing ship lying broken on the sand
inside ``config.WRECK_BOX``: low bow on the left, raised stern with castle on
the right, bare ribs in the break, masts with rigging and a torn sail, heavy
moss, stones and loose planks. No collision; fish pass before and behind it.
"""

from __future__ import annotations

import math

import numpy as np

from aquarium.core import config as C
from aquarium.core.terrain import Terrain

from . import hardscape_paint as P
from .hardscape_back import spline
from .hardscape_land import Palette, _stone

W, H = C.WIDTH, C.HEIGHT
Point = tuple[float, float]

WATER_COLOR = P.rgb(30, 70, 64)
HAZE = 0.12

WOOD = P.rgb(128, 88, 58)
WOOD_GREY = P.rgb(122, 108, 90)
WOOD_DARK = P.rgb(78, 54, 40)
LAMP2D = (-0.36, -0.93)   # direction towards the lamp on screen
ROPE = P.rgb(164, 142, 98)
CLOTH = P.rgb(128, 126, 96)


# -------------------------------------------------------------------- primitives
def _resample(control: list[Point], step: float = 5.0) -> np.ndarray:
    if len(control) == 2:
        a, b = np.array(control[0], np.float32), np.array(control[1], np.float32)
        n = max(2, int(math.dist(control[0], control[1]) / 14.0) + 1)
        return a + (b - a) * np.linspace(0.0, 1.0, n, dtype=np.float32)[:, None]
    points, _ = spline(control, (1.0, 1.0), step=step)
    return np.array(points, np.float32)


def _strip(cv: P.Canvas, noise: P.Noise, control, w0: float, color: np.ndarray,
           w1: float | None = None, round_: bool = False, jag: tuple[float, float] = (1.0, 1.0),
           light: float = 1.0, shadow: float = 0.30, nails: bool = False) -> None:
    """A board (flat, bevelled) or spar (``round_``) following a polyline.

    ``w0``/``w1`` are the widths at both ends, ``jag`` how ragged each end is
    (px), ``shadow`` darkens what lies just below.
    """
    rng = noise.rng
    pts = control if isinstance(control, np.ndarray) else _resample(list(control))
    n = len(pts)
    half = np.linspace(w0, w0 if w1 is None else w1, n, dtype=np.float32) / 2.0
    pad = float(half.max()) + 7.0
    win = P.window(pts[:, 0].min() - pad, pts[:, 1].min() - pad, pts[:, 0].max() + pad, pts[:, 1].max() + pad)
    x, y = P.grid(win)
    x, y = np.broadcast_arrays(x, y)
    best = np.full(x.shape, 1e9, np.float32)   # distance minus half width
    side = np.zeros(x.shape, np.float32)       # signed offset / half width (+ = up)
    along = np.zeros(x.shape, np.float32)
    width = np.ones(x.shape, np.float32)
    length = 0.0
    for i in range(n - 1):
        (ax, ay), (bx, by) = pts[i], pts[i + 1]
        dx, dy = float(bx - ax), float(by - ay)
        seg = math.hypot(dx, dy) + 1e-6
        rx, ry = x - ax, y - ay
        t = np.clip((rx * dx + ry * dy) / (seg * seg), 0.0, 1.0)
        qx, qy = rx - t * dx, ry - t * dy
        d = np.hypot(qx, qy)
        hw = half[i] + (half[i + 1] - half[i]) * t
        sel = d - hw < best
        # Unit normal pointing towards the lamp side of this segment.
        # Pick the side facing the lamp with one fixed rule (the lamp is up and a bit to the left):
        # a near-vertical mast whose segments lean either way must not flip its lit side.
        nx, ny = -dy / seg, dx / seg
        if nx * LAMP2D[0] + ny * LAMP2D[1] < 0:
            nx, ny = -nx, -ny
        best = np.where(sel, d - hw, best)
        side = np.where(sel, (qx * nx + qy * ny) / hw, side)
        along = np.where(sel, length + t * seg, along)
        width = np.where(sel, hw, width)
        length += seg

    alpha = P.clip01(0.5 - best)
    # Cut both ends flat, splintered.
    for end, other, ragged, near in ((pts[0], pts[1], jag[0], along < 7.0),
                                     (pts[-1], pts[-2], jag[1], along > length - 7.0)):
        tx, ty = float(other[0] - end[0]), float(other[1] - end[1])
        norm = math.hypot(tx, ty) + 1e-6
        proj = ((x - end[0]) * tx + (y - end[1]) * ty) / norm
        off = ((x - end[0]) * -ty + (y - end[1]) * tx) / norm
        tooth = noise.at(off / 2.4 + float(rng.uniform(0, 200)), off * 0.0) * ragged
        alpha = np.where(near, alpha * P.clip01(proj - tooth + 0.6), alpha)

    s = np.clip(side, -1.0, 1.0)
    off_px = s * width
    seed = float(rng.uniform(0, 250))
    grain = noise.at(along / 38.0 + seed, off_px / 2.1 + seed * 0.3)
    fine = noise.at(along / 8.0 + seed, off_px / 1.2)
    patch = noise.fbm(x, y, 26.0, 3, offset=seed)
    col = color * (0.70 + 0.60 * grain)[:, :, None]
    col = P.mix(col, WOOD_GREY * 0.95, P.smoothstep(patch, 0.52, 0.78) * 0.65)
    col *= (0.84 + 0.32 * fine)[:, :, None]
    col *= (1.0 - 0.30 * P.smoothstep(patch, 0.0, 0.0001) * P.smoothstep(noise.fbm(x, y, 9.0, 2, offset=seed + 9), 0.62, 0.80))[:, :, None]
    if round_:
        lit = 0.34 + 0.95 * np.clip(s * 0.62 + np.sqrt(1.0 - s * s) * 0.70, 0.0, 1.0)
    else:
        lit = 0.94 + 0.16 * s
        lit += 0.34 * P.smoothstep(s, 0.45, 0.75) * (1.0 - P.smoothstep(s, 0.86, 1.0))
        lit *= 1.0 - 0.55 * P.smoothstep(-s, 0.55, 1.0) - 0.28 * P.smoothstep(s, 0.88, 1.0)
    col = col * (lit * light)[:, :, None]

    if shadow > 0:
        dy_s, dx_s = 4, 2
        cast = np.zeros_like(alpha)
        cast[dy_s:, dx_s:] = alpha[:-dy_s, :-dx_s]
        cv.darken(win, shadow * cast * (1.0 - alpha) * cv.alpha[win])
    cv.over(win, col.astype(np.float32), alpha.astype(np.float32))

    if nails and length > 30:
        us = np.arange(9.0, length - 8.0, 27.0) + rng.uniform(-3, 3)
        acc = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
        nx_ = np.interp(us, acc, pts[:, 0])
        ny_ = np.interp(us, acc, pts[:, 1])
        dark = np.broadcast_to(P.rgb(34, 26, 22), (len(us), 3))
        P.dots(cv, nx_, ny_, dark, alpha=0.9, size=2)
        P.dots(cv, nx_, ny_ - 1, np.broadcast_to(P.rgb(150, 128, 104), (len(us), 3)), alpha=0.6)


def _fill(cv: P.Canvas, noise: P.Noise, poly: list[Point], color: np.ndarray, alpha: float = 1.0) -> None:
    """Dark, mottled polygon: the inside of the hull."""
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    win = P.window(min(xs) - 2, min(ys) - 2, max(xs) + 2, max(ys) + 2)
    x, y = P.grid(win)
    x, y = np.broadcast_arrays(x, y)
    a = P.box_blur(P.mask_surface(poly, win).astype(np.float32), 1, 1) * alpha
    col = color * (0.55 + 0.9 * noise.fbm(x, y * 3.0, 24.0, 3, offset=411.0))[:, :, None]
    cv.over(win, col.astype(np.float32), a)


def _rope(cv: P.Canvas, noise: P.Noise, a: Point, b: Point, sag: float, width: float = 2.6) -> np.ndarray:
    """Sagging twisted line from ``a`` to ``b``; returns its points."""
    t = np.linspace(0.0, 1.0, max(6, int(math.dist(a, b) / 9.0)), dtype=np.float32)
    pts = np.stack([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t + sag * 4.0 * t * (1 - t)], 1)
    _strip(cv, noise, pts, width, ROPE, round_=True, jag=(0.0, 0.0), shadow=0.0)
    return pts


def _moss(cv: P.Canvas, noise: P.Noise, pal: Palette, x: float, y: float, spread: float,
          count: int, slope: float = 0.0, rmax: float = 6.0) -> None:
    """A colony of small fuzzy cushions with light leaflets on top."""
    rng = noise.rng
    lx: list[np.ndarray] = []
    ly: list[np.ndarray] = []
    lc: list[np.ndarray] = []
    greens = (pal.moss * 1.05, pal.moss_light * 0.95, pal.moss * 0.78, P.rgb(96, 140, 46))
    for _ in range(count):
        dx = float(rng.normal(0, spread * 0.5))
        px, py = x + dx, y + dx * slope + float(rng.normal(0, 2.0))
        r = float(rng.uniform(2.2, rmax))
        col = greens[int(rng.integers(len(greens)))] * float(rng.uniform(0.85, 1.15)) * pal.tint
        P.clump(cv, noise, px, py, r, r * 0.72, (col * 0.88).astype(np.float32), rough=0.55,
                shadow=0.22, fuzz=0.55)
        k = int(r * r * 0.8)
        ang = rng.uniform(0, math.tau, k)
        rad = np.sqrt(rng.uniform(0, 1, k)) * r * 1.2
        ox = px + np.cos(ang) * rad
        oy = py + np.sin(ang) * rad * 0.7
        lift = np.clip(0.6 - (oy - py) / r * 0.6, 0.0, 1.0) * rng.uniform(0.3, 1.0, k)
        lx.append(ox)
        ly.append(oy)
        lc.append((col * (0.65 + 0.8 * lift)[:, None]).astype(np.float32))
    if lx:
        P.dots(cv, np.concatenate(lx), np.concatenate(ly), np.concatenate(lc), alpha=0.9)


def _strands(cv: P.Canvas, noise: P.Noise, pal: Palette, pts: np.ndarray, count: int,
             lo: float, hi: float) -> None:
    """Moss hanging in wisps from random places of a line, with a few tufts."""
    rng = noise.rng
    xs: list[float] = []
    ys: list[float] = []
    cs: list[np.ndarray] = []
    for _ in range(count):
        x, y = pts[int(rng.integers(len(pts)))]
        x, y = float(x) + float(rng.uniform(-4, 4)), float(y) + 1.0
        base = pal.moss * float(rng.uniform(0.75, 1.35)) * pal.tint
        length = int(rng.uniform(lo, hi))
        for i in range(length):
            x += float(rng.uniform(-0.55, 0.55))
            y += 1.0
            col = base * (1.0 - 0.3 * i / max(1, length))
            xs.extend((x, x + 1.0))
            ys.extend((y, y))
            cs.extend((col, col * 0.8))
            if i % 3 == 0:
                side = 1.0 if i % 2 else -1.0
                xs.extend((x + side * 2.0, x + side * 3.0))
                ys.extend((y, y + 1.0))
                cs.extend((col * 1.3, col * 1.1))
    P.dots(cv, np.array(xs), np.array(ys), np.array(cs, np.float32), alpha=0.9)


# ------------------------------------------------------------------- the vessel
def _hull(cv: P.Canvas, noise: P.Noise, sheer: list[Point], keel: list[Point], planks: int,
          breaks: str) -> tuple[np.ndarray, np.ndarray]:
    """One half of the hull: dark inside, ribs, then planking with gaps.

    Curves run from left to right; ``breaks`` names the splintered end.
    """
    rng = noise.rng
    n = 24
    top = _resample(sheer, 3.0)
    bot = _resample(keel, 3.0)
    idx = np.linspace(0, 1, n)
    top = np.stack([np.interp(idx, np.linspace(0, 1, len(top)), top[:, i]) for i in (0, 1)], 1).astype(np.float32)
    bot = np.stack([np.interp(idx, np.linspace(0, 1, len(bot)), bot[:, i]) for i in (0, 1)], 1).astype(np.float32)
    _fill(cv, noise, [tuple(p) for p in top] + [tuple(p) for p in bot[::-1]], P.rgb(16, 11, 9))

    # Ribs inside, seen through the holes and standing proud of the break.
    for k, t in enumerate(np.linspace(0.06, 0.96, 8)):
        i = int(t * (n - 1))
        a, b = top[i], bot[i]
        near_break = t > 0.68 if breaks == "right" else t < 0.34
        rise = float(rng.uniform(10, 30)) if near_break else float(rng.uniform(1, 5))
        bulge = 8.0 if breaks == "right" else -8.0
        rib = [(float(b[0]), float(b[1])), (float((a[0] + b[0]) / 2 + bulge), float((a[1] + b[1]) / 2)),
               (float(a[0]), float(a[1] - rise))]
        _strip(cv, noise, rib, 9.0, WOOD_DARK * (1.15 if near_break else 0.9), w1=6.0, jag=(0.0, 6.0))

    for k in range(planks):
        f = (k + 0.5) / planks
        line = top + (bot - top) * f
        thick = float(np.median(np.linalg.norm(bot - top, axis=1))) / planks
        lo, hi = 0.0, 1.0
        cut = float(rng.uniform(0.0, 0.16)) * (1.3 if k in (1, 2) else 0.7)
        if breaks == "right":
            hi = 1.0 - cut
        else:
            lo = cut
        spans = [(lo, hi)]
        if k == planks // 2:  # a hole stove in the side
            mid = 0.42 if breaks == "right" else 0.55
            spans = [(lo, mid - 0.10), (mid + 0.09, hi)]
        for s0, s1 in spans:
            i0, i1 = int(round(s0 * (n - 1))), int(round(s1 * (n - 1)))
            if i1 - i0 < 2:
                continue
            tone = WOOD * float(rng.uniform(0.80, 1.18))
            if rng.uniform() < 0.3:
                tone = WOOD_GREY * float(rng.uniform(0.75, 1.0))
            ragged = (8.0 if s0 > 0.001 else 1.0, 8.0 if s1 < 0.999 else 1.0)
            _strip(cv, noise, line[i0:i1 + 1], thick + 1.6, tone, jag=ragged,
                   light=1.08 - 0.45 * f, nails=True)
    return top, bot


def _castle(cv: P.Canvas, noise: P.Noise, pal: Palette) -> None:
    """Stern castle: planked wall, broken windows, upper deck and railing."""
    rng = noise.rng
    a, b = (432.0, 560.0), (548.0, 494.0)
    slope = (b[1] - a[1]) / (b[0] - a[0])

    def deck(x: float, lift: float) -> Point:
        return x, a[1] + (x - a[0]) * slope - lift

    _fill(cv, noise, [deck(432, 0), deck(550, 0), deck(552, 50), deck(440, 46)], P.rgb(40, 28, 22))
    for lift in (4.0, 11.0, 18.0, 25.0, 32.0, 39.0):
        _strip(cv, noise, [deck(433, lift), deck(551, lift)], 8.5, WOOD * float(rng.uniform(0.8, 1.15)),
               jag=(3.0, 1.0), nails=True)
    for x in (447.0, 481.0, 515.0):  # windows
        _fill(cv, noise, [deck(x, 19), deck(x + 22, 19), deck(x + 20, 36), deck(x, 36)], P.rgb(10, 8, 7))
        _strip(cv, noise, [deck(x + 11, 19), deck(x + 11 + float(rng.uniform(-4, 4)), 36)], 3.0, WOOD_GREY,
               jag=(0.0, 5.0), shadow=0.0)
        _strip(cv, noise, [deck(x, 29), deck(x + float(rng.uniform(10, 22)), 28)], 2.6, WOOD_GREY,
               jag=(0.0, 4.0), shadow=0.0)
    for x in (436.0, 471.0, 506.0, 541.0):  # posts between them
        _strip(cv, noise, [deck(x, 2), deck(x + 2, 46)], 11.0, WOOD_DARK * 1.35, round_=True)
    _strip(cv, noise, [deck(428, 47), deck(556, 49)], 9.0, WOOD * 1.12, jag=(6.0, 2.0), nails=True)
    for i, x in enumerate(np.arange(438.0, 552.0, 13.0)):
        if i in (2, 6):
            continue  # broken balusters
        _strip(cv, noise, [deck(x, 50), deck(x + float(rng.uniform(-1, 2)), 66)], 4.4, WOOD * 0.95,
               round_=True, jag=(0.0, 1.0), shadow=0.15)
    _strip(cv, noise, [deck(436, 68), deck(502, 68)], 5.0, WOOD * 1.1, jag=(1.0, 7.0))
    _strip(cv, noise, [deck(524, 68), deck(554, 69)], 5.0, WOOD * 1.1, jag=(7.0, 1.0))


def _debris(cv: P.Canvas, noise: P.Noise, terrain: Terrain, pal: Palette) -> None:
    """Reddish splinters and rust-brown grit scattered on the sand."""
    rng = noise.rng
    for _ in range(150):
        x = float(rng.uniform(80, 556))
        y = float(rng.uniform(652, 667))
        r = float(rng.uniform(1.2, 3.4))
        col = P.rgb(132, 74, 46) * float(rng.uniform(0.65, 1.15))
        P.clump(cv, noise, x, y, r * 1.4, r * 0.6, col.astype(np.float32), rough=0.4, shadow=0.25, fuzz=0.4)


def paint_wreck(noise: P.Noise, terrain: Terrain, pal: Palette) -> P.Canvas:
    """The whole ornament on its own canvas (straight alpha)."""
    cv = P.Canvas()

    # ---- standing rigging behind the hull, mizzen and main mast
    _rope(cv, noise, (336, 344), (214, 596), 5.0, 2.0)
    _strip(cv, noise, [(456, 520), (470, 470), (487, 402)], 10.0, WOOD * 0.85, w1=6.0, round_=True,
           jag=(0.0, 9.0))

    # ---- torn sail hanging from the yard
    sail = [(276, 432), (330, 420), (398, 404), (392, 446), (402, 482), (380, 470), (372, 520),
            (356, 488), (342, 532), (330, 492), (308, 510), (304, 472), (284, 488), (288, 458)]
    _fill(cv, noise, sail, CLOTH * 0.80, alpha=0.96)
    for x0, y0, x1, y1 in ((296, 430, 306, 492), (330, 422, 340, 514), (366, 414, 372, 498)):
        _strip(cv, noise, [(x0, y0), ((x0 + x1) / 2 + 7, (y0 + y1) / 2), (x1, y1)], 9.0, CLOTH,
               w1=4.0, round_=True, jag=(0.0, 8.0), light=0.62, shadow=0.0)
    for cx, cy, rr in ((318, 462, 9), (366, 444, 7)):  # holes
        _fill(cv, noise, [(cx - rr, cy), (cx - 2, cy - rr), (cx + rr, cy - 3), (cx + 3, cy + rr * 1.3)],
              P.rgb(22, 30, 26))

    # The main mast is one continuous spar, painted over the sail (the sail hangs from the yard
    # behind it), so it reads as a single piece of wood from the crow's nest to the deck.
    _strip(cv, noise, [(322, 656), (318, 540), (328, 440), (340, 344)], 17.0, WOOD * 0.98, w1=7.0,
           round_=True, jag=(0.0, 7.0))

    # ---- yard and crow's nest
    _strip(cv, noise, [(262, 437), (412, 398)], 9.0, WOOD * 1.05, w1=7.0, round_=True, jag=(3.0, 8.0))
    _strip(cv, noise, [(320, 383), (356, 377)], 8.0, WOOD, jag=(5.0, 5.0))
    for x in (324.0, 338.0, 352.0):
        _strip(cv, noise, [(x, 381 - (x - 320) * 0.17), (x, 366 - (x - 320) * 0.17)], 3.6, WOOD * 0.9,
               round_=True, shadow=0.0)
    _strip(cv, noise, [(318, 368), (357, 361)], 4.0, WOOD, jag=(4.0, 4.0))

    # ---- bow (left) and stern (right) halves
    _strip(cv, noise, [(152, 570), (118, 547), (76, 520)], 11.0, WOOD, w1=5.0, round_=True, jag=(0.0, 4.0))
    bow_top, _ = _hull(cv, noise, [(114, 542), (158, 566), (222, 590), (296, 596)],
                       [(132, 570), (158, 626), (206, 660), (298, 668)], 11, "right")
    stern_top, _ = _hull(cv, noise, [(338, 604), (392, 578), (452, 552), (550, 494)],
                         [(352, 668), (428, 668), (500, 648), (536, 582)], 11, "left")
    # Heavy rails along the deck edges, wales and keel.
    _strip(cv, noise, [(110, 538), (158, 563), (222, 587), (266, 594)], 10.0, WOOD * 1.14, jag=(2.0, 9.0),
           nails=True)
    _strip(cv, noise, [(134, 578), (176, 614), (230, 630), (282, 632)], 7.0, WOOD_DARK * 1.2, jag=(1.0, 9.0),
           nails=True)
    _strip(cv, noise, [(360, 595), (400, 575), (452, 553), (550, 495)], 10.0, WOOD * 1.14, jag=(9.0, 2.0),
           nails=True)
    _strip(cv, noise, [(362, 638), (430, 626), (490, 603), (543, 556)], 7.5, WOOD_DARK * 1.2, jag=(9.0, 1.0),
           nails=True)
    _strip(cv, noise, [(544, 492), (536, 540), (530, 590), (505, 644)], 11.0, WOOD_DARK * 1.35, round_=True)
    _strip(cv, noise, [(114, 540), (128, 572), (152, 620), (192, 658)], 10.0, WOOD_DARK * 1.35, round_=True)
    # Deck posts of the bow rail.
    for x, y, hgt in ((142, 556, 22), (168, 569, 26), (196, 579, 17), (226, 587, 30), (250, 592, 14)):
        _strip(cv, noise, [(x, y), (x - 3, y - hgt)], 6.0, WOOD, round_=True, jag=(0.0, 5.0), shadow=0.2)
    _strip(cv, noise, [(139, 536), (176, 547), (223, 558)], 4.5, WOOD * 1.05, jag=(2.0, 8.0))
    # Broken foremast stump and fallen beams in the gap.
    _strip(cv, noise, [(222, 598), (214, 546), (208, 500)], 14.0, WOOD, w1=10.0, round_=True, jag=(0.0, 14.0))
    _castle(cv, noise, pal)
    for a, b, wd, tone in (((262, 662), (348, 604), 11.0, 0.95), ((290, 640), (374, 662), 9.0, 1.1),
                           ((306, 668), (316, 590), 8.0, 0.8), ((244, 610), (318, 648), 7.0, 0.85),
                           ((350, 660), (372, 596), 8.0, 0.9)):
        _strip(cv, noise, [a, b], wd, WOOD * tone, jag=(9.0, 9.0), nails=True)

    for a, b, wd in (((296, 612), (322, 596), 6.0), ((292, 640), (330, 646), 7.0), ((340, 618), (312, 626), 5.0),
                     ((346, 648), (318, 636), 6.0), ((288, 600), (306, 578), 4.0), ((352, 600), (344, 570), 4.0)):
        _strip(cv, noise, [a, b], wd, WOOD * float(noise.rng.uniform(0.75, 1.1)), jag=(0.0, 9.0))

    # ---- running rigging
    lines = [_rope(cv, noise, (78, 520), (338, 346), 13.0, 3.0),
             _rope(cv, noise, (110, 540), (329, 420), 9.0),
             _rope(cv, noise, (340, 346), (536, 430), 12.0, 3.0),
             _rope(cv, noise, (262, 437), (208, 506), 6.0, 2.0),
             _rope(cv, noise, (412, 398), (487, 404), 9.0, 2.0),
             _rope(cv, noise, (408, 400), (452, 546), 10.0, 2.2),
             _rope(cv, noise, (264, 438), (290, 596), 5.0, 2.0),
             _rope(cv, noise, (79, 522), (116, 612), 16.0, 2.2)]

    # ---- moss: rails, decks, spars, sail and rigging
    for x, y, spread, count, slope, rmax in (
            (135, 546, 22, 16, 0.5, 5.5), (200, 581, 40, 26, 0.3, 6.5), (258, 592, 22, 14, 0.1, 7.0),
            (384, 577, 30, 20, -0.45, 6.5), (440, 552, 24, 12, -0.45, 5.0), (463, 493, 40, 20, -0.56, 5.0),
            (525, 455, 30, 20, -0.56, 6.0), (492, 569, 26, 14, -0.5, 6.0), (180, 634, 30, 14, 0.4, 6.0),
            (341, 362, 18, 22, -0.2, 6.5), (288, 428, 22, 16, -0.26, 5.5), (366, 408, 40, 34, -0.26, 7.0),
            (352, 438, 26, 20, 0.3, 6.0), (300, 456, 14, 9, 0.6, 5.0), (210, 505, 10, 7, 0.0, 5.0),
            (96, 533, 18, 9, 0.62, 4.5), (316, 610, 40, 16, 0.0, 6.0), (486, 405, 8, 6, 0.0, 4.5),
            (410, 648, 40, 12, 0.0, 5.0), (322, 532, 5, 5, 0.0, 4.5),
            (300, 444, 20, 14, 0.2, 5.0), (380, 424, 18, 18, 0.0, 6.0), (346, 478, 22, 9, -0.2, 4.0),
            (168, 604, 26, 9, 0.6, 4.0), (246, 646, 30, 8, 0.1, 4.0), (500, 612, 34, 12, -0.7, 4.5),
            (420, 622, 36, 9, -0.2, 4.0), (170, 570, 34, 22, 0.5, 7.5), (230, 592, 44, 26, 0.2, 8.0),
            (380, 585, 40, 24, -0.45, 7.5), (470, 540, 40, 24, -0.5, 7.5), (520, 500, 30, 20, -0.56, 7.0),
            (150, 560, 30, 18, 0.5, 7.0), (330, 600, 36, 18, 0.0, 7.0), (260, 640, 50, 18, 0.0, 6.0), (536, 530, 6, 9, 0.0, 4.5)):
        _moss(cv, noise, pal, x, y, spread, count, slope, rmax)
    for pts, count, lo, hi in ((lines[0], 20, 5, 30), (lines[2], 16, 5, 34), (lines[1], 7, 4, 18),
                               (lines[5], 5, 4, 16), (lines[7], 8, 6, 34)):
        _strands(cv, noise, pal, pts, count, lo, hi)
        for _ in range(count // 3):
            x, y = pts[int(noise.rng.integers(1, len(pts) - 1))]
            _moss(cv, noise, pal, float(x), float(y) + 1.0, 7, 5, 0.0, 3.8)
    for a, b, count, hi in (((264, 440), (410, 402), 22, 30), ((150, 566), (290, 598), 8, 18),
                            ((380, 586), (545, 500), 9, 22), ((284, 484), (398, 476), 10, 24)):
        _strands(cv, noise, pal, _resample([a, b]), count, 5, hi)

    # ---- stones and loose planks around the base
    for i, (cx, cy, rx, ry) in enumerate(((106, 646, 34, 28), (146, 660, 24, 16), (252, 660, 30, 19), (284, 666, 16, 10),
                                          (398, 660, 36, 20), (432, 666, 20, 11), (514, 645, 42, 32),
                                          (550, 661, 15, 12), (196, 666, 17, 10), (82, 660, 20, 14), (338, 665, 22, 12), (470, 664, 24, 14), (222, 668, 12, 8))):
        poly = []
        for k in range(8):
            ang = k / 8.0 * math.tau
            r = float(noise.rng.uniform(0.72, 1.15))
            poly.append((cx + math.cos(ang) * rx * r, cy + math.sin(ang) * ry * r))
        tone = P.rgb(78, 74, 70) * float(noise.rng.uniform(0.8, 1.2))
        _stone(cv, noise, poly, pal, tone, P.rgb(104, 76, 60), veins=0.0, seed_off=60.0 + i, wet=0.0)
        if i % 2 == 0:
            _moss(cv, noise, pal, cx - 3, cy - ry * 0.7, rx * 0.8, 7, 0.0, 4.5)
    _strip(cv, noise, [(90, 664), (140, 670)], 7.0, WOOD * 0.8, jag=(6.0, 7.0), nails=True)
    _strip(cv, noise, [(300, 668), (362, 659)], 6.0, WOOD * 0.95, jag=(6.0, 7.0), nails=True)
    _strip(cv, noise, [(160, 666), (232, 656)], 8.0, WOOD * 1.05, jag=(7.0, 7.0), nails=True)
    _strip(cv, noise, [(420, 660), (490, 667)], 7.0, WOOD * 0.9, jag=(8.0, 6.0), nails=True)
    _debris(cv, noise, terrain, pal)

    _finish(cv, noise, terrain)
    return cv


def _finish(cv: P.Canvas, noise: P.Noise, terrain: Terrain) -> None:
    """Bury the keel, light and haze the ornament, add its shadow on the sand."""
    x0, y0, x1, y1 = C.WRECK_BOX
    x = np.arange(W, dtype=np.float32)[None, :]
    y = np.arange(H, dtype=np.float32)[:, None]
    # Sand line: the lowest parts sink into the bed, unevenly.
    sand = np.array([terrain.substrate_y(i) for i in range(W)], np.float32)[None, :]
    # The foot thins out towards both ends, so the moved wreck never ends in a straight cut.
    ends = np.sqrt(P.clip01(np.minimum(x - x0, x1 - x) / 60.0))
    uneven = (noise.fbm(x, x * 0.0, 22.0, 3, offset=421.0) - 0.5) * 22.0
    line = sand - 3.0 + (13.0 + uneven) * ends
    cv.alpha *= P.clip01((np.minimum(line, float(y1)) - y) / 3.0 + 0.5)
    cv.alpha[:, :x0] = 0.0
    cv.alpha[:, x1 + 1:] = 0.0
    cv.alpha[:y0, :] = 0.0

    # Weathering: algae stains, water-logged dark patches and fine grit.
    xx, yy = np.broadcast_arrays(x, y)
    algae = P.smoothstep(noise.fbm(xx, yy, 34.0, 3, offset=431.0), 0.50, 0.72)
    cv.color = P.mix(cv.color, cv.color * P.rgb(0.72, 1.06, 0.62), algae * 0.75)
    grime = P.smoothstep(noise.fbm(xx, yy, 14.0, 3, offset=441.0), 0.55, 0.78)
    cv.color *= (1.0 - 0.30 * grime)[:, :, None]
    cv.color *= (0.90 + 0.20 * noise.rng.random((H, W), dtype=np.float32))[:, :, None]

    shade = 1.24 - 0.22 * P.clip01((y - 420.0) / 240.0)
    color = cv.color * shade[:, :, None] * (1.0 - HAZE) + WATER_COLOR * HAZE
    color *= (1.0 - 0.22 * P.smoothstep(y - sand, -22.0, 8.0))[:, :, None]  # occlusion at the foot

    # Contact shadow on the sand, under (never over) the ship.
    ground = np.zeros((H, W), np.float32)
    for cx, rx in ((198.0, 100.0), (318.0, 70.0), (445.0, 122.0)):
        d = np.sqrt(((x - cx) / rx) ** 2 + ((y - 661.0) / 10.0) ** 2)
        ground = np.maximum(ground, 0.30 * P.clip01((1.35 - d) / 0.7))
    ground *= P.clip01(y - sand + 2.0)
    # ... and a faint one falling on the wall behind, to lift the silhouette.
    cast = np.zeros_like(ground)
    cast[12:, 9:] = P.box_blur(cv.alpha, 5, 2)[:-12, :-9]
    ground = np.maximum(ground, 0.24 * cast * P.clip01(sand + 12.0 - y))

    # Keep every shadow inside the ornament's box (the ellipses overhung it by ~50 px).
    fence = P.clip01((x1 + 8.0 - x) / 10.0) * P.clip01((x - (x0 - 8.0)) / 10.0)
    ground = ground * fence
    out = cv.alpha + ground * (1.0 - cv.alpha)
    weight = np.where(out > 1e-4, cv.alpha / np.maximum(out, 1e-4), 0.0)[:, :, None]
    cv.color = (color * weight + P.rgb(6, 10, 10) * (1.0 - weight)).astype(np.float32)
    cv.alpha = out.astype(np.float32)
