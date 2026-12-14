"""Draw layers for food and waste (the glass algae is drawn by `render`)."""

from __future__ import annotations

import math

import pygame

from aquarium.core import layers as Z
from .particles import DARKEN_MINUTES, ParticleField
from .sprites import (FILM_BIN, FILM_LEVELS, FOOD_FRAMES, FOOD_VARIANTS, WASTE_SCALE,
                      WASTE_SIZES, WASTE_VARIANTS, Sprites)

FILM_MIN_SPECKS = 5       # settled specks per bin before a film shows
FILM_FULL_SPECKS = 32


def _size_bucket(size: float) -> int:
    """Index into FOOD_SIZES for a Food.size of 3..5 px."""
    return 0 if size < 3.67 else (1 if size < 4.33 else 2)


class FoodLayer:
    """Floating and sinking flakes, above the fish."""

    z = Z.FOOD

    def __init__(self, sprites: Sprites, particles: ParticleField) -> None:
        self.sprites = sprites
        self.particles = particles

    def draw(self, screen: pygame.Surface, world) -> None:
        extras = self.particles.flakes
        food = self.sprites.food
        blits = []
        for f in world.food:
            if f.settled or f.eaten:
                continue
            sprite = food[_size_bucket(f.size)][f.seed % FOOD_VARIANTS]
            ex = extras.get(id(f))
            if ex is None or f.floating:
                img = sprite.flat
            else:
                img = sprite.tumble[int(ex.rot * FOOD_FRAMES / math.tau) % FOOD_FRAMES]
            blits.append((img, (round(f.pos.x - img.get_width() / 2),
                                round(f.pos.y - img.get_height() / 2))))
        if blits:
            screen.blits(blits, False)


class BottomLayer:
    """Mulm film, waste specks and settled food on the substrate, behind the fish."""

    z = Z.BOTTOM_PARTICLES

    def __init__(self, sprites: Sprites, particles: ParticleField) -> None:
        self.sprites = sprites
        self.particles = particles
        self._key: tuple[int, int] = (-1, -1)
        self._resting: list = []   # cached blits of the film and the resting waste
        # Per speck: (size, blit, sand bin or -1), so a rebuild stays cheap.
        self._cache: dict[int, tuple] = {}

    def _speck(self, w, terrain) -> tuple:
        x, y = w.pos.x, w.pos.y
        bucket = min(len(WASTE_SIZES) - 1, max(0, int(w.size * WASTE_SCALE + 0.5) - WASTE_SIZES[0]))
        table = self.sprites.waste.get(w.kind, self.sprites.waste["mulm"])
        half = WASTE_SIZES[bucket] // 2
        blit = (table[bucket][w.seed % WASTE_VARIANTS], (int(x) - half, int(y) - half))
        on_sand = w.settled and y > terrain.substrate_y(x) - 8.0
        return (w.size, blit, int(x) // FILM_BIN if on_sand else -1)

    def _rebuild(self, world) -> None:
        """Film under the resting specks; only when the resting waste changed."""
        old, cache = self._cache, {}
        bins: dict[int, int] = {}
        specks = []
        moving = {id(w) for w in self.particles.moving}
        for w in world.waste:
            key = id(w)
            if key in moving:
                continue
            entry = old.get(key)
            if entry is None or entry[0] != w.size or entry[3] is not w:
                entry = (*self._speck(w, world.terrain), w)
            cache[key] = entry
            specks.append(entry[1])
            if entry[2] >= 0:
                bins[entry[2]] = bins.get(entry[2], 0) + 1
        blits = []
        span = FILM_FULL_SPECKS - FILM_MIN_SPECKS
        for i, count in bins.items():
            level = min(FILM_LEVELS, (count - FILM_MIN_SPECKS) * FILM_LEVELS // span)
            if level > 0 and i in self.sprites.film:
                pos, levels = self.sprites.film[i]
                blits.append((levels[level - 1], pos))
        self._cache = cache
        self._resting = blits + specks

    def draw(self, screen: pygame.Surface, world) -> None:
        key = (self.particles.version, len(world.waste))
        if key != self._key:
            self._key = key
            self._rebuild(world)
        if self._resting:
            screen.blits(self._resting, False)
        terrain = world.terrain
        blits = [self._speck(w, terrain)[1] for w in self.particles.moving]
        extras = self.particles.flakes
        for f in world.food:
            if not f.settled or f.eaten:
                continue
            sprite = self.sprites.food[_size_bucket(f.size)][f.seed % FOOD_VARIANTS]
            ex = extras.get(id(f))
            img = sprite.rotten if ex is not None and ex.rest > DARKEN_MINUTES else sprite.settled
            blits.append((img, (round(f.pos.x - img.get_width() / 2),
                                round(f.pos.y - img.get_height() / 2))))
        if blits:
            screen.blits(blits, False)
