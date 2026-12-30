"""Painters for the emersed marine planting: saplings, bromeliads, ferns, moss and strands.

Everything is painted in screen coordinates on supersampled canvases (see plants_draw.Canvas).
"""
from __future__ import annotations

import math
import random

import numpy as np
import pygame

from .plants_draw import Canvas, leaf, mix, shade, spine, strap, lance, rounded

SS = 3
RGB = tuple[int, int, int]

BROMELIADS = {
    "magenta": ((112, 46, 94), (178, 86, 142), None),
    "orange": ((164, 56, 40), (228, 124, 72), None),
    "green": ((62, 108, 62), (122, 168, 88), (184, 70, 74)),
    "lavender": ((146, 100, 146), (214, 168, 202), None),
}


def _gloss(t: float) -> float:
    """Oval leaf, widest near 40 %."""
    return math.sin(math.pi * min(1.0, t ** 0.75)) ** 0.7


def ell(cv: Canvas, x: float, y: float, rx: float, ry: float, col) -> None:
    """Filled ellipse in screen coordinates."""
    s = cv.ss
    cx, cy = cv.p(x, y)
    pygame.draw.ellipse(cv.surf, col, (cx - rx * s, cy - ry * s, rx * 2 * s, ry * 2 * s))


def occlude(cv: Canvas, x: float, y: float, rx: float, ry: float, k: float = 0.3) -> None:
    """Soft darkening of what is already painted around (x, y): plants behind get shaded."""
    ss = cv.ss
    m = 4 * ss
    patch = pygame.Surface((int(rx * 2 * ss) + 2 * m, int(ry * 2 * ss) + 2 * m))
    patch.fill((255, 255, 255))
    g = int(255 * (1 - k))
    pygame.draw.ellipse(patch, (g, g, g), (m, m, int(rx * 2 * ss), int(ry * 2 * ss)))
    patch = pygame.transform.gaussian_blur(patch, 3 * ss)
    cx, cy = cv.p(x, y)
    cv.surf.blit(patch, (cx - rx * ss - m, cy - ry * ss - m), special_flags=pygame.BLEND_RGB_MULT)


def canvas(x0: float, y0: float, w: float, h: float, ground: RGB = (70, 104, 60)) -> Canvas:
    return Canvas(x0, y0, w, h, ground, ss=SS)


def bake(cv: Canvas, seed: int, *, dark: float = 1.0, haze=None,
         top: float = 1.06, bottom: float = 0.95) -> pygame.Surface:
    """Downscale a canvas into a surface with the same size (origin cv.x0, cv.y0)."""
    out, _, _ = cv.bake(np.random.default_rng(seed), grain=0.07, top=top, bottom=bottom,
                        haze=haze, dark=dark)
    return out


def trim(surf: pygame.Surface, x0: int, y0: int) -> tuple[pygame.Surface, int, int]:
    """Crop to the painted pixels."""
    r = surf.get_bounding_rect(1)
    if r.w == 0:
        return pygame.Surface((1, 1), pygame.SRCALPHA), x0, y0
    return surf.subsurface(r).copy(), x0 + r.x, y0 + r.y


