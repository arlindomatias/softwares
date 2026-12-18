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
from aquarium.core import events as E
from aquarium.core.species import SPECIES_BY_ID, Species
from aquarium.core.world import Fish

from . import fish_m2  # noqa: F401  (registers betta, ram and pencilfish)
from . import fish_shop  # noqa: F401  (registers glass catfish, Java loach and goldstripe rasbora)
from .crab import render_crab
from .fish import ANATOMY, render_fish
from .frog import render_frog
from .paint import Noise
from .shrimp import render_shrimp
from .snail import render_snail

N_FRAMES = 12
BASE_SCALE = 1.4             # base sprites are this much larger than adult size
SUPERSAMPLE = 2
TAU = 2.0 * math.pi
ROT_STEP = 5.0               # degrees per pitch bucket
ROT_MAX = 13                 # +- buckets (65 degrees)
ROT_MAX_SURFACE = 36         # snails, crabs and frogs may sit on walls and ceilings (+- 180 degrees)
VARIANTS = {"crab": 2, "frog": 3, "betta": 2}   # extra poses: crab claws raised; frog hop / tongue; betta flared
SURFACE_KINDS = ("snail", "crab", "frog")
SQUASH_STEPS = 8
MAX_CACHE = 3000
NIGHT_VARIANT = 3            # neon tetra only
_WATER_HAZE = (28, 68, 76)   # teal-blue of the far water
SHRIMP_BOOST = 1.15         # drawn this much larger than the species length (sprite incl. antennae must stay < 2.2 x length)
CAVE_DARK = 0.35             # darkening of an animal deep inside a cave
CAVE_STEPS = 5
NIGHT_STEPS = 3              # dimming buckets between lamp on and fully dark
_NIGHT_TINT = (0.46, 0.52, 0.66)   # RGB multiplier at full dark (dim and bluish)


_FLARE = {"display", "flare", "threat", "chase", "flaring"}
_CLAWS_UP = {"flee", "display", "alert", "defend", "threat", "startle", "flare", "fight", "chase"}
_TONGUE = {"tongue", "hunt", "snap", "catch", "strike", "flick"}
_HOP = {"hop", "jump", "leap", "hopping"}


def _pose(f: Fish) -> int:
    """Pose variant of the sprite from the (read-only) behavior state."""
    sp, state = f.species, getattr(f, "state", "")
    if sp.kind == "crab":
        return 1 if state in _CLAWS_UP else 0
    if sp.kind == "frog":
        if state in _TONGUE:
            return 2
        if state in _HOP or f.vel.length() > 60.0:
            return 1
        return 0
    if sp.id == "betta":
        return 1 if state in _FLARE else 0
    return 0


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


