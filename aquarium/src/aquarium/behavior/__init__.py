"""Fish and shrimp behaviour (how animals move and act). Owner: behavior agent.

Writes the movement fields of `core.world.Fish`, sets `Food.eaten`, and talks
to the rest of the game only through `World` and `core.events`.
"""

from __future__ import annotations

from ..core.protocols import Module
from ..core.world import World
from .brain import BehaviorSystem

__all__ = ["BehaviorSystem", "build"]


def build(world: World) -> Module:
    """Create the behaviour system for one world (no drawing layers)."""
    return Module(systems=[BehaviorSystem(world)])
