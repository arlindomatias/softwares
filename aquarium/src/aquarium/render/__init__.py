"""Water, light and glass rendering. Owner: render agent.

Layers: ROOM, WATER_BACK, CAUSTICS, WATER_FRONT, SURFACE, MIST, LIGHTING, GLASS.
All textures are generated in :func:`build`; :class:`RenderState` holds what moves.
"""

from __future__ import annotations

from aquarium.core.cache import cached_surfaces
from aquarium.core.protocols import Module

from .air import Mist
from .fx import Rays, Waterfall, WaterFront
from . import marine as M
from .profile import FRESH, Profile, profile_for
from .glass import Glass, Grime, Lighting
from .pipes import FilterPipes
from .state import RenderState
from .water import Caustics, Room, RockHaze, Surface, WaterBack, caustic_frames


def make_assets(world, prof: Profile = FRESH) -> dict:
    """Every expensive static texture of the package (painted once, then cached on disk)."""
    assets = {}
    for i, frame in enumerate(caustic_frames(world.seed + 5, prof.caustic, prof.marine)):
        assets[f"caustic{i:02d}"] = frame
    assets.update(Room.make(prof))
    assets.update(RockHaze.make(world.terrain, prof))
    assets.update(Caustics.make(world))
    assets.update(Rays.make(world.seed + 13, prof.ray))
    if world.terrain.has_waterfall:
        assets.update(Waterfall.make(world))
    assets.update(Mist.make(world, prof))
    assets.update(Grime.make(world.seed + 53, prof))
    if prof.marine:
        lamps = list(world.terrain.lamps)
        assets["wall"] = M.make_wall(world.seed, prof.top, lamps)
        assets["actinic"] = M.make_actinic(prof.top, world.terrain, lamps)
        assets["lampglow"] = M.make_lampglow(prof.top, lamps)[0]
        assets.update(M.make_mist(world.seed, prof.fog))
    return assets


def build(world) -> Module:
    prof = profile_for(world)
    # Marine artwork has its own cache entry; the freshwater one keeps its original name.
    assets = cached_surfaces(prof.name, world.seed, lambda: make_assets(world, prof))
    state = RenderState(world)
    glow = []
    if prof.marine:
        gx, gy, _, _ = M.glow_rect(prof.top, list(world.terrain.lamps))
        glow = [M.LampGlow(assets, (gx, gy))]
    return Module(
        systems=[state],
        layers=[*([M.Wall(assets, prof.top)] if prof.marine else [Room(assets, prof)]), WaterBack(world.terrain, prof), Caustics(state, world, assets, prof),
                FilterPipes(tuple(prof.outlet), prof.marine), WaterFront(state, world, assets, prof),
                Surface(state, prof, world), Mist(state, world, assets, prof),
                Lighting(world, assets, prof), *glow, Glass(world, prof)],
    )
