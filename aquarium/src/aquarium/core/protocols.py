"""Interfaces every module implements. Owned by the orchestrator.

Each package `aquarium/<module>/__init__.py` exposes:

    def build(world: World) -> Module

called once after pygame is initialised (display exists, may be headless).
`systems` are updated every frame in the fixed module order of core/app.py;
`layers` are drawn sorted by `z` (see core/layers.py).

Optional System methods (core calls them only if they exist, see `OptionalSystem`):
`fast_forward` for the time the game was closed, `save_state` / `load_state` for what the module
must keep between runs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

import pygame

if TYPE_CHECKING:
    from .world import World


class System(Protocol):
    def update(self, world: "World", dt: float) -> None:
        """Advance by dt real seconds (animation; it keeps running while frozen). For slow processes (hunger, chemistry,
        growth, ageing) use simulated minutes: `world.sim_dt_minutes` (= dt * world.minutes_per_second, both 0 while frozen)."""


class OptionalSystem(Protocol):
    """Methods a System MAY add. Core calls each one only on systems that define it."""

    def set_active(self, world: "World", active: bool) -> None:
        """Activate or silence resources when switching aquariums."""

    def fast_forward(self, world: "World", minutes: float) -> None:
        """Real mode, on start: the game was closed for `minutes` simulated minutes (up to
        config.CATCH_UP_MAX_DAYS). Apply the slow processes analytically or in coarse steps
        (hunger, water chemistry, algae, waste, growth, ageing): do not animate. Called once per
        system, in module order, after load_state; `world.clock_mode == "real"`."""

    def save_state(self, world: "World") -> dict:
        """JSON-serialisable state this module needs to restore the tank (real mode only).
        Fish, food, waste, water, clock and settings are saved by core already."""

    def load_state(self, world: "World", state: dict) -> None:
        """Restore what `save_state` returned (missing keys: keep defaults; never crash on old saves)."""


class Layer(Protocol):
    z: int

    def draw(self, screen: pygame.Surface, world: "World") -> None:
        """Draw onto the 1280x720 screen surface. Must not change world state."""


@dataclass
class Module:
    systems: list[System] = field(default_factory=list)
    layers: list[Layer] = field(default_factory=list)
