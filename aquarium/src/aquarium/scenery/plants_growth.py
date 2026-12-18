"""Growth stages of the placeable plant groups (F12). Owner: plants agent.

Every group (``val_a`` ... ``crypt_d``) is drawn at ``world.flora.plants[id].growth``. Growth 1.0 is
the original artwork, pixel for pixel (the sprites painted in ``plants._paint_all``). Every other
growth is picked from pre-painted *stages* (cached on disk, one entry for all groups) of the same
stems, ribbons and leaves: the painters here take their random numbers from per-item generators
(never the shared planting rng), so a stage shows the same plant a little younger or older. A stage
is stretched vertically by at most ~12 % to hit the exact height, so growth is continuous.

Pruning (``PRUNED``): every sprite of the group is cropped flat at the cut height; stems that regrow
get new side shoots (pre-painted), ribbons and crypts get a few new leaves beside the old, cut ones.
"""
from __future__ import annotations

import math
import random

import numpy as np
import pygame

from aquarium.core import config as C

from .plants_draw import RGB, Canvas, Sprite, jitter, leaf, mix, ovate, ribbon, shade, spine

UP = -math.pi / 2
SURF = C.WATER_TOP
WATER = (30, 78, 72)

STAGES = {
    "rotala": (0.35, 0.40, 0.46, 0.53, 0.61, 0.70, 0.80, 0.90, 1.0, 1.1, 1.2, 1.3),
    "vallisneria": (0.35, 0.43, 0.52, 0.63, 0.75, 0.87, 1.0, 1.15, 1.3),
    "crypt": (0.35, 0.45, 0.58, 0.72, 0.86, 1.0, 1.15, 1.3),
}
SHOOT_LEN = (8, 11, 15, 20, 27, 36, 48, 63, 82, 107, 140, 182, 236, 306, 400)
SHOOT_LEAN = (-0.52, -0.27, 0.27, 0.52)      # four variants per length; a stem takes two of them
Q = 48                      # vertical stretch is quantised to 1/Q (about 2 % of the height)


def peek(rng: random.Random, *spec: tuple[float, float] | None) -> list[float]:
    """The next draws ``rng.uniform(a, b)`` would return (``None`` = ``rng.random()``), without
    consuming them. Lets the planting code record the numbers a painter is about to use."""
    twin = random.Random()
    twin.setstate(rng.getstate())
    return [twin.random() if s is None else twin.uniform(*s) for s in spec]


def peek_crypt(rng: random.Random) -> dict:
    """The numbers ``plants_species.crypt`` is about to draw: its leaves, outer first."""
    twin = random.Random()
    twin.setstate(rng.getstate())
    count = twin.randint(10, 13)
    offs = sorted((twin.uniform(-1.45, 1.45) for _ in range(count)), key=abs, reverse=True)
    leaves = []
    for off in offs:
        stalk, colr = twin.uniform(0.12, 0.34), twin.random()
        leaves.append([off, stalk, colr, twin.uniform(0.55, 0.85), twin.uniform(0.17, 0.24), twin.uniform(3, 4.5)])
    return {"leaves": leaves}


def stage_index(kind: str, g: float) -> tuple[int, float]:
    """(nearest stage, vertical stretch to reach growth g from it)."""
    stages = STAGES[kind]
    k = min(range(len(stages)), key=lambda i: abs(math.log(g / stages[i])))
    f = g / stages[k]
    return k, (1.0 if abs(f - 1.0) < 0.5 / Q else round(f * Q) / Q)


