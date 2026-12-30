"""Emersed marine planting: mangrove saplings, epiphytes, moss and strands above the waterline."""
from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z
from aquarium.core.cache import cached_surfaces

from . import plants_marine_emersed_art as art

if TYPE_CHECKING:
    from aquarium.core.world import World

LIMIT = 178          # nothing is painted at or below this y
OFFSET = 400         # file-name offset of the sprite origin (keys cannot hold a minus sign)
STRIP = 6
PALETTES = ["magenta", "orange", "green", "lavender"]


# ------------------------------------------------------------------ planning
def _seat(world: World, x: float, depth: float = 4.0, anchor: float | None = None) -> float:
    """y a few px inside the painted wood or rock at column x (near the anchor y when given)."""
    y = world.terrain.top_y(x)
    if not 20 < y < 172:
        return anchor if anchor is not None else 150.0
    y += depth
    return min(max(y, anchor - 8), anchor + 8) if anchor is not None else y


def _edge_down(world: World, x: float, y: float) -> float:
    """First y below the wood that is no longer solid (start of hanging strands)."""
    t = world.terrain
    yy = int(y)
    while yy < 168 and t.visual_solid(x, yy):
        yy += 1
    return yy - 2.0


def _lamp_cap(world: World, x: float, y: float, reach: float) -> float:
    """Maximum frond length so a plant at (x, y) leaves the lamp pods uncovered."""
    cap = 1e9
    for lx, ly in world.terrain.lamps:
        if abs(x - lx) < 62 + reach * 0.5:
            cap = min(cap, y - (ly + 14))
    return max(cap, 26.0)


def _sway_plan(world: World) -> list[tuple]:
    """Moving plants: (kind, x, y, size, style)."""
    t = world.terrain
    plan: list[tuple] = []
    for i, (x, y, h) in enumerate(t.mangroves):
        plan.append(("mangrove", x, _seat(world, x, 3, y), h, i))
    ferns = [e for e in t.epiphytes if e[0] == "fern"]
    for i, (_, x, y, w) in enumerate(ferns):
        kind = "airy" if w >= 80 else "lush" if i % 2 == 0 else "dark"
        plan.append((f"fern_{kind}", x, _seat(world, x, 3, y), w, i))
    for i, (kind, x, y, w) in enumerate(e for e in t.epiphytes if e[0] == "trailing"):
        sy = _edge_down(world, x, y)
        plan.append(("strand", x, sy, w, i))
    # extra strands under the left trunk
    for i, x in enumerate((96, 150, 330, 380, 520, 600)):
        plan.append(("strand", x, _edge_down(world, x, _seat(world, x)), 26, 10 + i))
    return plan


# ------------------------------------------------------------------ painting
def _paint_sway(world: World, spec: tuple, seed: int):
    kind, x, y, size, style = spec
    rng = random.Random(seed + style * 977 + int(x))
    if kind == "mangrove":
        cv = art.canvas(x - 78, y - size - 40, 156, size + 46)
        art.mangrove(cv, rng, x, y, size, style)
    elif kind.startswith("fern_"):
        cap = _lamp_cap(world, x, y, size)
        reach = size * 1.05
        cv = art.canvas(x - reach, y - reach - 6, reach * 2, reach + 12)
        art.fern(cv, rng, x, y, size, kind[5:], cap)
    else:
        length = min(46.0, LIMIT - 5 - y)
        cv = art.canvas(x - size - 6, y - 4, size * 2 + 12, length + 10)
        art.strands(cv, rng, x, y, size, length, 4 if size > 28 else 3)
    surf = art.bake(cv, seed + style, bottom=0.84 if kind != "strand" else 0.95)
    return art.trim(surf, cv.x0, cv.y0)


