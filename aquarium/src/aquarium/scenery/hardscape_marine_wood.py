"""Marine driftwood: smooth curves and limbs welded into one lit relief."""

from __future__ import annotations

import numpy as np

from . import hardscape_marine_relief as R
from . import hardscape_paint as P

F = np.float32
BARK, WORN, HEART, CUT = (R.lin(c) for c in ((118, 88, 68), (166, 138, 112), (58, 42, 38), (176, 150, 120)))
CRUST, MAUVE, TURF = (R.lin(c) for c in ((178, 104, 126), (128, 90, 126), (92, 98, 48)))


def bezier(p0, p1, p2, p3, n: int) -> np.ndarray:
    t = np.linspace(0.0, 1.0, n)[:, None]
    a, b, c, d = (np.array(p, np.float32) for p in (p0, p1, p2, p3))
    return (1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t ** 2 * c + t ** 3 * d


def catmull(points: list, per: int = 24) -> np.ndarray:
    """Smooth centripetal-ish curve through the capsule chain."""
    p = [np.array(points[0], np.float32) * 2 - np.array(points[1], np.float32)]
    p += [np.array(q, np.float32) for q in points]
    p.append(np.array(points[-1], np.float32) * 2 - np.array(points[-2], np.float32))
    out = []
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = p[i - 1], p[i], p[i + 1], p[i + 2]
        for t in np.linspace(0, 1, per, endpoint=False):
            out.append(0.5 * (2 * p1 + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    out.append(p[-2])
    return np.array(out, np.float32)


def resample(pts: np.ndarray, step: float = 1.5) -> np.ndarray:
    seg = np.hypot(*np.diff(pts, axis=0).T)
    along = np.concatenate([[0], np.cumsum(seg)])
    t = np.arange(0, along[-1], step)
    return np.stack([np.interp(t, along, pts[:, 0]), np.interp(t, along, pts[:, 1])], 1)


def wobble(pts: np.ndarray, rng: np.random.Generator, amp: float, knots: int = 6) -> np.ndarray:
    n = len(pts)
    seg = np.gradient(pts, axis=0)
    norm = np.stack([-seg[:, 1], seg[:, 0]], axis=1)
    norm /= np.maximum(np.hypot(norm[:, 0], norm[:, 1]), 1e-4)[:, None]
    off = np.interp(np.linspace(0, knots - 1, n), np.arange(knots), rng.uniform(-amp, amp, knots))
    return pts + norm * off[:, None]


class Tree:
    """Limbs that share one height field: height, distance along, across and girth."""

    def __init__(self, win: P.Window, noise: P.Noise) -> None:
        self.pt = R.Patch(win)
        shape = self.pt.shape
        self.noise = noise
        self.z = np.full(shape, -30, F)
        self.s, self.d = np.zeros(shape, F), np.zeros(shape, F)
        self.cover = np.zeros(shape, F)
        self.knots: list[tuple[float, float, float]] = []       # x, y, radius
        self.cuts: list[tuple[float, float, float, float]] = []  # x, y, radius, direction of the limb

    def limb(self, pts: np.ndarray, hw: np.ndarray, start: float, lift: float = 0.0) -> None:
        pt, pad = self.pt, float(hw.max()) + 7
        w = pt.sub(pts[:, 0].min() - pad, pts[:, 1].min() - pad, pts[:, 0].max() + pad, pts[:, 1].max() + pad)
        x, y = np.broadcast_arrays(pt.x[:, w[1]], pt.y[w[0]])
        best, near = np.full(x.shape, 1e9, F), np.zeros(x.shape, np.int32)
        for k in range(len(pts)):      # nearest point of the centre line, by small windows
            q = pt.sub(pts[k, 0] - pad, pts[k, 1] - pad, pts[k, 0] + pad, pts[k, 1] + pad)
            q = tuple(slice(max(a.start - b.start, 0), max(a.stop - b.start, 0)) for a, b in zip(q, w))
            d2 = (x[q] - pts[k, 0]) ** 2 + (y[q] - pts[k, 1]) ** 2
            closer = d2 < best[q]
            best[q] = np.where(closer, d2, best[q])
            near[q] = np.where(closer, k, near[q])
        along = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]).astype(F)
        tan = np.gradient(pts, axis=0)
        tan /= np.maximum(np.hypot(tan[:, 0], tan[:, 1]), 1e-4)[:, None]
        s = along[near] + start + (x - pts[near, 0]) * tan[near, 0] + (y - pts[near, 1]) * tan[near, 1]
        d = (x - pts[near, 0]) * -tan[near, 1] + (y - pts[near, 1]) * tan[near, 0]
        girth = hw[near] * (1 + 0.42 * (self.noise.fbm(s, np.sign(d) * 40, 19, 2, offset=start) - 0.5))
        girth += (self.noise.fbm(x, y, 5, 2, offset=31) - 0.5) * 1.4
        dist = np.sqrt(best)
        rise = girth * girth - dist * dist
        z = np.where(rise > 0, np.sqrt(np.maximum(rise, 0)) + lift, -30)
        front = z > self.z[w]
        self.s[w] = np.where(front, s, self.s[w])
        self.d[w] = np.where(front, d, self.d[w])
        k = 2.5
        h = P.clip01(0.5 + 0.5 * (z - self.z[w]) / k)
        self.z[w] = self.z[w] + (z - self.z[w]) * h + k * h * (1 - h)
        self.cover[w] = np.maximum(self.cover[w], P.clip01((girth - dist) * R.SS + 0.5))

    def paint(self, cv: P.Canvas, water: float) -> None:
        pt, noise, s, d = self.pt, self.noise, self.s, self.d
        twist = d + s * 0.10
        grain = noise.fbm(s, twist * 4.2, 30, 3, offset=401)
        crack = np.exp(-(np.abs(noise.fbm(s * 0.5, twist * 2.6, 26, 3, offset=409) - 0.5) / 0.035) ** 2)
        z = self.z + (grain - 0.5) * 4.5 + np.sin(twist * 1.1 + grain * 9) * 0.35 - crack * 1.8
        heart = np.zeros(pt.shape, F)
        for kx, ky, kr in self.knots:                       # swollen lip round a sunken eye
            w = pt.sub(kx - kr * 3, ky - kr * 3, kx + kr * 3, ky + kr * 3)
            r = np.hypot((pt.x[:, w[1]] - kx) * 0.8, (pt.y[w[0]] - ky) * 1.15) / kr
            r = r * (0.86 + 0.28 * noise.fbm(*np.broadcast_arrays(pt.x[:, w[1]], pt.y[w[0]]), 5, 2, offset=419))
            z[w] += kr * (0.42 * np.exp(-((r - 1.0) / 0.42) ** 2) - 0.75 * np.exp(-(r / 0.55) ** 2))
            z[w] += 0.30 * np.sin(r * 9) * np.exp(-((r - 1.1) / 0.7) ** 2)
            heart[w] = np.maximum(heart[w], np.exp(-(r / 0.62) ** 2))
        cut = np.zeros(pt.shape, F)
        ring = np.zeros(pt.shape, F)
        for cx, cy, cr, a in self.cuts:                     # weathered face of a broken stub
            w = pt.sub(cx - cr * 2, cy - cr * 2, cx + cr * 2, cy + cr * 2)
            dx, dy = pt.x[:, w[1]] - cx, pt.y[w[0]] - cy
            u, v = dx * np.cos(a) + dy * np.sin(a), dy * np.cos(a) - dx * np.sin(a)
            r = np.hypot(u / 0.62, v) / cr
            face = P.clip01((1 - r) * cr * 0.9)
            z[w] = z[w] + (float(self.z[w].max()) * 0.8 + u * 0.5 - z[w]) * face
            cut[w], ring[w] = np.maximum(cut[w], face), np.where(face > 0, np.sin(r * cr * 2.4), ring[w])
        crust = P.smoothstep(pt.fbm(noise, 19, 4, 431, 0.65), 0.52, 0.62)
        tuft = P.smoothstep(pt.fbm(noise, 24, 3, 443), 0.52, 0.66)
        wet = P.smoothstep(pt.y, water + 8, water + 40)
        z = z + crust * wet * 1.1 + tuft * wet * (pt.fbm(noise, 2.4, 2, 449) - 0.3) * 1.8
        lamp, sky, upward = R.light(np.where(self.cover > 0, z, -8), 30)

        def lay(a: np.ndarray, b: np.ndarray, t: np.ndarray) -> np.ndarray:
            return a + (b - a) * t[..., None]

        col = lay(np.broadcast_to(BARK, pt.shape + (3,)), WORN, P.smoothstep(grain, 0.48, 0.72) * 0.75)
        col = lay(col, HEART, P.clip01(crack * 0.8 + P.smoothstep(grain, 0.46, 0.26) * 0.5))
        col = lay(col, HEART * 0.7, heart * 0.9)
        col = lay(col, CUT * (0.82 + 0.18 * ring)[..., None], cut * 0.85)
        film = P.smoothstep(pt.fbm(noise, 34, 3, 473), 0.42, 0.62) * P.smoothstep(upward, 0.05, 0.75) * (1 - wet) * (1 - cut)
        col = lay(col, TURF * (0.6 + 0.8 * pt.fbm(noise, 2.2, 2, 479))[..., None], film * 0.62)
        col = col * (1 - wet[..., None] * np.array([0.42, 0.32, 0.20], F))
        hue = pt.fbm(noise, 50, 2, 461)
        col = lay(col, lay(np.broadcast_to(CRUST, col.shape), MAUVE, P.smoothstep(hue, 0.4, 0.6)) * 0.85,
                  crust * wet * 0.68)
        speck = 0.55 + 0.9 * pt.fbm(noise, 2.6, 2, 467)
        col = lay(col, TURF * speck[..., None], tuft * wet * (1 - crust) * P.clip01(0.5 + upward) * 0.85)
        pt.over(cv, R.develop(col, lamp, sky), self.cover)
