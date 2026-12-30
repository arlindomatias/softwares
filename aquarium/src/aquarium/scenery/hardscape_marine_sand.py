"""Pale aragonite sand, banked against the rock feet with soft contact shadows."""

from __future__ import annotations

import numpy as np

from aquarium.core import config as C
from aquarium.core.terrain import Terrain

from . import hardscape_paint as P

W, H = C.WIDTH, C.HEIGHT
F = np.float32
SHADE = P.rgb(0.42, 0.40, 0.46)


def _level(terrain: Terrain, x: np.ndarray) -> np.ndarray:
    return np.array([terrain.substrate_y(float(v)) for v in x.ravel()], F)[None, :]


def _colour(noise: P.Noise, x: np.ndarray, y: np.ndarray, depth: np.ndarray) -> np.ndarray:
    grain = noise.rng.random(depth.shape, dtype=F)
    broad = noise.fbm(x, y * 2, 55, 3, offset=47)
    ripple = np.sin(depth * 0.48 + x * 0.025 + broad * 5) * np.exp(-np.maximum(depth, 0) / 24)
    front = P.smoothstep(y, H - 25, H - 2)
    lit = 0.93 + 0.10 * broad + 0.027 * ripple - front * 0.27
    col = P.rgb(205, 199, 179) * lit[:, :, None]
    col += (grain - 0.5)[:, :, None] * P.rgb(32, 30, 28)
    col += (noise.at(x / 5, y / 0.8) - 0.5)[:, :, None] * front[:, :, None] * 12
    return col


def _contact(cv: P.Canvas, win: P.Window, crest: np.ndarray, y: np.ndarray, reach: float) -> None:
    """Darken the rock just above the sand it sinks into."""
    d = crest - y
    cv.darken(win, 0.42 * np.exp(-np.maximum(d, 0) / reach) * (cv.alpha[win] > 0.02))


def paint_sand(cv: P.Canvas, noise: P.Noise, terrain: Terrain) -> np.ndarray:
    """Lay the bed over the rock feet; returns its colours for the drifts of the stones."""
    rng = noise.rng
    win = P.window(0, 590, W - 1, H - 1)
    x, y = P.grid(win)
    floor = _level(terrain, x)
    # How much rock stands on the bed in each column, and so how high the drift climbs.
    row = int(floor.min()) - 14
    stands = cv.alpha[row][None, :].repeat(4, 0)
    stands = P.box_blur(stands, 9, 2)[:1]
    rise = stands * (5 + 15 * P.smoothstep(noise.fbm(x, x * 0, 74, 3, offset=53), 0.36, 0.70))
    for cave in terrain.caves:                  # the nest opens on a sand ramp
        if cave.kind == "nest":
            cx, low = cave.mouths[0][0], max(p[1] for p in cave.interior)
            ramp = np.exp(-(np.abs(x - cx - 12) / 96) ** 4) * (0.62 + 0.24 * noise.fbm(x, x * 0, 40, 2, offset=57))
            rise = np.maximum(rise, (floor - low + 1) * ramp)
    ragged = (noise.fbm(x, x * 0, 15, 3, offset=59) - 0.5) * 5 * stands
    crest = floor - rise + ragged
    _contact(cv, win, crest, y, 8.0)
    depth = y - crest
    col = _colour(noise, x, y, y - floor)
    # The rock shades the sand at its foot; the slope of a drift is lit.
    shade = stands * np.exp(-np.maximum(depth, 0) / 10) * 0.62
    col *= 1 - shade[:, :, None] * (1 - SHADE)
    jitter = rng.random(depth.shape, dtype=F) - 0.5
    cv.over(win, col, P.clip01(depth + 0.5 + jitter * (0.8 + 0.5 * stands)))
    for _ in range(900):
        px = float(rng.uniform(2, W - 2))
        py = float(rng.uniform(crest[0, int(px)] + 2, H - 3))
        r = float(rng.uniform(0.45, 1.7))
        P.clump(cv, noise, px, py, r * 1.3, r * 0.60, P.rgb(193, 184, 161) * float(rng.uniform(0.66, 1.16)),
                rough=0.35, shadow=0.07, fuzz=0.20, only_on=True)
    # Rubble that fell off the rock, half buried along the drift.
    for _ in range(150):
        px = float(rng.uniform(4, W - 4))
        if stands[0, int(px)] < 0.5:
            continue
        r = float(1.4 + 4.2 * rng.random() ** 3)
        tone = P.rgb(150, 136, 122) * float(rng.uniform(0.6, 1.0))
        if rng.random() < 0.25:
            tone = tone * P.rgb(1.02, 0.80, 0.96)
        P.clump(cv, noise, px, crest[0, int(px)] + float(rng.uniform(-1, 8)), r * 1.25, r * 0.8, tone,
                rough=0.35, shadow=0.35, fuzz=0.25)
    bed = np.zeros((H, W, 3), F)
    bed[win] = _colour(noise, x, y, y - floor)
    return bed


def bank_stone(item: P.Canvas, noise: P.Noise, terrain: Terrain, bed: np.ndarray, outline: list,
               index: int) -> None:
    """Sink a loose stone into its own small drift and shade the sand around it."""
    rng = noise.rng
    left, right = min(p[0] for p in outline), max(p[0] for p in outline)
    win = P.window(left - 30, 600, right + 34, H - 1)
    x, y = P.grid(win)
    floor = _level(terrain, x)
    ends = P.smoothstep(np.minimum(x - left + 28, right + 30 - x), 0, 24)
    crest = floor + 2 - ends * (7 + 9 * noise.fbm(x, x * 0, 24, 3, offset=71 + index))
    _contact(item, win, crest, y, 7.0)
    depth = y - crest
    jitter = rng.random(depth.shape, dtype=F) - 0.5
    cover = P.clip01(depth + 0.5 + jitter * 2.4) * ends * (1 - P.smoothstep(depth, 9, 24))
    shade = np.exp(-np.maximum(depth, 0) / 9) * ends * 0.60
    item.over(win, bed[win] * (1 - shade[:, :, None] * (1 - SHADE)), cover)
