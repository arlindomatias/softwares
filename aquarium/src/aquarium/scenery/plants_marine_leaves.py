"""Emersed plants as small 3D models for `plants_marine_render`: mangrove, fern, bromeliad, air plant,
moss and creepers. Origin at the root, final pixels, y up, z towards the viewer."""
from __future__ import annotations

import math
from typing import Callable

import numpy as np

from .plants_marine_render import (DENSITY, F, RGB, TAU, Scene, grid_normals, jitter, lin, mix, smooth, tone,
                                   tubes, unit)

GOLDEN = 2.39996
Image = tuple[np.ndarray, float, float]


def _v(*xyz) -> np.ndarray:
    return np.array(xyz, F)


def _away(az: float, rise: float) -> np.ndarray:
    """Unit vector at azimuth `az` (0 = right, pi/2 = viewer) and elevation `rise`."""
    return _v(math.cos(az) * math.cos(rise), math.sin(rise), math.sin(az) * math.cos(rise))


def blade(scene: Scene, a, b, c, width: float, colour, *, tip=None, base=None, shape=(0.35, 0.8, 0.6), fold: float = 0.25,
          side=None, roll: float = 0.0, veins: float = 0.0, rib=None, glow: float = 0.32, wave: float = 0.0,
          phase: float = 0.0, mottle: Callable | None = None, cav: float = 1.0) -> None:
    """One leaf along the curve a-b-c. `shape`: place of the widest point, power towards the base and the tip."""
    a, b, c = (np.asarray(v, F) for v in (a, b, c))
    length = float(np.linalg.norm(b - a) + np.linalg.norm(c - b)) + 1e-3
    rows, cols = max(4, int(length * DENSITY * 1.05)), max(3, int(width * 2 * DENSITY * 1.1) | 1)
    t = np.linspace(0, 1, rows).astype(F)
    q = t[:, None]
    mid = (1 - q) ** 2 * a + 2 * q * (1 - q) * b + q * q * c
    tan = unit(2 * (1 - q) * (b - a) + 2 * q * (c - b) + 1e-5)
    if side is None:
        side = np.cross(tan[0], _v(0, 1, 0))
        if np.linalg.norm(side) < 0.15:
            side = _v(1, 0, 0)
    e1 = unit(side - (tan @ np.asarray(side, F))[:, None] * tan)
    e2 = np.cross(e1, tan)
    e2 = np.where(e2[:1, 1:2] < 0, -e2, e2)                  # upper side of the leaf
    if roll:
        e1, e2 = e1 * math.cos(roll) + e2 * math.sin(roll), e2 * math.cos(roll) - e1 * math.sin(roll)
    peak, low, high = shape
    prof = np.where(t < peak, (t / peak) ** low, np.clip((1 - t) / (1 - peak), 0, 1) ** high)
    prof = np.maximum(np.sin(prof * math.pi / 2), 0.0)
    half = (width * prof)[:, None]
    u = np.linspace(-1, 1, cols).astype(F)[None]
    lift = fold * np.abs(u) * half
    if wave:
        lift = lift + wave * np.abs(u) ** 2 * np.sin(t[:, None] * length * 0.42 + phase + u)
    p = mid[:, None] + e1[:, None] * (u * half)[..., None] + e2[:, None] * lift[..., None]
    n = grid_normals(p, wrap=False)
    n = np.where((n * e2[:, None]).sum(-1, keepdims=True) < 0, -n, n)
    rgb = np.broadcast_to(lin(colour), p.shape).astype(F)
    if base is not None:
        rgb = mix(rgb, lin(base), smooth(0.55, 0.0, t)[:, None] * np.ones_like(u))
    if tip is not None:
        rgb = mix(rgb, lin(tip), smooth(0.55, 1.0, t)[:, None] * np.ones_like(u))
    if mottle is not None:
        rgb = rgb * mottle(t[:, None] * length, u)[..., None]
    if veins:
        s = np.sin((t[:, None] * length - np.abs(u) * half * 0.9) / 2.6 * math.pi) * np.abs(u) ** 0.3
        rgb = rgb * (1 + 0.14 * veins * s)[..., None]
        n = unit(n + (tan[:, None] * s[..., None]) * 0.16 * veins)
    if rib is not None and width > 1.6:
        rgb = mix(rgb, lin(rib), np.exp(-(u * half / 0.55) ** 2) * 0.75 * (1 - 0.6 * t[:, None]))
    rgb = rgb * (1 - 0.18 * smooth(0.82, 1.0, np.abs(u)) * np.ones_like(half))[..., None]
    scene.add(p, n, rgb, glow, cav * (0.62 + 0.38 * smooth(0, 0.22, t))[:, None] * np.ones_like(u))


