"""The clownfish's anemone: a 3D model rendered as a loop of swaying frames, in two layers.

The clownfish are drawn between the layers, so they sit among the tentacles.
"""
from __future__ import annotations

import math
import os
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

import numpy as np
import pygame

from aquarium.core import layers as Z
from aquarium.core.cache import cached_surfaces

from .plants_marine_render import EYE, F, TAU, UP, Scene, grid_normals, lin, mix, noise, smooth, surface, tubes

if TYPE_CHECKING:
    from aquarium.core.world import World

FRAMES, SECONDS = 72, 7.5
TENTACLES = 250
GOLDEN = 2.39996
MANTLE, FOLD = lin((186, 108, 146)), lin((128, 66, 106))
BASE, SKIN, TIP = lin((112, 98, 62)), lin((190, 178, 118)), lin((232, 190, 216))


class _Model:
    """Fixed shape of one animal; `frame` bends its tentacles with the current."""

    def __init__(self, seed: int, w: float, h: float) -> None:
        rng = np.random.default_rng(seed)
        self.seed, self.w, self.h = seed, w, h
        n = TENTACLES
        k = (np.arange(n) + 0.5) / n
        rad = np.sqrt(k) * rng.uniform(0.94, 1.04, n)               # 0 middle of the disc .. 1 rim
        az = np.arange(n) * GOLDEN + rng.normal(0, 0.12, n)
        self.root = self._disc(rad, az)
        out = np.stack([np.cos(az), np.zeros(n), np.sin(az)], 1)
        rise = 1.50 - 1.05 * rad ** 1.8 + rng.normal(0, 0.18, n)
        way = out * np.cos(rise)[:, None] + np.array([0, 1, 0]) * np.sin(rise)[:, None]
        long = (h * (0.56 + 0.06 * rad) * rng.uniform(0.75, 1.18, n))[:, None]
        curl = rng.normal(0, 0.16, (n, 3)) * long
        self.mid = self.root + way * long * 0.58 + curl * np.array([1, 0.4, 1])
        fall = np.array([0, 1, 0]) * long * (0.06 + 0.50 * rad[:, None] ** 2)
        self.end = self.root + way * long + out * long * 0.22 * rad[:, None] - fall - curl * 0.5
        self.end[:, 1] = np.maximum(self.end[:, 1], 0.14 * h + 0.42 * np.maximum(self.end[:, 2], 0))    # clear of the rock
        self.thick = (0.0155 * w * rng.uniform(0.85, 1.15, n)).astype(F)
        self.phase = self.root[:, 0] * 0.030 + self.root[:, 2] * 0.02 + rng.normal(0, 0.35, n)
        self.give = rng.uniform(0.75, 1.25, n) * (0.7 + 0.3 * rad)
        self.front = self.root[:, 2] > 0.10 * w                     # the row between the fish and the viewer
        self.shade = (0.45 + 0.35 * rad).astype(F)

    def _disc(self, r, az) -> np.ndarray:
        """The oral disc: a shallow, wavy cushion wider than the foot."""
        w, h = self.w, self.h
        wave = 0.05 * np.sin(az * 3 + self.seed) + 0.03 * np.sin(az * 5 + 1.7)
        reach = 0.35 * w * r * (1 + wave)
        y = h * (0.27 + 0.10 * np.cos(np.clip(r, 0, 1) * math.pi / 2) + 0.9 * wave * r ** 2)
        return np.stack([reach * np.cos(az), y, reach * 0.62 * np.sin(az)], -1)

    def _body(self, scene: Scene) -> None:
        """Mantle: from the foot in the rock up to the rim of the disc, folded lengthwise; then the disc."""
        rng = np.random.default_rng(self.seed + 1)
        rows, cols = 260, 900
        v = np.linspace(0, 1, rows)[:, None]
        az = np.linspace(0, TAU, cols, endpoint=False)[None]
        rim = self._disc(np.ones_like(az), az)
        flare = 0.74 + 0.26 * v ** 1.5
        fold = 0.030 * np.sin(az * 17 + 0.8 * np.sin(v * 5)) * (0.4 + 0.6 * v)
        p = np.stack([rim[..., 0] * (flare + fold), rim[..., 1] * v - 7 * (1 - v), rim[..., 2] * (flare + fold)], -1).astype(F)
        spots = smooth(0.35, 0.75, noise(rng, (rows, cols), 16, 60))
        rgb = mix(mix(FOLD, MANTLE, smooth(-0.02, 0.03, fold) * (0.55 + 0.45 * v)), lin((206, 150, 178)), spots * 0.35)
        scene.add(p, grid_normals(p), rgb, 0.22, np.broadcast_to(0.55 + 0.45 * v, (rows, cols)))
        r = np.linspace(0, 1, 160)[:, None]
        top = self._disc(np.broadcast_to(r, (160, cols)), np.broadcast_to(az, (160, cols))).astype(F)
        scene.add(top, grid_normals(top), BASE * F(0.7), 0.15, 0.5)

    @staticmethod
    def _beads(scene: Scene, at: np.ndarray, r: np.ndarray) -> None:
        """Swollen pale tips."""
        n = 420
        k = (np.arange(n) + 0.5) / n
        a, s = np.arange(n) * GOLDEN, np.sqrt(1 - (1 - k) ** 2)
        side = np.cross(UP, EYE)
        ball = (side * (s * np.cos(a))[:, None] + UP * (s * np.sin(a))[:, None] + EYE * (1 - k)[:, None]).astype(F)
        p = at[:, None] + ball[None] * r[:, None, None]
        scene.add(p, np.broadcast_to(ball, p.shape), TIP, 0.45)

    def frame(self, i: int) -> tuple[np.ndarray, np.ndarray, float, float]:
        """RGBA picture, the share of it that belongs to the front row, and the pixel of the foot."""
        t = TAU * i / FRAMES
        push = 0.075 * self.h * self.give
        dx = push * (np.sin(t - self.phase) + 0.35 * np.sin(2 * t - 1.7 * self.phase + 1.0))
        dz = push * 0.45 * np.sin(t - self.phase * 1.3 + 2.0)
        bend = np.stack([dx, -0.10 * np.abs(dx), dz], 1)
        a, b, c = self.root, self.mid + bend * 0.38, self.end + bend
        scene = Scene()
        self._body(scene)
        rng = np.random.default_rng(self.seed + 2)
        split = 0
        for pick in (~self.front, self.front):
            split = sum(len(part[0]) for part in scene.parts)
            r, end = self.thick[pick], c[pick].astype(F)
            tubes(scene, rng, a[pick].astype(F), b[pick].astype(F), c[pick].astype(F), r * 1.12, r * 0.92, BASE, SKIN,
                  glow=0.42, cav0=self.shade[pick], vary=0.10)
            self._beads(scene, end, r * 1.18)
        w, h = self.w, self.h
        box = (-1.0 * w, 1.0 * w, -0.50 * h, 1.25 * h)
        return scene.render_split(split, box, gloss=0.16)


