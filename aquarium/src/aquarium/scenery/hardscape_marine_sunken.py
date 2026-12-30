"""Sunken driftwood: forked limbs under water, painted as one lit relief."""

from __future__ import annotations

import numpy as np

from aquarium.core.terrain import Terrain

from . import hardscape_marine_relief as R
from . import hardscape_paint as P
from .hardscape_marine_wood import Tree, catmull, resample, wobble

F = np.float32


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
        tree = Tree(win, noise)
        for k, chain in enumerate(group):
            line = resample(wobble(catmull([p[:2] for p in chain], 24), rng, 3.2, 7), 1.0)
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
                twig = resample(catmull([tuple(line[i]), tuple(bow), tuple(end)], 12), 0.8)
                w0 = min(hw[i] * 0.42, 3.6)
                tree.limb(twig, np.linspace(w0 + 0.6, max(0.9, w0 * 0.35), len(twig)).astype(F),
                          start + rng.uniform(300, 600), 1.0)
        x, y = P.grid(win)
        floor = np.array([terrain.substrate_y(float(v)) for v in x[0]], F)[None, :]
        _shadow(cv, win, R.down(tree.cover, R.SS), floor, x, y)
        tree.paint(cv, float(terrain.water_top))
