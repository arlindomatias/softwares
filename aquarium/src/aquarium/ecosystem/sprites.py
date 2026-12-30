"""Pre-rendered sprites for food flakes, waste specks and the mulm film (built once)."""

from __future__ import annotations

import math
import random
from typing import NamedTuple

import pygame

from aquarium.core import config as C

FOOD_VARIANTS = 24
FOOD_FRAMES = 8
FOOD_SIZES = (3.6, 4.5, 5.5)      # sprite scale for Food.size 3..5
WASTE_VARIANTS = 12
WASTE_SIZES = (5, 6, 7, 8, 9)     # sprite px, soft edge and shadow included
WASTE_SCALE = 2.4                 # sprite px per unit of Waste.size
FILM_BIN = 32                     # px of sand per film patch
FILM_LEVELS = 6
_SS = 5                           # supersampling factor

# Fish-food mix: orange-red, brown, green, beige.
_FOOD_COLOURS = [
    (196, 100, 54),
    (158, 108, 64),
    (124, 124, 72),
    (208, 178, 124),
    (176, 72, 46),
]


_WASTE_COLOURS = {                 # by Waste.kind
    "mulm": (68, 47, 28),
    "algae": (68, 96, 40),
    "plant": (82, 70, 30),
}


_MARINE_WASTE = {                  # paler and greyer: it lies on cream sand
    "mulm": (96, 78, 56),
    "algae": (74, 104, 60),
    "plant": (96, 88, 50),
}
_FILM = {"freshwater": (66, 49, 30), "saltwater": (104, 88, 66)}


class FlakeSprite(NamedTuple):
    flat: pygame.Surface            # lying on the surface film, seen edge-on
    tumble: list[pygame.Surface]    # sinking, turning
    settled: pygame.Surface
    rotten: pygame.Surface


