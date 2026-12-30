"""Cheap soft shadows for the reef tank: cached blurred blobs, scaled by the light."""

from __future__ import annotations

import pygame

from aquarium.core import config as C

CONTACT_RANGE = 60.0         # fish shadow on the sand within this many px of the floor
CRAWL_RANGE = 22.0           # shrimp and snails: surface search below the body
ROCK_DROP = 10               # px offset of the faint shadow on rock behind a fish
LIGHT_STEPS = 4


class MarineShadows:
    """Blurred ellipses cached by size and strength."""

    def __init__(self) -> None:
        self._blobs: dict[tuple[int, int, int], pygame.Surface] = {}

    def blob(self, w: int, h: int, alpha: int) -> pygame.Surface:
        key = (w, h, alpha)
        s = self._blobs.get(key)
        if s is None:
            pad = 6
            s = pygame.Surface((w + pad * 2, h + pad * 2), pygame.SRCALPHA)
            pygame.draw.ellipse(s, (8, 12, 20, alpha), (pad, pad, w, h))
            s = self._blobs[key] = pygame.transform.gaussian_blur(s, 4)
        return s

    @staticmethod
    def _lit(light: float) -> float:
        step = max(1, min(LIGHT_STEPS, round(light * LIGHT_STEPS)))
        return step / LIGHT_STEPS

    def draw(self, screen: pygame.Surface, f, world, half_h: float, strength: float = 1.0) -> None:
        """Draw the shadow of animal ``f`` (alive or dead) if it is close to a surface."""
        t = world.terrain
        x, y = f.pos.x, f.pos.y
        length = f.length_px
        lit = self._lit(world.light) * strength
        if f.species.kind == "star":           # flat on the rock: a tight shadow just below it
            b = self.blob(int(length * 0.42) // 2 * 2, int(length * 0.38) // 2 * 2, int(95 * lit))
            screen.blit(b, (x - b.get_width() * 0.5 + 1, y - b.get_height() * 0.5 + 4))
            return
        crawler = f.species.kind in ("shrimp", "snail")
        if f.species.kind == "snail":
            if abs(f.pitch) > 0.6:             # on an end pane: nothing below it
                return
            w, a = max(6, int(length * 0.95) // 2 * 2), int(85 * lit)
            if a:
                b = self.blob(w, max(4, w // 7), a)
                screen.blit(b, (x - b.get_width() * 0.5, y + half_h * 0.86 - b.get_height() * 0.5))
            return
        if crawler:
            w = max(6, int(length * 0.9) // 2 * 2)
            for d in range(int(half_h * 0.5), int(half_h + CRAWL_RANGE), 3):
                if t.visual_solid(x, y + d):
                    a = int(70 * lit)
                    if a:
                        b = self.blob(w, max(4, w // 5), a)
                        screen.blit(b, (x - b.get_width() * 0.5, y + d - b.get_height() * 0.5 + 1))
                    return
            return
        floor = t.floor_y(x)
        gap = floor - y
        if 0 < gap < CONTACT_RANGE:
            w = max(8, int(length * 0.85 * max(0.45, abs(f.facing))) // 4 * 4)
            a = int((18 + 40 * (1.0 - gap / CONTACT_RANGE)) * lit)
            if a:
                b = self.blob(w, max(4, w // 6), a)
                screen.blit(b, (x - b.get_width() * 0.5, floor - b.get_height() * 0.5 + 2))
            return
        # Faint offset shadow on the reef behind the fish.
        reach = length * 0.4
        if all(t.visual_solid(x + dx, y + ROCK_DROP + 4) for dx in (-reach, 0.0, reach)):
            w = max(8, int(length * 0.8 * max(0.45, abs(f.facing))) // 4 * 4)
            h = max(6, int(length * 0.34) // 2 * 2)
            b = self.blob(w, h, int(44 * lit))
            screen.blit(b, (x - b.get_width() * 0.5, y + ROCK_DROP - b.get_height() * 0.5))
