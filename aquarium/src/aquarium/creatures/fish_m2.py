"""Betta, ram cichlid and golden pencilfish (milestone 2). Registers itself in ``fish``.

Same recipe as the first five fish: an outline (``Anatomy``), a flank painter and the fins.
"""

from __future__ import annotations

import math

import numpy as np

from .fish import ANATOMY, _PAINTERS, Anatomy, _Painter, rgbf
from .paint import blend, curve, smoothstep, spline

ANATOMY["betta"] = Anatomy(
    top=((0, -0.068), (0.12, -0.090), (0.30, -0.122), (0.50, -0.140), (0.70, -0.132), (0.84, -0.108),
         (0.94, -0.074), (0.985, -0.046), (1.0, -0.026)),
    bottom=((0, 0.062), (0.12, 0.086), (0.30, 0.118), (0.50, 0.136), (0.70, 0.126), (0.84, 0.098),
            (0.94, 0.062), (0.985, 0.030), (1.0, 0.010)),
    eye=(0.862, -0.036), eye_r=0.050, iris=(176, 150, 86), gill=0.775,
    mouth=((1.0, -0.016), (0.945, 0.004)), scale_size=0.034, scale_strength=0.10,
    amp=0.030, gloss=0.30, extent=(2.40, 1.30),
)
ANATOMY["ramirezi"] = Anatomy(
    top=((0, -0.060), (0.10, -0.088), (0.28, -0.158), (0.45, -0.212), (0.62, -0.226), (0.78, -0.196),
         (0.90, -0.130), (0.965, -0.076), (0.995, -0.036), (1.0, -0.010)),
    bottom=((0, 0.058), (0.10, 0.088), (0.28, 0.158), (0.45, 0.212), (0.62, 0.222), (0.78, 0.186),
            (0.90, 0.122), (0.96, 0.076), (0.99, 0.040), (1.0, 0.012)),
    eye=(0.858, -0.048), eye_r=0.062, iris=(204, 52, 44), gill=0.745,
    mouth=((1.0, -0.004), (0.945, 0.024)), scale_size=0.040, scale_strength=0.08,
    amp=0.016, gloss=0.28, extent=(1.80, 1.12),
)
ANATOMY["pencilfish"] = Anatomy(
    top=((0, -0.030), (0.10, -0.038), (0.30, -0.058), (0.50, -0.072), (0.70, -0.074), (0.85, -0.060),
         (0.95, -0.040), (0.99, -0.020), (1.0, -0.004)),
    bottom=((0, 0.030), (0.10, 0.038), (0.30, 0.058), (0.50, 0.070), (0.70, 0.070), (0.85, 0.056),
            (0.95, 0.036), (0.99, 0.018), (1.0, 0.004)),
    eye=(0.885, -0.012), eye_r=0.040, iris=(206, 176, 96), gill=0.80,
    mouth=((1.0, -0.002), (0.965, 0.010)), scale_size=0.036, scale_strength=0.05,
    amp=0.016, gloss=0.30, extent=(1.62, 0.52),
)


# -------------------------------------------------------------------- betta
def _betta_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    sp, V = p.sp, p.V
    col = np.empty((*U.shape, 3), dtype=np.float32)
    col[:] = (44, 62, 170)
    col = blend(col, (22, 28, 108), smoothstep(-0.10, -0.95, V))
    col = blend(col, (70, 78, 188), smoothstep(0.15, 0.85, V) * 0.8)
    sheen = rgbf(sp.colors["sheen"])
    # Iridescent scale glints: turquoise in the middle of the flank, violet toward the tail.
    glint = smoothstep(0.55, 0.9, p.noise(U, Y, 30.0, 4))
    col = blend(col, (70, 190, 214), glint * 0.35 * smoothstep(0.2, 0.7, U))
    col = blend(col, sheen, np.exp(-((V + 0.15) / 0.40) ** 2) * p.noise(U, Y, 12.0, 2) * 0.45)
    col = blend(col, (96, 52, 164), smoothstep(0.35, 0.0, U) * 0.45)
    # Dark head, red-tinged gill edge and throat.
    col = blend(col, (30, 30, 104), smoothstep(0.76, 0.90, U) * smoothstep(-0.2, -0.8, V) * 0.5)
    col = blend(col, (150, 36, 86), smoothstep(0.35, 0.95, V) * smoothstep(0.70, 0.88, U) * 0.30)
    return col


