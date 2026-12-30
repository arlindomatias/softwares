"""Procedural cherry, Amano, and cleaner shrimp, facing right."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pygame

from aquarium.core.species import Species

from .paint import Canvas, Noise, Point, blend, curve, smoothstep, spline

TAU = 2.0 * math.pi
EXTENT = (2.0, 1.0)

_TOP = ((0.07, -0.012), (0.16, -0.085), (0.27, -0.178), (0.37, -0.205), (0.47, -0.185), (0.57, -0.160))
_BOT = ((0.07, 0.045), (0.16, 0.022), (0.27, -0.012), (0.37, 0.022), (0.47, 0.058), (0.57, 0.072))


@dataclass(frozen=True)
class _Look:
    """Colours that are not in the species table, and how see-through the shell is."""

    body_gain: tuple[float, float, float] = (0.96, 1.62, 1.58)
    shell_gain: tuple[float, float, float] = (1.00, 1.50, 1.55)
    glow: tuple[int, int, int] = (240, 150, 128)      # light mottling
    shine: tuple[int, int, int] = (255, 214, 200)     # highlight of the upper edge
    joint: tuple[int, int, int] = (250, 180, 160)     # pale edge of every segment
    organ: tuple[int, int, int] = (96, 30, 26)
    saddle: tuple[int, int, int] = (244, 190, 164)
    crease: tuple[int, int, int] = (250, 186, 170)
    opacity: float = 1.0
    dots: tuple[int, int, int] | None = None          # rows of spots along the flank


_LOOKS = {"amano_shrimp": _Look(
    body_gain=(1.0, 1.0, 1.0), shell_gain=(1.0, 1.0, 1.0), glow=(196, 190, 164), shine=(236, 238, 222),
    joint=(214, 212, 190), organ=(74, 62, 44), saddle=(214, 206, 176), crease=(208, 202, 178),
    opacity=0.74, dots=(112, 48, 36)),
    "cleaner_shrimp": _Look(
        body_gain=(1.0, 1.0, 1.0), shell_gain=(1.0, 1.0, 1.0),
        glow=(229, 155, 110), shine=(244, 221, 188),
        joint=(230, 176, 142), organ=(122, 55, 43),
        saddle=(205, 89, 69), crease=(228, 166, 126), opacity=0.95)}


def render_shrimp(sp: Species, frame: int, n_frames: int, out_len: float, ss: int,
                  noise: Noise) -> pygame.Surface:
    """One premultiplied frame; legs, swimmerets and antennae follow the phase."""
    ph = TAU * frame / n_frames
    cleaner = sp.id == "cleaner_shrimp"
    c = Canvas(out_len, ss, (2.6, 1.5) if cleaner else EXTENT)
    U, Y = c.U, c.Y
    look = _LOOKS.get(sp.id, _Look())
    red = np.array(sp.colors["body"], dtype=np.float32) * np.array(look.body_gain, dtype=np.float32)
    shell = np.array(sp.colors["shell"], dtype=np.float32) * np.array(look.shell_gain, dtype=np.float32)
    leg = np.array(sp.colors["legs"], dtype=np.float32) * 0.92

    def shaded(mask: np.ndarray, top: float, bottom: float, alpha: float) -> None:
        """Translucent mottled shell lit from above, over ``mask``."""
        t = np.clip((Y - top) / (bottom - top), 0.0, 1.0)
        col = blend(np.broadcast_to(shell, (c.h, c.w, 3)), red, smoothstep(0.05, 0.55, t))
        col = blend(col, red * 0.62, smoothstep(0.55, 1.0, t))
        col = blend(col, red * 0.55, smoothstep(0.55, 0.75, noise(U, Y, 24.0, 1)) * 0.65)
        col = blend(col, look.glow, smoothstep(0.62, 0.80, noise(U, Y, 36.0, 2)) * 0.5)
        col = blend(col, look.shine, np.exp(-((t - 0.17) / 0.09) ** 2) * 0.48)
        thin = 1.0 - 0.34 * smoothstep(0.55, 1.0, t)  # see-through underside
        c.over(col, mask * alpha * thin * look.opacity)

    def limb(pts: list[Point], width: float, alpha: float, color=None, taper: float = 0.45) -> None:
        c.over(leg if color is None else color, c.lines([pts], width, taper=taper) * alpha)

    def walking_legs(off: float, color, alpha: float) -> None:
        for i in range(5):
            u = 0.555 + i * 0.062
            s = math.sin(ph + i * 2.1 + off)
            lift = max(0.0, math.cos(ph + i * 2.1 + off)) * 0.022
            knee = (u - 0.012 + (i - 2) * 0.022 + s * 0.018, 0.140 - lift)
            foot = (u - 0.020 + (i - 2) * 0.045 + s * 0.042, 0.218 - lift * 1.8)
            if cleaner:
                knee = (knee[0] + (i - 2) * 0.024, knee[1] + 0.045)
                foot = (foot[0] + (i - 2) * 0.060, foot[1] + 0.105)
            limb([(u, 0.050), knee, foot], 0.024, alpha, color)

    walking_legs(math.pi, leg * 0.70, 0.55)          # far side
    for i in range(5):                               # swimmerets
        u = 0.20 + i * 0.075
        s = math.sin(ph * 2.0 - i * 1.0)
        base = (u, float(curve(_BOT, np.array([u]))[0]) - 0.012)
        tip = (u - 0.030 + s * 0.030, base[1] + 0.098 - abs(s) * 0.012)
        limb([base, ((base[0] + tip[0]) / 2 + 0.014, (base[1] + tip[1]) / 2), tip], 0.023, 0.62, taper=0.55)

    # Tail fan: telson and uropods.
    w = 0.006 * math.sin(ph)
    for pts, al in (
        ([(0.10, 0.000), (-0.015, -0.030 + w), (-0.085, -0.020 + w), (-0.075, 0.022), (0.09, 0.040)], 0.66),
        ([(0.11, 0.018), (0.005, 0.045), (-0.055, 0.098 + w), (0.000, 0.118 + w), (0.060, 0.090), (0.12, 0.045)], 0.74),
    ):
        m = c.poly(spline(pts))
        shaded(m, -0.04, 0.13, al)
        rays = [[pts[0], ((pts[2][0] + pts[1][0]) / 2, (pts[2][1] + pts[1][1]) / 2)], [pts[0], pts[2]]]
        c.over(red * 0.6, c.lines(rays, 0.010) * m * 0.5)

    # Abdomen, then the overlapping edge of every segment.
    u_col = U[0]
    top, bot = curve(_TOP, u_col), curve(_BOT, u_col)
    inside = ((u_col >= 0.07) & (u_col <= 0.57)).astype(np.float32)
    abdomen = smoothstep(-0.004, 0.004, Y - top[None, :]) * smoothstep(0.004, -0.004, Y - bot[None, :]) * inside
    shaded(abdomen, -0.20, 0.07, 0.92)
    for u in (0.155, 0.235, 0.315, 0.405, 0.495):
        bow = u - 0.030 * np.clip(1.0 - ((Y + 0.09) / 0.12) ** 2, 0.0, 1.0)
        c.over(red * 0.48, np.exp(-((U - bow) / 0.009) ** 2) * abdomen * 0.62)
        c.over(look.joint, np.exp(-((U - bow - 0.018) / 0.008) ** 2) * abdomen * 0.38)

    # Carapace with rostrum.
    outline = spline([(0.515, -0.165), (0.63, -0.182), (0.76, -0.152), (0.86, -0.108), (0.86, -0.108),
                      (0.95, -0.118), (1.045, -0.152), (1.045, -0.152), (0.955, -0.082), (0.90, -0.052),
                      (0.89, 0.012), (0.82, 0.062), (0.70, 0.088), (0.55, 0.078), (0.505, 0.020),
                      (0.490, -0.080), (0.515, -0.165)])
    cara = c.poly(outline)
    shaded(cara, -0.185, 0.09, 0.90)
    # Internal organs showing through, and the pale dorsal saddle.
    c.over(look.organ, c.ellipse((0.66, -0.050), 0.105, 0.052, 0.9) * cara * 0.42)
    saddle = np.clip(c.ellipse((0.49, -0.155), 0.135, 0.062, 0.9) + c.ellipse((0.63, -0.140), 0.085, 0.040, 0.9) * 0.7, 0, 1)
    c.over(look.saddle, saddle * np.maximum(cara, abdomen) * (0.55 + 0.4 * noise(U, Y, 30.0, 5)) * 0.72)
    c.over(look.crease, c.lines([spline([(0.53, -0.06), (0.66, -0.012), (0.78, -0.030), (0.87, -0.080)])], 0.007) * cara * 0.45)
    teeth = [[(0.90 + i * 0.033, -0.112 - i * 0.008), (0.915 + i * 0.033, -0.135 - i * 0.008)] for i in range(4)]
    c.over(red * 0.75, c.lines(teeth, 0.010, taper=0.4) * 0.8)

    if cleaner:
        stripe = spline([(0.09, 0.002), (0.26, -0.139), (0.38, -0.169),
                         (0.54, -0.130), (0.68, -0.139), (0.82, -0.093),
                         (0.98, -0.111)])
        shell_mask = np.maximum(cara, abdomen)
        c.over((170, 53, 48), c.lines([stripe], 0.082) * shell_mask * 0.85)
        c.over(sp.colors["stripe"], c.lines([stripe], 0.034) * shell_mask * 0.98)
        c.over(sp.colors["stripe"], c.ellipse((0.005, 0.070), 0.030, 0.020, 0.4) * 0.90)

    if look.dots is not None:
        # Broken rows of reddish dots that follow the arched back.
        shell_mask = np.maximum(cara, abdomen)
        for row, off in enumerate((0.055, 0.100, 0.145)):
            for i in range(17):
                u = 0.11 + i * 0.046 + (row % 2) * 0.023
                y = float(curve(_TOP, np.array([min(u, 0.57)]))[0]) + off + max(0.0, u - 0.57) * 0.10
                c.over(look.dots, c.ellipse((u, y), 0.013, 0.0085, 0.5) * shell_mask * 0.85)

    if cleaner:   # darker underside and soft top highlight for volume
        belly = smoothstep(0.02, 0.07, Y) * smoothstep(0.12, 0.06, Y)
        c.over((78, 30, 26), belly * np.maximum(cara, abdomen) * 0.34)
        c.over((255, 230, 205), np.exp(-((Y + 0.130) / 0.018) ** 2) * cara * 0.14)
    walking_legs(0.0, leg, 0.92)
    # Feeding arms in front of the mouth.
    for k in range(2):
        s = 0.016 * math.sin(ph * 2.0 + k * math.pi)
        limb([(0.855 - k * 0.02, 0.040), (0.925 - k * 0.02, 0.098 + s), (0.915 - k * 0.02, 0.150 - s)], 0.019, 0.85)

    # Stalked compound eye.
    limb([(0.855, -0.072), (0.905, -0.085)], 0.040, 0.95, red * 0.8, 1.0)
    c.over((22, 14, 14), c.ellipse((0.915, -0.090), 0.038, 0.038, 0.12))
    c.over((248, 240, 232), c.ellipse((0.928, -0.103), 0.010, 0.010, 0.4) * 0.9)

    # Antennules and the two long sweeping antennae.
    a, b = math.sin(ph), math.sin(ph - 1.6)
    if cleaner:
        pale = sp.colors["stripe"]
        for pts in (
            [(0.94, -0.08), (1.12, -0.25), (1.40, -0.41 + a * 0.04),
             (1.71, -0.47 + a * 0.07)],
            [(0.93, -0.07), (1.13, -0.12), (1.40, -0.14 + b * 0.04),
             (1.69, -0.08 + b * 0.06)],
            [(0.92, -0.06), (0.96, -0.31), (0.69, -0.52 + b * 0.03),
             (0.27, -0.60 + b * 0.05), (-0.14, -0.52 + a * 0.05)],
            [(0.91, -0.05), (0.83, -0.26), (0.48, -0.39 - a * 0.03),
             (0.05, -0.40 - a * 0.05)],
        ):
            limb(spline(pts), 0.014, 0.92, pale, taper=0.35)
        return c.surface()
    limb(spline([(0.93, -0.085), (1.05, -0.180 + a * 0.012), (1.17, -0.215 + a * 0.028)]), 0.017, 0.82, taper=0.5)
    limb(spline([(0.93, -0.070), (1.06, -0.125 - a * 0.010), (1.19, -0.115 - a * 0.026)]), 0.017, 0.78, taper=0.5)
    limb(spline([(0.93, -0.055), (1.09, -0.075 + b * 0.012), (1.24, -0.200 + b * 0.028),
                 (1.34, -0.330 + b * 0.045), (1.31, -0.420 + b * 0.050)]), 0.017, 0.85, taper=0.4)
    limb(spline([(0.91, -0.040), (1.02, 0.015 - a * 0.012), (0.94, -0.215 - a * 0.012),
                 (0.66, -0.360 + b * 0.025), (0.30, -0.400 + b * 0.045), (0.02, -0.330 + a * 0.050)]),
         0.015, 0.7, taper=0.5)
    return c.surface()
