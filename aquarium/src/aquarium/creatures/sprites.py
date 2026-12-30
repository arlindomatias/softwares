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
from aquarium.core import life
from aquarium.core.species import SPECIES_BY_ID, Species
from aquarium.core.world import Fish

from . import fish_m2  # noqa: F401  (registers betta, ram and pencilfish)
from . import fish_marine  # noqa: F401  (registers the four reef fish)
from . import fish_shop  # noqa: F401  (registers glass catfish, Java loach and goldstripe rasbora)
from .crab import render_crab
from .fish import ANATOMY, render_fish
from .frog import render_frog
from .paint import Noise
from .shrimp import _BOT as _SHRIMP_BOT, render_shrimp
from .snail import render_snail
from .snail_marine import render_trochus
from .star import render_star

N_FRAMES = 12
BASE_SCALE = 1.4             # base sprites are this much larger than adult size
SUPERSAMPLE = 2
TAU = 2.0 * math.pi
ROT_STEP = 5.0               # degrees per pitch bucket
ROT_MAX = 13                 # +- buckets (65 degrees)
ROT_MAX_SURFACE = 36         # snails, crabs and frogs may sit on walls and ceilings (+- 180 degrees)
VARIANTS = {"crab": 2, "frog": 3, "betta": 2}   # extra poses: crab claws raised; frog hop / tongue; betta flared
SURFACE_KINDS = ("snail", "crab", "frog", "star")
FINE_TURN = {"star": 1.0}    # degrees: a big, slowly turning animal must not turn in jumps
SQUASH_STEPS = 8
MAX_CACHE = 3000
NIGHT_VARIANT = 3            # neon tetra only
_WATER_HAZE = (28, 68, 76)   # teal-blue of the far water
_MARINE_HAZE = (46, 92, 150)  # clear blue water of the reef tank
_MARINE_HAZE_STEP = 0.032     # per depth step: back fish are only slightly cooler
SHRIMP_BOOST = 1.15         # drawn this much larger than the species length (sprite incl. antennae must stay < 2.2 x length)
CAVE_DARK = 0.35             # darkening of an animal deep inside a cave
CAVE_STEPS = 5
NIGHT_STEPS = 3              # dimming buckets between lamp on and fully dark
_NIGHT_TINT = (0.46, 0.52, 0.66)   # RGB multiplier at full dark (dim and bluish)
SIZE0 = 0.15                 # smallest drawn scale (a newborn is life.BIRTH_SIZE x individual size)
SIZE_RATIO = 1.06            # scale buckets are geometric: the steps stay finest where the animals are small
SIZE_BUCKETS = 40
BABY_GROWTH = 0.5            # below this growth an animal is drawn see-through with a big eye
DECAY_STEPS = 4
_PALE = (206, 210, 204)      # colour that sick, old and dead animals fade toward
_EGGS = {"shrimp": ((176, 190, 70), (226, 232, 138)), "crab": ((206, 112, 52), (240, 176, 110))}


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
        if sp.id == "trochus_snail":
            return render_trochus(sp, frame, N_FRAMES, out_len, ss, noise)
        return render_snail(sp, frame, N_FRAMES, out_len, ss, noise)
    if sp.kind == "crab":
        return render_crab(sp, frame, N_FRAMES, out_len, ss, noise, variant)
    if sp.kind == "star":
        return render_star(sp, frame, N_FRAMES, out_len, ss, noise)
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


def _haze(surf: pygame.Surface, amount: float, colour=_WATER_HAZE) -> None:
    """Blend a premultiplied surface toward the far-water colour in place."""
    keep = int(256 * (1.0 - amount))
    add = np.array([int(c * amount) for c in colour], dtype=np.uint16)
    rgb = pygame.surfarray.pixels3d(surf)
    alpha = pygame.surfarray.pixels_alpha(surf)
    rgb[:] = (rgb * np.uint16(keep) + alpha[..., None] * add) >> 8
    del rgb, alpha


_NORMAL = (0, False, 0, False)   # look of a healthy adult: (condition, old, -, baby)


def _look(f: Fish) -> tuple:
    """Hashable summary of how an animal looks beyond its pose: ("dead", belly_up, decay_step, False)
    or (condition 0 well / 1 sick / 2 very sick, old, 0, baby)."""
    if not f.alive:
        step = max(0, min(DECAY_STEPS - 1, int(f.decay * DECAY_STEPS)))
        return ("dead", f.species.kind == "fish" and f.id % 3 != 0, step, False)
    cond = 0 if f.health >= life.SICK else (1 if f.health >= 0.25 else 2)
    return (cond, f.stage == "old", 0, f.growth < BABY_GROWTH)


def _vscale(look: tuple) -> float:
    """Sick animals are thinner (clamped fins, hollow belly)."""
    return (1.0, 0.94, 0.88)[look[0]] if look[0] != "dead" else 1.0


