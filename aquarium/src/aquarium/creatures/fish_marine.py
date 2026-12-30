"""Marine silhouettes, fin rays, and species-specific flank patterns."""

from __future__ import annotations

import numpy as np

from .fish import ANATOMY, _PAINTERS, Anatomy, _Painter, rgbf
from .paint import blend, smoothstep, spline

ANATOMY["ocellaris_clownfish"] = Anatomy(
    top=((0, -0.055), (0.12, -0.075), (0.30, -0.145), (0.50, -0.205),
         (0.67, -0.215), (0.80, -0.185), (0.91, -0.120), (0.98, -0.055), (1.0, -0.015)),
    bottom=((0, 0.050), (0.12, 0.072), (0.30, 0.140), (0.50, 0.200),
            (0.67, 0.205), (0.80, 0.170), (0.91, 0.100), (0.98, 0.045), (1.0, 0.005)),
    eye=(0.870, -0.050), eye_r=0.048, iris=(174, 111, 56), gill=0.755,
    mouth=((1.0, -0.010), (0.947, 0.013)), scale_size=0.031, scale_strength=0.045,
    amp=0.020, gloss=0.18, extent=(1.80, 0.90),
)
ANATOMY["royal_gramma"] = Anatomy(
    top=((0, -0.040), (0.15, -0.055), (0.35, -0.105), (0.57, -0.148),
         (0.73, -0.150), (0.87, -0.110), (0.96, -0.055), (1.0, -0.012)),
    bottom=((0, 0.040), (0.15, 0.060), (0.35, 0.110), (0.57, 0.150),
            (0.73, 0.142), (0.87, 0.095), (0.96, 0.045), (1.0, 0.008)),
    eye=(0.868, -0.042), eye_r=0.045, iris=(158, 116, 174), gill=0.765,
    mouth=((1.0, -0.010), (0.930, 0.020)), scale_size=0.032, scale_strength=0.075,
    amp=0.022, gloss=0.20, extent=(1.80, 0.86),
)
ANATOMY["firefish"] = Anatomy(
    top=((0, -0.026), (0.15, -0.040), (0.36, -0.070), (0.59, -0.105),
         (0.75, -0.112), (0.88, -0.082), (0.96, -0.040), (1.0, -0.018)),
    bottom=((0, 0.026), (0.15, 0.042), (0.36, 0.076), (0.59, 0.110),
            (0.75, 0.108), (0.88, 0.070), (0.96, 0.028), (1.0, -0.002)),
    eye=(0.875, -0.032), eye_r=0.040, iris=(154, 126, 112), gill=0.775,
    mouth=((1.0, -0.016), (0.944, 0.012)), scale_size=0.025, scale_strength=0.035,
    amp=0.012, gloss=0.30, extent=(1.88, 1.24),
)
ANATOMY["banggai_cardinal"] = Anatomy(
    top=((0, -0.045), (0.14, -0.065), (0.32, -0.155), (0.52, -0.225),
         (0.68, -0.235), (0.81, -0.185), (0.91, -0.105), (0.97, -0.045), (1.0, -0.005)),
    bottom=((0, 0.045), (0.14, 0.070), (0.32, 0.160), (0.52, 0.225),
            (0.68, 0.215), (0.81, 0.155), (0.91, 0.080), (0.97, 0.030), (1.0, 0.009)),
    eye=(0.858, -0.035), eye_r=0.072, iris=(154, 160, 156), gill=0.745,
    mouth=((1.0, 0.0), (0.927, 0.030)), scale_size=0.034, scale_strength=0.045,
    amp=0.012, gloss=0.28, extent=(2.10, 1.62), shorten=0.12,
)

ANATOMY["blue_tang"] = Anatomy(
    top=((0, -0.036), (0.08, -0.050), (0.22, -0.130), (0.42, -0.205),
         (0.62, -0.225), (0.78, -0.200), (0.90, -0.135), (0.97, -0.062), (1.0, -0.018)),
    bottom=((0, 0.036), (0.08, 0.050), (0.22, 0.130), (0.42, 0.205),
            (0.62, 0.222), (0.78, 0.190), (0.89, 0.125), (0.96, 0.060), (1.0, 0.022)),
    eye=(0.862, -0.066), eye_r=0.040, iris=(60, 62, 84), gill=0.765,
    mouth=((1.0, 0.004), (0.962, 0.018)), scale_size=0.022, scale_strength=0.025,
    amp=0.016, gloss=0.16, extent=(1.76, 0.92),
)


