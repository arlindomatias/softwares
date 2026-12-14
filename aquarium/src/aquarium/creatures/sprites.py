"""Procedural, cached creature sprites.

All artwork is generated once in ``build()``: every species gets a 12-frame
tail-beat cycle drawn at 3x resolution and smoothscaled down. Per animal we
only pick a frame, transform it (squash / pitch / size / depth haze), cache the
result in a small LRU and blit it, plus a handful of animated lines for
barbels, feelers, antennae and legs.

Nothing in this module mutates ``world``.
"""

from __future__ import annotations

import math
import random
from collections import OrderedDict
from dataclasses import dataclass

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core.species import SPECIES, Species
from aquarium.core.world import Fish

from .profiles import PROFILES, Profile, mix, scale_rgb

SS = 3                       # supersampling factor of the pre-rendered sprites
N_FRAMES = 12                # frames in the tail-beat cycle
TAU = 2.0 * math.pi
ROT_STEP = 6.0               # degrees per pitch bucket
MAX_CACHE = 3000

_WATER_HAZE = (26, 66, 72)   # teal-blue of the far water
_NIGHT_PALE = (158, 174, 184)


@dataclass
class Placed:
    """Final transformed sprite plus the mapping from body-local px to screen."""

    surf: pygame.Surface
    x: float                 # screen position of the body centre
    y: float
    scale_x: float           # screen px per local real px
    scale_y: float
    sign: float              # +1 facing right, -1 facing left
    cos: float               # cos/sin of the quantised pitch
    sin: float

    def map(self, dx: float, dy: float) -> tuple[float, float]:
        """Map an offset from the body centre (real px, snout at +x) to screen."""
        lx, ly = dx * self.scale_x * self.sign, dy * self.scale_y
        return (self.x + lx * self.cos - ly * self.sin,
                self.y + lx * self.sin + ly * self.cos)


def _tint(surf: pygame.Surface, color: tuple[int, int, int], alpha: int) -> None:
    """Blend a surface toward ``color`` in place, preserving its alpha channel."""
    if alpha <= 0:
        return
    a = alpha / 255.0
    arr = pygame.surfarray.pixels3d(surf)     # shape (w, h, 3), locked
    try:
        arr[:] = (arr * (1.0 - a) + np.asarray(color, dtype=np.float32) * a).astype(np.uint8)
    finally:
        del arr


