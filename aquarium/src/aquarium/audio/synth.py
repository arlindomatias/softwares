"""Pure numpy synthesis of every sound of the paludarium (no pygame here).

All functions return mono float32 arrays. Base levels (peak amplitude) are baked
into the samples through `LEVELS`, so channel volumes only carry master volume,
strength and pan.

Loops are exactly periodic (FFT-filtered noise, whole numbers of cycles, events
wrapped around the end), so their seam is seamless by construction.
"""

from __future__ import annotations

from typing import Callable

import numpy as np

# Peak amplitude of each sound at master volume 1.0, centre pan.
LEVELS: dict[str, float] = {
    "filter": 0.08,
    "waterfall": 0.15,
    "airstone": 0.05,
    "bubble": 0.07,
    "glug": 0.10,
    "scrub": 0.12,
    "siphon": 0.17,
    "water_change": 0.24,
    "feed_rustle": 0.09,
    "feed_plop": 0.11,
    "tap": 0.36,
    "mist": 0.15,
    "click": 0.16,
    "gulp": 0.09,
    "splash": 0.18,
    "food_eaten": 0.03,
    "coin_earn": 0.07,
    "coin_earn2": 0.08,
    "coin_spend": 0.06,
    "nope": 0.08,
    "release": 0.13,
    "rustle_small": 0.05,
    "frog_call": 0.05,
    "crab_click": 0.03,
    "shutter": 0.17,
    "snip": 0.14,
    # marine ambience (quieter than the freshwater loops)
    "marine_filter": 0.05,
    "circulation": 0.05,
    "marine_airstone": 0.02,
    "marine_bubble": 0.03,
    "wave": 0.04,
}

LOOPS = ("filter", "waterfall", "airstone", "scrub", "siphon")
PITCH_SPREAD = 0.08  # one-shots vary by +-8 %


# ---------------------------------------------------------------- building blocks

def _times(seconds: float, sr: int) -> np.ndarray:
    return np.arange(int(round(seconds * sr))) / sr


def _noise(n: int, sr: int, rng: np.random.Generator,
           response: Callable[[np.ndarray], np.ndarray]) -> np.ndarray:
    """Noise with the magnitude spectrum `response(freq)`, periodic over n, peak 1."""
    spectrum = np.fft.rfft(rng.standard_normal(n))
    freq = np.fft.rfftfreq(n, 1.0 / sr)
    spectrum *= response(freq)
    spectrum[0] = 0.0
    return _unit(np.fft.irfft(spectrum, n))


def _band(lo: float, hi: float) -> Callable[[np.ndarray], np.ndarray]:
    """Smooth band-pass response (2nd-order-like slopes)."""
    def response(f: np.ndarray) -> np.ndarray:
        r = (f / lo) ** 2
        return r / (1.0 + r) / (1.0 + (f / hi) ** 4) ** 0.5
    return response


def _unit(x: np.ndarray) -> np.ndarray:
    peak = float(np.max(np.abs(x))) if x.size else 0.0
    return x / peak if peak > 0 else x


def _edges(x: np.ndarray, sr: int, attack: float, release: float) -> np.ndarray:
    """Raised-cosine fade in/out so a one-shot starts and ends at zero."""
    y = x.copy()
    for seconds, part in ((attack, slice(None)), (release, slice(None, None, -1))):
        k = min(len(y), max(2, int(seconds * sr)))
        view = y[part]
        view[:k] *= 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, k))
    return y


def _chirp(sr: int, f0: float, f1: float, seconds: float, decay: float,
           attack: float = 0.004) -> np.ndarray:
    """Damped sine gliding from f0 to f1: a bubble or a water drop."""
    t = _times(seconds, sr)
    phase = 2 * np.pi * (f0 * t + (f1 - f0) * t * t / (2 * seconds))
    return _edges(np.sin(phase) * np.exp(-decay * t), sr, attack, seconds * 0.35)


def _add_wrapped(buf: np.ndarray, grain: np.ndarray, start: int) -> None:
    """Mix a grain into a loop buffer, wrapping around the loop point."""
    buf[(start + np.arange(len(grain))) % len(buf)] += grain


def _resample(x: np.ndarray, factor: float) -> np.ndarray:
    """Play x `factor` times faster (higher pitch, shorter)."""
    n = max(2, int(len(x) / factor))
    return np.interp(np.arange(n) * factor, np.arange(len(x)), x)


