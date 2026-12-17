"""Pre-rendered, cached creature sprites.

Every species gets a 12-frame tail-beat (or leg) cycle painted once at
``BASE_SCALE`` times its adult size. Per animal we only pick a frame, transform
it (squash / pitch / size / depth haze), keep the result in an LRU cache and
blit it. All surfaces use premultiplied alpha, so scaling and rotating them
never produces dark fringes: blit them with ``pygame.BLEND_PREMULTIPLIED``.

Nothing in this module mutates ``world``.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from dataclasses import dataclass

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core.cache import cached_surfaces
from aquarium.core.species import SPECIES, Species
from aquarium.core.world import Fish

from .fish import ANATOMY, render_fish
from .paint import Noise
from .shrimp import render_shrimp

N_FRAMES = 12
BASE_SCALE = 1.4             # base sprites are this much larger than adult size
SUPERSAMPLE = 2
TAU = 2.0 * math.pi
ROT_STEP = 5.0               # degrees per pitch bucket
ROT_MAX = 13                 # +- buckets (65 degrees)
SQUASH_STEPS = 8
MAX_CACHE = 3000
NIGHT_VARIANT = 3            # neon tetra only
_WATER_HAZE = (28, 68, 76)   # teal-blue of the far water
SHRIMP_BOOST = 1.15         # drawn this much larger than the species length (sprite incl. antennae must stay < 2.2 x length)
NIGHT_STEPS = 3              # dimming buckets between lamp on and fully dark
_NIGHT_TINT = (0.46, 0.52, 0.66)   # RGB multiplier at full dark (dim and bluish)


@dataclass
class Placed:
    """A transformed sprite and where to blit it."""

    surf: pygame.Surface
    x: float                 # screen position of the body centre
    y: float
    mouth: tuple[float, float] | None   # screen position of the mouth
    mouth_r: float

    @property
    def topleft(self) -> tuple[int, int]:
        return (round(self.x - self.surf.get_width() * 0.5),
                round(self.y - self.surf.get_height() * 0.5))


def render_frame(sp: Species, frame: int, out_len: float,
                 ss: int = SUPERSAMPLE, noise: Noise | None = None) -> pygame.Surface:
    """Paint one premultiplied frame with a body ``out_len`` px long."""
    noise = noise or Noise(sum(map(ord, sp.id)))
    if sp.kind == "shrimp":
        return render_shrimp(sp, frame, N_FRAMES, out_len, ss, noise)
    return render_fish(sp, frame, N_FRAMES, out_len, ss, noise)


def _crop_centred(frames: list[pygame.Surface]) -> list[pygame.Surface]:
    """Trim empty margins equally on both sides so the centre does not move."""
    w, h = frames[0].get_size()
    half_w = half_h = 1
    for s in frames:
        r = s.get_bounding_rect()
        half_w = max(half_w, w // 2 - r.left, r.right - w // 2)
        half_h = max(half_h, h // 2 - r.top, r.bottom - h // 2)
    half_w, half_h = min(w // 2, half_w + 1), min(h // 2, half_h + 1)
    rect = pygame.Rect(w // 2 - half_w, h // 2 - half_h, half_w * 2, half_h * 2)
    return [s.subsurface(rect).copy() for s in frames]


def _neon_variant(base: pygame.Surface, variant: int) -> pygame.Surface:
    """Shimmer (0, 1, 2) or night version of a neon tetra frame, by recolouring."""
    surf = base.copy()
    rgb = pygame.surfarray.pixels3d(surf)
    alpha = pygame.surfarray.pixels_alpha(surf)
    col = rgb.astype(np.float32)
    r, g, b = col[..., 0], col[..., 1], col[..., 2]
    blue = np.clip((b - r - 25.0) / 80.0, 0.0, 1.0)[..., None]      # iridescent stripe
    if variant == NIGHT_VARIANT:
        red = np.clip((r - g - 30.0) / 70.0, 0.0, 1.0)[..., None]
        grey = col.mean(axis=2, keepdims=True)
        pale = np.array((168, 176, 180), dtype=np.float32) * (alpha[..., None] / 255.0)
        col += (grey - col) * (0.70 * blue + 0.45 * red)
        col += (pale - col) * (0.22 + 0.16 * red + 0.10 * blue)
    else:
        col *= 1.0 + blue * (-0.22 if variant == 0 else 0.16)
    rgb[:] = np.minimum(np.clip(col, 0, 255), alpha[..., None]).astype(np.uint8)
    del rgb, alpha
    return surf


def _haze(surf: pygame.Surface, amount: float) -> None:
    """Blend a premultiplied surface toward the far-water colour in place."""
    keep = int(256 * (1.0 - amount))
    add = np.array([int(c * amount) for c in _WATER_HAZE], dtype=np.uint16)
    rgb = pygame.surfarray.pixels3d(surf)
    alpha = pygame.surfarray.pixels_alpha(surf)
    rgb[:] = (rgb * np.uint16(keep) + alpha[..., None] * add) >> 8
    del rgb, alpha


class SpriteBook:
    """Builds all base frames at startup and lazily caches transformed sprites."""

    def __init__(self, world) -> None:
        self.base: dict[tuple[str, int, bool], list[pygame.Surface]] = {}
        painted = cached_surfaces("creatures", world.seed, lambda: self._paint_all(world))
        for sp in SPECIES:
            frames = [painted[f"{sp.id}_f{i:02d}"] for i in range(N_FRAMES)]
            sets = {0: frames}
            if sp.id == "neon_tetra":
                sets = {v: [_neon_variant(s, v) if v != 1 else s for s in frames]
                        for v in (0, 1, 2, NIGHT_VARIANT)}
            for v, images in sets.items():
                self.base[sp.id, v, False] = images
                self.base[sp.id, v, True] = [pygame.transform.flip(s, True, False) for s in images]
        self._hazed: dict[tuple, pygame.Surface] = {}
        self._cache: OrderedDict[tuple, pygame.Surface] = OrderedDict()
        self._shadows: dict[tuple[int, int], pygame.Surface] = {}

    @staticmethod
    def _paint_all(world) -> dict[str, pygame.Surface]:
        """Expensive numpy painting of every species x tail-beat frame (disk-cached)."""
        out: dict[str, pygame.Surface] = {}
        for sp in SPECIES:
            noise = Noise(world.seed * 131 + sum(map(ord, sp.id)))
            length = sp.length_cm * C.PX_PER_CM * BASE_SCALE
            frames = _crop_centred([render_frame(sp, i, length, noise=noise)
                                    for i in range(N_FRAMES)])
            for i, fr in enumerate(frames):
                out[f"{sp.id}_f{i:02d}"] = fr
        return out

    def shadow(self, fish: Fish, gap: float) -> pygame.Surface:
        """Soft contact shadow for an animal ``gap`` px above the floor."""
        w = max(2, min(6, int(fish.length_px * 0.85 * max(0.45, abs(fish.facing)) / 12)))
        a = max(0, min(4, int((1.0 - gap / 40.0) * 5)))
        s = self._shadows.get((w, a))
        if s is None:
            wd = w * 12
            hg = max(6, wd // 6)
            s = pygame.Surface((wd + 12, hg + 12), pygame.SRCALPHA)
            pygame.draw.ellipse(s, (14, 14, 10, 24 + a * 22), (6, 6, wd, hg))
            s = self._shadows[w, a] = pygame.transform.gaussian_blur(s, 4)
        return s

    def get(self, f: Fish, light: float) -> Placed:
        """Return the cached, transformed sprite for an animal's current state."""
        sp = f.species
        frame = int((f.swim_phase % TAU) / TAU * N_FRAMES) % N_FRAMES
        mirror = f.facing < 0
        sq_b = max(1, min(SQUASH_STEPS, round(abs(f.facing) * SQUASH_STEPS)))
        size_b = max(0, min(5, round((f.size - 0.85) / 0.27 * 5)))
        depth_b = max(0, min(3, int(f.depth * 4)))
        rot_b = max(-ROT_MAX, min(ROT_MAX, round(math.degrees(f.pitch) / ROT_STEP)))
        variant = 0
        night_b = max(0, min(NIGHT_STEPS, round((1.0 - min(1.0, light / 0.6)) * NIGHT_STEPS)))
        if sp.id == "neon_tetra":
            if light < 0.3:
                variant = NIGHT_VARIANT
            else:
                # Iridescence: the stripe brightness depends on the viewing angle.
                shimmer = 0.5 + 0.5 * math.sin(f.pitch * 7.0 + abs(f.facing) * 4.0 + f.id * 1.7)
                variant = min(2, int(shimmer * 3))

        scale = (0.85 + size_b * 0.054) * (0.78 + 0.27 * (depth_b / 3.0))
        if sp.kind == "shrimp":
            scale *= SHRIMP_BOOST
        squash = sq_b / SQUASH_STEPS
        key = (sp.id, variant, frame, mirror, sq_b, size_b, depth_b, rot_b, night_b)
        surf = self._cache.get(key)
        if surf is None:
            surf = self._transform(self._depth_frame(sp.id, variant, mirror, frame, depth_b),
                                   scale / BASE_SCALE, squash, rot_b, mirror)
            if night_b:
                self._night(surf, night_b / NIGHT_STEPS)
            self._cache[key] = surf
            if len(self._cache) > MAX_CACHE:
                self._cache.popitem(last=False)
        else:
            self._cache.move_to_end(key)

        mouth, radius = None, 0.0
        if f.mouth_open > 0.15 and sp.id in ANATOMY:
            an = ANATOMY[sp.id]
            L = sp.length_cm * C.PX_PER_CM * scale  # (scale already includes SHRIMP_BOOST)
            sign = -1.0 if mirror else 1.0
            mu, my = an.mouth[0]
            lx, ly = (mu - 0.528) * L * squash * sign, (my + 0.006) * L
            ang = math.radians(rot_b * ROT_STEP) * sign
            mouth = (f.pos.x + lx * math.cos(ang) - ly * math.sin(ang),
                     f.pos.y + lx * math.sin(ang) + ly * math.cos(ang))
            radius = 0.020 * L * min(1.0, f.mouth_open)
        return Placed(surf, f.pos.x, f.pos.y, mouth, radius)

    @staticmethod
    def _night(surf: pygame.Surface, amount: float) -> None:
        """Dim a premultiplied sprite in place so animals are not brighter than the night scene."""
        mult = tuple(int(255 * (1.0 - amount * (1.0 - t))) for t in _NIGHT_TINT)
        surf.fill((*mult, 255), special_flags=pygame.BLEND_RGBA_MULT)

    def _depth_frame(self, sid: str, variant: int, mirror: bool, frame: int,
                     depth_b: int) -> pygame.Surface:
        """Base frame tinted toward the water colour for animals further back."""
        base = self.base[sid, variant, mirror][frame]
        if depth_b >= 3:
            return base
        key = (sid, variant, mirror, frame, depth_b)
        img = self._hazed.get(key)
        if img is None:
            img = self._hazed[key] = base.copy()
            _haze(img, (3 - depth_b) * (0.05 if sid in ("cherry_shrimp", "panda_cory") else 0.13))
        return img

    @staticmethod
    def _transform(base: pygame.Surface, scale: float, squash: float, rot_b: int,
                   mirror: bool) -> pygame.Surface:
        size = (max(2, round(base.get_width() * scale * squash)),
                max(2, round(base.get_height() * scale)))
        img = pygame.transform.smoothscale(base, size)
        if rot_b:
            # Positive pitch is nose down: clockwise facing right, counter-clockwise facing left.
            img = pygame.transform.rotozoom(img, (rot_b if mirror else -rot_b) * ROT_STEP, 1.0)
        return img
