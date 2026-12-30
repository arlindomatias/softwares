"""The program icon: the clownfish over its anemone, painted from the game's own art."""

from __future__ import annotations

import math

import pygame

SS = 4
TOP, BOTTOM = (58, 150, 190), (10, 38, 74)


def paint(portrait, size: int) -> pygame.Surface:
    """Square icon with straight alpha; `portrait` is `World.portrait`."""
    n = size * SS
    tile = pygame.Surface((n, n), pygame.SRCALPHA)
    for y in range(n):
        k = y / n
        pygame.draw.line(tile, [round(a + (b - a) * k) for a, b in zip(TOP, BOTTOM)], (0, y), (n, y))
    if size >= 32:                                     # too fine to read on a smaller icon
        count = 11
        for i in range(count):
            k = i / (count - 1) * 2 - 1
            foot, tip = 0.5 + 0.30 * k, 0.5 + 0.47 * k
            high = 0.30 - 0.09 * k * k + 0.035 * math.sin(i * 2.4)
            for j in range(41):
                t = j / 40
                x = foot + (tip - foot) * t ** 1.5
                shade = 0.55 + 0.45 * t
                color = [round(c * shade) for c in (206, 194, 128)]
                pygame.draw.circle(tile, color, (x * n, (1.02 - high * t) * n), 0.030 * n)
            pygame.draw.circle(tile, (236, 196, 222), (tip * n, (1.02 - high) * n), 0.036 * n)
    mask = pygame.Surface((n, n), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=round(n * 0.20))
    tile.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    out = pygame.transform.smoothscale(tile, (size, size))
    if size >= 32:
        wide = round(size * 0.94)
        fish = portrait("ocellaris_clownfish", wide, wide)
        out.blit(fish, ((size - wide) // 2, round(size * -0.06)))
    else:
        wide = round(size * 1.16)                      # larger than the tile, to be read at all
        fish = pygame.transform.smoothscale(portrait("ocellaris_clownfish", 160, 160), (wide, wide))
        out.blit(fish, (0, (size - wide) // 2))
    return out
