"""Interfaces every module implements. Owned by the orchestrator.

Each package `aquarium/<module>/__init__.py` exposes:

    def build(world: World) -> Module

called once after pygame is initialised (display exists, may be headless).
`systems` are updated every frame in the fixed module order of core/app.py;
`layers` are drawn sorted by `z` (see core/layers.py).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

import pygame

if TYPE_CHECKING:
    from .world import World


class System(Protocol):
    def update(self, world: "World", dt: float) -> None:
        """Advance by dt real seconds (already multiplied by world.speed; 0 when paused)."""


class Layer(Protocol):
    z: int

    def draw(self, screen: pygame.Surface, world: "World") -> None:
        """Draw onto the 1280x720 screen surface. Must not change world state."""


@dataclass
class Module:
    systems: list[System] = field(default_factory=list)
    layers: list[Layer] = field(default_factory=list)