# ---------------------------------------------------------------------- rotala
def rotala_stem(cv: Canvas, seed: str, x: float, y: float, h: float, lean: float, curve0: float,
                haze: float, g: float) -> None:
    """Rotala stem at growth ``g`` (``h`` = its length now): same painting rules as
    ``plants_species.rotala``, node by node with generators of their own so stages match."""
    pts = spine(x, y, UP + lean, h, curve0 * g, 40)
    cv.stroke([p[:2] for p in pts], (*mix((112, 92, 62), WATER, haze), 255), 2.4, 1.2)
    tone = random.Random(seed).random()
    crown = mix((206, 94, 98), (230, 150, 90), tone)
    d, k = 0.2 * h, 0
    while d < h:
        rng = random.Random(f"{seed}:{k}")
        t = d / h
        d += 8.5 * rng.uniform(0.78, 1.25)
        k += 1
        px, py, a = pts[min(40, int(t * 40))]
        col = mix((74, 120, 58), (134, 150, 62), (t - 0.35) * 2.2)
        col = mix(col, (196, 96, 86), (t - 0.66) * 3.4)
        col = mix(col, crown, (t - 0.84) * 6.0)
        col = mix(col, WATER, haze + 0.16 * (1.0 - t))
        size = (15.0 - 3.0 * t) * (1.0 - 0.45 * max(0.0, (t - 0.7) / 0.3)) * rng.uniform(0.82, 1.18)
        for side in ((-1, 1) if t < 0.96 else (-0.35, 0.35)):
            if t < 0.9 and rng.random() < 0.12:
                continue
            sz = size * rng.uniform(0.85, 1.12)
            leaf(cv, px, py, a + side * rng.uniform(0.7, 1.35), sz, sz * 0.46,
                 jitter(col, rng, 0.14), profile=ovate, curve=-side * 0.35, alpha=240, n=7,
                 midrib=mix(col, (220, 210, 160), 0.3), base_dark=0.8)


def rotala_sprite(seed: str, it: dict, g: float, nrng) -> tuple[pygame.Surface, int, int]:
    h = it["h"] * g
    cv = Canvas(it["x"] - 70, it["floor"] - h - 40, 140, h + 52, (90, 130, 60))
    rotala_stem(cv, seed, it["x"], it["y"], h, it["lean"], it["curve"], it["haze"], g)
    return cv.bake(nrng)


def shoot_sprite(seed: str, length: int, lean: float, haze: float, nrng) -> tuple[pygame.Surface, int, int]:
    """A side shoot: a small stem leaning outward, base at (70, length + 40) of its surface."""
    cv = Canvas(0, 0, 140, length + 52, (90, 130, 60))
    rotala_stem(cv, seed, 70.0, length + 40.0, float(length), lean, -lean * 1.2, haze, 1.0)
    return cv.bake(nrng)


# ---------------------------------------------------------------- vallisneria
def ribbon_shape(it: dict, g: float) -> tuple[float, float]:
    """(rise, lie) of a ribbon at growth g: it rises ``g`` times its full height, so the plant is
    ``g`` times as tall; the part above the water surface lies along it (current to the left). The
    lying part appears when the ribbon reaches the surface and keeps growing above growth 1."""
    y = it["y"]
    rise_surf = y - (it["surf"] + it["top_u"])
    rise1 = rise_surf * it["frac"] if it["lie"] <= 0 else rise_surf
    want = rise1 * g
    rise = min(want, rise_surf)
    lie = max(0.0, want - rise_surf) + max(0.0, it["lie"]) * min(1.0, max(0.0, (g - 0.85) / 0.15))
    return rise, (lie if lie >= 8.0 else 0.0)


