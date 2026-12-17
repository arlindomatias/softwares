"""WATER_FRONT: filter pipes, god rays, particles, bubbles, waterfall."""

from __future__ import annotations

import math

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z

from .state import BASE_PARTICLES, FALL_HIT_X, N_PARTICLES, POP_SECONDS, RenderState
from .util import smoothstep, soft_dot, surface_rgb, surface_rgba, value_noise

W, H = C.WIDTH, C.HEIGHT
TOP = C.WATER_TOP
ADD = pygame.BLEND_ADD

RAY_LEVELS = 24
SLICE = 40


class Rays:
    """Soft light shafts from the lamp; each one pre-rendered at several intensities."""

    # x at the surface, top width, length, slant (dx per dy), strength
    SPEC = [(512, 24, 300, 0.20, 0.8), (655, 50, 400, 0.19, 1.0), (775, 22, 340, 0.22, 0.75),
            (915, 62, 420, 0.17, 0.85), (1060, 30, 380, 0.21, 1.0)]

    @classmethod
    def make(cls, seed: int) -> dict[str, pygame.Surface]:
        """The full-strength image of every shaft (the dimmer levels are derived from it)."""
        rng = np.random.default_rng(seed)
        out = {}
        for n, (x, width, length, slant, strength) in enumerate(cls.SPEC):
            sw = int(width * 2.0 + slant * length) + 8
            yy, xx = np.mgrid[0:length, 0:sw].astype(np.float32)
            v = yy / length
            centre = width * 0.95 + 4 + slant * yy
            half = width * (0.45 + 0.35 * v)
            u = (xx - centre) / half
            prof = np.exp(-u * u * 2.2)
            # Streaks parallel to the beam.
            streak = value_noise(rng, 1, 1024, 1, 9)[0]
            streak = streak[((u * half) + 512).astype(int) % 1024]
            prof *= 0.55 + 0.9 * streak
            fade = (1 - v) ** 1.5 * smoothstep(v, 0.0, 0.06)
            a = prof * fade * strength
            rgb = a[:, :, None] * np.array([30.0, 44, 36])
            rgb += rng.uniform(0, 0.9, a.shape)[:, :, None] * (rgb > 0.4)
            out[f"ray{n}"] = surface_rgb(rgb)
        return out

    def __init__(self, seed: int, assets: dict[str, pygame.Surface]) -> None:
        rng = np.random.default_rng(seed + 1)
        self.rays = []
        for n, (x, width, length, slant, strength) in enumerate(self.SPEC):
            base = assets[f"ray{n}"]
            # Only the lit part of the box is blitted: slices of SLICE rows cropped to their lit columns.
            lum = pygame.surfarray.array3d(base).max(axis=2)          # (w, h)
            cuts = []
            for y0 in range(0, length, SLICE):
                lit = np.flatnonzero(lum[:, y0:y0 + SLICE].max(axis=1) > 0)
                if len(lit):
                    cuts.append(pygame.Rect(int(lit[0]), y0, int(lit[-1] - lit[0]) + 1, min(SLICE, length - y0)))
            levels = []
            for i in range(RAY_LEVELS):
                k = int(255 * (i + 1) / RAY_LEVELS)
                lvl = base.copy()
                lvl.fill((k, k, k), special_flags=pygame.BLEND_MULT)
                levels.append([(lvl.subsurface(r).copy(), r.topleft) for r in cuts])
            self.rays.append((x - (width * 0.95 + 4), levels, float(rng.uniform(0, 6.28)),
                              float(rng.uniform(0.11, 0.23))))

    def draw(self, screen, t: float, light: float, clarity: float) -> None:
        k = light * clarity
        if k < 0.05:
            return
        for x, levels, phase, speed in self.rays:
            pulse = 0.66 + 0.24 * math.sin(t * speed * 3.1 + phase) + 0.10 * math.sin(t * 0.9 + phase * 3)
            i = int(pulse * k * RAY_LEVELS) - 1
            if i < 0:
                continue
            ox = int(x + 14.0 * math.sin(t * speed + phase))
            oy = TOP + 2
            screen.blits([(surf, (ox + dx, oy + dy), None, ADD) for surf, (dx, dy) in levels[min(i, RAY_LEVELS - 1)]],
                         False)


