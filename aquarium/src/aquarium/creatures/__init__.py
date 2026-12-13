"""Drawing of fish and shrimp. Owner: creatures agent. PLACEHOLDER: replace."""
import pygame

from aquarium.core import layers as Z
from aquarium.core.protocols import Module


class _Fish:
    z = Z.CREATURES

    def draw(self, screen, world):
        for f in sorted(world.fish, key=lambda f: f.depth):
            c = next(iter(f.species.colors.values()))
            L = f.length_px
            r = pygame.Rect(0, 0, L, L * f.species.body_ratio)
            r.center = f.pos
            pygame.draw.ellipse(screen, c, r)


def build(world) -> Module:
    return Module(layers=[_Fish()])
