"""MIST: humid air above the water and condensation on the upper glass."""

from __future__ import annotations

import math

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z

from . import marine as M
from .profile import FRESH, Profile
from .state import FALL_HIT_X, RenderState
from .util import smoothstep, surface_rgba, value_noise

W = C.WIDTH
FOG = (168, 184, 182)
PREMUL = pygame.BLEND_PREMULTIPLIED
LEVELS = 8


def fog_sheet(rng: np.random.Generator, w: int, h: int, strength: float, fog: tuple = FOG) -> pygame.Surface:
    """Horizontally tileable wispy fog, soft towards top and bottom."""
    n = (value_noise(rng, h, w, h / 2.2, 170) * 0.62 + value_noise(rng, h, w, h / 5, 62) * 0.28
         + value_noise(rng, h, w, 9, 24) * 0.10)
    v = np.linspace(0, 1, h)[:, None]
    shape = np.sin(math.pi * v) ** 1.4
    alpha = smoothstep(n, 0.36, 0.82) * shape * strength
    alpha += rng.uniform(-0.5, 0.5, alpha.shape) * (alpha > 1)
    return surface_rgba(fog, alpha).premul_alpha()


def puff(rng: np.random.Generator, w: int, h: int, strength: float) -> pygame.Surface:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2))
    n = value_noise(rng, h, w, h / 3, w / 5)
    alpha = np.clip(1 - d, 0, 1) ** 1.6 * (0.4 + 1.2 * n) * strength
    return surface_rgba((196, 210, 208), alpha).premul_alpha()


def droplet(radius: float) -> pygame.Surface:
    """Tiny lens: dim body, dark upper edge, bright lower crescent and a glint."""
    s = 6
    n = int(math.ceil(radius * 2 + 2))
    big = n * s
    yy, xx = np.mgrid[0:big, 0:big].astype(np.float32)
    dx = (xx - (big - 1) / 2) / (radius * s)
    dy = (yy - (big - 1) / 2) / (radius * s)
    d = np.hypot(dx, dy)
    inside = 1.0 - smoothstep(d, 0.85, 1.05)
    low = smoothstep(dy, -0.1, 0.8)
    glint = np.exp(-(((dx + 0.3) / 0.25) ** 2 + ((dy + 0.35) / 0.22) ** 2))
    bright = np.clip(low * smoothstep(d, 0.3, 0.8) + glint, 0, 1)
    rgb = np.array([34.0, 46, 46]) * (1 - bright[:, :, None]) + np.array([212.0, 228, 228]) * bright[:, :, None]
    rim = smoothstep(d, 0.65, 0.95)
    alpha = inside * np.clip(26 + 60 * rim + 120 * bright, 0, 210)
    return pygame.transform.smoothscale(surface_rgba(rgb, alpha), (n, n))


def droplet_layer(rng: np.random.Generator, count: int, h: int, r_scale: float) -> pygame.Surface:
    surf = pygame.Surface((W, h), pygame.SRCALPHA)
    sprites = [droplet(0.8 + 0.45 * i) for i in range(6)]
    # Clusters, denser in the upper corners.
    centres = [(rng.uniform(0, W), abs(rng.normal(0, h * 0.34)) + 12) for _ in range(90)]
    centres += [(abs(rng.normal(0, 150)), abs(rng.normal(0, h * 0.4)) + 12) for _ in range(25)]
    centres += [(W - abs(rng.normal(0, 150)), abs(rng.normal(0, h * 0.4)) + 12) for _ in range(25)]
    for _ in range(count):
        cx, cy = centres[rng.integers(len(centres))]
        x, y = cx + rng.normal(0, 22), cy + rng.normal(0, 14)
        if y >= h - 6:
            continue
        k = int(min(5, rng.exponential(0.9) * r_scale))
        surf.blit(sprites[k], (x, y), special_flags=pygame.BLEND_RGBA_MAX)
    return surf.convert_alpha()


