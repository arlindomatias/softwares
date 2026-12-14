"""Fixed geometry of the paludarium. Owned by the orchestrator.

Every module draws on and collides with this geometry; nobody else defines
where the land, rocks, substrate or water are. `scenery` paints it, `behavior`
avoids it, `ecosystem` lets particles settle on it.
"""

from __future__ import annotations

import math

import numpy as np
import pygame

from . import config as C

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


def _substrate_y(x: float) -> float:
    pts = SUBSTRATE_POINTS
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

    def __init__(self) -> None:
        self.width, self.height = C.WIDTH, C.HEIGHT
        self.water_top = C.WATER_TOP
        self.land_polygon = LAND_POLYGON
        self.rocks = ROCKS
        self.driftwood = DRIFTWOOD
        self.diver = DIVER
        self.substrate_points = SUBSTRATE_POINTS
        self.waterfall_top = WATERFALL_TOP
        self.waterfall_width = WATERFALL_WIDTH

        white = (255, 255, 255)
        sub = [(x, int(_substrate_y(x))) for x in range(0, C.WIDTH + 1, 4)]
        sub_poly = sub + [(C.WIDTH, C.HEIGHT), (0, C.HEIGHT)]

        # VISUAL solids (land + rocks + driftwood + substrate): what is painted as solid.
        # Use for drawing and masks (caustics, moss placement), never for collision.
        surf = pygame.Surface((C.WIDTH, C.HEIGHT))
        surf.fill((0, 0, 0))
        pygame.draw.polygon(surf, white, LAND_POLYGON)
        for rock in ROCKS:
            pygame.draw.polygon(surf, white, rock)
        _capsule(surf, white, *DIVER)
        for a, b, r in DRIFTWOOD:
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
        for rock in ROCKS:
            pygame.draw.polygon(col, white, rock)
        _capsule(col, white, *DIVER)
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
        vb[: C.WATER_TOP + 1, :] = False
        any_vb = vb.any(axis=0)
        self._back = np.where(any_vb, vb.argmax(axis=0), C.HEIGHT).astype(np.int32)
        # Highest COLLISION solid below the water line (floor for bottom dwellers and particles).
        below = solid.copy()
        below[: C.WATER_TOP + 1, :] = False
        any_below = below.any(axis=0)
        self._floor = np.where(any_below, below.argmax(axis=0), C.HEIGHT).astype(np.int32)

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
        return _substrate_y(x)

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
        bottom = max(p[1] for p in SUBSTRATE_POINTS)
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


def current_at(x: float, y: float, t: float) -> pygame.Vector2:
    """Water current in px/s: the spray bar pushes water left along the top,
    a weaker return flow runs right along the bottom, plus slow turbulence."""
    ox, oy = C.FILTER_OUTLET
    top = math.exp(-((y - oy) / 70.0) ** 2) * min(1.0, max(0.0, (x - 300) / 500.0))
    bottom_y = 620
    bottom = math.exp(-((y - bottom_y) / 80.0) ** 2)
    vx = -45.0 * top + 10.0 * bottom
    vy = 6.0 * math.sin(x * 0.006 + t * 0.4) * (1.0 - top)
    vx += 4.0 * math.sin(y * 0.011 + t * 0.3)
    return pygame.Vector2(vx, vy)
