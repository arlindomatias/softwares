"""Aquatic and emersed plants. Owner: plants agent.

Planting layout only; painters live in ``plants_species`` and the canvas and
animation code in ``plants_draw``. Everything is pre-rendered in :func:`build`.
"""
from __future__ import annotations

import json
import math
import random

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z
from aquarium.core.cache import cached_surfaces
from aquarium.core.layout import Layout
from aquarium.core.terrain import Terrain
from aquarium.core.protocols import Module

from . import plants_background as BG
from . import plants_growth as G
from . import plants_species as P
from .plants_draw import SS as SS_
from .plants_draw import Canvas, Sprite, SwayLayer, jitter, mix, shade
from .plants_draw import leaf as _leaf

WATER = (30, 78, 72)  # haze colour that distant underwater plants fade into
SURF = C.WATER_TOP
UP = P.UP


class _Builder:
    """Shared state while planting."""

    def __init__(self, world) -> None:
        # Always the ORIGINAL layout: sprites are position independent and moved at draw time.
        self.terrain = Terrain(Layout())
        self.group = ""
        self.rng = random.Random(world.seed + 4242)
        self.nrng = np.random.default_rng(world.seed + 4243)
        self.far: list[Sprite] = []
        self.mid: list[Sprite] = []
        self.back: list[Sprite] = []
        self.front: list[Sprite] = []
        self.wet_points: list[tuple[float, float]] = []
        self.growth: dict[str, dict] = {}  # planting record of the placeable groups (growth stages)

    def add(self, layer: list[Sprite], cv: Canvas, *, grain: float = 0.12,
            haze: tuple | None = None, dark: float = 1.0, blur: int = 0, **motion) -> Sprite:
        surf, x, y = cv.bake(self.nrng, grain=grain, haze=haze, dark=dark, blur=blur)
        motion.setdefault("phase", self.rng.uniform(0, 6.283))
        sprite = Sprite(surf, x, y, group=self.group, **motion)
        layer.append(sprite)
        return sprite


# ------------------------------------------------------------------ underwater
def _stem_group(b: _Builder, x: float, height: float, kind: str, count: int, haze: float,
                spread: float = 16.0, group: str = "") -> None:
    """Each stem is its own sprite: independent sway, individual height, lean and leaf rhythm."""
    rng = b.rng
    b.group = group
    floor = b.terrain.substrate_y(x) + 6
    paint = P.rotala if kind == "rotala" else P.limnophila
    for i in range(count):
        dx = (i - (count - 1) / 2) * spread * rng.uniform(0.8, 1.25) + rng.uniform(-6, 6)
        h = height * rng.uniform(0.62, 1.0)
        lean = rng.uniform(-0.1, 0.08) + dx * 0.002
        if i % 3 == 1:  # a couple of stems lean clearly (5 to 10 degrees)
            lean = rng.choice((-1, 1)) * rng.uniform(0.09, 0.17)
        sx = x + dx
        cv = Canvas(sx - 70, floor - h - 40, 140, h + 52, (90, 130, 60))
        y0 = floor + rng.uniform(-4, 4)
        hz = haze + rng.uniform(0.0, 0.08)
        if group:
            rec = b.growth.setdefault(group, {"kind": kind, "items": []})
            rec["items"].append({"idx": i, "x": sx, "floor": floor, "y": y0, "h": h, "lean": lean, "haze": hz,
                                 "curve": -lean * 1.6 + G.peek(rng, (-0.15, 0.15))[0]})
        paint(cv, rng, sx, y0, h, lean, (WATER, hz))
        b.add(b.back, cv, base_y=floor, span=h, amp=rng.uniform(4.5, 8), speed=rng.uniform(0.5, 0.85),
              wave=1.8, current=8.0, power=1.7, slice_h=26)