def _paint_static(world: World, seed: int, contacts: list):
    """Back sheet (dark, behind the wood) and over sheet (in front of everything else)."""
    t = world.terrain
    top = t.top_y
    rng = random.Random(seed + 31)
    lamps = t.lamps

    def clear(x: float) -> bool:
        return all(abs(x - lx) > 48 for lx, _ in lamps)

    # --- back: darker plants peeking over the wood
    back = art.canvas(0, 0, C.WIDTH, LIMIT)
    spots = [x for x in range(56, 700, 46)] + [x for x in range(936, 1124, 56)]
    for x in spots:
        x += rng.randint(-10, 10)
        y = _seat(world, x, 6)
        if rng.random() < 0.7:
            art.fern(back, rng, x, y, rng.uniform(46, 72), "dark", _lamp_cap(world, x, y, 60) if not clear(x) else 1e9)
        else:
            art.bromeliad(back, rng, x, y, rng.uniform(34, 46), rng.choice(PALETTES))
    back_surf = art.bake(back, seed + 1, dark=0.66, haze=((34, 46, 74), 0.28), top=1.0, bottom=0.92)

    # --- over: moss, creepers, small plants, bromeliads, tillandsias
    over = art.canvas(0, 0, C.WIDTH, LIMIT)
    ep = t.epiphytes
    mosses = [(x, w) for k, x, _, w in ep if k == "moss"]
    mosses += [(62, 56), (292, 54), (540, 52), (652, 46), (136, 50), (1002, 52), (1112, 44), (950, 40)]
    for x, w in mosses:
        art.moss(over, rng, x, w, top)
    for x in range(70, 660, 52):
        if rng.random() < 0.65:
            art.creeper(over, rng, x + rng.randint(-8, 8), top, rng.uniform(26, 44), rng.choice((-1, 1)))
    for x in (944, 990, 1050, 1090):
        art.creeper(over, rng, x, top, rng.uniform(22, 34), rng.choice((-1, 1)))
    # filler: tiny ferns and sprouts crowd the left trunk
    for x in range(48, 700, 26):
        x += rng.randint(-8, 8)
        if rng.random() < 0.2:
            continue
        y = _seat(world, x, 3)
        contacts.append((x, y, 5, 2.0))
        art.occlude(over, x, y - 10, 20, 12, 0.25)
        if rng.random() < 0.55:
            art.fern(over, rng, x, y, rng.uniform(30, 46), rng.choice(("lush", "dark", "lush")),
                     _lamp_cap(world, x, y, 40))
        else:
            art.bromeliad(over, rng, x, y, rng.uniform(22, 32), "green" if rng.random() < 0.6 else rng.choice(PALETTES))
    for x in (940, 975, 1030, 1070, 1105):
        if rng.random() < 0.8:
            art.fern(over, rng, x, _seat(world, x, 3), rng.uniform(22, 32), "dark")
    bro = [e for e in ep if e[0] == "bromeliad"]
    for i, (_, x, y, w) in enumerate(bro):
        sy = _seat(world, x, 5, y)
        contacts.append((x, sy, w * 0.2, 2.5))
        art.occlude(over, x, sy - w * 0.3, w * 0.62, w * 0.42, 0.3)
        art.bromeliad(over, rng, x, sy, w, PALETTES[i % 4])
    for _, x, y, w in (e for e in ep if e[0] == "tillandsia"):
        sy = _seat(world, x, 3, y)
        contacts.append((x, sy, w * 0.14, 2.0))
        art.occlude(over, x, sy - w * 0.4, w * 0.55, w * 0.5, 0.22)
        art.tillandsia(over, rng, x, sy, w)
    # fern anchors on the right trunk and a low skirt at the mangrove bases
    for x, y0, _ in t.mangroves:
        y = _seat(world, x, 3, y0)
        contacts.append((x, y, 4, 2.0))
        art.fern(over, rng, x + rng.randint(-10, 10), y + 1, 24, "lush", 30)
        art.moss(over, rng, x, 30, top, 0.8)
    over_surf = art.bake(over, seed + 2)
    for x, w in mosses:
        contacts.append((x, top(x) + 3, w * 0.3, 2.0))
    return back_surf, over_surf


