"""Saltwater audio: marine bank and set_active without a mixer."""

import numpy as np

from aquarium.audio import synth
from aquarium.audio.system import AudioSystem
from aquarium.core.world import World

SR = 22050


def test_marine_bank_has_no_waterfall_or_glug_and_has_circulation_and_waves():
    bank = synth.build_marine_bank(SR, seed=1)
    assert "waterfall" not in bank and "glug" not in bank
    assert "circulation" in bank and "wave" in bank
    for name in ("airstone", "tap", "feed_plop", "water_change", "click"):
        assert name in bank, name


def test_marine_bank_never_clips_or_goes_silent_or_nan():
    bank = synth.build_marine_bank(SR, seed=1)
    for name, takes in bank.items():
        assert takes, name
        for a in takes:
            assert np.isfinite(a).all(), name
            assert np.abs(a).max() <= 1.0, f"{name} clips"
            assert np.abs(a).max() > 0.001, f"{name} is silent"


def test_freshwater_bank_unchanged():
    bank = synth.build_bank(SR, seed=1)
    assert "waterfall" in bank and "glug" in bank and "circulation" not in bank


def test_set_active_works_without_mixer_and_clears_pending_sounds():
    w = World(seed=1, tank_id="saltwater")
    s = AudioSystem(w)
    assert s.marine
    s.register_events()
    s.queue.append(("tap", 100.0, 1.0))
    s.delayed.append((1e9, "feed_plop", 100.0, 1.0))
    s.set_active(w, False)
    assert not s.active and not s.queue and not s.delayed and s.master == 0.0
    from aquarium.core import events as E
    import pygame
    w.events.emit(E.TAP_GLASS, pos=pygame.Vector2(100, 400), strength=1.0)
    w.events.emit(E.FEED, pos=pygame.Vector2(100, 300), amount=5)
    assert not s.queue and not s.delayed, "an inactive tank must stay silent"
    s.set_active(w, True)
    w.events.emit(E.TAP_GLASS, pos=pygame.Vector2(100, 400), strength=1.0)
    assert s.queue


def test_fresh_audio_system_is_not_marine():
    assert not AudioSystem(World(seed=1)).marine