def _val_clump(b: _Builder, x: float, count: int, haze: float, lie: tuple[float, float],
               group: str = "") -> None:
    """Vallisneria: every ribbon is a separate sprite with its own phase, speed and amplitude."""
    rng = b.rng
    b.group = group
    floor = b.terrain.substrate_y(x) + 6
    for i in range(count):
        side = (i + rng.uniform(0.1, 0.9)) / count - 0.5
        col = mix(jitter((92, 138, 50), rng, 0.16), WATER, haze + rng.uniform(-0.04, 0.16))
        young = i % 3 != 1  # most leaves end in mid water, a few reach the surface
        ln = 0.0 if young else rng.uniform(*lie)
        bx = x + side * 20 + rng.uniform(-6, 6)
        left = 170 + ln
        cv = Canvas(bx - left, SURF - 4, left + 90, floor - SURF + 16, (70, 120, 50))
        y0 = floor + rng.uniform(-3, 3)
        width = rng.uniform(5.0, 8.5)
        fan = side * 90 + rng.uniform(-14, 14)
        if group:
            top_u, frac, bend, freq, wig, turn = G.peek(
                rng, (5, 26), (0.3, 0.93) if ln <= 0 else (1, 1), (-24, 20), (1.6, 4.6), (0, 6.28), (40.0, 95.0))
            rec = b.growth.setdefault(group, {"kind": "vallisneria", "items": []})
            rec["items"].append({"idx": i, "bx": bx, "floor": floor, "y": y0, "surf": SURF + (i % 3) * 4,
                                 "w": width, "col": list(col), "lie": ln, "fan": fan, "top_u": top_u,
                                 "frac": frac if ln <= 0 else 1.0, "bend": bend, "freq": freq, "wig": wig,
                                 "turn": turn})
        P.vallisneria(cv, rng, bx, y0, SURF + (i % 3) * 4, width, col, ln, fan)
        b.add(b.back, cv, base_y=floor, span=floor - SURF, amp=rng.uniform(5, 11),
              speed=rng.uniform(0.5, 0.95), wave=rng.uniform(2.0, 3.2), current=12.0, power=1.5, slice_h=30)


def _rosette(b: _Builder, layer: list[Sprite], paint, x: float, y: float, size: float,
             amp: float, *args, pad: float = 1.25) -> None:
    reach = size * pad
    cv = Canvas(x - reach, y - reach, reach * 2, reach + 24, (70, 100, 50))
    paint(cv, b.rng, x, y, size, *args)
    b.add(layer, cv, base_y=y, span=size, amp=amp, speed=b.rng.uniform(0.6, 1.0),
          wave=1.4, current=amp * 1.2, slice_h=13)


def _driftwood_point(terrain, seg: int, t: float) -> tuple[float, float]:
    """Point on the upper side of a driftwood segment."""
    (ax, ay), (bx, by), r = terrain.driftwood[seg]
    d = math.hypot(bx - ax, by - ay)
    nx, ny = (by - ay) / d, -(bx - ax) / d
    return ax + (bx - ax) * t + nx * r * 0.75, ay + (by - ay) * t + ny * r * 0.75


def _land_edge_x(terrain, y: float) -> float:
    """Right edge of the land mass at height y (the submerged slope)."""
    pts = [p for p in terrain.land_polygon if p[0] >= 384 and p[1] < 700]
    pts.sort(key=lambda p: p[1])
    return float(np.interp(y, [p[1] for p in pts], [p[0] for p in pts]))


