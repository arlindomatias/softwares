"""Procedural painting of the five fish species (side view, facing right).

Each species is described by two outline curves, a flank painter and its fins.
The shared code adds the volume shading, scales, gill cover, eye and mouth.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

import numpy as np
import pygame

from aquarium.core.species import Species

from .paint import Canvas, Noise, Point, bbox, blend, curve, resample, smoothstep, spline

TAU = 2.0 * math.pi


@dataclass(frozen=True)
class Anatomy:
    """Outline and head layout of one fish, in body lengths."""

    top: tuple[Point, ...]
    bottom: tuple[Point, ...]
    eye: Point
    eye_r: float
    iris: tuple[int, int, int]
    gill: float                  # u of the rear edge of the gill cover
    mouth: tuple[Point, Point]   # lip line, from snout tip backwards
    scale_size: float = 0.040
    scale_strength: float = 0.09
    amp: float = 0.022           # vertical bend at the tail tip
    gloss: float = 0.30
    extent: tuple[float, float] = (1.76, 0.82)
    waves: float = 2.6           # body wave number, rad per length (eel-like species: more)
    shorten: float = 0.22        # apparent shortening while the tail beats toward the viewer


ANATOMY: dict[str, Anatomy] = {
    "neon_tetra": Anatomy(
        top=((0, -0.047), (0.10, -0.052), (0.27, -0.088), (0.46, -0.128), (0.62, -0.137),
             (0.77, -0.118), (0.89, -0.084), (0.955, -0.052), (0.99, -0.026), (1.0, -0.004)),
        bottom=((0, 0.043), (0.10, 0.052), (0.27, 0.086), (0.46, 0.134), (0.62, 0.142),
                (0.77, 0.115), (0.89, 0.074), (0.955, 0.043), (0.99, 0.022), (1.0, 0.004)),
        eye=(0.872, -0.022), eye_r=0.056, iris=(150, 186, 196), gill=0.775,
        mouth=((1.0, -0.006), (0.935, 0.012)), scale_size=0.036, scale_strength=0.06,
        gloss=0.34, extent=(1.70, 0.70),
    ),
    "harlequin_rasbora": Anatomy(
        top=((0, -0.058), (0.10, -0.068), (0.26, -0.118), (0.43, -0.178), (0.56, -0.196),
             (0.71, -0.164), (0.85, -0.105), (0.945, -0.060), (0.988, -0.028), (1.0, -0.002)),
        bottom=((0, 0.052), (0.10, 0.062), (0.26, 0.104), (0.43, 0.170), (0.58, 0.190),
                (0.73, 0.162), (0.87, 0.098), (0.95, 0.055), (0.988, 0.028), (1.0, 0.008)),
        eye=(0.858, -0.030), eye_r=0.063, iris=(196, 132, 96), gill=0.755,
        mouth=((1.0, 0.000), (0.93, 0.022)), scale_size=0.046, scale_strength=0.11,
    ),
    "panda_cory": Anatomy(
        top=((0, -0.072), (0.12, -0.082), (0.30, -0.138), (0.50, -0.228), (0.62, -0.252),
             (0.75, -0.214), (0.87, -0.132), (0.945, -0.052), (0.985, 0.018), (1.0, 0.068)),
        bottom=((0, 0.068), (0.12, 0.082), (0.30, 0.128), (0.50, 0.150), (0.70, 0.156),
                (0.84, 0.152), (0.93, 0.140), (0.975, 0.122), (1.0, 0.086)),
        eye=(0.832, -0.082), eye_r=0.053, iris=(172, 150, 92), gill=0.705,
        mouth=((0.995, 0.098), (0.95, 0.132)), scale_strength=0.02, amp=0.018,
        gloss=0.30, extent=(1.76, 1.10),
    ),
    "otocinclus": Anatomy(
        top=((0, -0.036), (0.15, -0.044), (0.35, -0.070), (0.55, -0.102), (0.68, -0.116),
             (0.80, -0.104), (0.90, -0.072), (0.96, -0.038), (0.99, -0.010), (1.0, 0.018)),
        bottom=((0, 0.034), (0.20, 0.044), (0.40, 0.072), (0.60, 0.093), (0.80, 0.092),
                (0.92, 0.074), (0.98, 0.054), (1.0, 0.032)),
        eye=(0.855, -0.047), eye_r=0.037, iris=(168, 140, 92), gill=0.745,
        mouth=((0.985, 0.052), (0.93, 0.070)), scale_strength=0.04, amp=0.016,
        gloss=0.20, extent=(1.70, 0.70),
    ),
    "honey_gourami": Anatomy(
        top=((0, -0.082), (0.10, -0.108), (0.30, -0.186), (0.50, -0.222), (0.65, -0.205),
             (0.80, -0.140), (0.90, -0.088), (0.96, -0.062), (1.0, -0.034)),
        bottom=((0, 0.082), (0.10, 0.108), (0.30, 0.190), (0.50, 0.220), (0.65, 0.196),
                (0.80, 0.122), (0.90, 0.064), (0.96, 0.028), (1.0, -0.014)),
        eye=(0.862, -0.062), eye_r=0.050, iris=(214, 112, 58), gill=0.735,
        mouth=((1.0, -0.034), (0.945, -0.006)), scale_size=0.042, scale_strength=0.10,
        amp=0.014, gloss=0.20, extent=(1.76, 1.04),
    ),
}


def rgbf(c: tuple[int, int, int]) -> np.ndarray:
    return np.array(c, dtype=np.float32)


class _Painter:
    """One frame of one fish."""

    def __init__(self, sp: Species, frame: int, n_frames: int,
                 out_len: float, ss: int, noise: Noise, variant: int = 0) -> None:
        self.sp, self.an = sp, ANATOMY.get(sp.id) or ANATOMY["neon_tetra"]
        self.variant = variant
        self.noise = noise
        self.phase = TAU * frame / n_frames
        self.see: np.ndarray | float = 1.0   # flank opacity (set by the painter of see-through fish)
        ph, amp = self.phase, self.an.amp

        def wave(u: np.ndarray) -> np.ndarray:
            k = np.clip(1.0 - u, 0.0, 1.45)
            return (amp * k * k * np.sin(ph - self.an.waves * k)).astype(np.float32)

        fore = 1.0 - self.an.shorten * math.sin(ph - 2.6) ** 2
        self.c = Canvas(out_len, ss, self.an.extent, wave, fore)

    # ------------------------------------------------------------------ fins
    def top(self, u: float, inset: float = 0.012) -> Point:
        return (u, float(curve(self.an.top, np.array([u]))[0]) + inset)

    def bot(self, u: float, inset: float = 0.012) -> Point:
        return (u, float(curve(self.an.bottom, np.array([u]))[0]) - inset)

    def fin(self, base: list[Point], edge: list[Point], color, alpha: float,
            rays: int = 9, tip=None, ray_alpha: float = 0.28, ray_color=None,
            flutter: float = 0.012) -> np.ndarray:
        """Translucent membrane between ``base`` and ``edge`` with fine rays.

        Both polylines run in the same direction. Returns the membrane mask.
        """
        c = self.c
        n = len(edge)
        edge = [(u + flutter * 0.6 * math.sin(self.phase - 2.0 + i * 0.9) * math.sin(math.pi * i / max(1, n - 1)),
                 y + flutter * math.sin(self.phase - 1.0 + i * 1.3) * math.sin(math.pi * i / max(1, n - 1)))
                for i, (u, y) in enumerate(edge)]
        smooth = spline(edge)
        mask = c.poly(list(base) + smooth[::-1])
        bu = sum(p[0] for p in base) / len(base)
        by = sum(p[1] for p in base) / len(base)
        reach = max(math.hypot(u - bu, y - by) for u, y in edge)
        box = bbox(mask)
        if box is None:
            return mask
        m = mask[box]
        t = np.clip(np.hypot(c.U[box] - bu, c.Y[box] - by) / reach, 0.0, 1.0)
        col = np.broadcast_to(rgbf(color), (*t.shape, 3))
        if tip is not None:
            col = blend(col, tip, smoothstep(0.45, 0.95, t))
        c.over(col, m * alpha * (1.12 - 0.42 * t), box)
        a_pts, b_pts = resample(base, rays), resample(smooth, rays)
        ray = c.lines([[a, b] for a, b in zip(a_pts, b_pts)], 0.0050)[box] * m
        rc = col * 0.68 if ray_color is None else rgbf(ray_color)
        c.over(rc, ray * ray_alpha * (1.0 - 0.45 * t), box)
        c.over(col * 0.80, c.lines([smooth], 0.0045)[box] * ray_alpha * 0.55, box)
        return mask

    def forked_tail(self, color, alpha: float, reach: float, spread: float,
                    notch: float, **kw) -> np.ndarray:
        r0, r1 = self.top(0.035, 0.008), self.bot(0.035, 0.008)
        base = [r0, (0.02, 0.0), r1]
        edge = [r0, (-0.08, -spread * 0.72), (-reach, -spread), (-reach, -spread),
                (-reach * 0.70, -spread * 0.42), (-notch, 0.0), (-reach * 0.70, spread * 0.42),
                (-reach, spread), (-reach, spread), (-0.08, spread * 0.72), r1]
        mask = self.fin(base, edge, color, alpha, rays=15, flutter=0.008, **kw)
        c = self.c
        root = c.ellipse((-0.005, 0.0), 0.085, spread * 0.45, 1.1)
        c.over(np.array(color, dtype=np.float32) * 0.86, root * mask * 0.45)
        return mask

    def pectoral(self, root: Point, length: float, color, alpha: float, angle: float = 0.35,
                 tip=None) -> None:
        """Small paddle fin on the near side, sculling with the frame."""
        a = angle + 0.28 * math.sin(self.phase * 1.0 + 0.6)
        u0, y0 = root
        def at(d: float, da: float) -> Point:
            return (u0 - d * math.cos(a + da), y0 + d * math.sin(a + da))
        base = [(u0 + 0.004, y0 - 0.018), (u0 - 0.004, y0 + 0.018)]
        edge = [base[0], at(length * 0.72, -0.34), at(length, -0.05), at(length * 0.80, 0.34), base[1]]
        self.fin(base, edge, color, alpha, rays=6, tip=tip, ray_alpha=0.34, flutter=0.004)

    # ------------------------------------------------------------------ body
    def body(self, paint: Callable[["_Painter", np.ndarray, np.ndarray], np.ndarray]) -> None:
        c, an = self.c, self.an
        u_col = c.U[0]
        top = curve(an.top, u_col)
        bot = curve(an.bottom, u_col)
        mid = (top + bot) * 0.5
        half = np.maximum((bot - top) * 0.5, 1e-4)
        inside = (u_col >= -0.045) & (u_col <= 1.0)
        cols = np.nonzero(inside)[0]
        wave_y = c.wave(u_col)[cols]
        lo = int(((top[cols] + wave_y).min()) * c.L + c.h / 2) - 2
        hi = int(((bot[cols] + wave_y).max()) * c.L + c.h / 2) + 3
        box = (slice(max(0, lo), min(c.h, hi)), slice(int(cols[0]), int(cols[-1]) + 1))
        U, Y = c.U[box], c.Y[box]
        mid, half = mid[box[1]], half[box[1]]
        V = (Y - mid[None, :]) / half[None, :]
        aa = 1.0 / (half[None, :] * c.L)
        mask = np.clip((1.0 - np.abs(V)) / aa + 0.5, 0.0, 1.0)
        mask *= smoothstep(-0.045, 0.040, U)  # the peduncle melts into the tail fin
        self.V, self.box = V, box
        self.mask = np.zeros((c.h, c.w), dtype=np.float32)
        self.mask[box] = mask

        col = paint(self, U, Y).astype(np.float32)

        # Volume: light from the lamp above, falling off toward the silhouette.
        v = np.clip(V, -1.0, 1.0)
        nz = np.sqrt(np.maximum(0.0, 1.0 - v * v))
        lit = 0.66 + 0.42 * np.clip(0.70 * nz - 0.50 * v + 0.10, 0.0, 1.0)
        lit *= 1.0 - 0.16 * smoothstep(0.80, 1.0, np.abs(v))
        lit *= 1.0 - 0.10 * smoothstep(0.90, 1.0, U)
        col = col * lit[..., None]

        # Overlapping scales as a staggered lattice, fading at back and belly.
        if an.scale_strength > 0:
            s = an.scale_size
            row = Y / (s * 0.72)
            odd = np.floor(row) % 2
            fx = (U / s + odd * 0.5) % 1.0 - 0.5
            fy = row % 1.0 - 0.5
            d = np.hypot(fx + 0.22, fy)
            arc = np.exp(-((d - 0.55) / 0.16) ** 2)
            glint = self.noise(U, Y, 26.0, 3)
            env = nz * smoothstep(0.03, 0.14, U) * smoothstep(an.gill + 0.02, an.gill - 0.05, U)
            col *= 1.0 + (an.scale_strength * env * (0.45 - 1.5 * arc + (glint - 0.5) * 1.8))[..., None]

        # Fine mottling so no area is flat.
        col *= (1.0 + (self.noise(U, Y, 38.0, 7) - 0.5) * 0.13)[..., None]

        # Wet specular band along the upper flank and a faint belly bounce.
        env = smoothstep(0.06, 0.30, U) * smoothstep(0.99, 0.80, U)
        spec = np.exp(-((v + 0.46) / 0.17) ** 2) * env * (0.35 + 0.9 * self.noise(U, Y, 14.0, 2))
        col = blend(col, (236, 244, 246), np.clip(spec * an.gloss, 0, 1))
        rim = np.exp(-((v + 0.93) / 0.07) ** 2) * env
        col = blend(col, (214, 224, 214), rim * 0.30)
        bounce = np.exp(-((v - 0.90) / 0.09) ** 2) * env
        col = blend(col, (190, 208, 204), bounce * 0.20)

        # Gill cover: a curved shadow with a thin glint in front of it.
        gu = an.gill + 0.055 * v * v - 0.020 * v
        span = smoothstep(0.98, 0.62, np.abs(v + 0.06))
        col *= (1.0 - 0.28 * np.exp(-((U - gu) / 0.011) ** 2) * span)[..., None]
        col = blend(col, (226, 236, 236), np.exp(-((U - gu - 0.020) / 0.012) ** 2) * span * 0.16)
        c.over(col, mask * self.see, box)

    def head(self) -> None:
        """Mouth line, nostril and a wet, rounded eye."""
        c, an = self.c, self.an
        m0, m1 = an.mouth
        c.over((52, 38, 34), c.lines([[m0, ((m0[0] + m1[0]) / 2, (m0[1] + m1[1]) / 2 - 0.002), m1]],
                                     0.008, taper=0.5) * 0.62 * self.mask)
        ex, ey = c_eye = an.eye
        r = an.eye_r
        c.over((70, 56, 46), c.ellipse((ex + r * 1.55, ey - r * 0.45), r * 0.13, r * 0.11, 0.5) * 0.55 * self.mask)
        c.over((28, 26, 26), c.ellipse(c_eye, r * 1.12, r * 1.12, 0.22) * 0.55)
        px, py = c.px([c_eye])[0]
        reach = int(r * c.L * 1.3) + 2
        box = (slice(max(0, int(py) - reach), int(py) + reach), slice(max(0, int(px) - reach), int(px) + reach))
        U, Y = c.U[box], c.Y[box]
        d = np.hypot(U - ex, Y - ey) / r
        iris = rgbf(an.iris) * (np.clip(1.08 - 0.45 * (Y - ey) / r, 0.55, 1.35) * 0.92)[..., None]
        iris = blend(iris, (48, 40, 36), smoothstep(0.74, 1.0, d))
        c.over(iris, c.ellipse(c_eye, r, r, 0.06)[box], box)
        c.over((12, 13, 17), c.ellipse((ex + r * 0.05, ey), r * 0.62, r * 0.62, 0.10))
        c.over((140, 165, 175), c.ellipse((ex - r * 0.12, ey + r * 0.34), r * 0.30, r * 0.14, 0.8) * 0.40)
        c.over((245, 249, 250), c.ellipse((ex + r * 0.26, ey - r * 0.32), r * 0.19, r * 0.17, 0.35) * 0.95)


# ---------------------------------------------------------------- neon tetra
def _neon_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    sp, V = p.sp, p.V
    col = np.empty((*U.shape, 3), dtype=np.float32)
    col[:] = (202, 208, 212)
    col = blend(col, sp.colors["belly"], smoothstep(0.1, 0.8, V))
    col = blend(col, (206, 190, 200), smoothstep(0.35, 0.65, p.noise(U, Y, 9.0, 1)) * 0.30)

    # Red band: lower rear half up to the blue stripe.
    red = rgbf(sp.colors["red"])
    start = 0.56 - 0.10 * np.clip(V, 0, 1)
    rm = smoothstep(start + 0.05, start - 0.05, U) * smoothstep(-0.32, -0.02, V)
    rm *= 1.0 - 0.30 * smoothstep(0.72, 1.0, V)
    col = blend(col, red, rm)
    col = blend(col, red * 0.72, rm * smoothstep(0.55, 0.3, p.noise(U, Y * 2.0, 22.0, 4)) * 0.45)

    # Olive back above the stripe.
    cy = curve(((0.0, -0.012), (0.2, -0.040), (0.5, -0.040), (0.8, -0.038), (1.0, -0.016)), U)
    back = smoothstep(cy + 0.006, cy - 0.022, Y)
    col = blend(col, sp.colors["back"], back)
    col = blend(col, (58, 56, 46), smoothstep(-0.45, -0.95, V))

    # Iridescent stripe: cyan at the head, deeper blue toward the adipose fin.
    w = curve(((0.0, 0.002), (0.14, 0.006), (0.3, 0.026), (0.6, 0.034), (0.85, 0.030), (1.0, 0.010)), U)
    d = np.abs(Y - cy - 0.004) / np.maximum(w, 1e-4)
    sm = smoothstep(1.28, 0.72, d) * smoothstep(0.13, 0.24, U)
    stripe = blend(np.broadcast_to(rgbf((24, 104, 205)), col.shape), sp.colors["stripe"],
                   smoothstep(0.22, 0.6, U))
    stripe = blend(stripe, (72, 232, 222), smoothstep(0.55, 0.95, U))
    core = np.exp(-((Y - cy + 0.006) / (w * 0.42 + 1e-4)) ** 2)
    stripe = blend(stripe, (186, 250, 255), core * (0.35 + 0.5 * p.noise(U, Y, 30.0, 5)))
    col = blend(col, stripe, sm * 0.98)
    col = blend(col, (30, 36, 40), smoothstep(1.9, 1.2, d) * smoothstep(0.9, 1.3, d)
                * (Y < cy) * 0.45)
    return col


def _neon(p: _Painter) -> None:
    fin = p.sp.colors["fin"]
    p.forked_tail(fin, 0.30, 0.27, 0.160, 0.095, ray_alpha=0.34)
    p.c.over((215, 120, 112), p.c.ellipse((-0.015, 0.014), 0.075, 0.034, 0.9) * 0.45)
    p.fin([p.top(0.62), p.top(0.47)], [p.top(0.62), (0.50, -0.262), (0.43, -0.245), (0.45, -0.170), p.top(0.47)],
          fin, 0.30, rays=8, tip=(238, 242, 244))
    p.fin([p.top(0.23), p.top(0.18)], [p.top(0.23), (0.155, -0.108), p.top(0.18)], (150, 165, 170), 0.45, rays=2)
    p.fin([p.bot(0.48), p.bot(0.19)], [p.bot(0.48), (0.42, 0.212), (0.36, 0.195), (0.25, 0.115), p.bot(0.19)],
          fin, 0.34, rays=11)
    p.fin([p.bot(0.59), p.bot(0.53)], [p.bot(0.59), (0.50, 0.205), (0.47, 0.180), p.bot(0.53)], fin, 0.30, rays=4)
    p.body(_neon_flank)
    p.head()
    p.pectoral((0.745, 0.055), 0.125, fin, 0.24, 0.45)


# --------------------------------------------------------------- harlequin
def _harlequin_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    sp, V = p.sp, p.V
    col = np.empty((*U.shape, 3), dtype=np.float32)
    col[:] = sp.colors["body"]
    col = blend(col, (216, 118, 92), smoothstep(0.55, 0.1, U) * 0.7)
    col = blend(col, sp.colors["back"], smoothstep(-0.20, -0.66, V))
    col = blend(col, (96, 78, 60), smoothstep(-0.60, -0.98, V))
    col = blend(col, sp.colors["belly"], smoothstep(0.30, 0.82, V))
    col = blend(col, (222, 214, 214), smoothstep(0.62, 0.80, U) * smoothstep(-0.05, 0.5, V) * 0.65)
    col = blend(col, (240, 176, 132), smoothstep(0.45, 0.75, p.noise(U, Y, 11.0, 1)) * 0.35)

    wedge = spline([(0.560, -0.092), (0.578, -0.020), (0.548, 0.085), (0.478, 0.166), (0.478, 0.166),
                    (0.375, 0.096), (0.22, 0.045), (0.015, 0.014), (0.015, 0.014), (0.015, -0.014),
                    (0.015, -0.014), (0.20, -0.034), (0.40, -0.068), (0.50, -0.098), (0.560, -0.092)])
    m = p.c.poly(wedge, soft=0.007)[p.box]
    black = blend(np.broadcast_to(rgbf(sp.colors["patch"]), col.shape), (44, 66, 84),
                  smoothstep(0.02, -0.08, Y) * 0.75)
    black = blend(black, (58, 52, 70), smoothstep(0.55, 0.85, p.noise(U, Y, 28.0, 6)) * 0.55)
    halo = p.c.poly(wedge, soft=0.022)[p.box]
    col = blend(col, (250, 186, 128), np.clip(halo * 1.6, 0, 1) * (1.0 - m) * 0.55)
    col = blend(col, black, np.clip((m - 0.08) * 1.12, 0, 1) * 0.97)
    return col


def _harlequin(p: _Painter) -> None:
    red, clear = (214, 92, 62), (238, 206, 190)
    p.forked_tail(red, 0.52, 0.275, 0.195, 0.100, tip=clear, ray_alpha=0.30)
    p.fin([p.top(0.60), p.top(0.40)], [p.top(0.60), (0.485, -0.365), (0.40, -0.345), (0.375, -0.240), p.top(0.40)],
          red, 0.68, rays=9, tip=(240, 214, 196))
    p.fin([p.top(0.21), p.top(0.16)], [p.top(0.21), (0.135, -0.130), p.top(0.16)], (206, 126, 90), 0.5, rays=2)
    p.fin([p.bot(0.46), p.bot(0.22)], [p.bot(0.46), (0.385, 0.295), (0.32, 0.270), (0.25, 0.150), p.bot(0.22)],
          (220, 112, 76), 0.55, rays=10, tip=clear)
    p.fin([p.bot(0.62), p.bot(0.55)], [p.bot(0.62), (0.52, 0.285), (0.49, 0.245), p.bot(0.55)],
          (222, 120, 82), 0.52, rays=4, tip=clear)
    p.body(_harlequin_flank)
    p.head()
    p.pectoral((0.725, 0.075), 0.140, (236, 190, 170), 0.30, 0.45)


# ---------------------------------------------------------------- panda cory
def _panda_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    sp, V = p.sp, p.V
    col = np.empty((*U.shape, 3), dtype=np.float32)
    col[:] = (244, 222, 206)
    col = blend(col, (200, 168, 146), smoothstep(-0.15, -0.85, V))
    col = blend(col, sp.colors["belly"], smoothstep(0.28, 0.80, V))
    col = blend(col, (238, 188, 172), smoothstep(0.55, 0.80, U) * smoothstep(0.85, 0.2, V)
                * smoothstep(0.0, 0.35, V) * 0.7)
    col = blend(col, (214, 200, 178), np.exp(-((V + 0.15) / 0.35) ** 2) * p.noise(U, Y, 8.0, 1) * 0.40)
    speck = smoothstep(0.70, 0.86, p.noise(U, Y, 46.0, 9)) * smoothstep(0.15, -0.5, V)
    col = blend(col, (104, 90, 78), speck * 0.55)

    # Two rows of bony plates meeting in a zig-zag along the midline.
    env = smoothstep(0.05, 0.14, U) * smoothstep(0.71, 0.64, U) * smoothstep(1.0, 0.75, np.abs(V))
    step = 0.052
    slant = np.where(V < 0.05, (V - 0.05) * 0.040, -(V - 0.05) * 0.040)
    f = ((U - slant) / step) % 1.0
    col *= (1.0 - 0.17 * np.exp(-((f - 0.5) / 0.09) ** 2) * env)[..., None]
    col = blend(col, (250, 244, 232), np.exp(-((f - 0.70) / 0.10) ** 2) * env * 0.28)
    col *= (1.0 - 0.20 * np.exp(-((V - 0.05) / 0.035) ** 2) * env)[..., None]

    black = blend(np.broadcast_to(rgbf(sp.colors["mask"]), col.shape), (66, 70, 70),
                  smoothstep(0.55, 0.85, p.noise(U, Y, 34.0, 3)) * 0.6)
    ragged = (p.noise(U, Y, 30.0, 2) - 0.5) * 0.9
    # Eye mask: a slanted band from the crown down across the cheek.
    du, dy = U - 0.822, Y + 0.098
    a = du * 0.82 - dy * 0.57
    b = du * 0.57 + dy * 0.82
    d = np.hypot(a / 0.075, b / 0.148) + ragged * 0.22
    col = blend(col, black, smoothstep(1.16, 0.86, d) * 0.97)
    # Blotch on the caudal peduncle.
    d = np.hypot((U - 0.075) / 0.092, Y / 0.105) + ragged * 0.30
    col = blend(col, black, smoothstep(1.18, 0.80, d) * 0.96)
    # Dark base under the dorsal fin.
    d = np.hypot((U - 0.555) / 0.095, (Y + 0.245) / 0.060) + ragged * 0.25
    col = blend(col, black, smoothstep(1.25, 0.75, d) * 0.85)
    return col


def _panda(p: _Painter) -> None:
    fin, black = p.sp.colors["fin"], p.sp.colors["dorsal"]
    tail = p.forked_tail(fin, 0.40, 0.265, 0.185, 0.110, ray_alpha=0.40, ray_color=(150, 138, 126))
    c = p.c
    spots = smoothstep(0.62, 0.78, p.noise(c.U, c.Y, 26.0, 8))
    c.over((92, 82, 76), spots * tail * (c.U < -0.03) * 0.38)
    p.fin([p.top(0.64, 0.03), p.top(0.46, 0.02)],
          [p.top(0.64, 0.03), (0.575, -0.400), (0.500, -0.502), (0.465, -0.430), (0.435, -0.310), p.top(0.46, 0.02)],
          black, 0.90, rays=8, tip=(62, 62, 68), ray_color=(120, 116, 116), ray_alpha=0.34)
    c.over((48, 44, 46), c.lines([[p.top(0.64), (0.575, -0.400), (0.500, -0.500)]], 0.011, taper=0.3) * 0.85)
    p.fin([p.top(0.22), p.top(0.16)], [p.top(0.22), (0.125, -0.150), (0.105, -0.125), p.top(0.16)],
          (190, 176, 160), 0.6, rays=2)
    p.fin([p.bot(0.30), p.bot(0.19)], [p.bot(0.30), (0.215, 0.212), (0.15, 0.180), p.bot(0.19)], fin, 0.40, rays=5)
    p.body(_panda_flank)
    p.head()
    m = c.ellipse(p.an.eye, p.an.eye_r * 1.22, p.an.eye_r * 1.22, 0.05)
    m *= 1.0 - c.ellipse(p.an.eye, p.an.eye_r, p.an.eye_r, 0.05)
    c.over((150, 134, 104), m * 0.35)
    p.pectoral((0.690, 0.085), 0.200, fin, 0.46, 0.42)
    c.over((196, 174, 152), c.lines([[(0.69, 0.072), (0.60, 0.135), (0.525, 0.170)]], 0.014, taper=0.3) * 0.75)
    p.fin([(0.49, 0.130), (0.45, 0.140)], [(0.49, 0.130), (0.40, 0.212), (0.345, 0.200), (0.45, 0.140)],
          fin, 0.46, rays=5)
    w = 0.010 * math.sin(p.phase)
    barbels = [
        spline([(0.978, 0.112), (1.028, 0.132 + w * 0.4), (1.062, 0.176 + w)]),
        spline([(0.962, 0.132), (0.992, 0.172 - w * 0.5), (0.990, 0.222 - w)]),
        spline([(0.950, 0.140), (0.945, 0.182 + w * 0.3), (0.915, 0.208 + w * 0.7)]),
    ]
    c.over((150, 122, 108), c.lines(barbels, 0.015, taper=0.35) * 0.92)
    c.over((188, 160, 144), c.ellipse((0.972, 0.116), 0.022, 0.018, 0.4) * 0.75)


# ---------------------------------------------------------------- otocinclus
def _oto_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    sp, V = p.sp, p.V
    col = np.empty((*U.shape, 3), dtype=np.float32)
    col[:] = sp.colors["back"]
    col = blend(col, (124, 112, 80), smoothstep(-0.45, -0.95, V) * 0.8)
    n = p.noise(U, Y, 24.0, 2)
    saddle = smoothstep(0.50, 0.72, p.noise(U, Y * 0.4, 9.0, 4)) * smoothstep(-0.05, -0.55, V)
    col = blend(col, (92, 80, 58), saddle * 0.75)
    col = blend(col, (78, 66, 48), smoothstep(0.62, 0.80, p.noise(U, Y, 40.0, 5))
                * smoothstep(0.1, -0.4, V) * 0.65)
    col = blend(col, sp.colors["belly"], smoothstep(0.14, 0.44, V))
    col = blend(col, (214, 222, 214), smoothstep(0.35, 0.75, V) * 0.5)

    cy = curve(((0.0, 0.0), (0.4, -0.004), (0.7, -0.020), (0.86, -0.045), (0.94, -0.018), (1.0, 0.020)), U)
    w = curve(((0.0, 0.024), (0.3, 0.020), (0.65, 0.027), (0.9, 0.023), (1.0, 0.012)), U)
    d = np.abs(Y - cy) / w + (n - 0.5) * 0.9
    col = blend(col, sp.colors["stripe"], smoothstep(1.35, 0.65, d) * 0.94)
    col = blend(col, (230, 222, 186), np.exp(-((Y - cy + w * 1.55) / 0.010) ** 2) * 0.60)
    spot = np.hypot((U - 0.035) / 0.060, Y / 0.040) + (n - 0.5) * 0.6
    col = blend(col, (40, 34, 30), smoothstep(1.2, 0.75, spot) * 0.95)
    return col


def _oto(p: _Painter) -> None:
    fin, c = p.sp.colors["fin"], p.c
    tail = p.forked_tail(fin, 0.34, 0.245, 0.135, 0.130, ray_alpha=0.34)
    bars = (np.exp(-((c.U + 0.060) / 0.022) ** 2) + np.exp(-((c.U + 0.150) / 0.018) ** 2) * 0.7)
    c.over((66, 56, 42), bars * tail * (0.35 + p.noise(c.U, c.Y, 32.0, 3)) * 0.55)
    p.fin([p.top(0.66), p.top(0.50)], [p.top(0.66), (0.545, -0.265), (0.475, -0.245), (0.450, -0.165), p.top(0.50)],
          fin, 0.38, rays=7, ray_color=(96, 82, 58), ray_alpha=0.44)
    p.fin([p.bot(0.36), p.bot(0.25)], [p.bot(0.36), (0.28, 0.135), (0.215, 0.120), p.bot(0.25)], fin, 0.34, rays=5)
    p.body(_oto_flank)
    p.head()
    c.over((206, 190, 158), c.ellipse((0.944, 0.060), 0.036, 0.017, 0.4) * 0.85)
    c.over((98, 78, 62), c.ellipse((0.942, 0.068), 0.022, 0.006, 0.5) * 0.7)
    p.pectoral((0.715, 0.062), 0.175, fin, 0.45, 0.33, tip=(214, 206, 180))
    p.fin([(0.52, 0.080), (0.485, 0.082)], [(0.52, 0.080), (0.43, 0.150), (0.39, 0.138), (0.485, 0.082)],
          fin, 0.42, rays=4)


# ------------------------------------------------------------- honey gourami
def _gourami_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    sp, V = p.sp, p.V
    col = np.empty((*U.shape, 3), dtype=np.float32)
    col[:] = (232, 154, 50)
    col = blend(col, (206, 118, 42), smoothstep(-0.10, -0.62, V))
    col = blend(col, (146, 100, 48), smoothstep(-0.60, -0.98, V))
    col = blend(col, sp.colors["belly"], smoothstep(0.10, 0.75, V) * 0.85)
    col = blend(col, (250, 186, 74), np.exp(-((V + 0.05) / 0.32) ** 2) * p.noise(U, Y, 7.0, 1) * 0.8)
    col = blend(col, (192, 110, 46), smoothstep(0.55, 0.85, p.noise(U, Y * 1.6, 13.0, 4)) * 0.35)

    # Male breeding throat: blue-black from the chin back along the belly.
    line = curve(((0.0, 0.20), (0.18, 0.175), (0.36, 0.130), (0.56, 0.085), (0.74, 0.030),
                  (0.86, -0.008), (0.94, -0.012), (1.0, -0.028)), U)
    edge = Y - line + (p.noise(U, Y, 22.0, 6) - 0.5) * 0.045
    m = smoothstep(-0.028, 0.034, edge)
    dark = blend(np.broadcast_to(rgbf(sp.colors["throat"]), col.shape), (38, 66, 108),
                 smoothstep(0.45, 0.8, p.noise(U, Y, 18.0, 8)) * 0.55)
    col = blend(col, (146, 84, 44), smoothstep(-0.075, -0.010, edge) * 0.55)
    col = blend(col, dark, m * 0.93)
    return col


def _gourami(p: _Painter) -> None:
    sp, c = p.sp, p.c
    fin = (232, 150, 52)
    r0, r1 = p.top(0.04), p.bot(0.04)
    p.fin([r0, (0.02, 0.0), r1],
          [r0, (-0.11, -0.140), (-0.235, -0.128), (-0.280, -0.040), (-0.280, 0.045), (-0.232, 0.130),
           (-0.10, 0.142), r1], fin, 0.56, rays=15, tip=(246, 204, 116), flutter=0.010)
    p.fin([p.top(0.62), p.top(0.45), p.top(0.28), p.top(0.09)],
          [p.top(0.62), (0.52, -0.268), (0.34, -0.290), (0.17, -0.285), (0.00, -0.245), (-0.02, -0.180), p.top(0.09)],
          fin, 0.64, rays=17, tip=(250, 214, 76))
    edge = [p.bot(0.64), (0.54, 0.296), (0.36, 0.338), (0.18, 0.330), (0.00, 0.272), (-0.02, 0.190), p.bot(0.08)]
    anal = p.fin([p.bot(0.64), p.bot(0.46), p.bot(0.28), p.bot(0.08)], edge, fin, 0.66, rays=19,
                 tip=(250, 196, 70))
    c.over(sp.colors["throat"], anal * smoothstep(0.20, 0.52, c.U) * smoothstep(0.335, 0.240, c.Y) * 0.82)
    p.body(_gourami_flank)
    p.head()
    p.pectoral((0.715, 0.035), 0.165, (246, 208, 140), 0.32, 0.30)
    s = p.phase
    for k, (dx, dy, col, al) in enumerate(((0.035, -0.012, (176, 124, 66), 0.70),
                                           (0.0, 0.0, sp.colors["feeler"], 0.95))):
        pts = [(0.665 + dx, 0.170 + dy),
               (0.575 + dx, 0.285 + dy + 0.006 * math.sin(s + k)),
               (0.440 + dx, 0.368 + dy + 0.016 * math.sin(s - 1.0 + k * 1.8)),
               (0.280 + dx - k * 0.02, 0.405 + dy + 0.028 * math.sin(s - 2.0 + k * 1.8)),
               (0.120 + dx - k * 0.04, 0.420 + dy + 0.042 * math.sin(s - 3.0 + k * 1.8))]
        c.over(col, c.lines([spline(pts)], 0.0125, taper=0.45) * al)


_PAINTERS: dict[str, Callable[[_Painter], None]] = {
    "neon_tetra": _neon,
    "harlequin_rasbora": _harlequin,
    "panda_cory": _panda,
    "otocinclus": _oto,
    "honey_gourami": _gourami,
}


def _generic_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    """Fallback for species without a painter: a plain two-tone fish in the species colours."""
    cols = list(p.sp.colors.values()) or [(160, 160, 160)]
    top = rgbf(p.sp.colors.get("back", p.sp.colors.get("body", cols[0])))
    mid = rgbf(p.sp.colors.get("body", cols[0]))
    col = np.empty((*U.shape, 3), dtype=np.float32)
    col[:] = mid
    col = blend(col, top, smoothstep(-0.1, -0.9, p.V))
    return blend(col, rgbf(p.sp.colors.get("belly", (230, 230, 226))), smoothstep(0.3, 0.9, p.V))


def _generic(p: _Painter) -> None:
    fin = p.sp.colors.get("fin", (200, 200, 200))
    p.forked_tail(fin, 0.4, 0.26, 0.15, 0.09)
    p.body(_generic_flank)
    p.head()


def render_fish(sp: Species, frame: int, n_frames: int, out_len: float,
                ss: int, noise: Noise, variant: int = 0) -> pygame.Surface:
    """One premultiplied frame; the canvas centre is the middle of the body."""
    p = _Painter(sp, frame, n_frames, out_len, ss, noise, variant)
    _PAINTERS.get(sp.id, _generic)(p)
    return p.c.surface()
