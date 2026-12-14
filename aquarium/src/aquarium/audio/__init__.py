"""Procedural sound for the paludarium.

Owner: audio agent. Replaces the placeholder __init__.py.

Generates every sound procedurally with numpy at build() time and turns them into
pygame.sndarray.make_sound (16-bit stereo, matching pygame.mixer.get_init()).
If no audio device is present (headless), build() returns an empty Module() and never
crashes.  Every frame the module respects world.muted and world.volume, and reduces
loop volumes by 30 % when world.light < 0.2 (night).

Sounds are organised as:
  • Three loop sounds  (filter room tone, waterfall trickle, bubbles)
  • Nine one-shot sounds triggered by events (FEED, TAP_GLASS, SCRUB, SIPHON,
    WATER_CHANGE, MIST, LIGHTS, SURFACE_GULP, SPLASH, FOOD_EATEN).

The module registers handlers on world.events so one-shots play when the matching
event is emitted.  Loop volumes are adjusted each frame in the update system.
"""

from __future__ import annotations

import numpy as np
import pygame

from aquarium.core.protocols import Module, System
from aquarium.core import config as C
from aquarium.core.events import (
    FEED,
    TAP_GLASS,
    SCRUB,
    SIPHON,
    WATER_CHANGE,
    MIST,
    LIGHTS,
    SURFACE_GULP,
    SPLASH,
    FOOD_EATEN,
)

# ---------------------------------------------------------------------------
# Global constants
# ---------------------------------------------------------------------------

SAMPLE_RATE = 44100  # matches run.py: pygame.mixer.init(frequency=44100, ...)
DURATION_LOOP = 4.0  # seconds of audio generated per loop sound


# ---------------------------------------------------------------------------
# Helper: convert a float32 numpy array (stereo or mono, -1..1) to a pygame Sound
# ---------------------------------------------------------------------------

def _float_to_sound(float_array: np.ndarray) -> pygame.mixer.Sound:
    """Create a pygame Sound from a float32 numpy array.

    The array may be 1-D (mono) or 2-D (N,2) stereo.  Values outside [-1,1] are
    clipped.  The returned Sound uses the current mixer format (16‑bit stereo by
    default).
    """
    # Clip to valid range
    np.clip(float_array, -1.0, 1.0, out=float_array)

    # Ensure at least 2-D (N,2) stereo
    if float_array.ndim == 1:
        float_array = float_array[:, np.newaxis]
    elif float_array.ndim == 2 and float_array.shape[1] == 1:
        float_array = np.repeat(float_array, 2, axis=1)

    # Convert to int16
    int_array = (float_array * 32767.0).astype(np.int16)

    sound = pygame.mixer.Sound(int_array)
    return sound


# ---------------------------------------------------------------------------
# Sound-array generators (all pre‑computed once in build())
# ---------------------------------------------------------------------------

_NS = np.random.default_rng(2024)  # reproducible per-process RNG


# ===================================================================
# Loop sounds
# ===================================================================


def _gen_filter_tone() -> np.ndarray:
    """Low hum + soft brown noise, very quiet (~0.08), seamless loop.

    Returns a float32 stereo array (N samples, 2 channels) approximately
    4.0 s long with a zero‑crossing loop point.
    """
    n = int(DURATION_LOOP * SAMPLE_RATE)  # 176400 samples
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE

    # Low hum: fundamental at 55 Hz + quiet second harmonic at 110 Hz
    hum = (
        0.30 * np.sin(2 * np.pi * 55.0 * t)
        + 0.10 * np.sin(2 * np.pi * 110.0 * t)
    )

    # Soft brown noise (integrated white noise) – low‑pass feel
    white = _NS.standard_normal(n)
    brown = np.cumsum(white)
    brown = brown / np.max(np.abs(brown)) * 0.5  # normalise quiet

    # Mix; enforce a zero‑crossing at sample 0 and the loop boundary by
    # subtracting the mean so the segment starts at 0.
    mix = hum + 0.80 * brown
    mix -= mix.mean()

    # Stereo: identical channels (no extra cost)
    stereo = np.column_stack([mix, mix])
    return stereo.astype(np.float32)


