"""Pre-rendered sprites for food flakes and waste specks (built once in `build`)."""

from __future__ import annotations

import math
import random

import pygame

FOOD_VARIANTS = 32
FOOD_FRAMES = 8
WASTE_VARIANTS = 16

# Fish-food mix: orange-red, brown, green, beige.
_FOOD_COLOURS = [
    (188, 96, 52),
    (156, 110, 66),
    (122, 118, 74),
    (206, 178, 128),
    (172, 72, 44),
]


class Sprites:
    """All cached surfaces the ecosystem layers blit."""

    def __init__(self, seed: int) -> None:
        self.food = _food_frames(seed)
        self.waste = _waste_specks(seed)


def _food_frames(seed: int) -> list[list[pygame.Surface]]:
    """One list of rotation frames per variant: irregular translucent flakes."""
    out: list[list[pygame.Surface]] = []
    for v in range(FOOD_VARIANTS):
        r = random.Random((seed + 1) * 1_000_003 + v)
        points = r.randint(3, 5)
        colour = r.choice(_FOOD_COLOURS)
        shade = tuple(min(255, max(0, c + r.randint(-14, 14))) for c in colour)
        big = 12  # drawn 3x too big, then smoothscaled down to 4 px
        surf = pygame.Surface((big, big), pygame.SRCALPHA)
        pts = []
        for i in range(points):
            ang = i * math.tau / points + r.uniform(-0.4, 0.4)
            rad = big * r.uniform(0.22, 0.46)
            pts.append((big * 0.5 + math.cos(ang) * rad,
                        big * 0.5 + math.sin(ang) * rad))
        pygame.draw.polygon(surf, (*shade, 212), pts)
        pygame.draw.circle(surf, (*tuple(min(255, c + 34) for c in colour), 130),
                           (big * 0.45, big * 0.4), big * 0.12)
        small = pygame.transform.smoothscale(surf, (4, 4))
        out.append([pygame.transform.rotozoom(small, a * 360.0 / FOOD_FRAMES, 1.0)
                    for a in range(FOOD_FRAMES)])
    return out


def _waste_specks(seed: int) -> list[pygame.Surface]:
    """Soft dark-brown detritus specks of a few sizes."""
    out: list[pygame.Surface] = []
    for v in range(WASTE_VARIANTS):
        r = random.Random((seed + 7) * 7919 + v)
        size = r.randint(4, 8)
        big = size * 4
        surf = pygame.Surface((big, big), pygame.SRCALPHA)
        shade = (52 + r.randint(-8, 10), 40 + r.randint(-8, 8), 28 + r.randint(-6, 8))
        for _ in range(3):
            cx = big * r.uniform(0.3, 0.7)
            cy = big * r.uniform(0.3, 0.7)
            rad = big * r.uniform(0.14, 0.28)
            pygame.draw.circle(surf, (*shade, 185), (cx, cy), rad)
        surf = pygame.transform.gaussian_blur(surf, max(1, big // 8))
        out.append(pygame.transform.smoothscale(surf, (size, size)))
    return out