def _plant_underwater(b: _Builder) -> None:
    rng, terrain = b.rng, b.terrain

    # Vallisneria stands behind the swimming space; the centre stays open for the root tangle.
    _val_clump(b, 728, 5, 0.34, (60, 160), "val_a")
    _val_clump(b, 884, 4, 0.36, (90, 230), "val_b")
    # Near row of stems: the bright, coloured group on the right.
    for x, h, kind, n, gid in ((1076, 150, "rotala", 3, "rotala_a"), (1164, 335, "rotala", 4, "rotala_b"),
                               (1268, 215, "rotala", 2, "rotala_c")):
        _stem_group(b, x, h, kind, n, 0.05, spread=13, group=gid)
    b.group = ""

    # Moss and Java fern on the driftwood.
    cv = Canvas(520, 182, 340, 360, (60, 100, 48))
    for seg, count in ((0, 12), (1, 30), (2, 13)):
        for i in range(count):
            x, y = _driftwood_point(terrain, seg, (i + rng.random() * 0.7) / count)
            if y < SURF + 12 or rng.random() < 0.2:
                continue
            col = mix((76, 122, 52), WATER, rng.uniform(0.05, 0.3))
            P.moss(cv, rng, x + rng.uniform(-3, 3), y + rng.uniform(-1, 4), rng.uniform(10, 21),
                   rng.uniform(7, 12), col, fuzz=4.8)
    b.add(b.back, cv)
    for seg, t, size in ((0, 0.72, 52), (1, 0.12, 70), (1, 0.56, 68), (2, 0.7, 46)):
        x, y = _driftwood_point(terrain, seg, t)
        _rosette(b, b.back, P.java_fern, x, y + 2, size, 2.4, (WATER, 0.1))

    # Moss, anubias and crypts colonising the submerged rock slope.
    cv = Canvas(410, SURF + 4, 320, 690 - SURF, (60, 96, 46))
    y = 196.0
    while y < 640:
        x = _land_edge_x(terrain, y) - rng.uniform(3, 9)
        depth = (y - SURF) / 480
        col = mix((82, 116, 52), WATER, 0.18 + 0.28 * depth + rng.uniform(-0.1, 0.1))
        P.moss(cv, rng, x, y, rng.uniform(10, 20), rng.uniform(9, 16), col, density=0.95, fuzz=4.0)
        # Second cushion hugs the first one: no detached specks drifting out over the wreck.
        if rng.random() < 0.45:
            P.moss(cv, rng, x - rng.uniform(5, 12), y + rng.uniform(-6, 10), rng.uniform(9, 16),
                   rng.uniform(7, 12), shade(col, 0.88), density=0.9)
        y += rng.uniform(9, 24)
    b.add(b.back, cv)
    for y, size in ((318, 30), (452, 36), (574, 30)):
        _rosette(b, b.back, P.anubias, _land_edge_x(terrain, y) + 2, y, size, 0.8)
    _rosette(b, b.back, P.java_fern, _land_edge_x(terrain, 612) + 6, 614, 70, 2.0, (WATER, 0.22))

    # Crypts on the sand.
    # Kept small and away from the open patches, so shrimp and corydoras read against sand.
    for x, size, haze, gid in ((662, 48, 0.2, "crypt_a"), (852, 54, 0.14, "crypt_b"),
                               (1190, 58, 0.08, "crypt_c"), (1240, 44, 0.12, "crypt_d")):
        b.group = gid
        cy = terrain.substrate_y(x) + 7
        b.growth[gid] = {"kind": "crypt", "items": [dict(G.peek_crypt(b.rng), idx=0, x=x, y=cy, size=size,
                                                           haze=haze)]}
        _rosette(b, b.back, P.crypt, x, cy, size, 1.8, (WATER, haze))
    b.group = ""

    # Anubias and moss on the stones (they follow the stones) and on the wood (fixed, in front of the fish).
    for gid, spots, mosses in (
            ("stone_big", [(906, terrain.floor_y(906) + 8, 33), (966, terrain.floor_y(966) + 6, 26)],
             ((894, 16, 14), (940, 2, 20), (996, 30, 12))),
            ("stone_small", [(1140, terrain.floor_y(1140) + 6, 25)], ((1116, 6, 13), (1156, 12, 11)))):
        b.group = gid
        for x, y, size in spots:
            _rosette(b, b.front, P.anubias, x, y, size, 0.9, pad=1.6)
        x0 = min(m[0] for m in mosses) - 40
        cv = Canvas(x0, 580, max(m[0] for m in mosses) + 40 - x0, 100, (60, 100, 46))
        for x, dy, rx in mosses:
            P.moss(cv, rng, x, terrain.floor_y(x) + dy, rx, rx * 0.5, (86, 126, 52))
        b.add(b.front, cv)
    b.group = ""
    for x, y, size in ((*_driftwood_point(terrain, 0, 0.86), 30), (*_driftwood_point(terrain, 1, 0.34), 28)):
        _rosette(b, b.front, P.anubias, x, y, size, 0.9, pad=1.6)