def _build(world: World) -> dict[str, pygame.Surface]:
    seed = world.seed + 9700
    contacts: list = []
    back, over = _paint_static(world, seed, contacts)
    out = {"back": back, "over": over}
    casters = [(over, 0, 0, 1.0)]
    for i, spec in enumerate(_sway_plan(world)):
        surf, x0, y0 = _paint_sway(world, spec, seed)
        out[f"s{i}_{x0 + OFFSET}_{y0 + OFFSET}"] = surf
        kind = spec[0]
        casters.append((surf, x0, y0, 0.3 if kind == "mangrove" else 0.6 if kind == "strand" else 1.0))
        if kind == "mangrove":
            contacts.append((spec[1], spec[2], 4, 2.0))
        elif kind.startswith("fern_"):
            contacts.append((spec[1], spec[2], spec[3] * 0.16, 2.2))
    out["shadow"] = _shadows(world, casters, contacts)
    return out


# ------------------------------------------------------------------- shadows
def _surface_from(alpha: np.ndarray) -> pygame.Surface:
    surf = pygame.Surface(alpha.shape, pygame.SRCALPHA)
    surf.fill((12, 16, 26, 0))
    pygame.surfarray.pixels_alpha(surf)[:] = (np.clip(alpha, 0, 1) * 255).astype(np.uint8)
    return surf


def _blurred(alpha: np.ndarray, dy: int, radius: int) -> np.ndarray:
    moved = np.zeros_like(alpha)
    moved[:, dy:] = alpha[:, :-dy]
    out = pygame.transform.gaussian_blur(_surface_from(moved), radius)
    return pygame.surfarray.array_alpha(out).astype(np.float32) / 255.0


def _receiver_mask(world: World) -> np.ndarray:
    """Where shadows may fall: wood capsules and rock above the water, softened and shrunk."""
    t = world.terrain
    s = pygame.Surface((C.WIDTH, LIMIT))
    s.fill((0, 0, 0))
    white = (255, 255, 255)
    for a, b, r in t.driftwood:
        pygame.draw.line(s, white, a, b, (r + 2) * 2)
        pygame.draw.circle(s, white, a, r + 2)
        pygame.draw.circle(s, white, b, r + 2)
    for poly in [t.land_polygon, *t.reef_mounds]:
        pygame.draw.polygon(s, white, poly)
    s = pygame.transform.gaussian_blur(s, 3)
    m = pygame.surfarray.array_red(s).astype(np.float32) / 255.0
    return np.clip((m - 0.45) / 0.45, 0.0, 1.0)


def _shadows(world: World, casters: list, contacts: list) -> pygame.Surface:
    """Soft shadows of the plants on the wood and rock, baked into one sheet."""
    sil = np.zeros((C.WIDTH, LIMIT), np.float32)
    for surf, x0, y0, wt in casters:
        a = pygame.surfarray.array_alpha(surf).astype(np.float32) / 255.0 * wt
        x1, y1 = min(C.WIDTH, x0 + a.shape[0]), min(LIMIT, y0 + a.shape[1])
        if x1 > x0 and y1 > y0 and x0 >= 0 and y0 >= 0:
            sil[x0:x1, y0:y1] = np.maximum(sil[x0:x1, y0:y1], a[: x1 - x0, : y1 - y0])
    near = _blurred(sil, 8, 4) * 0.62
    far = _blurred(sil, 14, 5) * 0.42
    spot = pygame.Surface((C.WIDTH, LIMIT), pygame.SRCALPHA)
    spot.fill((12, 16, 26, 0))
    for x, y, rx, ry in contacts:
        pygame.draw.ellipse(spot, (12, 16, 26, 190), (x - rx, y - ry, rx * 2, ry * 2 + 1))
    spot = pygame.transform.gaussian_blur(spot, 2)
    contact = pygame.surfarray.array_alpha(spot).astype(np.float32) / 255.0
    total = np.maximum(np.maximum(near, far), contact * 0.9) * _receiver_mask(world)
    return _surface_from(total)


