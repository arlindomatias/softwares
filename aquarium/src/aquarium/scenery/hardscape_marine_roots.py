"""Gnarled marine driftwood trunk, forks, stubs, prop roots and aerial roots."""

from __future__ import annotations

import numpy as np

from aquarium.core.terrain import Terrain

from . import hardscape_marine_relief as R
from . import hardscape_paint as P
from .hardscape_marine_wood import Tree, bezier, catmull, resample, wobble

F = np.float32
MAX_ROOT_Y = 224.0
# x on the trunk, reach sideways, end y, width at the trunk, width at the tip, forked
MAIN_ROOTS = [
    (214, 22, 205, 9.0, 3.4, False), (246, -10, 218, 6.5, 3.0, True), (286, 30, 196, 4.0, 2.6, False),
    (352, 40, 214, 8.0, 3.2, True), (388, -38, 208, 5.5, 3.0, False), (436, 18, 222, 10.0, 3.6, False),
    (462, -24, 200, 3.6, 2.4, False), (570, 14, 210, 7.5, 3.2, True), (608, -30, 222, 9.0, 3.4, False),
    (640, 20, 200, 4.4, 2.6, False),
]
RIGHT_ROOTS = [(1030, -18, 214, 6.0, 3.0, True), (1074, 26, 204, 8.0, 3.2, False)]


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
    return resample(wobble(bezier(start, c1, c2, tip, 40), rng, 1.6, 4), 1.2)


def _stub(tree: Tree, line: np.ndarray, hw: np.ndarray, frac: float, angle: float, length: float,
          width: float, rng: np.random.Generator, start: float) -> None:
    """Short broken branch with a pale weathered face."""
    i = int(len(line) * frac)
    a = np.radians(angle)
    way = np.array([np.cos(a), np.sin(a)], F)
    base = line[i] + np.array([0, hw[i] * 0.2], F)
    tip = base + way * (length + hw[i] * 0.55)
    mid = (base + tip) / 2 + rng.uniform(-1.5, 1.5, 2).astype(F)
    pts = resample(bezier(base, base + (mid - base) * 0.7, mid, tip, 12), 1.0)
    flare = width * (1 + 0.5 * np.linspace(1, 0, len(pts)) ** 2)
    tree.limb(pts, flare.astype(F), start, float(hw[i]) * 0.45)
    tree.cuts.append((float(tip[0]), float(tip[1]), width * 0.92, float(a)))


def _roots(tree: Tree, line: np.ndarray, hw: np.ndarray, plan: list, thin: tuple, water: float,
           rng: np.random.Generator, start: float) -> None:
    """Prop roots that leave the lower side of the trunk, then thin aerial ones."""
    def at(x: float) -> np.ndarray:
        i = int(np.argmin(np.abs(line[:, 0] - x)))
        return line[i] + np.array([0, hw[i] * 0.55], F)

    def grow(pts: np.ndarray, w0: float, w1: float, k: int) -> None:
        pts = resample(pts, 0.8)
        t = np.linspace(0, 1, len(pts))
        half = (w0 + (w1 - w0) * t) / 2 * (1 + 0.55 * np.exp(-t / 0.10))
        tree.limb(pts, half.astype(F), start + 70 * k, -2.0)

    for k, (x, dx, ey, w0, w1, fork) in enumerate(plan):
        s0 = at(x + rng.uniform(-6, 6))
        end = np.array([s0[0] + dx + rng.uniform(-5, 5), min(ey + rng.uniform(-4, 4), MAX_ROOT_Y)], F)
        span = end[1] - s0[1]
        bend = dx * rng.uniform(0.3, 0.9) + rng.uniform(-8, 8)
        pts = bezier(s0, s0 + np.array([bend, span * 0.12]),
                     end + np.array([-dx * 0.35 + rng.uniform(-6, 6), -span * 0.45]), end, 40)
        pts = wobble(pts, rng, 2.2, 5)
        grow(pts, w0, w1, k)
        if fork:
            j = int(len(pts) * rng.uniform(0.45, 0.6))
            side = 1 if dx < 0 else -1
            e2 = np.array([pts[j][0] + side * rng.uniform(12, 26), min(pts[j][1] + rng.uniform(26, 38), MAX_ROOT_Y)], F)
            p2 = bezier(pts[j], pts[j] + np.array([side * 8, 8]), e2 + np.array([-side * 4, -14]), e2, 24)
            grow(wobble(p2, rng, 1.4, 4), w1 + 1.6, 2.2, k + 20)
    for k, x in enumerate(thin):
        s0 = at(x + rng.uniform(-8, 8))
        length, sway = rng.uniform(16, 44), rng.uniform(-5, 5)
        end = np.array([s0[0] + sway, min(s0[1] + length, water + 6)], F)
        grow(bezier(s0, s0 + np.array([sway * 0.2, length * 0.3]), s0 + np.array([sway * 0.9, length * 0.65]), end, 18),
             2.6, 1.3, k + 40)