# ------------------------------------------------------------------ forms
def mangrove(rng: np.random.Generator, h: float) -> Image:
    """Young red mangrove: a bare jointed stem, crossed pairs of leathery leaves, a pointed bud."""
    scene = Scene()
    green, fresh, old = jitter(rng, (74, 116, 50), 0.08), jitter(rng, (138, 164, 70), 0.06), (166, 156, 62)
    lean, bow = rng.uniform(-0.10, 0.10) * h, rng.uniform(-0.09, 0.09) * h
    a, b, c = _v(0, -3, 0), _v(bow, h * 0.5, 2), _v(lean, h * 0.86, rng.uniform(-3, 4))
    bark, shoot = lin((112, 88, 62)), lin((118, 132, 64))
    tubes(scene, rng, a[None], b[None], c[None], 1.75, 1.0, bark, shoot, glow=0.1, vary=0)

    def stem(t: float) -> np.ndarray:
        return (1 - t) ** 2 * a + 2 * t * (1 - t) * b + t * t * c

    pairs = 5 if h < 96 else 6
    start = 0.40 if h < 96 else 0.36
    turn = rng.uniform(0, math.pi)
    big = min(0.38 * h, 39.0)
    for i in range(pairs):
        k = i / (pairs - 1)
        t = start + (1 - start) * k ** 0.85
        at = stem(min(t, 1))
        tubes(scene, rng, (at - _v(0, 0.9, 0))[None], at[None], (at + _v(0, 0.9, 0))[None], 1.75, 1.75, bark, bark, vary=0)
        for j in (0, 1):
            if i == 0 and rng.random() < 0.35:
                continue                                    # the oldest leaves drop one by one
            az = turn + i * (math.pi / 2 + rng.uniform(-0.25, 0.25)) + j * math.pi + rng.uniform(-0.25, 0.25)
            rise = -0.05 + 0.95 * k + rng.uniform(-0.14, 0.14)
            size = big * (0.80 + 0.28 * math.sin(math.pi * min(1, k + 0.25))) * rng.uniform(0.86, 1.1) * (0.78 if k == 1 else 1)
            d = _away(az, rise)
            foot = at + d * size * 0.12
            mid = foot + d * size * 0.52 + _v(0, size * 0.10, 0)
            end = foot + _away(az, rise - 0.55 - 0.35 * (1 - k)) * size * 0.98
            tubes(scene, rng, at[None], ((at + foot) / 2)[None], (foot + d)[None], 0.85, 0.75, shoot, lin(fresh), vary=0)
            col = tone(green, light=0.05 * k)
            col = tuple(int(v) for v in np.asarray(col) + (np.asarray(fresh) - col) * max(0, k - 0.45) * 1.5)
            if i == 0 and rng.random() < 0.6:
                col = tuple(int(v) for v in np.asarray(col) * 0.45 + np.asarray(old) * 0.55)
            blade(scene, foot, mid, end, size * 0.215, col, tip=tone(col, light=0.08), shape=(0.50, 0.72, 0.72),
                  fold=0.24, roll=rng.uniform(-0.35, 0.35), veins=0.55, rib=tone(fresh, light=0.25), glow=0.30)
    top = stem(1)
    tubes(scene, rng, top[None], (top + _v(0.3, h * 0.05, 0))[None], (top + _v(0.8, h * 0.12, 0.6))[None], 1.3, 0.35,
          lin(fresh), lin(tone(fresh, light=0.2)), glow=0.4, vary=0)
    return scene.render(0, 0, gloss=0.42, held=True)