def _contour(p: _Painter, col: np.ndarray, back: float = 0.26, belly: float = 0.22,
             edge: float = 0.22, glow: float = 0.10) -> np.ndarray:
    """Darker back and underside, dark silhouette edge, soft highlight on the upper flank."""
    v = p.V
    k = 1.0 - back * smoothstep(-0.40, -1.0, v) - belly * smoothstep(0.45, 1.0, v)
    k = k * (1.0 - edge * smoothstep(0.84, 1.0, np.abs(v)))
    col = col * k[..., None]
    return blend(col, (255, 244, 226), np.exp(-((v + 0.50) / 0.20) ** 2) * glow)


def _clown_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    colors = p.sp.colors
    col = np.broadcast_to(rgbf(colors["body"]), (*U.shape, 3)).copy()
    col = blend(col, colors["back"], smoothstep(-0.25, -0.95, p.V) * 0.65)
    col = blend(col, colors["belly"], smoothstep(0.35, 0.95, p.V) * 0.55)
    for centre, width, bend in ((0.115, 0.036, 0.012), (0.465, 0.065, 0.055), (0.775, 0.050, -0.020)):
        d = np.abs(U - centre - bend * np.cos(p.V * 2.5))
        col = blend(col, colors["edge"], smoothstep(width + 0.025, width + 0.009, d))
        col = blend(col, colors["stripe"], smoothstep(width + 0.003, width - 0.010, d))
    return _contour(p, col)


def _clown(p: _Painter) -> None:
    colors = p.sp.colors
    r0, r1 = p.top(0.025), p.bot(0.025)
    p.fin([r0, (0.01, 0.0), r1],
          [r0, (-0.17, -0.158), (-0.27, -0.135), (-0.30, 0.0),
           (-0.27, 0.138), (-0.16, 0.158), r1],
          colors["fin"], 0.89, rays=15, tip=colors["edge"], ray_alpha=0.30)
    p.fin([p.top(0.79), p.top(0.57), p.top(0.30), p.top(0.10)],
          [p.top(0.79), (0.71, -0.276), (0.56, -0.292), (0.44, -0.270),
           (0.31, -0.290), (0.19, -0.255), (0.10, -0.145), p.top(0.10)],
          colors["fin"], 0.86, rays=21, tip=colors["edge"], ray_alpha=0.35)
    p.fin([p.bot(0.53), p.bot(0.15)],
          [p.bot(0.53), (0.40, 0.286), (0.23, 0.265), (0.13, 0.155), p.bot(0.15)],
          colors["fin"], 0.83, rays=12, tip=colors["edge"])
    p.fin([p.bot(0.68), p.bot(0.59)],
          [p.bot(0.68), (0.56, 0.290), (0.51, 0.260), p.bot(0.59)],
          colors["fin"], 0.75, rays=5, tip=colors["edge"])
    p.body(_clown_flank)
    p.head()
    p.pectoral((0.735, 0.075), 0.180, colors["fin"], 0.58, 0.6, tip=colors["edge"])


def _gramma_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    colors = p.sp.colors
    border = 0.46 + 0.028 * (p.noise(U, Y, 38.0, 2) - 0.5) + Y * 0.13
    col = np.broadcast_to(rgbf(colors["tail"]), (*U.shape, 3)).copy()
    col = blend(col, colors["body"], smoothstep(border - 0.035, border + 0.035, U))
    col = blend(col, colors["back"], smoothstep(-0.20, -0.95, p.V) * (U > border) * 0.50)
    col = blend(col, (236, 203, 100), smoothstep(0.35, 0.95, p.V) * (U < border) * 0.25)
    line = Y + 0.042 + (U - 0.87) * 0.35
    mask = np.exp(-(line / 0.012) ** 2) * smoothstep(0.70, 0.82, U)
    return _contour(p, blend(col, (56, 34, 76), mask * 0.82), back=0.28)


