"""Drawing of fish and shrimp. Owner: creatures agent.

The module exposes ``build(world) -> Module``; it only draws the animals. Their
motion and state fields are written by ``behavior`` and are read-only here.
"""

from __future__ import annotations

import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z
from aquarium.core.protocols import Module
from aquarium.core.world import World

from .sprites import SpriteBook

_MOUTH = (78, 46, 42)


class CreatureLayer:
    """One side of the shipwreck: animals back to front, with soft contact shadows."""

    def __init__(self, book: SpriteBook, z: int, front: bool) -> None:
        """``front`` selects the animals at or beyond ``config.PROP_DEPTH``."""
        self.book = book
        self.z = z
        self.front = front

    def draw(self, screen: pygame.Surface, world: World) -> None:
        side = [f for f in world.fish if (f.depth >= C.PROP_DEPTH) == self.front]
        for f in sorted(side, key=lambda fish: fish.depth):
            x, y = f.pos.x, f.pos.y
            if not (0 <= x < C.WIDTH and 0 <= y < C.HEIGHT):
                continue
            floor = world.terrain.floor_y(x)
            gap = floor - y
            if 0 < gap < 40:
                shadow = self.book.shadow(f, gap)
                screen.blit(shadow, (x - shadow.get_width() * 0.5,
                                     floor - shadow.get_height() * 0.5 + 2))
            placed = self.book.get(f, world.light)
            screen.blit(placed.surf, placed.topleft, special_flags=pygame.BLEND_PREMULTIPLIED)
            if placed.mouth is not None and placed.mouth_r >= 0.6:
                pygame.draw.circle(screen, _MOUTH, placed.mouth, placed.mouth_r)


def build(world: World) -> Module:
    book = SpriteBook(world)  # one sprite cache for both layers
    return Module(layers=[CreatureLayer(book, Z.CREATURES_BACK, front=False),
                          CreatureLayer(book, Z.CREATURES, front=True)])
