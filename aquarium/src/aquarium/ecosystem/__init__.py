"""Food, waste, algae, water chemistry. Owner: ecosystem agent. PLACEHOLDER: replace."""
import pygame

from aquarium.core import events as E
from aquarium.core import layers as Z
from aquarium.core.protocols import Module
from aquarium.core.world import Food


class _Food:
    z = Z.FOOD

    def __init__(self, world):
        def feed(pos, amount):
            for i in range(amount):
                world.food.append(Food(pygame.Vector2(pos.x + i * 3, world.terrain.water_top),
                                       pygame.Vector2()))
        world.events.on(E.FEED, feed)

    def update(self, world, dt):
        for f in world.food:
            if world.terrain.in_water(f.pos.x, f.pos.y + 1) or f.pos.y <= world.terrain.water_top:
                f.pos.y += 20 * dt
        world.food[:] = [f for f in world.food if not f.eaten]

    def draw(self, screen, world):
        for f in world.food:
            pygame.draw.circle(screen, (170, 110, 60), f.pos, 2)


def build(world) -> Module:
    s = _Food(world)
    return Module(systems=[s], layers=[s])
