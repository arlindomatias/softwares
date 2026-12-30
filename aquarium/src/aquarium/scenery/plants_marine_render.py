"""Small software renderer for reef life: dense surface samples splatted into a z-buffer.

Units are final pixels, y up, z towards the viewer. Every colony shares one light: a lamp from
above and slightly in front, a blue sky dome and a little glow through thin tissue.
"""
from __future__ import annotations

import math

import numpy as np
import pygame

F = np.float32
TAU = 2 * math.pi
RGB = tuple[int, int, int]
SS = 3                                  # subpixels per pixel
DENSITY = 3.7                           # surface samples per pixel, along each axis
TILT = math.radians(21)                 # the viewer looks slightly down
UP = np.array([0, math.cos(TILT), -math.sin(TILT)], F)
EYE = np.array([0, math.sin(TILT), math.cos(TILT)], F)
WARM = np.array([0.66, 0.50, 0.50], F)


def unit(v: np.ndarray) -> np.ndarray:
    return v / (np.sqrt((v * v).sum(-1, keepdims=True)) + 1e-6)


KEY = unit(np.array([-0.26, 0.86, 0.44], F))


# ------------------------------------------------------------------ helpers
def smooth(a: float, b: float, x) -> np.ndarray:
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def lin(rgb) -> np.ndarray:
    return (np.asarray(rgb, F) / 255) ** F(2.2)


def mix(a: np.ndarray, b: np.ndarray, t) -> np.ndarray:
    return a + (b - a) * np.asarray(t, F)[..., None]


def tone(rgb: RGB, light: float = 0.0, dark: float = 0.0, grey: float = 0.0) -> RGB:
    """A lighter, darker or greyer relative of a colour."""
    c = np.asarray(rgb, float)
    c = c + (np.array([240, 230, 222]) - c) * light
    c = c + (np.array([44, 34, 52]) - c) * dark
    c = c + (c.mean() - c) * grey
    return tuple(int(v) for v in c)


def jitter(rng: np.random.Generator, rgb: RGB, amount: float) -> RGB:
    c = np.asarray(rgb, float) * (1 + rng.uniform(-amount, amount)) * (1 + rng.uniform(-amount, amount, 3) * 0.5)
    return tuple(int(v) for v in np.clip(c, 0, 255))


def _basis(n: int, cells: int, periodic: bool) -> np.ndarray:
    """Cubic B-spline weights from a random lattice to n samples."""
    x = np.arange(n) / (n if periodic else max(1, n - 1)) * cells
    i = np.minimum(x.astype(int), cells - 1)
    f = x - i
    w = np.stack([(1 - f) ** 3, 3 * f**3 - 6 * f**2 + 4,
                  -3 * f**3 + 3 * f**2 + 3 * f + 1, f**3]) / 6
    m = np.zeros((n, cells if periodic else cells + 3), F)
    for k in range(4):
        j = (i + k) % cells if periodic else i + k
        np.add.at(m, (np.arange(n), j), w[k])
    return m


def noise(rng: np.random.Generator, shape: tuple[int, int], cy: float, cx: float,
          wrap: bool = True) -> np.ndarray:
    """Smooth noise, about -1..1, cy by cx cells, periodic along x."""
    a = _basis(shape[0], max(1, int(cy)), False)
    b = _basis(shape[1], max(3 if wrap else 1, int(cx)), wrap)
    g = rng.uniform(-1, 1, (a.shape[1], b.shape[1])).astype(F)
    return (a @ g @ b.T) * F(1.7)


def ring_noise(rng: np.random.Generator, n: int, cells: int) -> np.ndarray:
    return noise(rng, (4, n), 1, cells)[1]


def spots(rng: np.random.Generator, shape: tuple[int, int], cy: float, cx: float,
          density: float) -> np.ndarray:
    """Scattered soft dots of uneven size, 0..1, periodic along x."""
    a = _basis(shape[0], max(1, int(cy)), False)
    b = _basis(shape[1], max(3, int(cx)), True)
    k = (a.shape[1], b.shape[1])
    g = (rng.random(k) < density) * rng.uniform(0.9, 2.4, k)
    return np.clip(a @ g.astype(F) @ b.T, 0, 1)