def fern(rng: np.random.Generator, size: float, kind: str, cap: float = 1e9) -> Image:
    """Sword fern: arching fronds all round, each with two rows of leaflets."""
    scene = Scene()
    colour = {"lush": (92, 142, 56), "dark": (50, 96, 62), "airy": (112, 158, 60)}[kind]
    n = int({"lush": 11, "dark": 10, "airy": 15}[kind] * (0.7 if size < 36 else 1))
    turn = rng.uniform(0, TAU)
    for i in range(n):
        az = turn + i * GOLDEN + rng.uniform(-0.2, 0.2)
        young = i / n
        rise = 0.55 + 0.75 * young + rng.uniform(-0.12, 0.12)
        reach = min(size * (0.98 - 0.30 * young) * rng.uniform(0.82, 1.08), cap / max(0.35, math.sin(rise) * 0.92))
        d = _away(az, rise)
        root = _v(rng.normal(0, size * 0.03), 0, rng.normal(0, size * 0.03))
        mid = root + d * reach * 0.62
        end = root + _away(az, rise - 0.75) * reach * 0.98 - _v(0, reach * 0.10, 0)
        col = jitter(rng, tone(colour, light=0.12 * young, dark=0.12 * (1 - young)), 0.10)
        tubes(scene, rng, root[None], mid[None], end[None], 0.62, 0.28, lin((92, 84, 44)), lin(col), vary=0, cav0=0.6)
        gap = 2.5 if kind != "airy" else 2.9
        m = max(5, int(reach * 0.90 / gap))
        t = np.linspace(0.12, 0.985, m)
        flat = unit(np.cross(end - root, _v(0, 1, 0)) + _v(1e-3, 0, 1e-3))
        for q in t:
            at = (1 - q) ** 2 * root + 2 * q * (1 - q) * mid + q * q * end
            tan = unit(2 * (1 - q) * (mid - root) + 2 * q * (end - mid))
            long = reach * (0.20 if kind != "airy" else 0.17) * math.sin(math.pi * min(1.0, (0.10 + 0.93 * q)) ** 0.8) ** 0.75
            if long < 1.0:
                continue
            for sgn in (-1, 1):
                out = unit(flat * sgn + tan * 0.42 + _v(0, rng.uniform(-0.14, 0.05), 0))
                tip = at + out * long * rng.uniform(0.88, 1.06) - _v(0, long * 0.16, 0)
                blade(scene, at, at + out * long * 0.5, tip, max(0.62, min(1.45, long * 0.125)), col, side=tan,
                      tip=tone(col, light=0.10), shape=(0.28, 0.6, 0.8), fold=0.12, glow=0.36, cav=0.72 + 0.28 * float(q))
    return scene.render(0, 0, gloss=0.10, held=True)


_BROMELIADS: dict[str, tuple[RGB, RGB, RGB]] = {              # outer leaves, heart, tips
    "magenta": ((112, 74, 82), (196, 62, 122), (150, 70, 108)),
    "orange": ((118, 96, 50), (216, 98, 48), (186, 74, 46)),
    "green": ((82, 116, 54), (186, 66, 58), (120, 138, 62)),
    "lavender": ((116, 108, 118), (178, 132, 186), (142, 104, 150)),
}


