"""Tools, toolbar, HUD and controls (the only reader of `world.input`)."""

from __future__ import annotations

from aquarium.core.protocols import Module

from .controller import UI, clear_caches


def build(world) -> Module:
    """One object is both the input system and the UI layer."""
    clear_caches()
    ui = UI(world)
    return Module(systems=[ui], layers=[ui])