def blur(a: np.ndarray, r: float) -> np.ndarray:
    """Separable gaussian on (H, W) or (H, W, C)."""
    k = max(1, int(math.ceil(r * 2.2)))
    w = np.exp(-0.5 * (np.arange(-k, k + 1) / r) ** 2).astype(F)
    w /= w.sum()
    for ax in (0, 1):
        pad = [(0, 0)] * a.ndim
        pad[ax] = (k, k)
        p = np.pad(a, pad)
        n = a.shape[ax]
        out = np.zeros_like(a)
        for i in range(2 * k + 1):
            out += w[i] * (p[i:i + n] if ax == 0 else p[:, i:i + n])
        a = out
    return a


def grid_normals(p: np.ndarray, wrap: bool = True) -> np.ndarray:
    """Normals of a (rows, cols) sheet; the renderer turns them towards the viewer."""
    dv = np.gradient(p, axis=0)
    if wrap:
        du = np.roll(p, -1, 1) - np.roll(p, 1, 1)
    else:
        du = np.gradient(p, axis=1)
    return unit(np.cross(dv, du))


# ------------------------------------------------------------------ scene
class Scene:
    """Collects surface samples: position, normal, linear albedo, glow, cavity."""

    def __init__(self) -> None:
        self.parts: list[tuple[np.ndarray, ...]] = []

    def add(self, p, n, rgb, glow=0.15, cav=1.0) -> None:
        k = p.shape[:-1]
        self.parts.append((
            p.reshape(-1, 3).astype(F), n.reshape(-1, 3).astype(F),
            np.broadcast_to(rgb, k + (3,)).reshape(-1, 3).astype(F),
            np.broadcast_to(np.asarray(glow, F), k).ravel(),
            np.broadcast_to(np.asarray(cav, F), k).ravel()))

    def render(self, w: int, h: int, lean: float = 0.0, seed: int = 0,
               gloss: float = 0.05, held: bool = False, box: tuple | None = None,
               split: int | None = None) -> tuple:
        """RGBA floats fitted inside w by h, and the pixel of them that sits on the ground.

        A `held` plant keeps its true size and hangs from (or stands on) its own origin. `box` fixes the
        picture (x0, x1, y0, y1 on screen) so that frames match; see `render_split` for `split`."""
        p, n, rgb, glow, cav = (np.concatenate(c) for c in zip(*self.parts))
        if lean:
            c, s = math.cos(lean), math.sin(lean)
            turn = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], F)
            p, n = p @ turn, n @ turn
        sx, sy, sz = p[:, 0], p @ UP, p @ EYE
        x0, x1, y0, y1 = (float(v) for v in (sx.min(), sx.max(), sy.min(), sy.max()))
        if box:
            x0, x1, y0, y1 = box
        k = 1.0 if held else min(w / (x1 - x0), h / (y1 - y0), 1.12)
        w, h = int((x1 - x0) * k) + 4, int((y1 - y0) * k) + 4
        W, H = w * SS, h * SS
        ix = ((sx - x0) * k * SS + 2 * SS).astype(np.int64)
        iy = ((y1 - sy) * k * SS + 2 * SS).astype(np.int64)
        cell = iy * W + ix
        zb = np.full(W * H, -1e9, F)
        np.maximum.at(zb, cell, sz)
        win = np.full(W * H, -1, np.int64)
        front = np.nonzero(sz >= zb[cell])[0]
        win[cell[front]] = front
        win = self._close(win.reshape(H, W), zb.reshape(H, W)).ravel()
        mask = win >= 0
        vis = win[mask]
        P, N = p[vis], n[vis]
        N = np.where((N @ EYE)[:, None] < 0, -N, N)

        # Soften normals a little: light scatters inside living tissue.
        nm = np.zeros((H, W, 3), F)
        nm.reshape(-1, 3)[mask] = N
        soft = unit(blur(nm, SS * 0.7)).reshape(-1, 3)[mask]
        N = unit(N * 0.65 + soft * 0.35)

        sky, lamp = self._light(p, P, N, mask, W)
        buf = np.zeros((H, W, 3), F)
        flat = buf.reshape(-1, 3)
        flat[mask, 0], flat[mask, 1], flat[mask, 2] = sky, lamp, 1
        sm = blur(buf, SS * 0.6)
        sm = (sm[..., :2] / (sm[..., 2:] + 1e-4)).reshape(-1, 2)[mask]
        sky, lamp = sm[:, 0], sm[:, 1]

        alb, g, cv = rgb[vis], glow[vis], cav[vis]
        spec = np.clip(N @ unit(KEY + EYE), 0, 1) ** 22 * lamp * gloss
        rim = (1 - np.clip(N @ EYE, 0, 1)) ** 2.5 * (0.25 + 0.75 * sky)
        light = (sky[:, None] * np.array([0.40, 0.48, 0.62], F)
                 + lamp[:, None] * np.array([1.30, 1.20, 1.07], F)
                 + np.clip(0.4 - N[:, 1:2], 0, 1.4) * np.array([0.085, 0.080, 0.085], F) + 0.03)
        col = alb * light * cv[:, None]
        # Thin tissue passes light and warms the shaded side.
        col += alb * WARM * (g * (0.25 + 0.75 * sky) * cv)[:, None]
        col += (alb * 0.6 + 0.03) * (rim * 0.26 * cv)[:, None]
        col += (spec * cv)[:, None] * np.array([0.9, 0.96, 1.0], F)
        col = col / (1 + 0.28 * col)

        out = np.zeros((W * H, 4), F)
        out[mask, :3] = np.clip(col, 0, 1)
        out[mask, 3] = 1
        out = blur(out.reshape(H, W, 4), SS * 0.30).reshape(h, SS, w, SS, 4).mean((1, 3))
        a = out[..., 3:]
        c = np.clip(out[..., :3] / np.maximum(a, 1e-4), 0, 1) ** (1 / 2.2)
        out = np.concatenate([c, np.clip(a, 0, 1)], 2)
        if split is not None:
            share = blur((win.reshape(H, W) >= split).astype(F), SS * 0.30).reshape(h, SS, w, SS).mean((1, 3))
            return out, np.clip(share / np.maximum(a[..., 0], 1e-4), 0, 1), 2 - x0 * k, 2 + y1 * k
        if held or abs(lean) > 0.5:                   # grows sideways or hangs: held at its own root
            return out, 2 - x0 * k, 2 + y1 * k
        self._sink(out, seed)
        return out, 2 - x0 * k, h - 7

    def render_split(self, split: int, box: tuple, gloss: float = 0.05) -> tuple[np.ndarray, np.ndarray, float, float]:
        """As a held `render` in a fixed box, plus the share of every pixel owned by samples from `split` on."""
        return self.render(0, 0, gloss=gloss, held=True, box=box, split=split)

    @staticmethod
    def _close(win: np.ndarray, zb: np.ndarray) -> np.ndarray:
        """Fill pinholes: a subpixel that lies behind three of its neighbours takes one of them."""
        for _ in range(2):
            z = np.pad(zb, 1, constant_values=-1e9)
            i = np.pad(win, 1, constant_values=-1)
            zs = np.stack([z[:-2, 1:-1], z[2:, 1:-1], z[1:-1, :-2], z[1:-1, 2:]])
            hole = (zs > zb + 1.6).sum(0) >= 3
            pick = zs.argmax(0)
            ns = np.stack([i[:-2, 1:-1], i[2:, 1:-1], i[1:-1, :-2], i[1:-1, 2:]])
            y, x = np.nonzero(hole)
            win, zb = win.copy(), zb.copy()
            win[y, x], zb[y, x] = ns[pick[y, x], y, x], zs[pick[y, x], y, x]
        return win

    @staticmethod
    def _light(p: np.ndarray, P: np.ndarray, N: np.ndarray, mask: np.ndarray, W: int):
        """Dome of shadow maps. Neighbouring subpixels take different maps; a blur joins them."""
        sub = p[::max(1, min(6, len(p) // 60000))]
        dirs = []
        for i in range(16):
            y = 1 - (i + 0.5) / 16 * 0.95
            r, a = math.sqrt(1 - y * y), i * 2.39996
            dirs.append((np.array([r * math.cos(a), y, r * math.sin(a)], F), 0))
        for i in range(8):
            r, a = 0.22 * math.sqrt((i + 0.5) / 8), i * 2.39996
            dirs.append((unit(KEY + np.array([r * math.cos(a), 0, r * math.sin(a)], F)), 1))
        at = np.nonzero(mask)[0]
        phase = (at % W + 2 * (at // W)) % 4
        groups = [np.nonzero(phase == q)[0] for q in range(4)]
        total = np.zeros((2, len(P)), F)
        weight = np.zeros((2, 4), F)
        res = 1.25
        for j, (d, kind) in enumerate(dirs):
            q = j % 4
            who = groups[q]
            weight[kind, q] += 1 if kind else 0.55
            if not len(who):
                continue
            Pq, Nq = P[who], N[who]
            u = unit(np.cross(d, np.array([0.3, 0.1, 1], F)))
            uv = (np.stack([u, np.cross(d, u)], 1) / res).astype(F)
            a, b = sub @ uv, (Pq + Nq * F(1.2)) @ uv
            lo = np.minimum(a.min(0), b.min(0)) - 1
            a, b = (a - lo).astype(np.int64), (b - lo).astype(np.int64)
            nx = int(max(a[:, 0].max(), b[:, 0].max())) + 1
            ny = int(max(a[:, 1].max(), b[:, 1].max())) + 1
            sm = np.full(nx * ny, -1e9, F)
            np.maximum.at(sm, a[:, 1] * nx + a[:, 0], sub @ d)
            c = Nq @ d
            gap = sm[b[:, 1] * nx + b[:, 0]] - (Pq @ d + c * F(1.2))
            lit = 1 - smooth(1.0, 3.5, gap)
            if kind:
                total[1, who] += lit * np.clip((c + 0.3) / 1.3, 0, 1) ** 1.3
            else:
                total[0, who] += lit * np.clip((c + 0.25) / 1.25, 0, 1)
        return total[0] / weight[0, phase], total[1] / weight[1, phase]

    @staticmethod
    def _sink(img: np.ndarray, seed: int) -> None:
        """Let the lower edge break up unevenly so the foot grips the rock instead of resting on it."""
        h, w = img.shape[:2]
        rng = np.random.default_rng(seed + 5)
        depth = 3.0 + 3.0 * noise(rng, (4, w), 1, max(3, w // 9))[1] + 1.0 * noise(rng, (4, w), 1, max(4, w // 3))[1]
        y = np.arange(h, dtype=F)[:, None]
        fade = np.clip((h - 2 - depth - y) / 3.0 + 0.5, 0, 1)
        img[..., 3] *= fade
        img[..., :3] *= 1 - 0.30 * smooth(12, 0, h - 2 - y)[..., None]


def surface(img: np.ndarray) -> pygame.Surface:
    data = (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)
    return pygame.image.frombytes(data.tobytes(), (img.shape[1], img.shape[0]), "RGBA")


# ------------------------------------------------------------------ many round branches at once
def _per(v, m: int) -> np.ndarray:
    v = np.asarray(v, F)
    return np.broadcast_to(v, (m,) + v.shape[1:]) if v.ndim else np.full(m, v, F)


def tubes(scene: Scene, rng: np.random.Generator, a, b, c, r0, r1, col0, col1, *, bump: float = 0.0,
          cell: float = 2.4, glow: float = 0.2, cav0: float = 1.0, tip: float = 0.0,
          tip_col=None, vary: float = 0.12, density: float = DENSITY) -> None:
    """Round-ended branches along curves a-b-c. Only the half facing the viewer is sampled."""
    m = len(a)
    if not m:
        return
    r0, r1, cav0 = _per(r0, m), _per(r1, m), _per(cav0, m)
    col0, col1 = (np.broadcast_to(np.asarray(v, F), (m, 3)) for v in (col0, col1))
    length = (np.linalg.norm(c - a, axis=1) + np.linalg.norm(b - a, axis=1)
              + np.linalg.norm(c - b, axis=1)) / 2 + 1e-3
    rows = np.ceil(length * density).astype(int) + 2
    arc = 3.9
    cols = np.maximum(4, np.ceil(arc * np.maximum(r0, r1) * density)).astype(int)
    who = np.repeat(np.arange(m), rows)
    row = np.arange(len(who)) - np.repeat(np.cumsum(rows) - rows, rows)
    t = ((row + 0.5) / rows[who]).astype(F)
    # Pack rows toward the rounded end so it stays closed.
    A, B, C = a[who], b[who], c[who]
    q = t[:, None]
    pos = (1 - q) ** 2 * A + 2 * q * (1 - q) * B + q * q * C
    tan = unit(2 * (1 - q) * (B - A) + 2 * q * (C - B) + 1e-5)
    e2 = unit(EYE - (tan @ EYE)[:, None] * tan + UP * 1e-3)
    e1 = np.cross(e2, tan)
    rad = r0[who] + (r1 - r0)[who] * t
    left = (1 - t) * length[who]
    f = np.clip(left / (rad + 1e-4), 0, 1)
    cap = np.sqrt(np.clip(1 - (1 - f) ** 2, 0, 1))
    shade = 1 + vary * rng.uniform(-1, 1, m).astype(F)
    # Expand rows to points.
    cr = cols[who]
    pr = np.repeat(np.arange(len(who)), cr)
    ci = np.arange(len(pr)) - np.repeat(np.cumsum(cr) - cr, cr)
    th = (((ci + 0.5) / cr[pr] - 0.5) * arc).astype(F)
    cs, sn = np.cos(th)[:, None], np.sin(th)[:, None]
    radial = e2[pr] * cs + e1[pr] * sn
    R = (rad * cap)[pr]
    cp = cap[pr]
    n = radial * cp[:, None] + tan[pr] * (1 - f[pr])[:, None]
    bl = who[pr]
    rgb = mix(col0[bl], col1[bl], t[pr]) * shade[bl][:, None]
    cav = cav0[bl] + (1 - cav0[bl]) * smooth(0, 0.7, t[pr])
    if bump:
        # Staggered cups on the skin, like coral polyps.
        s = (t * length[who])[pr] / cell
        k = np.floor(s)
        v = th * rad[pr] / cell + 0.5 * (k % 2) + bl * 0.37
        kv = np.floor(v)
        h = np.sin(k * 12.99 + kv * 78.23 + bl * 37.7).astype(F) * 43758.5
        h = h - np.floor(h)                   # uneven spacing and size, so the skin never looks knitted
        ds, dv = s - k - 0.5 + (h - 0.5) * 0.5, v - kv - 0.5 + (h * 7 % 1 - 0.5) * 0.5
        cup = (np.exp(-(ds * ds + dv * dv) * 9) * (0.45 + 0.75 * (h * 13 % 1))).astype(F)
        R = R + bump * cup
        n = n + (tan[pr] * ds[:, None] + (e1[pr] * cs - e2[pr] * sn) * dv[:, None]) * (cup * 5 * min(1.0, bump))[:, None]
        rgb = mix(rgb * 0.88, np.minimum(rgb * 1.35 + 0.03, 1), cup)
    if tip:
        rgb = mix(rgb, lin(tip_col), smooth(tip, 0.3, left[pr] / 1.0) * 0.8)
    p = pos[pr] + radial * R[:, None]
    scene.add(p, unit(n), rgb, glow, cav)
