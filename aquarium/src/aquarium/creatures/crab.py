"""Red devil crab (Geosesarma hagen), front three-quarter view from slightly above.

The sprite is nearly symmetric, so mirroring for ``facing`` is harmless; the larger claw is on
the right. ``variant`` 0 holds the claws low, 1 raises them open (alert, defence, display).
"""

from __future__ import annotations

import math

import numpy as np
import pygame

from aquarium.core.species import Species

from .paint import Canvas, Noise, Point, blend, smoothstep, spline
from .shade import paint_part

TAU = 2.0 * math.pi
EXTENT = (3.3, 1.80)
GROUND = 0.47

_SHELL = [(0.10, -0.37), (0.30, -0.435), (0.70, -0.435), (0.90, -0.37), (0.995, -0.20), (1.005, 0.0),
          (0.94, 0.135), (0.70, 0.195), (0.30, 0.195), (0.06, 0.135), (-0.005, 0.0), (0.005, -0.20)]


def ell(cx: float, cy: float, rx: float, ry: float, rot: float = 0.0, n: int = 16) -> list[Point]:
    """Polygon approximating an ellipse, optionally rotated."""
    out = []
    cr, sr = math.cos(rot), math.sin(rot)
    for i in range(n):
        a = TAU * i / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append((cx + x * cr - y * sr, cy + x * sr + y * cr))
    return out