def ribbon_sprite(it: dict, g: float, nrng) -> tuple[pygame.Surface, int, int]:
    """One vallisneria ribbon at growth g (geometry and shading of ``plants_species.vallisneria``)."""
    x, y, width = it["bx"], it["y"], it["w"]
    col = tuple(it["col"])
    rise, lie = ribbon_shape(it, g)
    top_y = y - rise
    total = rise + lie
    left = 170 + lie
    cy0 = int(top_y) - 14
    cv = Canvas(x - left, cy0, left + 90, it["floor"] - cy0 + 16, (70, 120, 50))
    n = 64
    bend, freq, wig, turn = it["bend"], it["freq"], it["wig"], it["turn"]
    fan_out = it["fan"]
    mid: list[tuple[float, float]] = []
    for i in range(n + 1):
        s = total * i / n
        if s < rise - turn or lie <= 0:
            u = min(1.0, s / max(1.0, rise))
            mid.append((x + fan_out * u ** 1.3 + bend * math.sin(u * freq) * u
                        + 3.5 * math.sin(u * 9 + wig) * u - 34 * u ** 3, y - s))
        else:
            px, py = mid[-1]
            k = min(1.0, (s - (rise - turn)) / (turn * 1.7))
            a = UP - k * math.pi / 2
            step = total / n
            ny = py + math.sin(a) * step
            if k >= 1.0:
                ny = py + (top_y - py) * 0.12 + 1.1 * math.sin(s * 0.06 + wig)
            mid.append((px + math.cos(a) * step, ny))
    left_e, right_e = [], []
    for i, (px, py) in enumerate(mid):
        t = i / n
        qx, qy = mid[min(n, i + 1)]
        rx, ry = mid[max(0, i - 1)]
        d = math.hypot(qx - rx, qy - ry) or 1.0
        nx, ny = -(qy - ry) / d, (qx - rx) / d
        twist = 0.72 + 0.28 * math.cos(t * 17 + wig)
        half = width * 0.5 * ribbon(t) * twist
        left_e.append((px + nx * half, py + ny * half))
        right_e.append((px - nx * half, py - ny * half))
    base = mix(shade(col, 0.78), (60, 120, 50), 0.45)
    tip = mix(col, (150, 205, 95), 0.5)
    for i in range(n):
        t = i / n
        c = mix(base, tip, t ** 0.8)
        gl = 0.9 + 0.14 * math.cos(t * 17 + wig + 1.2)
        cv.poly([mid[i], left_e[i], left_e[i + 1], mid[i + 1]], (*shade(c, gl * 1.1), 215))
        cv.poly([mid[i], right_e[i], right_e[i + 1], mid[i + 1]], (*shade(c, gl * 0.86), 215))
    cv.line(mid[:-3], (*mix(tip, (200, 226, 150), 0.5), 185), 0.7)
    cv.line(left_e[:-2], (*shade(base, 0.75), 190), 0.5)
    return cv.bake(nrng)


# ---------------------------------------------------------------------- crypt
def crypt_sprite(it: dict, g: float, nrng) -> tuple[pygame.Surface, int, int]:
    """Cryptocoryne rosette at growth g: fewer, smaller leaves when young, more and larger when old."""
    x, y, size = it["x"], it["y"], it["size"]
    water, haze = WATER, it["haze"]
    leaves = it["leaves"]                   # [off, stalk, colr, length, width, waves], outer first
    count = len(leaves)
    n = max(4, round(count * (0.4 + 0.6 * g))) if g <= 1.0 else round(count * (1.0 + 1.6 * (g - 1.0)))
    chosen = list(leaves[count - n:]) if n <= count else list(leaves)
    if n > count:
        extra = random.Random(f"crypt{it['idx']}:{x}")
        for _ in range(n - count):
            chosen.append([extra.uniform(-1.45, 1.45), extra.uniform(0.12, 0.34), extra.random(),
                           extra.uniform(0.55, 0.85), extra.uniform(0.17, 0.24), extra.uniform(3, 4.5)])
        chosen.sort(key=lambda r: abs(r[0]), reverse=True)
    sz = size * g
    reach = size * 1.25 * max(1.0, g)
    cv = Canvas(x - reach, y - reach, reach * 2, reach + 24, (70, 100, 50))
    for i, (off, stalk_u, colr, len_u, wid_u, waves) in enumerate(chosen):
        ang = UP + off
        stalk = sz * stalk_u
        sx, sy = x + math.cos(ang) * stalk, y + math.sin(ang) * stalk * 1.15
        col = mix((88, 114, 54), (118, 92, 52), colr ** 1.5)
        col = mix(shade(col, 0.75 + 0.4 * i / len(chosen)), water, haze)
        cv.stroke([(x, y), (sx, sy)], (*shade(col, 0.8), 255), 2.0, 1.4)
        leaf(cv, sx, sy, ang + off * 0.1, sz * len_u, sz * wid_u, col, droop=0.25 * abs(off), wave=0.14,
             waves=waves, alpha=245, midrib=mix(col, (196, 150, 110), 0.45), veins=4,
             vein_col=shade(col, 0.72), n=18)
    return cv.bake(nrng)