def _betta(p: _Painter) -> None:
    sp, c = p.sp, p.c
    deep = rgbf((176, 22, 44))
    edge = (110, 12, 42)
    flare = p.variant == 1            # display: fins fanned wider, gill covers pushed out
    k = 1.14 if flare else 1.0
    ph = p.phase
    r0, r1 = p.top(0.04), p.bot(0.04)

    def sheen(mask: np.ndarray, cx: float, cy: float, rx: float, ry: float) -> None:
        """Blue iridescence near the body, fading into the red."""
        c.over(rgbf((52, 60, 190)), c.ellipse((cx, cy), rx, ry, 1.0) * mask * 0.42)

    # Halfmoon caudal: a D-shaped fan about 0.65 x the body long, rays ripple with the beat.
    n = 13
    fan = []
    for i, t in enumerate(np.linspace(-1.42 * k, 1.42 * k, n)):
        r = 0.66 + 0.03 * math.sin(ph - i * 0.7)
        fan.append((-r * math.cos(t) * 0.95, r * math.sin(t) * 0.70))
    mask = p.fin([r0, (0.02, 0.0), r1], [r0] + fan + [r1], deep, 0.66, rays=30, tip=edge,
                 ray_alpha=0.42, flutter=0.050)
    sheen(mask, 0.0, 0.0, 0.22, 0.12)
    # Dorsal: long, flowing back, attached along the back.
    dk = 1.0 + 0.12 * (k - 1.0) / 0.14
    p.fin([p.top(0.60), p.top(0.40), p.top(0.22), p.top(0.06)],
          [p.top(0.60), (0.54, -0.20 * dk), (0.40, -0.31 * dk), (0.22, -0.33 * dk), (0.04, -0.29 * dk),
           (-0.08, -0.20 * dk), p.top(0.06)], deep, 0.66, rays=18, tip=edge, ray_alpha=0.42, flutter=0.030)
    # Anal fin: a long veil along the belly, trailing back.
    p.fin([p.bot(0.62), p.bot(0.42), p.bot(0.22), p.bot(0.06)],
          [p.bot(0.62), (0.54, 0.22 * dk), (0.40, 0.34 * dk), (0.22, 0.36 * dk), (0.04, 0.31 * dk),
           (-0.08, 0.20 * dk), p.bot(0.06)], deep, 0.66, rays=18, tip=edge, ray_alpha=0.42, flutter=0.030)
    # Ventral (pelvic) fins: long thin threads.
    for dx, al in ((0.0, 0.85), (0.04, 0.60)):
        pts = spline([(0.70 + dx, 0.115), (0.62 + dx, 0.22), (0.50 + dx, 0.32 + 0.012 * math.sin(ph)),
                      (0.38 + dx, 0.40 + 0.025 * math.sin(ph - 1.0))])
        c.over(deep * 1.1, c.lines([pts], 0.022, taper=0.2) * al)
    p.body(_betta_flank)
    p.head()
    if flare:   # gill covers pushed out: a dark red crescent behind the eye
        c.over(rgbf((150, 30, 64)), c.poly(spline([(0.80, -0.10), (0.73, -0.02), (0.70, 0.10), (0.76, 0.19),
                                                   (0.84, 0.13), (0.82, 0.0)])) * 0.88)
    p.pectoral((0.745, 0.050), 0.13, (180, 100, 140), 0.30, 0.40)


