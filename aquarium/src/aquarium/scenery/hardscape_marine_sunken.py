"""Sunken driftwood: forked limbs under water, painted as one lit relief."""

from __future__ import annotations

import numpy as np

from aquarium.core.terrain import Terrain

from . import hardscape_marine_relief as R
from . import hardscape_paint as P
from .hardscape_marine_roots import _catmull, _resample, _wobble

F = np.float32
BARK, WORN, HEART = (R.lin(c) for c in ((118, 88, 68), (166, 138, 112), (58, 42, 38)))
CRUST, MAUVE, TURF = (R.lin(c) for c in ((178, 104, 126), (128, 90, 126), (92, 98, 48)))


class _Tree:
    """Limbs that share one height field: height, distance along, across and girth."""

    def __init__(self, win: P.Window, noise: P.Noise) -> None:
        self.pt = R.Patch(win)
        shape = self.pt.shape
        self.noise = noise
        self.z = np.full(shape, -30, F)
        self.s, self.d = np.zeros(shape, F), np.zeros(shape, F)
        self.cover = np.zeros(shape, F)

    def limb(self, pts: np.ndarray, hw: np.ndarray, start: float, lift: float = 0.0) -> None:
        pt, pad = self.pt, float(hw.max()) + 7
        w = pt.sub(pts[:, 0].min() - pad, pts[:, 1].min() - pad, pts[:, 0].max() + pad, pts[:, 1].max() + pad)
        x, y = np.broadcast_arrays(pt.x[:, w[1]], pt.y[w[0]])
        best, near = np.full(x.shape, 1e9, F), np.zeros(x.shape, np.int32)
        for k in range(len(pts)):      # nearest point of the centre line, by small windows
            q = pt.sub(pts[k, 0] - pad, pts[k, 1] - pad, pts[k, 0] + pad, pts[k, 1] + pad)
            q = tuple(slice(max(a.start - b.start, 0), max(a.stop - b.start, 0)) for a, b in zip(q, w))
            d2 = (x[q] - pts[k, 0]) ** 2 + (y[q] - pts[k, 1]) ** 2
            closer = d2 < best[q]
            best[q] = np.where(closer, d2, best[q])
            near[q] = np.where(closer, k, near[q])
        along = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]).astype(F)
        tan = np.gradient(pts, axis=0)
        tan /= np.maximum(np.hypot(tan[:, 0], tan[:, 1]), 1e-4)[:, None]
        s = along[near] + start + (x - pts[near, 0]) * tan[near, 0] + (y - pts[near, 1]) * tan[near, 1]
        d = (x - pts[near, 0]) * -tan[near, 1] + (y - pts[near, 1]) * tan[near, 0]
        girth = hw[near] * (1 + 0.42 * (self.noise.fbm(s, np.sign(d) * 40, 19, 2, offset=start) - 0.5))
        girth += (self.noise.fbm(x, y, 5, 2, offset=31) - 0.5) * 1.4
        dist = np.sqrt(best)
        rise = girth * girth - dist * dist
        z = np.where(rise > 0, np.sqrt(np.maximum(rise, 0)) + lift, -30)
        front = z > self.z[w]
        self.s[w] = np.where(front, s, self.s[w])
        self.d[w] = np.where(front, d, self.d[w])
        k = 2.5
        h = P.clip01(0.5 + 0.5 * (z - self.z[w]) / k)
        self.z[w] = self.z[w] + (z - self.z[w]) * h + k * h * (1 - h)
        self.cover[w] = np.maximum(self.cover[w], P.clip01((girth - dist) * R.SS + 0.5))

    def paint(self, cv: P.Canvas, water: float) -> None:
        pt, noise, s, d = self.pt, self.noise, self.s, self.d
        twist = d + s * 0.10
        grain = noise.fbm(s, twist * 4.2, 30, 3, offset=401)
        crack = np.exp(-(np.abs(noise.fbm(s * 0.5, twist * 2.6, 26, 3, offset=409) - 0.5) / 0.035) ** 2)
        z = self.z + (grain - 0.5) * 4.5 + np.sin(twist * 1.1 + grain * 9) * 0.35 - crack * 1.8
        crust = P.smoothstep(pt.fbm(noise, 19, 4, 431, 0.65), 0.52, 0.62)
        tuft = P.smoothstep(pt.fbm(noise, 24, 3, 443), 0.52, 0.66)
        wet = P.smoothstep(pt.y, water + 8, water + 40)
        z = z + crust * wet * 1.1 + tuft * wet * (pt.fbm(noise, 2.4, 2, 449) - 0.3) * 1.8
        lamp, sky, upward = R.light(np.where(self.cover > 0, z, -8), 30)

        def lay(a: np.ndarray, b: np.ndarray, t: np.ndarray) -> np.ndarray:
            return a + (b - a) * t[..., None]

        col = lay(np.broadcast_to(BARK, pt.shape + (3,)), WORN, P.smoothstep(grain, 0.48, 0.72) * 0.75)
        col = lay(col, HEART, P.clip01(crack * 0.8 + P.smoothstep(grain, 0.46, 0.26) * 0.5))
        col = col * (1 - wet[..., None] * np.array([0.42, 0.32, 0.20], F))
        hue = pt.fbm(noise, 50, 2, 461)
        col = lay(col, lay(np.broadcast_to(CRUST, col.shape), MAUVE, P.smoothstep(hue, 0.4, 0.6)) * 0.85,
                  crust * wet * 0.68)
        speck = 0.55 + 0.9 * pt.fbm(noise, 2.6, 2, 467)
        col = lay(col, TURF * speck[..., None], tuft * wet * (1 - crust) * P.clip01(0.5 + upward) * 0.85)
        pt.over(cv, R.develop(col, lamp, sky), self.cover)


