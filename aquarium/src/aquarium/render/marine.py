"""Marine-only render pieces: charcoal wall with lamps, actinic wash, shaft mask, local mist."""

from __future__ import annotations

import math

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z

from .util import smoothstep, surface_rgb, surface_rgba, value_noise

W, H = C.WIDTH, C.HEIGHT
LENS = {"w": (236, 242, 255), "b": (70, 110, 255), "m": (236, 70, 206)}
LENS_ORDER = ("wbmw", "bwmb", "wmbw", "mbwm")
POD_W, POD_TOP = 90, 7      # pod width, and the top edge above the lamp centre


def _lamp_field(lamps, h: int, sx: float = 190.0, sy: float = 170.0, y0: float = 0.0) -> np.ndarray:
    """0..1 glow of the lamp pods, (h, W)."""
    yy, xx = np.mgrid[0:h, 0:W].astype(np.float32)
    f = np.zeros((h, W), np.float32)
    for x, _ in lamps:
        f = np.maximum(f, np.exp(-(((xx - x) / sx) ** 2 + ((yy - y0) / sy) ** 2)))
    return f


def _lens_xy(x: float, y: float):
    return [(x + dx, y + 5.5) for dx in (-30, -10, 10, 30)]


def _fixtures(lamps) -> pygame.Surface:
    """Rail, cables and slim black pods (lenses switched off), drawn 3x and smoothed. (W, 110) RGBA."""
    s = 3
    surf = pygame.Surface((W * s, 110 * s), pygame.SRCALPHA)

    def P(pts):
        return [(x * s, y * s) for x, y in pts]

    xs = [x for x, _ in lamps]
    ry = lamps[0][1] - 6
    pygame.draw.line(surf, (8, 8, 11, 255), (int((min(xs) - 70) * s), ry * s), (int((max(xs) + 70) * s), ry * s), 3 * s)
    pygame.draw.line(surf, (46, 46, 58, 255), (int((min(xs) - 70) * s), (ry - 1) * s),
                     (int((max(xs) + 70) * s), (ry - 1) * s), s)
    for n, (x, y) in enumerate(lamps):
        top = y - POD_TOP
        for cx in (x - 34, x + 34):   # two thin cables up to the top edge
            pygame.draw.line(surf, (12, 12, 16, 255), (cx * s, 0), ((cx + 0.6) * s, top * s), max(1, s // 2 + 1))
            pygame.draw.line(surf, (60, 60, 76, 150), ((cx - 0.5) * s, 0), ((cx - 0.5) * s, top * s), 1)
        # Body: slightly wider at the bottom (seen from below), then the lens plate.
        pygame.draw.polygon(surf, (11, 11, 15, 255), P([(x - 41, top), (x + 41, top), (x + 45, top + 10), (x - 45, top + 10)]))
        pygame.draw.polygon(surf, (24, 24, 31, 255), P([(x - 41, top), (x + 41, top), (x + 41.6, top + 2.6), (x - 41.6, top + 2.6)]))
        pygame.draw.line(surf, (88, 90, 112, 255), ((x - 39) * s, (top + 0.4) * s), ((x + 39) * s, (top + 0.4) * s), s)
        pygame.draw.polygon(surf, (5, 5, 8, 255), P([(x - 45, top + 10), (x + 45, top + 10), (x + 42, top + 14), (x - 42, top + 14)]))
        for vx in range(12, 38, 5):   # vents
            pygame.draw.line(surf, (4, 4, 6, 255), ((x + vx) * s, (top + 3.6) * s), ((x + vx) * s, (top + 7.4) * s), s)
        pygame.draw.line(surf, (40, 40, 52, 255), ((x - 44) * s, (top + 10) * s), ((x - 41) * s, (top + 14) * s), s)
        for lx, ly in _lens_xy(x, top + 6):   # dark lenses
            pygame.draw.ellipse(surf, (34, 38, 52, 255), ((lx - 4.4) * s, (ly - 2.4) * s, 8.8 * s, 4.8 * s))
            pygame.draw.ellipse(surf, (16, 18, 26, 255), ((lx - 3.4) * s, (ly - 1.8) * s, 6.8 * s, 3.6 * s))
            pygame.draw.line(surf, (92, 100, 130, 200), ((lx - 2.4) * s, (ly - 1.2) * s), ((lx + 0.6) * s, (ly - 1.5) * s), s)
    return pygame.transform.smoothscale(surf, (W, 110))


def make_wall(seed: int, top: int, lamps) -> pygame.Surface:
    """Charcoal painted block wall seen above the water, with the hanging lamp pods."""
    rng = np.random.default_rng(seed + 311)
    h = top + 4
    base = np.empty((h, W, 3), np.float32)
    base[:] = (30.0, 32.0, 38.0)
    # Blocks: staggered courses, a little different in tone, soft darker joints.
    bh, bw = 62, 150
    tone = np.ones((h, W), np.float32)
    joint = np.zeros((h, W), np.float32)
    for row, y in enumerate(range(0, h, bh)):
        off = (row % 2) * bw // 2
        joint[y:y + 2] = 1.0
        for x in range(-off, W, bw):
            tone[y:y + bh, max(0, x):max(0, x + bw)] = 1.0 + rng.uniform(-0.05, 0.05)
            joint[y:y + bh, max(0, x):max(0, x + 2)] = 1.0
    joint = np.asarray(pygame.surfarray.array_red(pygame.transform.box_blur(
        surface_rgb(np.repeat(joint[:, :, None] * 255.0, 3, axis=2)), 1))).T.astype(np.float32) / 255.0
    paint = value_noise(rng, h, W, 46, 52) * 0.6 + value_noise(rng, h, W, 11, 14) * 0.4
    k = tone * (1.0 + (paint - 0.5) * 0.11) * (1.0 - 0.16 * joint)
    base *= k[:, :, None]
    base += rng.uniform(-1.1, 1.1, (h, W, 1))
    # Darker towards the waterline.
    base *= (1.0 - 0.10 * smoothstep(np.arange(h, dtype=np.float32), top * 0.5, top))[:, None, None]
    surf = surface_rgb(base)
    surf.blit(_fixtures(lamps), (0, 0))
    return surf


def glow_rect(top: int, lamps) -> tuple[int, int, int, int]:
    x0 = max(0, int(min(x for x, _ in lamps)) - 160)
    x1 = min(W, int(max(x for x, _ in lamps)) + 160)
    y0 = int(min(y for _, y in lamps)) - 10
    return x0, y0, x1, top


def make_lampglow(top: int, lamps) -> tuple[pygame.Surface, tuple[int, int]]:
    """Light of the lamps at full power: violet cones on the wall and the lens glows (additive).
    Returns the surface and its position."""
    x0, y0, x1, y1 = glow_rect(top, lamps)
    w, h = x1 - x0, y1 - y0
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rng = np.random.default_rng(77)
    rgb = np.zeros((h, w, 3), np.float32)
    for n, (lx, ly) in enumerate(lamps):
        cx, cy = lx - x0, ly + 8 - y0
        v = np.clip((yy - cy) / max(1.0, (y1 - 6) - (ly + 8)), 0.0, 1.0)
        half = 38.0 + 118.0 * v
        u = (xx - cx) / half
        cone = np.exp(-u * u * 2.0) * smoothstep(v, 0.0, 0.07) * (1.0 - smoothstep(v, 0.3, 1.0)) ** 1.2
        cone *= (yy > cy)
        rgb += cone[:, :, None] * np.array([46.0, 30, 104])
        # Lens glows, tinted by lens colour.
        for ch, (px, py) in zip(LENS_ORDER[n % 4], _lens_xy(lx, ly - POD_TOP + 6)):
            d = np.hypot(xx - (px - x0), yy - (py - y0))
            g = np.exp(-(d / 15.0) ** 2) * 0.55 + np.exp(-(d / 5.0) ** 2) * 0.55 + np.exp(-(d / 2.0) ** 2) * 0.9
            rgb += g[:, :, None] * (np.array(LENS[ch], np.float32) / 255.0) * np.array([150.0, 150, 150])
    rgb = np.clip(rgb, 0, 255)
    rgb += rng.uniform(0.0, 1.0, (h, w, 1)) * (rgb.max(axis=2, keepdims=True) > 0.5)
    return surface_rgb(rgb), (x0, y0)


class LampGlow:
    """Lamps switched by the tank light: cones and lens glow, drawn after the night multiply."""

    LEVELS = 16
    z = Z.LIGHTING + 1

    def __init__(self, assets: dict[str, pygame.Surface], pos: tuple[int, int]) -> None:
        self.pos = pos
        base = assets["lampglow"]
        self.levels = []
        for i in range(self.LEVELS):
            k = int(255 * (i + 1) / self.LEVELS)
            s = base.copy()
            s.fill((k, k, k), special_flags=pygame.BLEND_MULT)
            self.levels.append(s)

    def draw(self, screen, world) -> None:
        i = int(min(max(world.light, 0.0), 1.0) * self.LEVELS + 0.5) - 1
        if i >= 0:
            screen.blit(self.levels[min(i, self.LEVELS - 1)], self.pos, special_flags=pygame.BLEND_ADD)


class Wall:
    """Opaque air-side wall of the marine tank, just over the backdrop."""

    z = Z.BACKDROP + 1

    def __init__(self, assets: dict[str, pygame.Surface], top: int) -> None:
        self.surf = assets["wall"]
        self.top = top

    def draw(self, screen, world) -> None:
        screen.blit(self.surf, (0, 0))


def make_actinic(top: int, terrain, lamps) -> pygame.Surface:
    """Blue-violet additive wash over the upper two thirds of the water, strongest under the lamps."""
    h = int((H - top) * 0.68)
    f = _lamp_field(lamps, h, 230.0, 260.0, -20.0)
    v = 1.0 - 0.6 * smoothstep(np.arange(h, dtype=np.float32), 0.0, float(h))
    a = (0.45 + 0.55 * f) * v[:, None]
    if terrain is not None:   # opaque rock keeps its pale colour
        solid = (pygame.surfarray.array_red(terrain.solid_surface)[:, top:top + h] > 0).T
        sm = surface_rgb(np.repeat(np.where(solid, 255.0, 0.0)[:, :, None], 3, axis=2))
        sm = pygame.transform.box_blur(sm, 5)
        a = a * (1.0 - 0.6 * pygame.surfarray.array_red(sm).T.astype(np.float32) / 255.0)
    rgb = a[:, :, None] * np.array([13.0, 5, 34])
    rgb += np.random.default_rng(5).uniform(0.0, 0.8, (h, W, 1))
    return surface_rgb(rgb)


def shaft_mask(terrain, rect: pygame.Rect) -> pygame.Surface:
    """Grey multiply mask for the light shafts: 255 in open water, about 60 % over solid terrain, soft edge."""
    solid = pygame.surfarray.array_red(terrain.solid_surface)[rect.x:rect.right, rect.y:rect.bottom] > 0
    grey = np.where(solid, 150.0, 255.0).astype(np.float32).T
    m = surface_rgb(np.repeat(grey[:, :, None], 3, axis=2))
    return pygame.transform.gaussian_blur(m, 8) if hasattr(pygame.transform, "gaussian_blur") \
        else pygame.transform.box_blur(m, 8)


def make_mist(seed: int, fog: tuple) -> dict[str, pygame.Surface]:
    """White-blue soft clouds for the localized marine mist."""
    rng = np.random.default_rng(seed + 59)
    out = {}
    for k, (w, h) in enumerate(((300, 150), (240, 120), (200, 100))):
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        d = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2))
        n = value_noise(rng, h, w, h / 3, w / 5)
        alpha = np.clip(1 - d, 0, 1) ** 1.8 * (0.5 + 0.9 * n) * 105.0
        out[f"mpuff{k}"] = surface_rgba(fog, alpha).premul_alpha()
    return out


