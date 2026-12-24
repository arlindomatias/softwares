"""Glass catfish, Java loach and goldstripe rasbora (shop species). Registers itself in ``fish``."""

from __future__ import annotations

import math

import numpy as np

from .fish import ANATOMY, _PAINTERS, Anatomy, _Painter, rgbf
from .paint import blend, curve, smoothstep, spline

ANATOMY["glass_catfish"] = Anatomy(
    top=((0, -0.030), (0.15, -0.045), (0.40, -0.072), (0.62, -0.090), (0.78, -0.096), (0.90, -0.072),
         (0.97, -0.036), (1.0, -0.006)),
    bottom=((0, 0.026), (0.15, 0.048), (0.40, 0.092), (0.60, 0.122), (0.74, 0.130), (0.86, 0.104),
            (0.95, 0.060), (1.0, 0.016)),
    eye=(0.900, -0.004), eye_r=0.036, iris=(186, 196, 190), gill=0.800,
    mouth=((1.0, 0.004), (0.955, 0.022)), scale_strength=0.0, amp=0.030, gloss=0.42, extent=(1.80, 0.74),
)
ANATOMY["java_loach"] = Anatomy(
    top=((0, -0.036), (0.15, -0.044), (0.40, -0.050), (0.70, -0.051), (0.88, -0.044), (0.96, -0.030),
         (0.99, -0.014), (1.0, 0.002)),
    bottom=((0, 0.036), (0.15, 0.044), (0.40, 0.051), (0.70, 0.052), (0.88, 0.044), (0.96, 0.034),
            (0.99, 0.024), (1.0, 0.012)),
    eye=(0.935, -0.016), eye_r=0.012, iris=(96, 72, 48), gill=0.860,
    mouth=((0.995, 0.014), (0.965, 0.026)), scale_strength=0.0, amp=0.060, gloss=0.26,
    extent=(1.50, 0.46), waves=7.2, shorten=0.05,
)
ANATOMY["goldstripe_rasbora"] = Anatomy(
    top=((0, -0.040), (0.10, -0.048), (0.28, -0.084), (0.46, -0.118), (0.60, -0.126), (0.76, -0.108),
         (0.89, -0.074), (0.96, -0.044), (0.99, -0.022), (1.0, -0.004)),
    bottom=((0, 0.038), (0.10, 0.048), (0.28, 0.086), (0.46, 0.124), (0.62, 0.134), (0.77, 0.112),
            (0.89, 0.074), (0.96, 0.044), (0.99, 0.022), (1.0, 0.004)),
    eye=(0.878, -0.016), eye_r=0.050, iris=(226, 196, 110), gill=0.785,
    mouth=((1.0, -0.004), (0.94, 0.016)), scale_size=0.042, scale_strength=0.10, gloss=0.34,
    extent=(1.72, 0.72),
)


# ------------------------------------------------------------ glass catfish
def _glass_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    sp, V = p.sp, p.V
    col = np.empty((*U.shape, 3), dtype=np.float32)
    col[:] = sp.colors["body"]
    # Rainbow sheen when the light hits the flank.
    sheen = p.noise(U, Y, 7.0, 1)
    col = blend(col, sp.colors["stripe"], smoothstep(0.45, 0.80, sheen) * 0.45)
    col = blend(col, (214, 190, 226), smoothstep(0.55, 0.25, sheen) * 0.25)
    # Muscle blocks: fine chevrons.
    f = ((U + np.abs(V + 0.15) * 0.030) / 0.030) % 1.0
    col *= (1.0 - 0.14 * np.exp(-((f - 0.5) / 0.14) ** 2) * smoothstep(0.80, 0.70, U))[..., None]
    # Only the head and the silver gut sac are opaque.
    gut = smoothstep(1.15, 0.75, np.hypot((U - 0.765) / 0.085, (Y - 0.048) / 0.062))
    head = smoothstep(0.79, 0.87, U)
    col = blend(col, sp.colors["belly"], np.maximum(gut, head * 0.55))
    col = blend(col, (120, 132, 128), head * smoothstep(-0.2, -0.9, V) * 0.6)
    edge = smoothstep(0.72, 0.98, np.abs(V))
    p.see = np.clip(0.24 + 0.22 * edge + 0.72 * gut + 0.56 * head, 0.0, 0.96)
    return col


def _spine(u: float) -> float:
    return float(curve(((0.0, -0.002), (0.4, -0.014), (0.8, -0.030), (0.9, -0.024)), np.array([u]))[0])


def _glass(p: _Painter) -> None:
    c, fin = p.c, p.sp.colors["fin"]
    p.forked_tail(fin, 0.30, 0.215, 0.130, 0.090, ray_alpha=0.34)
    # The anal fin runs along the whole belly edge.
    p.fin([p.bot(0.63), p.bot(0.45), p.bot(0.25), p.bot(0.05)],
          [p.bot(0.63), (0.56, 0.172), (0.36, 0.158), (0.16, 0.112), (0.02, 0.066), p.bot(0.05)],
          fin, 0.26, rays=26, ray_alpha=0.34)
    p.fin([p.top(0.74), p.top(0.70)], [p.top(0.74), (0.705, -0.150), p.top(0.70)], fin, 0.34, rays=2)
    p.body(_glass_flank)
    # Skeleton seen through the body: spine, ribs and the spines above it.
    bones = []
    for i in range(27):
        u = 0.05 + i * 0.027
        y = _spine(u)
        bones.append([(u, y), (u - 0.022, y + (p.bot(u)[1] - y) * 0.62)])
        bones.append([(u, y), (u - 0.020, y + (p.top(u)[1] - y) * 0.62)])
    c.over((226, 234, 226), c.lines(bones, 0.0055, taper=0.4) * p.mask * 0.42)
    back = [(float(u), _spine(float(u))) for u in np.linspace(0.0, 0.86, 14)]
    c.over((74, 86, 84), c.lines([[(u, y + 0.006) for u, y in back]], 0.012) * p.mask * 0.42)
    c.over((240, 246, 240), c.lines([back], 0.010) * p.mask * 0.80)
    p.head()
    p.pectoral((0.775, 0.050), 0.120, fin, 0.26, 0.40)
    w = 0.016 * math.sin(p.phase)
    feelers = [spline([(0.985, -0.004), (1.07, -0.050 + w * 0.4), (1.17, -0.070 + w), (1.27, -0.050 + w * 1.6)]),
               spline([(0.975, 0.004), (1.06, -0.012 - w * 0.4), (1.16, -0.002 - w), (1.24, 0.030 - w * 1.4)])]
    c.over((206, 214, 206), c.lines(feelers, 0.011, taper=0.4) * 0.82)


