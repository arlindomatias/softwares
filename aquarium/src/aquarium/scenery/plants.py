"""Aquatic and emersed plants. Owner: plants agent.

Pre-renders plant clusters into sway poses at build time; draw() only blits.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z
from aquarium.core.protocols import Module


# --------------------------------------------------------------------------- util

def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _smoothstep(t: float) -> float:
    t = _clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _mix(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return (
        int(_lerp(c1[0], c2[0], t)),
        int(_lerp(c1[1], c2[1], t)),
        int(_lerp(c1[2], c2[2], t)),
    )


def _scale_color(c: tuple[int, int, int], s: float) -> tuple[int, int, int]:
    return (int(_clamp(c[0] * s, 0, 255)), int(_clamp(c[1] * s, 0, 255)), int(_clamp(c[2] * s, 0, 255)))


def _depth_tint(c: tuple[int, int, int], depth: float) -> tuple[int, int, int]:
    """Further-back plants: slightly darker and bluer. depth 0=front, 1=back."""
    d = _clamp(depth, 0.0, 1.0)
    c2 = _mix(c, (60, 90, 120), d * 0.28)
    return _scale_color(c2, 1.0 - d * 0.22)


def _blur_surf(surf: pygame.Surface, radius: int = 2) -> pygame.Surface:
    if radius <= 0:
        return surf
    # box_blur is in-place style in pygame-ce? It returns None and modifies.
    # Use transform.box_blur which returns a new surface in pygame-ce.
    try:
        return pygame.transform.box_blur(surf, radius)
    except Exception:
        return surf


def _make_leaf_sprite(w: int, h: int, color: tuple[int, int, int], shape: str,
                      rng: random.Random, alpha: int = 230) -> pygame.Surface:
    """Draw a single leaf at 2x-ish resolution, return downscaled surface."""
    ss = 3
    W, H = max(6, w * ss), max(6, h * ss)
    s = pygame.Surface((W, H), pygame.SRCALPHA)
    mid = _scale_color(color, 1.18)
    edge = _scale_color(color, 0.72)
    dark = _scale_color(color, 0.55)
    highlight = _mix(mid, (210, 230, 180), 0.25)

    if shape == "oval":
        # layered ellipse for gradient
        for i in range(6):
            t = i / 5.0
            col = _mix(edge, mid, 1.0 - abs(t - 0.35) * 1.2)
            col = _mix(col, highlight, max(0.0, 0.25 - t) * 2.0)
            inset = int(i * W * 0.08)
            rect = pygame.Rect(inset, int(i * H * 0.03), max(2, W - inset * 2), max(2, H - int(i * H * 0.06)))
            pygame.draw.ellipse(s, (*col, alpha), rect)
        # midrib
        pygame.draw.line(s, (*highlight, min(255, alpha)), (W // 2, int(H * 0.12)), (W // 2, int(H * 0.88)), max(1, ss))
        # edge darkening
        pygame.draw.ellipse(s, (*dark, alpha), (0, 0, W, H), max(1, ss))
    elif shape == "thin":
        # long thin ribbon leaf (vallisneria/grass)
        pts_top = []
        pts_bot = []
        steps = 18
        for i in range(steps + 1):
            t = i / steps
            y = int(t * (H - 1))
            # width tapers at ends
            taper = math.sin(t * math.pi) ** 0.5
            half = max(1, int((W * 0.42) * taper))
            wobble = int(math.sin(t * 6.0 + rng.uniform(-0.3, 0.3)) * W * 0.04)
            cx = W // 2 + wobble
            pts_top.append((cx - half, y))
            pts_bot.append((cx + half, y))
        poly = pts_top + list(reversed(pts_bot))
        pygame.draw.polygon(s, (*color, alpha), poly)
        # central lighter vein
        for i in range(steps):
            t = i / steps
            y = int(t * (H - 1))
            y2 = int((i + 1) / steps * (H - 1))
            wobble = int(math.sin(t * 6.0) * W * 0.04)
            c = _mix(mid, highlight, 0.3)
            pygame.draw.line(s, (*c, int(alpha * 0.8)), (W // 2 + wobble, y), (W // 2 + wobble, y2), max(1, ss // 2))
        # darker edge
        pygame.draw.lines(s, (*edge, alpha), False, pts_top, 1)
        pygame.draw.lines(s, (*edge, alpha), False, pts_bot, 1)
    elif shape == "feathery":
        # feathery compound leaf (limnophila) - central stem with many fine leaflets
        stem_x = W // 2
        pygame.draw.line(s, (*edge, alpha), (stem_x, int(H * 0.05)), (stem_x, int(H * 0.95)), max(1, ss))
        n = 18
        for i in range(n):
            t = (i + 1) / (n + 1)
            y = int(t * H)
            side_len = int((W * 0.48) * math.sin(t * math.pi) ** 0.7)
            ang = 0.55 + rng.uniform(-0.1, 0.1)
            for side in (-1, 1):
                ex = stem_x + side * side_len
                ey = y - int(side_len * ang * 0.25)
                col = _mix(color, mid, rng.uniform(0.0, 0.5))
                pygame.draw.line(s, (*col, alpha), (stem_x, y), (ex, ey), max(1, ss // 2))
                # tiny leaflet pairs
                for k in range(3):
                    kt = (k + 1) / 4
                    lx = int(_lerp(stem_x, ex, kt))
                    ly = int(_lerp(y, ey, kt))
                    ll = max(1, side_len // 4)
                    pygame.draw.line(s, (*col, max(80, alpha - 20)), (lx, ly), (lx + side * ll // 2, ly - ll // 3), 1)
    elif shape == "heart":
        # fittonia-like rounded leaf
        pygame.draw.ellipse(s, (*color, alpha), (int(W * 0.08), int(H * 0.1), int(W * 0.84), int(H * 0.82)))
        pygame.draw.ellipse(s, (*edge, alpha), (int(W * 0.08), int(H * 0.1), int(W * 0.84), int(H * 0.82)), max(1, ss))
        # veins
        for k in range(-2, 3):
            x0 = W // 2
            y0 = int(H * 0.15)
            x1 = W // 2 + k * int(W * 0.16)
            y1 = int(H * 0.78)
            vc = (230, 180, 190) if rng.random() < 0.5 else (235, 235, 230)
            pygame.draw.line(s, (*vc, 180), (x0, y0), (x1, y1), max(1, ss // 2))
        pygame.draw.line(s, (* (240, 220, 225), 200), (W // 2, int(H * 0.12)), (W // 2, int(H * 0.88)), max(1, ss // 2))
    elif shape == "fern":
        # frond: many small leaflets along a curved stem
        steps = 20
        for i in range(steps + 1):
            t = i / steps
            y = int(t * (H - 1))
            cx = W // 2 + int(math.sin(t * 1.5) * W * 0.08)
            taper = math.sin(t * math.pi) ** 0.6
            half = max(1, int(W * 0.45 * taper))
            if i < steps:
                y2 = int((i + 1) / steps * (H - 1))
                cx2 = W // 2 + int(math.sin((i + 1) / steps * 1.5) * W * 0.08)
                pygame.draw.line(s, (*edge, alpha), (cx, y), (cx2, y2), max(1, ss // 2))
            for side in (-1, 1):
                ex = cx + side * half
                ey = y - int(half * 0.15)
                col = _mix(color, mid, (1 - t) * 0.3)
                # leaflet as small polygon
                pts = [(cx, y), (ex, ey), (cx + side * int(half * 0.85), y + int(H * 0.025))]
                pygame.draw.polygon(s, (*col, alpha), pts)
    else:
        # generic oval fallback
        pygame.draw.ellipse(s, (*color, alpha), (0, 0, W, H))
        pygame.draw.ellipse(s, (*edge, alpha), (0, 0, W, H), max(1, ss))

    # downscale for anti-aliasing
    out = pygame.transform.smoothscale(s, (max(2, w), max(2, h)))
    return out


@dataclass
class PlantCluster:
    """A pre-rendered plant (or small group) with sway poses."""
    poses: list[pygame.Surface]
    anchor_x: float        # screen x of anchor
    anchor_y: float        # screen y of anchor (bottom of plant)
    base_phase: float      # radians offset
    sway_speed: float      # radians per second
    sway_amp: float        # extra amplitude multiplier (from current)
    current_scale: float   # how much world.current affects phase/offset
    y_for_current: float   # sample current at this y
    kind: str = "underwater"  # underwater | emersed | floating
    drift_amp: float = 0.0    # horizontal drift for floating plants
    drift_speed: float = 0.0

    def pick_pose(self, world) -> tuple[pygame.Surface, int, int]:
        t = world.time
        # Sway phase
        phase = self.base_phase + t * self.sway_speed
        if self.kind in ("underwater", "hanging"):
            cur = world.current(self.anchor_x, self.y_for_current)
            # current pushes phase forward and adds a bit of offset via pose selection
            phase += cur.x * 0.015 * self.current_scale
            # slight extra speed from current magnitude
            phase += t * abs(cur.x) * 0.002 * self.current_scale
        elif self.kind == "floating":
            phase += math.sin(t * 0.25 + self.base_phase) * 0.3

        n = len(self.poses)
        idx = int((phase / (2.0 * math.pi)) * n) % n
        surf = self.poses[idx]

        dx = 0.0
        if self.kind == "floating":
            dx = math.sin(t * self.drift_speed + self.base_phase) * self.drift_amp
            dx += math.sin(t * self.drift_speed * 0.6 + self.base_phase * 1.7) * self.drift_amp * 0.4
        elif self.kind == "emersed":
            # very subtle breeze-like motion
            dx = math.sin(t * 0.25 + self.base_phase) * 0.6

        x = int(self.anchor_x - surf.get_width() / 2 + dx)
        if self.kind in ("floating", "hanging"):
            # anchor_y is the top attachment point; sprite is top-anchored (hangs down)
            y = int(self.anchor_y - 4) if self.kind == "floating" else int(self.anchor_y)
        else:
            # bottom-anchored
            y = int(self.anchor_y - surf.get_height())
        return surf, x, y


class PlantsLayer:
    def __init__(self, z: int, clusters: list[PlantCluster]) -> None:
        self.z = z
        self.clusters = clusters

    def draw(self, screen: pygame.Surface, world) -> None:
        for cl in self.clusters:
            surf, x, y = cl.pick_pose(world)
            screen.blit(surf, (x, y))


def _crop_surface(surf: pygame.Surface) -> pygame.Surface:
    rect = surf.get_bounding_rect(min_alpha=1)
    if rect.width <= 0 or rect.height <= 0:
        return pygame.Surface((1, 1), pygame.SRCALPHA)
    return surf.subsurface(rect).copy()


def _make_stem_poses(
    height: int,
    width: int,
    leaves: list[dict],
    stem_color: tuple[int, int, int],
    n_poses: int = 14,
    sway_px: float = 18.0,
    curve_power: float = 1.8,
) -> list[pygame.Surface]:
    """Build sway poses for a stem plant.

    leaves: list of dicts with keys: y (0=base,1=tip), side(-1/1), length, width,
            angle (deg from stem upward), color, shape, alpha
    The plant is drawn on a surface wide enough for sway.
    """
    poses = []
    pad_x = int(sway_px + width + 30)
    surf_w = pad_x * 2
    surf_h = height + 20
    base_x = surf_w // 2
    base_y = surf_h - 6

    for p in range(n_poses):
        phase = (p / n_poses) * math.pi * 2.0
        sway = math.sin(phase) * sway_px
        s = pygame.Surface((surf_w, surf_h), pygame.SRCALPHA)

        # draw stem as segmented curve
        segs = 24
        pts = []
        for i in range(segs + 1):
            t = i / segs
            y = base_y - int(t * height)
            x = base_x + int(sway * (t ** curve_power) + math.sin(phase + t * 1.2) * sway * 0.15 * t)
            pts.append((x, y))
        if len(pts) >= 2:
            pygame.draw.lines(s, (*stem_color, 200), False, pts, 3)
            # highlight
            hi = _mix(stem_color, (180, 220, 160), 0.4)
            pygame.draw.lines(s, (*hi, 120), False, [(x + 1, y) for x, y in pts], 1)

        # draw leaves
        for leaf in leaves:
            t = _clamp(leaf["y"], 0.0, 1.0)
            ly = base_y - int(t * height)
            lx = base_x + sway * (t ** curve_power) + math.sin(phase + t * 1.2) * sway * 0.15 * t
            # local stem angle
            t2 = min(1.0, t + 0.05)
            ly2 = base_y - int(t2 * height)
            lx2 = base_x + sway * (t2 ** curve_power) + math.sin(phase + t2 * 1.2) * sway * 0.15 * t2
            stem_ang = math.degrees(math.atan2(ly2 - ly, lx2 - lx))  # points upward-ish
            side = leaf.get("side", 1)
            ang = stem_ang + side * leaf.get("angle", 45) + sway * 0.15 * side
            L = leaf["length"]
            W = leaf["width"]
            leaf_surf = leaf["sprite"]
            # rotate leaf. Leaf sprite is oriented vertically (pointing up in its own image).
            rot = pygame.transform.rotate(leaf_surf, -ang - 90)
            # position: attach leaf base near stem point
            rad = math.radians(ang)
            # anchor at leaf base (bottom-center of sprite before rotation)
            ox = lx + math.cos(rad) * (L * 0.35)
            oy = ly + math.sin(rad) * (L * 0.35)
            rect = rot.get_rect(center=(int(ox), int(oy)))
            s.blit(rot, rect)

        poses.append(_crop_surface(s))
    # normalize sizes by padding to max (so pose indexing doesn't jitter anchor)
    max_w = max(p.get_width() for p in poses)
    max_h = max(p.get_height() for p in poses)
    norm = []
    for p in poses:
        canvas = pygame.Surface((max_w, max_h), pygame.SRCALPHA)
        # bottom-center align
        x = (max_w - p.get_width()) // 2
        y = max_h - p.get_height()
        canvas.blit(p, (x, y))
        norm.append(canvas)
    return norm


def _make_ribbon_poses(
    height: int,
    width: int,
    color: tuple[int, int, int],
    n_poses: int = 14,
    sway_px: float = 28.0,
    curve_power: float = 1.6,
    tip_hook: float = 0.0,
) -> list[pygame.Surface]:
    """Build sway poses for a single ribbon leaf (vallisneria / grass)."""
    poses = []
    pad_x = int(sway_px + width + 40)
    surf_w = pad_x * 2
    surf_h = height + 20
    base_x = surf_w // 2
    base_y = surf_h - 4
    steps = 30
    for p in range(n_poses):
        phase = (p / n_poses) * math.pi * 2.0
        sway = math.sin(phase) * sway_px
        s = pygame.Surface((surf_w, surf_h), pygame.SRCALPHA)
        center_pts = []
        for i in range(steps + 1):
            t = i / steps
            y = base_y - int(t * height)
            bend = sway * (t ** curve_power)
            # tip can hook/lie over near surface
            hook = tip_hook * (t ** 3) * (0.5 + 0.5 * math.sin(phase * 0.7))
            x = base_x + bend + math.sin(phase + t * 1.5) * sway * 0.12 * t + hook
            center_pts.append((x, y, t))
        # draw as polygon ribbon
        left = []
        right = []
        for x, y, t in center_pts:
            taper = math.sin(_clamp(t, 0, 1) * math.pi) ** 0.45
            taper = max(0.15, taper)
            # tip narrower
            if t > 0.85:
                taper *= (1.0 - (t - 0.85) / 0.15) * 0.7 + 0.3
            half_w = max(1.2, width * 0.5 * taper)
            # normal-ish offset (approx vertical ribbon, so horizontal width)
            left.append((x - half_w, y))
            right.append((x + half_w, y))
        poly = left + list(reversed(right))
        if len(poly) >= 3:
            pygame.draw.polygon(s, (*color, 200), poly)
            # midrib highlight
            mid = _mix(color, (190, 230, 170), 0.45)
            pts = [(int(x), int(y)) for x, y, _ in center_pts]
            if len(pts) >= 2:
                pygame.draw.lines(s, (*mid, 110), False, pts, 2)
            # darker edges
            edge = _scale_color(color, 0.65)
            pygame.draw.lines(s, (*edge, 160), False, [(int(x), int(y)) for x, y in left], 1)
            pygame.draw.lines(s, (*edge, 160), False, [(int(x), int(y)) for x, y in right], 1)
        poses.append(_crop_surface(s))

    max_w = max(p.get_width() for p in poses)
    max_h = max(p.get_height() for p in poses)
    norm = []
    for p in poses:
        canvas = pygame.Surface((max_w, max_h), pygame.SRCALPHA)
        x = (max_w - p.get_width()) // 2
        y = max_h - p.get_height()
        canvas.blit(p, (x, y))
        norm.append(canvas)
    return norm


def _make_rosette_poses(
    radius_x: int,
    radius_y: int,
    leaf_count: int,
    leaf_w: int,
    leaf_h: int,
    color: tuple[int, int, int],
    shape: str,
    rng: random.Random,
    n_poses: int = 12,
    sway_px: float = 6.0,
    alpha: int = 225,
) -> list[pygame.Surface]:
    """Rosette plant (crypt, anubias) with leaves radiating from base."""
    poses = []
    pad = int(sway_px + leaf_w + 10)
    surf_w = radius_x * 2 + pad * 2
    surf_h = radius_y + leaf_h + pad
    base_x = surf_w // 2
    base_y = surf_h - 6

    # prebuild leaf sprites with slight variations
    leaf_sprites = []
    for i in range(leaf_count):
        c = _mix(color, _scale_color(color, 1.15), rng.uniform(-0.15, 0.15))
        c = (max(0, min(255, c[0] + rng.randint(-8, 8))),
             max(0, min(255, c[1] + rng.randint(-8, 8))),
             max(0, min(255, c[2] + rng.randint(-8, 8))))
        lw = max(6, int(leaf_w * rng.uniform(0.75, 1.15)))
        lh = max(8, int(leaf_h * rng.uniform(0.75, 1.15)))
        leaf_sprites.append(_make_leaf_sprite(lw, lh, c, shape, rng, alpha=alpha))

    # fixed leaf layout
    layout = []
    for i in range(leaf_count):
        ang = -90 + (i - (leaf_count - 1) / 2) * (80 / max(1, leaf_count - 1)) + rng.uniform(-6, 6)
        length = rng.uniform(radius_y * 0.65, radius_y)
        layout.append((ang, length, rng.uniform(0.85, 1.1)))

    for p in range(n_poses):
        phase = (p / n_poses) * math.pi * 2.0
        sway = math.sin(phase) * sway_px
        s = pygame.Surface((surf_w, surf_h), pygame.SRCALPHA)
        for (ang, length, sc), leaf_surf in zip(layout, leaf_sprites):
            a = ang + sway * 0.8 + math.sin(phase + ang * 0.02) * 1.5
            ls = leaf_surf
            if abs(sc - 1.0) > 0.05:
                ls = pygame.transform.smoothscale(ls, (max(2, int(ls.get_width() * sc)), max(2, int(ls.get_height() * sc))))
            rot = pygame.transform.rotate(ls, -a - 90)
            rad = math.radians(a)
            ox = base_x + math.cos(rad) * length * 0.45 + sway * 0.3
            oy = base_y + math.sin(rad) * length * 0.45
            rect = rot.get_rect(center=(int(ox), int(oy)))
            s.blit(rot, rect)
        # small crown/base
        pygame.draw.ellipse(s, (*_scale_color(color, 0.5), 180),
                            (base_x - 6, base_y - 4, 12, 8))
        poses.append(_crop_surface(s))

    max_w = max(p.get_width() for p in poses)
    max_h = max(p.get_height() for p in poses)
    norm = []
    for p in poses:
        canvas = pygame.Surface((max_w, max_h), pygame.SRCALPHA)
        x = (max_w - p.get_width()) // 2
        y = max_h - p.get_height()
        canvas.blit(p, (x, y))
        norm.append(canvas)
    return norm


def _make_floating_poses(
    radius: int,
    rng: random.Random,
    n_poses: int = 10,
) -> list[pygame.Surface]:
    """Floating plant patch (frogbit/salvinia) with dangling roots."""
    poses = []
    pad = 20
    root_len = rng.randint(25, 55)
    surf_w = radius * 2 + pad * 2
    surf_h = radius + root_len + pad + 10
    cx = surf_w // 2
    top_y = pad + radius // 2

    # leaf pads
    pads = []
    for _ in range(rng.randint(4, 7)):
        px = rng.randint(-radius, radius)
        py = rng.randint(-radius // 3, radius // 3)
        pw = rng.randint(8, 16)
        ph = rng.randint(6, 12)
        col = _mix((55, 130, 55), (90, 170, 70), rng.uniform(0, 1))
        pads.append((px, py, pw, ph, col))

    roots = []
    for _ in range(rng.randint(5, 10)):
        rx = rng.randint(-radius + 6, radius - 6)
        rl = rng.randint(int(root_len * 0.5), root_len)
        roots.append((rx, rl, rng.uniform(-0.4, 0.4)))

    for p in range(n_poses):
        phase = (p / n_poses) * math.pi * 2.0
        s = pygame.Surface((surf_w, surf_h), pygame.SRCALPHA)
        # roots
        for rx, rl, bias in roots:
            pts = []
            segs = 8
            for i in range(segs + 1):
                t = i / segs
                y = top_y + 6 + int(t * rl)
                x = cx + rx + int(math.sin(phase + t * 2.0 + bias) * 4 * t) + int(bias * 10 * t)
                pts.append((x, y))
            if len(pts) >= 2:
                pygame.draw.lines(s, (70, 55, 40, 160), False, pts, 2)
                # fine root hairs
                for i in range(2, segs, 2):
                    x, y = pts[i]
                    pygame.draw.line(s, (80, 65, 45, 120), (x, y), (x - 3, y + 4), 1)
                    pygame.draw.line(s, (80, 65, 45, 120), (x, y), (x + 3, y + 4), 1)
        # pads
        for px, py, pw, ph, col in pads:
            wobble = int(math.sin(phase + px * 0.1) * 1.5)
            rect = pygame.Rect(cx + px - pw + wobble, top_y + py - ph, pw * 2, ph * 2)
            pygame.draw.ellipse(s, (*col, 230), rect)
            # lighter center/vein
            pygame.draw.line(s, (*_mix(col, (180, 220, 140), 0.5), 160),
                             (rect.centerx - pw // 2, rect.centery), (rect.centerx + pw // 2, rect.centery), 1)
            pygame.draw.ellipse(s, (*_scale_color(col, 0.7), 200), rect, 1)
        poses.append(_crop_surface(s))

    max_w = max(p.get_width() for p in poses)
    max_h = max(p.get_height() for p in poses)
    norm = []
    for p in poses:
        canvas = pygame.Surface((max_w, max_h), pygame.SRCALPHA)
        x = (max_w - p.get_width()) // 2
        # top-anchored for floating (anchor_y will be water surface)
        canvas.blit(p, (x, 0))
        norm.append(canvas)
    return norm


def _carpet_poses(height: int, width: int, color: tuple[int, int, int], rng: random.Random,
                  n_poses: int = 10) -> list[pygame.Surface]:
    """Small grass clump for carpet."""
    poses = []
    blades = []
    for _ in range(rng.randint(5, 10)):
        blades.append((rng.uniform(-width * 0.4, width * 0.4), rng.uniform(height * 0.6, height), rng.uniform(-0.4, 0.4)))
    pad = 10
    surf_w = width + pad * 2
    surf_h = height + pad
    base_x = surf_w // 2
    base_y = surf_h - 2
    for p in range(n_poses):
        phase = (p / n_poses) * math.pi * 2.0
        s = pygame.Surface((surf_w, surf_h), pygame.SRCALPHA)
        for bx, bh, bias in blades:
            sway = math.sin(phase + bias * 2) * (2.5 + bh * 0.08)
            pts = []
            for i in range(6):
                t = i / 5
                x = base_x + bx + sway * (t ** 1.7)
                y = base_y - int(t * bh)
                pts.append((int(x), int(y)))
            col = _mix(color, _scale_color(color, 1.2), abs(bias))
            if len(pts) >= 2:
                pygame.draw.lines(s, (*col, 210), False, pts, 2)
        poses.append(_crop_surface(s))
    max_w = max(p.get_width() for p in poses)
    max_h = max(p.get_height() for p in poses)
    norm = []
    for p in poses:
        canvas = pygame.Surface((max_w, max_h), pygame.SRCALPHA)
        canvas.blit(p, ((max_w - p.get_width()) // 2, max_h - p.get_height()))
        norm.append(canvas)
    return norm


def _emersed_bush_poses(width: int, height: int, leaf_color: tuple[int, int, int],
                        accent: tuple[int, int, int], rng: random.Random,
                        n_poses: int = 8, shape: str = "oval") -> list[pygame.Surface]:
    """Small emersed bush/fern cluster."""
    poses = []
    pad = 12
    surf_w = width + pad * 2
    surf_h = height + pad
    base_x = surf_w // 2
    base_y = surf_h - 2
    leaves = []
    n = rng.randint(7, 14)
    for _ in range(n):
        ang = rng.uniform(-80, -100) + rng.uniform(-55, 55)
        length = rng.uniform(height * 0.35, height * 0.85)
        lw = rng.randint(max(4, width // 8), max(6, width // 4))
        lh = rng.randint(max(6, int(length * 0.35)), max(8, int(length * 0.7)))
        col = _mix(leaf_color, accent, rng.uniform(0.0, 0.35))
        col = (max(0, min(255, col[0] + rng.randint(-10, 10))),
               max(0, min(255, col[1] + rng.randint(-10, 10))),
               max(0, min(255, col[2] + rng.randint(-10, 10))))
        leaves.append((ang, length, lw, lh, col))
    for p in range(n_poses):
        phase = (p / n_poses) * math.pi * 2.0
        s = pygame.Surface((surf_w, surf_h), pygame.SRCALPHA)
        for ang, length, lw, lh, col in leaves:
            a = ang + math.sin(phase + ang * 0.03) * 1.5
            leaf = _make_leaf_sprite(lw, lh, col, shape, rng, alpha=235)
            rot = pygame.transform.rotate(leaf, -a - 90)
            rad = math.radians(a)
            ox = base_x + math.cos(rad) * length * 0.45
            oy = base_y + math.sin(rad) * length * 0.45
            rect = rot.get_rect(center=(int(ox), int(oy)))
            s.blit(rot, rect)
        # small stem/base
        pygame.draw.line(s, (60, 45, 30, 180), (base_x, base_y), (base_x, base_y - int(height * 0.2)), 2)
        poses.append(_crop_surface(s))
    max_w = max(p.get_width() for p in poses)
    max_h = max(p.get_height() for p in poses)
    norm = []
    for p in poses:
        canvas = pygame.Surface((max_w, max_h), pygame.SRCALPHA)
        canvas.blit(p, ((max_w - p.get_width()) // 2, max_h - p.get_height()))
        norm.append(canvas)
    return norm


def _pothos_poses(length: int, rng: random.Random, n_poses: int = 10) -> list[pygame.Surface]:
    """Trailing pothos vine with heart-ish leaves."""
    poses = []
    pad = 30
    surf_w = 120 + pad * 2
    surf_h = length + 60
    base_x = surf_w // 2
    base_y = 10
    nodes = []
    for i in range(7):
        t = i / 6
        nodes.append({
            "t": t,
            "side": 1 if i % 2 == 0 else -1,
            "leaf_size": rng.randint(10, 18),
            "hang": length * t,
            "jitter": rng.uniform(-8, 8),
        })
    for p in range(n_poses):
        phase = (p / n_poses) * math.pi * 2.0
        s = pygame.Surface((surf_w, surf_h), pygame.SRCALPHA)
        pts = []
        for i, node in enumerate(nodes):
            t = node["t"]
            sway = math.sin(phase + t * 2.0) * (4 + t * 10)
            x = base_x + node["jitter"] + sway + t * 18
            y = base_y + int(node["hang"])
            pts.append((int(x), int(y)))
        if len(pts) >= 2:
            pygame.draw.lines(s, (70, 95, 45, 200), False, pts, 3)
        for i, node in enumerate(nodes):
            x, y = pts[i]
            col = _mix((55, 120, 50), (95, 170, 70), rng.uniform(0, 0.4))
            sz = node["leaf_size"]
            leaf = _make_leaf_sprite(sz, int(sz * 1.2), col, "oval", rng, alpha=235)
            ang = -90 + node["side"] * 25 + math.sin(phase + node["t"] * 2) * 3
            rot = pygame.transform.rotate(leaf, -ang - 90)
            rect = rot.get_rect(center=(x + node["side"] * sz // 3, y))
            s.blit(rot, rect)
        poses.append(_crop_surface(s))
    max_w = max(p.get_width() for p in poses)
    max_h = max(p.get_height() for p in poses)
    norm = []
    for p in poses:
        canvas = pygame.Surface((max_w, max_h), pygame.SRCALPHA)
        canvas.blit(p, ((max_w - p.get_width()) // 2, 0))
        norm.append(canvas)
    return norm


def build(world) -> Module:
    rng = random.Random(world.seed + 4242)
    back: list[PlantCluster] = []
    front: list[PlantCluster] = []
    terrain = world.terrain

    # --- Background tall stem plants (right side x 1050-1270) ---
    stem_positions = [1065, 1100, 1135, 1175, 1215, 1250]
    for i, x in enumerate(stem_positions):
        floor = terrain.floor_y(x)
        height = int(_clamp(floor - C.WATER_TOP - rng.randint(10, 40), 260, 410))
        kind = "rotala" if i % 2 == 0 else "limno"
        if kind == "rotala":
            # Rotala: fine leaves, pink-red tops
            leaves = []
            n_leaves = rng.randint(18, 28)
            for j in range(n_leaves):
                t = (j + 1) / (n_leaves + 1)
                side = 1 if j % 2 == 0 else -1
                topness = _clamp((t - 0.5) * 2.0, 0.0, 1.0)
                col = _mix((55, 120, 55), (180, 70, 80), topness * 0.85)
                col = _mix(col, (90, 160, 70), (1 - topness) * 0.3)
                L = rng.randint(10, 18)
                W = rng.randint(4, 7)
                sprite = _make_leaf_sprite(W, L, col, "oval", rng, alpha=210)
                leaves.append({"y": t, "side": side, "length": L, "width": W, "angle": rng.uniform(25, 55),
                               "sprite": sprite})
            poses = _make_stem_poses(height, 20, leaves, (90, 70, 55), n_poses=14,
                                     sway_px=rng.uniform(10, 18), curve_power=1.9)
        else:
            # Limnophila: feathery light green
            leaves = []
            n_leaves = rng.randint(14, 22)
            for j in range(n_leaves):
                t = (j + 1) / (n_leaves + 1)
                side = 1 if j % 2 == 0 else -1
                col = _mix((70, 150, 65), (120, 200, 100), rng.uniform(0, 0.5))
                L = rng.randint(16, 26)
                W = rng.randint(8, 14)
                sprite = _make_leaf_sprite(W, L, col, "feathery", rng, alpha=200)
                leaves.append({"y": t, "side": side, "length": L, "width": W, "angle": rng.uniform(35, 65),
                               "sprite": sprite})
            poses = _make_stem_poses(height, 26, leaves, (75, 110, 55), n_poses=14,
                                     sway_px=rng.uniform(12, 20), curve_power=1.7)
        # Depth tint: back plants slightly darker/bluer
        tint = 0.45 + (x - 1050) / 500 * 0.15
        # apply tint by blending surfaces (cheap at build time)
        tinted = []
        for s in poses:
            ss = s.copy()
            overlay = pygame.Surface(ss.get_size(), pygame.SRCALPHA)
            overlay.fill((40, 60, 90, int(35 * tint)))
            ss.blit(overlay, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            # manual darken pass via fill multiply approximation: use a second pass
            dark = pygame.Surface(ss.get_size(), pygame.SRCALPHA)
            dark.fill((int(255 * (1 - 0.12 * tint)), int(255 * (1 - 0.10 * tint)), int(255 * (1 - 0.04 * tint)), 255))
            ss.blit(dark, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            tinted.append(ss)
        poses = tinted

        back.append(PlantCluster(
            poses=poses, anchor_x=x, anchor_y=floor,
            base_phase=rng.uniform(0, math.tau), sway_speed=rng.uniform(0.35, 0.55),
            sway_amp=1.0, current_scale=0.7, y_for_current=C.WATER_TOP + 60,
            kind="underwater",
        ))

    # --- Vallisneria (x 700-900, back) ---
    for i in range(7):
        x = 715 + i * 28 + rng.randint(-6, 6)
        floor = terrain.floor_y(x)
        height = int(_clamp(floor - C.WATER_TOP - rng.randint(-10, 20), 300, 430))
        color = _depth_tint(_mix((55, 125, 45), (85, 160, 60), rng.uniform(0, 1)), 0.35)
        poses = _make_ribbon_poses(
            height=height, width=rng.randint(7, 11), color=color, n_poses=16,
            sway_px=rng.uniform(22, 38), curve_power=1.5,
            tip_hook=rng.uniform(18, 45),
        )
        back.append(PlantCluster(
            poses=poses, anchor_x=x, anchor_y=floor,
            base_phase=rng.uniform(0, math.tau), sway_speed=rng.uniform(0.30, 0.50),
            sway_amp=1.0, current_scale=1.0, y_for_current=C.WATER_TOP + 40,
            kind="underwater",
        ))

    # --- Cryptocoryne wendtii rosettes around x 820 and 1180 ---
    for center_x in (815, 835, 1175, 1195):
        floor = terrain.floor_y(center_x)
        color = _mix((75, 85, 45), (120, 90, 55), rng.uniform(0.2, 0.7))
        poses = _make_rosette_poses(
            radius_x=rng.randint(22, 32), radius_y=rng.randint(28, 45),
            leaf_count=rng.randint(6, 9), leaf_w=rng.randint(10, 16), leaf_h=rng.randint(26, 42),
            color=color, shape="oval", rng=rng, n_poses=12, sway_px=rng.uniform(3, 6), alpha=220,
        )
        # tint darker for depth
        tinted = []
        for s in poses:
            ss = s.copy()
            dark = pygame.Surface(ss.get_size(), pygame.SRCALPHA)
            dark.fill((225, 225, 235, 255))
            ss.blit(dark, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            tinted.append(ss)
        back.append(PlantCluster(
            poses=tinted, anchor_x=center_x + rng.randint(-8, 8), anchor_y=floor - 1,
            base_phase=rng.uniform(0, math.tau), sway_speed=rng.uniform(0.25, 0.45),
            sway_amp=1.0, current_scale=0.5, y_for_current=floor - 40,
            kind="underwater",
        ))

    # --- Java fern on the driftwood (PLANTS_BACK) ---
    java_fern_spots = [(690, 405), (745, 455), (785, 515), (640, 355)]
    for (x, y) in java_fern_spots:
        # anchor to driftwood surface approximately: place a bit above the given point
        color = _mix((35, 85, 45), (55, 110, 55), rng.uniform(0, 1))
        poses = _make_rosette_poses(
            radius_x=rng.randint(18, 28), radius_y=rng.randint(30, 48),
            leaf_count=rng.randint(5, 8), leaf_w=rng.randint(8, 13), leaf_h=rng.randint(28, 44),
            color=color, shape="fern", rng=rng, n_poses=12, sway_px=rng.uniform(3, 6), alpha=230,
        )
        back.append(PlantCluster(
            poses=poses, anchor_x=x + rng.randint(-5, 5), anchor_y=y,
            base_phase=rng.uniform(0, math.tau), sway_speed=rng.uniform(0.25, 0.4),
            sway_amp=1.0, current_scale=0.4, y_for_current=y - 20,
            kind="underwater",
        ))

    # --- Anubias nana on rocks and driftwood (PLANTS_FRONT) ---
    anubias_spots = [
        (930, 600), (975, 602), (1125, 632), (1145, 634), (560, 292), (620, 335),
    ]
    for (x, y) in anubias_spots:
        color = _mix((30, 75, 42), (50, 105, 50), rng.uniform(0, 1))
        poses = _make_rosette_poses(
            radius_x=rng.randint(16, 26), radius_y=rng.randint(18, 30),
            leaf_count=rng.randint(4, 7), leaf_w=rng.randint(12, 20), leaf_h=rng.randint(16, 28),
            color=color, shape="oval", rng=rng, n_poses=10, sway_px=rng.uniform(1.5, 3.5), alpha=235,
        )
        front.append(PlantCluster(
            poses=poses, anchor_x=x + rng.randint(-4, 4), anchor_y=y,
            base_phase=rng.uniform(0, math.tau), sway_speed=rng.uniform(0.2, 0.35),
            sway_amp=1.0, current_scale=0.25, y_for_current=y - 10,
            kind="underwater",
        ))

    # --- Carpet: dwarf hairgrass / Monte Carlo along front of sand (x 660-1280) ---
    x = 670
    while x < 1275:
        gap = rng.random() < 0.18
        if gap:
            x += rng.randint(18, 45)
            continue
        floor = terrain.floor_y(x)
        h = rng.randint(10, 22)
        w = rng.randint(10, 20)
        # mix hairgrass (thin bright) and monte carlo (rounder darker)
        if rng.random() < 0.55:
            col = _mix((60, 140, 55), (90, 185, 75), rng.uniform(0, 1))
            poses = _carpet_poses(h, w, col, rng, n_poses=10)
        else:
            # monte carlo: tiny round leaves on short stems
            poses = _make_rosette_poses(
                radius_x=rng.randint(6, 10), radius_y=rng.randint(8, 16),
                leaf_count=rng.randint(4, 7), leaf_w=rng.randint(4, 7), leaf_h=rng.randint(4, 7),
                color=_mix((50, 135, 60), (80, 170, 70), rng.uniform(0, 1)),
                shape="oval", rng=rng, n_poses=8, sway_px=1.5, alpha=220,
            )
        front.append(PlantCluster(
            poses=poses, anchor_x=x + rng.randint(-2, 2), anchor_y=floor + 1,
            base_phase=rng.uniform(0, math.tau), sway_speed=rng.uniform(0.4, 0.8),
            sway_amp=0.5, current_scale=0.6, y_for_current=floor - 10,
            kind="underwater",
        ))
        x += rng.randint(10, 22)

    # --- Floating plants on surface (x 850-1200) ---
    for fx in (880, 940, 1015, 1090, 1155):
        if fx > 1185:
            continue
        poses = _make_floating_poses(radius=rng.randint(18, 30), rng=rng, n_poses=10)
        front.append(PlantCluster(
            poses=poses, anchor_x=fx + rng.randint(-10, 10), anchor_y=C.WATER_TOP,
            base_phase=rng.uniform(0, math.tau), sway_speed=rng.uniform(0.15, 0.3),
            sway_amp=0.2, current_scale=0.2, y_for_current=C.WATER_TOP + 10,
            kind="floating", drift_amp=rng.uniform(2.0, 5.0), drift_speed=rng.uniform(0.08, 0.16),
        ))

    # --- Emersed plants on land above water (PLANTS_FRONT) ---
    # helper to place on land surface
    def land_anchor(x: int) -> tuple[float, float] | None:
        y = terrain.top_y(x)
        if y >= C.WATER_TOP - 5:
            return None
        return (x, y)

    # Ferns (small Asplenium / Nephrolepis)
    for fx, fh, fw in [(90, 70, 70), (170, 60, 60), (260, 55, 65), (340, 50, 55)]:
        a = land_anchor(fx)
        if not a:
            continue
        poses = _emersed_bush_poses(fw, fh, (45, 110, 45), (80, 160, 60), rng, n_poses=8, shape="fern")
        front.append(PlantCluster(
            poses=poses, anchor_x=a[0], anchor_y=a[1] + 4,
            base_phase=rng.uniform(0, math.tau), sway_speed=rng.uniform(0.12, 0.2),
            sway_amp=0.2, current_scale=0.0, y_for_current=a[1], kind="emersed",
        ))

    # Fittonia (nerve plant: green with pink/white veins)
    for fx, fh, fw in [(220, 34, 46), (300, 30, 42), (150, 28, 38)]:
        a = land_anchor(fx)
        if not a:
            continue
        base_col = (45, 110, 55)
        poses = _emersed_bush_poses(fw, fh, base_col, (70, 140, 70), rng, n_poses=8, shape="heart")
        front.append(PlantCluster(
            poses=poses, anchor_x=a[0] + rng.randint(-8, 8), anchor_y=a[1] + 5,
            base_phase=rng.uniform(0, math.tau), sway_speed=rng.uniform(0.1, 0.18),
            sway_amp=0.1, current_scale=0.0, y_for_current=a[1], kind="emersed",
        ))

    # Small bromeliad near the top
    for fx in (120, 200):
        a = land_anchor(fx)
        if not a:
            continue
        poses = _make_rosette_poses(
            radius_x=22, radius_y=28, leaf_count=9, leaf_w=10, leaf_h=24,
            color=_mix((60, 120, 50), (120, 80, 60), 0.35), shape="thin", rng=rng,
            n_poses=8, sway_px=1.0, alpha=230,
        )
        front.append(PlantCluster(
            poses=poses, anchor_x=a[0], anchor_y=a[1] + 6,
            base_phase=rng.uniform(0, math.tau), sway_speed=rng.uniform(0.08, 0.14),
            sway_amp=0.1, current_scale=0.0, y_for_current=a[1], kind="emersed",
        ))

    # Pilea (small round leaves)
    for fx in (280, 360, 130):
        a = land_anchor(fx)
        if not a:
            continue
        poses = _emersed_bush_poses(34, 30, (60, 140, 65), (90, 175, 80), rng, n_poses=8, shape="oval")
        front.append(PlantCluster(
            poses=poses, anchor_x=a[0] + rng.randint(-5, 5), anchor_y=a[1] + 4,
            base_phase=rng.uniform(0, math.tau), sway_speed=rng.uniform(0.1, 0.18),
            sway_amp=0.1, current_scale=0.0, y_for_current=a[1], kind="emersed",
        ))

    # Pothos vine trailing down the rock into the water near x 470-560
    vine_x = 500
    vine_y = terrain.top_y(430) + 2  # anchor on land near waterfall/ledge area
    if vine_y < C.WATER_TOP:
        vine_y = 170
    poses = _pothos_poses(length=220, rng=rng, n_poses=10)
    front.append(PlantCluster(
        poses=poses, anchor_x=vine_x, anchor_y=vine_y + 10,
        base_phase=rng.uniform(0, math.tau), sway_speed=rng.uniform(0.15, 0.25),
        sway_amp=0.3, current_scale=0.15, y_for_current=C.WATER_TOP + 60,
        kind="hanging",  # lower part hangs into water so it should sway
        drift_amp=0.0, drift_speed=0.0,
    ))
    # a second smaller vine
    poses2 = _pothos_poses(length=160, rng=rng, n_poses=10)
    front.append(PlantCluster(
        poses=poses2, anchor_x=535, anchor_y=185,
        base_phase=rng.uniform(0, math.tau), sway_speed=rng.uniform(0.15, 0.25),
        sway_amp=0.3, current_scale=0.12, y_for_current=C.WATER_TOP + 40,
        kind="hanging",
    ))

    return Module(layers=[PlantsLayer(Z.PLANTS_BACK, back), PlantsLayer(Z.PLANTS_FRONT, front)])