def _gramma(p: _Painter) -> None:
    colors, c = p.sp.colors, p.c
    r0, r1 = p.top(0.025), p.bot(0.025)
    p.fin([r0, (0.01, 0.0), r1],
          [r0, (-0.15, -0.145), (-0.27, -0.128), (-0.29, 0.0),
           (-0.27, 0.128), (-0.15, 0.145), r1],
          colors["tail"], 0.95, rays=14, tip=(227, 184, 88))
    dorsal = p.fin([p.top(0.78), p.top(0.48), p.top(0.11)],
                   [p.top(0.78), (0.70, -0.233), (0.55, -0.225),
                    (0.34, -0.245), (0.15, -0.205), p.top(0.11)],
                   colors["fin"], 0.93, rays=20, tip=(190, 142, 190))
    c.over(colors["tail"], dorsal * smoothstep(0.49, 0.40, c.U) * 0.88)
    c.over((41, 30, 52), c.ellipse((0.665, -0.194), 0.046, 0.034, 0.2) * dorsal * 0.95)
    anal = p.fin([p.bot(0.56), p.bot(0.12)],
                 [p.bot(0.56), (0.43, 0.232), (0.25, 0.220), (0.10, 0.150), p.bot(0.12)],
                 colors["tail"], 0.93, rays=14)
    c.over(colors["body"], anal * smoothstep(0.40, 0.52, c.U) * 0.80)
    p.body(_gramma_flank)
    p.head()
    p.pectoral((0.745, 0.055), 0.135, (188, 150, 200), 0.34)


def _fire_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    colors = p.sp.colors
    col = np.broadcast_to(rgbf(colors["body"]), (*U.shape, 3)).copy()
    col = blend(col, colors["back"], smoothstep(-0.20, -0.95, p.V) * 0.60)
    col = blend(col, colors["tail"], smoothstep(0.58, 0.20, U))
    col = blend(col, (108, 36, 69), smoothstep(0.22, 0.0, U) * 0.42)
    col = blend(col, (226, 190, 104), smoothstep(0.78, 0.98, U) * smoothstep(0.05, -0.85, p.V) * 0.40)
    return _contour(p, col, back=0.30, belly=0.26, edge=0.28)


def _firefish(p: _Painter) -> None:
    colors, c = p.sp.colors, p.c
    r0, r1 = p.top(0.02), p.bot(0.02)
    p.fin([r0, (0.0, 0.0), r1],
          [r0, (-0.16, -0.115), (-0.30, -0.130), (-0.34, 0.0),
           (-0.30, 0.130), (-0.16, 0.115), r1],
          colors["tail"], 0.90, rays=14, tip=(116, 44, 75))
    p.fin([p.top(0.58), p.top(0.12)],
          [p.top(0.58), (0.48, -0.208), (0.27, -0.197), (0.11, -0.120), p.top(0.12)],
          colors["tail"], 0.85, rays=16, tip=(151, 58, 92))
    p.fin([p.bot(0.55), p.bot(0.10)],
          [p.bot(0.55), (0.40, 0.196), (0.22, 0.178), (0.09, 0.100), p.bot(0.10)],
          colors["tail"], 0.82, rays=16, tip=(133, 51, 88))
    edge = [p.top(0.76), (0.735, -0.34), (0.67, -0.55),
            (0.635, -0.555), (0.635, -0.31), p.top(0.60)]
    p.fin([p.top(0.76), p.top(0.60)], edge, colors["belly"], 0.83,
          rays=6, tip=(236, 229, 187), flutter=0.014)
    c.over((244, 230, 188), c.lines([edge[:3]], 0.011, taper=0.45) * 0.90)
    p.body(_fire_flank)
    p.head()
    p.pectoral((0.745, 0.050), 0.145, colors["body"], 0.32, 0.55)
    p.fin([p.bot(0.70), p.bot(0.64)],
          [p.bot(0.70), (0.57, 0.228), (0.54, 0.206), p.bot(0.64)],
          colors["body"], 0.45, rays=4)


_PEARL = (204, 192, 168)        # warm pearly silver of the Banggai cardinal
_CARD_BACK = (96, 92, 88)
_CARD_BELLY = (236, 226, 206)
_BLACK = (22, 23, 26)


