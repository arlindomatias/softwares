"""Sand banked against the feet of the movable items, plus their contact shadow.

Painted into each item's own sprite (at its original place), so it moves, flips
and follows the sand with the item. Paint only: collision is unchanged.
Owner: hardscape agent.
"""

from __future__ import annotations

import numpy as np

from aquarium.core import config as C
from aquarium.core.terrain import Terrain

from . import hardscape_paint as P

W, H = C.WIDTH, C.HEIGHT

SHADOW = P.rgb(20, 30, 25)
SHADOW_PX = 12.0
SOURCE_SHIFT = 14     # the drift reuses the bed texture from this far below


def bank(cv: P.Canvas, noise: P.Noise, terrain: Terrain, bed: np.ndarray, x0: float, x1: float,
         humps: tuple[tuple[float, float, float], ...], offset: float, taper: float,
         seed_off: float, limit: float = H) -> None:
    """Bury the foot of the item on ``cv`` in an uneven drift between ``x0`` and ``x1``.

    ``bed`` is the colour of the painted substrate, ``humps`` are (centre, half width,
    height) of the small dunes, ``offset`` the crest below the sand line, ``taper`` the
    length over which both ends die out, ``limit`` the y where the drift must have faded.
    """
    rng = noise.rng
    xs = np.arange(int(x0), int(x1) + 1)
    x = xs.astype(np.float32)[None, :]
    sand = np.array([terrain.substrate_y(i) for i in xs], np.float32)[None, :]
    ends = P.smoothstep(np.minimum(x - x0, x1 - x), 0.0, taper)
    crest = sand + offset + (1.0 - ends) * 7.0
    crest += (noise.fbm(x, x * 0.0, 21.0, 3, offset=seed_off) - 0.5) * 10.0
    for cx, half, height in humps:
        crest -= height * P.clip01(1.0 - ((x - cx) / half) ** 2) ** 2 * ends

    top = int(crest.min()) - int(SHADOW_PX) - 2
    bottom = min(H, int(crest.max()) + 25)
    win = (slice(top, bottom), slice(int(xs[0]), int(xs[-1]) + 1))
    y = np.arange(top, bottom, dtype=np.float32)[:, None]
    d = y - crest
    shape = d.shape

    # Contact shadow just above the crest: on the item, fainter on the sand behind it.
    near = P.clip01((d + SHADOW_PX) / SHADOW_PX) ** 1.3 * (d < 3.0) * ends
    on_sand = P.clip01((y - sand) / 3.0 + 0.5)
    shade = near * np.maximum(cv.alpha[win] * 0.66, on_sand * 0.36)
    cv.over(win, np.broadcast_to(SHADOW, shape + (3,)), shade.astype(np.float32))

    jitter = rng.random(shape, dtype=np.float32) - 0.5
    alpha = P.clip01(d + jitter * 2.6 + 0.5) * (1.0 - P.smoothstep(d, 8.0, 21.0)) * ends
    alpha *= P.clip01((limit - y) / 8.0)
    source = np.minimum(np.arange(top, bottom) + SOURCE_SHIFT, H - 1)
    color = bed[source[:, None], xs[None, :]].copy()
    color *= (1.0 + 0.10 * np.exp(-((d - 3.0) / 3.0) ** 2))[:, :, None]
    cv.over(win, color, alpha.astype(np.float32))

    # Grains and pebbles straddling the crest.
    for _ in range(int((x1 - x0) / 6)):
        i = int(rng.integers(len(xs)))
        if ends[0, i] < 0.5:
            continue
        py = float(crest[0, i]) + float(rng.uniform(-2.0, 9.0))
        r = float(1.0 + rng.uniform(0, 1) ** 3 * 2.8)
        base = bed[min(H - 1, int(py) + SOURCE_SHIFT), xs[i]]
        tone = base * float(rng.uniform(0.65, 1.45))
        P.clump(cv, noise, float(xs[i]), py, r, r * 0.66, tone.astype(np.float32),
                rough=0.16, shadow=0.3, fuzz=0.18)
