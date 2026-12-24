"""Procedural sound for the paludarium.

Owner: audio agent. `synth` generates every sound with numpy, `system` plays them
in response to events and world state. Without an audio device (no mixer, or the
dummy driver of headless runs) `build` returns an empty Module.
"""

from __future__ import annotations

import os

import pygame

from aquarium.core.protocols import Module
from aquarium.core.world import World

from .system import AudioSystem


def build(world: World) -> Module:
    """Generate the sounds and return the audio module (empty without a device)."""
    # The dummy driver initialises the mixer successfully, so check it explicitly.
    if not pygame.mixer.get_init() or os.environ.get("SDL_AUDIODRIVER") == "dummy":
        return Module()
    system = AudioSystem(world)
    system.build_sounds()
    system.register_events()
    return Module(systems=[system])
