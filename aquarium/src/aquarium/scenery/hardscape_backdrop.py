"""Back wall: the generated image when present, else a procedural planted wall.

Owner: hardscape agent.
"""

from __future__ import annotations

import math
import random
from pathlib import Path

import numpy as np
import pygame

from aquarium.core import config as C

from . import hardscape_paint as P
from .hardscape_land import Palette

W, H = C.WIDTH, C.HEIGHT
WY = float(C.WATER_TOP)

BACKDROP_PATH = Path(__file__).resolve().parents[3] / "assets" / "backdrop.png"


def build_backdrop(noise: P.Noise) -> tuple[pygame.Surface, Palette]:
    """Opaque 1280x720 back wall and the palette the foreground should use."""
    if BACKDROP_PATH.is_file():
        try:
            return _from_image(pygame.image.load(str(BACKDROP_PATH)))
        except pygame.error as err:
            print(f"[hardscape] cannot load {BACKDROP_PATH}: {err}; using the procedural wall")
    return _procedural(noise), Palette()


# -------------------------------------------------------------------- image path
def _from_image(img: pygame.Surface) -> tuple[pygame.Surface, Palette]:
    img = img.convert() if pygame.display.get_surface() else img
    iw, ih = img.get_size()
    scale = max(W / iw, H / ih)
    size = (max(W, round(iw * scale)), max(H, round(ih * scale)))
    full = pygame.Surface(img.get_size(), 0, 32)
    full.blit(img, (0, 0))
    full = pygame.transform.smoothscale(full, size)
    cropped = full.subsurface(((size[0] - W) // 2, (size[1] - H) // 2, W, H)).copy()
    cropped = pygame.transform.gaussian_blur(cropped, 2)  # depth of field

    arr = pygame.surfarray.array3d(cropped).transpose(1, 0, 2).astype(np.float32)
    palette = _match_palette(arr)
    y = np.arange(H, dtype=np.float32)[:, None]
    # Mild darkening, stronger under water and towards the bottom.
    dim = 0.88 - 0.08 * P.smoothstep(y, WY - 30, WY + 60) - 0.12 * P.clip01((y - WY) / (H - WY))
    arr *= np.broadcast_to(dim, (H, W))[:, :, None]
    return P.to_surface(arr), palette


def _match_palette(arr: np.ndarray) -> Palette:
    """Nudge the foreground colours towards the cast and greens of the image."""
    pal = Palette()
    lum_w = P.rgb(0.30, 0.59, 0.11)
    top = arr[: H // 4].reshape(-1, 3)
    mean = top.mean(axis=0)
    cast = mean / max(1.0, float(mean @ lum_w))
    pal.tint = np.clip(1.0 + (cast - 1.0) * 0.30, 0.88, 1.12).astype(np.float32)
    px = arr[::3, ::3].reshape(-1, 3)
    green = px[(px[:, 1] > px[:, 0] * 1.04) & (px[:, 1] > px[:, 2] * 1.12) & (px[:, 1] > 40)]
    if len(green) > 500:
        med = np.median(green, axis=0).astype(np.float32)
        hue = med / max(1.0, float(med @ lum_w))
        for name in ("moss_dark", "moss", "moss_light"):
            base = getattr(pal, name)
            matched = hue * float(base @ lum_w)
            setattr(pal, name, (base * 0.6 + matched * 0.4).astype(np.float32))
    return pal


# --------------------------------------------------------------- procedural path
def _cork_wall(noise: P.Noise) -> np.ndarray:
    """Cork bark plates and dark stone with moss, as a half-size float image
    (it sits out of focus anyway)."""
    rng = noise.rng
    x = np.arange(0, W, 2, dtype=np.float32)[None, :]
    y = np.arange(0, H, 2, dtype=np.float32)[:, None]
    x, y = np.broadcast_arrays(x, y)
    cw, ch = 74.0, 150.0
    seeds = P.jittered_seeds(rng, 0, 0, W, H, cw, ch)
    wx = (x + (noise.fbm(x, y, 70.0, 3, offset=301.0) - 0.5) * 54.0).astype(np.float32)
    wy = (y + (noise.fbm(x, y, 110.0, 3, offset=311.0) - 0.5) * 70.0).astype(np.float32)
    f1, f2, idx = P.voronoi(wx, wy, seeds, cw, ch, (0, 0), margin=40, step=2)
    gap = f2 - f1
    plate = P.clip01(gap / 30.0)
    ridges = noise.fbm(wx * 3.2, wy * 0.55, 46.0, 3, offset=321.0)
    lumps = noise.fbm(x, y, 34.0, 4, offset=331.0)
    height = 11.0 * np.sqrt(plate * (2.0 - plate)) + ridges * 17.0 + lumps * 12.0
    light = P.shade((height * 0.5).astype(np.float32), ambient=0.40, diffuse=0.85)
    tone = rng.uniform(0.75, 1.20, len(seeds)).astype(np.float32)
    col = P.rgb(92, 72, 54) * (tone[idx] * (0.70 + 0.60 * noise.fbm(x, y, 90.0, 3, offset=341.0)))[:, :, None]
    col = P.mix(col, P.rgb(62, 62, 60), P.smoothstep(noise.fbm(x, y, 190.0, 3, offset=351.0), 0.46, 0.62))
    col = col * light[:, :, None]
    col *= (1.0 - 0.45 * (1.0 - P.smoothstep(gap, 0.0, 14.0)))[:, :, None]
    # Moss colonies.
    moss = P.smoothstep(noise.fbm(x, y, 130.0, 4, offset=361.0), 0.50, 0.66)
    tuft = noise.fbm(x, y, 11.0, 3, offset=371.0)
    moss = P.clip01(moss * (0.2 + 1.7 * P.smoothstep(tuft, 0.34, 0.66)))
    m_col = P.mix(P.rgb(30, 44, 26) * np.ones_like(col), P.rgb(88, 112, 50), P.smoothstep(tuft, 0.4, 0.72))
    m_col *= (P.shade((tuft * 6.5).astype(np.float32), 0.5, 0.75))[:, :, None]
    return P.mix(col, m_col, moss)


def _leaf(surf: pygame.Surface, x: float, y: float, ang: float, length: float, width: float,
          color: tuple[int, int, int], droop: float = 0.0, vein: bool = True) -> None:
    """Pointed, curved leaf from its base, two half-blades in two tones."""
    spine, left, right = [], [], []
    n = 6
    px, py, a = x, y, ang
    for i in range(n + 1):
        t = i / n
        half = width * 0.5 * math.sin(math.pi * min(1.0, 0.08 + t * 0.92)) ** 0.75
        nx, ny = -math.sin(a), math.cos(a)
        spine.append((px, py))
        left.append((px + nx * half, py + ny * half))
        right.append((px - nx * half, py - ny * half))
        a += droop / n * (1.0 if math.cos(ang) >= 0 else -1.0)
        px += math.cos(a) * length / n
        py += math.sin(a) * length / n
    dark = tuple(int(c * 0.76) for c in color)
    pygame.draw.polygon(surf, color, left + spine[::-1])
    pygame.draw.polygon(surf, dark, right + spine[::-1])
    if vein and width > 6:
        light = tuple(min(255, int(c * 1.22)) for c in color)
        pygame.draw.lines(surf, light, False, spine[:-1], max(1, int(width / 14)))


def _shade_color(rng: random.Random, base: tuple[int, int, int], spread: float = 0.22):
    k = 1.0 + (rng.random() * 2.0 - 1.0) * spread
    return (min(255, int(base[0] * k)), min(255, int(base[1] * k)), min(255, int(base[2] * k)))


def _fern(surf, rng, x: float, y: float, ang: float, length: float, base, fine: bool) -> None:
    """One frond: arching stem with paired leaflets (boston) or tiny fans (maidenhair)."""
    n = 13
    a = ang
    side_sign = 1.0 if math.cos(ang) >= 0 else -1.0
    px, py = x, y
    pts = [(px, py)]
    color = _shade_color(rng, base)
    for i in range(1, n + 1):
        t = i / n
        a += side_sign * float(rng.uniform(0.04, 0.13))
        px += math.cos(a) * length / n
        py += math.sin(a) * length / n
        pts.append((px, py))
        size = length * (0.17 if not fine else 0.10) * (1.0 - t * 0.7)
        for side in (-1.0, 1.0):
            if fine:
                for _ in range(3):
                    lx = px + float(rng.uniform(-size, size))
                    ly = py + side * float(rng.uniform(0, size))
                    r = float(rng.uniform(3.2, 6.0))
                    pygame.draw.ellipse(surf, _shade_color(rng, color, 0.28), (lx - r, ly - r * 0.8, r * 2, r * 1.6))
            else:
                _leaf(surf, px, py, a + side * 1.15, size * 1.5, size * 0.55,
                      _shade_color(rng, color, 0.10), droop=0.4, vein=False)
    pygame.draw.lines(surf, tuple(int(c * 0.6) for c in color), False, pts, 2)


def _bromeliad(surf, rng, x: float, y: float, size: float, heart: tuple[int, int, int]) -> None:
    """Rosette of arched strap leaves, green outside and pink-red at the heart."""
    for ring, (count, scale, color) in enumerate((
            (11, 1.0, (70, 104, 52)), (8, 0.74, (104, 108, 56)), (7, 0.50, heart),
            (5, 0.30, tuple(min(255, int(c * 1.18)) for c in heart)))):
        for i in range(count):
            t = (i + float(rng.uniform(0.2, 0.8))) / count
            ang = -math.pi - 0.35 + t * (math.pi + 0.7)
            droop = float(rng.uniform(0.5, 1.1)) * (1.0 - ring * 0.22)
            _leaf(surf, x, y, ang, size * scale * float(rng.uniform(0.8, 1.1)), size * 0.17,
                  _shade_color(rng, color, 0.14), droop=droop)


def _pothos_vine(surf, rng, x: float, y: float, length: float) -> None:
    pts = [(x, y)]
    n = int(length / 16)
    for i in range(n):
        x += float(rng.uniform(-9, 9))
        y += 16.0
        pts.append((x, y))
        side = 1 if i % 2 else -1
        size = float(rng.uniform(17, 30)) * (1.0 - 0.4 * i / max(1, n))
        ang = math.pi / 2 - side * float(rng.uniform(0.6, 1.3))
        _leaf(surf, x, y, ang, size, size * 0.72, _shade_color(rng, (80, 118, 54), 0.2), droop=0.35)
    pygame.draw.lines(surf, (72, 82, 46), False, pts, 2)


def _layer(height: int, scale: int = 2) -> pygame.Surface:
    s = pygame.Surface((W * scale, height * scale), pygame.SRCALPHA)
    s.fill((40, 56, 36, 0))  # transparent but plant coloured: no dark fringes
    return s


def _emersed(noise: P.Noise, surf: pygame.Surface, far: bool) -> None:
    """Planting of the humid top band, drawn at 2x size."""
    rng = random.Random(int(noise.rng.integers(1 << 30)))
    k = 2.0
    dim = 0.66 if far else 1.0

    def c(col):
        if far:
            return (int(col[0] * dim * 0.94), int(col[1] * dim), int(col[2] * dim * 1.12))
        return col

    clusters = 22 if far else 13
    for i in range(clusters):
        x = (i + float(rng.uniform(0.1, 0.9))) / clusters * W
        if x < 380 and (not far) and rng.random() < 0.5:
            continue
        y = float(rng.uniform(20, WY - 20 if far else WY - 45))
        kind = rng.random()
        fine = kind < 0.45
        base = c((92, 128, 62)) if fine else c((70, 108, 50))
        fronds = rng.randint(5, 9)
        for _ in range(fronds):
            ang = float(rng.uniform(-math.pi * 1.08, math.pi * 0.08))
            _fern(surf, rng, x * k, y * k, ang, float(rng.uniform(46, 100)) * k * (0.8 if far else 1.0),
                  base, fine)
    if far:
        return
    for x, y, size, heart in ((556, 112, 50, (164, 72, 84)), (872, 74, 62, (176, 66, 70)),
                              (1148, 124, 54, (170, 88, 104)), (318, 52, 34, (156, 82, 68)),
                              (1004, 148, 36, (150, 118, 60))):
        _bromeliad(surf, rng, x * k, y * k, size * k, heart)
    for x, length in ((470, 108), (700, 150), (742, 84), (962, 130), (1236, 196), (1262, 140), (640, 66)):
        _pothos_vine(surf, rng, x * k, -10, length * k)
    # Cushion moss and dark lava lumps low in the band.
    for _ in range(420):
        x = float(rng.uniform(0, W))
        y = float(rng.uniform(WY - 62, WY + 8))
        if noise.fbm(np.float32(x), np.float32(y), 90.0, 2, offset=381.0) < 0.54:
            continue
        for _j in range(7):
            r = float(rng.uniform(2.5, 8.0)) * k
            px = (x + float(rng.gauss(0, 10))) * k
            py = (y + float(rng.gauss(0, 5))) * k
            col = _shade_color(rng, (58, 84, 38), 0.25)
            pygame.draw.ellipse(surf, col, (px - r, py - r * 0.6, r * 2, r * 1.3))
            pygame.draw.ellipse(surf, _shade_color(rng, (100, 126, 56), 0.2),
                                (px - r * 0.6, py - r * 0.6, r * 1.1, r * 0.6))


def _roots(surf: pygame.Surface, rng) -> None:
    """Spider wood and hanging roots across the back wall."""
    def branch(x, y, ang, length, width, depth):
        pts = [(x, y)]
        for _ in range(8):
            ang += float(rng.uniform(-0.4, 0.4))
            x += math.cos(ang) * length / 8
            y += math.sin(ang) * length / 8
            pts.append((x, y))
        for i in range(8):
            wd = max(1, int(width * (1.0 - i / 10)))
            pygame.draw.line(surf, (98, 74, 50), pts[i], pts[i + 1], wd)
            pygame.draw.line(surf, (134, 106, 74), (pts[i][0], pts[i][1] - wd * 0.3),
                             (pts[i + 1][0], pts[i + 1][1] - wd * 0.3), max(1, wd // 3))
        if depth > 0:
            for _ in range(3):
                i = int(rng.randrange(2, 8))
                branch(*pts[i], ang + float(rng.uniform(-1.3, 1.3)), length * 0.55, width * 0.55, depth - 1)

    branch(250 * 2, -20, 0.55, 420, 22, 2)
    branch(1060 * 2, -20, 2.3, 520, 26, 2)
    branch(680 * 2, -20, 1.35, 300, 15, 2)
    for _ in range(60):
        x = float(rng.uniform(0, W)) * 2
        y = float(rng.uniform(-20, 120))
        pts = [(x, y)]
        for _j in range(12):
            x += float(rng.uniform(-9, 9))
            y += float(rng.uniform(8, 20))
            pts.append((x, y))
        pygame.draw.lines(surf, (112, 90, 62), False, pts, 2)


def _submerged_silhouettes(noise: P.Noise) -> pygame.Surface:
    """Distant stem plants, roots and moss seen through the water."""
    rng = random.Random(int(noise.rng.integers(1 << 30)))
    surf = _layer(H, 1)
    for gx, count, tall in ((585, 7, 230), (760, 9, 300), (952, 6, 190), (1085, 11, 390),
                            (1215, 8, 300), (862, 4, 120)):
        for _ in range(count):
            x = gx + float(rng.gauss(0, 26))
            y = float(H - 30)
            top = y - tall * float(rng.uniform(0.6, 1.1))
            sway = float(rng.uniform(-0.25, 0.25))
            col = _shade_color(rng, (74, 122, 74), 0.25)
            pts = [(x, y)]
            step = float(rng.uniform(11, 16))
            while y > top:
                y -= step
                x += sway * step + float(rng.uniform(-3, 3))
                pts.append((x, y))
                for side in (-1, 1):
                    _leaf(surf, x, y, -math.pi / 2 + side * float(rng.uniform(0.7, 1.35)),
                          float(rng.uniform(11, 22)), float(rng.uniform(4, 7)), col, droop=0.4, vein=False)
            pygame.draw.lines(surf, col, False, pts, 2)
    for _ in range(26):
        x = float(rng.uniform(420, W))
        y = WY - 10
        pts = [(x, y)]
        for _j in range(rng.randrange(5, 17)):
            x += float(rng.uniform(-8, 8))
            y += float(rng.uniform(8, 18))
            pts.append((x, y))
        pygame.draw.lines(surf, (92, 86, 62, 190), False, pts, 2)
    return surf


def _procedural(noise: P.Noise) -> pygame.Surface:
    wall = _cork_wall(noise)
    y = np.arange(H, dtype=np.float32)[:, None]
    x = np.arange(W, dtype=np.float32)[None, :]

    base = pygame.transform.smoothscale(P.to_surface(wall), (W, H))
    base = pygame.transform.gaussian_blur(base, 2)
    # The submerged wall is further out of focus than the emersed one.
    soft = pygame.transform.gaussian_blur(base, 9).convert_alpha()
    sa = pygame.surfarray.pixels_alpha(soft)
    sa[:] = (255 * P.smoothstep(np.arange(H, dtype=np.float32), WY - 10, WY + 50))[None, :].astype(np.uint8)
    del sa
    base.blit(soft, (0, 0))

    band_h = int(WY) + 70
    for far, blur, alpha in ((True, 3, 255), (False, 1, 255)):
        big = _layer(band_h)
        if far:
            _emersed(noise, big, True)
        else:
            _roots(big, random.Random(int(noise.rng.integers(1 << 30))))
            _emersed(noise, big, False)
        small = pygame.transform.smoothscale(big, (W, band_h))
        small = pygame.transform.gaussian_blur(small, blur)
        # Plants thin out below the water line instead of stopping at an edge.
        pa = pygame.surfarray.pixels_alpha(small)
        fade = P.clip01((band_h - 4 - np.arange(band_h, dtype=np.float32)) / 66.0)
        pa[:] = (pa * fade[None, :] * (alpha / 255.0)).astype(np.uint8)
        del pa
        base.blit(small, (0, 0))

    arr = pygame.surfarray.array3d(base).transpose(1, 0, 2).astype(np.float32)

    # Submerged part: darker, lower contrast, blue-green, fading to near black.
    under = np.broadcast_to(P.smoothstep(y, WY - 26, WY + 50), (H, W))
    depth = np.broadcast_to(P.clip01((y - WY) / (H - WY)), (H, W))
    deep_col = P.mix(np.broadcast_to(P.rgb(52, 80, 74), (H, W, 3)).astype(np.float32),
                     P.rgb(15, 30, 29), P.smoothstep(depth, 0.0, 0.95))
    arr = P.mix(arr, deep_col, under * (0.46 + 0.30 * depth))

    sil = _submerged_silhouettes(noise)
    sil = pygame.transform.gaussian_blur(sil, 3)
    sil_rgb = pygame.surfarray.array3d(sil).transpose(1, 0, 2).astype(np.float32)
    sil_a = pygame.surfarray.array_alpha(sil).T.astype(np.float32) / 255.0
    sil_rgb = P.mix(sil_rgb, deep_col, 0.42 + 0.3 * depth)
    arr = P.mix(arr, sil_rgb, sil_a * 0.85)

    # Lamp from above: pool of light in the humid air, falloff to the sides.
    lamp = 1.12 - 0.34 * P.smoothstep(y, 10.0, 520.0)
    sides = 1.0 - 0.20 * np.abs(x - W * 0.6) / (W * 0.6)
    arr *= (lamp * sides * 0.90)[:, :, None]
    haze = np.broadcast_to(np.exp(-(((y - (WY - 42)) / 52.0) ** 2)), (H, W))
    haze_n = noise.fbm(x, y * 2.4, 230.0, 3, offset=391.0)
    arr = P.mix(arr, P.rgb(128, 146, 130), haze * P.smoothstep(haze_n, 0.30, 0.80) * 0.20)
    # Plainer and darker behind the land on the left.
    left = P.clip01((520.0 - x) / 360.0)
    arr *= (1.0 - 0.18 * np.broadcast_to(left, (H, W)))[:, :, None]
    return P.to_surface(arr)