def bromeliad(rng: np.random.Generator, size: float, palette: str) -> Image:
    """Rosette of channelled straps round a cup; the heart leaves are coloured."""
    scene = Scene()
    outer, heart, ends = _BROMELIADS[palette]
    n = max(13, int(12 + size * 0.24))
    turn = rng.uniform(0, TAU)
    for i in range(n):
        k = i / (n - 1)                                     # 0 oldest, lowest .. 1 heart
        az = turn + i * GOLDEN + rng.uniform(-0.1, 0.1)
        rise = 0.34 + 1.00 * k ** 0.9 + rng.uniform(-0.08, 0.08)
        long = size * (0.64 - 0.20 * k ** 1.6) * rng.uniform(0.9, 1.08)
        root = _away(az, 0) * size * 0.035 * (1 - k) + _v(0, size * 0.03, 0)
        mid = root + _away(az, rise + 0.38) * long * 0.60
        end = root + _away(az, rise - 0.10) * long * 0.98 - _v(0, long * 0.10 * (1 - k), 0)
        mixin = np.clip(k * 1.35 - 0.10, 0, 1)
        col = jitter(rng, tuple(int(v) for v in np.asarray(outer) + (np.asarray(heart, float) - outer) * mixin), 0.08)
        seed = rng.uniform(0, 50)

        def freckles(s, u, seed=seed):
            return 1 + 0.13 * np.sin(s * 1.9 + seed + 1.3 * np.sin(u * 2.4 + seed)) * np.ones_like(s * u)

        blade(scene, root, mid, end, size * (0.066 - 0.016 * k), col, tip=ends, base=tone(outer, dark=0.25) if k < 0.5 else heart,
              shape=(0.36, 0.30, 0.62), fold=0.42, roll=rng.uniform(-0.12, 0.12), veins=0.0, mottle=freckles,
              glow=0.36, cav=0.80 + 0.20 * (1 - k))
    return scene.render(0, 0, gloss=0.34, held=True)


def tillandsia(rng: np.random.Generator, size: float) -> Image:
    """Air plant: a tuft of thin silvery leaves that curl at the ends."""
    scene = Scene()
    n = int(34 + size * 0.4)
    turn = rng.uniform(0, TAU)
    for i in range(n):
        k = i / (n - 1)
        az = turn + i * GOLDEN
        rise = -0.15 + 1.55 * k + rng.uniform(-0.12, 0.12)
        long = size * (0.62 - 0.16 * k) * rng.uniform(0.8, 1.1)
        root = _v(0, size * 0.10, 0)
        mid = root + _away(az, rise + 0.25) * long * 0.55
        end = root + _away(az + rng.uniform(-0.35, 0.35), rise - 0.45) * long
        col = jitter(rng, (146, 142, 158) if rng.random() < 0.75 else (160, 128, 164), 0.08)
        blade(scene, root, mid, end, max(0.75, size * 0.030), col, tip=tone(col, light=0.22), base=(116, 122, 110),
              shape=(0.10, 0.5, 0.95), fold=0.5, glow=0.28, cav=0.85)
    return scene.render(0, 0, gloss=0.10, held=True)


def moss(rng: np.random.Generator, width: float, ground: Callable[[np.ndarray], np.ndarray], depth: float = 7.0) -> Image:
    """Cushion of tiny shoots that follows the wood; `ground(dx)` is the height of the surface."""
    scene = Scene()
    lumps = [(rng.uniform(-0.44, 0.44) * width, rng.uniform(-0.3, 1.0) * depth, rng.uniform(4.0, 8.5))
             for _ in range(max(4, int(width / 6.5)))]
    n = int(width * 34)
    x = rng.uniform(-0.5, 0.5, n) * width
    z = rng.uniform(-0.6, 1.5, n) * depth
    thick = np.zeros(n)
    for lx, lz, r in lumps:
        thick = np.maximum(thick, r * 0.75 * np.sqrt(np.clip(1 - ((x - lx) / r) ** 2 - ((z - lz) / r) ** 2, 0, 1)))
    keep = thick > 0.35
    x, z, thick = x[keep], z[keep], thick[keep]
    n = len(x)
    back = -np.clip(z, 0, None) ** 2 / (depth * 2.4)         # the round of the branch towards the viewer
    y = ground(x) + back + thick - 1.4
    a = np.stack([x, y - 1.0, z], 1).astype(F)
    out = np.stack([rng.normal(0, 0.55, n), 0.75 + rng.random(n) * 0.5, 0.15 + rng.normal(0, 0.45, n)], 1).astype(F)
    size = (1.6 + 1.9 * rng.random(n))[:, None].astype(F)
    b = a + unit(out) * size * 0.6
    c = b + unit(out + np.stack([rng.normal(0, 0.5, n), np.zeros(n) - 0.2, rng.normal(0, 0.5, n)], 1)).astype(F) * size * 0.6
    shade = smooth(0.2, 5.5, thick)
    hue = rng.random(n)[:, None]
    low, high = lin((44, 58, 26)), lin((116, 136, 48)) * (1 - hue * 0.4) + lin((142, 148, 66)) * hue * 0.4
    tubes(scene, rng, a, b, c, 0.55, 0.32, low, low + (high - low) * (0.35 + 0.65 * shade[:, None]), glow=0.30, vary=0.22,
          cav0=0.55)
    return scene.render(0, 0, gloss=0.03, held=True)


