"""Tools, toolbar, HUD. Owner: ui agent. PLACEHOLDER: replace."""
import pygame

from aquarium.core import events as E
from aquarium.core.protocols import Module


class _Click:
    def update(self, world, dt):
        for ev in world.input.events:
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                world.events.emit(E.FEED, pos=pygame.Vector2(ev.pos), amount=10)


def build(world) -> Module:
    return Module(systems=[_Click()])
