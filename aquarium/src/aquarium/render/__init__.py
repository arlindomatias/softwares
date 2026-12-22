"""Water, light and glass rendering. Owner: render agent.

Layers: ROOM, WATER_BACK, CAUSTICS, WATER_FRONT, SURFACE, MIST, LIGHTING, GLASS.
All textures are generated in :func:`build`; :class:`RenderState` holds what moves.
"""

from __future__ import annotations

from aquarium.core.cache import cached_surfaces
from aquarium.core.protocols import Module

from .air import Mist
from .fx import Rays, Waterfall, WaterFront
from .glass import Glass, Grime, Lighting
from .pipes import FilterPipes
from .state import RenderState
from .water import Caustics, Room, RockHaze, Surface, WaterBack, caustic_frames


def make_assets(world) -> dict:
    """Every expensive static texture of the package (painted once, then cached on disk)."""
    assets = {}
    for i, frame in enumerate(caustic_frames(world.seed + 5)):
        assets[f"caustic{i:02d}"] = frame
    assets.update(Room.make())
    assets.update(RockHaze.make(world.terrain))
    assets.update(Caustics.make(world))
    assets.update(Rays.make(world.seed + 13))
    assets.update(Waterfall.make(world))
    assets.update(Mist.make(world))
    assets.update(Grime.make(world.seed + 53))
    return assets


def build(world) -> Module:
    assets = cached_surfaces("render", world.seed, lambda: make_assets(world))
    state = RenderState(world)
    return Module(
        systems=[state],
        layers=[Room(assets), WaterBack(world.terrain), Caustics(state, world, assets),
                FilterPipes(), WaterFront(state, world, assets), Surface(state), Mist(state, world, assets),
                Lighting(world, assets), Glass(world)],
    )
