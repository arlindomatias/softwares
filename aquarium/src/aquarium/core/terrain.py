"""Fixed geometry of the paludarium. Owned by the orchestrator.

Every module draws on and collides with this geometry; nobody else defines
where the land, rocks, substrate or water are. `scenery` paints it, `behavior`
avoids it, `ecosystem` lets particles settle on it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pygame

from . import config as C
from . import marine

# Land mass on the left: rock wall + slope covered in moss, rising above the water.
# Polygon in screen pixels, clockwise from bottom-left.
LAND_POLYGON: list[tuple[int, int]] = [
    (0, 720), (0, 52), (60, 40), (130, 36), (200, 50), (262, 70), (322, 94),
    (384, 108),  # ledge where the waterfall starts
    (408, 118), (426, 138), (440, 162), (452, 190), (470, 238), (496, 306),
    (528, 384), (562, 460), (598, 536), (632, 598), (664, 638), (700, 662), (700, 720),
]

# Waterfall: water runs off the ledge and falls into the pool (water line y = 180).
WATERFALL_TOP = (394, 110)
WATERFALL_WIDTH = 16

# Substrate (sand/gravel) profile under the open water, control points x -> y.
SUBSTRATE_POINTS: list[tuple[int, int]] = [
    (640, 650), (760, 662), (880, 670), (1000, 666), (1120, 656), (1280, 648),
]

# Stones resting on the substrate (polygons).
ROCKS: list[list[tuple[int, int]]] = [
    [(880, 672), (888, 628), (912, 604), (948, 598), (982, 612), (1000, 640), (1006, 672)],
    [(1100, 662), (1106, 640), (1124, 628), (1150, 630), (1166, 648), (1168, 662)],
]

# Diver ornament (air stone) on the sand: collision capsule (feet -> helmet), drawn by hardscape.
DIVER: tuple[tuple[int, int], tuple[int, int], int] = ((760, 650), (760, 572), 22)

# Caves in the left rock (user request 2026-12-17, F10): holes, crevices, a grotto with an
# overhang, a tunnel with two mouths and a nest cave by the sand, plus burrows on the land for the
# crab and the frog. Seen from the front, an animal enters a cave through one of its mouths (moving
# "into" the rock face); inside it is drawn in `layers.CREATURES_CAVE`, behind the rock rims and the
# tunnel bridge that hardscape paints in `layers.ROCK_FRONT`. Caves do not block animals that swim
# in front of the rock (the land is not a collision solid).


@dataclass(frozen=True)
class Cave:
    id: int
    kind: str                        # "grotto" | "tunnel" | "hole" | "crevice" | "nest" | "burrow"
    interior: tuple[tuple[int, int], ...]     # polygon of the hollow (screen px)
    mouths: tuple[tuple[int, int, int], ...]  # (x, y, radius): openings an animal passes through
    path: tuple[tuple[int, int], ...]         # centre line inside (mouth -> mouth for a tunnel)
    max_len_cm: float                # largest animal (species length) that fits
    nest: bool = False               # a spawning site (life cycle, later)
    habitat: str = "water"           # "water" (under water) | "land" (above the water line)


def _ellipse(cx: float, cy: float, rx: float, ry: float, n: int = 20, tilt: float = 0.0):
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        pts.append((int(cx + x * math.cos(tilt) - y * math.sin(tilt)),
                    int(cy + x * math.sin(tilt) + y * math.cos(tilt))))
    return tuple(pts)


def _tube(points, width: float):
    """Polygon around a polyline (a passage `width` px wide)."""
    left, right = [], []
    for i, (x, y) in enumerate(points):
        ax, ay = points[max(0, i - 1)]
        bx, by = points[min(len(points) - 1, i + 1)]
        dx, dy = bx - ax, by - ay
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln * width / 2, dx / ln * width / 2
        left.append((int(x + nx), int(y + ny)))
        right.append((int(x - nx), int(y - ny)))
    return tuple(left + right[::-1])


CAVES: list[Cave] = [
    # Grotto: wide shallow cave under an overhanging lip, upper middle of the rock face.
    Cave(0, "grotto", _ellipse(330, 240, 62, 32), ((330, 252, 52),),
         ((290, 246), (330, 242), (372, 246)), max_len_cm=6.5),
    # Tunnel: two round mouths joined by a passage hidden behind a rock bridge.
    Cave(1, "tunnel", _tube(((62, 214), (98, 246), (140, 276), (186, 300)), 34),
         ((62, 214, 20), (186, 300, 20)), ((62, 214), (98, 246), (140, 276), (186, 300)),
         max_len_cm=5.0),
    # Small holes for neons, pencilfish, otos, shrimp and snails.
    Cave(2, "hole", _ellipse(236, 318, 13, 10), ((236, 318, 11),), ((236, 318),), max_len_cm=3.6),
    Cave(3, "hole", _ellipse(408, 300, 15, 12), ((408, 300, 12),), ((408, 300),), max_len_cm=4.0),
    Cave(4, "hole", _ellipse(26, 312, 11, 9), ((26, 312, 9),), ((26, 312),), max_len_cm=3.0),
    # Crevice: a narrow slanted crack (shrimp, otos, snails, the crab under water).
    Cave(5, "crevice", _tube(((424, 208), (432, 250), (446, 300), (452, 332)), 12),
         ((432, 250, 8), (446, 300, 8)), ((424, 208), (432, 250), (446, 300), (452, 332)),
         max_len_cm=2.6),
    # Nest cave by the sand, left of the wreck: rams spawn here, corys and the crab rest.
    Cave(6, "nest", _ellipse(34, 612, 32, 26), ((40, 630, 22),), ((26, 606), (40, 626)),
         max_len_cm=5.5, nest=True),
    # Burrows in the land above the water: the crab hides, the frog sits in the opening.
    Cave(7, "burrow", _ellipse(178, 112, 14, 10), ((178, 116, 11),), ((178, 112),),
         max_len_cm=3.6, habitat="land"),
    Cave(8, "burrow", _ellipse(338, 128, 13, 9), ((338, 132, 10),), ((338, 128),),
         max_len_cm=3.6, habitat="land"),
]

# Land animals (frog, crab) walk on the land surface between these x limits (above the water line);
# the amphibious crab may also walk down the underwater slope of the land to the sand.
LAND_WALK_X: tuple[int, int] = (14, 436)

# Driftwood branch from the land (above water) down into the water: capsules (start, end, radius).
DRIFTWOOD: list[tuple[tuple[int, int], tuple[int, int], int]] = [
    ((420, 146), (600, 262), 16),
    ((600, 262), (760, 430), 11),
    ((760, 430), (814, 516), 7),
]


def _capsule(surf: pygame.Surface, color, a, b, r: int) -> None:
    pygame.draw.line(surf, color, a, b, r * 2)
    pygame.draw.circle(surf, color, a, r)
    pygame.draw.circle(surf, color, b, r)


def boulder_polygon(boulder, n: int = 40) -> list[tuple[float, float]]:
    """Outline of one boulder of `core/marine.py`: a tilted, slightly squared ellipse."""
    cx, cy, rx, ry, tilt = boulder
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n
        ca, sa = math.cos(a), math.sin(a)
        x, y = math.copysign(abs(ca) ** 0.8, ca) * rx, math.copysign(abs(sa) ** 0.8, sa) * ry
        out.append((cx + x * math.cos(tilt) - y * math.sin(tilt),
                    cy + x * math.sin(tilt) + y * math.cos(tilt)))
    return out


def _pile_outline(boulders, bottom: int) -> list[tuple[int, int]]:
    """Silhouette of a pile of boulders inside the frame, cut at y = bottom."""
    surf = pygame.Surface((C.WIDTH, bottom), 0, 32)
    for boulder in boulders:
        pygame.draw.polygon(surf, (255, 255, 255), boulder_polygon(boulder))
    line = pygame.mask.from_threshold(surf, (255, 255, 255), (1, 1, 1, 255)).outline()
    return line[::8]


def _marine_cave(i: int, kind: str, geometry, max_len: float) -> Cave:
    if kind in ("tunnel", "crevice"):
        path, width = geometry
        r = width // 2
        ends = (path[0], path[-1])
        return Cave(i, kind, _tube(path, width), tuple((x, y, r) for x, y in ends), path, max_len)
    x, y, rx, ry = geometry
    path = ((x, y),) if kind == "hole" else ((x - rx // 3, y), (x + rx // 3, y))
    return Cave(i, kind, _ellipse(x, y, rx, ry), ((x, y, ry),), path, max_len, nest=kind == "nest")


def _substrate_y(x: float, pts=None) -> float:
    pts = SUBSTRATE_POINTS if pts is None else pts
    if x <= pts[0][0]:
        return float(pts[0][1])
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            t = (x - x0) / (x1 - x0)
            t = t * t * (3 - 2 * t)  # smoothstep between control points
            return y0 + (y1 - y0) * t
    return float(pts[-1][1])


class Terrain:
    """Collision and shape queries for the fixed paludarium layout."""

    def __init__(self, layout=None) -> None:
        self.tank_id = getattr(layout, "tank_id", "freshwater")
        self.width, self.height = C.WIDTH, C.HEIGHT
        self.water_top = C.WATER_TOP
        self.land_polygon = LAND_POLYGON
        self.driftwood = DRIFTWOOD
        self.substrate_points = SUBSTRATE_POINTS
        self.waterfall_top = WATERFALL_TOP
        self.waterfall_width = WATERFALL_WIDTH
        self.caves = CAVES
        self.reef_mounds = []
        self.boulders: list = []     # marine only: land pile, then one pile per reef mound
        self.sunken_wood: list = []  # marine only: painted branches under water, chains of (x, y, r)
        self.lamps: list = []        # marine only: lamp pods, mangroves and epiphytes (core/marine.py)
        self.mangroves: list = []
        self.epiphytes: list = []
        self.anemone: tuple | None = None    # marine only: foot x, y, width, height
        self.has_diver = self.tank_id == "freshwater"
        self.has_waterfall = self.tank_id == "freshwater"
        self._rock_templates = ROCKS
        if self.tank_id == "saltwater":
            self.water_top = marine.WATER_TOP
            self.land_polygon = _pile_outline(marine.LAND_BOULDERS, C.HEIGHT)
            self.reef_mounds = [_pile_outline(pile, 678) for pile in marine.REEF_BOULDERS]
            self.boulders = [marine.LAND_BOULDERS, *marine.REEF_BOULDERS]
            self.driftwood = marine.DRIFTWOOD
            self.sunken_wood = marine.SUNKEN_WOOD
            self.lamps = marine.LAMPS
            self.mangroves = marine.MANGROVES
            self.epiphytes = marine.EPIPHYTES
            self.anemone = marine.ANEMONE
            self.substrate_points = marine.SUBSTRATE_POINTS
            self._rock_templates = marine.ROCKS
            self.caves = [_marine_cave(i, *cave) for i, cave in enumerate(marine.CAVES)]
        self.rebuild(layout)

    # ------------------------------------------------------------------ layout
    def rebuild(self, layout=None) -> None:
        """(Re)derive the movable geometry from a `core.layout.Layout` (None = original layout)
        and rebuild every mask, in place (~90 ms: only on a layout change, never per frame).

        Derived fields everyone must read instead of the constants: `rocks`, `diver`,
        `diver_base`, `air_outlet`, `wreck_box`, `wreck_flip`."""
        def place(item_id, default_x):
            p = layout.items.get(item_id) if layout is not None else None
            if p is None:
                return default_x, 0.0, False
            return p.x, self.substrate_y(p.x) - self.substrate_y(p.default_x), p.flip

        def moved(points, ax, nx, dy, flip):
            out = []
            for x, y in points:
                rx = x - ax
                out.append((int(round(nx + (-rx if flip else rx))), int(round(y + dy))))
            return out

        nx, dy, fl = place("stone_big", 943.0)
        rocks = [moved(self._rock_templates[0], 943.0, nx, dy, fl)]
        nx, dy, fl = place("stone_small", 1134.0)
        rocks.append(moved(self._rock_templates[1], 1134.0, nx, dy, fl))
        self.rocks = rocks
        dx0 = float(C.DIVER_BASE[0])
        nx, dy, _ = place("diver", dx0)
        (ax, ay), (bx, by), r = DIVER
        self.diver = ((int(nx + ax - dx0), int(ay + dy)), (int(nx + bx - dx0), int(by + dy)), r)
        self.diver_base = (nx, C.DIVER_BASE[1] + dy)
        self.air_outlet = (nx + C.AIR_OUTLET[0] - dx0, C.AIR_OUTLET[1] + dy)
        x0, y0, x1, y1 = C.WRECK_BOX
        wx = (x0 + x1) / 2
        nx, dy, fl = place("wreck", wx)
        self.wreck_box = (int(nx - (wx - x0)), int(y0 + dy), int(nx + (x1 - wx)), int(y1 + dy))
        self.wreck_flip = fl
        self._build_masks()

    def _build_masks(self) -> None:
        ROCKS_NOW, DIVER_NOW = self.rocks, self.diver
        white = (255, 255, 255)
        sub = [(x, int(self.substrate_y(x))) for x in range(0, C.WIDTH + 1, 4)]
        sub_poly = sub + [(C.WIDTH, C.HEIGHT), (0, C.HEIGHT)]

        # VISUAL solids (land + rocks + driftwood + substrate): what is painted as solid.
        # Use for drawing and masks (caustics, moss placement), never for collision.
        surf = pygame.Surface((C.WIDTH, C.HEIGHT))
        surf.fill((0, 0, 0))
        for poly in [self.land_polygon, *self.reef_mounds]:
            pygame.draw.polygon(surf, white, poly)
        for rock in ROCKS_NOW:
            pygame.draw.polygon(surf, white, rock)
        if self.has_diver:
            _capsule(surf, white, *DIVER_NOW)
        for a, b, r in self.driftwood:
            pygame.draw.line(surf, white, a, b, r * 2)
            pygame.draw.circle(surf, white, a, r)
            pygame.draw.circle(surf, white, b, r)
        pygame.draw.polygon(surf, white, sub_poly)
        self.solid_surface = surf
        visual = pygame.surfarray.array_red(surf).T > 0  # (H, W) bool

        # COLLISION solids (substrate + rocks only). The land mass and the driftwood stand at the
        # back of the tank: fish, shrimp and particles move IN FRONT of them, so they do not block
        # (user decision 2026-12-13: fish must swim in front of the left rock too).
        col = pygame.Surface((C.WIDTH, C.HEIGHT))
        col.fill((0, 0, 0))
        for rock in ROCKS_NOW:
            pygame.draw.polygon(col, white, rock)
        if self.has_diver:
            _capsule(col, white, *DIVER_NOW)
        pygame.draw.polygon(col, white, sub_poly)
        self.collision_surface = col
        self.mask = pygame.mask.from_threshold(col, white, (1, 1, 1, 255))
        solid = pygame.surfarray.array_red(col).T > 0
        self._solid = solid
        self._visual = visual

        # Highest VISUAL solid pixel per column (land surface above water, or substrate).
        any_v = visual.any(axis=0)
        self._top = np.where(any_v, visual.argmax(axis=0), C.HEIGHT).astype(np.int32)
        # Highest VISUAL solid below the water line (underwater rock slope, wood, rocks, sand).
        vb = visual.copy()
        vb[: self.water_top + 1, :] = False
        any_vb = vb.any(axis=0)
        self._back = np.where(any_vb, vb.argmax(axis=0), C.HEIGHT).astype(np.int32)
        # Highest COLLISION solid below the water line (floor for bottom dwellers and particles).
        below = solid.copy()
        below[: self.water_top + 1, :] = False
        any_below = below.any(axis=0)
        self._floor = np.where(any_below, below.argmax(axis=0), C.HEIGHT).astype(np.int32)

        # Top of the land polygon per column (land animals walk on it).
        land = pygame.Surface((C.WIDTH, C.HEIGHT))
        land.fill((0, 0, 0))
        pygame.draw.polygon(land, white, self.land_polygon)
        lv = pygame.surfarray.array_red(land).T > 0
        self._land_top = np.where(lv.any(axis=0), lv.argmax(axis=0), C.HEIGHT).astype(np.int32)
        self.land_walk_x = LAND_WALK_X if self.tank_id == "freshwater" else (14, 240)

        # Cave id per pixel (-1 = none), for cave_at / in_cave.
        cid = pygame.Surface((C.WIDTH, C.HEIGHT))
        cid.fill((0, 0, 0))
        for cave in self.caves:
            pygame.draw.polygon(cid, (cave.id + 1, 0, 0), cave.interior)
        self._cave_id = pygame.surfarray.array_red(cid).T.astype(np.int16) - 1

        self._build_distance_field()

    # ------------------------------------------------------------------ queries
    def solid(self, x: float, y: float) -> bool:
        """Collision: True inside the substrate or a rock on it. Off-screen counts as solid.
        The land mass and the driftwood are at the back and do NOT block (see `visual_solid`)."""
        xi, yi = int(x), int(y)
        if xi < 0 or yi < 0 or xi >= C.WIDTH or yi >= C.HEIGHT:
            return True
        return bool(self._solid[yi, xi])

    def visual_solid(self, x: float, y: float) -> bool:
        """True where land, rock, driftwood or substrate is painted (for drawing only)."""
        xi, yi = int(x), int(y)
        if xi < 0 or yi < 0 or xi >= C.WIDTH or yi >= C.HEIGHT:
            return True
        return bool(self._visual[yi, xi])

    def in_water(self, x: float, y: float) -> bool:
        """True in open water: below the surface and not inside a solid."""
        return y > self.water_top and not self.solid(x, y)

    def substrate_y(self, x: float) -> float:
        """y of the sand/gravel surface (ignores land, rocks and wood)."""
        return _substrate_y(x, self.substrate_points)

    def floor_y(self, x: float) -> float:
        """Collision floor: y of the substrate or rock top below the water line at column x."""
        xi = min(max(int(x), 0), C.WIDTH - 1)
        return float(self._floor[xi])

    def back_y(self, x: float) -> float:
        """Visual: y of the first painted solid below the water line (underwater rock slope,
        driftwood, rocks or sand) at column x. For placing decoration, not for collision."""
        xi = min(max(int(x), 0), C.WIDTH - 1)
        return float(self._back[xi])

    def top_y(self, x: float) -> float:
        """y of the first solid pixel from the top at column x (land surface above water)."""
        xi = min(max(int(x), 0), C.WIDTH - 1)
        return float(self._top[xi])

    def clearance(self, x: float, y: float) -> float:
        """Approximate distance in px to the nearest solid (0 inside a solid)."""
        gx, gy = self._cell(x, y)
        return float(self._dist[gy, gx])

    def repel(self, x: float, y: float) -> pygame.Vector2:
        """Unit vector pointing away from the nearest solid (zero far from solids)."""
        gx, gy = self._cell(x, y)
        v = pygame.Vector2(float(self._gx[gy, gx]), float(self._gy[gy, gx]))
        if v.length_squared() < 1e-9:
            return pygame.Vector2()
        return v.normalize()

    def cave_at(self, x: float, y: float) -> Cave | None:
        """The cave whose hollow contains (x, y), if any."""
        xi, yi = int(x), int(y)
        if not (0 <= xi < C.WIDTH and 0 <= yi < C.HEIGHT):
            return None
        idx = int(self._cave_id[yi, xi])
        return self.caves[idx] if idx >= 0 else None

    def in_cave(self, cave: Cave, x: float, y: float) -> bool:
        """True if (x, y) is inside this cave's hollow (use to keep a sheltered animal inside)."""
        found = self.cave_at(x, y)
        return found is not None and found.id == cave.id

    def caves_for(self, length_cm: float, habitat: str = "water") -> list[Cave]:
        """Caves an animal of this length can use (habitat "water" or "land")."""
        return [c for c in self.caves if c.max_len_cm >= length_cm and c.habitat == habitat]

    def land_y(self, x: float) -> float:
        """y of the land surface at x (top of the land polygon, may be under water past the shore).
        Land animals stand on it; use with `LAND_WALK_X` to stay above the water."""
        xi = int(min(max(x, 0), C.WIDTH - 1))
        return float(self._land_top[xi])

    def random_land_point(self, rng) -> pygame.Vector2:
        """A point on the land surface above the water, for frogs and crabs."""
        x = rng.uniform(*self.land_walk_x)
        return pygame.Vector2(x, self.land_y(x))

    def random_water_point(self, rng, y_min: float | None = None, y_max: float | None = None,
                           min_clearance: float = 12.0) -> pygame.Vector2:
        """Random open-water point, optionally restricted to a y band."""
        y_lo = max(self.water_top + 8, y_min if y_min is not None else self.water_top + 8)
        y_hi = min(C.HEIGHT - 8, y_max if y_max is not None else C.HEIGHT - 8)
        for _ in range(400):
            x = rng.uniform(8, C.WIDTH - 8)
            y = rng.uniform(y_lo, max(y_lo + 1, y_hi))
            if self.in_water(x, y) and self.clearance(x, y) >= min_clearance:
                return pygame.Vector2(x, y)
        return pygame.Vector2(1000, (self.water_top + 600) / 2)

    def water_depth_fraction(self, y: float) -> float:
        """0 at the surface, 1 at the deepest substrate point."""
        bottom = max(p[1] for p in self.substrate_points)
        return min(max((y - self.water_top) / (bottom - self.water_top), 0.0), 1.0)

    # ---------------------------------------------------------------- internals
    def _cell(self, x: float, y: float) -> tuple[int, int]:
        g = C.GRID_CELL
        gx = min(max(int(x // g), 0), self._dist.shape[1] - 1)
        gy = min(max(int(y // g), 0), self._dist.shape[0] - 1)
        return gx, gy

    def _build_distance_field(self) -> None:
        g = C.GRID_CELL
        h, w = C.HEIGHT // g, C.WIDTH // g
        coarse = self._solid[: h * g, : w * g].reshape(h, g, w, g).mean(axis=(1, 3)) > 0.5
        # Screen borders count as solid (glass walls).
        big = 1e6
        d = np.where(coarse, 0.0, big)
        d[:, 0] = d[:, -1] = 0.0
        d[-1, :] = 0.0
        diag = math.sqrt(2)
        # Two-pass chamfer distance transform.
        for y in range(h):
            for x in range(w):
                v = d[y, x]
                if v == 0.0:
                    continue
                if x > 0:
                    v = min(v, d[y, x - 1] + 1)
                if y > 0:
                    v = min(v, d[y - 1, x] + 1)
                    if x > 0:
                        v = min(v, d[y - 1, x - 1] + diag)
                    if x < w - 1:
                        v = min(v, d[y - 1, x + 1] + diag)
                d[y, x] = v
        for y in range(h - 1, -1, -1):
            for x in range(w - 1, -1, -1):
                v = d[y, x]
                if v == 0.0:
                    continue
                if x < w - 1:
                    v = min(v, d[y, x + 1] + 1)
                if y < h - 1:
                    v = min(v, d[y + 1, x] + 1)
                    if x < w - 1:
                        v = min(v, d[y + 1, x + 1] + diag)
                    if x > 0:
                        v = min(v, d[y + 1, x - 1] + diag)
                d[y, x] = v
        self._dist = d * g
        gy, gx = np.gradient(self._dist)
        self._gx, self._gy = gx, gy


def current_at(x: float, y: float, t: float, water_top: float = C.WATER_TOP) -> pygame.Vector2:
    """Water current in px/s: the spray bar pushes water left along the top,
    a weaker return flow runs right along the bottom, plus slow turbulence."""
    ox, oy = C.FILTER_OUTLET
    oy += water_top - C.WATER_TOP
    top = math.exp(-((y - oy) / 70.0) ** 2) * min(1.0, max(0.0, (x - 300) / 500.0))
    bottom_y = 620
    bottom = math.exp(-((y - bottom_y) / 80.0) ** 2)
    vx = -45.0 * top + 10.0 * bottom
    vy = 6.0 * math.sin(x * 0.006 + t * 0.4) * (1.0 - top)
    vx += 4.0 * math.sin(y * 0.011 + t * 0.3)
    return pygame.Vector2(vx, vy)
