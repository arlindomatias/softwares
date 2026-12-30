"""Weathered live rock: piles of rounded boulders, hollows and caves as one relief."""

from __future__ import annotations

import math

import numpy as np

from aquarium.core import config as C
from aquarium.core.terrain import Cave, Terrain

from . import hardscape_marine_relief as R
from . import hardscape_paint as P

F = np.float32
CREAM, BEIGE, UMBER = (R.lin(c) for c in ((202, 186, 160), (166, 149, 130), (110, 99, 95)))
ROSE, MAUVE, OLIVE = (R.lin(c) for c in ((172, 106, 124), (124, 88, 122), (112, 106, 62)))
STAIN = np.array([0.50, 0.43, 0.40], F)
ABYSS = P.rgb(7, 12, 22)
SAND = R.lin((200, 188, 164))


# ------------------------------------------------------------------ volumes
def _blend(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    """Maximum with a rounded joint ``k`` pixels wide."""
    h = P.clip01(0.5 + 0.5 * (b - a) / k)
    return a + (b - a) * h + k * h * (1 - h)


def _boulders(pt: R.Patch, noise: P.Noise, piles: list) -> tuple[np.ndarray, ...]:
    """Height, signed margin (0 at the outline), joints and a tone per boulder of all piles."""
    rng = noise.rng
    z = np.full(pt.shape, -60, F)
    second = z.copy()
    inside = np.full(pt.shape, -1, F)
    tone = np.ones(pt.shape, F)
    wx = (pt.fbm(noise, 44, 3, offset=11) - 0.5) * 17
    wy = (pt.fbm(noise, 44, 3, offset=23) - 0.5) * 17
    for pile in piles:
        for i, (cx, cy, rx, ry, tilt) in enumerate(pile):
            reach = max(rx, ry) * 1.2 + 12
            w = pt.sub(cx - reach, cy - reach, cx + reach, cy + reach)
            dx, dy = pt.x[:, w[1]] - cx + wx[w], pt.y[w[0]] - cy + wy[w]
            c, s = math.cos(tilt), math.sin(tilt)
            u, v = np.abs(dx * c + dy * s) / rx, np.abs(dy * c - dx * s) / ry
            rho = (u ** 2.5 + v ** 2.5) ** F(0.4)
            deep = min(rx, ry) * rng.uniform(0.80, 1.0)
            power = rng.uniform(1.7, 2.1)
            # Each boulder leans its own way, so neighbours catch the lamp differently.
            lean = (dx * rng.uniform(-0.16, 0.16) + dy * rng.uniform(-0.02, 0.20))
            dome = 13 * i + deep * np.sqrt(np.maximum(1 - rho ** power, 0)) + lean
            dome = np.where(rho > 1.04, 13 * i - 220 * (rho - 1.04) + lean, dome)
            front = dome > z[w]
            second[w] = np.where(front, z[w], np.maximum(second[w], dome))
            z[w] = np.maximum(z[w], dome)
            tone[w] = np.where(front, F(rng.uniform(0.80, 1.14)), tone[w])
            inside[w] = _blend(inside[w], 1 - rho, 0.15)
    joint = np.exp(-(z - second) / 9)
    joint *= 0.25 + 0.75 * P.smoothstep(pt.fbm(noise, 70, 3, offset=29), 0.34, 0.60)
    joint = np.maximum(joint, P.clip01(R.soften(joint, 3) * 1.5))
    return z, inside, joint, tone


def _knobs(pt: R.Patch, noise: P.Noise, z: np.ndarray, solid: np.ndarray, step: float,
           size: tuple[float, float], lift: float) -> None:
    """Weld smaller rounded lumps to the surface."""
    rng = noise.rng
    ys, xs = pt.win
    bent = (pt.fbm(noise, size[1] * 0.9, 3, offset=61) - 0.5) * size[1] * 0.9
    turn = (pt.fbm(noise, size[1] * 0.9, 3, offset=67) - 0.5) * size[1] * 0.9
    base = R.soften(z, size[1] * 0.5)
    for cx, cy in P.jittered_seeds(rng, xs.start, ys.start, xs.stop, ys.stop, step, step * 0.8):
        r = rng.uniform(*size)
        iy, ix = int((cy - ys.start) * R.SS), int((cx - xs.start) * R.SS)
        if not (0 <= iy < pt.shape[0] and 0 <= ix < pt.shape[1] and solid[iy, ix]) or rng.random() < 0.22:
            continue
        a, flat = rng.uniform(0, math.pi), rng.uniform(0.62, 0.95)
        w = pt.sub(cx - r * 1.5, cy - r * 1.5, cx + r * 1.5, cy + r * 1.5)
        dx, dy = pt.x[:, w[1]] - cx + bent[w], pt.y[w[0]] - cy + turn[w]
        u, v = dx * math.cos(a) + dy * math.sin(a), (dy * math.cos(a) - dx * math.sin(a)) / flat
        d = (u * u + v * v) / (r * r)
        dome = base[w] + r * lift * (np.sqrt(np.maximum(1 - d, 0)) * 1.5 - 0.62) - 9 * np.maximum(d - 1, 0)
        z[w] = _blend(z[w], dome, 3.5)


def _pits(pt: R.Patch, noise: P.Noise, z: np.ndarray, solid: np.ndarray, count: int,
          size: tuple[float, float], depth: float, crowd: np.ndarray | None = None,
          squash: tuple[float, float] = (0.5, 1.0)) -> None:
    """Dissolve hollows with ragged rims into the surface."""
    rng = noise.rng
    ys, xs = pt.win
    n = count * 6
    px, py = rng.uniform(xs.start, xs.stop, n), rng.uniform(ys.start, ys.stop, n)
    rs = size[0] + (size[1] - size[0]) * rng.random(n) ** 2.4
    flat, turn, keep = rng.uniform(*squash, n), rng.uniform(-0.6, 0.6, n), rng.random(n)
    span = float(size[1])
    ragged = pt.fbm(noise, max(2.5, span * 0.8), 2, offset=83)
    done = 0
    for cx, cy, r, f, a, k in zip(px, py, rs, flat, turn, keep):
        iy = min(int((cy - ys.start) * R.SS), pt.shape[0] - 1)
        ix = min(int((cx - xs.start) * R.SS), pt.shape[1] - 1)
        if not solid[iy, ix] or (crowd is not None and k > crowd[iy, ix]):
            continue
        w = pt.sub(cx - r * 1.5 - 1, cy - r * 1.5 - 1, cx + r * 1.5 + 2, cy + r * 1.5 + 2)
        dx, dy = pt.x[:, w[1]] - cx, pt.y[w[0]] - cy
        c, s = math.cos(a), math.sin(a)
        u, v = dx * c + dy * s, (dy * c - dx * s) / f
        d = np.sqrt(u * u + v * v) / r + (ragged[w] - 0.5) * 1.1
        z[w] -= depth * r * P.smoothstep(1.08 - d, 0.0, 0.85)
        done += 1
        if done >= count:
            return


# ------------------------------------------------------------------ caves
def _segment(px, py, a, b) -> np.ndarray:
    vx, vy = b[0] - a[0], b[1] - a[1]
    t = P.clip01(((px - a[0]) * vx + (py - a[1]) * vy) / max(vx * vx + vy * vy, 1e-6))
    return np.hypot(px - a[0] - vx * t, py - a[1] - vy * t)


def _depth_in(cave: Cave, x: np.ndarray, y: np.ndarray, noise: P.Noise) -> tuple[np.ndarray, float]:
    """Signed distance into the opening (positive inside) and its half size."""
    if cave.kind == "tunnel":
        d = np.full(np.broadcast_shapes(x.shape, y.shape), -1e3, F)
        for mx, my, r in cave.mouths:
            d = np.maximum(d, r + 0.5 - np.hypot(x - mx, (y - my) * 1.04))
        return d, float(cave.mouths[0][2])
    if cave.kind == "crevice":
        d = np.full(np.broadcast_shapes(x.shape, y.shape), 1e3, F)
        for a, b in zip(cave.path, cave.path[1:]):
            d = np.minimum(d, _segment(x, y, a, b))
        r = float(cave.mouths[0][2])
        return r * (0.62 + 0.75 * noise.fbm(x, y, 26, 2, offset=907)) - d, r
    poly = np.array(cave.interior, F)
    cx, cy = poly.mean(0)
    rx, ry = np.ptp(poly[:, 0]) / 2, np.ptp(poly[:, 1]) / 2
    rho = np.sqrt(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2)
    d = (1 - rho) * ry
    if cave.kind in ("grotto", "nest"):
        # A ragged brow hangs into the upper part, the floor is flatter.
        brow = cy - ry * 0.80 + (noise.fbm(x, y * 0.3, 46, 2, offset=930 + cave.id) - 0.5) * 22
        d = np.minimum(d, (y - brow) * 0.8)
    return d.astype(F), float(ry)


class Opening:
    """One carved cave: where it is, how deep inside and how open (screen patch arrays)."""

    def __init__(self, pt: R.Patch, noise: P.Noise, cave: Cave) -> None:
        xs, ys = [p[0] for p in cave.interior], [p[1] for p in cave.interior]
        self.cave = cave
        self.w = w = pt.sub(min(xs) - 78, min(ys) - 78, max(xs) + 78, max(ys) + 78)
        x, y = np.broadcast_arrays(pt.x[:, w[1]], pt.y[w[0]])
        amp = 9.0 if cave.kind == "crevice" else 15.0
        wx = (noise.fbm(x, y, 21, 3, offset=700 + cave.id * 9) - 0.5) * amp
        wy = (noise.fbm(x, y, 21, 3, offset=750 + cave.id * 9) - 0.5) * amp
        self.d, self.r = _depth_in(cave, x + wx, y + wy, noise)
        cy = (min(ys) + max(ys)) / 2
        mid = cy if cave.kind not in ("tunnel", "crevice") else None
        if mid is None:
            # Height within the nearest part of the opening.
            if cave.kind == "tunnel":
                pts = cave.mouths
                dist = np.stack([np.hypot(x - px, y - py) for px, py, _ in pts])
                mid = np.array([p[1] for p in pts], F)[dist.argmin(0)]
            else:
                mid = np.interp(x + (y - cy) * 0.9, [p[0] for p in cave.path], [p[1] for p in cave.path])
        self.v = np.clip((y - mid) / self.r, -1.2, 1.2)
        # The ceiling recedes at once, the floor runs in slowly and stays visible.
        self.run = np.maximum(self.d, 0) * (1.15 - 0.62 * self.v)
        self.open = P.clip01(self.d * 1.2 + 0.5)

    def carve(self, z: np.ndarray) -> None:
        w, r = self.w, self.r
        skin = R.soften(z[w], 14)
        lip = np.exp(-(np.minimum(self.d, 0) / (4 + r * 0.26)) ** 2) * (self.d <= 0)
        ground = z[w] + lip * (3.0 + r * 0.24) * (0.6 - 0.5 * self.v)
        inner = skin + (z[w] - skin) * 0.6 - (3 + r * 1.9 * (1 - np.exp(-self.run / (r * 0.55))))
        z[w] = np.where(self.d > 0, np.minimum(inner, z[w]), ground)

    def dim(self, col: np.ndarray) -> None:
        """Fade the walls into blue-black with distance from the mouth."""
        w = self.w
        far = P.smoothstep(self.run / self.r, 0.05, 0.95)[..., None]
        ceiling = P.smoothstep(-self.v, -0.1, 0.8)[..., None] * 0.55
        shade = 1 - (1 - (1 - far) * (1 - ceiling)) * P.clip01(self.d + 0.5)[..., None]
        col[w] = ABYSS + (col[w] - ABYSS) * shade


    def finish(self, pt: R.Patch) -> None:
        """Screen-size masks for the front layer: ``gap`` (open) and ``cover`` (rock around it)."""
        full = np.zeros(pt.shape, F)
        full[self.w] = self.open
        gap = R.down(full, R.SS)
        ys, xs = (slice(s.start // R.SS, -(-s.stop // R.SS)) for s in self.w)
        self.gap = gap[ys, xs]
        self.win = (slice(ys.start + pt.win[0].start, ys.stop + pt.win[0].start),
                    slice(xs.start + pt.win[1].start, xs.stop + pt.win[1].start))
        x, y = P.grid(self.win)
        poly = self.cave.interior
        out = np.full(self.gap.shape, 1e3, F)
        for a, b in zip(poly, poly[1:] + poly[:1]):
            out = np.minimum(out, _segment(x, y, a, b))
        out[P.mask_surface(poly, self.win)] = 0
        # Wide enough to hide a body longer than the hole.
        self.cover = 1 - P.smoothstep(out, 58, 74)


def _rubble(pt: R.Patch, noise: P.Noise, z: np.ndarray, hole: Opening) -> None:
    """Loose stones on the floor of a wide cave."""
    rng = noise.rng
    cave = hole.cave
    xs = [p[0] for p in cave.interior]
    low = max(p[1] for p in cave.interior)
    for _ in range(5 if cave.kind in ("grotto", "nest") else 1):
        r = 1.8 + 5.5 * rng.random() ** 2
        t = rng.uniform(-0.75, 0.75)
        cx = (min(xs) + max(xs)) / 2 + t * (max(xs) - min(xs)) / 2
        cy = low - r * 0.6 - hole.r * (1 - math.sqrt(1 - t * t)) - rng.uniform(1, 9)
        w = pt.sub(cx - r - 1, cy - r - 1, cx + r + 1, cy + r + 1)
        dx, dy = np.broadcast_arrays(pt.x[:, w[1]] - cx, (pt.y[w[0]] - cy) * 1.4)
        ragged = noise.fbm(dx + cx, dy + cy, 4.5, 2, offset=871)
        d = (dx * dx + dy * dy) / (r * r) + (ragged - 0.5) * 1.5
        mid = z[min(w[0].stop, pt.shape[0]) - 1, (w[1].start + w[1].stop) // 2]
        z[w] = np.where(d < 1, np.maximum(z[w], mid + r * 0.7 * np.sqrt(np.maximum(1 - d, 0)) + (ragged - 0.5) * 2), z[w])


# ------------------------------------------------------------------ colour
def _albedo(pt: R.Patch, noise: P.Noise, z: np.ndarray, upward: np.ndarray, water: float,
            offset: float) -> np.ndarray:
    """Linear stone colour with its living film, worked out once per pixel."""
    proud = R.down(P.clip01((z - R.soften(z, 5)) / 3.0 + 0.45), R.SS)      # knobs, not hollows
    sunk = R.down(P.clip01((R.soften(z, 3) - z) / 2.6), R.SS)
    upward = R.down(upward, R.SS)
    full, pt = pt.shape, R.Patch(pt.win, 1)
    x, y = pt.x, pt.y

    def patch(cell: float, lo: float, hi: float, k: float, octaves: int = 4) -> np.ndarray:
        return P.smoothstep(pt.fbm(noise, cell, octaves, offset + k, 0.62), lo, hi)

    def lay(a: np.ndarray, b: np.ndarray, t: np.ndarray) -> np.ndarray:
        return a + (b - a) * t[..., None]

    wet = P.smoothstep(y, water - 4, water + 26)
    deep = P.smoothstep(y, water + 60, 650)
    col = lay(np.broadcast_to(BEIGE, pt.shape + (3,)), CREAM, patch(58, 0.42, 0.66, 3))
    col = lay(col, UMBER, patch(74, 0.48, 0.70, 13) * 0.75)
    col = lay(col, UMBER * 0.8, patch(15, 0.52, 0.74, 19) * 0.40)
    col = lay(col, MAUVE, patch(40, 0.50, 0.63, 29) * wet * 0.62 * proud)
    col = lay(col, ROSE, patch(33, 0.53, 0.64, 41) * wet * 0.66 * proud)
    film = patch(36, 0.46, 0.66, 53) * P.clip01(0.35 + upward)
    col = lay(col, OLIVE, film * (0.20 + 0.40 * wet))
    col = lay(col, CREAM * 1.12, patch(7, 0.66, 0.78, 71, 2) * proud * 0.45)
    col = col * (1 - (1 - STAIN) * sunk[..., None])
    cool = np.array([0.50, 0.52, 0.60], F)
    col = col * (1 - (1 - cool) * (deep * 0.55)[..., None])
    # Dry stone is warm and pale; the splash line above the water stays dark.
    line = water - 9 + (noise.fbm(x, x * 0, 34, 3, offset=offset + 90) - 0.5) * 9
    band = P.smoothstep(y - line, -3, 2) * (1 - P.smoothstep(y, water - 1, water + 7))
    dry = (1 - P.smoothstep(y - line, -4, 3))[..., None]
    col = col * (1 + dry * np.array([0.02, -0.05, -0.14], F))
    # The water in front turns everything blue: start warmer below the line.
    col = col * (1 + wet[..., None] * np.array([0.06, -0.06, -0.26], F))
    col = col * (1 - 0.50 * band)[..., None]
    return np.stack([R.up(col[..., c], R.SS, full) for c in range(3)], -1)


# ------------------------------------------------------------------ painting
def _texture(pt: R.Patch, noise: P.Noise, z: np.ndarray, solid: np.ndarray, offset: float,
             joint: np.ndarray | None = None) -> np.ndarray:
    """Knobs, joints, hollows, pores and grain (``joint`` only for the big piles)."""
    x, y = pt.x, pt.y
    area = float(solid.mean()) * pt.shape[0] * pt.shape[1] / R.SS ** 2
    if joint is not None:
        _knobs(pt, noise, z, solid, 52, (20, 38), 0.55)
    _knobs(pt, noise, z, solid, 25, (8, 17), 0.42)
    if joint is not None:
        z -= 30 * joint
        # Rubble wedged in the joints and broken knobs across them.
        _knobs(pt, noise, z, solid & (joint > 0.12), 21, (7, 16), 0.50)
        # Undercuts and shallow recesses, mostly along the joints.
        _pits(pt, noise, z, solid, int(area / 9000), (13, 27), 0.80, joint * 1.2 + 0.10, (0.28, 0.6))
    crowd = P.smoothstep(pt.fbm(noise, 46, 2, offset=offset + 31), 0.36, 0.66)
    if joint is not None:
        _pits(pt, noise, z, solid, int(area / 1700), (6, 17), 0.70, crowd)
    _pits(pt, noise, z, solid, int(area / 300), (2.4, 6.0), 0.70, crowd)
    _pits(pt, noise, z, solid, int(area / 75), (0.9, 2.4), 0.85, crowd * 0.8 + 0.2)
    grain = np.abs(pt.fbm(noise, 9, 3, offset=offset + 43) - 0.5)
    z += (pt.fbm(noise, 17, 3, offset=offset + 37) - 0.5) * 7 - grain * 5
    z += (pt.fbm(noise, 2.6, 2, offset=offset + 47) - 0.5) * 1.1
    return z


def _bulk(z: np.ndarray) -> np.ndarray:
    """Broad light and dark of whole boulders, so they stay round under the texture."""
    gy, gx = np.gradient(R.soften(z, 13))
    gy, gx = gy * R.SS, gx * R.SS
    c = (-gx * R.KEY[0] - gy * R.KEY[1] + R.KEY[2]) / np.sqrt(gx * gx + gy * gy + 1)
    return 0.42 + 0.86 * P.clip01((c + 0.15) / 1.15)


def paint_piles(cv: P.Canvas, noise: P.Noise, terrain: Terrain) -> list[Opening]:
    """Paint every rock pile with its caves; returns the openings."""
    top = min(b[1] - b[3] for pile in terrain.boulders for b in pile) - 12
    pt = R.Patch(P.window(0, top, C.WIDTH - 1, 690))
    z, inside, joint, tone = _boulders(pt, noise, terrain.boulders)
    solid = inside > 0
    _texture(pt, noise, z, solid, 200, joint)
    holes = [Opening(pt, noise, cave) for cave in terrain.caves]
    for hole in holes:
        hole.carve(z)
        if hole.cave.kind not in ("crevice", "tunnel"):
            _rubble(pt, noise, z, hole)
    lamp, sky, upward = R.light(z)
    alb = _albedo(pt, noise, z, upward, float(terrain.water_top), 200)
    alb *= R.soften(tone, 3)[..., None]
    lamp = lamp * _bulk(z)
    for hole in holes:
        if hole.cave.kind in ("grotto", "nest"):
            floor = P.smoothstep(hole.v, 0.25, 0.8) * P.clip01(hole.d) * P.clip01(upward[hole.w] * 1.6 - 0.2)
            alb[hole.w] += (SAND - alb[hole.w]) * (floor * 0.45)[..., None]
    col = R.develop(alb, lamp, sky)
    for hole in holes:
        hole.dim(col)
    pt.over(cv, col, P.clip01(inside * 70 + 1.0))
    for hole in holes:
        hole.finish(pt)
    return holes


def paint_stone(cv: P.Canvas, noise: P.Noise, outline: list, terrain: Terrain, index: int) -> None:
    """Paint one loose stone, filling its collision outline."""
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    pt = R.Patch(P.window(min(xs) - 12, min(ys) - 12, max(xs) + 12, max(ys) + 12))
    x, y = np.broadcast_arrays(pt.x, pt.y)
    dx = (pt.fbm(noise, 18, 3, 511 + index) - 0.5) * 9
    dy = (pt.fbm(noise, 18, 3, 521 + index) - 0.5) * 9
    edge = np.full(pt.shape, 1e3, F)
    for a, b in zip(outline, outline[1:] + outline[:1]):
        edge = np.minimum(edge, _segment(x + dx, y + dy, a, b))
    mask = P.mask_surface(outline, pt.win).repeat(R.SS, 0).repeat(R.SS, 1)
    iy = np.clip(np.arange(pt.shape[0])[:, None] + np.rint(dy * R.SS).astype(int), 0, pt.shape[0] - 1)
    ix = np.clip(np.arange(pt.shape[1])[None, :] + np.rint(dx * R.SS).astype(int), 0, pt.shape[1] - 1)
    edge = np.where(mask[iy, ix], edge, -edge)
    radius = (max(ys) - min(ys)) * 0.50
    t = P.clip01(edge / radius)
    z = np.where(edge > 0, radius * 0.85 * np.sqrt(1 - (1 - t) ** 2), edge * 2).astype(F)
    solid = edge > 0
    _knobs(pt, noise, z, solid, 34, (13, 24), 0.50)
    _texture(pt, noise, z, solid, 540 + index * 40)
    lamp, sky, upward = R.light(z)
    col = R.develop(_albedo(pt, noise, z, upward, float(terrain.water_top), 540 + index * 40), lamp, sky)
    pt.over(cv, col, P.clip01(edge * R.SS + 0.5))
