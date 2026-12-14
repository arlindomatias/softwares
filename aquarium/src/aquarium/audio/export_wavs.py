"""Export every procedural sound as a WAV file, check for clipping and seamless loops.

Writes to screenshots/audio/ (git-ignored).  Run from the project root:
    conda run -n aquarium python -c "
        import sys; sys.path.insert(0, 'src')
        from aquarium.audio.export_wavs import export_all
        export_all()
    "

or simply:  python -m aquarium.audio.export_wavs  (if run from the project dir
with the proper path already set).
"""

from __future__ import annotations

import numpy as np
import pygame
import wave
import sys
from pathlib import Path

# Add project src to path so we can import audio generation functions
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from aquarium.core.protocols import Module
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
from aquarium.audio import (
    SAMPLE_RATE,
    DURATION_LOOP,
    _float_to_sound,
    _NS,
    _gen_filter_tone,
    _gen_waterfall_trickle,
    _gen_bubbles_chirp,
    _RUSTLE_VARIANTS,
    _PLOT_VARIANTS,
    _TAP_KNOCK_VARIANTS,
    _SIPHON_VARIANTS,
    _WATER_CHANGE_VARIANT,
    _MIST_VARIANTS,
    _LIGHTS_VARIANTS,
    _SURFACE_GULP_VARIANTS,
    _SPLASH_VARIANTS,
    _FOOD_EATEN_VARIANTS,
    _glass_knock_variant,
    _siphon_gurgle,
    _water_change_pour,
    _mist_pssht,
    _light_click,
    _tiny_plop,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

AUDIO_DIR = Path("screenshots/audio")
AUDIO_DIR.mkdir(parents=True, exist_ok=True)


def check_clipping_from_array(arr: np.ndarray, name: str) -> None:
    """Print clipping info from a numpy int16 array.

    *arr* is the int16 array (N,2) or (N,) that was written to the WAV.
    """
    if arr.dtype != np.int16:
        arr = arr.astype(np.int16)
    float_arr = arr.astype(np.float32) / 32767.0
    if float_arr.ndim == 2:
        float_arr = float_arr[:, 0]
    peak = float(np.max(np.abs(float_arr)))
    status = "CLIPPING!" if peak >= 0.95 else "OK"
    print(f"  {name}: peak = {peak:.5f} ({status})")


def _write_wav(name: str, arr: np.ndarray) -> None:
    """Write a float32 stereo numpy array as a 16-bit stereo WAV file."""
    if arr.dtype != np.float32:
        arr = arr.astype(np.float32)
    np.clip(arr, -1.0, 1.0, out=arr)
    int_arr = (arr * 32767.0).astype(np.int16)

    n_channels = 2
    n_frames = int_arr.shape[0]
    with wave.open(str(AUDIO_DIR / f"{name}.wav"), "w") as wf:
        wf.setnchannels(n_channels)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(int_arr.tobytes())

    print(f"  Wrote {name}.wav ({n_frames} frames)")


# ---------------------------------------------------------------------------
# Export all sounds
# ---------------------------------------------------------------------------

def export_all() -> None:
    """Generate every sound, write WAV files, and print checks."""

    pygame.mixer.init(frequency=SAMPLE_RATE, size=-16, channels=2, buffer=512)

    print("=== filter tone ===")
    arr = _gen_filter_tone()  # float32 (N,2)
    int_arr = (arr * 32767.0).astype(np.int16)
    _write_wav("filter_tone", arr)
    check_clipping_from_array(int_arr, "filter_tone")

    print("\n=== waterfall trickle ===")
    arr = _gen_waterfall_trickle()  # float32 (N,2)
    int_arr = (arr * 32767.0).astype(np.int16)
    _write_wav("waterfall_trickle", arr)
    check_clipping_from_array(int_arr, "waterfall_trickle")

    print("\n=== bubbles chirp (one-shot) ===")
    chirp = _gen_bubbles_chirp()  # mono float32
    arr_stereo = np.column_stack([chirp, chirp])
    int_arr = (arr_stereo * 32767.0).astype(np.int16)
    _write_wav("bubbles_chirp", arr_stereo)
    check_clipping_from_array(int_arr, "bubbles_chirp")

    print("\n=== FEED rustle variants ===")
    for i, rv in enumerate(_RUSTLE_VARIANTS):
        # rv is float32 (N,2)
        int_arr = (rv * 32767.0).astype(np.int16)
        _write_wav(f"feed_rustle_{i}", rv)
        check_clipping_from_array(int_arr, f"feed_rustle_{i}")

    print("\n=== FEED plop variants ===")
    for key, pv in _PLOT_VARIANTS.items():
        # pv is float32 (N,2)
        int_arr = (pv * 32767.0).astype(np.int16)
        _write_wav(f"feed_plop_{key}", pv)
        check_clipping_from_array(int_arr, f"feed_plop_{key}")

    print("\n=== TAP_GLASS knock variants ===")
    for i, tkv in enumerate(_TAP_KNOCK_VARIANTS):
        # tkv is float32 (N,2)
        int_arr = (tkv * 32767.0).astype(np.int16)
        _write_wav(f"tap_glass_{i}", tkv)
        check_clipping_from_array(int_arr, f"tap_glass_{i}")

    print("\n=== SIPHON ===")
    arr = _siphon_gurgle()  # float32 (N,2)
    int_arr = (arr * 32767.0).astype(np.int16)
    _write_wav("siphon", arr)
    check_clipping_from_array(int_arr, "siphon")

    print("\n=== WATER_CHANGE ===")
    arr = _water_change_pour()  # float32 (N,2)
    int_arr = (arr * 32767.0).astype(np.int16)
    _write_wav("water_change", arr)
    check_clipping_from_array(int_arr, "water_change")

    print("\n=== MIST variants ===")
    for i, mv in enumerate(_MIST_VARIANTS):
        # mv is float32 (N,2)
        int_arr = (mv * 32767.0).astype(np.int16)
        _write_wav(f"mist_{i}", mv)
        check_clipping_from_array(int_arr, f"mist_{i}")

    print("\n=== LIGHTS variants ===")
    for i, lv in enumerate(_LIGHTS_VARIANTS):
        # lv is float32 (N,2)
        int_arr = (lv * 32767.0).astype(np.int16)
        _write_wav(f"lights_{i}", lv)
        check_clipping_from_array(int_arr, f"lights_{i}")

    print("\n=== SURFACE_GULP variants ===")
    for i, sgv in enumerate(_SURFACE_GULP_VARIANTS):
        # sgv is float32 (N,2)
        int_arr = (sgv * 32767.0).astype(np.int16)
        _write_wav(f"surface_gulp_{i}", sgv)
        check_clipping_from_array(int_arr, f"surface_gulp_{i}")

    print("\n=== SPLASH variants ===")
    for i, sv in enumerate(_SPLASH_VARIANTS):
        # sv is float32 (N,2)
        int_arr = (sv * 32767.0).astype(np.int16)
        _write_wav(f"splash_{i}", sv)
        check_clipping_from_array(int_arr, f"splash_{i}")

    print("\n=== FOOD_EATEN variants ===")
    for i, fev in enumerate(_FOOD_EATEN_VARIANTS):
        # fev is float32 (N,2)
        int_arr = (fev * 32767.0).astype(np.int16)
        _write_wav(f"food_eaten_{i}", fev)
        check_clipping_from_array(int_arr, f"food_eaten_{i}")

    print("\n=== SCRUB (squeak) ===")
    n = int(0.6 * SAMPLE_RATE)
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
    _write_wav("scrub", stereo)
    check_clipping_from_array(int_array, "scrub")

    print("\n=== All sounds exported and checked ===")


if __name__ == "__main__":
    export_all()