def _plant_carpet(b: _Builder) -> None:
    """Hairgrass and Monte Carlo along the front of the sand, with sandy gaps."""
    rng, terrain = b.rng, b.terrain
    gaps = ((702, 800), (918, 952), (1002, 1082))  # open sand for the bottom dwellers
    for x0 in range(660, 1280, 124):
        for row, lift in enumerate((2.0, 13.0)):
            floor = terrain.substrate_y(x0 + 62) + lift
            cv = Canvas(x0 - 20, floor - 34, 164, 44, (90, 140, 56))
            x = x0 + rng.uniform(0, 8)
            while x < x0 + 124:
                if not any(a < x < c for a, c in gaps) and rng.random() > 0.1 + 0.12 * row and x > 668:
                    y = terrain.substrate_y(x) + lift + rng.uniform(-2, 3)
                    dim = 0.82 + 0.2 * row
                    if math.sin(x * 0.031) + rng.uniform(-0.5, 0.5) > 0.25:
                        P.carpet_tuft(cv, rng, x, y, rng.uniform(13, 24), dim)
                    else:
                        P.monte_carlo(cv, rng, x, y, rng.uniform(10, 17), rng.uniform(8, 14), dim)
                x += rng.uniform(8, 15)
            b.add(b.front, cv, base_y=floor, span=22, amp=1.1, speed=rng.uniform(0.9, 1.3),
                  current=0.8, power=1.0, slice_h=9)


def _plant_floating(b: _Builder) -> None:
    """Frogbit and Salvinia mats on the surface; the dangling roots hang from the same mats."""
    rng = b.rng
    # (x, leaf radius, root length, kind): Salvinia mats fill the gaps between the frogbit pads.
    for x, radius, root_len, kind in ((868, 26, 46, "frog"), (922, 17, 30, "salv"), (990, 36, 60, "frog"),
                                      (1050, 20, 34, "salv"), (1104, 22, 38, "frog"), (1152, 16, 30, "frog"),
                                      (1192, 15, 24, "salv")):
        cv = Canvas(x - radius - 14, SURF, radius * 2 + 28, root_len + 8, (150, 140, 110))
        P.roots(cv, rng, x, SURF + 2, radius * 0.9, root_len)
        phase = rng.uniform(0, 6.283)
        b.add(b.front, cv, base_y=SURF, span=root_len, amp=3.5, speed=0.9, current=6.0, power=1.2,
              slice_h=10, phase=phase)
        cv = Canvas(x - radius - 14, SURF - 12, radius * 2 + 28, 24, (90, 130, 56))
        if kind == "frog":
            P.frogbit_leaves(cv, rng, x, SURF + 1, radius)
        else:
            P.salvinia_leaves(cv, rng, x, SURF, radius)
        # The pads drift as one piece: a single slice with a very slow sway.
        b.add(b.front, cv, base_y=SURF + 60, span=60, amp=2.0, speed=rng.uniform(0.2, 0.32), wave=0.0,
              power=1.0, slice_h=40, phase=phase)


def _plant_foreground(b: _Builder) -> None:
    """Sparse leaves in front of the fish on the left (rock slope and left sand): fish pass behind."""
    rng, terrain = b.rng, b.terrain
    # Broad leaves leaning out of the rock slope.
    for y, ang, size in ((470, -0.35, 62), (366, -0.7, 54)):
        x = _land_edge_x(terrain, y) + 2
        cv = Canvas(x - 20, y - size - 20, size + 70, size + 50, (70, 110, 50))
        for k in range(3):
            col = mix(jitter((70, 124, 52), rng, 0.12), WATER, 0.1)
            _leaf(cv, x + k * 2, y, ang - 0.55 + k * 0.5, size * rng.uniform(0.8, 1.05), size * 0.34, col,
                   profile=P.ovate, droop=0.35, wave=0.1, alpha=235, midrib=mix(col, (190, 210, 130), 0.4),
                   veins=5, vein_col=shade(col, 0.8), n=16)
        b.add(b.front, cv, base_y=y, span=size, amp=2.6, speed=rng.uniform(0.5, 0.8), wave=1.2,
              current=5.0, power=1.3, slice_h=10)
    # A few tall ribbons in the left front corner of the sand.
    for bx, h in ((668, 300), (690, 220)):
        floor = terrain.substrate_y(bx) + 8
        col = mix(jitter((96, 142, 54), rng, 0.1), WATER, 0.1)
        cv = Canvas(bx - 60, floor - h - 10, 130, h + 24, (70, 120, 50))
        P.vallisneria(cv, rng, bx, floor, floor - h, 6.5, col, 0.0, rng.uniform(-8, 8))
        b.add(b.front, cv, base_y=floor, span=h, amp=rng.uniform(5, 8), speed=rng.uniform(0.55, 0.9),
              wave=2.4, current=10.0, power=1.5, slice_h=30)