# ---------------------------------------------------------------- cache content
def _trim(part: tuple[pygame.Surface, int, int]) -> tuple[pygame.Surface, int, int]:
    """Drop the empty border of a baked sprite (smaller cache, faster start)."""
    surf, x, y = part
    r = surf.get_bounding_rect(min_alpha=1)
    if r.size == surf.get_size() or not r.width or not r.height:
        return part
    return surf.subsurface(r).copy(), x + r.x, y + r.y


def _pack(parts: dict[str, tuple[pygame.Surface, int, int]]) -> dict[str, pygame.Surface]:
    from .plants import _pack as pack_meta
    parts = {k: _trim(v) for k, v in parts.items()}
    out = {k: v[0] for k, v in parts.items()}
    out["meta"] = pack_meta({k: [v[1], v[2]] for k, v in parts.items()})
    return out


def paint_stages(seed: int, growth: dict) -> dict[str, tuple[pygame.Surface, int, int]]:
    """Every stage of every group: key ``<gid>__s<k>__<i>``. ``growth`` is the planting record."""
    parts: dict[str, tuple[pygame.Surface, int, int]] = {}
    for gid, rec in growth.items():
        kind = rec["kind"]
        for k, s in enumerate(STAGES[kind]):
            if s == 1.0:
                continue                      # growth 1.0 is the original artwork
            for i, it in enumerate(rec["items"]):
                nrng = np.random.default_rng([seed, 31, i, k, sum(map(ord, gid))])
                if kind == "rotala":
                    parts[f"{gid}__s{k}__{i}"] = rotala_sprite(f"{seed}:{gid}:{i}", it, s, nrng)
                elif kind == "vallisneria":
                    parts[f"{gid}__s{k}__{i}"] = ribbon_sprite(it, s, nrng)
                else:
                    parts[f"{gid}__s{k}__{i}"] = crypt_sprite(it, s, nrng)
    return parts


def paint_extras(seed: int, haze: float) -> dict[str, tuple[pygame.Surface, int, int]]:
    """Side shoots (two lean variants x ``SHOOT_LEN``) and the drifting cut pieces."""
    parts: dict[str, tuple[pygame.Surface, int, int]] = {}
    for j, ln in enumerate(SHOOT_LEN):
        for v, lean in enumerate(SHOOT_LEAN):
            nrng = np.random.default_rng([seed, 47, j, v])
            parts[f"shoot__{j}__{v}"] = shoot_sprite(f"{seed}:shoot:{j}:{v}", ln, lean, haze, nrng)
    rng = random.Random(seed + 77)
    for v in range(4):                        # rotala stem pieces: a short stem with a leaf pair
        cv = Canvas(0, 0, 24, 24, (90, 130, 60))
        rotala_stem(cv, f"{seed}:piece:{v}", 12.0, 21.0, 18.0 + 3 * v, rng.uniform(-0.5, 0.5), 0.0, 0.05, 1.0)
        parts[f"piece__rotala__{v}"] = cv.bake(np.random.default_rng([seed, 53, v]))
    for v in range(4):                        # ribbon pieces
        cv = Canvas(0, 0, 40, 14, (70, 120, 50))
        w = 5.5 + v * 0.5
        col = jitter((98, 146, 58), rng, 0.12)
        a = rng.uniform(-0.25, 0.25)
        pts = [(4 + i * 32 / 8, 7 + math.sin(i * 0.7 + v) * 2.0 + a * i) for i in range(9)]
        for i in range(8):
            c = shade(col, 0.9 + 0.2 * i / 8)
            cv.poly([(pts[i][0], pts[i][1] - w / 2), (pts[i + 1][0], pts[i + 1][1] - w / 2),
                     (pts[i + 1][0], pts[i + 1][1] + w / 2), (pts[i][0], pts[i][1] + w / 2)], (*c, 225))
        parts[f"piece__vallisneria__{v}"] = cv.bake(np.random.default_rng([seed, 59, v]))
    for v in range(4):                        # crypt leaf pieces
        cv = Canvas(0, 0, 36, 20, (70, 100, 50))
        col = mix((88, 114, 54), (118, 92, 52), rng.random())
        leaf(cv, 4, 10 + rng.uniform(-2, 2), rng.uniform(-0.3, 0.3), 24 + 3 * v, 7.5, col, wave=0.14, waves=3.5,
             midrib=mix(col, (196, 150, 110), 0.45), veins=3, vein_col=shade(col, 0.72), n=12)
        parts[f"piece__crypt__{v}"] = cv.bake(np.random.default_rng([seed, 61, v]))
    return parts