# --------------------------------------------------------------- Java loach
def _loach_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    sp, V = p.sp, p.V
    back = rgbf(sp.colors["back"])
    col = np.empty((*U.shape, 3), dtype=np.float32)
    col[:] = sp.colors["body"]
    col = blend(col, back, smoothstep(0.10, -0.75, V))
    col = blend(col, sp.colors["belly"], smoothstep(0.35, 0.90, V) * 0.85)
    col = blend(col, back * 0.75, smoothstep(0.55, 0.80, p.noise(U, Y, 20.0, 2)) * 0.30)
    col = blend(col, sp.colors["belly"], smoothstep(0.90, 1.0, U) * 0.35)
    return blend(col, back * 0.55, smoothstep(0.075, 0.0, U) * 0.70)   # dark tail root


def _loach(p: _Painter) -> None:
    c, fin = p.c, p.sp.colors["fin"]
    r0, r1 = p.top(0.04), p.bot(0.04)
    p.fin([r0, (0.02, 0.0), r1], [r0, (-0.055, -0.052), (-0.100, -0.034), (-0.108, 0.0), (-0.100, 0.034),
                                  (-0.055, 0.052), r1], fin, 0.62, rays=9, ray_alpha=0.36, flutter=0.004)
    # Dorsal and anal fins sit far back in this genus.
    p.fin([p.top(0.36), p.top(0.28)], [p.top(0.36), (0.315, -0.095), (0.275, -0.086), p.top(0.28)], fin, 0.50,
          rays=5, flutter=0.004)
    p.fin([p.bot(0.25), p.bot(0.18)], [p.bot(0.25), (0.205, 0.092), (0.170, 0.084), p.bot(0.18)], fin, 0.50,
          rays=4, flutter=0.004)
    p.body(_loach_flank)
    p.head()
    p.pectoral((0.845, 0.030), 0.065, fin, 0.46, 0.45)
    w = 0.006 * math.sin(p.phase)
    barbels = [[(0.992, 0.010), (1.020, 0.016 + w), (1.040, 0.034 + w)],
               [(0.985, 0.020), (1.004, 0.036 - w), (1.012, 0.056 - w)],
               [(0.970, 0.028), (0.978, 0.046 + w), (0.972, 0.062 + w)]]
    c.over(rgbf(p.sp.colors["belly"]) * 0.9, c.lines([spline(b) for b in barbels], 0.008, taper=0.4) * 0.9)


# ------------------------------------------------------- goldstripe rasbora
def _goldstripe_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    sp, V = p.sp, p.V
    col = np.empty((*U.shape, 3), dtype=np.float32)
    col[:] = sp.colors["body"]
    col = blend(col, sp.colors["back"], smoothstep(-0.25, -0.80, V))
    col = blend(col, sp.colors["belly"], smoothstep(0.20, 0.80, V))
    cy = curve(((0.0, -0.002), (0.35, -0.010), (0.70, -0.026), (0.90, -0.030), (1.0, -0.012)), U)
    dark = np.exp(-((Y - cy - 0.018) / 0.011) ** 2) * smoothstep(0.90, 0.80, U)
    col = blend(col, sp.colors["line"], dark * 0.78)
    gold = np.exp(-((Y - cy + 0.006) / 0.013) ** 2) * smoothstep(0.97, 0.86, U)
    return blend(col, sp.colors["stripe"], gold * (0.75 + 0.25 * p.noise(U, Y, 26.0, 4)))


def _goldstripe(p: _Painter) -> None:
    fin, clear = p.sp.colors["fin"], (240, 226, 190)
    p.forked_tail(fin, 0.46, 0.260, 0.170, 0.090, tip=clear, ray_alpha=0.32)
    p.fin([p.top(0.55), p.top(0.42)], [p.top(0.55), (0.470, -0.258), (0.405, -0.236), (0.395, -0.170), p.top(0.42)],
          fin, 0.46, rays=8, tip=clear)
    p.fin([p.bot(0.36), p.bot(0.22)], [p.bot(0.36), (0.300, 0.200), (0.250, 0.178), p.bot(0.22)], fin, 0.44,
          rays=7, tip=clear)
    p.fin([p.bot(0.59), p.bot(0.53)], [p.bot(0.59), (0.500, 0.206), (0.470, 0.180), p.bot(0.53)], fin, 0.42,
          rays=4, tip=clear)
    p.body(_goldstripe_flank)
    p.head()
    p.pectoral((0.750, 0.052), 0.125, clear, 0.28, 0.45)


_PAINTERS["glass_catfish"] = _glass
_PAINTERS["java_loach"] = _loach
_PAINTERS["goldstripe_rasbora"] = _goldstripe