# --------------------------------------------------------------------- emersed
def _clear_burrows(b: _Builder, cv: Canvas) -> None:
    """Keep ~25 px around each land burrow mouth free of cover (the crab and the frog sit there).

    The planting is also arranged around the holes; this feathered erase only trims what still
    reaches them (leaves may arch over the top edge, so the clear zone starts just above it).
    """
    pa = pygame.surfarray.pixels_alpha(cv.surf)
    xs = (np.arange(cv.surf.get_width(), dtype=np.float32) / SS_ + cv.x0)[:, None]
    ys = (np.arange(cv.surf.get_height(), dtype=np.float32) / SS_ + cv.y0)[None, :]
    keep = np.ones(pa.shape, dtype=np.float32)
    for cave in b.terrain.caves:
        if getattr(cave, "habitat", "water") != "land":
            continue
        mx, my, mr = cave.mouths[0]
        cy = my + 7
        d = np.hypot((xs - mx) / (mr + 27.0), (ys - cy) / (mr + 24.0))
        # fully clear inside 0.72, back to full cover at 1.0
        keep = np.minimum(keep, np.clip((d - 0.72) / 0.28, 0.0, 1.0))
    if keep.min() < 1.0:
        pa[:] = (pa * keep).astype(np.uint8)
    del pa