class Sprites:
    """All cached surfaces the ecosystem layers blit."""

    def __init__(self, seed: int, terrain, tank_id: str = "freshwater") -> None:
        self.food = [[_flake(seed, v, size) for v in range(FOOD_VARIANTS)] for size in FOOD_SIZES]
        # waste[kind][size bucket][variant]
        self.waste = {kind: [[_speck(seed, v, size, colour) for v in range(WASTE_VARIANTS)]
                             for size in WASTE_SIZES]
                      for kind, colour in (_MARINE_WASTE if tank_id == "saltwater" else _WASTE_COLOURS).items()}
        # film[bin] = (position, [surface per level]) along the sand.
        self.seed = seed
        self.tank_id = tank_id
        self.film = {i: _film_patch(seed, terrain, i, _FILM[tank_id]) for i in range(C.WIDTH // FILM_BIN)}
        self._rocks = [list(r) for r in terrain.rocks]

    def relayout(self, terrain) -> None:
        """A stone moved: repaint only the film patches it left or now covers."""
        rocks = [list(r) for r in terrain.rocks]
        if rocks == self._rocks:
            return
        moved = [r for pair in zip(self._rocks, rocks) if pair[0] != pair[1] for r in pair]
        for i in _rock_bins(moved) & self.film.keys():
            self.film[i] = _film_patch(self.seed, terrain, i, _FILM[self.tank_id])
        self._rocks = rocks


def _flake(seed: int, variant: int, size: float) -> FlakeSprite:
    """An irregular translucent flake of 3-5 points and its poses."""
    r = random.Random((seed + 1) * 1_000_003 + variant)
    count = r.randint(3, 5)
    base = _FOOD_COLOURS[variant % len(_FOOD_COLOURS)]
    colour = tuple(min(255, max(0, c + r.randint(-14, 14))) for c in base)
    light = tuple(min(255, c + 36) for c in colour)
    big = int(size * 1.5 * _SS)
    half = big / 2
    pts = []
    for i in range(count):
        ang = i * math.tau / count + r.uniform(-0.45, 0.45)
        rad = half * r.uniform(0.6, 1.0)
        pts.append((half + math.cos(ang) * rad, half + math.sin(ang) * rad))
    surf = pygame.Surface((big, big), pygame.SRCALPHA)
    pygame.draw.polygon(surf, (*colour, 232), pts)
    pygame.draw.polygon(surf, (*light, 232), [pts[0], pts[1], (half, half)])

    def pose(angle: float, squash: float, tint: float = 1.0) -> pygame.Surface:
        img = pygame.transform.rotate(surf, angle)
        w, h = img.get_size()
        img = pygame.transform.smoothscale(
            img, (max(2, round(w / _SS)), max(2, round(h * squash / _SS))))
        if tint < 1.0:
            v = int(255 * tint)
            img.fill((v, v, v, 255), special_flags=pygame.BLEND_RGBA_MULT)
        return img

    tumble = []
    for k in range(FOOD_FRAMES):
        a = k * math.tau / FOOD_FRAMES
        tumble.append(pose(math.degrees(a), 0.4 + 0.6 * abs(math.cos(a))))
    rest = r.uniform(0.0, 360.0)
    return FlakeSprite(pose(rest, 0.55), tumble, pose(rest, 0.65), pose(rest, 0.65, 0.5))


def _rock_bins(rocks) -> set[int]:
    """Film patches (each is two bins wide, centred on its bin) that a stone touches."""
    out: set[int] = set()
    for rock in rocks:
        xs = [p[0] for p in rock]
        out.update(range(int(min(xs)) // FILM_BIN - 1, int(max(xs)) // FILM_BIN + 2))
    return out


def _speck(seed: int, variant: int, size: int, colour: tuple[int, int, int]) -> pygame.Surface:
    """A soft-edged clump of detritus, scraped algae or plant bits."""
    r = random.Random((seed + 7) * 7919 + variant * 31 + size)
    big = size * _SS
    surf = pygame.Surface((big, big), pygame.SRCALPHA)
    j = r.randint(-7, 9)
    shade = (colour[0] + j, colour[1] + j, colour[2] + j // 2)
    shadow = pygame.Surface((big, big), pygame.SRCALPHA)
    dark = (colour[0] // 3, colour[1] // 3, colour[2] // 3)
    for _ in range(4):
        w = big * r.uniform(0.40, 0.62)
        h = w * r.uniform(0.55, 0.9)
        rect = pygame.Rect(0, 0, w, h)
        rect.center = (big * r.uniform(0.34, 0.64), big * r.uniform(0.33, 0.60))
        pygame.draw.ellipse(shadow, (*dark, 120), rect.move(_SS, _SS))   # soft shadow, down-right
        pygame.draw.ellipse(surf, (*shade, 255), rect)
    base = pygame.Surface((big, big), pygame.SRCALPHA)
    base.blit(pygame.transform.gaussian_blur(shadow, 3), (0, 0))
    base.blit(surf, (0, 0))
    surf = base
    surf = pygame.transform.gaussian_blur(surf, 1)
    return pygame.transform.smoothscale(surf, (size, size))


def _film_patch(seed: int, terrain, index: int, colour: tuple[int, int, int] = (66, 49, 30)) -> tuple[tuple[int, int], list[pygame.Surface]]:
    """Soft brown dirt lying on one stretch of sand, clear of rocks, in a few strengths."""
    r = random.Random((seed + 3) * 104_729 + index)
    width, height = FILM_BIN * 2, 56
    left = index * FILM_BIN - FILM_BIN // 2
    top = int(terrain.substrate_y(index * FILM_BIN + FILM_BIN / 2)) - 10
    surf = pygame.Surface((width, height), pygame.SRCALPHA)
    surf.fill((*colour, 0))
    for _ in range(80):
        x = r.gauss(width / 2, width / 6)
        y = terrain.substrate_y(left + x) - top + r.uniform(1.0, 34.0)
        rect = pygame.Rect(0, 0, r.uniform(4.0, 12.0), r.uniform(2.0, 4.0))
        rect.center = (x, y)
        pygame.draw.ellipse(surf, (*colour, r.randint(60, 150)), rect)
    surf = pygame.transform.gaussian_blur(surf, 2)
    for rock in terrain.rocks:  # rocks stand above the sand: no film painted over them
        pygame.draw.polygon(surf, (0, 0, 0, 0), [(x - left, y - top) for x, y in rock])
    levels = []
    for k in range(1, FILM_LEVELS + 1):
        img = surf.copy()
        img.fill((255, 255, 255, 255 * k // FILM_LEVELS), special_flags=pygame.BLEND_RGBA_MULT)
        levels.append(img)
    return (left, top), levels
