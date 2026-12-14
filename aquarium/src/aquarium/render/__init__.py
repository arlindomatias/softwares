"""Water, light and glass rendering. Owner: render agent.

Layers: ROOM, WATER_BACK, CAUSTICS, WATER_FRONT, SURFACE, MIST, LIGHTING, GLASS.
All textures are generated in :func:`build`; :class:`RenderState` holds what moves.
"""

from __future__ import annotations

from aquarium.core.protocols import Module

from .air import Mist
from .fx import WaterFront
from .glass import Glass, Lighting
from .state import RenderState
from .water import Caustics, Room, Surface, WaterBack


def build(world) -> Module:
    state = RenderState(world)
    return Module(
        systems=[state],
        layers=[Room(), WaterBack(world.terrain), Caustics(state, world), WaterFront(state, world),
                Surface(state), Mist(state, world), Lighting(world), Glass(world)],
    )