def _plant_emersed(b: _Builder) -> None:
    rng, terrain = b.rng, b.terrain
    cv = Canvas(0, 0, 560, 214, (72, 108, 52))
    wet = b.wet_points

    # Cushion moss: along the ridge and in pockets of the rock face.
    x = 6.0
    while x < 440:
        if not 372 < x < 430:  # leave the waterfall free
            P.moss(cv, rng, x, terrain.top_y(x) + rng.uniform(3, 12), rng.uniform(10, 21),
                   rng.uniform(5, 10), mix((84, 118, 48), (122, 140, 56), rng.random()))
        x += rng.uniform(13, 30)
    for mx, my, rx, ry in ((34, 120, 30, 16), (132, 152, 40, 18), (212, 112, 24, 12), (262, 170, 34, 12),
                           (346, 158, 30, 16), (60, 176, 46, 10), (180, 178, 40, 8), (432, 176, 20, 9),
                           (352, 118, 18, 9), (96, 96, 20, 10)):
        P.moss(cv, rng, mx, my, rx, ry, mix((68, 104, 44), (108, 132, 52), rng.random()), density=0.85)

    # Shingle vines climbing the face.
    for path in ([(14, 172), (30, 144), (22, 118), (44, 96), (40, 70)],
                 [(196, 176), (214, 148), (206, 122), (232, 100), (228, 82), (244, 70)],
                 [(330, 176), (340, 150), (362, 136), (360, 114)],
                 [(96, 178), (112, 156), (104, 134), (124, 112)]):
        wet += P.marcgravia(cv, rng, path)

    # Back row of ferns on the ridge.
    fern = (70, 112, 52)
    for fx, angles, length in ((22, (-2.0, -1.2, -0.5), 58), (112, (-2.6, -2.0, -0.9, -0.3), 66),
                               (232, (-2.5, -1.7, -0.8), 56), (326, (-2.3, -1.4, -0.5), 46)):
        y = terrain.top_y(fx) + 12
        for a in angles:
            P.fern_frond(cv, rng, fx, y, a + rng.uniform(-0.15, 0.15), length * rng.uniform(0.8, 1.15),
                         shade(fern, 0.82), droop=rng.uniform(0.9, 1.4), pinna=11)

    # Maidenhair clouds.
    wet += P.maidenhair(cv, rng, 180, 66, 50, (128, 166, 80), stems=13)
    wet += P.maidenhair(cv, rng, 292, 108, 44, (118, 158, 76), stems=11)
    wet += P.maidenhair(cv, rng, 16, 100, 46, (108, 148, 72), stems=10)

    # Boston fern fountains on the face.
    for fx, fy, angles, length in ((136, 108, (-3.0, -2.45, -1.9, -1.25, -0.6), 72),
                                   (372, 138, (-2.1, -1.6, -1.1, -0.5), 56)):
        for a in angles:
            wet += P.fern_frond(cv, rng, fx, fy, a + rng.uniform(-0.15, 0.15),
                                length * rng.uniform(0.75, 1.1), mix((82, 128, 50), (116, 150, 58), rng.random()),
                                droop=rng.uniform(1.2, 1.9))

    # Bromeliads: two pink-red, two green.
    wet += P.bromeliad(cv, rng, 74, 90, 46, (118, 110, 58), (198, 58, 84))
    wet += P.bromeliad(cv, rng, 250, 136, 40, (100, 132, 58), (164, 170, 76))
    wet += P.bromeliad(cv, rng, 308, 100, 30, (150, 86, 62), (206, 78, 98))
    wet += P.bromeliad(cv, rng, 36, 158, 30, (78, 122, 62), (140, 160, 80))

    # Foreground: nerve plants and pilea low on the face.
    wet += P.fittonia(cv, rng, 108, 162, 34, (224, 222, 206))
    wet += P.fittonia(cv, rng, 204, 160, 30, (212, 118, 138))
    wet += P.fittonia(cv, rng, 318, 170, 24, (220, 134, 150))
    wet += P.fittonia(cv, rng, 210, 84, 20, (218, 216, 196))
    wet += P.pilea(cv, rng, 158, 178, 28)
    wet += P.pilea(cv, rng, 290, 164, 26)
    wet += P.pilea(cv, rng, 58, 184, 22)

    # Pothos crown spilling from the ledge below the waterfall side.
    for x0, y0, a in ((268, 122, 2.6), (282, 128, 1.9), (296, 126, 1.2), (306, 136, 0.6),
                      (262, 130, 3.3), (280, 140, 2.2), (298, 148, 1.4), (442, 150, 0.2),
                      (436, 160, 2.1), (448, 168, 1.1)):
        P.heart_leaf(cv, rng, x0, y0, a, rng.uniform(17, 24), jitter((92, 134, 54), rng, 0.12))
    _clear_burrows(b, cv)
    b.add(b.front, cv, grain=0.16)

    cv = Canvas(0, 140, 440, 90, (80, 118, 50))
    for x in (18, 52, 122, 171, 236, 281, 344):
        x += rng.uniform(-8, 8)
        if rng.random() < 0.6:
            for a in (rng.uniform(0.5, 1.2), rng.uniform(1.9, 2.7)):
                wet += P.fern_frond(cv, rng, x, 172, a - 0.5 if a < 1.57 else a + 0.5, rng.uniform(24, 40),
                                    (80, 116, 50), droop=1.6, pinna=8)
        else:
            path = [(x, 168)]
            for i in range(1, 4):
                path.append((x + rng.uniform(-9, 9), 168 + i * rng.uniform(9, 14)))
            P.marcgravia(cv, rng, path)
        P.moss(cv, rng, x + rng.uniform(-6, 14), 180, rng.uniform(14, 28), rng.uniform(5, 8),
               (82, 112, 46), density=0.7)
    _clear_burrows(b, cv)
    b.add(b.front, cv)

    # A few separate fronds that move very slightly in the draught.
    for fx, fy, a, length in ((140, 110, -2.1, 66), (224, 108, -1.0, 54), (82, 160, -2.6, 46),
                              (240, 100, -1.1, 52), (356, 142, -2.0, 46)):
        cv = Canvas(fx - 80, fy - 74, 160, 120, (90, 134, 56))
        wet += P.fern_frond(cv, rng, fx, fy, a, length, (104, 146, 60), droop=1.5, pinna=12)
        _clear_burrows(b, cv)
        b.add(b.front, cv, base_y=fy, span=50, amp=1.2, speed=rng.uniform(0.35, 0.6), wave=1.0,
              power=1.0, slice_h=8)