def _tone_of(look: tuple) -> tuple[float, float, float, float] | None:
    """(desaturation, lift toward pale, brightness, opacity) or None when nothing changes."""
    if look[0] == "dead":
        d = look[2]
        return (0.72, 0.34 + 0.05 * d, 1.0, 1.0 - 0.14 * d)
    cond, old, _, baby = look
    desat = 0.16 * old + (0.0, 0.42, 0.62)[cond]
    lift = 0.07 * old + (0.0, 0.10, 0.18)[cond]
    bright = 1.0 - (0.0, 0.05, 0.09)[cond]
    opacity = 0.84 if baby else 1.0
    if desat == lift == 0.0 and bright == opacity == 1.0:
        return None
    return (desat, lift, bright, opacity)


def _tone(surf: pygame.Surface, desat: float, lift: float, bright: float, opacity: float) -> None:
    """Fade a premultiplied sprite in place toward grey and pale; ``opacity`` makes it see-through."""
    rgb = pygame.surfarray.pixels3d(surf)
    alpha = pygame.surfarray.pixels_alpha(surf)
    a = alpha[..., None].astype(np.float32)
    col = rgb.astype(np.float32)
    grey = col @ np.array((0.30, 0.59, 0.11), dtype=np.float32)
    col += (grey[..., None] - col) * desat
    col += (a / 255.0 * np.array(_PALE, dtype=np.float32) - col) * lift
    col *= bright * opacity
    a = a * opacity
    rgb[:] = np.minimum(col, a).astype(np.uint8)
    alpha[:] = a[..., 0].astype(np.uint8)
    del rgb, alpha


Dot = tuple[float, float, float, tuple[int, int, int]]


def _egg_dots(sp: Species, img: pygame.Surface, lx: float, ly: float, sign: float) -> list[Dot]:
    """A cluster of eggs under the abdomen (shrimp) or the rear edge of the shell (crab)."""
    base, light = _EGGS[sp.kind]
    w, h = img.get_size()
    out: list[Dot] = []
    r = (0.026 if sp.kind == "shrimp" else 0.030) * ly
    for i in range(13):
        row, col = divmod(i, 6)
        if sp.kind == "shrimp":
            u = 0.17 + col * 0.058 + row * 0.027
            y = float(np.interp(u, [p[0] for p in _SHRIMP_BOT], [p[1] for p in _SHRIMP_BOT])) + 0.040 + row * 0.034
            y += 0.006 * math.sin(i * 2.3)
        else:
            u = 0.30 + col * 0.080 + row * 0.04
            y = 0.205 + row * 0.050 + 0.008 * math.sin(i * 2.3)
        out.append((w / 2 + sign * (u - 0.5) * lx, h / 2 + y * ly, r * (0.9 + 0.2 * ((i * 7) % 5) / 4), base))
        out.append((w / 2 + sign * (u - 0.5) * lx - r * 0.3, h / 2 + y * ly - r * 0.3, r * 0.38, light))
    return out


def _eye_dots(sp: Species, img: pygame.Surface, lx: float, ly: float, sign: float, look: tuple) -> list[Dot]:
    """Newborns get a big dark eye; a dead fish a milky one."""
    an = ANATOMY[sp.id]
    w, h = img.get_size()
    x, y = w / 2 + sign * (an.eye[0] - 0.5) * lx, h / 2 + an.eye[1] * ly
    r = an.eye_r * abs(ly)
    if look[0] == "dead":
        return [(x, y, r * 0.62, (112, 120, 122)), (x, y, r * 0.30, (78, 86, 90))]
    return [(x, y, max(1.0, r * 1.7), (28, 28, 34)), (x - r * 0.4, y - r * 0.5, max(0.4, r * 0.5), (236, 238, 238))]


