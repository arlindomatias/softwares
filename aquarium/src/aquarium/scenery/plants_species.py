"""Painters for each plant species, drawn on a :class:`plants_draw.Canvas`.

Owner: plants agent. All coordinates are screen pixels; angles are radians in
screen space (-pi/2 points up).
"""
from __future__ import annotations

import math
import random

import numpy as np
import pygame

from .plants_draw import (RGB, Canvas, fan, jitter, lance, leaf, mix, ovate, ribbon, rounded,
                          shade, spine, strap)

UP = -math.pi / 2
BLADE_SS = 3  # supersampling of the ribbon canvases (smoother edges than the usual 2x)


# ------------------------------------------------------------------ underwater
def rotala(cv: Canvas, rng: random.Random, x: float, y: float, height: float, lean: float,
           tint: tuple[RGB, float]) -> None:
    """Rotala rotundifolia stem: small paired leaves, pink-red crown."""
    water, haze = tint
    pts = spine(x, y, UP + lean, height, -lean * 1.6 + rng.uniform(-0.15, 0.15), 40)
    cv.stroke([p[:2] for p in pts], (*mix((112, 92, 62), water, haze), 255), 2.4, 1.2)
    # Irregular node spacing, leaves shrinking toward the tip, per-stem crown tone.
    tone = rng.random()
    crown = mix((206, 94, 98), (230, 150, 90), tone)
    ts: list[float] = []
    t = 0.2
    while t < 1.0:
        ts.append(t)
        t += (8.5 / height) * rng.uniform(0.78, 1.25)
    for k, t in enumerate(ts):
        px, py, a = pts[min(40, int(t * 40))]
        col = mix((74, 120, 58), (134, 150, 62), (t - 0.35) * 2.2)
        col = mix(col, (196, 96, 86), (t - 0.66) * 3.4)
        col = mix(col, crown, (t - 0.84) * 6.0)
        col = mix(col, water, haze + 0.16 * (1.0 - t))
        size = (15.0 - 3.0 * t) * (1.0 - 0.45 * max(0.0, (t - 0.7) / 0.3)) * rng.uniform(0.82, 1.18)
        sides = (-1, 1) if t < 0.96 else (-0.35, 0.35)
        for side in sides:
            if t < 0.9 and rng.random() < 0.12:
                continue  # a missing or lost leaf
            sz = size * rng.uniform(0.85, 1.12)
            leaf(cv, px, py, a + side * rng.uniform(0.7, 1.35), sz, sz * 0.46,
                 jitter(col, rng, 0.14), profile=ovate, curve=-side * 0.35, alpha=240, n=7,
                 midrib=mix(col, (220, 210, 160), 0.3), base_dark=0.8)


