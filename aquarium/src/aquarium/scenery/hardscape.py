"""Backdrop, land, moss, substrate, rocks, driftwood. Owner: hardscape agent. PLACEHOLDER: replace."""
import pygame

from aquarium.core import layers as Z
from aquarium.core.protocols import Module


class _Terrain:
    z = Z.TERRAIN

    def __init__(self, world):
        self.surf = world.terrain.solid_surface.copy()
        self.surf.set_colorkey((0, 0, 0))
        arr = pygame.PixelArray(self.surf)
        arr.replace((255, 255, 255), (92, 80, 64))
        del arr

    def draw(self, screen, world):
        screen.blit(self.surf, (0, 0))


def build(world) -> Module:
    return Module(layers=[_Terrain(world)])