# ----------------------------------------------------------------- ramirezi
def _ram_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    sp, V = p.sp, p.V
    gold = rgbf(sp.colors["body"])
    col = np.empty((*U.shape, 3), dtype=np.float32)
    col[:] = gold
    col = blend(col, (96, 130, 196), smoothstep(0.62, 0.20, U) * 0.85)           # blue-violet rear
    col = blend(col, (150, 150, 190), smoothstep(0.35, 0.05, U) * 0.30)
    col = blend(col, (186, 144, 70), smoothstep(-0.25, -0.95, V) * 0.85)         # darker olive back
    col = blend(col, (226, 110, 80), smoothstep(0.25, 0.90, V) * smoothstep(0.35, 0.85, U) * 0.70)
    col = blend(col, (240, 168, 120), smoothstep(0.55, 1.0, V) * 0.45)           # belly blush
    # Electric-blue spangles scattered over the back half, strongest on the flank above the middle.
    for freq, salt, amt in ((46.0, 11, 1.0), (30.0, 12, 0.7)):
        sp_m = smoothstep(0.74, 0.88, p.noise(U, Y, freq, salt))
        sp_m *= smoothstep(0.90, 0.55, U) * smoothstep(0.95, 0.35, V) * smoothstep(0.02, 0.2, U)
        col = blend(col, (86, 176, 255), np.clip(sp_m * amt, 0, 1) * 0.95)
        col = blend(col, (200, 240, 255), np.clip(sp_m * amt, 0, 1) * 0.30 * (p.noise(U, Y, 70.0, 5)))
    col = blend(col, (240, 190, 84), smoothstep(0.66, 0.82, U) * 0.55)
    # Black bar: from the crown through the red eye down to the chin, slightly slanted.
    ex, ey = p.an.eye
    bx = ex + (Y - ey) * 0.26
    bar = smoothstep(0.046, 0.028, np.abs(U - bx)) * smoothstep(-1.05, -0.78, V) * smoothstep(0.88, 0.55, V)
    col = blend(col, (22, 22, 30), bar * 0.95)
    # Black spot below the dorsal fin.
    d = np.hypot((U - 0.56) / 0.058, (Y + 0.115) / 0.052)
    col = blend(col, (24, 24, 34), smoothstep(1.15, 0.80, d) * 0.92)
    return col


def _ram(p: _Painter) -> None:
    sp, c = p.sp, p.c
    amber, red = (230, 164, 74), (220, 60, 50)
    r0, r1 = p.top(0.04), p.bot(0.04)

    def spangle(mask: np.ndarray, freq: float, salt: int) -> None:
        dots = smoothstep(0.76, 0.88, p.noise(c.U, c.Y, freq, salt)) * mask
        c.over((100, 190, 255), dots * 0.75)

    # Round tail with fine rays.
    tail = p.fin([r0, (0.02, 0.0), r1],
                 [r0, (-0.07, -0.14), (-0.16, -0.10), (-0.20, 0.0), (-0.16, 0.10), (-0.07, 0.14), r1],
                 (214, 150, 110), 0.50, rays=14, tip=(246, 214, 180), flutter=0.010)
    # Dorsal: tall pointed front rays, soft rays shortening backwards to a slightly pointed rear.
    dorsal = p.fin([p.top(0.72), p.top(0.50), p.top(0.28), p.top(0.08)],
                   [p.top(0.72), (0.69, -0.36), (0.62, -0.41), (0.52, -0.37), (0.40, -0.325), (0.28, -0.29),
                    (0.16, -0.25), (0.04, -0.22), (-0.02, -0.17), p.top(0.08)],
                   amber, 0.62, rays=15, tip=red, ray_alpha=0.50, flutter=0.012)
    spangle(dorsal, 40.0, 14)
    # First 3-4 spines are black and stiff.
    spines = [[p.top(0.73 - 0.035 * i), (0.715 - 0.060 * i, -0.335 + 0.035 * i)]
              for i in range(4)]
    c.over((16, 16, 26), c.lines(spines, 0.011, taper=0.4) * 0.95)
    c.over((24, 24, 34), c.poly([p.top(0.73), (0.70, -0.37), (0.62, -0.405), (0.56, -0.30), p.top(0.56)]) * dorsal * 0.28)
    # Anal fin, mirrored and a little shorter.
    anal = p.fin([p.bot(0.64), p.bot(0.44), p.bot(0.26), p.bot(0.08)],
                 [p.bot(0.64), (0.60, 0.31), (0.52, 0.355), (0.42, 0.325), (0.30, 0.285), (0.18, 0.245),
                  (0.06, 0.20), (-0.01, 0.15), p.bot(0.08)],
                 amber, 0.60, rays=13, tip=red, ray_alpha=0.50, flutter=0.012)
    spangle(anal, 40.0, 15)
    # Pelvic fins: black-blue with a white leading edge.
    s = math.sin(p.phase)
    pel = p.fin([(0.665, 0.19), (0.610, 0.205)],
                [(0.665, 0.19), (0.610, 0.33), (0.545, 0.43 + 0.012 * s), (0.50, 0.40), (0.610, 0.205)],
                (26, 30, 64), 0.88, rays=5, tip=(14, 16, 32), ray_alpha=0.4, flutter=0.006)
    c.over((246, 248, 255), c.lines([spline([(0.665, 0.19), (0.610, 0.33), (0.548, 0.425 + 0.012 * s)])], 0.011, taper=0.4) * 0.95)
    p.body(_ram_flank)
    p.head()
    e = p.an.eye
    ring = c.ellipse(e, p.an.eye_r * 1.30, p.an.eye_r * 1.30, 0.12) * (1.0 - c.ellipse(e, p.an.eye_r * 0.96, p.an.eye_r * 0.96, 0.1))
    c.over((214, 58, 44), ring * 0.5)
    c.over((140, 190, 250), c.ellipse((0.985, 0.006), 0.020, 0.012, 0.5) * p.mask * 0.7)
    p.pectoral((0.745, 0.075), 0.150, (240, 190, 150), 0.30, 0.45)