# -------------------------------------------------------------------- layers
def _tiles(sheet: pygame.Surface, step: int = 64) -> list[tuple[pygame.Surface, tuple[int, int]]]:
    """Cut a sheet into column tiles trimmed to their painted rows."""
    out = []
    for col in range(0, sheet.get_width(), step):
        sub = sheet.subsurface((col, 0, min(step, sheet.get_width() - col), sheet.get_height()))
        r = sub.get_bounding_rect(4)
        if r.w:
            out.append((sub.subsurface(r), (col + r.x, r.y)))
    return out


class _Sway:
    """A baked plant whose rows are shifted sideways by a small phase-lagged sine."""

    def __init__(self, surf: pygame.Surface, x: int, y: int, base: float, span: float,
                 amp: float, speed: float, phase: float, hang: bool) -> None:
        self.amp, self.speed, self.phase = amp, speed, phase
        self.strips: list[tuple[pygame.Surface, int, int, float]] = []
        for row in range(0, surf.get_height(), STRIP):
            sub = surf.subsurface((0, row, surf.get_width(), min(STRIP, surf.get_height() - row)))
            r = sub.get_bounding_rect(4)
            if not r.w:
                continue
            yc = y + row + sub.get_height() / 2
            k = (yc - base) / span if hang else (base - yc) / span
            k = min(1.0, max(0.0, k)) ** 1.5
            self.strips.append((sub.subsurface(r), x + r.x, y + row + r.y, k))


class _Back:
    """Dark plants behind the wood."""

    z = Z.BACK_MID + 1

    def __init__(self, tiles: list) -> None:
        self.tiles = tiles

    def draw(self, screen: pygame.Surface, world: World) -> None:
        clip = screen.get_clip()
        screen.set_clip(clip.clip(pygame.Rect(0, 0, C.WIDTH, LIMIT)))
        blit = screen.blit
        for image, pos in self.tiles:
            blit(image, pos)
        screen.set_clip(clip)


class _Front:
    """Swaying saplings, ferns and strands, then the static plants in front of them."""

    z = Z.PLANTS_FRONT

    def __init__(self, sway: list[_Sway], tiles: list, shadow: list) -> None:
        self.sway = sway
        self.tiles = tiles
        self.shadow = shadow

    def draw(self, screen: pygame.Surface, world: World) -> None:
        clip = screen.get_clip()
        screen.set_clip(clip.clip(pygame.Rect(0, 0, C.WIDTH, LIMIT)))
        blit = screen.blit
        sin = math.sin
        for image, pos in self.shadow:
            blit(image, pos)
        t = world.time
        for s in self.sway:
            ph = t * s.speed + s.phase
            a = s.amp
            for image, x, y, k in s.strips:
                if k:
                    blit(image, (x + round(a * k * (sin(ph - k * 1.3) + 0.3 * sin(ph * 2.1 + 1.0))), y))
                else:
                    blit(image, (x, y))
        for image, pos in self.tiles:
            blit(image, pos)
        screen.set_clip(clip)


def layers(world: World) -> list:
    """Layers drawn above the water."""
    surfaces = cached_surfaces("plants_emersed_saltwater", world.seed, lambda: _build(world))
    sway: list[_Sway] = []
    for i, (kind, x, y, size, style) in enumerate(_sway_plan(world)):
        key = next(k for k in surfaces if k.startswith(f"s{i}_"))
        _, ox, oy = key.split("_")
        surf = surfaces[key]
        px, py = int(ox) - OFFSET, int(oy) - OFFSET
        if kind == "mangrove":
            sway.append(_Sway(surf, px, py, y, size * 0.8, 1.7, 0.55, i * 1.53, False))
        elif kind.startswith("fern_"):
            sway.append(_Sway(surf, px, py, y, size * 0.9, 1.2, 0.42 + 0.03 * i, i * 2.1, False))
        else:
            sway.append(_Sway(surf, px, py, y, surf.get_height(), 1.8, 0.5 + 0.04 * i, i * 1.1, True))
    return [_Back(_tiles(surfaces["back"])), _Front(sway, _tiles(surfaces["over"]), _tiles(surfaces["shadow"]))]
