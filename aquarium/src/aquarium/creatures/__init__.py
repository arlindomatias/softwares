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

from .sprites import SpriteBook, draw_appendages


class CreatureLayer:
    """All animals, back to front, with soft contact shadows near the bottom."""

    z = Z.CREATURES

    def __init__(self, world: World) -> None:
        self.book = SpriteBook(world)

    def draw(self, screen: pygame.Surface, world: World) -> None:
        for f in sorted(world.fish, key=lambda fish: fish.depth):
            x, y = f.pos.x, f.pos.y
            if not (0 <= x < C.WIDTH and 0 <= y < C.HEIGHT):
                continue
            floor = world.terrain.floor_y(x)
            gap = floor - y
            if 0 < gap < 40:
                shadow = self.book.shadow(f, int(120 * (1.0 - gap / 40.0)))
                screen.blit(shadow, (x - shadow.get_width() * 0.5,
                                     floor - shadow.get_height() * 0.5))
            placed = self.book.get(f, world.light)
            surf = placed.surf
            screen.blit(surf, (round(placed.x - surf.get_width() * 0.5),
                               round(placed.y - surf.get_height() * 0.5)))
            draw_appendages(screen, f, placed)


def build(world: World) -> Module:
    return Module(layers=[CreatureLayer(world)])