def _heart(scene: Scene, rng: np.random.Generator, at: np.ndarray, d: np.ndarray, size: float, col) -> None:
    """Small rounded creeper leaf on a thread."""
    foot = at + d * size * 0.35
    end = foot + d * size - _v(0, size * 0.22, 0)
    blade(scene, foot, foot + d * size * 0.5 + _v(0, size * 0.12, 0.2), end, size * 0.42, col, side=unit(np.cross(d, _v(0.1, 0.3, 1))),
          tip=tone(col, light=0.10), shape=(0.36, 0.42, 0.66), fold=0.22, rib=tone(col, light=0.35), veins=0.3, glow=0.40)
    tubes(scene, rng, at[None], ((at + foot) / 2)[None], foot[None], 0.36, 0.30, lin((104, 112, 56)), lin(col), vary=0)


def strands(rng: np.random.Generator, spread: float, length: float, count: int) -> Image:
    """Creeper shoots hanging from the wood."""
    scene = Scene()
    for i in range(count):
        x = (i - (count - 1) / 2) * spread * 0.55 / max(1, count - 1) * 2 + rng.uniform(-3, 3)
        long = length * rng.uniform(0.50, 1.0)
        a = _v(x, 0, rng.uniform(-2, 3))
        c = a + _v(rng.uniform(-4, 4), -long, rng.uniform(0, 3))
        b = (a + c) / 2 + _v(rng.uniform(-3.5, 3.5), 0, 2)
        green = jitter(rng, (98, 140, 56), 0.10)
        tubes(scene, rng, a[None], b[None], c[None], 0.55, 0.32, lin((92, 82, 48)), lin((116, 132, 62)), vary=0)
        m = max(3, int(long / 4.3))
        for j in range(m):
            q = (j + 0.6) / m
            at = (1 - q) ** 2 * a + 2 * q * (1 - q) * b + q * q * c
            az = (0.25 if j % 2 else math.pi - 0.25) + rng.uniform(-0.5, 0.9)
            _heart(scene, rng, at, _away(az, rng.uniform(-0.75, 0.05)), rng.uniform(4.6, 6.6) * (1.05 - 0.40 * q),
                   tone(green, light=0.18 * q))
    return scene.render(0, 0, gloss=0.22, held=True)


def creeper(rng: np.random.Generator, length: float, side: int, ground: Callable[[np.ndarray], np.ndarray]) -> Image:
    """A shoot that runs along the wood with its leaves spread to both sides."""
    scene = Scene()
    n = max(4, int(length / 4.2))
    x = np.linspace(0, length, n) * side
    line = np.stack([x, ground(x) + 1.2, 2.5 + np.cumsum(rng.normal(0.25, 0.9, n))], 1).astype(F)
    tubes(scene, rng, line[:-1], (line[:-1] + line[1:]) / 2, line[1:], 0.55, 0.5, lin((92, 82, 48)), lin((104, 112, 56)))
    green = jitter(rng, (84, 128, 54), 0.12)
    for j, at in enumerate(line[1:]):
        az = (math.pi / 2 + rng.uniform(-0.9, 0.9)) if j % 2 else rng.uniform(-0.6, math.pi + 0.6)
        _heart(scene, rng, at, _away(az, rng.uniform(-0.1, 0.8)), rng.uniform(4.8, 7.2), tone(green, light=0.12 * rng.random()))
    return scene.render(0, 0, gloss=0.22, held=True)