def _cardinal_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    colors = p.sp.colors
    v = p.V
    col = np.broadcast_to(rgbf(_PEARL), (*U.shape, 3)).copy()
    col = blend(col, _CARD_BACK, smoothstep(-0.10, -0.95, v) * 0.85)
    col = blend(col, _CARD_BELLY, smoothstep(0.15, 0.90, v) * 0.80)
    # Pearly sheen: warm pink-gold on the upper flank, cool at the belly.
    sheen = 0.5 + 0.5 * np.sin(U * 9.0 + v * 2.5 + p.noise(U, Y, 8.0, 3) * 3.0)
    col = blend(col, (240, 206, 190), sheen * smoothstep(0.7, -0.4, v) * 0.22)
    col = blend(col, (190, 210, 222), (1.0 - sheen) * smoothstep(0.1, 0.9, v) * 0.18)
    for centre, width in ((0.23, 0.040), (0.565, 0.048), (0.855, 0.034)):
        d = np.abs(U - centre + Y * 0.24)
        col = blend(col, _BLACK, smoothstep(width + 0.010, width - 0.005, d) * 0.97)
    spots = np.zeros_like(U)
    for row in range(4):
        for j in range(9):
            u = 0.14 + j * 0.078 + (row % 2) * 0.030
            y = -0.135 + row * 0.082
            dot = np.exp(-(((U - u) / 0.011) ** 2 + ((Y - y) / 0.010) ** 2) * 2.0)
            spots = np.maximum(spots, dot)
    col = blend(col, colors["spot"], spots * 0.85)
    return _contour(p, col, back=0.18, belly=0.20, edge=0.42, glow=0.10)


def _cardinal(p: _Painter) -> None:
    colors, c = p.sp.colors, p.c
    fin_c = (150, 148, 142)
    tail = p.forked_tail(fin_c, 0.95, 0.49, 0.34, 0.09,
                         ray_color=_BLACK, ray_alpha=0.55)
    tail_bands = np.exp(-((c.Y - c.U * 0.64) / 0.032) ** 2)
    tail_bands += np.exp(-((c.Y + c.U * 0.64) / 0.032) ** 2)
    c.over(_BLACK, tail * np.clip(tail_bands, 0.0, 1.0) * 0.94)
    first = p.fin([p.top(0.79), p.top(0.53)],
                  [p.top(0.79), (0.65, -0.50), (0.48, -0.64),
                   (0.49, -0.40), p.top(0.53)],
                  fin_c, 0.97, rays=8, ray_color=_BLACK, ray_alpha=0.70)
    second = p.fin([p.top(0.51), p.top(0.15)],
                   [p.top(0.51), (0.37, -0.49), (0.13, -0.69),
                    (0.18, -0.34), (0.09, -0.18), p.top(0.15)],
                   fin_c, 0.98, rays=12, ray_color=_BLACK, ray_alpha=0.65)
    anal = p.fin([p.bot(0.55), p.bot(0.14)],
                 [p.bot(0.55), (0.40, 0.48), (0.12, 0.59),
                  (0.18, 0.30), p.bot(0.14)],
                 fin_c, 0.98, rays=12, ray_color=_BLACK, ray_alpha=0.60)
    membranes = np.maximum.reduce([tail, first, second, anal])
    bands = smoothstep(0.050, 0.026, np.abs(c.U - 0.56 + c.Y * 0.24))
    bands = np.maximum(bands, smoothstep(0.043, 0.025, np.abs(c.U - 0.24 + c.Y * 0.24)))
    c.over(_BLACK, membranes * bands * 0.92)
    # Black leading edges of the long fins.
    for pts in ([p.top(0.79), (0.65, -0.50), (0.48, -0.64)],
                [p.top(0.51), (0.37, -0.49), (0.13, -0.69)],
                [p.bot(0.55), (0.40, 0.48), (0.12, 0.59)],
                [p.bot(0.73), (0.52, 0.49), (0.45, 0.53)]):
        c.over(_BLACK, c.lines([spline(pts)], 0.020, taper=0.35) * 0.95)
    for u, y in ((-0.27, -0.17), (-0.35, -0.23), (-0.27, 0.17), (-0.35, 0.23),
                 (0.34, -0.37), (0.26, -0.47), (0.33, 0.35), (0.24, 0.42),
                 (0.61, -0.34), (0.56, -0.44), (0.43, -0.56), (0.20, -0.52),
                 (0.28, 0.51), (0.40, 0.40)):
        c.over((246, 244, 232), c.ellipse((u, y), 0.016, 0.016, 0.3) * membranes * 0.98)
    p.fin([p.bot(0.73), p.bot(0.63)],
          [p.bot(0.73), (0.52, 0.49), (0.45, 0.53), (0.55, 0.28), p.bot(0.63)],
          _BLACK, 0.90, rays=5, tip=colors["spot"])
    p.body(_cardinal_flank)
    p.head()
    p.pectoral((0.735, 0.060), 0.160, fin_c, 0.60, 0.5)


