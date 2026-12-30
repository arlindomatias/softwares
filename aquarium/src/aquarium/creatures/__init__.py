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
RECESS_SHRINK = 0.25        # an animal deep in a hole is drawn this much smaller
RECESS_DARK = 0.72          # and this much darker
FADE_PX = 5                 # half width of the soft edge between the part inside and the part outside
MASK = 360                  # px, side of the edge masks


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
        self._masks: dict[int, pygame.Surface] = {}

    def _outside(self, ox: float, oy: float) -> pygame.Surface:
        """Mask that keeps what lies on the outer side of a cave mouth (at the mask's centre)."""
        key = round(math.degrees(math.atan2(oy, ox)) / 5.0) * 5
        mask = self._masks.get(key)
        if mask is None:
            row = pygame.Surface((MASK * 2, 1), pygame.SRCALPHA)
            for i in range(MASK * 2):
                v = int(255 * max(0.0, min(1.0, 0.5 + (i - MASK) / (2.0 * FADE_PX))))
                row.set_at((i, 0), (v, v, v, v))
            big = pygame.transform.rotate(pygame.transform.scale(row, (MASK * 2, MASK * 2)), -key)
            at = big.get_rect(center=(MASK // 2, MASK // 2))
            mask = pygame.Surface((MASK, MASK), pygame.SRCALPHA)
            mask.blit(big, at, special_flags=pygame.BLEND_RGBA_ADD)
            self._masks[key] = mask
        return mask

    def _draw_at_rim(self, screen: pygame.Surface, f, world: World, inner: bool) -> None:
        """An animal going in or out of a hole: the inner part is drawn behind the rock rim, darker;
        the part still outside is drawn over the rock."""
        cave_id, mx, my, ox, oy = f.rim
        deep = f.recess
        if not inner and deep >= 0.97:
            return
        placed = self.book.get(f, world.light)
        surf = placed.surf
        cx = placed.topleft[0] + surf.get_width() * 0.5
        cy = placed.topleft[1] + surf.get_height() * 0.5
        if not inner and deep < 0.75:
            self.marine.draw(screen, f, world, surf.get_height() * 0.5, round(4.0 - 4.0 * deep) / 4.0)
        k = 1.0 - RECESS_SHRINK * deep
        surf = pygame.transform.smoothscale(surf, (max(1, round(surf.get_width() * k)),
                                                   max(1, round(surf.get_height() * k))))
        slide = deep * f.length_px * 0.5 * k        # the body follows the head behind the rim
        left = round(cx - ox * slide - surf.get_width() * 0.5)
        top = round(cy - oy * slide - surf.get_height() * 0.5)
        if inner:
            m = int(255 * (1.0 - RECESS_DARK * deep))
            surf.fill((int(m * 0.92), m, min(255, int(m * 1.06)), 255), special_flags=pygame.BLEND_RGBA_MULT)
        else:
            surf.blit(self._outside(ox, oy), (round(mx) - left - MASK // 2, round(my) - top - MASK // 2),
                      special_flags=pygame.BLEND_RGBA_MULT)
        if not inner:
            screen.blit(surf, (left, top), special_flags=pygame.BLEND_PREMULTIPLIED)
            return
        hole = self._opening(world.terrain.caves[cave_id], mx, my).move(-left, -top).clip(surf.get_rect())
        if hole.w > 0 and hole.h > 0:
            screen.blit(surf, (left + hole.x, top + hole.y), hole, special_flags=pygame.BLEND_PREMULTIPLIED)

    @staticmethod
    def _opening(cave, mx: float, my: float) -> pygame.Rect:
        """Box round the visible opening: nothing inside the rock shows beyond it."""
        if cave.kind in ("tunnel", "crevice"):
            r = min(cave.mouths, key=lambda q: math.hypot(q[0] - mx, q[1] - my))[2]
            box = pygame.Rect(round(mx - r), round(my - r), round(2 * r), round(2 * r))
        else:
            xs, ys = zip(*cave.interior)
            box = pygame.Rect(round(min(xs)), round(min(ys)), round(max(xs) - min(xs)), round(max(ys) - min(ys)))
        return box.inflate(16, 16)

    def _select(self, world: World) -> list:
        tank = [f for f in world.fish if f.species.tank_id == world.tank_id]   # never mix habitats
        if self.mode == "cave":
            return [f for f in tank if getattr(f, "shelter", -1) >= 0 or f.rim]
        front = self.mode == "front"
        return [f for f in tank
                if (getattr(f, "shelter", -1) < 0 or f.rim) and (f.depth >= C.PROP_DEPTH) == front]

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
        for f in sorted(self._select(world), key=lambda fish: (fish.species.kind != "star", fish.depth)):
            x, y = f.pos.x, f.pos.y
            if not (0 <= x < C.WIDTH and 0 <= y < C.HEIGHT):
                continue
            if f.rim:
                self._draw_at_rim(screen, f, world, cave)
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
