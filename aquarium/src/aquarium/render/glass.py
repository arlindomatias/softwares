"""LIGHTING (murk, algae, day / night multiply) and GLASS (reflections, frame, LED lid)."""

from __future__ import annotations

import math

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z

from . import marine as M
from .profile import FRESH, Profile
from .util import smoothstep, surface_rgb, surface_rgba, value_noise

W, H = C.WIDTH, C.HEIGHT
LID_H = 13


class Grime:
    """Turbidity haze and the algae on the front glass, merged into a single film."""

    @classmethod
    def make(cls, seed: int, prof: Profile = FRESH) -> dict[str, pygame.Surface]:
        """Algae texture (blotches and spot colonies) and the turbid-water haze, both full frame."""
        rng = np.random.default_rng(seed)
        blotch = value_noise(rng, H, W, 46, 60) * 0.55 + value_noise(rng, H, W, 13, 16) * 0.45
        grain = value_noise(rng, H, W, 2.5, 2.5)
        alpha = np.clip(70 + 150 * smoothstep(blotch, 0.3, 0.72) + 70 * (grain - 0.5), 0, 225)
        hue = value_noise(rng, H, W, 90, 130)[:, :, None]
        # Saturated green to olive: contrasts with the grey-green water behind the glass.
        rgb = np.array([58.0, 116, 26]) * (1 - hue) + np.array([104.0, 122, 30]) * hue
        rgb = rgb + (grain[:, :, None] - 0.5) * 36
        detail = surface_rgba(rgb, alpha)
        # Spot algae: small round green dots with a darker centre, in colonies.
        spots = pygame.Surface((W * 2, H * 2), pygame.SRCALPHA)
        for _ in range(520):
            cx, cy = rng.uniform(0, W * 2), rng.uniform(0, H * 2)
            for _ in range(int(rng.integers(2, 12))):
                p = (cx + rng.normal(0, 22), cy + rng.normal(0, 22))
                r = rng.uniform(1.6, 5.5)
                g = int(rng.uniform(70, 100))
                pygame.draw.circle(spots, (g - 34, g, 26, int(rng.uniform(150, 235))), p, r)
                pygame.draw.circle(spots, (g - 48, g - 24, 18, 235), p, r * 0.45)
        detail.blit(pygame.transform.smoothscale(spots, (W, H)), (0, 0))
        return {"detail": detail, "murk": cls._murk(rng, prof), "speck": cls._speckles(rng)}

    @staticmethod
    def _speckles(rng: np.random.Generator) -> pygame.Surface:
        """Full-resolution 1-3 px green-brown dots in small groups (gated by the thin-algae cells)."""
        out = pygame.Surface((W, H), pygame.SRCALPHA)
        for _ in range(2600):
            cx, cy = rng.uniform(0, W), rng.uniform(0, H)
            for _ in range(int(rng.integers(2, 9))):
                x, y = int(cx + rng.normal(0, 9)), int(cy + rng.normal(0, 9))
                size = int(rng.choice((1, 1, 2, 2, 3)))
                g = int(rng.uniform(135, 160))
                out.fill((int(g * 0.74), g, int(rng.uniform(48, 70)), int(rng.uniform(80, 115))),
                         (x, y, size, size))
        return out.convert_alpha()

    def __init__(self, assets: dict[str, pygame.Surface], world=None, prof: Profile = FRESH) -> None:
        self.gain = prof.algae_gain
        self.cover = None
        if prof.marine and world is not None:
            self.cover = self._cover(world.terrain, prof.top)
        self.detail = assets["detail"]
        self.murk = assets["murk"]
        self.speck = assets["speck"]
        self.film: pygame.Surface | None = None
        self.areas: list[pygame.Rect] = []   # where the film has any visible alpha
        self.stamp = -1.0
        self.signature: np.ndarray | None = None
        self.level = 0  # turbidity haze opacity in steps of 4

    def _cover(self, terrain, top: int) -> pygame.Surface:
        """Marine algae grows on rock, sand and the glass edges; open water and fish stay clean."""
        solid = (pygame.surfarray.array_red(terrain.solid_surface) > 0).T
        m = np.where(solid, 1.0, 0.16).astype(np.float32)
        m[:top] = 0.1
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        edge = np.maximum(np.exp(-xx / 50.0), np.exp(-(W - xx) / 50.0))
        m = np.maximum(m, 0.6 * edge)
        m *= self.gain
        grey = np.repeat((m * 255.0)[:, :, None], 4, axis=2)
        surf = surface_rgba(grey[:, :, :3], grey[:, :, 3])
        return pygame.transform.box_blur(surf, 6)

    @staticmethod
    def _murk(rng: np.random.Generator, prof: Profile = FRESH) -> pygame.Surface:
        """Grey-green haze of turbid water, fully opaque below the water line."""
        top = prof.top
        h = H - top
        n = value_noise(rng, h, W, 130, 210) * 0.7 + value_noise(rng, h, W, 40, 70) * 0.3
        depth = np.linspace(0, 1, h)[:, None, None]
        rgb = np.zeros((H, W, 3), np.float32)
        rgb[top:] = (np.array(prof.murk) * (1 - depth * 0.35) + (n[:, :, None] - 0.5) * 34
                     + rng.uniform(-0.6, 0.6, (h, W, 1)))
        alpha = np.zeros((H, W), np.float32)
        alpha[top:] = 255.0
        return surface_rgba(rgb, alpha)

    def draw(self, screen, world) -> None:
        if world.time - self.stamp >= 0.25 or world.time < self.stamp:
            self.stamp = world.time
            grid = world.water.glass_algae
            turb = world.water.turbidity
            level = 0 if turb <= 0.07 else int(min(1.0, (turb - 0.05) * 1.1) * 120) // 4 * 4
            if (self.signature is None or level != self.level
                    or np.abs(grid - self.signature).max() > 0.015):
                self.signature = grid.copy()
                self.level = level
                self._rebuild(grid, level)
        if self.film is not None:
            screen.blits([(self.film, r.topleft, r, pygame.BLEND_PREMULTIPLIED) for r in self.areas], False)

    def _rebuild(self, grid: np.ndarray, level: int) -> None:
        film = None
        if level:
            film = self.murk.copy()
            film.fill((255, 255, 255, level), special_flags=pygame.BLEND_RGBA_MULT)
            film = film.premul_alpha()
        a = np.clip(grid, 0.0, 1.0)
        if a.max() >= 0.02:
            # Colonies (a > 0.5) get a clearly stronger film; thin cells keep only speckles.
            film_a = np.minimum(np.power(a, 0.7) * 255.0 * (1.0 + 0.45 * smoothstep(a, 0.35, 0.65)), 255.0)
            film_a *= smoothstep(a, 0.03, 0.2)
            gh, gw = a.shape
            size = (gw * C.ALGAE_CELL, gh * C.ALGAE_CELL)
            mask = pygame.transform.smoothscale(surface_rgba((255, 255, 255), film_a), size)
            algae = self.detail.copy()
            algae.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            gate = smoothstep(a, 0.1, 0.22) * (1.0 - 0.6 * smoothstep(a, 0.5, 0.75)) * 255.0
            if gate.max() >= 8:
                gate = pygame.transform.smoothscale(surface_rgba((255, 255, 255), gate), size)
                dots = self.speck.copy()
                dots.blit(gate, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
                algae.blit(dots, (0, 0))
            algae = algae.premul_alpha()
            if self.cover is not None:
                algae.blit(self.cover, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            if film is None:
                film = algae
            else:
                film.blit(algae, (0, 0), special_flags=pygame.BLEND_PREMULTIPLIED)
        self.film = film
        self.areas = self._areas(film, level)

    @staticmethod
    def _areas(film: pygame.Surface | None, level: int) -> list[pygame.Rect]:
        """Rectangles holding every visible bit of the film (32 px tiles), so clean glass costs no blit."""
        if film is None:
            return []
        if level:
            return [pygame.Rect(0, 0, W, H)]
        tw, th = 32, 16
        alpha = pygame.surfarray.array_alpha(film)          # (W, H)
        hit = alpha.reshape(W // tw, tw, H // th, th).max(axis=(1, 3)) >= 6   # (cols, rows)
        rects = []
        for ty in range(hit.shape[1]):
            cols = np.flatnonzero(hit[:, ty])
            if not len(cols):
                continue
            for run in np.split(cols, np.flatnonzero(np.diff(cols) > 1) + 1):
                rects.append(pygame.Rect(int(run[0]) * tw, ty * th, len(run) * tw, th))
        return rects


class Lighting:
    """Turbidity haze and algae film, then one light map (vignette included) multiplied over all."""

    z = Z.LIGHTING

    def __init__(self, world, assets: dict[str, pygame.Surface], prof: Profile = FRESH) -> None:
        self.prof = prof
        TOP = prof.top
        self.actinic = None
        self.grime = Grime(assets, world, prof)
        sw, sh = W // 4, H // 4
        yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
        x, y = xx / (sw - 1) * W, yy / (sh - 1) * H
        lamp = np.exp(-(((x - 700) / 760.0) ** 2 + ((y - 120) / 640.0) ** 2))
        edge = np.clip(np.abs(x - W / 2) / (W / 2), 0, 1) ** 4
        corner = 1.0 - 0.20 * edge - 0.10 * smoothstep(y, H * 0.72, H) * (0.4 + edge)
        v = np.clip((0.86 + 0.30 * lamp) * corner, 0, 1)[:, :, None]
        warm = np.array(prof.lamp_warm)
        cool = np.array(prof.lamp_cool)
        tone = warm * (1 - smoothstep(y, 100, 650))[:, :, None] + cool * smoothstep(y, 100, 650)[:, :, None]
        self.day = tone * v
        # Depth cue on everything under water (terrain, plants, fish): less red further down.
        d = np.clip((y - TOP) / (H - TOP), 0.0, 1.0)[:, :, None]
        below = (y > TOP)[:, :, None]
        self.day = self.day * np.where(below, 1.0 - d * np.array(prof.depth_cue[0])
                                       - np.array(prof.depth_cue[1]), 1.0)
        moon = np.exp(-(((x - 930) / 620.0) ** 2 + ((y - 60) / 520.0) ** 2))
        m = np.clip((0.78 + 0.55 * moon) * (1.0 - 0.30 * edge), 0, 1.2)[:, :, None]
        self.night = np.array(prof.night) * m
        # Low evening light through the room window: warm on the wall and the upper water.
        self.dusk = (np.array([104.0, 40, -18]) * (1.0 - smoothstep(y, 60, 470))[:, :, None]
                     * (0.55 + 0.45 * x / W)[:, :, None])
        if prof.marine:   # gentle warm tint in the air band only; the water keeps its blue
            self.dusk = (np.array([70.0, 30, -6]) * (1.0 - smoothstep(y, TOP * 0.5, TOP + 6))[:, :, None]
                         * (0.6 + 0.4 * x / W)[:, :, None])
            self.actinic = assets["actinic"]
            self.act_y = TOP
        self.level = -1
        self.age = 0  # frames since the map was rebuilt
        self.map: pygame.Surface | None = None

    def draw(self, screen, world) -> None:
        level = int(round(min(max(world.light, 0.0), 1.0) * 48))
        self.age += 1
        # Rebuilt at most every third frame, so switching the lamp does not cost a frame spike.
        if self.map is None or (level != self.level and self.age >= 3):
            self.level = level
            self.age = 0
            k = level / 48.0
            # Red fades first in the lamp; the warm window light peaks half way and is gone at night.
            curve = np.array([k ** 1.35, k ** 1.1, k ** 0.9])
            rgb = self.night + (self.day - self.night) * curve
            rgb = np.clip(rgb + self.dusk * (4.0 * k * (1.0 - k)) ** 1.5, 0.0, 255.0)
            small = surface_rgb(rgb + 0.5)
            self.map = pygame.transform.scale(small, (W, H))  # 4 px blocks of a smooth gradient
        if self.actinic is not None:
            screen.blit(self.actinic, (0, self.act_y), special_flags=pygame.BLEND_ADD)
        # Algae and murk go under the multiply, so they darken with the night.
        self.grime.draw(screen, world)
        screen.blit(self.map, (0, 0), special_flags=pygame.BLEND_MULT)


def reflections() -> list[tuple[pygame.Surface, tuple[int, int]]]:
    """A few diagonal soft streaks mirrored in the front glass (additive)."""
    out = []
    for x, y, w, h, slant, width, strength in ((150, 14, 330, 470, 0.55, 34, 9.0),
                                               (1040, 230, 200, 430, 0.40, 26, 6.0)):
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        centre = w - width * 1.5 - yy * slant
        prof = np.exp(-((xx - centre) / width) ** 2)
        fade = np.clip(np.sin(math.pi * yy / (h - 1)), 0.0, 1.0) ** 1.5
        rgb = (prof * fade)[:, :, None] * np.array([0.85, 1.0, 1.05]) * strength
        rgb += np.random.default_rng(int(x)).uniform(0, 0.9, (h, w, 1)) * (rgb > 0.3)
        surf = surface_rgb(rgb)
        # Split into horizontal slices cropped to the lit part: much less area to add.
        for y0 in range(0, h, 40):
            lit = np.flatnonzero((rgb[y0:y0 + 40].max(axis=(0, 2)) >= 1.0))
            if len(lit):
                r = pygame.Rect(int(lit[0]), y0, int(lit[-1] - lit[0]) + 1, min(40, h - y0))
                out.append((surf.subsurface(r).copy(), (x + r.x, y + r.y)))
    return out


class Glass:
    z = Z.GLASS

    def __init__(self, world, prof: Profile = FRESH) -> None:
        self.led = np.array(prof.led)
        self.marine = prof.marine
        self.streaks = reflections()
        self.lid = self._lid()
        self.glow_level = -1
        self.glow: pygame.Surface | None = None
        y = np.arange(46, dtype=np.float32)
        x = np.arange(W, dtype=np.float32)
        along = smoothstep(x, 30, 260) * (1 - smoothstep(x, W - 240, W - 20))
        self.glow_base = np.exp(-y / 11.0)[:, None] * (0.45 + 0.55 * along)[None, :]

    def _lid(self) -> pygame.Surface:
        rows = np.zeros((LID_H, 1, 3), np.float32)
        rows[:] = (13, 13, 14)
        rows[1:3] = (38, 38, 40)   # brushed aluminium edge of the lamp
        rows[3] = (22, 22, 24)
        rows[LID_H - 1] = (5, 5, 6)
        rgb = np.repeat(rows, W, axis=1)
        rgb += np.random.default_rng(61).uniform(-1.5, 1.5, (LID_H, W, 1))
        return surface_rgb(rgb)

    def _draw_lamp(self, screen, light: float) -> None:
        level = int(round(light * 16))
        if level != self.glow_level or self.glow is None:
            self.glow_level = level
            k = level / 16.0
            self.glow = surface_rgb(self.glow_base[:, :, None] * self.led * k + 0.4)
        screen.blit(self.glow, (0, LID_H - 1), special_flags=pygame.BLEND_ADD)
        k = level / 16.0
        strip = ((int(30 + 140 * k), int(32 + 156 * k), int(38 + 166 * k)) if self.marine
                 else (int(30 + 150 * k), int(30 + 158 * k), int(32 + 150 * k)))
        screen.fill(strip, (90, LID_H - 4, W - 180, 2))
        screen.fill(tuple(c // 2 for c in strip), (84, LID_H - 4, 6, 2))
        screen.fill(tuple(c // 2 for c in strip), (W - 90, LID_H - 4, 6, 2))

    def draw(self, screen, world) -> None:
        for surf, pos in self.streaks:
            screen.blit(surf, pos, special_flags=pygame.BLEND_ADD)
        screen.blit(self.lid, (0, 0))
        self._draw_lamp(screen, min(max(world.light, 0.0), 1.0))

        # Silicone seams and glass edges: left, right and bottom.
        k = 0.25 + 0.75 * world.light
        edge = (int(62 * k), int(92 * k), int(86 * k))
        for rect in ((0, LID_H, 5, H - LID_H), (W - 5, LID_H, 5, H - LID_H), (0, H - 6, W, 6)):
            screen.fill((8, 10, 10), rect)
        screen.fill(edge, (5, LID_H, 1, H - LID_H - 6))
        screen.fill(edge, (W - 6, LID_H, 1, H - LID_H - 6))
        screen.fill(edge, (5, H - 7, W - 10, 1))