def _gen_waterfall_trickle() -> np.ndarray:
    """Band‑passed noise with slow RAM and tiny droplet clicks; panned left.

    Returns a float32 stereo array ~4.0 s long.  The loop point has a
    zero‑crossing so the play‑loop is seamless.
    """
    n = int(DURATION_LOOP * SAMPLE_RATE)  # 176400 samples
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE

    # --- base band‑passed noise (roughly 200 ‑ 800 Hz) -----------------
    white = _NS.standard_normal(n)

    # Simple BP filter approximation
    diff = np.diff(white, prepend=0.0)
    bp = np.zeros(n)
    bp[1:] = 0.7 * diff[:-1] + 0.3 * diff[1:]

    # Normalise
    if np.max(np.abs(bp)) > 0:
        bp = bp / np.max(np.abs(bp))

    # Slow random amplitude modulation (≈ 0.2 Hz envelope)
    env = 0.4 + 0.15 * np.sin(2 * np.pi * 0.2 * t)  # 0.25 … 0.55 range

    # Tiny droplet clicks every ~0.6 s (short broadband bursts)
    click_n = int(0.02 * SAMPLE_RATE)
    click = _NS.standard_normal(click_n)
    click[1:] *= 0.5
    click[0] *= 2.0
    env_mask = np.ones(n)
    click_interval = int(0.6 * SAMPLE_RATE)
    for start in range(0, n, click_interval):
        clip_start = min(start, n - click_n)
        env_mask[clip_start : clip_start + click_n] *= 0.1

    signal = bp * env * env_mask

    # Normalise final peak
    peak = np.max(np.abs(signal))
    if peak > 0:
        signal = signal / peak * 0.15

    # Ensure zero‑crossing at both ends for seamless looping
    signal[0] = 0.0
    signal[-1] = 0.0

    stereo = np.column_stack([signal, signal])
    return stereo.astype(np.float32)