def bubble_sprite(radius: float) -> pygame.Surface:
    """Bubble with a bright rim (stronger at the bottom), clear core and a highlight."""
    s = 6
    n = int(math.ceil(radius * 2 + 3))
    big = n * s
    yy, xx = np.mgrid[0:big, 0:big].astype(np.float32)
    dx = (xx - (big - 1) / 2) / (radius * s)
    dy = (yy - (big - 1) / 2) / (radius * s)
    d = np.hypot(dx, dy)
    inside = 1.0 - smoothstep(d, 0.92, 1.1)
    rim = smoothstep(d, 0.50, 0.92) * inside
    under = 0.55 + 0.45 * np.clip(dy + 0.3, 0, 1)
    alpha = rim * (80 + 110 * under) + inside * 30
    spot = np.exp(-(((dx + 0.34) / 0.27) ** 2 + ((dy + 0.38) / 0.23) ** 2))
    spot2 = np.exp(-(((dx - 0.22) / 0.38) ** 2 + ((dy - 0.55) / 0.17) ** 2)) * 0.6
    hi = np.clip(spot + spot2, 0, 1)
    rgb = np.array([150.0, 196, 190]) * (1 - hi[:, :, None]) + np.array([246.0, 252, 250]) * hi[:, :, None]
    alpha = np.maximum(alpha, hi * 240 * inside)
    surf = surface_rgba(rgb, alpha)
    return pygame.transform.smoothscale(surf, (n, n))


def pop_frames() -> list[pygame.Surface]:
    """A burst bubble seen side-on at the surface: widening ring and two thrown droplets."""
    s, w, h = 4, 28, 14
    frames = []
    for i in range(6):
        k = (i + 1) / 6
        a = int(190 * (1 - k) + 30)
        surf = pygame.Surface((w * s, h * s), pygame.SRCALPHA)
        rx, ry = (3 + 9 * k) * s, (1.2 + 2.0 * k) * s
        cx, cy = w * s / 2, (h - 4) * s
        pygame.draw.ellipse(surf, (214, 236, 232, a), (cx - rx, cy - ry, 2 * rx, 2 * ry), s)
        for side in (-1, 1):
            px = cx + side * (2 + 7 * k) * s
            py = cy - (1.0 + 26 * k * (1 - k)) * s
            pygame.draw.circle(surf, (232, 244, 242, a), (px, py), 1.1 * s)
        small = pygame.transform.smoothscale(surf, (w, h)).convert_alpha()
        frames.append(small)
    return frames