def _ground_line(w: int, foot: float, seed: int) -> np.ndarray:
    """Uneven edge of the rock over the foot."""
    rng = np.random.default_rng(seed)
    x = np.arange(w)
    return foot - 1.5 - 4.0 * np.interp(x, np.arange(0, w + 9, 9), rng.random(len(np.arange(0, w + 9, 9)))) \
        - 5.0 * np.clip(np.abs(x - w / 2) / (0.26 * w), 0, 1.3) ** 2


def paint(world: World) -> dict[str, pygame.Surface]:
    """Every frame, cropped to one common box; the keys carry its offset from the foot."""
    _, _, w, h = world.terrain.anemone
    model = _Model(world.seed + 911, w, h)
    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        shots = list(pool.map(model.frame, range(FRAMES)))
    out = {}
    for i, (img, share, ax, ay) in enumerate(shots):
        y = np.arange(img.shape[0], dtype=F)[:, None]
        line = _ground_line(img.shape[1], ay, world.seed + 5)[None]
        middle = np.abs(np.arange(img.shape[1]) - ax)[None] < 0.30 * w
        keep = np.where(middle, np.clip(line - y + 0.5, 0, 1), 1)
        img[..., :3] *= 1 - (0.40 * np.exp(-np.maximum(line - y, 0) / 6.0) * middle)[..., None]
        img[..., 3] *= keep
        fore = img.copy()
        fore[..., 3] *= share
        out[f"b{i:02d}_{round(ax)}_{round(ay)}"] = surface(img)
        out[f"f{i:02d}_{round(ax)}_{round(ay)}"] = surface(fore)
    return out


class _Loop:
    """Plays one of the two layers."""

    def __init__(self, z: int, frames: list[tuple[pygame.Surface, tuple[int, int]]]) -> None:
        self.z = z
        self.frames = frames

    def draw(self, screen: pygame.Surface, world: World) -> None:
        screen.blit(*self.frames[int(world.time / SECONDS * FRAMES) % FRAMES])


def load(world: World) -> tuple[list[_Loop], np.ndarray, tuple[int, int], float]:
    """The two layers, the coverage of the first frame, its corner on the screen and the row of the foot."""
    art = cached_surfaces("plants_saltwater_anemone", world.seed, lambda: paint(world))
    x, y, _, _ = world.terrain.anemone
    loops, first = [], None
    for letter, z in (("b", Z.PLANTS_BACK), ("f", Z.PROPS)):
        frames = []
        for key in sorted(k for k in art if k[0] == letter):
            _, ax, ay = key.split("_")
            surf = art[key].convert_alpha()
            corner = x - int(ax), y - int(ay)
            if first is None:
                first = pygame.surfarray.array_alpha(surf).T.astype(np.float32) / 255, corner, float(ay)
            box = surf.get_bounding_rect(min_alpha=3)
            surf = surf.subsurface(box).copy()
            surf.set_alpha(255, pygame.RLEACCEL)
            frames.append((surf, (corner[0] + box.x, corner[1] + box.y)))
        loops.append(_Loop(z, frames))
    return loops, *first