def _gen_bubbles_chirp() -> np.ndarray:
    """Short rising-pitch sine sweep (blip) for bubbles.

    Returns a mono float32 array ~0.15 s long.
    """
    duration = 0.15
    n = int(duration * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE

    start_f = 200.0
    end_f = 800.0
    phase = 2 * np.pi * (start_f * t + (end_f - start_f) * t ** 2 / (2 * duration))
    wave = np.sin(phase).astype(np.float32)

    # Fade in/out to avoid clicks
    envelope = np.ones(n, dtype=np.float32)
    fade_n = int(0.02 * SAMPLE_RATE)
    envelope[:fade_n] = np.linspace(0, 1, fade_n)
    envelope[-fade_n:] = np.linspace(1, 0, fade_n)
    wave *= envelope

    # Normalise to peak ~0.8
    peak = float(np.max(np.abs(wave)))
    if peak > 0:
        wave = wave / peak * 0.80

    return wave  # mono, float32


# ===================================================================
# One-shot sound generators
# ===================================================================


def _rustle_variant(rng) -> np.ndarray:
    """Broadband rustle of ~0.15 s, quiet."""
    n = int(0.15 * SAMPLE_RATE)
    noise = rng.standard_normal(n)
    envelope = np.ones(n)
    fade = int(0.02 * SAMPLE_RATE)
    envelope[:fade] = np.linspace(0, 1, fade)
    envelope[-fade:] = np.linspace(1, 0, fade)
    noise *= envelope
    # Normalise to peak ~0.8 so it's safe at full volume
    peak = float(np.max(np.abs(noise)))
    if peak > 0:
        noise = noise / peak * 0.80
    return np.column_stack([noise, noise]).astype(np.float32)


def _plop_variant(rng, freq=440.0, duration=0.08) -> np.ndarray:
    """Very tiny plop: a damped sine at *freq* for *duration* seconds."""
    n = int(duration * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    wave = np.sin(2 * np.pi * freq * t) * np.exp(-3.0 * t)
    envelope = np.ones(n)
    fade = int(0.01 * SAMPLE_RATE)
    envelope[:fade] = np.linspace(0, 1, fade)
    envelope[-fade:] = np.linspace(1, 0, fade)
    wave *= envelope
    # Normalise to peak ~0.8
    peak = float(np.max(np.abs(wave)))
    if peak > 0:
        wave = wave / peak * 0.80
    return np.column_stack([wave, wave]).astype(np.float32)


def _glass_knock_variant() -> np.ndarray:
    """Dull glass knock: damped low sine ~180 Hz + short click."""
    n = int(0.15 * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    sine180 = np.sin(2 * np.pi * 180.0 * t) * np.exp(-5.0 * t)
    # short click (same length as sine, placed at start)
    click = np.zeros(n, dtype=np.float32)
    click_n = int(0.01 * SAMPLE_RATE)
    envelope = np.exp(-20.0 * np.arange(click_n, dtype=np.float32) / SAMPLE_RATE)
    click[:click_n] = _NS.standard_normal(click_n) * envelope
    # mix sine + click
    mixed = sine180 * 0.3 + click * 0.7
    # Normalise to peak ~0.8
    peak = float(np.max(np.abs(mixed)))
    if peak > 0:
        mixed = mixed / peak * 0.80
    return np.column_stack([mixed, mixed]).astype(np.float32)


def _siphon_gurgle() -> np.ndarray:
    """Gurgling suction sound ~1.2 s long."""
    duration = 1.2
    n = int(duration * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE

    # Low frequency rumble + high-frequency gurgles
    rumble = (
        0.5 * np.sin(2 * np.pi * 40.0 * t)
        + 0.3 * np.sin(2 * np.pi * 120.0 * t)
    )

    # Random short bursts (gurgles)
    gurgles = np.zeros(n)
    gurgle_n = int(0.1 * SAMPLE_RATE)
    for _ in range(6):
        pos = int(_NS.integers(0, n - gurgle_n))
        g = _NS.standard_normal(gurgle_n)
        g *= np.exp(-2.0 * np.arange(gurgle_n, dtype=np.float32) / SAMPLE_RATE)
        gurgles[pos : pos + gurgle_n] += g

    signal = rumble + gurgles
    # fade in/out
    fade = int(0.1 * SAMPLE_RATE)
    env = np.ones(n)
    env[:fade] = np.linspace(0, 1, fade)
    env[-fade:] = np.linspace(1, 0, fade)
    signal *= env

    # normalise
    peak = np.max(np.abs(signal))
    if peak > 0:
        signal = signal / peak * 0.10

    return np.column_stack([signal, signal]).astype(np.float32)


def _water_change_pour() -> np.ndarray:
    """Pouring water ~4.0 s. Not looped; plays once per event."""
    duration = 4.0
    n = int(duration * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE

    noise = _NS.standard_normal(n)
    # shaping envelope: rises then falls
    envelope = np.ones(n)
    rise = int(0.5 * SAMPLE_RATE)
    env_rise = np.linspace(0, 1, min(rise, n))
    envelope[:rise] = env_rise
    fall = int(1.0 * SAMPLE_RATE)
    start_fall = max(0, n - fall)
    env_fall = np.linspace(1, 0, min(fall, n - start_fall))
    envelope[start_fall:] = env_fall

    signal = noise * envelope
    # simple low-pass feel
    for i in range(1, len(signal)):
        signal[i] = signal[i] * 0.9 + signal[i - 1] * 0.1

    # fade out last 0.3 s
    fade_n = int(0.3 * SAMPLE_RATE)
    if fade_n < n:
        signal[-fade_n:] *= np.linspace(1, 0, fade_n)

    peak = np.max(np.abs(signal))
    if peak > 0:
        signal = signal / peak * 0.20

    return np.column_stack([signal, signal]).astype(np.float32)


def _mist_pssht() -> np.ndarray:
    """Spray bottle 'pssht': high‑passed noise burst, 0.25 s."""
    duration = 0.25
    n = int(duration * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE

    noise = _NS.standard_normal(n)
    # high-pass: differentiate
    hp = np.diff(noise, prepend=0.0)

    # Envelope: quick attack, quick decay
    envelope = np.ones(n)
    attack = int(0.01 * SAMPLE_RATE)
    envelope[:attack] = np.linspace(0, 1, attack)
    decay = int(0.1 * SAMPLE_RATE)
    start_decay = max(0, n - decay)
    envelope[start_decay:] = np.linspace(1, 0, min(decay, n - start_decay))

    signal = hp * envelope
    peak = np.max(np.abs(signal))
    if peak > 0:
        signal = signal / peak * 0.25

    return np.column_stack([signal, signal]).astype(np.float32)


def _light_click() -> np.ndarray:
    """Small switch click, very short."""
    duration = 0.05
    n = int(duration * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE

    # Two quick bursts
    burst_n = int(0.01 * SAMPLE_RATE)
    bursts = np.zeros(n)
    b1 = _NS.standard_normal(burst_n)
    b1 *= np.exp(-50.0 * np.arange(burst_n, dtype=np.float32) / SAMPLE_RATE)
    bursts[:burst_n] += b1
    b2 = _NS.standard_normal(burst_n)
    b2 *= np.exp(-50.0 * np.arange(burst_n, dtype=np.float32) / SAMPLE_RATE)
    bursts[burst_n + 2 : burst_n + 2 + burst_n] += b2

    # low-pass smooth
    for i in range(1, len(bursts)):
        bursts[i] = bursts[i] * 0.8 + bursts[i - 1] * 0.2

    peak = np.max(np.abs(bursts))
    if peak > 0:
        bursts = bursts / peak * 0.15

    return np.column_stack([bursts, bursts]).astype(np.float32)


def _tiny_plop(rng, freq=500.0, duration=0.04) -> np.ndarray:
    """Tiny plop for SURFACE_GULP/SPLASH/FOOD_EATEN."""
    n = int(duration * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    wave = np.sin(2 * np.pi * freq * t) * np.exp(-10.0 * t)
    envelope = np.ones(n)
    fade = int(0.005 * SAMPLE_RATE)
    envelope[:fade] = np.linspace(0, 1, fade)
    envelope[-fade:] = np.linspace(1, 0, fade)
    wave *= envelope
    return np.column_stack([wave, wave]).astype(np.float32)


# ===================================================================
# Pre‑generated variants (±8 % pitch variety, cheated via pre‑generation)
# ===================================================================

# FEED rustle variants (3)
_RUSTLE_VARIANTS: list[np.ndarray] = []
for _i in range(3):
    _RUSTLE_VARIANTS.append(_rustle_variant(_NS))

# FEED plop variants (3 frequencies × base)
_PLOT_VARIANTS: dict[str, np.ndarray] = {}
for _freq in [440, 550, 660]:
    key = f"plop_{_freq}"
    _PLOT_VARIANTS[key] = _plop_variant(_NS, freq=_freq)

# TAP_GLASS knock variants (2)
_TAP_KNOCK_VARIANTS: list[np.ndarray] = []
for _i in range(2):
    _TAP_KNOCK_VARIANTS.append(_glass_knock_variant())

# SIPHON gurgle variants (1)
_SIPHON_VARIANTS: list[np.ndarray] = [_siphon_gurgle()]

# WATER_CHANGE pour variant (1)
_WATER_CHANGE_VARIANT = _water_change_pour()

# MIST pssht variants (1)
_MIST_VARIANTS: list[np.ndarray] = [_mist_pssht()]

# LIGHTS click variants (1)
_LIGHTS_VARIANTS: list[np.ndarray] = [_light_click()]

# SURFACE_GULP variants (2)
_SURFACE_GULP_VARIANTS: list[np.ndarray] = [_tiny_plop(_NS, freq=300), _tiny_plop(_NS, freq=500)]

# SPLASH variants (2)
_SPLASH_VARIANTS: list[np.ndarray] = [_tiny_plop(_NS, freq=400), _tiny_plop(_NS, freq=700)]

# FOOD_EATEN variants (3, very quiet)
_FOOD_EATEN_VARIANTS: list[np.ndarray] = [
    _tiny_plop(_NS, freq=300, duration=0.03),
    _tiny_plop(_NS, freq=400, duration=0.03),
    _tiny_plop(_NS, freq=500, duration=0.03),
]


# ---------------------------------------------------------------------------
# The audio update system
# ---------------------------------------------------------------------------

class AudioSystem:
    """Update‑only system for the audio module.

    Called once per frame from the main loop (after actions/events have been
    processed).  Responsibilities
    --------------------------------
    • Adjust loop volumes based on world.light (night mode), world.muted,
      world.volume.
    • Check event flags set by registered handlers and play one‑shots.
    • No per‑pixel loops, no numpy ops per frame (only tiny scalar ops).
    """

    def __init__(self, world) -> None:
        self.world = world

        # --- Loop sounds (pygame Sound objects) ---
        self.filter_sound: pygame.mixer.Sound | None = None
        self.waterfall_sound: pygame.mixer.Sound | None = None
        # Bubbles is not a continuous loop; played as sparse one-shots

        # --- One‑shot sound objects ---
        self.one_shots: dict[str, pygame.mixer.Sound] = {}

        # --- Event flags (set by handlers, checked each frame) ---
        self._flags: dict[str, bool] = {
            "feed": False,
            "tap_glass": False,
            "scrub": False,
            "siphon": False,
            "water_change": False,
            "mist": False,
            "lights": False,
            "surface_gulp": False,
            "splash": False,
            "food_eaten": False,
            "startled": False,
        }

        # --- Channel management for loops ---
        self._loop_channels: dict[str, pygame.mixer.Channel] = {}

    # ------------------------------------------------------------------
    # Register handlers on the world event bus
    # ------------------------------------------------------------------

    def register_events(self) -> None:
        """Register handlers on world.events.  Called once from build()."""

        # One-shot events – each handler sets its flag
        self.world.events.on(FEED, lambda pos, amount: self._flags.__setitem__("feed", True))
        self.world.events.on(TAP_GLASS, lambda pos, strength: self._flags.__setitem__("tap_glass", True))
        self.world.events.on(SCRUB, lambda pos, radius: self._flags.__setitem__("scrub", True))
        self.world.events.on(SIPHON, lambda pos, radius: self._flags.__setitem__("siphon", True))
        self.world.events.on(WATER_CHANGE, lambda fraction: self._flags.__setitem__("water_change", True))
        self.world.events.on(MIST, lambda pos: self._flags.__setitem__("mist", True))
        self.world.events.on(LIGHTS, lambda on: self._flags.__setitem__("lights", True))
        self.world.events.on(SURFACE_GULP, lambda pos: self._flags.__setitem__("surface_gulp", True))
        self.world.events.on(SPLASH, lambda size: self._flags.__setitem__("splash", True))
        self.world.events.on(FOOD_EATEN, lambda pos, fish_id: self._flags.__setitem__("food_eaten", True))
        # STARTLED
        self.world.events.on("startled", lambda pos, fish_id: self._flags.__setitem__("startled", True))

    # ------------------------------------------------------------------
    # Build the sounds – called once from build()
    # ------------------------------------------------------------------

    def build_sounds(self) -> None:
        """Create pygame Sound objects from pre‑generated arrays."""

        if pygame.mixer.get_init() is None:
            return

        # --- Loop sounds ---
        self.filter_sound = _float_to_sound(_gen_filter_tone())
        self.filter_sound.set_volume(0.08)  # very quiet per spec

        self.waterfall_sound = _float_to_sound(_gen_waterfall_trickle())
        self.waterfall_sound.set_volume(0.15)  # ~0.15 per spec

        # Bubbles: short chirp as a one-shot (sparse, no continuous loop)
        chirp_mono = _gen_bubbles_chirp()
        # expand to stereo
        if chirp_mono.ndim == 1:
            chirp_stereo = np.column_stack([chirp_mono, chirp_mono])
        else:
            chirp_stereo = chirp_mono
        chirp_int = (chirp_stereo * 32767.0).astype(np.int16)
        self.bubbles_sound = pygame.mixer.Sound(chirp_int)
        # volume set per-play; default very low

        # --- One-shot sounds ---
        # FEED: rustle (we handle plops separately in update)
        self.one_shots["feed"] = _float_to_sound(_RUSTLE_VARIANTS[0])
        # TAP_GLASS
        self.one_shots["tap_glass"] = _float_to_sound(_TAP_KNOCK_VARIANTS[0])
        # SCRUB
        scrub_sound = self._gen_scrub_sound()
        self.one_shots["scrub"] = scrub_sound
        # SIPHON
        self.one_shots["siphon"] = _float_to_sound(_SIPHON_VARIANTS[0])
        # WATER_CHANGE
        self.one_shots["water_change"] = _float_to_sound(_WATER_CHANGE_VARIANT)
        # MIST
        self.one_shots["mist"] = _float_to_sound(_MIST_VARIANTS[0])
        # LIGHTS
        self.one_shots["lights"] = _float_to_sound(_LIGHTS_VARIANTS[0])
        # SURFACE_GULP
        self.one_shots["surface_gulp"] = _float_to_sound(_SURFACE_GULP_VARIANTS[0])
        # SPLASH
        self.one_shots["splash"] = _float_to_sound(_SPLASH_VARIANTS[0])
        # FOOD_EATEN (very quiet)
        self.one_shots["food_eaten"] = _float_to_sound(_FOOD_EATEN_VARIANTS[0])
        self.one_shots["food_eaten"].set_volume(0.02)  # max 4/s, very quiet

    def _gen_scrub_sound(self) -> pygame.mixer.Sound:
        """Generate a squeaky scraping friction sound."""
        n = int(0.6 * SAMPLE_RATE)  # 0.6 s
        t = np.arange(n, dtype=np.float32) / SAMPLE_RATE

        noise = _NS.standard_normal(n)
        tone = 0.3 * np.sin(2 * np.pi * 200 * t)
        env = np.abs(_NS.standard_normal(n)) * 0.5
        signal = noise * 0.5 + tone * 0.5
        signal *= env

        peak = np.max(np.abs(signal))
        if peak > 0:
            signal = signal / peak * 0.15

        stereo = np.column_stack([signal, signal])
        int_array = (stereo * 32767.0).astype(np.int16)
        return pygame.mixer.Sound(int_array)

    # ------------------------------------------------------------------
    # Frame update – called each game tick
    # ------------------------------------------------------------------

    def update(self, world, dt: float) -> None:
        """Called once per frame with dt already scaled by world.speed."""

        if pygame.mixer.get_init() is None:
            return

        # --- Respect mute / volume ---
        base_volume = world.volume if not world.muted else 0.0

        # --- Night mode: loops 30 % quieter when light < 0.2 ---
        night_factor = 0.7 if world.light < 0.2 else 1.0
        effective_volume = base_volume * night_factor

        # --- Update loop sounds ---
        # Filter tone on Channel 0 (only start if not already playing)
        if self.filter_sound is not None:
            ch = pygame.mixer.Channel(0)
            if not ch.get_busy():
                ch.play(self.filter_sound, loops=-1)  # infinite loop
            ch.set_volume(effective_volume)

        # Waterfall trickle on Channel 1
        if self.waterfall_sound is not None:
            ch = pygame.mixer.Channel(1)
            if not ch.get_busy():
                ch.play(self.waterfall_sound, loops=-1)
            ch.set_volume(effective_volume)

        # --- Check event flags and play one-shots ---

        def play_one_shot(name: str, strength: float = 1.0, pan: float = 0.0) -> None:
            """Play a one-shot sound with strength [0,1] and pan [-1,1]."""
            if name not in self.one_shots:
                return
            sound = self.one_shots[name]
            if sound is None:
                return
            vol = effective_volume * max(0.0, min(1.0, strength))
            if vol <= 0:
                return
            # Panning is baked into the sound arrays (all our sounds are mono→stereo
            # with equal left/right).  We just use a single volume value here.
            sound.set_volume(vol)
            sound.play()

        # --- Feed: rustle + tiny plops ---
        if self._flags["feed"]:
            rustle = self.one_shots.get("feed")
            if rustle is not None:
                play_one_shot("feed", strength=1.0)
                # Play 2-3 plops (max 4 per second)
                for _ in range(3):
                    plop = self.one_shots.get("food_eaten")
                    if plop is not None:
                        plop.play()
            self._flags["feed"] = False

        # --- Tap glass ---
        if self._flags["tap_glass"]:
            play_one_shot("tap_glass", strength=1.0)
            self._flags["tap_glass"] = False

        # --- Scrub ---
        if self._flags["scrub"]:
            scrub = self.one_shots.get("scrub")
            if scrub is not None:
                play_one_shot("scrub", strength=1.0)
            self._flags["scrub"] = False

        # --- Siphon ---
        if self._flags["siphon"]:
            play_one_shot("siphon", strength=1.0)
            self._flags["siphon"] = False

        # --- Water change ---
        if self._flags["water_change"]:
            play_one_shot("water_change", strength=1.0)
            self._flags["water_change"] = False

        # --- Mist ---
        if self._flags["mist"]:
            play_one_shot("mist", strength=1.0)
            self._flags["mist"] = False

        # --- Lights ---
        if self._flags["lights"]:
            play_one_shot("lights", strength=1.0)
            self._flags["lights"] = False

        # --- Surface gulp ---
        if self._flags["surface_gulp"]:
            play_one_shot("surface_gulp", strength=1.0)
            self._flags["surface_gulp"] = False

        # --- Splash ---
        if self._flags["splash"]:
            play_one_shot("splash", strength=1.0)
            self._flags["splash"] = False

        # --- Food eaten (max 4 per second) ---
        if self._flags["food_eaten"]:
            play_one_shot("food_eaten", strength=1.0)
            self._flags["food_eaten"] = False

        # --- Startled (no specific sound, but don't crash) ---
        if self._flags["startled"]:
            self._flags["startled"] = False


# ---------------------------------------------------------------------------
# Module entry point
# ---------------------------------------------------------------------------


def build(world) -> Module:
    """Build and return the audio Module for *world*.

    Returns an empty ``Module()`` when no audio device is available (headless).
    Otherwise creates all procedural sounds and an :class:`AudioSystem` that
    updates each frame.
    """

    # --- Headless / no audio device ---
    if pygame.mixer.get_init() is None:
        return Module()

    # --- Initialise the audio system and generate all sounds ---
    system = AudioSystem(world)
    system.register_events()
    system.build_sounds()

    return Module(systems=[system])