class Waterfall:
    """Thin cascade arcing from the ledge into the pool, with foam and wet ledge."""

    FRAMES = 24
    TILE = 96          # streak period along the fall (px)

    @staticmethod
    def _path(world) -> tuple[np.ndarray, np.ndarray, float, float, float]:
        """Centre line of the cascade (quadratic Bezier), its arc length per point, and the ledge."""
        x0, y0 = world.terrain.waterfall_top
        width = float(world.terrain.waterfall_width)
        p0 = np.array([x0 - 3.0, y0 + 1.0])
        p1 = np.array([x0 + 58.0, y0 + 2.0])
        p2 = np.array([FALL_HIT_X, TOP + 2.0])
        s = np.linspace(0, 1, 220)[:, None]
        path = (1 - s) ** 2 * p0 + 2 * (1 - s) * s * p1 + s ** 2 * p2
        seg = np.hypot(*np.diff(path, axis=0).T)
        arc = np.concatenate([[0], np.cumsum(seg)])
        return path, arc, x0, y0, width

    @classmethod
    def make(cls, world) -> dict[str, pygame.Surface]:
        """Streak frames of the fall, the film over the ledge and the foam at the impact."""
        rng = np.random.default_rng(world.seed + 17)
        path, arc, x0, y0, width = cls._path(world)
        pad = 20
        bx, by = int(path[:, 0].min() - pad), int(path[:, 1].min() - pad)
        bw = int(path[:, 0].max() + pad) - bx
        bh = TOP + 3 - by
        yy, xx = np.mgrid[0:bh, 0:bw].astype(np.float32)
        xx += bx
        yy += by
        best = np.full(xx.shape, 1e9, np.float32)
        idx = np.zeros(xx.shape, np.int32)
        for i, (px, py) in enumerate(path):
            d = (xx - px) ** 2 + (yy - py) ** 2
            m = d < best
            best[m] = d[m]
            idx[m] = i
        tangent = np.gradient(path, axis=0)
        tangent /= np.linalg.norm(tangent, axis=1)[:, None]
        nx, ny = -tangent[idx, 1], tangent[idx, 0]
        u = (xx - path[idx, 0]) * nx + (yy - path[idx, 1]) * ny   # signed offset across
        v = arc[idx] / arc[-1]
        half = width * (0.50 + 0.26 * v)
        ragged = value_noise(rng, cls.TILE, 64, 14, 5)
        # Acceleration: texture coordinate grows like sqrt of the distance fallen.
        tex_s = np.sqrt(arc[idx] + 8.0) * 2.0 * math.sqrt(arc[-1])
        streak_a = value_noise(rng, cls.TILE, 128, 24, 2.2)
        streak_b = value_noise(rng, cls.TILE, 128, 9, 4)
        ui = (u + 64).astype(int) % 128
        ends = smoothstep(arc[idx], 0.0, 10.0)
        out = {}
        for f in range(cls.FRAMES):
            off = f * cls.TILE / cls.FRAMES
            si = (tex_s - off).astype(int) % cls.TILE
            si2 = (tex_s - 2 * off).astype(int) % cls.TILE
            wob = ragged[si, ui % 64] - 0.5
            edge = 1.0 - smoothstep(np.abs(u) + wob * 7.0, half * 0.62, half * 1.12)
            a_s = smoothstep(streak_a[si, ui], 0.42, 0.82)
            b_s = smoothstep(streak_b[si2, ui], 0.55, 0.85)
            alpha = edge * ends * (50 + 165 * a_s + 90 * b_s * (0.3 + v))
            alpha += edge * smoothstep(v, 0.86, 1.0) * 55
            alpha[best > (half + 8) ** 2] = 0
            white = np.clip(a_s + b_s * 0.7, 0, 1)[:, :, None]
            rgb = np.array([150.0, 186, 180]) * (1 - white) + np.array([232.0, 242, 240]) * white
            out[f"fall{f:02d}"] = surface_rgba(rgb, np.clip(alpha, 0, 228))
        for k, (surf, _) in enumerate(cls._sheets(rng, x0, y0)):
            out[f"sheet{k}"] = surf
        for k, surf in enumerate(cls._foam(rng)):
            out[f"foam{k:02d}"] = surf
        return out

    def __init__(self, state: RenderState, world, assets: dict[str, pygame.Surface]) -> None:
        self.state = state
        rng = np.random.default_rng(world.seed + 18)
        path, arc, x0, y0, width = self._path(world)
        pad = 20
        self.pos = (int(path[:, 0].min() - pad), int(path[:, 1].min() - pad))
        self.frames = [assets[f"fall{f:02d}"] for f in range(self.FRAMES)]
        ox, oy = x0 - 70, y0 - 14
        self.sheet = [(assets[f"sheet{k}"], (ox, oy)) for k in range(8)]
        self.foam = [assets[f"foam{k:02d}"] for k in range(14)]
        self.drop = [soft_dot(r, (214, 232, 228), a, 0.5) for r, a in ((0.9, 190), (1.4, 140))]
        n = 34
        self.d_phase = rng.uniform(0, 1, n)
        self.d_vx = rng.uniform(-38, 42, n)
        self.d_vy = rng.uniform(25, 85, n)

    @staticmethod
    def _sheets(rng, x0, y0) -> list[tuple[pygame.Surface, tuple[int, int]]]:
        """Shallow film of water running over the ledge towards the drop."""
        pts = [(x0 - 66, y0 - 8), (x0 - 40, y0 - 4), (x0 - 18, y0 - 2), (x0 - 2, y0 + 1)]
        w, h = 76, 26
        ox, oy = x0 - 70, y0 - 14
        out = []
        for _ in range(8):
            surf = pygame.Surface((w * 3, h * 3), pygame.SRCALPHA)
            local = [((x - ox) * 3, (y - oy) * 3) for x, y in pts]
            for k in range(len(local) - 1):
                pygame.draw.line(surf, (190, 214, 208, 24 + 16 * k), local[k], local[k + 1], 9 + 4 * k)
            for _ in range(9):
                k = int(rng.integers(0, len(local) - 1))
                f = rng.uniform(0, 0.7)
                (ax, ay), (bx, by) = local[k], local[k + 1]
                p = (ax + (bx - ax) * f, ay + (by - ay) * f + rng.uniform(-4, 4))
                q = (p[0] + (bx - ax) * 0.3, p[1] + (by - ay) * 0.3)
                pygame.draw.line(surf, (236, 246, 244, int(60 + 30 * k)), p, q, 3)
            out.append((pygame.transform.smoothscale(surf, (w, h)).convert_alpha(), (ox, oy)))
        return out

    @staticmethod
    def _foam(rng) -> list[pygame.Surface]:
        frames = []
        w, h = 74, 26
        for _ in range(14):
            surf = pygame.Surface((w * 3, h * 3), pygame.SRCALPHA)
            for _ in range(70):
                dx = rng.normal(0, 9.5)
                dy = rng.normal(0, 2.0) - 2.5 * math.exp(-(dx / 9.0) ** 2)
                r = rng.uniform(0.5, 2.3) * math.exp(-abs(dx) / 30)
                a = int(rng.uniform(50, 150) * math.exp(-(dx / 22.0) ** 2))
                pygame.draw.circle(surf, (226, 238, 234, a), ((w / 2 + dx) * 3, (h / 2 + dy) * 3), r * 3)
            small = pygame.transform.smoothscale(surf, (w, h))
            frames.append(small.convert_alpha())
        return frames

    def draw(self, screen, t: float) -> None:
        sheet, pos = self.sheet[int(t * 11) % len(self.sheet)]
        screen.blit(sheet, pos)
        screen.blit(self.frames[int(t * 34) % self.FRAMES], self.pos)
        screen.blit(self.foam[int(t * 13) % len(self.foam)], (FALL_HIT_X - 37, TOP - 13))
        # Spray droplets thrown up from the impact.
        life = 0.34
        age = ((t / life + self.d_phase) % 1.0) * life
        xs = FALL_HIT_X + self.d_vx * age
        ys = TOP - self.d_vy * age + 240.0 * age * age
        screen.fblits([(self.drop[i & 1], (x, y)) for i, (x, y) in enumerate(zip(xs, ys)) if y < TOP])


