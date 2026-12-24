"""Export every procedural sound as WAV and check levels and loop seams.

Run from the project folder; files go to screenshots/audio/ (git-ignored):

    PYTHONPATH=src conda run -n aquarium python -m aquarium.audio.export_wavs

`ambience_preview.wav` is the idle mix (loops + air-stone bubbles) at the default volume.
Exit code 1 if a sound exceeds its level or a loop seam would click.
"""

from __future__ import annotations

import sys
import time
import wave
from pathlib import Path

import numpy as np

from aquarium.core import config as C
from aquarium.core.world import World

from . import synth
from .system import pan

SAMPLE_RATE = 44100
BUBBLE_MAX = 0.12  # air-stone loop, blips and glugs together
AUDIO_DIR = Path(__file__).resolve().parents[3] / "screenshots" / "audio"


def write_wav(path: Path, data: np.ndarray) -> None:
    """Write a float array, mono (N,) or stereo (N, 2), as 16-bit WAV."""
    pcm = np.round(np.clip(data, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1 if pcm.ndim == 1 else pcm.shape[1])
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes(pcm.tobytes())


def seam_ratio(x: np.ndarray) -> float:
    """Jump across the loop point relative to the 99.9th percentile sample step."""
    steps = np.abs(np.diff(x))
    return float(abs(x[0] - x[-1]) / max(np.percentile(steps, 99.9), 1e-9))


def bubbles(bank: dict[str, list[np.ndarray]], seconds: float = 60.0) -> np.ndarray:
    """Offline approximation of the air stone alone (loop, blips, glugs) at volume 1."""
    n = int(seconds * SAMPLE_RATE)
    source = np.array(pan(C.AIR_OUTLET[0]))
    out = np.resize(bank["airstone"][0], n)[:, None] * source
    rng = np.random.default_rng(1)

    def scatter(name: str, low: float, gap) -> None:
        t = 0.3
        while t < seconds - 0.5:
            b = bank[name][int(rng.integers(len(bank[name])))]
            i = int(t * SAMPLE_RATE)
            out[i:i + len(b)] += b[:, None] * source * rng.uniform(low, 1.0)
            t += gap()

    scatter("bubble", 0.4, lambda: rng.uniform(0.05, 0.12) if rng.random() < 0.3
            else 0.15 + rng.exponential(0.35))
    scatter("glug", 0.6, lambda: rng.uniform(2.0, 4.0))
    return out


def ambience(bank: dict[str, list[np.ndarray]], volume: float, seconds: float = 20.0) -> np.ndarray:
    """Offline approximation of the idle mix."""
    n = int(seconds * SAMPLE_RATE)
    out = bubbles(bank, seconds)
    world = World()
    for name, x in (("filter", 1000.0),
                    ("waterfall", world.terrain.waterfall_top[0] + world.terrain.waterfall_width)):
        out += np.resize(bank[name][0], n)[:, None] * pan(x)
    return out * volume


def export_all() -> bool:
    """Write all WAVs, print a level table, return True if every check passes."""
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    bank = synth.build_bank(SAMPLE_RATE, seed=0)
    print(f"synthesis: {time.perf_counter() - start:.2f} s")
    ok = True
    print(f"{'sound':<20}{'takes':>6}{'seconds':>9}{'peak':>8}{'rms':>9}{'seam':>7}")
    for name, takes in bank.items():
        for i, data in enumerate(takes):
            write_wav(AUDIO_DIR / (f"{name}.wav" if len(takes) == 1 else f"{name}_{i}.wav"), data)
        peak = max(float(np.abs(a).max()) for a in takes)
        rms = float(np.sqrt(np.mean(takes[0] ** 2)))
        if name in synth.LOOPS:
            ratio = seam_ratio(takes[0])
            bad_seam, seam = ratio > 1.5, f"{ratio:.2f}"
        else:  # one-shots must start and end silent
            bad_seam = any(max(abs(a[0]), abs(a[-1])) > 1e-3 for a in takes)
            seam = "-"
        bad = bad_seam or not np.isfinite(peak) or peak > synth.LEVELS[name] + 1e-4
        ok &= not bad
        print(f"{name:<20}{len(takes):>6}{len(takes[0]) / SAMPLE_RATE:>9.2f}{peak:>8.3f}"
              f"{rms:>9.4f}{seam:>7}{'  FAIL' if bad else ''}")
    air = float(np.abs(bubbles(bank)).max())
    ok &= air <= BUBBLE_MAX
    print(f"air stone group at volume 1: peak {air:.3f} (limit {BUBBLE_MAX})")
    mix = ambience(bank, volume=0.7)
    write_wav(AUDIO_DIR / "ambience_preview.wav", mix)
    print(f"ambience mix at volume 0.7: peak {np.abs(mix).max():.3f}, "
          f"rms L {np.sqrt(np.mean(mix[:, 0] ** 2)):.4f} R {np.sqrt(np.mean(mix[:, 1] ** 2)):.4f}")
    print(f"{'ALL OK' if ok else 'CHECK FAILED'}: {AUDIO_DIR}")
    return ok


if __name__ == "__main__":
    sys.exit(0 if export_all() else 1)
