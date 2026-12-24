"""Scenery = hardscape (backdrop, land, moss, substrate, rocks, wood) + plants.

This file is owned by the orchestrator: it only merges the two sub-modules.
`hardscape.py` (hardscape agent) and `plants.py` (plants agent) each expose
`build(world) -> Module`.
"""
from aquarium.core.protocols import Module

from . import hardscape, plants


def build(world) -> Module:
    a = hardscape.build(world)
    b = plants.build(world)
    return Module(systems=a.systems + b.systems, layers=a.layers + b.layers)