def filter_pipes() -> list[tuple[pygame.Surface, tuple[int, int]]]:
    """Glass lily pipes of the canister filter: outlet (spray) and intake strainer."""
    s = 3
    ox, oy = C.FILTER_OUTLET
    ix, iy = C.FILTER_INTAKE

    def tube(points, radius, size, origin):
        surf = pygame.Surface((size[0] * s, size[1] * s), pygame.SRCALPHA)
        pts = [((x - origin[0]) * s, (y - origin[1]) * s) for x, y in points]
        for col, rad, dx in (((150, 196, 196, 105), radius, 0.0), ((96, 134, 138, 52), radius - 1.4, 0.0),
                             ((228, 244, 244, 150), 0.8, -radius * 0.45),
                             ((200, 228, 228, 80), 0.6, radius * 0.6)):
            layer = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
            for (ax, ay), (bx, by) in zip(pts, pts[1:]):
                n = int(math.hypot(bx - ax, by - ay) / 2) + 1
                for i in range(n + 1):
                    px, py = ax + (bx - ax) * i / n + dx * s, ay + (by - ay) * i / n
                    pygame.draw.circle(layer, col, (px, py), max(1.0, rad * s))
            surf.blit(layer, (0, 0))
        return surf

    out_origin = (ox - 12, 0)
    top_x = ox + 40
    path = [(top_x, 0), (top_x, oy - 24)]
    for i in range(1, 9):
        a = i / 8 * math.pi / 2
        path.append((top_x - 22 * (1 - math.cos(a)), oy - 24 + 24 * math.sin(a)))
    path += [(ox + 7, oy)]
    a = tube(path, 4.0, (top_x - ox + 24, oy + 16), out_origin)
    # Flared nozzle.
    lip = [((x - out_origin[0]) * s, y * s) for x, y in
           ((ox + 10, oy - 4), (ox, oy - 8), (ox + 1, oy + 8), (ox + 10, oy + 4))]
    pygame.draw.polygon(a, (170, 208, 208, 90), lip)
    pygame.draw.lines(a, (226, 244, 244, 150), False, lip[:3], s)

    in_origin = (ix - 12, 0)
    b = tube([(ix + 12, 0), (ix + 12, iy - 62), (ix, iy - 44), (ix, iy + 12)], 3.6, (40, iy + 24), in_origin)
    for k in range(9):
        y = (iy - 16 + k * 4) * s
        pygame.draw.line(b, (30, 44, 46, 190), ((ix - 3 - in_origin[0]) * s, y),
                         ((ix + 3 - in_origin[0]) * s, y), s)
    out = []
    for surf, origin in ((a, out_origin), (b, in_origin)):
        size = (surf.get_width() // s, surf.get_height() // s)
        small = pygame.transform.smoothscale(surf, size).convert_alpha()
        small.set_alpha(255, pygame.RLEACCEL)
        out.append((small, origin))
    return out


class WaterFront:
    z = Z.WATER_FRONT

    def __init__(self, state: RenderState, world, assets: dict[str, pygame.Surface]) -> None:
        self.state = state
        self.pipes = filter_pipes()
        self.rays = Rays(world.seed + 13, assets)
        self.fall = Waterfall(state, world, assets)
        # Particle sprites: 0..2 far / blurred, 3..5 in focus.
        self.dots = [soft_dot(2.6, (150, 176, 150), 30, 1.0), soft_dot(3.6, (160, 180, 150), 22, 1.0),
                     soft_dot(1.6, (150, 170, 146), 55, 0.9), soft_dot(1.0, (196, 204, 170), 110, 0.5),
                     soft_dot(0.8, (214, 220, 196), 140, 0.5), soft_dot(1.3, (170, 150, 110), 105, 0.6)]
        self.offs = np.array([d.get_width() / 2 for d in self.dots], np.float32)
        self.radii = [0.9 + 0.35 * i for i in range(14)]
        self.bubbles = [bubble_sprite(r) for r in self.radii]
        self.pop = pop_frames()

    def draw(self, screen, world) -> None:
        st = self.state
        t = st.t
        turb = world.water.turbidity

        for surf, pos in self.pipes:
            screen.blit(surf, pos)

        self.rays.draw(screen, t, world.light, max(0.25, 1.0 - 0.9 * turb))

        # Suspended particles.
        extra = max(st.stir, min(1.0, turb * 1.6))
        n = int(BASE_PARTICLES + (N_PARTICLES - BASE_PARTICLES) * extra)
        sp = st.p_sprite[:n]
        xy = st.p_pos[:n] - self.offs[sp][:, None]
        dots = self.dots
        screen.fblits([(dots[s], p) for s, p in zip(sp.tolist(), xy.tolist())])

        # Bubbles.
        idx = np.flatnonzero(st.b_alive)
        if len(idx):
            r = np.clip(((st.b_r[idx] - 0.9) / 0.35 + 0.5).astype(int), 0, len(self.radii) - 1)
            blits = []
            for k, (x, y) in zip(r.tolist(), st.b_pos[idx].tolist()):
                s = self.bubbles[k]
                half = s.get_width() / 2
                blits.append((s, (x - half, y - half)))
            screen.fblits(blits)
        screen.fblits([(self.pop[min(5, int((t - t0) / POP_SECONDS * 6))], (x - 14, TOP - 10))
                       for x, t0, _ in st.pops])

        self.fall.draw(screen, t)