def _paint_dots(img: pygame.Surface, dots: list[Dot], ss: int = 4) -> None:
    """Anti-aliased discs on a premultiplied sprite (drawn large, averaged down, blitted premultiplied)."""
    w, h = img.get_size()
    big = pygame.Surface((w * ss, h * ss), pygame.SRCALPHA)
    for x, y, r, col in dots:
        pygame.draw.circle(big, (*col, 255), (x * ss, y * ss), max(1.0, r * ss))
    img.blit(pygame.transform.smoothscale(big, (w, h)), (0, 0), special_flags=pygame.BLEND_PREMULTIPLIED)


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
        alive = f.alive
        frame = int((f.swim_phase % TAU) / TAU * N_FRAMES) % N_FRAMES if alive else (f.id * 5) % N_FRAMES
        mirror = f.facing < 0
        sq_b = max(1, min(SQUASH_STEPS, round(abs(f.facing) * SQUASH_STEPS)))
        size_b = max(0, min(SIZE_BUCKETS, round(math.log(max(f.scale, 1e-3) / SIZE0) / math.log(SIZE_RATIO))))
        body = SIZE0 * SIZE_RATIO ** size_b                 # drawn size relative to the species length
        depth_b = max(0, min(3, int(f.depth * 4)))
        rot_max = ROT_MAX_SURFACE if sp.kind in SURFACE_KINDS else ROT_MAX
        deg = math.degrees(f.pitch)
        if sp.kind in SURFACE_KINDS:
            deg = (deg + 180.0) % 360.0 - 180.0          # any angle around the circle
        rot_b = max(-rot_max, min(rot_max, round(deg / ROT_STEP)))
        if sp.kind in FINE_TURN:
            rot_b = round(deg / FINE_TURN[sp.kind]) * FINE_TURN[sp.kind] / ROT_STEP
        variant = _pose(f) if alive else 0
        night_b = max(0, min(NIGHT_STEPS, round((1.0 - min(1.0, light / 0.6)) * NIGHT_STEPS)))
        if sp.id == "neon_tetra":
            if light < 0.3:
                variant = NIGHT_VARIANT
            elif not alive:
                variant = 1
            else:
                # Iridescence: the stripe brightness depends on the viewing angle.
                shimmer = 0.5 + 0.5 * math.sin(f.pitch * 7.0 + abs(f.facing) * 4.0 + f.id * 1.7)
                variant = min(2, int(shimmer * 3))
        look = _look(f)
        eggs = 1 if f.eggs > 0 and alive and sp.kind in _EGGS else 0

        scale = body * (0.78 + 0.27 * (depth_b / 3.0))
        if sp.habitat == "land":
            scale = body                                 # no depth shrink for animals on the land
        if sp.kind == "shrimp":
            scale *= SHRIMP_BOOST
        squash = sq_b / SQUASH_STEPS
        hz_b = depth_b if haze else 3           # animals inside a cave get no depth haze
        key = (sp.id, variant, frame, mirror, sq_b, size_b, depth_b, rot_b, night_b, hz_b, look, eggs)
        surf = self._cache.get(key)
        if surf is None:
            surf = self._transform(self._depth_frame(sp.id, variant, mirror, frame, hz_b),
                                   scale / BASE_SCALE, squash, rot_b, mirror, sp, scale, look, eggs)
            if night_b:
                self._night(surf, night_b / NIGHT_STEPS)
            self._cache[key] = surf
            if len(self._cache) > MAX_CACHE:
                self._cache.popitem(last=False)
        else:
            self._cache.move_to_end(key)

        mouth, radius = None, 0.0
        if alive and f.mouth_open > 0.15 and sp.id in ANATOMY and sp.kind == "fish":
            an = ANATOMY[sp.id]
            L = sp.length_cm * C.PX_PER_CM * scale  # (scale already includes SHRIMP_BOOST)
            sign = -1.0 if mirror else 1.0
            mu, my = an.mouth[0]
            lx, ly = (mu - 0.528) * L * squash * sign, (my + 0.006) * L * _vscale(look)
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
            sp = SPECIES_BY_ID.get(sid)
            if sp is not None and sp.tank_id == "saltwater":
                _haze(img, (3 - depth_b) * _MARINE_HAZE_STEP, _MARINE_HAZE)
            else:
                _haze(img, (3 - depth_b) * (0.05 if sid in ("cherry_shrimp", "amano_shrimp", "panda_cory") else 0.13))
        return img

    @staticmethod
    def _transform(base: pygame.Surface, scale: float, squash: float, rot_b: int, mirror: bool,
                   sp: Species | None = None, length: float = 0.0, look: tuple = _NORMAL,
                   eggs: int = 0) -> pygame.Surface:
        """Scale, then condition (eggs, health, age, death), then pitch. ``length`` = species length x scale."""
        vs = _vscale(look)
        size = (max(2, round(base.get_width() * scale * squash)),
                max(2, round(base.get_height() * scale * vs)))
        img = pygame.transform.smoothscale(base, size)
        if sp is not None:
            ls = sp.length_cm * C.PX_PER_CM * length          # body length in px at this size
            lx, ly = ls * squash, ls * vs
            sign = -1.0 if mirror else 1.0
            up = look[0] == "dead" and look[1]
            if up:
                img = pygame.transform.flip(img, False, True)             # belly up
            eyes = sp.kind == "fish" and sp.id in ANATOMY
            if eyes and look[0] == "dead":            # before the tone: the eye fades with the body
                _paint_dots(img, _eye_dots(sp, img, lx, -ly if up else ly, sign, look))
            tone = _tone_of(look)
            if tone is not None:
                _tone(img, *tone)
            dots = []
            if eggs and sp.kind in _EGGS:
                dots += _egg_dots(sp, img, lx, ly, sign)
            if eyes and look[3]:
                dots += _eye_dots(sp, img, lx, ly, sign, look)
            if dots:
                _paint_dots(img, dots)
        if rot_b:
            # Positive pitch is nose down: clockwise facing right, counter-clockwise facing left.
            img = pygame.transform.rotozoom(img, (rot_b if mirror else -rot_b) * ROT_STEP, 1.0)
        return img