def paint_all(seed: int, growth: dict, shoot_haze: float = 0.09) -> dict[str, pygame.Surface]:
    """Everything the growth code needs, as one disk-cache entry."""
    return _pack({**paint_stages(seed, growth), **paint_extras(seed, shoot_haze)})


# ---------------------------------------------------------------------- runtime
def stretch(surf: pygame.Surface, x: int, y: int, f: float, uniform: bool = False) -> tuple[pygame.Surface, int, int]:
    """Stretch a sprite about its bottom edge (``uniform`` keeps the proportions, about the bottom centre)."""
    if f == 1.0:
        return surf, x, y
    w, h = surf.get_size()
    nw, nh = (max(2, round(w * f)), max(2, round(h * f))) if uniform else (w, max(2, round(h * f)))
    out = pygame.transform.smoothscale(surf, (nw, nh))
    return out, x + (w - nw) // 2, y + h - nh


def crop_top(surf: pygame.Surface, x: int, y: int, line: float) -> tuple[pygame.Surface, int, int]:
    """Remove everything above the tank height ``line`` (a flat cut)."""
    row = int(round(line - y))
    w, h = surf.get_size()
    if row <= 0:
        return surf, x, y
    if row >= h - 1:
        return pygame.Surface((2, 2), pygame.SRCALPHA), x, y + h - 2
    return surf.subsurface((0, row, w, h - row)).copy(), x, y + row


def compose(parts: list[tuple[pygame.Surface, int, int]]) -> tuple[pygame.Surface, int, int]:
    rect = None
    for s, x, y in parts:
        r = pygame.Rect(x, y, *s.get_size())
        rect = r if rect is None else rect.union(r)
    out = pygame.Surface(rect.size, pygame.SRCALPHA)
    for s, x, y in parts:
        out.blit(s, (x - rect.x, y - rect.y))
    return out, rect.x, rect.y


def stem_tip(it: dict, g: float, line: float) -> tuple[float, float, float] | None:
    """Where the stem (at growth g) crosses the tank height ``line``: (x, y, direction)."""
    pts = spine(it["x"], it["y"], UP + it["lean"], it["h"] * g, it["curve"] * g, 40)
    for (x0, y0, a0), (x1, y1, a1) in zip(pts, pts[1:]):
        if y1 <= line <= y0:
            u = (y0 - line) / max(1e-6, y0 - y1)
            return x0 + (x1 - x0) * u, line, a0 + (a1 - a0) * u
    return None


def scale_uniform(surf: pygame.Surface, f: float) -> pygame.Surface:
    if f == 1.0:
        return surf
    w, h = surf.get_size()
    return pygame.transform.smoothscale(surf, (max(2, round(w * f)), max(2, round(h * f))))


def nearest(values, x: float) -> int:
    return min(range(len(values)), key=lambda i: abs(math.log(x / values[i])))


