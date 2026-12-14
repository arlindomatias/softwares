"""Draw layers for food and waste (the glass algae is drawn by `render`)."""

from __future__ import annotations

import math

import pygame

from aquarium.core import layers as Z
from .particles import ParticleField
from .sprites import FOOD_FRAMES, FOOD_VARIANTS, WASTE_VARIANTS, Sprites

_BLITS_NO_RECTS = False  # pygame.Surface.blits(..., doreturn=False)


class FoodLayer:
    """Floating and sinking flakes, above the fish."""

    z = Z.FOOD

    def __init__(self, sprites: Sprites, particles: ParticleField) -> None:
        self.sprites = sprites
        self.particles = particles

    def draw(self, screen: pygame.Surface, world) -> None:
        extras = self.particles.flakes
        food_sprites = self.sprites.food
        blits = []
        for f in world.food:
            if f.settled:
                continue
            frames = food_sprites[f.seed % FOOD_VARIANTS]
            ex = extras.get(id(f))
            if ex is None or f.floating:
                img = frames[0]
            else:
                img = frames[int(ex.rot * FOOD_FRAMES / math.tau) % FOOD_FRAMES]
            blits.append((img, (int(f.pos.x) - img.get_width() // 2,
                                int(f.pos.y) - img.get_height() // 2)))
        if blits:
            screen.blits(blits, _BLITS_NO_RECTS)


class BottomLayer:
    """Settled food and waste/mulm on the substrate, behind the fish."""

    z = Z.BOTTOM_PARTICLES

    def __init__(self, sprites: Sprites, particles: ParticleField) -> None:
        self.sprites = sprites
        self.particles = particles
        # (surface, half width, half height) per variant, so draw stays cheap.
        self._waste = [(s, s.get_width() // 2, s.get_height() // 2)
                       for s in sprites.waste]
        self._food = [(frames[0], frames[0].get_width() // 2, frames[0].get_height() // 2)
                      for frames in sprites.food]

    def draw(self, screen: pygame.Surface, world) -> None:
        waste_sprites = self._waste
        n = len(waste_sprites)
        blits = []
        for w in world.waste:
            img, ox, oy = waste_sprites[w.seed % n]
            blits.append((img, (int(w.pos.x) - ox, int(w.pos.y) - oy)))
        food_sprites = self._food
        m = len(food_sprites)
        for f in world.food:
            if not f.settled:
                continue
            img, ox, oy = food_sprites[f.seed % m]
            blits.append((img, (int(f.pos.x) - ox, int(f.pos.y) - oy)))
        if blits:
            screen.blits(blits, _BLITS_NO_RECTS)