def _vine(b: _Builder, cv: Canvas, path: list[tuple[float, float]], spacing: float,
          size: tuple[float, float]) -> None:
    """Pothos stem following a smooth path, leaves alternating; bluer under water."""
    rng = b.rng
    pts: list[tuple[float, float]] = []
    ext = [path[0], *path, path[-1]]
    for p0, p1, p2, p3 in zip(ext, ext[1:], ext[2:], ext[3:]):
        for i in range(8):
            t = i / 8
            pts.append(tuple(0.5 * (2 * p1[k] + (p2[k] - p0[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t * t
                                    + (3 * p1[k] - p0[k] - 3 * p2[k] + p3[k]) * t ** 3) for k in (0, 1)))
    pts.append(path[-1])
    cv.stroke(pts, (98, 112, 54, 255), 2.8, 1.2)
    travelled, side = spacing, 1
    for i, ((x0, y0), (x1, y1)) in enumerate(zip(pts, pts[1:])):
        travelled += math.hypot(x1 - x0, y1 - y0)
        if travelled < spacing:
            continue
        travelled = 0.0
        side = -side
        a = math.atan2(y1 - y0, x1 - x0) + side * rng.uniform(0.7, 1.4)
        col = jitter((96, 138, 56), rng, 0.14)
        if y1 > SURF + 6:
            col = mix(col, WATER, 0.18 + 0.25 * min(1.0, (y1 - SURF) / 180))
        scale = 1.0 - 0.4 * i / len(pts)
        tip = P.heart_leaf(cv, rng, x1, y1, a, rng.uniform(*size) * scale, col, marbled=y1 < SURF)
        if y1 < SURF - 8:
            b.wet_points.append(((x1 + tip[0]) / 2, (y1 + tip[1]) / 2))


def _plant_vines(b: _Builder) -> None:
    """Pothos trailing over the ledge into the pool, and short emersed vines."""
    rng = b.rng
    cv = Canvas(0, 0, 640, 200, (84, 122, 52))
    _vine(b, cv, [(292, 128), (300, 160), (326, 180), (356, 188)], 17, (15, 21))
    _vine(b, cv, [(108, 100), (84, 132), (90, 160), (76, 186)], 18, (13, 19))
    _clear_burrows(b, cv)
    b.add(b.front, cv)

    # Hanging vines: a static crown above water and a swaying part below.
    for upper, lower, size in (
            ([(338, 104), (366, 96), (384, 106)], None, (12, 17)),
            ([(436, 140), (462, 150), (478, 182)], [(478, 182), (496, 232), (506, 290), (500, 342), (512, 386)], (15, 23)),
            ([(428, 128), (452, 138), (458, 182)], [(458, 182), (470, 214), (490, 244), (522, 268)], (13, 19)),
    ):
        cv = Canvas(300, 40, 260, 164, (84, 122, 52))
        _vine(b, cv, upper, 16, size)
        _clear_burrows(b, cv)
        b.add(b.front, cv)
        if lower:
            cv = Canvas(410, 178, 180, 240, (66, 110, 60))
            _vine(b, cv, lower, 27, size)
            b.add(b.front, cv, base_y=SURF, span=lower[-1][1] - SURF, amp=rng.uniform(2.5, 4.0), speed=0.7,
                  wave=2.0, current=5.0, power=1.2, slice_h=8)


# -------------------------------------------------------------------- droplets
class _Droplets:
    """Glints on emersed leaves while the land is freshly misted."""

    z = Z.PLANTS_FRONT
    extra = None

    def __init__(self, points: list[tuple[float, float]], rng: random.Random) -> None:
        big = pygame.Surface((24, 24), pygame.SRCALPHA)
        big.fill((214, 232, 232, 0))
        pygame.draw.circle(big, (150, 180, 185, 110), (12, 13), 8)
        pygame.draw.circle(big, (245, 250, 250, 255), (10, 9), 4)
        drop = pygame.transform.smoothscale(big, (6, 6)).convert_alpha()
        self.levels: list[pygame.Surface] = []
        for i in range(8):
            s = drop.copy()
            s.fill((255, 255, 255, int(255 * (i + 1) / 8)), special_flags=pygame.BLEND_RGBA_MULT)
            self.levels.append(s)
        self.drops = [(int(x) - 3, int(y) - 3, rng.uniform(0, 6.283), rng.uniform(0.6, 1.8), rng.random())
                      for x, y in points]

    def draw(self, screen: pygame.Surface, world) -> None:
        if self.extra is not None:
            self.extra.draw(screen, world)
        amount = (world.wetness - 0.5) * 2.0
        if amount <= 0.02:
            return
        t = world.time
        seq = []
        for x, y, phase, speed, rank in self.drops:
            if rank > amount:
                continue
            glint = 0.35 + 0.65 * max(0.0, math.sin(t * speed + phase)) ** 4
            seq.append((self.levels[min(7, int(glint * min(1.0, amount * 1.5) * 8))], (x, y)))
        screen.fblits(seq)


_LAYERS = (("far", Z.BACK_FAR), ("mid", Z.BACK_MID), ("back", Z.PLANTS_BACK), ("front", Z.PLANTS_FRONT))
_FIELDS = ("x", "y", "base_y", "span", "amp", "speed", "phase", "wave", "current", "power", "slice_h", "group")


def _paint_all(world) -> dict[str, pygame.Surface]:
    """Paint every plant sprite. Placement metadata travels in the surface ``meta``."""
    b = _Builder(world)
    BG.plant_far(b)
    BG.plant_mid(b)
    _plant_underwater(b)
    _plant_carpet(b)
    _plant_floating(b)
    _plant_foreground(b)
    _plant_emersed(b)
    _plant_vines(b)
    visible = [p for p in b.wet_points if 2 < p[0] < 560 and 2 < p[1] < SURF - 4]
    lay = Layout()
    meta: dict = {"wet": b.rng.sample(visible, min(80, len(visible))), "growth": b.growth,
                  "ground": {gid: b.terrain.substrate_y(lay.get(gid).default_x) for gid in b.growth}}
    out: dict[str, pygame.Surface] = {}
    for name, _z in _LAYERS:
        rows = []
        for i, sp in enumerate(getattr(b, name)):
            out[f"{name}_{i}"] = sp.surf
            rows.append([getattr(sp, f) for f in _FIELDS])
        meta[name] = rows
    out["meta"] = _pack(meta)
    return out


def _pack(meta: dict) -> pygame.Surface:
    """JSON bytes stored losslessly in the pixels of an opaque RGB surface."""
    data = json.dumps(meta).encode()
    width = 512
    rows = -(-len(data) // (width * 3)) + 1
    buf = np.zeros(width * 3 * rows, dtype=np.uint8)
    head = len(data).to_bytes(4, "little")
    buf[:4] = np.frombuffer(head, dtype=np.uint8)
    buf[4:4 + len(data)] = np.frombuffer(data, dtype=np.uint8)
    surf = pygame.Surface((width, rows))
    pygame.surfarray.pixels3d(surf)[:] = buf.reshape(rows, width, 3).transpose(1, 0, 2)
    return surf


def _unpack(surf: pygame.Surface) -> dict:
    buf = pygame.surfarray.array3d(surf).transpose(1, 0, 2).reshape(-1)
    n = int.from_bytes(bytes(buf[:4]), "little")
    return json.loads(bytes(buf[4:4 + n]).decode())


def build(world) -> Module:
    surfs = cached_surfaces("plants", world.seed, lambda: _paint_all(world))
    meta = _unpack(surfs["meta"])
    layers: list = []
    for name, z in _LAYERS:
        sprites = [Sprite(surfs[f"{name}_{i}"], *row) for i, row in enumerate(meta[name])]
        layer = SwayLayer(z, sprites)
        layer.bind(world)
        layers.append(layer)
    droplets = _Droplets([tuple(p) for p in meta["wet"]], random.Random(world.seed + 4244))
    growth = G.Growth(world, layers[2], meta, cached_surfaces(
        "plantsg", world.seed, lambda: G.paint_all(world.seed, meta["growth"])))
    droplets.extra = growth.debris          # cut pieces drift in the same (top) plant layer
    layers.append(droplets)
    return Module(systems=[growth], layers=layers)