class Growth:
    """System: keeps every plant group drawn at its growth (and remembers where it was pruned).

    Work is spread: at most one sprite per frame is painted from the stages, and the layer is only
    re-assembled when the whole group is ready. Nothing runs while no plant changes.
    """

    OVERLAY_MIN = 0.1       # regrown growth (fraction of the height) before new leaves show

    def __init__(self, world, layer, meta: dict, surfs: dict[str, pygame.Surface]) -> None:
        self.layer = layer
        self.rec = meta["growth"]
        self.ground = meta["ground"]
        self.surfs = surfs
        self.xy = _unpack_xy(surfs["meta"])
        self.idx = {gid: [i for i, s in enumerate(layer.sprites) if s.group == gid] for gid in self.rec}
        self.orig = {i: layer.sprites[i] for ids in self.idx.values() for i in ids}
        self.shown = {gid: ("n", STAGES[r["kind"]].index(1.0), 1.0) for gid, r in self.rec.items()}
        self.cut: dict[str, tuple[float, float]] = {}      # gid -> (growth after the cut, growth before)
        self.active = None                                  # (gid, key, generator, results)
        self.tick = 0
        self.urgent = False
        self.world = world
        self.debris = Debris(world, surfs)
        from aquarium.core import events as E
        world.events.on(E.PRUNED, self.on_pruned)

    # ------------------------------------------------------------------ events
    def on_pruned(self, plant_id: str = "", pos=None, amount: float = 0.0, **_) -> None:
        plant = self.world.flora.plants.get(plant_id)
        if plant is None or plant_id not in self.rec:
            return
        self.cut[plant_id] = (plant.growth, min(1.3, plant.growth + amount))
        self.urgent = True
        self.debris.spawn(self.world, plant, pos, amount)

    # ------------------------------------------------------------------ save
    def save_state(self, world) -> dict:
        """Where each group was cut, so a pruned plant still looks pruned after a reload."""
        return {"cut": {gid: [round(a, 5), round(b, 5)] for gid, (a, b) in self.cut.items()}}

    def load_state(self, world, state: dict) -> None:
        for gid, pair in (state.get("cut") or {}).items():
            if gid in self.rec:
                after, before = float(pair[0]), float(pair[1])
                if 0.0 < after <= before <= 1.3 + 1e-6:
                    self.cut[gid] = (after, before)
        self.urgent = True

    # ------------------------------------------------------------------ keys
    def overlay(self, kind: str, n: float, height: float):
        """What regrows after a cut, ``n`` growth after it, as a cache-friendly key (or None)."""
        if n < self.OVERLAY_MIN:
            return None
        if kind == "rotala":
            ln = n * height / 0.93
            if ln < SHOOT_LEN[0]:
                return None
            j = nearest(SHOOT_LEN, ln)
            return ("shoot", j, round(ln / SHOOT_LEN[j] * Q) / Q)
        k, f = stage_index(kind, max(0.35, n))
        return ("leaf", k, f if n >= 0.35 else round(n / STAGES[kind][k] * Q) / Q)

    def target(self, gid: str):
        plant = self.world.flora.plants[gid]
        kind = self.rec[gid]["kind"]
        g = plant.growth
        cut = self.cut.get(gid)
        if cut is not None and g < cut[0] - 1e-3:     # shrunk below the cut by other means
            cut = self.cut.pop(gid)
            cut = None
        if cut is None:
            k, f = stage_index(kind, g)
            return ("n", k, f)
        k, f = stage_index(kind, cut[1])
        return ("c", k, f, round(cut[0], 3), self.overlay(kind, g - cut[0], plant.height))

    # ------------------------------------------------------------------ sprites
    def natural(self, gid: str, k: int, f: float, pos: int, base: Sprite):
        kind = self.rec[gid]["kind"]
        if STAGES[kind][k] == 1.0:
            surf, x, y = base.surf, base.x, base.y
        else:
            key = f"{gid}__s{k}__{pos}"
            (x, y), surf = self.xy[key], self.surfs[key]
        return stretch(surf, int(x), int(y), f)

    def make(self, gid: str, key: tuple, pos: int, i: int) -> Sprite:
        import dataclasses
        base = self.orig[i]
        rec = self.rec[gid]
        kind = rec["kind"]
        surf, x, y = self.natural(gid, key[1], key[2], pos, base)
        if key[0] == "n":
            return dataclasses.replace(base, surf=surf, x=x, y=y)
        c, ov = key[3], key[4]
        height = self.world.flora.plants[gid].height
        line = self.ground[gid] - height * c
        surf, x, y = crop_top(surf, x, y, line)
        parts = [(surf, x, y)]
        if ov is not None:
            if ov[0] == "shoot":
                it = rec["items"][pos]
                tip = stem_tip(it, min(1.3, self.cut_from(gid)), line)
                if tip is not None:
                    for n, v in enumerate(((pos + 1) % 4, (pos + 3 + pos // 2) % 4)):
                        sk = f"shoot__{ov[1]}__{v}"
                        fs = ov[2] * (0.92 if n else 1.0)
                        sh = scale_uniform(self.surfs[sk], fs)
                        ox, oy = self.xy[sk]          # trim offset: the base sits at (70, length + 40) of the canvas
                        parts.append((sh, int(tip[0] - (70 - ox) * fs), int(tip[1] - (SHOOT_LEN[ov[1]] + 40 - oy) * fs)))
            else:
                nsurf, nx, ny = self.natural(gid, ov[1], ov[2], pos, base)
                parts.insert(0, (nsurf, nx + (7 if kind == "vallisneria" else 0), ny))
        if len(parts) > 1:
            surf, x, y = compose(parts)
        return dataclasses.replace(base, surf=surf, x=x, y=y)

    def cut_from(self, gid: str) -> float:
        c = self.cut.get(gid)
        return c[1] if c else 1.0

    def job(self, gid: str, key: tuple):
        """Generator: one (slot, sprite, slices) per frame."""
        for pos, i in enumerate(self.idx[gid]):
            sprite = self.make(gid, key, pos, i)
            yield i, sprite, self.layer.slice_sprite(sprite)

    # ------------------------------------------------------------------ frame
    def update(self, world, dt: float) -> None:
        if self.active is not None:
            gid, key, gen, done = self.active
            if self.target(gid) != key:
                self.active = None
            else:
                try:
                    i, sprite, pieces = next(gen)
                    done[i] = (sprite, pieces)
                except StopIteration:
                    self.layer.replace(done)
                    self.shown[gid] = key
                    self.active = None
                return
        self.tick += 1
        if self.tick % 12 and not self.urgent:
            return
        self.urgent = False
        for gid in self.rec:
            key = self.target(gid)
            if key != self.shown[gid]:
                self.active = (gid, key, self.job(gid, key), {})
                return


def _unpack_xy(surf: pygame.Surface) -> dict[str, tuple[int, int]]:
    from .plants import _unpack
    return {k: (int(v[0]), int(v[1])) for k, v in _unpack(surf).items()}


class Debris:
    """Cut leaf pieces that drift for a few seconds after a prune (pre-painted, a few blits)."""

    def __init__(self, world, surfs: dict[str, pygame.Surface]) -> None:
        self.pieces = {kind: [pygame.transform.rotate(surfs[f"piece__{kind}__{v}"], a)
                              for v in range(4) for a in (0, 25, -25, 60)]
                       for kind in ("rotala", "vallisneria", "crypt")}
        self.items: list[list] = []
        self.rng = random.Random(world.seed + 5151)
        self.last = world.time

    def spawn(self, world, plant, pos, amount: float) -> None:
        if pos is None:
            return
        item = world.layout.get(plant.id)
        for _ in range(3 + min(6, int(amount * 12))):
            self.items.append([
                pos[0] + self.rng.uniform(-0.7, 0.7) * item.half_width, pos[1] + self.rng.uniform(-5, 5),
                self.rng.uniform(-7, 7), self.rng.uniform(-16, 8), world.time, self.rng.uniform(3.0, 5.0),
                self.rng.choice(self.pieces[plant.kind])])

    def draw(self, screen: pygame.Surface, world) -> None:
        if not self.items:
            self.last = world.time
            return
        t = world.time
        dt = min(0.1, max(0.0, t - self.last))
        self.last = t
        seq = []
        keep = []
        for it in self.items:
            age = t - it[4]
            if age >= it[5]:
                continue
            it[2] *= 1.0 - 0.8 * dt
            it[3] += (3.5 - it[3]) * 0.6 * dt          # drift up or down, then sink slowly
            it[0] += it[2] * dt
            it[1] += it[3] * dt
            keep.append(it)
            surf = it[6]
            fade = min(1.0, (it[5] - age) / 1.0)
            if fade < 1.0:
                surf = surf.copy()
                surf.set_alpha(int(255 * fade))
            seq.append((surf, (int(it[0] - surf.get_width() / 2), int(it[1] - surf.get_height() / 2))))
        self.items = keep
        screen.blits(seq, False)