class SpriteBook:
    """Builds all base frames at startup and lazily caches transformed sprites."""

    def __init__(self, world) -> None:
        rng = random.Random(world.seed + 44017)
        self.base: dict[str, list[list[pygame.Surface]]] = {}
        self.mirrored: dict[str, list[list[pygame.Surface]]] = {}
        for sp in SPECIES:
            prof = PROFILES[sp.id]
            variants: list[list[pygame.Surface]] = []
            mirrors: list[list[pygame.Surface]] = []
            for v in range(prof.variants):
                frames = [self._render(sp, prof, i, v, rng) for i in range(N_FRAMES)]
                variants.append(frames)
                mirrors.append([pygame.transform.flip(s, True, False) for s in frames])
            self.base[sp.id] = variants
            self.mirrored[sp.id] = mirrors
        self._cache: OrderedDict[tuple, pygame.Surface] = OrderedDict()
        self._shadows = self._build_shadows()

    # ------------------------------------------------------------- construction
    @staticmethod
    def _build_shadows() -> list[pygame.Surface]:
        out = []
        for w in (36, 52, 68, 86):
            h = max(9, w // 4)
            s = pygame.Surface((w + 14, h + 14), pygame.SRCALPHA)
            pygame.draw.ellipse(s, (26, 24, 20, 150), (7, 7, w, h))
            out.append(pygame.transform.gaussian_blur(s, 3))
        return out

    def shadow(self, fish: Fish, alpha: int) -> pygame.Surface:
        i = min(3, max(0, int((fish.length_px - 30) / 15)))
        s = self._shadows[i]
        s.set_alpha(max(0, min(255, alpha)))
        return s

    def _render(self, sp: Species, prof: Profile, frame: int, variant: int,
                rng: random.Random) -> pygame.Surface:
        """One frame of one species at real size, facing right, fully lit."""
        if sp.id == "cherry_shrimp":
            img = self._render_shrimp(sp, prof, frame, rng)
        else:
            img = self._render_fish(sp, prof, frame, variant, rng)
        return pygame.transform.smoothscale(img, (max(1, img.get_width() // SS),
                                                  max(1, img.get_height() // SS)))

    # ------------------------------------------------------------------- fish
    def _render_fish(self, sp: Species, prof: Profile, frame: int, variant: int,
                     rng: random.Random) -> pygame.Surface:
        phase = TAU * frame / N_FRAMES
        L = sp.length_cm * C.PX_PER_CM * SS
        H = L * sp.body_ratio
        cw, ch = int(L * 1.52), int(max(H * 3.0, L * 1.05))
        x0, cy = (cw - L) * 0.5, ch * 0.5
        half = H * 0.5
        amp = prof.amp * L
        back = sp.colors.get("back") or sp.colors.get("body") or (120, 112, 100)
        belly = sp.colors.get("belly") or back
        fin_col = sp.colors.get("fin", back)

        def cu(u: float) -> float:
            return x0 + u * L

        def half_at(u: float) -> float:
            u = min(1.0, max(0.0, u))
            if u <= prof.peak:
                t = u / prof.peak
                s = t * t * (3.0 - 2.0 * t)
                return (prof.peduncle + (1.0 - prof.peduncle) * s) * half
            t = (u - prof.peak) / (1.0 - prof.peak)
            s = t * t * (3.0 - 2.0 * t)
            return (1.0 - (1.0 - prof.snout) * s) * half

        def cy_at(u: float) -> float:
            u = min(1.0, max(0.0, u))
            return cy + amp * (1.0 - u) ** 1.4 * math.sin(phase - u * TAU * prof.waves)

        def pt(u: float, frac: float) -> tuple[int, int]:
            x = cu(u)
            y = cy_at(u) + frac * half_at(u)
            if frac > 0 and prof.flat_belly:
                y = min(y, cy + half * 0.96 + amp * 0.15)
            return int(round(x)), int(round(y))

        n = 48
        poly = [pt(i / n, -1.0) for i in range(n + 1)]
        poly += [pt(i / n, 1.0) for i in range(n, -1, -1)]

        # Body: white silhouette multiplied by a dorsal-to-ventral colour ramp.
        mask = pygame.Surface((cw, ch), pygame.SRCALPHA)
        pygame.draw.polygon(mask, (255, 255, 255, 255), poly)
        y_top, y_bot = cy - half - amp * 0.7, cy + half + amp * 0.7
        grad = np.empty((cw, ch, 3), dtype=np.uint8)
        for y in range(ch):
            t = min(1.0, max(0.0, (y - y_top) / (y_bot - y_top)))
            grad[:, y, :] = mix(back, belly, t)
        body = mask.copy()
        body.blit(pygame.surfarray.make_surface(grad), (0, 0),
                  special_flags=pygame.BLEND_MULT)

        img = pygame.Surface((cw, ch), pygame.SRCALPHA)
        self._draw_fins(img, sp, prof, pt, x0, L, half, fin_col)

        # Faint scale texture, restricted to the silhouette.
        alpha_mask = pygame.surfarray.array_alpha(body)
        scales = pygame.Surface((cw, ch), pygame.SRCALPHA)
        for ix in range(int(x0) + 2, int(x0 + L) - 2, 6):
            for iy in range(int(cy - half * 1.15), int(cy + half * 1.15), 5):
                if 0 <= ix < cw and 0 <= iy < ch and alpha_mask[ix, iy] > 80:
                    pygame.draw.ellipse(scales, (255, 255, 255, 20),
                                        (ix - 1, iy - 1, 3, 2))
        scales.set_alpha(85)
        img.blit(scales, (0, 0))
        img.blit(body, (0, 0))

        # Soft rim light along the back, like the tank lamp above.
        rim = pygame.Surface((cw, ch), pygame.SRCALPHA)
        pygame.draw.aalines(rim, scale_rgb(back, 1.5) + (130,), False,
                            [pt(i / n, -0.97) for i in range(n + 1)])
        img.blit(pygame.transform.gaussian_blur(rim, 2), (0, 0))

        self._draw_marking(img, sp, prof, pt, cu, half, cy, variant)

        # Gill cover and eye.
        gcol = scale_rgb(back, 0.60)
        pygame.draw.aaline(img, gcol + (80,), pt(prof.gill_u, -0.82),
                           pt(prof.gill_u - 0.025, 0.82))
        ex, ey = pt(prof.eye_u, prof.eye_y)
        r = max(3.4, 0.28 * half)
        eye = sp.colors.get("eye", (22, 22, 26))
        pygame.draw.ellipse(img, eye + (235,), (ex - r, ey - r, 2 * r, 2 * r))
        pygame.draw.ellipse(img, (168, 178, 182, 255),
                            (ex - r * 0.62, ey - r * 0.62, r * 1.24, r * 1.24))
        pygame.draw.ellipse(img, eye + (255,),
                            (ex - r * 0.33, ey - r * 0.33, r * 0.66, r * 0.66))
        pygame.draw.ellipse(img, (246, 248, 250, 255),
                            (ex - r * 0.42, ey - r * 0.58, r * 0.38, r * 0.38))
        return img

    def _draw_fins(self, img: pygame.Surface, sp: Species, prof: Profile, pt,
                   x0: float, body_len: float, half: float, fin_col) -> None:
        """Translucent dorsal / anal / caudal / pectoral fins with fine rays."""
        fins = pygame.Surface(img.get_size(), pygame.SRCALPHA)

        def web(u0: float, u1: float, height: float, top: bool, colour) -> None:
            sgn = -1.0 if top else 1.0
            pts = [pt(u0, sgn * 0.88),
                   pt(u0 + (u1 - u0) * 0.18, sgn * (1.0 + height * 1.55)),
                   pt(u1 - (u1 - u0) * 0.12, sgn * (1.0 + height * 1.85)),
                   pt(u1, sgn * 0.88)]
            pygame.draw.polygon(fins, colour + (255,), pts)
            ray = scale_rgb(colour, 0.72) + (255,)
            for k in range(1, 6):
                u = u0 + (u1 - u0) * k / 6.0
                pygame.draw.line(fins, ray, pt(u, sgn * 0.92),
                                 pt(u, sgn * (1.0 + height * 1.35)), 1)

        dcol = sp.colors.get("dorsal", fin_col) if sp.id == "panda_cory" else fin_col
        if prof.dorsal:
            web(*prof.dorsal, top=True, colour=dcol)
        if prof.anal:
            web(*prof.anal, top=False, colour=fin_col)

        cym = pt(0, 0)[1]
        tip = x0 - 0.21 * body_len
        if prof.caudal == "fork":
            tail = [pt(0, -0.52), (int(tip), int(cym - half * 1.18)),
                    (int(tip + 0.10 * body_len), int(cym)),
                    (int(tip), int(cym + half * 1.18)), pt(0, 0.52)]
        elif prof.caudal == "round":
            tail = [pt(0, -0.52), (int(tip), int(cym - half * 0.95)),
                    (int(tip - 0.02 * body_len), int(cym)),
                    (int(tip), int(cym + half * 0.95)), pt(0, 0.52)]
        else:
            tail = [pt(0, -0.52), (int(tip), int(cym - half * 0.9)),
                    (int(tip), int(cym + half * 0.9)), pt(0, 0.52)]
        pygame.draw.polygon(fins, fin_col + (255,), tail)
        for j in (-1, 0, 1):
            pygame.draw.line(fins, scale_rgb(fin_col, 0.74) + (255,),
                             (int(x0), int(cym)), (int(tip), int(cym + j * half * 0.85)), 1)

        px, py = pt(0.74, 0.12)
        pygame.draw.polygon(fins, fin_col + (255,),
                            [(px, py), (px - int(0.10 * body_len), py + int(half * 0.4)),
                             (px + int(0.02 * body_len), py + int(half * 0.62))])
        fins.set_alpha(prof.fin_alpha)
        img.blit(fins, (0, 0))

    def _draw_marking(self, img: pygame.Surface, sp: Species, prof: Profile, pt,
                      cu, half: float, cy: float, variant: int) -> None:
        """Species-specific flank pattern, painted over the shaded body."""
        cw, ch = img.get_size()
        w, h = cw, ch

        def overlay(surf: pygame.Surface, alpha: int, blur: int = 0) -> None:
            if blur:
                surf = pygame.transform.gaussian_blur(surf, blur)
            surf.set_alpha(alpha)
            img.blit(surf, (0, 0))

        mark = prof.markings
        if mark == "neon":
            col = sp.colors["stripe"]
            if variant == 0:
                col = scale_rgb(col, 0.62)
            elif variant == 2:
                col = scale_rgb(col, 1.30)
            us = [0.18 + i * 0.64 / 18 for i in range(19)]
            glow = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.polygon(glow, col + (255,),
                                [pt(u, -0.26) for u in us] + [pt(u, 0.46) for u in reversed(us)])
            overlay(glow, 86, blur=3)
            crisp = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.polygon(crisp, col + (255,),
                                [pt(u, -0.18) for u in us] + [pt(u, 0.36) for u in reversed(us)])
            overlay(crisp, 216)
            red = pygame.Surface((w, h), pygame.SRCALPHA)
            rus = [0.06 + i * 0.46 / 12 for i in range(13)]
            pygame.draw.polygon(red, sp.colors["red"] + (255,),
                                [pt(u, 0.16) for u in rus] + [pt(u, 0.90) for u in reversed(rus)])
            overlay(red, 205, blur=2)
        elif mark == "harlequin":
            wedge = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.polygon(wedge, sp.colors["patch"] + (250,),
                                [pt(0.68, -0.96), pt(0.64, 0.90), pt(0.06, 0.04)])
            img.blit(wedge, (0, 0))
        elif mark == "panda":
            cap = pygame.Surface((w, h), pygame.SRCALPHA)
            a, b = pt(0.71, -0.95), pt(0.95, 0.92)
            pygame.draw.ellipse(cap, sp.colors["mask"] + (250,),
                                (a[0], a[1], b[0] - a[0], b[1] - a[1]))
            s = pt(0.12, 0)
            pygame.draw.ellipse(cap, sp.colors["tailspot"] + (250,),
                                (s[0] - 0.055 * (b[0] - a[0]), s[1] - half * 0.85,
                                 0.11 * (b[0] - a[0]), half * 1.7))
            img.blit(cap, (0, 0))
            if prof.scutes:
                arm = pygame.Surface((w, h), pygame.SRCALPHA)
                for k in range(1, 9):
                    u = 0.16 + k * 0.075
                    pygame.draw.line(arm, (86, 66, 58, 60), pt(u, -0.72), pt(u, 0.72), 1)
                overlay(arm, 70)
        elif mark == "oto":
            stripe = pygame.Surface((w, h), pygame.SRCALPHA)
            us = [0.03 + i * 0.90 / 14 for i in range(15)]
            pygame.draw.polygon(stripe, sp.colors["stripe"] + (255,),
                                [pt(u, -0.16) for u in us] + [pt(u, 0.18) for u in reversed(us)])
            overlay(stripe, 178, blur=2)
            m = pt(0.965, 0.34)
            pygame.draw.ellipse(img, scale_rgb(sp.colors["belly"], 0.78) + (255,),
                                (m[0] - 0.05 * (cu(1) - cu(0)), m[1] - 0.16 * half,
                                 0.10 * (cu(1) - cu(0)), 0.32 * half))
        elif mark == "gourami":
            throat = pygame.Surface((w, h), pygame.SRCALPHA)
            t = pt(0.79, 0.52)
            pygame.draw.ellipse(throat, sp.colors["throat"] + (255,),
                                (t[0] - 0.14 * (cu(1) - cu(0)), t[1] - 0.38 * half,
                                 0.28 * (cu(1) - cu(0)), 0.76 * half))
            overlay(throat, 202, blur=2)

    # ----------------------------------------------------------------- shrimp
    def _render_shrimp(self, sp: Species, prof: Profile, frame: int,
                       rng: random.Random) -> pygame.Surface:
        """Side view of a cherry shrimp: carapace, curled segmented abdomen, fan."""
        phase = TAU * frame / N_FRAMES
        L = sp.length_cm * C.PX_PER_CM * SS
        H = L * sp.body_ratio
        cw, ch = int(L * 1.70), int(H * 3.5)
        x0, cy = (cw - L) * 0.5, ch * 0.5
        shell = sp.colors["shell"]
        body_col = sp.colors["body"]
        img = pygame.Surface((cw, ch), pygame.SRCALPHA)

        # Tail fan first, then abdomen segments back-to-front, then carapace.
        fan = pygame.Surface((cw, ch), pygame.SRCALPHA)
        tx, ty = x0 + 0.05 * L, cy + 0.10 * H
        for sgn in (-1, 1):
            pygame.draw.polygon(fan, body_col + (255,),
                                [(tx, ty), (tx - 0.14 * L, ty + sgn * 0.52 * H),
                                 (tx - 0.06 * L, ty + sgn * 0.10 * H)])
        fan.set_alpha(165)
        img.blit(fan, (0, 0))

        for i in range(4, -1, -1):
            u = 0.50 - i * 0.095
            rad = H * (0.38 - i * 0.038)
            y = cy + 0.20 * H * math.sin(u * 3.2 + phase * 0.30)
            x = x0 + u * L
            pygame.draw.ellipse(img, body_col + (238,),
                                (x - rad * 1.25, y - rad, rad * 2.5, rad * 2.0))
            pygame.draw.arc(img, scale_rgb(body_col, 0.62) + (110,),
                            (x - rad * 1.2, y - rad, rad * 2.4, rad * 2.0),
                            math.pi * 0.15, math.pi * 0.85, 1)
        # Lighter saddle on the dorsal abdomen.
        saddle = pygame.Surface((cw, ch), pygame.SRCALPHA)
        pygame.draw.ellipse(saddle, mix(shell, (250, 208, 196), 0.55) + (255,),
                            (x0 + 0.24 * L, cy - 0.52 * H, 0.31 * L, 0.42 * H))
        saddle.set_alpha(175)
        img.blit(saddle, (0, 0))

        # Cephalothorax and rostrum.
        pygame.draw.ellipse(img, shell + (232,),
                            (x0 + 0.51 * L, cy - 0.53 * H, 0.50 * L, 1.06 * H))
        pygame.draw.polygon(img, shell + (235,),
                            [(x0 + 0.98 * L, cy - 0.22 * H),
                             (x0 + 1.07 * L, cy - 0.36 * H),
                             (x0 + 0.99 * L, cy + 0.04 * H)])
        # Swimmerets under the abdomen.
        for i in range(4):
            u = 0.46 - i * 0.095
            y = cy + 0.20 * H * math.sin(u * 3.2 + phase * 0.30) + 0.36 * H
            pygame.draw.ellipse(img, sp.colors["legs"] + (150,),
                                (x0 + u * L - 0.035 * L, y - 0.06 * H,
                                 0.07 * L, 0.13 * H))
        # Stalked eye.
        ex, ey = x0 + 0.86 * L, cy - 0.30 * H
        pygame.draw.line(img, shell + (220,), (ex - 0.01 * L, cy - 0.16 * H),
                         (ex, ey + 0.06 * H), max(1, int(0.035 * H)))
        pygame.draw.ellipse(img, sp.colors["eye"] + (255,),
                            (ex - 0.13 * H, ey - 0.13 * H, 0.26 * H, 0.26 * H))
        pygame.draw.ellipse(img, (250, 250, 248, 255),
                            (ex - 0.09 * H, ey - 0.09 * H, 0.08 * H, 0.08 * H))
        return img

    # ----------------------------------------------------------------- lookup
    def get(self, f: Fish, light: float, extra_scale: float = 1.0) -> Placed:
        """Return a cached, transformed sprite placed at the animal's position."""
        sp, prof = f.species, PROFILES[f.species.id]
        frame = int((f.swim_phase % TAU) / TAU * N_FRAMES) % N_FRAMES
        mirror = f.facing < 0
        squash = min(1.0, max(0.15, abs(f.facing)))
        sq_b = max(1, min(6, round(squash * 6)))
        size_b = max(0, min(5, round((f.size - 0.85) / 0.27 * 5)))
        depth_b = max(0, min(3, int(f.depth * 4)))
        rot_b = max(-5, min(5, round(f.pitch / math.radians(ROT_STEP))))
        night = int(light < 0.3)
        if prof.variants > 1:
            shimmer = 0.5 + 0.5 * math.sin(f.pitch * 4.0 + f.facing * 1.3)
            variant = min(prof.variants - 1, int(shimmer * prof.variants))
        else:
            variant = 0

        key = (sp.id, frame, mirror, sq_b, size_b, depth_b, rot_b, night, variant)
        if extra_scale != 1.0:
            # Preview / close-up rendering: never pollute the live cache.
            surf = self._make_sprite(sp, prof, frame, mirror, sq_b, size_b,
                                     depth_b, rot_b, night, variant, extra_scale)
        else:
            surf = self._cache.get(key)
            if surf is None:
                surf = self._make_sprite(sp, prof, frame, mirror, sq_b, size_b,
                                         depth_b, rot_b, night, variant, extra_scale)
                self._cache[key] = surf
                self._cache.move_to_end(key)
                while len(self._cache) > MAX_CACHE:
                    self._cache.popitem(last=False)
            else:
                self._cache.move_to_end(key)

        ang = math.radians(rot_b * ROT_STEP)
        sy = (0.85 + size_b * 0.054) * (0.78 + 0.27 * (depth_b / 3.0)) * extra_scale
        sx = sy * sq_b / 6.0
        return Placed(surf, f.pos.x, f.pos.y, sx, sy,
                      -1.0 if mirror else 1.0, math.cos(ang), math.sin(ang))

    def _make_sprite(self, sp: Species, prof: Profile, frame: int, mirror: bool,
                     sq_b: int, size_b: int, depth_b: int, rot_b: int, night: int,
                     variant: int, extra_scale: float) -> pygame.Surface:
        book = self.mirrored[sp.id][variant][frame] if mirror else self.base[sp.id][variant][frame]
        sy = (0.85 + size_b * 0.054) * (0.78 + 0.27 * (depth_b / 3.0)) * extra_scale
        sx = sy * sq_b / 6.0
        size = (max(2, int(book.get_width() * sx)), max(2, int(book.get_height() * sy)))
        img = pygame.transform.smoothscale(book, size)
        if rot_b:
            img = pygame.transform.rotate(img, -rot_b * ROT_STEP)
        if depth_b < 3:
            _tint(img, _WATER_HAZE, int((3 - depth_b) * 36))
        if night and sp.id == "neon_tetra":
            _tint(img, _NIGHT_PALE, 92)
        return img


def draw_appendages(screen: pygame.Surface, f: Fish, p: Placed) -> None:
    """Animated thin details: barbels, feelers, antennae, legs, mouth."""
    sp, sid = f.species, f.species.id
    L, H = f.length_px, f.length_px * sp.body_ratio
    ph = f.swim_phase

    if sid == "panda_cory":
        col = (78, 62, 50)
        for k in range(4):
            a = p.map((0.40 + 0.02 * k) * L, (0.02 + 0.11 * k) * H)
            b = p.map((0.55 + 0.035 * k) * L,
                      (0.12 + 0.16 * k) * H + 0.06 * H * math.sin(ph * 2.2 + k * 1.7))
            pygame.draw.line(screen, col, a, b, 1)

    elif sid == "honey_gourami":
        col = sp.colors.get("feeler", (228, 196, 140))
        col = tuple(int(c * 0.80) for c in col)
        for k in range(2):
            pts = [p.map((0.20 + 0.10 * k - j * 0.10) * L,
                         (0.30 + 0.05 * k) * H + j * 0.24 * H
                         + 0.10 * H * math.sin(ph * 1.3 + j * 0.8 + k))
                   for j in range(5)]
            pygame.draw.aalines(screen, col, False, pts)

    elif sid == "cherry_shrimp":
        speed = min(1.0, f.vel.length() / 18.0) if f.vel else 0.0
        leg = tuple(int(c * 0.72) for c in sp.colors["legs"])
        for i in range(5):
            dx = (0.44 - i * 0.11) * L
            sw = 0.16 * H * math.sin(ph * 3.0 + i * 1.1) * speed
            a = p.map(dx, 0.34 * H)
            b = p.map(dx - 0.04 * L + sw * 0.3, 0.34 * H + 0.32 * H + sw)
            pygame.draw.line(screen, leg, a, b, 1)
        for i in range(4):
            dx = (0.44 - i * 0.10) * L
            a = p.map(dx, 0.34 * H + 0.10 * H * math.sin(ph * 3.0 + i * 0.9) * speed)
            b = p.map(dx - 0.05 * L, 0.50 * H)
            pygame.draw.line(screen, leg, a, b, 1)
        ant = tuple(int(c * 0.78) for c in sp.colors["shell"])
        for k in range(2):
            pts = [p.map((0.50 + j * 0.18) * L,
                         (-0.12 + 0.08 * k) * H + 0.22 * H * math.sin(ph * 0.8 + j * 0.7 + k * 2.0)
                         - j * 0.03 * H)
                   for j in range(5)]
            pygame.draw.aalines(screen, ant, False, pts)

    if sp.kind == "fish" and f.mouth_open > 0.12:
        mx, my = p.map(0.51 * L, 0.02 * H)
        r = max(1, int(0.07 * H * f.mouth_open) + 1)
        pygame.draw.ellipse(screen, (48, 38, 36),
                            (mx - r, my - max(1, r // 2), 2 * r, max(2, r)))