def _level(x: np.ndarray, name: str) -> np.ndarray:
    return (_unit(x) * LEVELS[name]).astype(np.float32)


def _variants(name: str, make: Callable[[], np.ndarray], count: int = 5) -> list[np.ndarray]:
    """`count` takes of a one-shot, pitched across +-PITCH_SPREAD."""
    factors = np.linspace(1 - PITCH_SPREAD, 1 + PITCH_SPREAD, count)
    return [_level(_resample(make(), f), name) for f in factors]


# ---------------------------------------------------------------- loops

def filter_tone(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Room tone: low pump hum and soft brown noise."""
    seconds = 6.0
    t = _times(seconds, sr)
    hum = (np.sin(2 * np.pi * 55 * t) + 0.35 * np.sin(2 * np.pi * 110 * t)
           + 0.08 * np.sin(2 * np.pi * 165 * t))
    hum *= 1.0 + 0.08 * np.sin(2 * np.pi * t * 2 / seconds)
    brown = _noise(len(t), sr, rng,
                   lambda f: 1.0 / np.maximum(f, 40.0) / (1.0 + (f / 700.0) ** 2))
    return _level(0.35 * _unit(hum) + 0.75 * brown, "filter")


def waterfall(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Trickle: band-passed noise, slow random swell and tiny droplet clicks."""
    n = int(8.0 * sr)
    body = _noise(n, sr, rng, _band(500.0, 2600.0))
    hiss = _noise(n, sr, rng, _band(2500.0, 5500.0))
    swell = 1.0 + 0.30 * _noise(n, sr, rng, lambda f: ((f > 0.2) & (f < 3.0)).astype(float))
    gurgle = 1.0 + 0.25 * _noise(n, sr, rng, lambda f: ((f > 6.0) & (f < 18.0)).astype(float))
    out = (0.55 * body * gurgle + 0.12 * hiss) * swell
    for _ in range(90):  # droplets
        f0 = rng.uniform(900, 2200)
        drop = _chirp(sr, f0, f0 * rng.uniform(1.15, 1.6), rng.uniform(0.012, 0.035), 90.0, 0.001)
        _add_wrapped(out, drop * rng.uniform(0.08, 0.35), int(rng.integers(n)))
    return _level(out, "waterfall")


def airstone(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Soft gurgle of the air stone: a dense bed of small overlapping bubbles."""
    n = int(5.0 * sr)
    out = 0.05 * _noise(n, sr, rng, _band(250.0, 1200.0))
    for _ in range(110):  # about 22 per second
        f0 = rng.uniform(300, 900)
        b = _chirp(sr, f0, f0 * rng.uniform(1.3, 1.9), rng.uniform(0.02, 0.055), 55.0, 0.005)
        _add_wrapped(out, b * rng.uniform(0.2, 0.8), int(rng.integers(n)))
    return _level(out, "airstone")


def _glug(sr: int, rng: np.random.Generator) -> np.ndarray:
    """A burst of larger, deeper bubbles leaving the helmet."""
    out = np.zeros(int(0.42 * sr))
    start = 0.0
    for gain in (1.0, 0.75, 0.55, 0.4):
        f0 = rng.uniform(130, 230)
        b = _chirp(sr, f0, f0 * rng.uniform(1.7, 2.3), rng.uniform(0.07, 0.11), 24.0, 0.008)
        i = int(start * sr)
        out[i:i + len(b)] += gain * b
        start += rng.uniform(0.055, 0.09)
    return out


def scrub(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Sponge on glass: back-and-forth friction strokes with faint squeaks."""
    seconds = 2.0
    t = _times(seconds, sr)
    n = len(t)
    strokes = 8  # per loop, i.e. 4 per second
    phase = (t * strokes / seconds) % 1.0
    envelope = 0.15 + 0.85 * np.sin(np.pi * phase) ** 1.5
    out = _noise(n, sr, rng, _band(700.0, 3200.0)) * envelope * 0.8
    stroke_len = n // strokes
    for i in range(strokes):
        if rng.random() < 0.25:
            continue
        st = _times(rng.uniform(0.07, 0.14), sr)
        f = rng.uniform(850, 1250) * (1 + 0.012 * np.sin(2 * np.pi * 38 * st)) + 900 * st
        ph = 2 * np.pi * np.cumsum(f) / sr
        squeak = _edges(np.sin(ph) + 0.3 * np.sin(2 * ph), sr, 0.02, 0.04)
        _add_wrapped(out, squeak * rng.uniform(0.12, 0.28), i * stroke_len + stroke_len // 5)
    return _level(out, "scrub")


def siphon(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Gurgling suction: low rushing water and irregular swallowed bubbles."""
    n = int(3.0 * sr)
    rush = _noise(n, sr, rng, _band(150.0, 900.0))
    wobble = 1.0 + 0.45 * _noise(n, sr, rng, lambda f: ((f > 3.0) & (f < 11.0)).astype(float))
    out = 0.45 * rush * wobble
    for _ in range(48):
        f0 = rng.uniform(130, 420)
        glug = _chirp(sr, f0, f0 * rng.uniform(1.3, 2.2), rng.uniform(0.035, 0.11), 28.0)
        _add_wrapped(out, glug * rng.uniform(0.25, 0.7), int(rng.integers(n)))
    return _level(out, "siphon")


# ---------------------------------------------------------------- one-shots

def _rustle(sr: int, rng: np.random.Generator) -> np.ndarray:
    n = int(0.35 * sr)
    bed = _noise(n, sr, rng, _band(2500.0, 7000.0))
    env = np.zeros(n)
    grain = np.hanning(int(0.012 * sr))
    for _ in range(26):
        pos = int((n - len(grain)) * rng.random() ** 1.6)
        env[pos:pos + len(grain)] += grain * rng.uniform(0.3, 1.0)
    return _edges(bed * env, sr, 0.005, 0.08)


def _tap(sr: int, rng: np.random.Generator) -> np.ndarray:
    t = _times(0.28, sr)
    body = (np.sin(2 * np.pi * 180 * t) * np.exp(-24 * t)
            + 0.30 * np.sin(2 * np.pi * 437 * t) * np.exp(-45 * t)
            + 0.10 * np.sin(2 * np.pi * 1130 * t) * np.exp(-90 * t))
    click = _noise(len(t), sr, rng, _band(600.0, 3500.0)) * np.exp(-600 * t)
    return _edges(body + 0.45 * click, sr, 0.0015, 0.06)


def _splash(sr: int, rng: np.random.Generator) -> np.ndarray:
    t = _times(0.2, sr)
    out = _noise(len(t), sr, rng, _band(700.0, 4500.0)) * np.exp(-28 * t) * 0.6
    drop = _chirp(sr, 320, 620, 0.08, 40.0)
    out[int(0.015 * sr):int(0.015 * sr) + len(drop)] += drop
    return _edges(out, sr, 0.004, 0.06)


def _mist(sr: int, rng: np.random.Generator) -> np.ndarray:
    t = _times(0.25, sr)
    env = np.clip(t / 0.015, 0, 1) * np.clip((0.25 - t) / 0.13, 0, 1) ** 1.5
    return _edges(_noise(len(t), sr, rng, _band(3000.0, 9000.0)) * env, sr, 0.008, 0.02)


def _click(sr: int, rng: np.random.Generator) -> np.ndarray:
    out = np.zeros(int(0.06 * sr))
    t = _times(0.012, sr)
    for start, gain in ((0.0, 1.0), (0.022, 0.6)):
        tick = (_noise(len(t), sr, rng, _band(900.0, 4000.0)) * np.exp(-450 * t)
                + 0.4 * np.sin(2 * np.pi * 1500 * t) * np.exp(-350 * t))
        i = int(start * sr)
        out[i:i + len(t)] += gain * _edges(tick, sr, 0.0008, 0.004)
    return out


def _pour(sr: int, rng: np.random.Generator) -> np.ndarray:
    seconds = 4.0
    t = _times(seconds, sr)
    n = len(t)
    wobble = 1.0 + 0.3 * _noise(n, sr, rng, lambda f: ((f > 1.0) & (f < 9.0)).astype(float))
    out = 0.5 * _noise(n, sr, rng, _band(350.0, 2800.0)) * wobble
    for _ in range(130):
        f0 = rng.uniform(220, 800)
        b = _chirp(sr, f0, f0 * rng.uniform(1.3, 2.0), rng.uniform(0.02, 0.07), 45.0)
        pos = int(rng.integers(n - len(b)))
        out[pos:pos + len(b)] += b * rng.uniform(0.1, 0.45)
    env = np.clip(t / 0.5, 0, 1) * np.clip((seconds - t) / 1.1, 0, 1)
    return _edges(out * env, sr, 0.05, 0.2)


def _coin(sr: int, f: float, seconds: float, bright: float) -> np.ndarray:
    """One small metal coin: inharmonic partials with fast, uneven decays."""
    t = _times(seconds, sr)
    out = np.zeros(len(t))
    for ratio, amp, decay in ((1.0, 1.0, 22.0), (2.76, 0.55 * bright, 38.0),
                              (5.40, 0.25 * bright, 70.0), (8.93, 0.10 * bright, 110.0)):
        out += amp * np.sin(2 * np.pi * f * ratio * t) * np.exp(-decay * t)
    return _edges(out, sr, 0.0012, seconds * 0.3)


def _coin_earn(sr: int, rng: np.random.Generator, double: bool) -> np.ndarray:
    f = rng.uniform(2050, 2350)
    first = _coin(sr, f, 0.28, 1.0)
    if not double:
        return first
    out = np.zeros(int(0.42 * sr))
    second = _coin(sr, f * 1.19, 0.30, 1.0)
    out[:len(first)] += first
    i = int(0.075 * sr)
    out[i:i + len(second)] += 0.85 * second
    return out


def _coin_spend(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Duller: a lower coin and a soft purse thud, no bright overtones."""
    f = rng.uniform(1250, 1450)
    out = np.zeros(int(0.3 * sr))
    coin = _coin(sr, f, 0.22, 0.25)
    out[:len(coin)] += coin
    t = _times(0.08, sr)
    thud = (_noise(len(t), sr, rng, _band(200.0, 900.0)) * np.exp(-55 * t)
            + 0.5 * np.sin(2 * np.pi * 140 * t) * np.exp(-60 * t))
    i = int(0.03 * sr)
    out[i:i + len(t)] += 0.7 * _edges(thud, sr, 0.002, 0.03)
    return out


def _nope(sr: int, rng: np.random.Generator) -> np.ndarray:
    """A muted low tick, two soft knocks falling in pitch."""
    out = np.zeros(int(0.2 * sr))
    for start, f0, gain in ((0.0, 190.0, 1.0), (0.085, 150.0, 0.8)):
        t = _times(0.09, sr)
        f = f0 * (1.0 - 0.18 * t / 0.09)
        tick = np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-42 * t)
        tick += 0.25 * _noise(len(t), sr, rng, _band(150.0, 700.0)) * np.exp(-120 * t)
        i = int(start * sr)
        out[i:i + len(t)] += gain * _edges(tick, sr, 0.002, 0.03)
    return out


def _release(sr: int, rng: np.random.Generator) -> np.ndarray:
    """A new animal slipping into the water: soft plop and a short swirl."""
    t = _times(0.55, sr)
    n = len(t)
    out = np.zeros(n)
    f = rng.uniform(380, 460)
    plop = _chirp(sr, f, f * 1.8, 0.09, 40.0)
    out[:len(plop)] += plop
    swirl = _noise(n, sr, rng, _band(250.0, 1400.0))
    env = np.clip((t - 0.03) / 0.12, 0, 1) * np.exp(-6.0 * np.clip(t - 0.15, 0, None))
    out += 0.28 * swirl * env
    for k in range(3):  # tiny trailing bubbles
        f1 = rng.uniform(500, 900)
        b = _chirp(sr, f1, f1 * 1.6, 0.03, 60.0, 0.003)
        i = int((0.12 + 0.07 * k + rng.uniform(0, 0.03)) * sr)
        out[i:i + len(b)] += 0.18 * b
    return _edges(out, sr, 0.002, 0.15)


def _rustle_small(sr: int, rng: np.random.Generator) -> np.ndarray:
    """A small animal dropping onto moss and leaves."""
    n = int(0.22 * sr)
    bed = _noise(n, sr, rng, _band(1500.0, 6000.0))
    env = np.zeros(n)
    grain = np.hanning(int(0.008 * sr))
    for _ in range(14):
        pos = int((n - len(grain)) * rng.random() ** 1.4)
        env[pos:pos + len(grain)] += grain * rng.uniform(0.3, 1.0)
    return _edges(bed * env, sr, 0.004, 0.06)


def _frog_call(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Dendrobates leucomelas: a soft buzzing trill, a few pulsed notes in a row."""
    notes = int(rng.integers(4, 7))
    gap = 0.2
    out = np.zeros(int((notes * gap + 0.2) * sr))
    carrier = rng.uniform(2300, 2700)
    for k in range(notes):
        t = _times(0.13, sr)
        f = carrier * (1.0 + 0.04 * np.sin(2 * np.pi * 9 * t))
        tone = np.sin(2 * np.pi * np.cumsum(f) / sr) + 0.35 * np.sin(4 * np.pi * np.cumsum(f) / sr)
        pulses = 0.5 + 0.5 * np.sin(2 * np.pi * 58 * t)       # the buzz: about 58 pulses/s
        env = np.sin(np.pi * t / 0.13) ** 1.5
        note = _edges(tone * pulses * env, sr, 0.012, 0.04)
        i = int((k * gap + rng.uniform(0, 0.015)) * sr)
        out[i:i + len(note)] += note * (0.8 + 0.2 * np.sin(np.pi * (k + 0.5) / notes))
    return out


def _crab_click(sr: int, rng: np.random.Generator) -> np.ndarray:
    """A few tiny claw ticks of a crab scuttling on the land."""
    out = np.zeros(int(0.3 * sr))
    t = _times(0.01, sr)
    pos = 0.0
    for _ in range(int(rng.integers(3, 6))):
        tick = (_noise(len(t), sr, rng, _band(1500.0, 5000.0)) * np.exp(-500 * t)
                + 0.3 * np.sin(2 * np.pi * rng.uniform(2200, 3200) * t) * np.exp(-400 * t))
        i = int(pos * sr)
        out[i:i + len(t)] += rng.uniform(0.5, 1.0) * _edges(tick, sr, 0.0006, 0.004)
        pos += rng.uniform(0.03, 0.075)
    return out


def _shutter(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Soft camera shutter: a firm open tick, then a lighter close tick, both rounded."""
    out = np.zeros(int(0.22 * sr))
    t = _times(0.03, sr)
    for start, gain, centre in ((0.0, 1.0, 1900.0), (0.075, 0.6, 1400.0)):
        tick = (_noise(len(t), sr, rng, _band(350.0, 1500.0)) * np.exp(-170 * t)
                + 0.45 * np.sin(2 * np.pi * centre * 0.25 * t) * np.exp(-120 * t)
                + 0.25 * np.sin(2 * np.pi * centre * t) * np.exp(-260 * t))
        i = int(start * sr)
        out[i:i + len(t)] += gain * _edges(tick, sr, 0.0012, 0.012)
    return _edges(out, sr, 0.001, 0.03)


def _snip(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Scissors heard through water: a muffled metal 'shk' with a faint short ring."""
    t = _times(0.16, sr)
    slide = _noise(len(t), sr, rng, _band(450.0, 1300.0)) * np.exp(-34 * t)
    slide *= np.clip(t / 0.012, 0, 1)            # blades slide in, then part
    ring = (np.sin(2 * np.pi * 1100 * t) + 0.5 * np.sin(2 * np.pi * 1750 * t)) * np.exp(-60 * t)
    ring *= np.clip((t - 0.035) / 0.004, 0, 1)   # the ring sounds when the blades close
    return _edges(slide + 0.16 * ring, sr, 0.004, 0.05)


def marine_filter(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Marine room tone: a lower, softer pump hum and a little brown noise."""
    t = _times(6.0, sr)
    hum = np.sin(2 * np.pi * 50 * t) + 0.25 * np.sin(2 * np.pi * 100 * t)
    brown = _noise(len(t), sr, rng,
                   lambda f: 1.0 / np.maximum(f, 40.0) / (1.0 + (f / 450.0) ** 2))
    return _level(0.3 * _unit(hum) + 0.8 * brown, "marine_filter")


def circulation(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Powerhead circulation: a low, slowly swelling flow without droplets."""
    n = int(8.0 * sr)
    body = _noise(n, sr, rng, _band(120.0, 700.0))
    swell = 1.0 + 0.35 * _noise(n, sr, rng, lambda f: ((f > 0.1) & (f < 0.8)).astype(float))
    return _level(body * swell, "circulation")


def marine_airstone(sr: int, rng: np.random.Generator) -> np.ndarray:
    """A few tiny, sparse bubbles."""
    n = int(6.0 * sr)
    out = np.zeros(n)
    for _ in range(14):
        f0 = rng.uniform(500, 1100)
        b = _chirp(sr, f0, f0 * rng.uniform(1.3, 1.8), rng.uniform(0.02, 0.05), 60.0, 0.005)
        _add_wrapped(out, b * rng.uniform(0.2, 0.8), int(rng.integers(n)))
    return _level(out, "marine_airstone")


def _wave(sr: int, rng: np.random.Generator) -> np.ndarray:
    """A soft slosh of water moved by the current."""
    n = int(2.0 * sr)
    t = np.linspace(0.0, np.pi, n)
    return _edges(_noise(n, sr, rng, _band(200.0, 1400.0)) * np.sin(t) ** 2, sr, 0.05, 0.3)


def build_marine_bank(sr: int, seed: int) -> dict[str, list[np.ndarray]]:
    """The shared one-shots plus the marine ambience: no waterfall, quieter bubbles."""
    bank = build_bank(sr, seed)
    rng = np.random.default_rng([seed, 0x5A17])
    del bank["waterfall"], bank["glug"]
    bank["filter"] = [marine_filter(sr, rng)]
    bank["circulation"] = [circulation(sr, rng)]
    bank["airstone"] = [marine_airstone(sr, rng)]
    bank["bubble"] = [_level(_chirp(sr, f, f * rng.uniform(1.4, 1.9), rng.uniform(0.03, 0.07),
                                    45.0, 0.008), "marine_bubble")
                      for f in np.linspace(420, 900, 6)]
    bank["wave"] = _variants("wave", lambda: _wave(sr, rng), 3)
    return bank


def build_bank(sr: int, seed: int) -> dict[str, list[np.ndarray]]:
    """Every sound as name -> list of variants (loops have exactly one)."""
    rng = np.random.default_rng([seed, 0xA0D10])

    def drop(f0: float, rise: float, seconds: float, decay: float) -> Callable[[], np.ndarray]:
        def make() -> np.ndarray:
            f = f0 * rng.uniform(0.85, 1.18)
            return _chirp(sr, f, f * rise, seconds, decay)
        return make

    return {
        "filter": [filter_tone(sr, rng)],
        "waterfall": [waterfall(sr, rng)],
        "airstone": [airstone(sr, rng)],
        "scrub": [scrub(sr, rng)],
        "siphon": [siphon(sr, rng)],
        "bubble": [_level(_chirp(sr, f, f * rng.uniform(1.5, 2.1), rng.uniform(0.04, 0.09),
                                 35.0, 0.008), "bubble")
                   for f in np.linspace(340, 780, 8)],
        "glug": _variants("glug", lambda: _glug(sr, rng)),
        "water_change": _variants("water_change", lambda: _pour(sr, rng), 2),
        "feed_rustle": _variants("feed_rustle", lambda: _rustle(sr, rng)),
        "feed_plop": _variants("feed_plop", drop(600, 1.7, 0.06, 55.0)),
        "tap": _variants("tap", lambda: _tap(sr, rng)),
        "mist": _variants("mist", lambda: _mist(sr, rng), 3),
        "click": _variants("click", lambda: _click(sr, rng), 3),
        "gulp": _variants("gulp", drop(300, 1.9, 0.08, 40.0)),
        "splash": _variants("splash", lambda: _splash(sr, rng)),
        "food_eaten": _variants("food_eaten", drop(480, 1.5, 0.035, 90.0)),
        "coin_earn": _variants("coin_earn", lambda: _coin_earn(sr, rng, False)),
        "coin_earn2": _variants("coin_earn2", lambda: _coin_earn(sr, rng, True)),
        "coin_spend": _variants("coin_spend", lambda: _coin_spend(sr, rng)),
        "nope": _variants("nope", lambda: _nope(sr, rng), 3),
        "release": _variants("release", lambda: _release(sr, rng)),
        "rustle_small": _variants("rustle_small", lambda: _rustle_small(sr, rng), 3),
        "frog_call": _variants("frog_call", lambda: _frog_call(sr, rng), 4),
        "crab_click": _variants("crab_click", lambda: _crab_click(sr, rng), 4),
        "shutter": _variants("shutter", lambda: _shutter(sr, rng), 3),
        "snip": _variants("snip", lambda: _snip(sr, rng)),
    }