def render_crab(sp: Species, frame: int, n_frames: int, out_len: float, ss: int,
                noise: Noise, variant: int = 0) -> pygame.Surface:
    """One premultiplied frame of the walking cycle."""
    ph = TAU * frame / n_frames
    c = Canvas(out_len, ss, EXTENT)
    U, Y = c.U, c.Y
    shell = np.array(sp.colors["carapace"], dtype=np.float32) * 1.25
    claw = np.array(sp.colors["claw"], dtype=np.float32)
    leg = np.array(sp.colors["legs"], dtype=np.float32) * 1.2

    # Legs: four per side, an alternating gait; knees up and out, feet planted on the ground.
    def legs(side: int, order: range, tone: float) -> None:
        for i in order:
            lift = max(0.0, math.sin(ph + i * math.pi * 0.5 + (math.pi if side > 0 else 0.0)))
            slide = math.cos(ph + i * math.pi * 0.5 + (math.pi if side > 0 else 0.0))
            ys = -0.30 + i * 0.11
            x0 = 0.02 if side < 0 else 0.98
            reach = 0.52 + i * 0.07
            knee = (x0 + side * (0.28 + 0.03 * i), ys - 0.14 - lift * 0.04)
            foot = (x0 + side * reach + side * slide * 0.04, GROUND - 0.015 * (3 - i) - lift * 0.10)
            mid = (knee[0] + side * 0.03, (knee[1] + foot[1]) * 0.5 + 0.02)
            pts = spline([(x0, ys), knee, mid, foot])
            c.over(leg * tone, c.lines([pts], 0.064, taper=0.42) * 0.97)
            c.over(leg * tone * 1.28, c.lines([spline([knee, mid, foot])], 0.020, taper=0.3) * 0.40)
            c.over((250, 200, 150), c.ellipse(knee, 0.026, 0.020, 0.6) * 0.22)
    for side in (-1, 1):
        legs(side, range(0, 2), 0.78)

    # Carapace: dark red-brown with orange mottling, H-shaped grooves and a pale front rim.
    pts = spline(_SHELL + _SHELL[:2], 6)
    cu, cy = (U - 0.5) / 0.5, (Y + 0.12) / 0.34
    n1 = noise(U, Y, 14.0, 2)
    field = blend(np.broadcast_to(shell, (c.h, c.w, 3)), shell * 0.62, smoothstep(0.35, 0.8, n1) * 0.35)
    field = blend(field, (196, 70, 38), smoothstep(0.4, 0.9, noise(U, Y, 9.0, 6)) * 0.30)
    field = blend(field, (236, 150, 70), smoothstep(0.7, 0.95, noise(U, Y, 18.0, 7)) * 0.18)
    grooves = np.exp(-((np.abs(U - 0.5) - 0.17) / 0.012) ** 2) * (np.abs(Y + 0.16) < 0.17)
    grooves += np.exp(-((Y + 0.17) / 0.011) ** 2) * (np.abs(U - 0.5) < 0.19)
    field = blend(field, shell * 0.35, np.clip(grooves, 0, 1) * 0.65)
    field = blend(field, (232, 168, 96), smoothstep(0.10, 0.19, Y) * smoothstep(0.22, 0.17, Y) * 0.38)
    paint_part(c, pts, shell, soft=0.11, field=field, spec=0.55)

    # Eye stalks with yellow eyes, raised at the front edge.
    for ex in (0.31, 0.69):
        c.over(shell * 0.7, c.lines([[(ex, 0.14), (ex + (0.02 if ex > 0.5 else -0.02), 0.0)]], 0.062, taper=0.8) * 0.95)
        e = (ex + (0.025 if ex > 0.5 else -0.025), -0.025)
        c.over(sp.colors["eye"], c.ellipse(e, 0.068, 0.066, 0.18))
        c.over((250, 224, 120), c.ellipse((e[0] - 0.012, e[1] - 0.015), 0.045, 0.040, 0.5) * 0.45)
        c.over((16, 12, 10), c.ellipse((e[0] + 0.002, e[1] + 0.008), 0.034, 0.034, 0.2))
        c.over((255, 255, 250), c.ellipse((e[0] - 0.010, e[1] - 0.012), 0.012, 0.011, 0.4) * 0.95)
    for side in (-1, 1):
        legs(side, range(2, 4), 1.0)

    # Claws: large on the right, smaller on the left; open and raised in variant 1.
    def arm(shoulder: Point, elbow: Point, wrist: Point, width: float) -> None:
        c.over(claw * 0.8, c.lines([spline([shoulder, elbow, wrist])], width, taper=0.9) * 0.98)
        c.over(claw * 1.25, c.lines([spline([shoulder, elbow, wrist])], width * 0.35, taper=0.7) * 0.34)

    def chela(centre: Point, size: float, ang: float, gape: float) -> None:
        cx, cy = centre
        da = ang
        palm = ell(cx, cy, 0.19 * size, 0.135 * size, da)
        for sgn in (-1, 1):
            a = da + sgn * gape
            tip = (cx + math.cos(a) * 0.30 * size, cy + math.sin(a) * 0.30 * size)
            base = (cx + math.cos(da) * 0.10 * size, cy + math.sin(da) * 0.10 * size)
            c.over(claw * 0.88, c.lines([[base, tip]], 0.095 * size, taper=0.30) * 0.98)
            c.over((250, 224, 190), c.ellipse(tip, 0.012 * size, 0.012 * size, 0.6) * 0.55)
        paint_part(c, palm, claw, soft=0.05, spec=0.5)

    raised = variant == 1
    bob = 0.012 * math.sin(ph)
    if raised:
        arm((0.93, 0.04), (1.25, 0.10 + bob), (1.28, -0.10), 0.095)
        chela((1.25, -0.27 + bob), 0.80, -math.pi * 0.5 + 0.12, 0.40)
        arm((0.07, 0.04), (-0.20, 0.10 - bob), (-0.22, -0.06), 0.080)
        chela((-0.19, -0.22 - bob), 0.62, -math.pi * 0.5 - 0.12, 0.38)
    else:
        arm((0.93, 0.06), (1.22, 0.15), (1.20, 0.28), 0.095)
        chela((1.18, 0.38 + bob * 0.5), 0.80, math.pi * 0.5 - 0.10, 0.36)
        arm((0.07, 0.06), (-0.20, 0.15), (-0.18, 0.27), 0.080)
        chela((-0.16, 0.36 - bob * 0.5), 0.62, math.pi * 0.5 + 0.10, 0.34)
    # Mouthparts twitching under the eyes.
    c.over((70, 24, 22), c.lines([[(0.43, 0.16), (0.50, 0.19 + 0.008 * math.sin(ph * 2)), (0.57, 0.16)]], 0.018) * 0.7)
    return c.surface()