# ------------------------------------------------------------------ mangrove
def _sapling_stem(cv: Canvas, rng: random.Random, x: float, y: float, ang: float,
                  length: float, count: int, scale: float, curve: float,
                  first: float = 0.36) -> None:
    n = 12
    pts = spine(x, y, ang, length, curve, n)
    xy = [(p[0], p[1]) for p in pts]
    cv.stroke(xy, (88, 82, 54), 2.4 * scale, 0.9)
    cv.stroke([(px + 0.5, py) for px, py in xy], (120, 118, 74), 1.0 * scale, 0.5)
    pairs = max(2, count // 2)
    nodes = []
    for k in range(pairs):
        f = first + (1.0 - first) * k / max(1, pairs - 1) * 0.94
        nodes.append(min(n, max(1, int(round(f * n)))))
    for k, idx in enumerate(nodes):
        px, py, a = pts[idx]
        f = idx / n
        up = min(1.0, max(0.0, (f - first) / (1.0 - first)))
        size = (20 + 18 * up ** 0.8) * scale * rng.uniform(0.92, 1.08)
        near = k % 2 == 0
        for s in (-1, 1):
            sz = size * (1.0 if near else 0.82) * rng.uniform(0.92, 1.06)
            wd = sz * rng.uniform(0.40, 0.5) * (1.0 if near else 0.78)
            spread = (1.25 - 0.55 * up) * rng.uniform(0.88, 1.1) + (0.0 if near else 0.12)
            ang_l = a + s * spread
            col = mix((66, 106, 58), (126, 168, 86), min(1.0, up * 0.9 + rng.uniform(-0.1, 0.1)))
            col = shade((col[0] + rng.randint(-5, 5), col[1] + rng.randint(-6, 6), col[2] + rng.randint(-4, 4)),
                        1.0 if near else 0.82)
            lx, ly = px + math.cos(ang_l) * 2.5, py + math.sin(ang_l) * 2.5
            cv.stroke([(px, py), (lx, ly)], (96, 104, 62), 1.0, 0.8)
            leaf(cv, lx, ly, ang_l, sz, wd, col, profile=_gloss, curve=-s * rng.uniform(0.05, 0.3),
                 droop=0.35 * (1.0 - up), midrib=shade(col, 1.16), gloss=0.32,
                 tip_col=(196, 220, 124), base_dark=0.74, n=10)
    px, py, a = pts[n]
    for s, sc in ((-1, 0.42), (1, 0.36)):
        col = (150, 192, 100)
        leaf(cv, px, py, a + s * rng.uniform(0.25, 0.45), 15 * scale * (sc / 0.4), 7 * scale, col,
             profile=_gloss, midrib=shade(col, 1.12), gloss=0.2, tip_col=(206, 228, 134), n=8)


def mangrove(cv: Canvas, rng: random.Random, x: float, y: float, h: float, style: int) -> None:
    """One slender sapling: 1-2 thin stems, 8-16 glossy leaves in opposite pairs."""
    counts = [12, 16, 14, 9, 11, 10]
    leans = [0.14, -0.12, -0.03, 0.2, -0.22, 0.06]
    scale = 0.86 + 0.14 * min(1.0, max(0.0, (h - 80) / 40.0))
    scale *= [1.0, 1.04, 0.96, 0.92, 1.0, 1.06][style % 6]
    lean = leans[style % 6]
    length = h * 0.7
    _sapling_stem(cv, rng, x, y, -math.pi / 2 + lean, length, counts[style % 6], scale,
                  rng.uniform(-0.3, 0.3) + lean * 0.5)
    if style % 3 == 1:  # second, shorter stem leaning the other way
        _sapling_stem(cv, rng, x + 1, y - 1, -math.pi / 2 - lean * 1.8 - 0.1, length * 0.62,
                      max(4, counts[style % 6] // 2 - 1), scale * 0.9, -lean, first=0.42)


# ----------------------------------------------------------------- bromeliad
def bromeliad(cv: Canvas, rng: random.Random, x: float, y: float, w: float, pal: str) -> None:
    """Arching strap-leaf rosette seated at (x, y)."""
    base, tip, heart = BROMELIADS[pal]
    cy = y - w * 0.12
    ell(cv, x, y - 1, w * 0.1, w * 0.06, (58, 46, 40, 255))
    rings = ((9, 1.12, 0.72, 0.9, 0.55), (8, 0.72, 0.62, 0.6, 0.3), (6, 0.34, 0.5, 0.3, 0.05))
    for r, (n, spread, ln, curl, droop) in enumerate(rings):
        if r == 2:  # dark heart between the outer and the upright leaves
            ell(cv, x, cy - w * 0.02, w * 0.11, w * 0.08, (*shade(base, 0.42), 255))
        for k in range(n):
            u = (k + rng.uniform(-0.3, 0.3)) / (n - 1) * 2 - 1
            ang = -math.pi / 2 + u * spread
            length = w * ln * rng.uniform(0.88, 1.1)
            c0, c1 = base, tip
            if heart and r == 2:
                c0, c1 = shade(heart, 0.8), mix(heart, (232, 150, 120), 0.4)
            elif heart and r == 1:
                c0, c1 = mix(base, heart, 0.3), mix(tip, heart, 0.4)
            col = mix(c0, c1, 0.25 + 0.2 * r) if not (heart and r == 2) else c0
            col = shade((col[0] + rng.randint(-5, 5), col[1] + rng.randint(-5, 5), col[2] + rng.randint(-5, 5)),
                        (0.74, 0.88, 1.0)[r])
            leaf(cv, x + u * 2, cy, ang, length, w * (0.125 - 0.02 * r), col, profile=strap,
                 curve=u * curl * 0.9, droop=droop, tip_col=c1, base_dark=0.66,
                 midrib=shade(col, 1.12), n=9)


# --------------------------------------------------------------------- fern
def _frond(cv: Canvas, rng: random.Random, x: float, y: float, ang: float, length: float,
           curve: float, droop: float, col: RGB, tipc: RGB, pin: float, airy: bool) -> None:
    n = 22 if airy else 14
    pts = spine(x, y, ang, length, curve, n, droop)
    cv.stroke([(p[0], p[1]) for p in pts], shade(col, 0.78), 1.0, 0.45)
    for i in range(2, n + 1):
        t = i / n
        px, py, a = pts[i]
        size = pin * (1.0 - t) ** 0.6 * min(1.0, 0.45 + t * 2.5)
        c = mix(col, tipc, t)
        for s in (-1, 1):
            if airy:
                la = a + s * rng.uniform(0.8, 1.05)
                ex, ey = px + math.cos(la) * size, py + math.sin(la) * size * 0.9
                cv.line([(px, py), (ex, ey)], shade(c, 0.9), 0.8)
                for da in (-0.6, 0.0, 0.6):
                    na = la + da + s * 0.2
                    ln = size * rng.uniform(0.35, 0.55)
                    cv.line([(ex, ey), (ex + math.cos(na) * ln, ey + math.sin(na) * ln)],
                            shade(c, 1.06 + 0.08 * da), 0.75)
            else:
                la = a + s * rng.uniform(0.95, 1.2)
                leaf(cv, px, py, la, size, size * 0.3, shade(c, rng.uniform(0.92, 1.06)),
                     profile=lance, curve=-s * 0.25, droop=0.2, base_dark=0.8, n=4)


def fern(cv: Canvas, rng: random.Random, x: float, y: float, w: float, kind: str,
         cap: float = 1e9) -> None:
    """Arching fern. kind: airy (lime asparagus), lush, dark."""
    if kind == "airy":
        n, spread, lf, col, tipc, pin = 13, 1.2, 1.05, (126, 176, 70), (180, 218, 104), w * 0.19
    elif kind == "lush":
        n, spread, lf, col, tipc, pin = 9, 1.15, 0.78, (56, 112, 58), (106, 156, 80), w * 0.2
    else:
        n, spread, lf, col, tipc, pin = 8, 1.2, 0.75, (38, 82, 50), (74, 120, 70), w * 0.19
    items = []
    for k in range(n):
        u = (k + rng.uniform(-0.3, 0.3)) / max(1, n - 1) * 2 - 1
        items.append((abs(u), u))
    for _, u in sorted(items, reverse=True):
        ang = -math.pi / 2 + u * spread * rng.uniform(0.85, 1.05)
        length = min(w * lf * (1.0 - 0.28 * abs(u)) * rng.uniform(0.85, 1.1), cap)
        curve = u * rng.uniform(0.7, 1.3) + rng.uniform(-0.2, 0.2)
        c = col if kind != "airy" else (col[0] + rng.randint(-8, 8), col[1] + rng.randint(-8, 8), col[2])
        c = shade(c, 1.0 - 0.28 * abs(u))
        _frond(cv, rng, x, y, ang, length, curve, (0.3 if kind == "airy" else 0.5) + 0.3 * abs(u), c, tipc, pin, kind == "airy")


# ---------------------------------------------------------------- tillandsia
def tillandsia(cv: Canvas, rng: random.Random, x: float, y: float, w: float) -> None:
    """Silvery lavender ball of thin curved leaves."""
    cy = y - w * 0.4
    n = 52
    for k in range(n):
        ang = rng.uniform(-math.pi * 1.05, math.pi * 0.05) if k % 7 else rng.uniform(-0.1, math.pi * 0.7)
        ln = w * rng.uniform(0.32, 0.58) * (0.8 if k < 14 else 1.0)
        t = rng.random()
        col = mix((120, 112, 152), (206, 200, 226), 0.35 + 0.4 * t)
        leaf(cv, x + rng.uniform(-1, 1), cy + rng.uniform(-1, 1), ang, ln, rng.uniform(1.4, 2.2), col,
             profile=lance, curve=rng.choice((-1, 1)) * rng.uniform(0.5, 1.1), tip_col=(226, 222, 240),
             base_dark=0.7, n=6)


# --------------------------------------------------------------------- moss
def _blob(cv: Canvas, rng: random.Random, cx: float, cy: float, rx: float, ry: float, col) -> None:
    """Lumpy polygon blob."""
    k = 9
    off = rng.uniform(0, 6.28)
    cv.poly([(cx + math.cos(off + i * 6.283 / k) * rx * rng.uniform(0.72, 1.2),
              cy + math.sin(off + i * 6.283 / k) * ry * rng.uniform(0.7, 1.15)) for i in range(k)], col)


def moss(cv: Canvas, rng: random.Random, x: float, w: float, top, grow: float = 1.0) -> None:
    """Uneven cushions draped over the wood top; ``top(x)`` gives the wood top y."""
    x0 = x - w / 2
    n = max(6, int(w / 3.2))
    blobs = []
    for _ in range(n):
        bx = x0 + rng.uniform(0, w)
        blobs.append((bx, 0.5 + 0.5 * math.sin(math.pi * (bx - x0) / w)))
    for bx, env in sorted(blobs, key=lambda b: b[1]):
        by = top(bx) + 1
        rx = rng.uniform(4, 8) * grow * (0.6 + 0.6 * env)
        ry = rng.uniform(3, 6) * grow * (0.6 + 0.7 * env)
        base = mix((66, 80, 34), (100, 114, 44), rng.random())
        _blob(cv, rng, bx, by + 2.5, rx * 1.02, ry, (*shade(base, 0.5), 255))
        _blob(cv, rng, bx, by - 0.5, rx * 0.95, ry * 0.8, (*shade(base, 0.9), 255))
        hi = mix((112, 130, 48), (158, 172, 62), rng.random())
        _blob(cv, rng, bx - 0.8, by - ry * 0.4, rx * 0.6, ry * 0.45, (*hi, 255))
        for _ in range(int(3 * grow) + 2):
            lx, ly = bx + rng.uniform(-rx, rx) * 0.9, by - ry * rng.uniform(0.0, 1.0)
            c = mix((104, 124, 46), (170, 188, 74), rng.random())
            leaf(cv, lx, ly, -math.pi / 2 + rng.uniform(-1.4, 1.4), rng.uniform(3, 5), 1.5, c,
                 profile=lance, base_dark=0.9, n=3)
        if rng.random() < 0.25:
            sx, sy = bx + rng.uniform(-rx, rx) * 0.7, by + ry * 0.7
            pts = spine(sx, sy, math.pi / 2 + rng.uniform(-0.5, 0.5), rng.uniform(7, 17),
                        rng.uniform(-0.5, 0.5), 5, 0.5)
            cv.line([(p[0], p[1]) for p in pts], (104, 122, 48), 0.6)
            leaf(cv, pts[-1][0], pts[-1][1], pts[-1][2], 3.5, 1.6, (150, 172, 64), profile=lance, n=3)


# ------------------------------------------------------------ small fillers
def creeper(cv: Canvas, rng: random.Random, x: float, top, length: float, direction: int,
            hang: float = 0.0) -> None:
    """Thin vine creeping over the wood top with small round leaves."""
    pts = [(x, top(x) + 2)]
    cx = x
    for i in range(int(length / 4)):
        cx += direction * 4
        pts.append((cx, top(cx) + 1.5 + math.sin(i * 0.7) * 0.8 + i * hang))
    if len(pts) < 3:
        return
    cv.stroke(pts, (78, 104, 52), 0.9, 0.7)
    for i, (px, py) in enumerate(pts[1:], 1):
        if i % 2:
            continue
        s = 1 if (i // 2) % 2 else -1
        col = mix((70, 124, 70), (136, 184, 96), rng.random())
        leaf(cv, px, py, -math.pi / 2 + s * rng.uniform(0.5, 1.3), rng.uniform(6, 9), rng.uniform(5, 7), col,
             profile=rounded, midrib=shade(col, 1.15), tip_col=(170, 206, 120), n=6)


def strands(cv: Canvas, rng: random.Random, x: float, y: float, w: float, maxlen: float,
            count: int) -> None:
    """Thin hanging strands with tiny leaves, starting at (x, y) and spread over ``w``."""
    for _ in range(count):
        sx = x + rng.uniform(-w / 2, w / 2)
        ln = maxlen * rng.uniform(0.5, 1.0)
        pts = spine(sx, y, math.pi / 2 + rng.uniform(-0.25, 0.25), ln, rng.uniform(-0.6, 0.6), 10, 0.3)
        xy = [(p[0], p[1]) for p in pts]
        cv.stroke(xy, (96, 124, 62), 0.9, 0.5)
        for i in range(3, 11, 3):
            px, py, a = pts[i]
            for s in (-1, 1):
                col = mix((86, 134, 70), (140, 184, 96), rng.random())
                leaf(cv, px, py, a + s * rng.uniform(0.8, 1.2), rng.uniform(3.5, 5.5), 2.4, col,
                     profile=rounded, tip_col=(170, 204, 120), base_dark=0.85, n=4)
        ex, ey, ea = pts[-1]
        leaf(cv, ex, ey, ea, 5, 3, (150, 192, 104), profile=rounded, n=4)
