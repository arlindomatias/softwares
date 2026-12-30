"""Hair-fine green algae behind the reef: long threads that sway and lie along the water surface."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z
from aquarium.core.cache import cached_surfaces

if TYPE_CHECKING:
    from aquarium.core.world import World

FRAMES = 72                 # one seamless sway
SECONDS = 6.0
_SS = 3                     # supersampling: a thread is thinner than a pixel
_STEPS = 26                 # points along a thread
_BOTTOM = 625
_FAR, _NEAR = np.array([32, 74, 84]), np.array([104, 152, 68])     # hazed at the back, fresh green in front
# Openings between the rock piles: canvas x0, x1 and tufts (first x, last x, threads, shortest, longest, lean).
_CLUMPS = (
    (262, 600, ((360, 540, 360, 150, 330, 0.0), (420, 520, 300, 380, 600, -0.10))),
    (806, 1116, ((830, 1050, 400, 120, 270, 0.0), (890, 1010, 210, 370, 540, -0.06))),
)


def _threads(rng: np.random.Generator, tufts: tuple) -> dict[str, np.ndarray]:
    parts = []
    for x0, x1, count, short, long, lean in tufts:
        k = 9
        lock = rng.integers(0, k, count)                    # threads hang together in locks
        heart = np.linspace(x0, x1, k) + rng.normal(0, 8, k)
        x = heart[lock] + rng.normal(0, 9, count)
        spread = (heart - (x0 + x1) / 2) / (x1 - x0) * 0.30 + rng.normal(0, 0.05, k)
        parts.append(np.stack([x, rng.uniform(short, long, count) * rng.uniform(0.8, 1.0, k)[lock],
                               lean + spread[lock] + rng.normal(0, 0.055, count),
                               rng.normal(-0.08, 0.20, k)[lock] + rng.normal(0, 0.12, count),
                               np.clip(rng.uniform(0, 1, k)[lock] * 0.6 + rng.uniform(0, 0.4, count), 0, 1),
                               rng.uniform(0, math.tau, k)[lock] + rng.normal(0, 0.5, count)]))
    x, length, lean, curl, depth, wind = np.concatenate(parts, 1)
    order = np.argsort(depth)
    n = len(x)
    return {"x": x[order], "length": length[order], "lean": lean[order], "curl": curl[order], "depth": depth[order],
            "wind": wind[order],
            "lag": (x * 0.016 + rng.normal(0, 0.35, n))[order], "swing": rng.uniform(0.75, 1.25, n)[order]}


def _points(t: dict[str, np.ndarray], turn: float, top: float) -> np.ndarray:
    """Thread points (thread, step, xy) at a moment of the sway (`turn` in radians)."""
    x, y = t["x"].copy(), np.full(len(t["x"]), float(_BOTTOM))
    ds = t["length"] / _STEPS
    out = [np.stack([x, y], 1)]
    ceiling = top + 3 + t["depth"] * 9
    for i in range(_STEPS):
        s = (i + 0.5) / _STEPS
        wave = np.sin(turn - 3.4 * s + t["lag"]) + 0.35 * np.sin(2 * turn - 5.5 * s + 2.1 * t["lag"])
        bends = 0.13 * np.sin(t["wind"] + s * t["length"] * 0.019)          # soft natural waves
        angle = t["lean"] + t["curl"] * s + bends + 0.17 * t["swing"] * s ** 0.8 * wave
        dx, dy = np.sin(angle) * ds, -np.cos(angle) * ds
        near = np.clip((y - ceiling) / 46, 0, 1)            # it bends over and streams along the surface
        side = np.where(t["lean"] + t["curl"] * 0.5 > 0.22, 1.0, -1.0)
        flat = (1 - near) ** 1.3
        dx = dx * (1 - flat) + side * ds * flat
        dy = dy * (1 - flat) + 0.12 * ds * flat * np.sin(turn - 4.0 * s + 3 * t["lag"])
        x, y = x + dx, np.maximum(y + dy, ceiling)
        out.append(np.stack([x, y], 1))
    return np.stack(out, 1)


def _paint(world: World) -> dict[str, pygame.Surface]:
    top = float(world.terrain.water_top)
    keep = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
    keep.fill((255, 255, 255, 255))
    for poly in (world.terrain.land_polygon, *world.terrain.reef_mounds):
        pygame.draw.polygon(keep, (255, 255, 255, 0), poly)             # never seen behind the rock
        pygame.draw.polygon(keep, (255, 255, 255, 255), poly, 14)       # keep a safe 7 px rim
    out = {}
    for c, (x0, x1, tufts) in enumerate(_CLUMPS):
        rng = np.random.default_rng(world.seed + 9100 + c)
        threads = _threads(rng, tufts)
        n = len(threads["x"])
        tone = _FAR + (_NEAR - _FAR) * (threads["depth"] ** 1.2)[:, None]
        tone = tone * rng.uniform(0.82, 1.14, (n, 1))
        shade = (0.50, 0.68, 0.84, 1.0, 1.12)               # dark in the thicket, lit near the lamps
        colors = [[tuple(int(min(255, v * k)) for v in tone[i]) + (255,) for k in shade] for i in range(n)]
        wide = [2 if d < 0.8 else 3 for d in threads["depth"]]
        w, h = x1 - x0, _BOTTOM - int(top)
        big = pygame.Surface((w * _SS, h * _SS), pygame.SRCALPHA)
        for frame in range(FRAMES):
            big.fill((62, 112, 66, 0))
            pts = (_points(threads, math.tau * frame / FRAMES, top) - (x0, top)) * _SS
            for i in range(n):
                line = pts[i].tolist()
                for part in range(5):
                    a = part * _STEPS // 5
                    b = (part + 1) * _STEPS // 5
                    pygame.draw.lines(big, colors[i][part], False, line[a:b + 1], wide[i])
            small = pygame.transform.smoothscale(big, (w, h))
            small.blit(keep, (-x0, -int(top)), special_flags=pygame.BLEND_RGBA_MULT)
            out[f"c{c}_{frame:02d}"] = small
    return out


class HairLayer:
    """Plays the pre-painted sway; the rock drawn later hides the feet."""

    z = Z.BACK_MID

    def __init__(self, world: World) -> None:
        art = cached_surfaces("plants_saltwater_hair", world.seed, lambda: _paint(world))
        top = int(world.terrain.water_top)
        self.clumps = []
        for c, (x0, _, _) in enumerate(_CLUMPS):
            frames = []
            for i in range(FRAMES):
                surf = art[f"c{c}_{i:02d}"].convert_alpha()
                box = surf.get_bounding_rect(min_alpha=3)
                surf = surf.subsurface(box).copy()
                surf.set_alpha(255, pygame.RLEACCEL)
                frames.append((surf, (x0 + box.x, top + box.y)))
            self.clumps.append(frames)

    def draw(self, screen: pygame.Surface, world: World) -> None:
        i = int(world.time / SECONDS * FRAMES)
        screen.blits([frames[(i + 29 * c) % FRAMES] for c, frames in enumerate(self.clumps)], doreturn=False)