def limnophila(cv: Canvas, rng: random.Random, x: float, y: float, height: float, lean: float,
               tint: tuple[RGB, float]) -> None:
    """Limnophila sessiliflora: whorls of finely divided, feathery leaves."""
    water, haze = tint
    pts = spine(x, y, UP + lean, height, -lean * 1.5 + rng.uniform(-0.15, 0.15), 40)
    cv.stroke([p[:2] for p in pts], (*mix((86, 112, 56), water, haze), 255), 2.6, 1.6)
    nodes = int(height / 9.5)
    for k in range(2, nodes + 1):
        t = k / nodes
        px, py, a = pts[min(40, int(t * 40))]
        col = mix((66, 116, 56), (152, 190, 90), t * 1.25 - 0.2)
        col = mix(col, water, haze + 0.14 * (1.0 - t))
        reach = (21.0 if t < 0.9 else 21.0 - 90 * (t - 0.9)) * rng.uniform(0.8, 1.15)
        for j in range(8):
            side = -1 if j % 2 else 1
            ang = a + side * (0.35 + (j // 2) * 0.4 + rng.uniform(-0.15, 0.15))
            ln = reach * (0.65 + 0.12 * (j // 2))
            rib = spine(px, py, ang, ln, -side * 0.55, 4)
            c = jitter(col, rng, 0.14)
            cv.line([p[:2] for p in rib], (*c, 225), 0.9)
            for q in (1, 2, 3):
                qx, qy, qa = rib[q]
                for s2 in (-0.75, 0.75):
                    cv.line([(qx, qy), (qx + math.cos(qa + s2) * ln * 0.28,
                                        qy + math.sin(qa + s2) * ln * 0.28)], (*shade(c, 1.1), 190), 0.6)


def vallisneria(cv: Canvas, rng: random.Random, x: float, y: float, surface_y: float,
                width: float, col: RGB, lie: float, fan_out: float = 0.0) -> None:
    """One ribbon from the sand up; ``lie`` px of it rest along the surface (current goes left).

    With ``lie`` = 0 the ribbon is a young leaf ending somewhere in mid water.
    """
    top = surface_y + rng.uniform(5, 26)
    if lie <= 0:
        top = y - (y - top) * rng.uniform(0.3, 0.93)
    bend = rng.uniform(-24, 20)
    freq = rng.uniform(1.6, 4.6)
    wig = rng.uniform(0, 6.28)
    turn = rng.uniform(40.0, 95.0)  # how gently the ribbon bends under the surface
    ribbon_blade(cv, x, y, y - top, lie, top, width, col, fan_out, bend, freq, wig, turn)


def ribbon_blade(cv: Canvas, x: float, y: float, rise: float, lie: float, top: float, width: float,
                 col: RGB, fan_out: float, bend: float, freq: float, wig: float, turn: float) -> None:
    """Geometry and shading of one vallisneria ribbon: tapered, bowed at mid height, lighter upward."""
    total = rise + lie
    n = 64
    # A bend at mid height of its own size and side for every blade (derived, no extra random draws).
    bow = (11.0 + 15.0 * ((wig * 1.7) % 1.0)) * (1.0 if math.sin(wig * 3.1) > 0 else -1.0)
    bow *= min(1.0, rise / 260.0)
    mid: list[tuple[float, float]] = []
    for i in range(n + 1):
        s = total * i / n
        if s < rise - turn or lie <= 0:
            u = min(1.0, s / max(1.0, rise))
            mid.append((x + fan_out * u ** 1.3 + bend * math.sin(u * freq) * u + bow * math.sin(math.pi * u)
                        + 1.5 * math.sin(u * 9 + wig) * u - 34 * u ** 3, y - s))
        else:
            px, py = mid[-1]
            k = min(1.0, (s - (rise - turn)) / (turn * 1.7))
            a = UP - k * math.pi / 2  # -90 deg (up) -> -180 deg (left)
            step = total / n
            ny = py + math.sin(a) * step
            if k >= 1.0:
                ny = py + (top - py) * 0.12 + 1.1 * math.sin(s * 0.06 + wig)
            mid.append((px + math.cos(a) * step, ny))
    left, right = [], []
    for i, (px, py) in enumerate(mid):
        t = i / n
        qx, qy = mid[min(n, i + 1)]
        rx, ry = mid[max(0, i - 1)]
        d = math.hypot(qx - rx, qy - ry) or 1.0
        nx, ny = -(qy - ry) / d, (qx - rx) / d
        half = width * 0.56 * ribbon(t) * (0.86 + 0.14 * math.cos(t * 9 + wig))
        left.append((px + nx * half, py + ny * half))
        right.append((px - nx * half, py - ny * half))
    base = mix(shade(col, 0.6), (30, 78, 38), 0.4)
    tip = mix(col, (168, 212, 104), 0.62)
    for i in range(n):
        t = i / n
        c = mix(base, tip, t ** 0.9)
        g = 0.95 + 0.07 * math.cos(t * 9 + wig + 1.2)
        cv.poly([mid[i], left[i], left[i + 1], mid[i + 1]], (*shade(c, g * 1.08), 222))
        cv.poly([mid[i], right[i], right[i + 1], mid[i + 1]], (*shade(c, g * 0.9), 222))
    cv.line(mid[:int(n * 0.72)], (*mix(mix(base, tip, 0.7), (196, 224, 150), 0.4), 200), 0.7)


def crypt(cv: Canvas, rng: random.Random, x: float, y: float, size: float,
          tint: tuple[RGB, float]) -> None:
    """Cryptocoryne wendtii rosette: wavy bronze-olive lanceolate leaves."""
    water, haze = tint
    count = rng.randint(10, 13)
    order = sorted((rng.uniform(-1.45, 1.45) for _ in range(count)), key=abs, reverse=True)
    for i, off in enumerate(order):
        ang = UP + off
        stalk = size * rng.uniform(0.12, 0.34)
        sx, sy = x + math.cos(ang) * stalk, y + math.sin(ang) * stalk * 1.15
        col = mix((88, 114, 54), (118, 92, 52), rng.random() ** 1.5)
        col = mix(shade(col, 0.75 + 0.4 * i / count), water, haze)
        cv.stroke([(x, y), (sx, sy)], (*shade(col, 0.8), 255), 2.0, 1.4)
        leaf(cv, sx, sy, ang + off * 0.1, size * rng.uniform(0.55, 0.85), size * rng.uniform(0.17, 0.24),
             col, droop=0.25 * abs(off), wave=0.14, waves=rng.uniform(3, 4.5), alpha=245,
             midrib=mix(col, (196, 150, 110), 0.45), veins=4, vein_col=shade(col, 0.72), n=18)


def java_fern(cv: Canvas, rng: random.Random, x: float, y: float, size: float,
              tint: tuple[RGB, float]) -> None:
    """Microsorum pteropus: long narrow dark leaves from a rhizome."""
    water, haze = tint
    count = rng.randint(13, 17)
    for i in range(count):
        ang = UP + rng.uniform(-1.3, 1.5)
        col = mix((48, 96, 48), (84, 128, 54), rng.random())
        col = mix(shade(col, 0.72 + 0.45 * i / count), water, haze)
        leaf(cv, x + rng.uniform(-13, 13), y + rng.uniform(-3, 4), ang,
             size * rng.uniform(0.35, 1.05), size * rng.uniform(0.09, 0.14), col,
             curve=rng.uniform(-0.6, 0.6), droop=rng.uniform(0.1, 0.9), wave=0.11,
             alpha=248, midrib=mix(col, (140, 160, 80), 0.55), veins=5, vein_col=shade(col, 0.7), n=18)


def anubias(cv: Canvas, rng: random.Random, x: float, y: float, size: float) -> None:
    """Anubias nana: a few broad, dark, glossy leaves on short petioles."""
    count = rng.randint(6, 8)
    offs = sorted((rng.uniform(-1.35, 1.35) for _ in range(count)), key=abs, reverse=True)
    for i, off in enumerate(offs):
        ang = UP + off
        stalk = size * rng.uniform(0.25, 0.7)
        sx, sy = x + math.cos(ang) * stalk, y + math.sin(ang) * stalk
        col = shade(mix((42, 90, 48), (68, 116, 52), rng.random()), 0.8 + 0.35 * i / count)
        cv.stroke([(x, y), (sx, sy)], (*shade(col, 0.9), 255), 2.0, 1.6)
        ln = size * rng.uniform(0.62, 0.9)
        leaf(cv, sx, sy, ang + off * 0.3, ln, ln * rng.uniform(0.56, 0.66), col, profile=ovate,
             droop=0.2, gloss=0.3, midrib=mix(col, (150, 170, 90), 0.5), veins=4,
             vein_col=shade(col, 1.18))
    cv.stroke([(x - size * 0.35, y + 1), (x + size * 0.35, y + 2)], (70, 88, 46, 255), 4.0, 3.0)


def moss(cv: Canvas, rng: random.Random, x: float, y: float, rx: float, ry: float, col: RGB,
         density: float = 1.0, fuzz: float = 3.2) -> None:
    """Cushion / Christmas moss: a mound of tiny fronds, lit from above."""
    count = int(rx * ry * 0.55 * density)
    pts = []
    for _ in range(count):
        a, r = rng.uniform(0, 6.283), math.sqrt(rng.random())
        pts.append((x + math.cos(a) * r * rx, y + math.sin(a) * r * ry * (0.6 if math.sin(a) > 0 else 1.0)))
    pts.sort(key=lambda p: -p[1])
    pts.reverse()
    for px, py in pts:
        h = (y - py) / max(1.0, ry)  # -0.6 bottom .. 1 top
        c = jitter(shade(col, 0.82 + 0.34 * h), rng, 0.16)
        a = math.atan2((py - y) / max(1.0, ry), (px - x) / max(1.0, rx)) * 0.6 + UP * 0.4 + rng.uniform(-0.8, 0.8)
        ln = rng.uniform(0.5, 1.0) * fuzz
        ex, ey = px + math.cos(a) * ln, py + math.sin(a) * ln
        cv.line([(px, py), (ex, ey)], (*c, 245), 0.9)
        cv.dot(ex, ey, rng.uniform(0.5, 1.0), (*shade(c, 1.18), 235))
        cv.dot(px, py, 1.1, (*shade(c, 0.85), 250))


def slope_tuft(cv: Canvas, rng: random.Random, x: float, y: float, col: RGB) -> None:
    """Small shrub on the rock slope: open fern fronds and narrow pointed leaves at varied angles."""
    for _ in range(rng.randint(3, 4)):
        ang = UP + rng.uniform(-1.5, 1.5)
        c = jitter(col, rng, 0.16)
        if rng.random() < 0.5:  # frond: few narrow leaflets, gaps between them
            rib = spine(x, y, ang, rng.uniform(17, 24), 0.0, 10, rng.uniform(0.3, 1.1))
            cv.stroke([p[:2] for p in rib], (*shade(c, 0.8), 245), 1.0, 0.5)
            for i in range(2, 11, 2):
                px, py, a = rib[i]
                size = 9.0 - 0.45 * i
                for side in ((-1, 1) if i < 10 else (0,)):
                    leaf(cv, px, py, a + side * 0.95, size, size * 0.27, shade(c, 0.9 + 0.025 * i), n=6)
        else:
            ln = rng.uniform(13, 22)
            leaf(cv, x + rng.uniform(-4, 3), y + rng.uniform(-4, 4), ang, ln, ln * rng.uniform(0.17, 0.27), c,
                 curve=rng.uniform(-0.8, 0.8), droop=0.3, alpha=245, midrib=shade(c, 1.3), n=10)


def carpet_tuft(cv: Canvas, rng: random.Random, x: float, y: float, height: float, dim: float) -> None:
    """Dwarf hairgrass tuft: thin curved blades."""
    for _ in range(rng.randint(9, 14)):
        off = rng.uniform(-0.75, 0.75)
        col = shade(jitter(mix((78, 128, 54), (138, 176, 70), rng.random()), rng, 0.1), dim)
        pts = spine(x + rng.uniform(-6, 6), y + rng.uniform(-2, 2), UP + off * 0.5,
                    height * rng.uniform(0.55, 1.0), off * 1.3, 5)
        cv.stroke([p[:2] for p in pts], (*col, 245), 1.3, 0.6)


def monte_carlo(cv: Canvas, rng: random.Random, x: float, y: float, rx: float, height: float,
                dim: float) -> None:
    """Monte Carlo cushion: many tiny round leaves."""
    count = int(rx * height * 0.22)
    pts = []
    for _ in range(count):
        u = rng.uniform(-1, 1)
        top = height * math.sqrt(max(0.0, 1 - u * u))
        pts.append((x + u * rx, y - rng.random() * top))
    pts.sort(key=lambda p: -p[1])
    for px, py in pts:
        h = (y - py) / max(1.0, height)
        col = shade(jitter(mix((60, 108, 46), (132, 172, 66), h), rng, 0.13), dim)
        leaf(cv, px, py, rng.uniform(-3.14, 0.3), rng.uniform(3.6, 5.6), rng.uniform(2.8, 3.8), col,
             profile=rounded, base_dark=0.8, n=5)


def bucephalandra(cv: Canvas, rng: random.Random, x: float, y: float, size: float) -> None:
    """Bucephalandra: dense tuft of small wavy, dark leaves with pale speckles."""
    count = rng.randint(10, 14)
    for i in range(count):
        ang = UP + rng.uniform(-1.6, 1.6)
        col = mix((44, 86, 56), (86, 116, 54), rng.random())
        col = shade(mix(col, (110, 74, 62), rng.random() ** 3), 0.8 + 0.4 * i / count)
        sx = x + math.cos(ang) * size * 0.25 + rng.uniform(-6, 6)
        sy = y + math.sin(ang) * size * 0.25
        cv.stroke([(x, y), (sx, sy)], (*shade(col, 0.8), 255), 1.4, 1.0)
        ln = size * rng.uniform(0.5, 0.85)
        leaf(cv, sx, sy, ang, ln, ln * rng.uniform(0.34, 0.44), col, profile=ovate, droop=0.35,
             wave=0.12, gloss=0.28, midrib=mix(col, (150, 170, 100), 0.5), n=12)
        for _ in range(4):
            u = rng.uniform(0.3, 0.8)
            cv.dot(sx + math.cos(ang) * ln * u + rng.uniform(-2, 2),
                   sy + math.sin(ang) * ln * u + rng.uniform(-2, 2), 0.5, (150, 180, 150, 255))


def _paired_stem(cv: Canvas, rng: random.Random, x: float, y: float, height: float, lean: float,
                 low: RGB, high: RGB, stem: RGB, size: float, slim: float, gap: float) -> None:
    """Upright stem with opposite leaf pairs, colour changing toward the crown."""
    pts = spine(x, y, UP + lean, height, -lean * 1.2 + rng.uniform(-0.2, 0.2), 30)
    cv.stroke([p[:2] for p in pts], (*stem, 255), 2.4, 1.3)
    nodes = max(3, int(height / gap))
    for k in range(1, nodes + 1):
        t = k / nodes
        px, py, a = pts[min(30, int(t * 30))]
        col = jitter(mix(low, high, t * t), rng, 0.1)
        ln = size * (1.0 - 0.3 * t) * rng.uniform(0.85, 1.15)
        for side in ((-1, 1) if k < nodes else (-0.4, 0.4)):
            leaf(cv, px, py, a + side * rng.uniform(0.75, 1.2), ln, ln * slim, col, droop=0.2,
                 curve=-side * 0.2, midrib=mix(col, (200, 200, 130), 0.35), gloss=0.15, n=9)


def ludwigia(cv: Canvas, rng: random.Random, x: float, y: float, height: float, lean: float) -> None:
    """Red Ludwigia / Alternanthera."""
    _paired_stem(cv, rng, x, y, height, lean, (156, 108, 58), (232, 72, 88), (150, 70, 56), 28.0, 0.36, 14.0)


def hygrophila(cv: Canvas, rng: random.Random, x: float, y: float, height: float, lean: float) -> None:
    """Hygrophila: bright green stem with large pointed leaf pairs."""
    _paired_stem(cv, rng, x, y, height, lean, (76, 128, 52), (158, 196, 74), (112, 136, 60), 40.0, 0.36, 24.0)


# --------------------------------------------------------------------- floating
def frogbit_leaves(cv: Canvas, rng: random.Random, x: float, y: float, radius: float) -> None:
    """Amazon frogbit pads seen almost edge-on at the water line ``y``."""
    count = int(radius / 3.5)
    pads = sorted((rng.uniform(-radius, radius), rng.uniform(-4, 1.5)) for _ in range(count))
    rng.shuffle(pads)
    pads.sort(key=lambda p: p[1])
    for dx, dy in pads:
        w = rng.uniform(13, 21)
        h = w * rng.uniform(0.28, 0.45)
        cx, cy = x + dx, y + dy
        tilt = rng.uniform(-0.2, 0.2)
        col = jitter((98, 140, 58), rng, 0.12)
        outline = []
        for i in range(18):
            a = i / 18 * 6.283
            ex, ey = math.cos(a) * w * 0.5, math.sin(a) * h * 0.5
            outline.append((cx + ex, cy + ey + ex * tilt))
        cv.poly(outline, (*mix(col, (188, 214, 128), 0.45), 250))
        cv.poly([(cx + (px - cx) * 0.84, cy + 0.1 + (py - cy) * 0.74) for px, py in outline], (*col, 255))
        cv.poly([(cx + (px - cx) * 0.55, cy - 0.6 + (py - cy) * 0.45) for px, py in outline],
                (*shade(col, 1.14), 255))
        cv.line([(cx - w * 0.35, cy - w * 0.35 * tilt), (cx + w * 0.3, cy + w * 0.3 * tilt)],
                (*shade(col, 0.85), 255), 0.6)


def salvinia_leaves(cv: Canvas, rng: random.Random, x: float, y: float, radius: float) -> None:
    """Salvinia mat: small overlapping oval leaves, ragged outline, lighter rim."""
    leaves = []
    for _ in range(int(radius / 2.0) + 4):
        dx = rng.uniform(-radius, radius)
        crowd = 1.0 - abs(dx) / (radius + 1.0)  # the middle of a mat piles up higher
        leaves.append((dx, rng.uniform(-3.0 - 6.0 * crowd, 0.0)))
    leaves.sort(key=lambda p: p[1])
    for dx, dy in leaves:
        w = rng.uniform(8.5, 14.0)
        h = w * rng.uniform(0.46, 0.62)
        col = jitter(mix((66, 112, 46), (128, 170, 74), rng.random()), rng, 0.08)
        _pad(cv, x + dx, y + dy, w, h, rng.uniform(-0.45, 0.45), col)
        for _ in range(2):  # water-repellent hairs
            cv.dot(x + dx + rng.uniform(-w, w) * 0.25, y + dy + rng.uniform(-h, h) * 0.2, 0.4,
                   (*shade(col, 1.35), 255))


def _pad(cv: Canvas, cx: float, cy: float, w: float, h: float, tilt: float, col: RGB) -> None:
    """One floating leaf: thin light rim, shaded body, midrib."""
    ct, st = math.cos(tilt), math.sin(tilt)

    def ring(k: float, lift: float) -> list[tuple[float, float]]:
        out = []
        for i in range(20):
            a = i / 20 * 6.283
            ex, ey = math.cos(a) * w * 0.5 * k, math.sin(a) * h * 0.5 * k
            out.append((cx + ex * ct - ey * st, cy - lift + ex * st + ey * ct))
        return out

    cv.poly(ring(1.0, 0.0), (*mix(col, (188, 214, 128), 0.5), 250))
    cv.poly(ring(0.8, -0.2), (*col, 255))
    cv.poly(ring(0.5, 0.6), (*shade(col, 1.12), 255))
    cv.line([(cx - w * 0.34 * ct, cy - w * 0.34 * st), (cx + w * 0.3 * ct, cy + w * 0.3 * st)],
            (*shade(col, 0.76), 255), 0.5)


def soften_under(cv: Canvas, y: float) -> None:
    """Fade what hangs below the water line ``y``: no hard lower edge on the floating mats."""
    pa = pygame.surfarray.pixels_alpha(cv.surf)
    ys = np.arange(pa.shape[1], dtype=np.float32) / cv.ss + cv.y0
    pa[:] = (pa * np.clip(1.0 - (ys - y) / 6.0, 0.25, 1.0)[None, :]).astype(np.uint8)
    del pa


def roots(cv: Canvas, rng: random.Random, x: float, y: float, spread: float) -> None:
    """Fine dangling roots of floating plants: 10 to 45 px, curved, translucent."""
    for _ in range(int(spread / 2.6)):
        sx = x + rng.uniform(-spread, spread)
        ln = rng.uniform(10.0, 45.0)
        bow = rng.uniform(-10.0, 8.0)
        col = jitter((168, 164, 122), rng, 0.15)
        alpha = rng.randint(120, 170)
        pts = [(sx + bow * (i / 8) ** 1.6 + rng.uniform(-0.6, 0.6), y + 1 + ln * i / 8) for i in range(9)]
        cv.stroke(pts, (*col, alpha), 1.1, 0.5)
        for px, py in pts[1:-1]:
            if rng.random() < 0.4:
                side = rng.choice((-1, 1))
                cv.line([(px, py), (px + side * rng.uniform(2, 4), py + rng.uniform(1, 4))], (*col, 90), 0.5)


# --------------------------------------------------------------------- emersed
def fern_frond(cv: Canvas, rng: random.Random, x: float, y: float, ang: float, length: float,
               col: RGB, droop: float = 1.3, pinna: float = 13.0) -> list[tuple[float, float]]:
    """Arching pinnate frond (Boston fern / small Asplenium). Returns leaflet points."""
    n = 22
    rib = spine(x, y, ang, length, 0.0, n, droop)
    tips = []
    for i in range(2, n + 1):
        t = i / n
        px, py, a = rib[i]
        size = pinna * (0.45 + 0.75 * math.sin(math.pi * min(0.93, t * 0.9 + 0.07)))
        c = jitter(mix(shade(col, 0.82), shade(col, 1.14), t), rng, 0.08)
        for side in (-1, 1):
            if i == n and side > 0:
                continue
            tip = leaf(cv, px, py, a + side * (1.15 - 0.45 * t), size, size * 0.34, c, curve=side * 0.3,
                       droop=0.12, midrib=shade(c, 1.22), base_dark=0.82, n=6)
            tips.append(((px + tip[0]) / 2, (py + tip[1]) / 2))
    cv.stroke([p[:2] for p in rib], (*mix(col, (96, 80, 40), 0.45), 255), 1.8, 0.8)
    return tips


def maidenhair(cv: Canvas, rng: random.Random, x: float, y: float, radius: float,
               col: RGB, stems: int = 14) -> list[tuple[float, float]]:
    """Adiantum: black wiry stalks carrying clouds of small fan-shaped leaflets."""
    tips = []
    for k in range(stems):
        ang = UP + (k / (stems - 1) - 0.5) * 3.3 + rng.uniform(-0.2, 0.2)
        ln = radius * rng.uniform(0.55, 1.05)
        rib = spine(x, y, ang, ln, 0.0, 14, rng.uniform(0.5, 1.1))
        cv.stroke([p[:2] for p in rib], (48, 32, 24, 255), 1.3, 0.7)
        for i in range(4, 15):
            px, py, a = rib[i]
            for side in (-1, 1):
                off = rng.uniform(3, 9)
                pa = a + side * rng.uniform(0.9, 1.7)
                sx, sy = px + math.cos(pa) * off, py + math.sin(pa) * off
                cv.line([(px, py), (sx, sy)], (58, 42, 28, 255), 0.5)
                c = jitter(shade(col, 0.72 + 0.5 * k / stems), rng, 0.13)
                size = rng.uniform(5.5, 9.0)
                leaf(cv, sx, sy, pa + rng.uniform(-0.5, 0.5), size, size * 1.05, c, profile=fan,
                     alpha=242, base_dark=0.75, n=5)
                tips.append((sx, sy))
    return tips


def bromeliad(cv: Canvas, rng: random.Random, x: float, y: float, radius: float,
              outer: RGB, heart: RGB) -> list[tuple[float, float]]:
    """Neoregelia-like rosette: glossy strap leaves, coloured heart."""
    tips = []
    rings = ((13, 1.0, 1.95, 0.0), (10, 0.76, 1.5, 0.45), (7, 0.5, 1.0, 0.95))
    for count, scale, spread, warm in rings:
        order = sorted(range(count), key=lambda i: -abs(i - (count - 1) / 2))
        for i in order:
            off = (i / (count - 1) - 0.5) * 2 * spread + rng.uniform(-0.12, 0.12)
            ln = radius * scale * rng.uniform(0.85, 1.1)
            col = jitter(mix(outer, heart, warm + rng.uniform(-0.1, 0.1)), rng, 0.09)
            tip = leaf(cv, x + off * 2.5, y, UP + off, ln, radius * 0.2, col, profile=strap,
                       droop=0.55 * min(1.0, abs(off)) * scale, midrib=shade(col, 0.82), gloss=0.28,
                       base_dark=0.6, tip_col=mix(col, heart, 0.45), n=14)
            tips.append(((x + tip[0]) / 2, (y + tip[1]) / 2))
    cv.dot(x, y - radius * 0.12, radius * 0.08, (*shade(heart, 0.55), 255))
    return tips


def fittonia(cv: Canvas, rng: random.Random, x: float, y: float, radius: float,
             vein: RGB) -> list[tuple[float, float]]:
    """Nerve plant: low mound of green leaves netted with white or pink veins."""
    tips = []
    count = int(radius * 0.75)
    for i in range(count):
        ang = UP + rng.uniform(-1.8, 1.8)
        r = rng.uniform(0.0, 0.7) * radius * (1.0 - 0.5 * i / count)
        sx, sy = x + math.cos(ang) * r * 1.35, y + math.sin(ang) * r * 0.75
        col = shade(jitter((60, 104, 56), rng, 0.1), 0.75 + 0.4 * i / count)
        ln = rng.uniform(13, 18)
        leaf(cv, sx, sy, ang + rng.uniform(-0.3, 0.3), ln, ln * 0.7, col, profile=ovate, droop=0.25,
             midrib=vein, veins=5, vein_col=mix(vein, col, 0.18), n=10)
        tips.append((sx + math.cos(ang) * ln * 0.5, sy + math.sin(ang) * ln * 0.5))
    return tips


def pilea(cv: Canvas, rng: random.Random, x: float, y: float, radius: float) -> list[tuple[float, float]]:
    """Pilea: round coin leaves on thin petioles."""
    tips = []
    count = int(radius * 0.55)
    for i in range(count):
        ang = UP + rng.uniform(-1.6, 1.6)
        r = radius * rng.uniform(0.3, 1.0)
        ex, ey = x + math.cos(ang) * r, y + math.sin(ang) * r
        cv.line([(x, y), ((x + ex) / 2, (y + ey) / 2 - 3), (ex, ey)], (108, 116, 62, 255), 0.9)
        col = shade(jitter((86, 134, 68), rng, 0.11), 0.75 + 0.45 * i / count)
        d = rng.uniform(9, 15)
        leaf(cv, ex - d * 0.5, ey + rng.uniform(-2, 2), rng.uniform(-0.35, 0.35), d, d * 0.74, col,
             profile=rounded, gloss=0.22, base_dark=0.88, n=10)
        cv.dot(ex - d * 0.08, ey, 0.9, (*shade(col, 1.45), 255))
        tips.append((ex, ey))
    return tips


def heart_leaf(cv: Canvas, rng: random.Random, x: float, y: float, ang: float, size: float,
               col: RGB, marbled: bool = True) -> tuple[float, float]:
    """Pothos leaf: heart shaped, pointed, lightly marbled."""
    bx, by = x + math.cos(ang) * size * 0.28, y + math.sin(ang) * size * 0.28
    cv.line([(x, y), (bx, by)], (*shade(col, 0.95), 255), 1.0)
    for side in (-1, 1):  # basal lobes
        leaf(cv, bx, by, ang + side * 1.9, size * 0.34, size * 0.4, shade(col, 0.92), profile=rounded, n=6)
    tip = leaf(cv, bx - math.cos(ang) * 1.5, by - math.sin(ang) * 1.5, ang, size, size * 0.74, col,
               profile=ovate, curve=rng.uniform(-0.35, 0.35), gloss=0.2, midrib=mix(col, (186, 196, 110), 0.55),
               veins=3, vein_col=shade(col, 1.18), base_dark=0.85)
    if marbled:
        for _ in range(int(size * 0.35)):
            u, v = rng.uniform(0.15, 0.7), rng.uniform(-0.2, 0.2)
            px = bx + math.cos(ang) * size * u - math.sin(ang) * size * v
            py = by + math.sin(ang) * size * u + math.cos(ang) * size * v
            cv.dot(px, py, rng.uniform(0.6, 1.5), (*mix(col, (196, 196, 108), rng.uniform(0.35, 0.7)), 255))
    return tip


def marcgravia(cv: Canvas, rng: random.Random, path: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Climbing shingle vine: small round leaves pressed flat against the rock."""
    tips = []
    side = 1
    cv.line(path, (84, 66, 40, 255), 1.0)
    for (x0, y0), (x1, y1) in zip(path, path[1:]):
        d = math.hypot(x1 - x0, y1 - y0)
        a = math.atan2(y1 - y0, x1 - x0)
        for i in range(max(1, int(d / 9))):
            t = i * 9 / d
            px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
            side = -side
            col = jitter((88, 124, 62) if rng.random() < 0.8 else (132, 100, 66), rng, 0.13)
            size = rng.uniform(8, 13)
            la = a + side * rng.uniform(1.1, 1.7)
            leaf(cv, px, py, la, size, size * 0.82, col, profile=rounded, gloss=0.18,
                 midrib=shade(col, 1.2), n=8)
            tips.append((px + math.cos(la) * size * 0.5, py + math.sin(la) * size * 0.5))
    return tips