# --------------------------------------------------------------- pencilfish
def _pencil_flank(p: _Painter, U: np.ndarray, Y: np.ndarray) -> np.ndarray:
    sp, V = p.sp, p.V
    back = rgbf(sp.colors["back"])
    col = np.empty((*U.shape, 3), dtype=np.float32)
    col[:] = back
    col = blend(col, (130, 100, 48), smoothstep(-0.45, -1.0, V) * 0.9)
    col = blend(col, rgbf(sp.colors["belly"]), smoothstep(0.35, 0.95, V))
    col = blend(col, (240, 214, 130), np.exp(-((V + 0.55) / 0.14) ** 2) * 0.55)      # golden line above the stripe
    # Dark midline stripe, snout to tail base, a little wider toward the rear.
    cy = curve(((0.0, 0.0), (0.5, 0.002), (0.9, 0.004), (1.0, 0.004)), U)
    w = curve(((0.0, 0.026), (0.3, 0.024), (0.7, 0.022), (1.0, 0.012)), U)
    d = np.abs(Y - cy - 0.004) / w
    col = blend(col, rgbf(sp.colors["stripe"]), smoothstep(1.15, 0.80, d) * 0.96)
    col = blend(col, (246, 232, 190), np.exp(-((Y - cy - w * 1.55) / 0.007) ** 2) * 0.35)
    return col


def _pencil(p: _Painter) -> None:
    sp, c = p.sp, p.c
    red, fin = rgbf(sp.colors["red"]), sp.colors["fin"]
    # Caudal: the lower lobe is red, the upper lobe carries the stripe's tail.
    mask = p.forked_tail(fin, 0.38, 0.18, 0.100, 0.060, ray_alpha=0.34)
    c.over(red, mask * smoothstep(0.0, 0.05, c.Y) * (c.U < 0.0) * 0.62)
    p.fin([p.top(0.52), p.top(0.36)], [p.top(0.52), (0.46, -0.145), (0.38, -0.130), p.top(0.36)],
          (214, 120, 84), 0.52, rays=6, tip=(244, 196, 160))
    p.fin([p.bot(0.46), p.bot(0.32)], [p.bot(0.46), (0.40, 0.140), (0.33, 0.126), p.bot(0.32)],
          red * 1.05, 0.62, rays=6, tip=(244, 170, 140))
    p.fin([p.bot(0.66), p.bot(0.60)], [p.bot(0.66), (0.60, 0.120), (0.55, 0.100), p.bot(0.60)],
          red, 0.60, rays=3)
    p.body(_pencil_flank)
    p.head()
    p.pectoral((0.80, 0.030), 0.085, fin, 0.24, 0.45)


_PAINTERS["betta"] = _betta
_PAINTERS["ramirezi"] = _ram
_PAINTERS["pencilfish"] = _pencil
