"""Drawing of fish and shrimp. Owner: creatures agent.

The module exposes ``build(world) -> Module``; it only draws the animals. Their
motion and state fields are written by ``behavior`` and are read-only here.
"""

from __future__ import annotations

import math

import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z
from aquarium.core.protocols import Module
from aquarium.core.world import World

from .portrait import Portraits
from .shadows import MarineShadows
from .sprites import CAVE_STEPS, SpriteBook

_MOUTH = (78, 46, 42)


class CreatureLayer:
    """One side of the shipwreck: animals back to front, with soft contact shadows.

    ``mode`` is "back" / "front" (split at ``config.PROP_DEPTH``, animals outside caves) or
    "cave" (animals inside a cave of the left rock, darkened toward the inside).
    """

    def __init__(self, book: SpriteBook, z: int, mode: str) -> None:
        self.book = book
        self.z = z
        self.mode = mode
        self.marine = MarineShadows()

    def _select(self, world: World) -> list:
        tank = [f for f in world.fish if f.species.tank_id == world.tank_id]   # never mix habitats
        if self.mode == "cave":
            return [f for f in tank if getattr(f, "shelter", -1) >= 0]
        front = self.mode == "front"
        return [f for f in tank
                if getattr(f, "shelter", -1) < 0 and (f.depth >= C.PROP_DEPTH) == front]

    @staticmethod
    def _dark_bucket(f, world: World) -> int:
        """0 at a mouth .. CAVE_STEPS deep inside (distance to the nearest mouth vs its radius)."""
        caves = world.terrain.caves
        if not 0 <= f.shelter < len(caves):
            return 0
        best = 1e9
        for mx, my, mr in caves[f.shelter].mouths:
            d = max(0.0, math.hypot(f.pos.x - mx, f.pos.y - my) - mr * 0.5) / max(1.0, mr * 2.0)
            best = min(best, d)
        return max(0, min(CAVE_STEPS, round(best * CAVE_STEPS)))

    def draw(self, screen: pygame.Surface, world: World) -> None:
        cave = self.mode == "cave"
        for f in sorted(self._select(world), key=lambda fish: fish.depth):
            x, y = f.pos.x, f.pos.y
            if not (0 <= x < C.WIDTH and 0 <= y < C.HEIGHT):
                continue
            placed = self.book.get(f, world.light, haze=not cave)
            if not cave and world.tank_id == "saltwater":
                self.marine.draw(screen, f, world, placed.surf.get_height() * 0.5)
            elif not cave:
                floor = world.terrain.floor_y(x)
                gap = floor - y
                if 0 < gap < 40:
                    shadow = self.book.shadow(f, gap)
                    screen.blit(shadow, (x - shadow.get_width() * 0.5,
                                         floor - shadow.get_height() * 0.5 + 2))
            surf = placed.surf
            if cave:
                bucket = self._dark_bucket(f, world)
                if bucket:
                    surf = self.book.darkened(surf, bucket)
            screen.blit(surf, placed.topleft, special_flags=pygame.BLEND_PREMULTIPLIED)
            if placed.mouth is not None and placed.mouth_r >= 0.6:
                pygame.draw.circle(screen, _MOUTH, placed.mouth, placed.mouth_r)


def build(world: World) -> Module:
    book = SpriteBook(world)  # one sprite cache for both layers
    world.portrait = Portraits()
    return Module(layers=[CreatureLayer(book, Z.CREATURES_BACK, "back"),
                          CreatureLayer(book, Z.CREATURES, "front"),
                          CreatureLayer(book, Z.CREATURES_CAVE, "cave")])
