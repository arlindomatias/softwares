"""Gnarled marine driftwood trunk, forks, stubs, prop roots and aerial roots."""

from __future__ import annotations

import numpy as np
import pygame

from aquarium.core.terrain import Terrain

from . import hardscape_paint as P

SS = 3                       # supersampling of the root masks
LIT = P.rgb(146, 112, 84)
SHADE = P.rgb(62, 46, 40)
BLEACH = P.rgb(156, 140, 124)
CUT = P.rgb(184, 160, 132)
ROOT_LIT = P.rgb(104, 78, 62)
ROOT_SHADE = P.rgb(52, 38, 34)
MAX_ROOT_Y = 224.0


def _bezier(p0, p1, p2, p3, n: int) -> np.ndarray:
    t = np.linspace(0.0, 1.0, n)[:, None]
    a, b, c, d = (np.array(p, np.float32) for p in (p0, p1, p2, p3))
    return (1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t ** 2 * c + t ** 3 * d


def _catmull(points: list, per: int = 24) -> np.ndarray:
    """Smooth centripetal-ish curve through the capsule chain."""
    p = [np.array(points[0], np.float32) * 2 - np.array(points[1], np.float32)]
    p += [np.array(q, np.float32) for q in points]
    p.append(np.array(points[-1], np.float32) * 2 - np.array(points[-2], np.float32))
    out = []
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = p[i - 1], p[i], p[i + 1], p[i + 2]
        for t in np.linspace(0, 1, per, endpoint=False):
            out.append(0.5 * (2 * p1 + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    out.append(p[-2])
    return np.array(out, np.float32)


def _resample(pts: np.ndarray, step: float = 1.5) -> np.ndarray:
    seg = np.hypot(*np.diff(pts, axis=0).T)
    along = np.concatenate([[0], np.cumsum(seg)])
    t = np.arange(0, along[-1], step)
    return np.stack([np.interp(t, along, pts[:, 0]), np.interp(t, along, pts[:, 1])], 1)


def _wobble(pts: np.ndarray, rng: np.random.Generator, amp: float, knots: int = 6) -> np.ndarray:
    n = len(pts)
    seg = np.gradient(pts, axis=0)
    norm = np.stack([-seg[:, 1], seg[:, 0]], axis=1)
    norm /= np.maximum(np.hypot(norm[:, 0], norm[:, 1]), 1e-4)[:, None]
    off = np.interp(np.linspace(0, knots - 1, n), np.arange(knots), rng.uniform(-amp, amp, knots))
    return pts + norm * off[:, None]


def _wood(cv: P.Canvas, noise: P.Noise, pts: np.ndarray, hw: np.ndarray, seed: int,
          knots: list[tuple[float, float, float]] | None = None, cut_end: bool = False,
          wt: float = 180.0, queue: list | None = None, joint: bool = False,
          cast: bool = True) -> None:
    """Paint a variable-girth, grained, lit-from-above limb along ``pts``.

    Returns the coverage array of the window for contact shadows (window, alpha).
    """
    pad = float(hw.max()) + 6
    win = P.window(pts[:, 0].min() - pad, pts[:, 1].min() - pad,
                   pts[:, 0].max() + pad, pts[:, 1].max() + pad + 34)
    ys, xs = win
    h, w = ys.stop - ys.start, xs.stop - xs.start
    x, y = P.grid(win)
    px = np.broadcast_to(x, (h, w)).reshape(-1)
    py = np.broadcast_to(y, (h, w)).reshape(-1)
    seg = np.gradient(pts, axis=0)
    seg /= np.maximum(np.hypot(seg[:, 0], seg[:, 1]), 1e-4)[:, None]
    nrm = np.stack([-seg[:, 1], seg[:, 0]], 1)
    if nrm[len(nrm) // 2, 1] < 0:
        nrm = -nrm            # +d is always the lower side
    arc = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    best = np.full(px.shape, 1e9, np.float32)
    idx = np.zeros(px.shape, np.int32)
    for i0 in range(0, len(pts), 48):
        c = pts[i0:i0 + 48]
        d2 = (px[:, None] - c[None, :, 0]) ** 2 + (py[:, None] - c[None, :, 1]) ** 2
        j = d2.argmin(1)
        m = d2[np.arange(len(px)), j]
        better = m < best
        best = np.where(better, m, best)
        idx = np.where(better, i0 + j, idx)
    dist = np.sqrt(best).reshape(h, w)
    idx = idx.reshape(h, w)
    s = arc[idx]
    d = ((x - pts[idx, 0]) * nrm[idx, 0] + (y - pts[idx, 1]) * nrm[idx, 1])
    width = hw[idx]
    edge = (noise.fbm(s, np.sign(d) * 40.0, 21, 2, offset=seed + 1) - 0.5) * 6.0
    edge += (noise.fbm(x, y, 5.0, 2, offset=seed + 2) - 0.5) * 0.8
    cover = P.clip01(width - dist + edge + 0.5)
    u = np.clip(d / np.maximum(width, 1.0), -1, 1)
    tw = d + s * 0.07      # twisted grain coordinate

    cyl = np.sqrt(P.clip01(1 - u * u))
    v = np.clip((y - pts[idx, 1]) / np.maximum(width, 1.0), -1.2, 1.2)
    grad = 1.16 - 0.90 * P.smoothstep(v, -0.40, 0.72)     # lit top third, dark lower third
    lit = (0.38 + 0.62 * cyl) * grad * 1.05
    grain = noise.fbm(s, tw * 4.5, 34, 3, offset=seed + 3)
    fine = noise.fbm(s, tw * 2.6, 9, 2, offset=seed + 4)
    ridge = np.sin(tw * 0.9 + grain * 10.0)
    lit = lit * (0.70 + 0.62 * grain) + ridge * 0.09 + (fine - 0.5) * 0.26
    crack_noise = np.abs(noise.fbm(s * 0.55, tw * 3.4, 25, 3, offset=seed + 5) - 0.5)
    crack = np.exp(-(crack_noise / 0.030) ** 2) * P.clip01(cyl * 1.3)
    deep = np.abs(noise.fbm(s * 0.35, tw * 2.2, 52, 2, offset=seed + 6) - 0.5)
    crack = np.maximum(crack, np.exp(-(deep / 0.022) ** 2) * 0.8)
    lit = lit * (1 - 0.72 * crack) + 0.07 * np.roll(crack, -1, axis=0) * (1 - crack)

    if knots:
        for ks, kd, kr in knots:
            r = np.sqrt(((s - ks) * 0.85) ** 2 + ((d - kd) * 1.25) ** 2)
            core = np.exp(-(r / kr) ** 2)
            rings = 0.5 + 0.5 * np.sin(r * 1.7)
            lit = lit * (1 - 0.50 * core * (0.55 + 0.45 * rings))
            lit += 0.22 * np.exp(-((r - kr * 1.25) / 1.6) ** 2) * grad
            under = np.sqrt(((s - ks) * 0.8) ** 2 + ((d - kd - kr * 1.3) * 1.0) ** 2)
            lit *= 1 - 0.30 * np.exp(-(under / (kr * 1.1)) ** 2)

    base = P.mix(SHADE, LIT, P.clip01(lit * 1.02) ** 1.25)
    bleach = P.smoothstep(noise.fbm(s, tw * 3, 60, 3, offset=seed + 7), 0.48, 0.66)
    bleach *= P.clip01(0.55 - u * 0.5)
    col = P.mix(base, BLEACH * np.clip(lit, 0.35, 1.1)[:, :, None], bleach * 0.62)
    pink = P.smoothstep(noise.fbm(x, y, 40, 2, offset=seed + 8), 0.55, 0.75)
    col = col * (1 + 0.04 * pink)[:, :, None] + pink[:, :, None] * P.rgb(5, 0, 3)
    if cut_end:
        tip = P.smoothstep(s, arc[-1] - 3.5, arc[-1] - 1.5)
        rings = 0.80 + 0.20 * np.sin(np.hypot(x - pts[-1, 0], y - pts[-1, 1]) * 2.2)
        col = P.mix(col, CUT * rings[:, :, None] * 0.92, tip * (1 - np.abs(u) * 0.2))
    if joint:
        col *= (1 - 0.45 * np.exp(-(s / 9.0) ** 2))[:, :, None]
    bounce = P.smoothstep(v, 0.70, 1.0) * P.clip01(1 - np.abs(u) * 0.2)
    col = col + bounce[:, :, None] * P.rgb(6, 11, 17) * (1 - P.smoothstep(y, wt - 4, wt + 6))[:, :, None]
    below = P.smoothstep(y, wt - 2, wt + 10)
    col = P.mix(col, col * P.rgb(0.7, 0.74, 0.82), below * 0.5)

    piece = (win, cover, col, cast, joint)
    if queue is None:
        _flush([piece], cv, wt)
    else:
        queue.append(piece)


def _flush(pieces: list, cv: P.Canvas, terrain_wt: float = 180.0) -> None:
    """Cast every shadow first, then paint the wood pieces in order."""
    for win, cover, _col, cast, _j in pieces:
        if not cast:
            continue
        ys, xs = win
        y = np.arange(ys.start, ys.stop, dtype=np.float32)[:, None]
        away = 1 - cover
        contact = P.box_blur(np.roll(cover, 3, axis=0), 3, 2) * 1.7
        pen = np.maximum(P.box_blur(np.roll(cover, 12, axis=0), 7, 2),
                         P.box_blur(np.roll(cover, 24, axis=0), 8, 2) * 0.8)
        fade = 1 - 0.55 * P.smoothstep(y, terrain_wt - 12, terrain_wt + 22)
        dark = 1 - (1 - 0.74 * P.clip01(contact)) * (1 - 0.58 * pen * fade)
        cv.darken(win, dark * away)
    for win, cover, col, _cast, _j in pieces:
        # Small shadow of this piece on the wood already painted below it.
        near = P.box_blur(np.roll(cover, 2, axis=0), 2, 2) * (1 - cover)
        cv.darken(win, near * 0.45 * (cv.alpha[win] > 0.5))
        cv.over(win, col, cover)


def _stroke(cv: P.Canvas, noise: P.Noise, pts: np.ndarray, w0: float, w1: float,
            water_top: float, tone: float = 1.0) -> None:
    """Paint one tapered root along ``pts`` (supersampled, cylinder-shaded)."""
    pad = max(w0, w1) + 6
    win = P.window(pts[:, 0].min() - pad, pts[:, 1].min() - pad,
                   pts[:, 0].max() + pad, pts[:, 1].max() + pad)
    ys, xs = win
    h, w = ys.stop - ys.start, xs.stop - xs.start
    if h <= 0 or w <= 0:
        return
    big = pygame.Surface((w * SS, h * SS))
    step = np.hypot(*np.diff(pts, axis=0).T)
    m = max(len(pts), int(step.sum() * 2))
    along = np.concatenate([[0], np.cumsum(step)])
    gt = np.linspace(0, along[-1], m)
    pts = np.stack([np.interp(gt, along, pts[:, 0]), np.interp(gt, along, pts[:, 1])], 1)
    widths = np.linspace(w0, w1, len(pts))
    for (px, py), wd in zip(pts, widths):
        pygame.draw.circle(big, (255, 255, 255),
                           ((px - xs.start) * SS, (py - ys.start) * SS), max(1.0, wd * SS / 2))
    small = pygame.transform.smoothscale(big, (w, h))
    mask = pygame.surfarray.array_red(small).T.astype(np.float32) / 255.0
    x, y = P.grid(win)
    height = P.box_blur(mask, max(1, int(max(w0, w1) / 2)), 2) * max(w0, w1) * 1.6
    lit = P.shade(height, ambient=0.46, diffuse=0.80)
    grain = noise.fbm(x * 0.6, y * 1.4, 5.0, 2, offset=1307)
    top = P.smoothstep(y, pts[0, 1] - 2, pts[0, 1] + 34)
    lit = lit * (0.84 + 0.32 * grain) * tone * (0.50 + 0.50 * top)
    col = P.mix(ROOT_SHADE, ROOT_LIT, P.clip01(lit * 0.95))
    under = P.smoothstep(y, water_top - 2, water_top + 14)
    col = P.mix(col, col * P.rgb(0.55, 0.64, 0.78), under * 0.75)
    sh = P.box_blur(np.roll(mask, 4, axis=0), 3, 2)
    cv.darken(win, sh * (1 - mask) * 0.42 * (1 - under))
    cv.over(win, col, P.clip01(mask * 1.15))


def _girth(pts: np.ndarray, radii: list[float], rng: np.random.Generator, scale: float,
           burls: int, tip: float) -> np.ndarray:
    """Half-width along ``pts``: capsule radii, burl bumps, tapered tips."""
    n = len(pts)
    t = np.linspace(0, 1, n)
    hw = np.interp(t, np.linspace(0, 1, len(radii)), radii) * scale
    for _ in range(burls):
        c = rng.uniform(0.1, 0.9)
        hw += rng.uniform(2.5, 5.5) * np.exp(-((t - c) / rng.uniform(0.015, 0.035)) ** 2)
    hw += np.interp(t, np.linspace(0, 1, 16), rng.uniform(-3.4, 3.4, 16))
    hw *= 1 - (1 - tip) * P.smoothstep(t, 0.88, 1.0)
    return np.maximum(hw, 2.2)


def _branch(start: np.ndarray, tip: np.ndarray, lean: float, rng: np.random.Generator) -> np.ndarray:
    d = tip - start
    c1 = start + np.array([d[0] * 0.25, -abs(d[1]) * 0.1 - 6], np.float32)
    c2 = start + np.array([d[0] * 0.6 + lean, d[1] * 0.6], np.float32)
    return _resample(_wobble(_bezier(start, c1, c2, tip, 40), rng, 1.6, 4), 1.2)


def _stub(cv: P.Canvas, noise: P.Noise, trunk: np.ndarray, hw: np.ndarray, frac: float,
          angle: float, length: float, width: float, rng: np.random.Generator, seed: int,
          wt: float, queue: list | None = None) -> None:
    """Short broken branch stub with a pale cut face."""
    i = int(len(trunk) * frac)
    base = trunk[i] + np.array([0, hw[i] * 0.2], np.float32)
    a = np.radians(angle)
    tip = base + np.array([np.cos(a), np.sin(a)], np.float32) * length
    mid = (base + tip) / 2 + np.array([rng.uniform(-1.5, 1.5), rng.uniform(-1.5, 1.5)], np.float32)
    pts = _resample(_bezier(base, base + (mid - base) * 0.7, mid, tip, 12), 1.0)
    hws = np.linspace(width, width * 0.7, len(pts))
    _wood(cv, noise, pts, hws, seed, cut_end=True, wt=wt, queue=queue, cast=False)


def _seat(cv: P.Canvas, noise: P.Noise, terrain: Terrain, trunk: np.ndarray, hw: np.ndarray,
          t2: np.ndarray | None, hw2: np.ndarray | None) -> None:
    """Bury the lower edge of the wood in rubble, only where rock lies behind it."""
    rng = np.random.default_rng(777)
    spots = [(trunk, hw, x) for x in (66, 82, 142, 158, 212, 658)]
    if t2 is not None:
        spots += [(t2, hw2, 1120)]
    for pool, hws, x in spots:
        i = int(np.argmin(np.abs(pool[:, 0] - x)))
        edge = float(pool[i, 1] + hws[i])
        for _ in range(3):
            rx = float(rng.uniform(5, 9))
            ry = rx * float(rng.uniform(0.55, 0.75))
            px = float(pool[i, 0]) + float(rng.uniform(-11, 11))
            py = edge + ry * float(rng.uniform(0.2, 0.7))
            if not terrain.visual_solid(px, py + ry + 3):
                continue
            tone = P.rgb(150, 136, 121) * float(rng.uniform(0.85, 1.05))
            P.clump(cv, noise, px, py, rx, ry, tone, rough=0.40, shadow=0.45, fuzz=0.14)


def paint_roots(cv: P.Canvas, noise: P.Noise, terrain: Terrain) -> None:
    """Paint the continuous driftwood from the capsule chain, then the roots."""
    rng = np.random.default_rng(4242)
    wt = float(terrain.water_top)
    chain = list(terrain.driftwood)
    main = chain[:5]
    forks = chain[5:7]
    second = chain[7:]

    # ---- main trunk: one smooth curve through the chain.
    verts = [main[0][0]] + [c[1] for c in main]
    radii = [main[0][2]] + [c[2] for c in main]
    trunk = _resample(_wobble(_catmull(verts, 24), rng, 2.4, 9), 1.5)
    hw = _girth(trunk, radii, rng, 1.16, 7, 0.86)
    hw = np.minimum(hw, np.interp(np.linspace(0, 1, len(trunk)), np.linspace(0, 1, len(radii)),
                                  radii) + 6.0)
    arc = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(trunk, axis=0).T))])
    knots = [(float(arc[-1] * f), float(rng.uniform(-0.45, 0.45) * hw[int(len(hw) * f)]),
              float(rng.uniform(5.0, 8.5))) for f in (0.09, 0.2, 0.31, 0.43, 0.55, 0.68, 0.79, 0.9)]

    queue: list = []
    _wood(cv, noise, trunk, hw, 3100, knots, cut_end=False, wt=wt, queue=queue)
    fork_geo = []
    for (a, b, r) in forks:
        j = int(np.argmin(np.hypot(trunk[:, 0] - a[0], trunk[:, 1] - a[1])))
        start = trunk[j] + np.array([0, -hw[j] * 0.15], np.float32)
        pts = _branch(start, np.array(b, np.float32), rng.uniform(-6, 6), rng)
        t = np.linspace(0, 1, len(pts))
        fhw = (r * 1.0 + 4.5 * (1 - P.smoothstep(t, 0.0, 0.35))) * (1 - 0.55 * t) + 1.0
        fork_geo.append((pts, fhw))
        _wood(cv, noise, pts, fhw, 5100 + j, [(18.0, 0.0, 3.0)], wt=wt, queue=queue, joint=True)
    for k, (pts, fhw) in enumerate(fork_geo):
        _stub(cv, noise, pts, fhw, 0.55, -40 - 70 * k if k else -125, 14, 3.4, rng, 5300 + k, wt, queue)
    for k, (frac, ang, ln, wd) in enumerate(((0.19, -100, 9, 5.0), (0.38, 70, 19, 6.0),
                                              (0.60, -75, 13, 4.6), (0.77, 62, 24, 5.4))):
        _stub(cv, noise, trunk, hw, frac, ang, ln, wd, rng, 5400 + k, wt, queue)

    # ---- second trunk leaning on the right peak.
    t2 = hw2 = None
    if second:
        verts2 = [second[0][0]] + [c[1] for c in second]
        radii2 = [second[0][2]] + [c[2] for c in second]
        t2 = _resample(_wobble(_catmull(verts2, 24), rng, 1.8, 6), 1.5)
        hw2 = _girth(t2, radii2, rng, 1.12, 2, 0.35)
        arc2 = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(t2, axis=0).T))])
        k2 = [(float(arc2[-1] * 0.35), 0.0, 4.5), (float(arc2[-1] * 0.7), float(hw2[0] * -0.2), 3.5)]
        _wood(cv, noise, t2, hw2, 3200, k2, cut_end=True, wt=wt, queue=queue)
        _stub(cv, noise, t2, hw2, 0.45, 80, 12, 4.0, rng, 5500, wt, queue)
    _flush(queue, cv, wt)
    _seat(cv, noise, terrain, trunk, hw, t2, hw2)

    # ---- prop roots in clusters, ending no lower than MAX_ROOT_Y.
    def at(x: float, pool: np.ndarray, hws: np.ndarray) -> np.ndarray:
        i = int(np.argmin(np.abs(pool[:, 0] - x)))
        return pool[i] + np.array([0, hws[i] * 0.55], np.float32)

    t2p = t2 if second else trunk
    hw2p = hw2 if second else hw
    # (pool, x, dx, end y, base width, tip width, fork?)
    plan = [
        ("m", 214, 22, 205, 9.0, 3.4, False), ("m", 246, -10, 218, 6.5, 3.0, True),
        ("m", 286, 30, 196, 4.0, 2.6, False),
        ("m", 352, 40, 214, 8.0, 3.2, True), ("m", 388, -38, 208, 5.5, 3.0, False),
        ("m", 436, 18, 222, 10.0, 3.6, False), ("m", 462, -24, 200, 3.6, 2.4, False),
        ("m", 570, 14, 210, 7.5, 3.2, True), ("m", 608, -30, 222, 9.0, 3.4, False),
        ("m", 640, 20, 200, 4.4, 2.6, False),
        ("s", 1030, -18, 214, 6.0, 3.0, True), ("s", 1074, 26, 204, 8.0, 3.2, False),
    ]
    for kind, x, dx, ey, w0, w1, fork in plan:
        pool, hws = (trunk, hw) if kind == "m" else (t2p, hw2p)
        s0 = at(x + rng.uniform(-6, 6), pool, hws)
        end = np.array([s0[0] + dx + rng.uniform(-5, 5), min(ey + rng.uniform(-4, 4), MAX_ROOT_Y)], np.float32)
        span = end[1] - s0[1]
        bend = dx * rng.uniform(0.3, 0.9) + rng.uniform(-8, 8)
        pts = _bezier(s0, s0 + np.array([bend, span * 0.12]),
                      end + np.array([-dx * 0.35 + rng.uniform(-6, 6), -span * 0.45]), end, 40)
        pts = _wobble(pts, rng, 2.2, 5)
        _stroke(cv, noise, pts, w0, w1, wt, float(rng.uniform(0.92, 1.12)))
        if fork:
            j = int(len(pts) * rng.uniform(0.45, 0.6))
            side = 1 if dx < 0 else -1
            e2 = np.array([pts[j][0] + side * rng.uniform(12, 26),
                           min(pts[j][1] + rng.uniform(26, 38), MAX_ROOT_Y)], np.float32)
            p2 = _bezier(pts[j], pts[j] + np.array([side * 8, 8]), e2 + np.array([-side * 4, -14]), e2, 24)
            _stroke(cv, noise, _wobble(p2, rng, 1.4, 4), w1 + 1.6, 2.2, wt, 1.05)

    # ---- thin aerial roots.
    for x in (96, 150, 322, 408, 520, 596, 654, 986, 1044):
        pool, hws = (trunk, hw) if x < 700 else (t2p, hw2p)
        s0 = at(x + rng.uniform(-8, 8), pool, hws)
        length = rng.uniform(16, 44)
        sway = rng.uniform(-5, 5)
        end = np.array([s0[0] + sway, min(s0[1] + length, wt + 6)], np.float32)
        pts = _bezier(s0, s0 + np.array([sway * 0.2, length * 0.3]),
                      s0 + np.array([sway * 0.9, length * 0.65]), end, 18)
        _stroke(cv, noise, pts, 2.6, 1.3, wt, 1.1)