def render_frame(sp: Species, frame: int, out_len: float, ss: int = SUPERSAMPLE,
                 noise: Noise | None = None, variant: int = 0) -> pygame.Surface:
    """Paint one premultiplied frame with a body ``out_len`` px long."""
    noise = noise or Noise(sum(map(ord, sp.id)))
    if sp.kind == "shrimp":
        return render_shrimp(sp, frame, N_FRAMES, out_len, ss, noise)
    if sp.kind == "snail":
        return render_snail(sp, frame, N_FRAMES, out_len, ss, noise)
    if sp.kind == "crab":
        return render_crab(sp, frame, N_FRAMES, out_len, ss, noise, variant)
    if sp.kind == "frog":
        return render_frog(sp, frame, N_FRAMES, out_len, ss, noise, variant)
    return render_fish(sp, frame, N_FRAMES, out_len, ss, noise, variant)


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
        self.seed = world.seed
        self.base: dict[tuple[str, int, bool], list[pygame.Surface]] = {}
        self._ready: set[str] = set()
        self._hazed: dict[tuple, pygame.Surface] = {}
        self._cache: OrderedDict[tuple, pygame.Surface] = OrderedDict()
        self._shadows: dict[tuple[int, int], pygame.Surface] = {}
        self._dark: dict[tuple[int, int], pygame.Surface] = {}
        self._dark_src: list[pygame.Surface] = []
        # Sprites are painted per species, only for the animals that exist (start-up stays short).
        for f in world.fish:
            self.ensure(f.species)
        events = getattr(world, "events", None)
        if events is not None:
            events.on(E.ANIMAL_ADDED, lambda species_id, **_: self._on_added(species_id))

    def _on_added(self, species_id: str) -> None:
        sp = SPECIES_BY_ID.get(species_id)
        if sp is not None:
            self.ensure(sp)

    def ensure(self, sp: Species) -> None:
        """Make sure the frames of ``sp`` exist (painted once, then loaded from the disk cache)."""
        if sp.id in self._ready:
            return
        n_var = VARIANTS.get(sp.id, VARIANTS.get(sp.kind, 1))
        painted = cached_surfaces(f"creatures_{sp.id}", self.seed,
                                  lambda: self._paint(sp, self.seed, n_var))
        for v in range(n_var):
            frames = [painted[f"v{v}_f{i:02d}"] for i in range(N_FRAMES)]
            sets = {v: frames}
            if sp.id == "neon_tetra":
                sets = {k: [_neon_variant(s, k) if k != 1 else s for s in frames]
                        for k in (0, 1, 2, NIGHT_VARIANT)}
            for k, images in sets.items():
                self.base[sp.id, k, False] = images
                self.base[sp.id, k, True] = [pygame.transform.flip(s, True, False) for s in images]
        self._ready.add(sp.id)

    @staticmethod
    def _paint(sp: Species, seed: int, n_var: int) -> dict[str, pygame.Surface]:
        """Expensive numpy painting of every pose x animation frame of one species (disk-cached)."""
        noise = Noise(seed * 131 + sum(map(ord, sp.id)))
        length = sp.length_cm * C.PX_PER_CM * BASE_SCALE
        raw = [render_frame(sp, i, length, noise=noise, variant=v)
               for v in range(n_var) for i in range(N_FRAMES)]
        frames = _crop_centred(raw)           # one crop for all poses: the centre never jumps
        return {f"v{k // N_FRAMES}_f{k % N_FRAMES:02d}": fr for k, fr in enumerate(frames)}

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

    def get(self, f: Fish, light: float, haze: bool = True) -> Placed:
        """Return the cached, transformed sprite for an animal's current state."""
        sp = f.species
        if sp.id not in self._ready:
            self.ensure(sp)
        frame = int((f.swim_phase % TAU) / TAU * N_FRAMES) % N_FRAMES
        mirror = f.facing < 0
        sq_b = max(1, min(SQUASH_STEPS, round(abs(f.facing) * SQUASH_STEPS)))
        size_b = max(0, min(5, round((f.size - 0.85) / 0.27 * 5)))
        depth_b = max(0, min(3, int(f.depth * 4)))
        rot_max = ROT_MAX_SURFACE if sp.kind in SURFACE_KINDS else ROT_MAX
        deg = math.degrees(f.pitch)
        if sp.kind in SURFACE_KINDS:
            deg = (deg + 180.0) % 360.0 - 180.0          # any angle around the circle
        rot_b = max(-rot_max, min(rot_max, round(deg / ROT_STEP)))
        variant = _pose(f)
        night_b = max(0, min(NIGHT_STEPS, round((1.0 - min(1.0, light / 0.6)) * NIGHT_STEPS)))
        if sp.id == "neon_tetra":
            if light < 0.3:
                variant = NIGHT_VARIANT
            else:
                # Iridescence: the stripe brightness depends on the viewing angle.
                shimmer = 0.5 + 0.5 * math.sin(f.pitch * 7.0 + abs(f.facing) * 4.0 + f.id * 1.7)
                variant = min(2, int(shimmer * 3))

        scale = (0.85 + size_b * 0.054) * (0.78 + 0.27 * (depth_b / 3.0))
        if sp.habitat == "land":
            scale = 0.85 + size_b * 0.054            # no depth shrink for animals on the land
        if sp.kind == "shrimp":
            scale *= SHRIMP_BOOST
        squash = sq_b / SQUASH_STEPS
        hz_b = depth_b if haze else 3           # animals inside a cave get no depth haze
        key = (sp.id, variant, frame, mirror, sq_b, size_b, depth_b, rot_b, night_b, hz_b)
        surf = self._cache.get(key)
        if surf is None:
            surf = self._transform(self._depth_frame(sp.id, variant, mirror, frame, hz_b),
                                   scale / BASE_SCALE, squash, rot_b, mirror)
            if night_b:
                self._night(surf, night_b / NIGHT_STEPS)
            self._cache[key] = surf
            if len(self._cache) > MAX_CACHE:
                self._cache.popitem(last=False)
        else:
            self._cache.move_to_end(key)

        mouth, radius = None, 0.0
        if f.mouth_open > 0.15 and sp.id in ANATOMY and sp.kind == "fish":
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

    def darkened(self, surf: pygame.Surface, bucket: int) -> pygame.Surface:
        """``surf`` dimmed by ``bucket`` / CAVE_STEPS of the full cave darkening (cached)."""
        key = (id(surf), bucket)
        out = self._dark.get(key)
        if out is None:
            out = surf.copy()
            m = int(255 * (1.0 - CAVE_DARK * bucket / CAVE_STEPS))
            out.fill((m, m, m, 255), special_flags=pygame.BLEND_RGBA_MULT)
            self._dark[key] = out
            self._dark_src.append(surf)          # keep the source alive so id() stays unique
            if len(self._dark) > MAX_CACHE:
                self._dark.clear()
                self._dark_src.clear()
        return out

    @staticmethod
    def _no_haze(sid: str) -> bool:
        sp = SPECIES_BY_ID.get(sid)
        return sp is not None and sp.habitat == "land"

    @staticmethod
    def _night(surf: pygame.Surface, amount: float) -> None:
        """Dim a premultiplied sprite in place so animals are not brighter than the night scene."""
        mult = tuple(int(255 * (1.0 - amount * (1.0 - t))) for t in _NIGHT_TINT)
        surf.fill((*mult, 255), special_flags=pygame.BLEND_RGBA_MULT)

    def _depth_frame(self, sid: str, variant: int, mirror: bool, frame: int,
                     depth_b: int) -> pygame.Surface:
        """Base frame tinted toward the water colour for animals further back."""
        base = self.base[sid, variant, mirror][frame]
        if depth_b >= 3 or self._no_haze(sid):
            return base
        key = (sid, variant, mirror, frame, depth_b)
        img = self._hazed.get(key)
        if img is None:
            img = self._hazed[key] = base.copy()
            _haze(img, (3 - depth_b) * (0.05 if sid in ("cherry_shrimp", "amano_shrimp", "panda_cory") else 0.13))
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
