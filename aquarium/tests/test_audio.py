"""Audio module: silent build without a device, clean synthesis, pan and PCM helpers."""

import numpy as np
import pygame
import pytest

from aquarium.audio import build, synth
from aquarium.audio.system import AudioSystem, pan, to_pcm
from aquarium.core.protocols import Module


@pytest.fixture(autouse=True, scope="module")
def _display_alive():
    """test_core's run() calls pygame.quit(); bring pygame and the display back if so."""
    if not pygame.get_init() or pygame.display.get_surface() is None:
        pygame.init()
        pygame.display.set_mode((1280, 720))
    yield

SR = 22050


def test_build_without_device_is_empty(world):
    mod = build(world)
    assert isinstance(mod, Module)
    assert mod.systems == [] and mod.layers == []  # dummy audio driver in tests


@pytest.fixture(scope="module")
def bank():
    return synth.build_bank(SR, seed=1)


def test_bank_has_every_sound(bank):
    expected = {"filter", "waterfall", "airstone", "scrub", "siphon", "bubble", "glug",
                "water_change", "feed_rustle", "feed_plop", "tap", "mist", "click", "gulp",
                "splash", "food_eaten"}
    assert expected <= set(bank)


def test_synth_arrays_are_clean(bank):
    for name, takes in bank.items():
        assert takes, name
        for a in takes:
            assert isinstance(a, np.ndarray) and a.ndim == 1 and len(a) > 0, name
            assert np.isfinite(a).all(), name
            assert np.abs(a).max() <= 1.0, f"{name} clips"
            assert np.abs(a).max() > 0.001, f"{name} is silent"
            assert abs(float(a.mean())) < 0.05, f"{name} has a DC offset"


def test_loops_are_long_enough_to_loop(bank):
    for name in ("filter", "waterfall", "airstone"):
        assert len(bank[name][0]) / SR >= 1.0, name


def test_one_shots_are_short(bank):
    for name in ("tap", "click", "food_eaten", "feed_plop", "gulp", "bubble"):
        for a in bank[name]:
            assert len(a) / SR < 1.5, name


def test_variants_differ(bank):
    for name in ("tap", "splash", "food_eaten"):
        takes = bank[name]
        assert len(takes) >= 2
        assert not np.array_equal(takes[0], takes[1]), name


def test_bank_is_deterministic_per_seed():
    a = synth.build_bank(SR, seed=5)["tap"][0]
    b = synth.build_bank(SR, seed=5)["tap"][0]
    assert np.array_equal(a, b)


def test_pan_is_constant_power_and_ordered():
    l0, r0 = pan(0)
    lm, rm = pan(640)
    l1, r1 = pan(1280)
    assert l0 > r0 and r1 > l1
    assert lm == pytest.approx(rm)
    for x in (0, 300, 640, 1000, 1280):
        left, right = pan(x)
        assert left ** 2 + right ** 2 == pytest.approx(1.0)


@pytest.mark.parametrize("size,dtype", [(-16, np.int16), (-8, np.int8)])
def test_to_pcm_clips_and_shapes(size, dtype):
    x = np.array([-2.0, -0.5, 0.0, 0.5, 2.0])
    mono = to_pcm(x, size, 1)
    stereo = to_pcm(x, size, 2)
    assert mono.dtype == dtype and mono.shape == (5,)
    assert stereo.shape == (5, 2)
    assert mono.max() == np.iinfo(dtype).max or mono.max() <= np.iinfo(dtype).max
    assert mono[0] <= mono[1] <= mono[2] <= mono[3] <= mono[4]


def test_system_construction_does_not_need_mixer(world):
    sys_ = AudioSystem(world, clock=lambda: 0.0)
    assert sys_.sounds == {}


def test_shutter_and_snip_are_soft_short_and_quiet(bank):
    for name, longest in (("shutter", 0.4), ("snip", 0.3)):
        takes = bank[name]
        assert len(takes) >= 3, name
        assert not np.array_equal(takes[0], takes[-1]), name
        for a in takes:
            assert len(a) / SR < longest, name
            assert abs(a[0]) < 1e-3 and abs(a[-1]) < 1e-3, f"{name} clicks at the edges"
            assert np.abs(a).max() <= synth.LEVELS[name] + 1e-6
            assert np.abs(a).max() <= synth.LEVELS["tap"], name  # never louder than a glass tap
            freq = np.fft.rfftfreq(len(a), 1.0 / SR)
            spec = np.abs(np.fft.rfft(a))
            assert (spec * freq).sum() / spec.sum() < 3500, f"{name} is not muffled"


def test_photo_and_pruned_queue_panned_one_shots(world):
    sys_ = AudioSystem(world, clock=lambda: 0.0)
    sys_.register_events()
    world.events.emit("photo")
    world.events.emit("pruned", plant_id="p1", pos=pygame.Vector2(200, 400), amount=0.3)
    assert ("shutter", 640.0, 1.0) in sys_.queue
    assert ("snip", 200.0, 1.0) in sys_.queue
    left, right = pan(200)
    assert left > right


def test_photo_and_pruned_are_silent_when_muted(world):
    sys_ = AudioSystem(world, clock=lambda: 0.0)
    sys_.register_events()
    sys_.master = 0.0  # what update() sets while world.muted
    world.events.emit("photo")
    world.events.emit("pruned", plant_id="p1", pos=pygame.Vector2(900, 400), amount=0.3)
    for name, x, gain in sys_.queue:
        sys_._one_shot(name, x, gain, 0.0)
    assert sys_.voices == []


def test_snip_is_rate_limited(world):
    sys_ = AudioSystem(world, clock=lambda: 0.0)
    allowed = [sys_._allow("snip", 0.0) for _ in range(10)]
    assert sum(allowed) == 4