def dusk_air(top: int) -> np.ndarray:
    """(H/4 x W/4 friendly) vertical weight 0..1 of the warm dusk tint: the air band only."""
    y = np.arange(H, dtype=np.float32)
    return 1.0 - smoothstep(y, top * 0.55, top + 14.0)


class LocalMist:
    """A few soft white-blue clouds around the last MIST position."""

    LEVELS = 8

    def __init__(self, assets: dict[str, pygame.Surface]) -> None:
        self.levels = []
        for i in range(self.LEVELS):
            k = int(255 * (i + 1) / self.LEVELS)
            row = []
            for n in range(3):
                s = assets[f"mpuff{n}"].copy()
                s.fill((k, k, k, k), special_flags=pygame.BLEND_RGBA_MULT)
                row.append(s)
            self.levels.append(row)

    def draw(self, screen, t: float, boost: float, at: tuple[float, float], top: int) -> None:
        if boost < 0.02:
            return
        row = self.levels[min(self.LEVELS - 1, int(boost * self.LEVELS))]
        ax = min(max(at[0], 160.0), W - 160.0)
        ay = min(max(at[1], 60.0), top - 50.0)
        blits = []
        for i, s in enumerate(row):
            sway = math.sin(t * (0.3 + 0.17 * i) + i * 2.1)
            blits.append((s, (ax - s.get_width() / 2 + (i - 1) * 90 + 26 * sway,
                              ay - s.get_height() / 2 + 14 * math.cos(t * 0.25 + i)),
                          None, pygame.BLEND_PREMULTIPLIED))
        screen.blits(blits, False)