def _shadow(cv: P.Canvas, win: P.Window, cover: np.ndarray) -> None:
    """Contact line under the wood and the softer shadow it throws on the rock behind."""
    contact = P.clip01(P.box_blur(np.roll(cover, (4, 1), (0, 1)), 3, 2) * 1.5) * 0.74
    near = P.box_blur(np.roll(cover, (13, 4), (0, 1)), 6, 2) * 0.60
    far = P.box_blur(np.roll(cover, (26, 9), (0, 1)), 9, 2) * 0.44
    cv.darken(win, np.maximum(contact, np.maximum(near, far)))


def paint_roots(cv: P.Canvas, noise: P.Noise, terrain: Terrain) -> None:
    """Paint both pieces of driftwood along the capsule chain, each welded to its own roots."""
    rng = np.random.default_rng(4242)
    water = float(terrain.water_top)
    chain = list(terrain.driftwood)
    main, forks, second = chain[:5], chain[5:7], chain[7:]

    def along(part: list, amp: float, knots: int, scale: float, burls: int, tip: float) -> tuple[np.ndarray, np.ndarray]:
        radii = [part[0][2]] + [c[2] for c in part]
        line = resample(wobble(catmull([part[0][0]] + [c[1] for c in part], 24), rng, amp, knots), 1.5)
        hw = _girth(line, radii, rng, scale, burls, tip)
        limit = np.interp(np.linspace(0, 1, len(line)), np.linspace(0, 1, len(radii)), radii) + 6.0
        return line, np.minimum(hw, limit).astype(F)

    def window(line: np.ndarray) -> P.Window:
        return P.window(line[:, 0].min() - 60, line[:, 1].min() - 60, line[:, 0].max() + 60, MAX_ROOT_Y + 34)

    def eyes(tree: Tree, line: np.ndarray, hw: np.ndarray, spots: tuple) -> None:
        for f in spots:
            i = int(len(line) * f)
            tree.knots.append((float(line[i, 0]), float(line[i, 1] + rng.uniform(-0.2, 0.45) * hw[i]),
                               float(rng.uniform(0.20, 0.32) * hw[i])))

    def finish(tree: Tree) -> None:
        _shadow(cv, tree.pt.win, R.down(tree.cover, R.SS))
        tree.paint(cv, water)

    trunk, hw = along(main, 2.4, 9, 1.16, 7, 0.86)
    tree = Tree(window(trunk), noise)
    tree.limb(trunk, hw, 3100.0)
    for k, (a, b, r) in enumerate(forks):
        j = int(np.argmin(np.hypot(trunk[:, 0] - a[0], trunk[:, 1] - a[1])))
        pts = _branch(trunk[j] + np.array([0, -hw[j] * 0.15], F), np.array(b, F), rng.uniform(-6, 6), rng)
        t = np.linspace(0, 1, len(pts))
        half = (r + 4.5 * (1 - P.smoothstep(t, 0.0, 0.35))) * (1 - 0.55 * t) + 1.0
        tree.limb(pts, half.astype(F), 5100.0 + 300 * k, 2.0)
        _stub(tree, pts, half, 0.55, -110 if k else -125, 10, 3.4, rng, 5900.0 + 60 * k)
    for k, (frac, angle, length, width) in enumerate(((0.19, -100, 5, 5.0), (0.38, 70, 10, 6.0),
                                                      (0.60, -75, 7, 4.6), (0.77, 62, 14, 5.4))):
        _stub(tree, trunk, hw, frac, angle, length, width, rng, 6100.0 + 60 * k)
    eyes(tree, trunk, hw, (0.12, 0.30, 0.52, 0.70, 0.88))
    _roots(tree, trunk, hw, MAIN_ROOTS, (96, 150, 322, 408, 520, 596, 654), water, rng, 7000.0)
    finish(tree)

    if second:
        line, half = along(second, 1.8, 6, 1.12, 2, 0.35)
        tree = Tree(window(line), noise)
        tree.limb(line, half, 3500.0)
        _stub(tree, line, half, 0.45, 80, 8, 4.0, rng, 6500.0)
        eyes(tree, line, half, (0.35, 0.72))
        _roots(tree, line, half, RIGHT_ROOTS, (986, 1044), water, rng, 9000.0)
        finish(tree)