def _tang_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    """Royal blue; a black band runs from the eye along the back, widens and curls round a blue oval."""
    colors, v = p.sp.colors, p.V
    col = np.broadcast_to(rgbf(colors["body"]), (*U.shape, 3)).copy()
    col = blend(col, colors["back"], smoothstep(-0.45, -1.0, v) * 0.55)
    col = blend(col, colors["belly"], smoothstep(0.35, 0.95, v) * 0.50)
    top = np.interp(U, (0.0, 0.10, 0.30, 0.60, 0.80, 0.90), (-0.95, -0.86, -0.80, -0.74, -0.62, -0.42))
    low = np.interp(U, (0.0, 0.10, 0.30, 0.46, 0.60, 0.70, 0.76, 0.90), (0.95, 0.62, 0.34, 0.42, 0.40, 0.18, -0.26, -0.22))
    band = smoothstep(top - 0.05, top + 0.05, v) * smoothstep(low + 0.05, low - 0.05, v)
    band = band * smoothstep(0.915, 0.885, U)
    oval = np.hypot((U - 0.585 - 0.05 * v) / 0.150, (v + 0.10) / 0.27)
    band = band * smoothstep(0.92, 1.08, oval)
    col = blend(col, colors["black"], band * 0.96)
    wedge = smoothstep(0.012, -0.012, np.abs(Y) - (0.075 - U) * 0.55)       # the yellow of the tail starts here
    col = blend(col, colors["tail"], wedge)
    return _contour(p, col, back=0.16, belly=0.20, edge=0.20, glow=0.08)


def _tang(p: _Painter) -> None:
    colors, c = p.sp.colors, p.c
    r0, r1 = p.top(0.03), p.bot(0.03)
    tail = p.fin([r0, (0.01, 0.0), r1],
                 [r0, (-0.11, -0.120), (-0.27, -0.185), (-0.235, -0.085), (-0.225, 0.0),
                  (-0.235, 0.085), (-0.27, 0.185), (-0.11, 0.120), r1],
                 colors["tail"], 0.98, rays=17, ray_color=(196, 142, 30), ray_alpha=0.35)
    margin = smoothstep(0.020, 0.044, np.abs(c.Y) - (0.030 + np.clip(-c.U, 0, 1) * 0.36))
    c.over(colors["black"], tail * margin * 0.95)
    dorsal = p.fin([p.top(0.80), p.top(0.55), p.top(0.30), p.top(0.09)],
                   [p.top(0.80), (0.72, -0.268), (0.56, -0.292), (0.38, -0.278),
                    (0.20, -0.215), (0.075, -0.125), p.top(0.09)],
                   colors["fin"], 0.95, rays=26, ray_color=(16, 40, 108), ray_alpha=0.32)
    anal = p.fin([p.bot(0.56), p.bot(0.30), p.bot(0.09)],
                 [p.bot(0.56), (0.47, 0.275), (0.34, 0.262), (0.19, 0.205), (0.075, 0.122), p.bot(0.09)],
                 colors["fin"], 0.95, rays=20, ray_color=(16, 40, 108), ray_alpha=0.32)
    for fin, line in ((dorsal, [p.top(0.80), (0.72, -0.268), (0.56, -0.292), (0.38, -0.278), (0.20, -0.215), (0.075, -0.125)]),
                      (anal, [p.bot(0.56), (0.47, 0.275), (0.34, 0.262), (0.19, 0.205), (0.075, 0.122)])):
        c.over(colors["black"], c.lines([spline(line)], 0.022) * fin * 0.85)
    p.fin([p.bot(0.70), p.bot(0.62)],
          [p.bot(0.70), (0.60, 0.285), (0.555, 0.268), p.bot(0.62)],
          colors["fin"], 0.90, rays=5, tip=colors["black"])
    p.body(_tang_flank)
    p.head()
    p.pectoral((0.745, 0.035), 0.165, (44, 100, 206), 0.72, 0.42, tip=colors["tail"])


_PAINTERS.update({
    "blue_tang": _tang,
    "ocellaris_clownfish": _clown,
    "royal_gramma": _gramma,
    "firefish": _firefish,
    "banggai_cardinal": _cardinal,
})