class Mist:
    z = Z.MIST

    @staticmethod
    def make(world, prof: Profile = FRESH) -> dict[str, pygame.Surface]:
        """Static textures: fog sheets, puffs at the waterfall, condensation (cached on disk)."""
        TOP = prof.top
        rng = np.random.default_rng(world.seed + 41)
        return {"sheet0": fog_sheet(rng, 960, 140, 42, prof.fog),
                "sheet1": fog_sheet(rng, 800, 72, 22 if prof.marine else 50, prof.fog),
                "puff0": puff(rng, 170, 90, 60), "puff1": puff(rng, 120, 62, 56),
                "thick": fog_sheet(rng, 960, TOP, 120, prof.fog),
                "drops": droplet_layer(rng, 950, 118, 1.0), "fresh": droplet_layer(rng, 2200, TOP - 8, 1.25)}

    def __init__(self, state: RenderState, world, assets: dict[str, pygame.Surface],
                 prof: Profile = FRESH) -> None:
        self.state = state
        self.top = TOP = prof.top
        self.marine = prof.marine
        self.local = M.LocalMist(assets) if prof.marine else None
        # (sheet, y, speed px/s)
        self.sheets = [(assets["sheet0"], 8, 3.5), (assets["sheet1"], TOP - 68, -6.5)]
        self.fall_puffs = [assets["puff0"], assets["puff1"]] if world.terrain.has_waterfall else []
        self.thick = [self._faded(assets["thick"], k, premultiplied=True) for k in range(1, LEVELS + 1)]
        self.drop_px = pygame.Surface((2, 4), pygame.SRCALPHA)
        self.drop_px.fill((214, 228, 228, 255))
        self.drops = assets["drops"].copy()
        self.drops.fill((255, 255, 255, 200), special_flags=pygame.BLEND_RGBA_MULT)
        self.drops.set_alpha(255, pygame.RLEACCEL)
        # Pre-faded copies: surface alpha on per-pixel alpha is several times slower to blit.
        self.fresh = []
        for k in range(1, LEVELS + 1):
            faded = self._faded(assets["fresh"], k)
            faded.set_alpha(255, pygame.RLEACCEL)
            self.fresh.append(faded)

    @staticmethod
    def _faded(surf: pygame.Surface, level: int, premultiplied: bool = False) -> pygame.Surface:
        """Copy at level / LEVELS opacity."""
        k = int(255 * level / LEVELS)
        out = surf.copy()
        out.fill((k, k, k, k) if premultiplied else (255, 255, 255, k), special_flags=pygame.BLEND_RGBA_MULT)
        return out

    def _scroll(self, screen, sheet: pygame.Surface, x: float, y: int) -> None:
        w = sheet.get_width()
        x0 = int(x % w) - w
        screen.blits([(sheet, (xx, y), None, PREMUL) for xx in range(x0, W, w) if xx + w > 0], False)

    def _spray(self, screen, t: float, boost: float) -> None:
        """A few fine droplets falling through the humid air after a MIST event."""
        a = int(min(1.0, boost * 1.4) * 150)
        self.drop_px.set_alpha(a)
        blits = []
        for i in range(18):
            x = (i * 211.7 + 37 * math.sin(i * 1.9)) % (W - 480) + 460
            speed = 38.0 + 22.0 * ((i * 7) % 5) / 4.0
            y = 20 + (t * speed + i * 53.0) % (self.top - 25.0)
            blits.append((self.drop_px, (x + 3 * math.sin(t * 0.8 + i), y)))
        screen.blits(blits, False)

    def _draw_marine(self, screen, t: float, boost: float) -> None:
        """Faint haze over the water, and soft white-blue clouds near the last MIST."""
        sheet, y, speed = self.sheets[1]
        self._scroll(screen, sheet, speed * t + 310, y)
        at = self.state.mist_at
        self.local.draw(screen, t, boost, at, self.top)
        if boost > 0.08:
            a = int(min(1.0, boost * 1.4) * 120)
            self.drop_px.set_alpha(a)
            blits = []
            for i in range(14):
                x = at[0] + 150.0 * math.sin(i * 2.3 + 0.4 * t) * (0.4 + (i % 4) / 4.0)
                y = 24 + (t * (36.0 + 5.0 * (i % 5)) + i * 41.0) % (self.top - 60.0)
                blits.append((self.drop_px, (x, y)))
            screen.blits(blits, False)

    def draw(self, screen, world) -> None:
        t = self.state.t
        boost = self.state.mist_boost
        TOP = self.top
        clip = screen.get_clip()
        screen.set_clip((0, 0, W, TOP - 1))
        if self.marine:
            self._draw_marine(screen, t, boost)
            screen.set_clip(clip)
            return
        for i, (sheet, y, speed) in enumerate(self.sheets):
            self._scroll(screen, sheet, speed * t + i * 310, y)
        for i, p in enumerate(self.fall_puffs):
            sway = math.sin(t * (0.4 + 0.23 * i) + i * 3)
            screen.blit(p, (FALL_HIT_X - p.get_width() / 2 + (-26 if i else 12) + 14 * sway,
                            TOP - p.get_height() + 16 - 8 * i), special_flags=PREMUL)
        if boost > 0.01:
            level = min(LEVELS, math.ceil(boost * LEVELS)) - 1
            self._scroll(screen, self.thick[level], 11.0 * t, 0)
        screen.blit(self.drops, (0, 0))
        if boost > 0.08:
            self._spray(screen, t, boost)
        if boost > 0.01:
            screen.blit(self.fresh[min(LEVELS, math.ceil(boost * 1.6 * LEVELS)) - 1], (0, 0))
        screen.set_clip(clip)