def _shadow(cv: P.Canvas, win: P.Window, cover: np.ndarray, floor: np.ndarray, x: np.ndarray,
            y: np.ndarray) -> None:
    """Soft shadow on the rock behind, and a flattened one on the sand below."""
    back = P.box_blur(np.roll(cover, (17, 6), (0, 1)), 4, 2) * 0.62
    back = np.maximum(back, P.box_blur(np.roll(cover, (30, 10), (0, 1)), 8, 2) * 0.42)
    cv.darken(win, P.clip01(back) * (y < floor - 2))


def paint_sunken(cv: P.Canvas, noise: P.Noise, terrain: Terrain) -> None:
    """Paint every submerged branch chain, forks welded to the limb they leave."""
    rng = np.random.default_rng(6161)
    groups: list[list] = []
    for chain in terrain.sunken_wood:
        host = next((g for g in groups if any(p[:2] == chain[0][:2] for c in g for p in c)), None)
        if host is None:
            groups.append([chain])
        else:
            host.append(chain)
    for n, group in enumerate(groups):
        pts = np.array([p for c in group for p in c], F)
        win = P.window(pts[:, 0].min() - 50, pts[:, 1].min() - 24, pts[:, 0].max() + 50, pts[:, 1].max() + 60)
        tree = _Tree(win, noise)
        for k, chain in enumerate(group):
            line = _resample(_wobble(_catmull([p[:2] for p in chain], 24), rng, 3.2, 7), 1.0)
            t = np.linspace(0, 1, len(line))
            hw = np.interp(t, np.linspace(0, 1, len(chain)), [p[2] for p in chain]).astype(F)
            hw *= 1 - 0.55 * P.smoothstep(t, 0.90, 1.0)
            if k:
                hw *= 1 + 0.45 * np.exp(-t / 0.06)      # flared collar where a fork leaves
            for _ in range(3):                          # burls
                c = rng.uniform(0.12, 0.85)
                hw = hw + rng.uniform(0.12, 0.28) * hw * np.exp(-((t - c) / 0.03) ** 2)
            start = 900.0 * n + 260.0 * k
            tree.limb(line, hw.astype(F), start)
            for _ in range(5 if k == 0 else 2):          # broken twigs
                i = int(len(line) * rng.uniform(0.16, 0.94))
                run = line[min(i + 6, len(line) - 1)] - line[max(i - 6, 0)]
                a = np.arctan2(run[1], run[0]) + rng.choice((-1, 1)) * rng.uniform(0.6, 1.2)
                size = rng.uniform(12, 34)
                end = line[i] + np.array([np.cos(a), np.sin(a)]) * size
                bow = (line[i] + end) / 2 + rng.uniform(-4, 4, 2)
                twig = _resample(_catmull([tuple(line[i]), tuple(bow), tuple(end)], 12), 0.8)
                w0 = min(hw[i] * 0.42, 3.6)
                tree.limb(twig, np.linspace(w0 + 0.6, max(0.9, w0 * 0.35), len(twig)).astype(F),
                          start + rng.uniform(300, 600), 1.0)
        x, y = P.grid(win)
        floor = np.array([terrain.substrate_y(float(v)) for v in x[0]], F)[None, :]
        _shadow(cv, win, R.down(tree.cover, R.SS), floor, x, y)
        tree.paint(cv, float(terrain.water_top))
