"""Geometry of the underwater background aquascape (layers BACK_FAR / BACK_MID).

Owner: hardscape agent. **Shared with the plants agent (read only)**: import it
to attach epiphytes (Bucephalandra, Anubias, moss) and to plant around the
stones. Pure data built from literal control points: deterministic, no
randomness, no pygame. ``hardscape`` paints exactly these points.

Coordinates are screen pixels. ``layer`` is ``"far"`` (z = BACK_FAR) or
``"mid"`` (z = BACK_MID). Nothing here collides.

Public names
------------
``BACK_ROOTS``     list[Root]: ``name, layer, points, radii``; ``points`` run
                   from the base to the tip, one every ~6 px, ``radii`` (px)
                   has the same length. Also ``root.at(t)`` (t = 0 base, 1 tip)
                   returning ``(x, y, radius)``.
``BACK_BOULDERS``  list[Boulder]: ``name, layer, polygon`` plus ``bbox``.
``BACK_PEBBLES``   list[Pebble]: ``layer, x, y, rx, ry`` (river pebbles).
``BACK_MOSS``      list[MossPatch]: ``layer, x, y, length, root`` - where moss
                   already hangs (``length`` = strand length in px).
``EPIPHYTE_SPOTS`` list[Spot]: ``layer, x, y, host`` - free spots on the upper
                   side of wood and boulders, meant for the plants agent.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

Point = tuple[float, float]


@dataclass(frozen=True)
class Root:
    name: str
    layer: str
    points: tuple[Point, ...]
    radii: tuple[float, ...]

    def at(self, t: float) -> tuple[float, float, float]:
        """(x, y, radius) at fraction ``t`` of the length (0 base, 1 tip)."""
        i = min(max(t, 0.0), 1.0) * (len(self.points) - 1)
        k = min(int(i), len(self.points) - 2)
        f = i - k
        (x0, y0), (x1, y1) = self.points[k], self.points[k + 1]
        r = self.radii[k] + (self.radii[k + 1] - self.radii[k]) * f
        return x0 + (x1 - x0) * f, y0 + (y1 - y0) * f, r


@dataclass(frozen=True)
class Boulder:
    name: str
    layer: str
    polygon: tuple[Point, ...]

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        xs = [p[0] for p in self.polygon]
        ys = [p[1] for p in self.polygon]
        return min(xs), min(ys), max(xs), max(ys)


@dataclass(frozen=True)
class Pebble:
    layer: str
    x: float
    y: float
    rx: float
    ry: float


@dataclass(frozen=True)
class MossPatch:
    layer: str
    x: float
    y: float
    length: float
    root: str


@dataclass(frozen=True)
class Spot:
    layer: str
    x: float
    y: float
    host: str


# ------------------------------------------------------------------- curve tools
def spline(control: list[Point], radii: tuple[float, float], step: float = 6.0,
           gnarl: float = 0.0, phase: float = 0.0, belly: float = 1.0
           ) -> tuple[tuple[Point, ...], tuple[float, ...]]:
    """Catmull-Rom curve through ``control`` resampled every ~``step`` px.

    The radius tapers from ``radii[0]`` to ``radii[1]`` (``belly`` < 1 keeps it
    thick for longer, > 1 thins early). ``gnarl`` adds a deterministic wobble.
    """
    pts = [control[0], *control, control[-1]]
    dense: list[Point] = []
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        n = max(2, int(math.dist(p1, p2) / step))
        for k in range(n):
            t = k / n
            dense.append(tuple(
                0.5 * (2 * p1[a] + (p2[a] - p0[a]) * t
                       + (2 * p0[a] - 5 * p1[a] + 4 * p2[a] - p3[a]) * t * t
                       + (3 * p1[a] - p0[a] - 3 * p2[a] + p3[a]) * t * t * t)
                for a in (0, 1)))
    dense.append(control[-1])
    n = len(dense)
    out: list[Point] = []
    rad: list[float] = []
    for i, (x, y) in enumerate(dense):
        u = i / (n - 1)
        ax, ay = dense[max(0, i - 1)]
        bx, by = dense[min(n - 1, i + 1)]
        d = math.hypot(bx - ax, by - ay) or 1.0
        s = i * step
        wob = gnarl * (0.65 * math.sin(s / 17.0 + phase) + 0.35 * math.sin(s / 7.3 + phase * 2.7))
        wob *= min(1.0, u * 5.0)  # the base stays put
        out.append((round(x - (by - ay) / d * wob, 1), round(y + (bx - ax) / d * wob, 1)))
        r = radii[0] + (radii[1] - radii[0]) * u ** belly
        r *= 1.0 + 0.16 * math.sin(s / 23.0 + phase * 1.7) + 0.08 * math.sin(s / 9.0 + phase)
        rad.append(round(max(0.8, r), 2))
    return tuple(out), tuple(rad)


def _root(name: str, layer: str, control: list[Point], r0: float, r1: float,
          gnarl: float, phase: float, belly: float = 0.8) -> Root:
    points, radii = spline(control, (r0, r1), gnarl=gnarl, phase=phase, belly=belly)
    return Root(name, layer, points, radii)


def _boulder(name: str, layer: str, cx: float, cy: float, rx: float, ry: float,
             phase: float) -> Boulder:
    pts = []
    for k in range(20):
        a = k / 20.0 * math.tau
        r = 1.0 + 0.10 * math.sin(2 * a + phase) + 0.07 * math.sin(3 * a + phase * 2.3) \
            + 0.04 * math.sin(7 * a + phase)
        c, s = math.cos(a), math.sin(a)
        # Slightly squared, flatter underneath.
        x = cx + math.copysign(abs(c) ** 0.85, c) * rx * r
        y = cy + math.copysign(abs(s) ** 0.85, s) * ry * r * (0.8 if s > 0 else 1.0)
        pts.append((round(x, 1), round(y, 1)))
    return Boulder(name, layer, tuple(pts))


# ------------------------------------------------------------------------- data
# Listed back to front inside each layer. Bases sit just below the sand line so
# the foreground sand covers them.
BACK_ROOTS: list[Root] = [
    # -- far row: thin tall silhouettes
    _root("far_left", "far", [(668, 668), (622, 560), (634, 455), (690, 372), (722, 290), (712, 232)],
          21, 2.5, 4.0, 0.4),
    _root("far_left_fork", "far", [(634, 455), (596, 396), (592, 318), (566, 262)], 11, 2.0, 3.0, 2.0),
    _root("far_centre", "far", [(872, 672), (842, 570), (866, 470), (910, 400), (892, 318), (850, 262)],
          18, 2.0, 4.0, 1.9),
    _root("far_centre_fork", "far", [(866, 470), (818, 442), (786, 392), (790, 345)], 8, 1.5, 2.5, 3.3),
    _root("far_right", "far", [(1205, 668), (1188, 548), (1140, 452), (1148, 350), (1192, 278), (1196, 204)],
          25, 2.2, 4.5, 4.1),
    _root("far_right_fork", "far", [(1140, 452), (1076, 408), (1058, 340), (1022, 300)], 11, 1.5, 3.0, 5.0),
    _root("far_crossing", "far", [(1270, 520), (1180, 486), (1080, 500), (990, 560), (940, 668)],
          14, 4.0, 4.0, 2.8),
    # -- middle row: the main tangle of spider wood
    _root("back_limb", "mid", [(716, 668), (684, 590), (696, 512), (748, 462), (790, 396), (780, 336)],
          27, 3.0, 4.5, 0.9, belly=0.7),
    _root("left_riser", "mid", [(696, 512), (640, 466), (600, 392), (586, 312), (552, 262)],
          16, 2.5, 3.5, 2.6),
    _root("web_low", "mid", [(990, 566), (930, 532), (878, 548), (838, 606), (790, 628), (744, 672)],
          17, 2.5, 5.0, 4.4, belly=1.2),
    _root("arch", "mid", [(994, 528), (944, 456), (874, 424), (808, 446), (772, 512), (764, 590), (776, 668)],
          26, 8.0, 4.5, 3.8, belly=1.0),
    _root("trunk", "mid", [(1040, 676), (992, 598), (992, 522), (1042, 446), (1096, 372), (1118, 292),
                           (1104, 236)], 48, 3.5, 5.0, 1.2, belly=0.55),
    _root("high_right", "mid", [(1042, 446), (1112, 428), (1178, 388), (1220, 312), (1268, 240)],
          18, 2.5, 4.0, 5.6),
    _root("high_twig", "mid", [(1096, 372), (1052, 318), (1040, 258), (1004, 216)], 10, 1.6, 3.0, 0.2),
    _root("foot_left", "mid", [(1006, 608), (958, 624), (924, 650), (884, 680)], 30, 8.0, 3.0, 2.2),
    _root("foot_right", "mid", [(1012, 594), (1056, 626), (1076, 658), (1122, 680)], 26, 6.0, 3.0, 4.6),
    _root("arch_drop", "mid", [(874, 424), (888, 482), (868, 540), (884, 600), (870, 668)], 9, 2.0, 3.5, 1.0),
    _root("limb_foot", "mid", [(692, 560), (740, 600), (792, 628), (830, 672)], 15, 4.0, 2.5, 5.3),
    _root("rootlet_arch", "mid", [(826, 440), (812, 500), (826, 548), (806, 612)], 4.5, 1.0, 3.5, 2.1),
    _root("rootlet_trunk", "mid", [(1060, 420), (1066, 480), (1090, 522), (1086, 580)], 5.5, 1.0, 3.5, 3.0),
    _root("rootlet_left", "mid", [(612, 410), (630, 462), (620, 520), (640, 580)], 4.0, 1.0, 3.0, 4.0),
    _root("rootlet_high", "mid", [(1180, 388), (1196, 442), (1182, 500), (1204, 556)], 4.5, 1.0, 3.0, 1.6),
]

BACK_BOULDERS: list[Boulder] = [
    _boulder("far_stone_centre", "far", 930, 636, 96, 62, 0.7),
    _boulder("far_stone_right", "far", 1262, 590, 86, 98, 2.9),
    _boulder("far_stone_left", "far", 752, 652, 68, 44, 4.4),
    _boulder("big_boulder", "mid", 1146, 582, 126, 116, 1.4),
    _boulder("left_stone", "mid", 716, 646, 70, 48, 3.6),
    _boulder("mid_stone", "mid", 884, 662, 54, 30, 5.2),
]


def _pebbles() -> list[Pebble]:
    out = []
    for i in range(46):
        # Low-discrepancy spread (golden ratio), grouped in drifts.
        u = (i * 0.6180339887) % 1.0
        v = (i * 0.7548776662) % 1.0
        x = 640 + 630 * u
        if 800 < x < 850 and i % 2:
            x += 130
        r = 6.0 + 13.0 * ((i * 0.5698402909) % 1.0) ** 2
        out.append(Pebble("mid", round(x, 1), round(648 + 12 * v - r * 0.60, 1), round(r, 1),
                          round(r * (0.58 + 0.16 * v), 1)))
    return sorted(out, key=lambda p: p.y)


BACK_PEBBLES: list[Pebble] = _pebbles()

_ROOT = {r.name: r for r in BACK_ROOTS}


def _moss(name: str, t: float, length: float) -> MossPatch:
    x, y, r = _ROOT[name].at(t)
    return MossPatch(_ROOT[name].layer, round(x, 1), round(y - r * 0.4, 1), length, name)


BACK_MOSS: list[MossPatch] = [
    _moss("trunk", 0.50, 34), _moss("trunk", 0.56, 22),
    _moss("arch", 0.16, 44), _moss("arch", 0.25, 30), _moss("arch", 0.34, 18),
    _moss("high_right", 0.45, 28), _moss("high_right", 0.55, 16),
    _moss("back_limb", 0.52, 30), _moss("left_riser", 0.45, 36), _moss("high_twig", 0.40, 14),
    _moss("far_right", 0.55, 24), _moss("far_centre", 0.50, 26),
]


def _spot(name: str, t: float) -> Spot:
    x, y, r = _ROOT[name].at(t)
    return Spot(_ROOT[name].layer, round(x, 1), round(y - r * 0.8, 1), name)


EPIPHYTE_SPOTS: list[Spot] = [
    _spot("trunk", 0.30), _spot("trunk", 0.66), _spot("arch", 0.44), _spot("arch", 0.66),
    _spot("back_limb", 0.34), _spot("back_limb", 0.68), _spot("left_riser", 0.22),
    _spot("high_right", 0.20), _spot("foot_left", 0.45), _spot("foot_right", 0.40),
    Spot("mid", 1106.0, 482.0, "big_boulder"), Spot("mid", 1200.0, 488.0, "big_boulder"),
    Spot("mid", 702.0, 603.0, "left_stone"),
    _spot("far_right", 0.35), _spot("far_left", 0.45), _spot("far_centre", 0.35),
]
