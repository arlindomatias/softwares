"""Marine colonies follow layout, growth, pruning, and currents."""
from __future__ import annotations

import math
import os
import random
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import layers as Z
from aquarium.core.cache import cached_surfaces
from aquarium.core.protocols import Module

from . import plants_marine_art as art
from . import plants_marine_emersed
from . import plants_marine_forms as forms
from . import plants_marine_render as render

if TYPE_CHECKING:
    from aquarium.core.world import World

_MARGIN = 26                            # room for the soft shadow around a sprite
GROUPS = ("macroalgae_a", "macroalgae_b", "coral_branch",
          "coral_plate", "coral_soft", "coral_garden")


@dataclass
class _Colony:
    """A colony stores only its current size and mirror pair."""
    group: str
    image: pygame.Surface
    phase: float
    amplitude: float
    pieces: list[tuple[pygame.Surface, pygame.Surface, int, int, int, float]] = field(default_factory=list)
    size: tuple[int, int] = (0, 0)
    shade: pygame.Surface | None = None
    cast: pygame.Surface | None = None
    spot: tuple = ()
    at: tuple[int, int] = (0, 0)

    def shadow(self, x: int, y: int, flip: bool, ground: pygame.Surface) -> tuple[pygame.Surface, tuple[int, int]]:
        """Soft shadow for the sprite at (x, y), kept to rock and sand; redone only after a move."""
        m = _MARGIN
        if self.spot != (x, y, flip, self.size):
            self.spot = x, y, flip, self.size
            self.cast = pygame.transform.flip(self.shade, True, False) if flip else self.shade.copy()
            self.cast.blit(ground, (m - x, m - y), special_flags=pygame.BLEND_RGBA_MULT)
            out = self.cast.get_bounding_rect(min_alpha=5)
            self.cast = self.cast.subsurface(out)
            self.at = x - m + out.x, y - m + out.y
        return self.cast, self.at

    def resize(self, width: int, height: int) -> None:
        if self.size == (width, height):
            return
        self.size = width, height
        image = pygame.transform.smoothscale(self.image, self.size)
        mirror = pygame.transform.flip(image, True, False)
        mask = pygame.surfarray.array_alpha(image).T.astype(np.float32) / 255
        dark = _cast(mask, _MARGIN)
        foot = height - round(art.PAD * height / self.image.get_height())
        _pool(dark, width / 2 + _MARGIN, foot + _MARGIN + 5, _foot_width(mask[:foot + 4]) * 1.15)
        rgba = np.zeros(dark.shape + (4,), np.float32)
        rgba[..., :3], rgba[..., 3] = np.array(_SHADE) / 255, dark
        self.shade = render.surface(rgba).convert_alpha()
        self.pieces = []
        step = 6 if self.amplitude > 1 else height
        for y in range(0, height, step):
            strip = image.subsurface((0, y, width, min(step, height - y)))
            box = strip.get_bounding_rect(min_alpha=3)
            if box.w:                         # skip the empty sides of every strip
                left = width - box.right
                other = mirror.subsurface((left, y + box.y, box.w, box.h))
                self.pieces.append((strip.subsurface(box), other, box.x, left, y + box.y,
                                    (1.0 - y / height) ** 1.6))


class _Colonies:
    """Cached reef sprites move without changing shared world state."""

    def __init__(self, z: int, colonies: list[_Colony], ground: pygame.Surface) -> None:
        self.z = z
        self.ground = ground
        self.colonies = colonies

    def draw(self, screen: pygame.Surface, world: World) -> None:
        clip = screen.get_clip()
        top = int(world.terrain.water_top) + 3
        screen.set_clip(clip.clip(pygame.Rect(0, top, C.WIDTH, C.HEIGHT - top)))
        seq = []
        shadows = []
        for colony in self.colonies:
            placement = world.layout.items[colony.group]
            flora = world.flora.plants[colony.group]
            x, flip = world.drag_preview.get(colony.group, (placement.x, placement.flip))
            floor = world.terrain.substrate_y(x) + 1
            iw, ih = colony.image.get_size()
            growth = flora.height_now / flora.height
            height = max(2, round(min(ih * growth, floor - top - 4)))
            width = max(4, round(iw * growth ** 0.35))
            colony.resize(width, height)
            floor += round(art.PAD * height / ih)
            shadows.append(colony.shadow(round(x - width / 2), round(floor - height), flip, self.ground))
            current = world.current(x, floor - height * 0.65).x
            phase = world.time * 0.75 + colony.phase
            bend = colony.amplitude * (math.sin(phase) + 0.25 * math.sin(phase * 1.7)
                                       + max(-1.0, min(1.0, current / 45)) * 0.6)
            for normal, mirrored, left, right, y, free in colony.pieces:
                sway = bend * free
                seq.append((mirrored if flip else normal,
                            (round(x - width / 2 + sway) + (right if flip else left), round(floor - height + y))))
        screen.fblits(shadows)
        screen.fblits(seq)
        screen.set_clip(clip)


class _Sheets:
    """Static reef: trimmed tiles of one baked sheet, drawn with a single fblits."""

    def __init__(self, z: int, tiles: list[tuple[pygame.Surface, tuple[int, int]]]) -> None:
        self.z = z
        self.tiles = tiles

    def draw(self, screen: pygame.Surface, world: World) -> None:
        screen.fblits(self.tiles)


class _RearReef:
    """Three pre-baked depth steps of distant reef life; nearer steps drift slightly."""

    z = Z.BACK_MID

    def __init__(self, still: list[tuple[pygame.Surface, tuple[int, int]]],
                 near: list[tuple[pygame.Surface, tuple[int, int]]]) -> None:
        self.still = still
        self.near = near
        self.shift = 0
        self.moved = near

    def draw(self, screen: pygame.Surface, world: World) -> None:
        screen.fblits(self.still)
        shift = round(1.6 * math.sin(world.time * 0.35))
        if shift != self.shift:
            self.shift = shift
            self.moved = [(image, (x + shift, y)) for image, (x, y) in self.near]
        screen.fblits(self.moved)


def _inside(poly: list[tuple[int, int]], x: float, y: float) -> bool:
    inside = False
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        if (ay > y) != (by > y) and x < ax + (bx - ax) * (y - ay) / (by - ay):
            inside = not inside
    return inside


def _slope(poly: list[tuple[int, int]], x: float, y: float) -> tuple[float, float]:
    """Distance to the nearest edge of the outline and the angle of its outward normal."""
    best = (1e9, -math.pi / 2)
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
        d = math.hypot(x - ax - dx * t, y - ay - dy * t)
        if d < best[0]:
            length = math.hypot(dx, dy)
            nx, ny = dy / length, -dx / length
            if _inside(poly, x + nx * 8, y + ny * 8):
                nx, ny = -nx, -ny
            best = (d, math.atan2(ny, nx))
    return best


_STONES = ((860, 1030, 560), (1085, 1185, 590))   # default stone footprints: x0, x1, min y
_ASPECT = {"table": 0.55, "acro": 0.85, "bushy": 0.8, "tube": 1.0, "seafan": 1.25, "brain": 0.6, "leather": 0.75,
           "vase": 1.1, "cabbage": 0.78, "frogspawn": 0.75, "zoa": 0.36, "cluster": 0.8, "mushroom": 0.5,
           "algae_red": 0.85, "algae_brown": 0.8}
_FLAT = {"zoa", "mushroom", "cluster", "brain", "cabbage"}
_WINE, _OCHRE = (152, 56, 76), (136, 112, 58)
_OWN = {"algae_red": _WINE, "algae_brown": _OCHRE}      # algae keep their natural colour
# One dominant colony, a few medium ones, a few small ones at the feet; related tones and one accent.
_MOUNDS = (
    dict(main=((196, 142, 116), (184, 118, 112), (186, 150, 112)), accent=(104, 146, 122),
         dom="table", region=(60, 215, 440, 610), medium=("algae_red", "brain", "frogspawn", "zoa"),
         accent_kind="brain"),
    dict(main=((126, 134, 82), (142, 150, 100), (106, 128, 92)), accent=(180, 108, 90),
         dom="acro", region=(585, 765, 380, 560), medium=("brain", "algae_brown", "zoa", "frogspawn"),
         accent_kind="vase"),
    dict(main=((146, 118, 168), (166, 134, 180), (168, 114, 138)), accent=(196, 162, 88),
         dom="tube", region=(1020, 1190, 330, 540), medium=("bushy", "cabbage", "seafan", "mushroom"),
         accent_kind="vase"),
)
_WALL = dict(main=((176, 92, 110), (196, 136, 112), (166, 112, 136)), accent=(126, 134, 82),
             dom="seafan", region=(100, 200, 330, 440), medium=("brain", "cabbage", "zoa", "algae_red"),
             accent_kind="brain")


def _plan(world: World) -> list[tuple]:
    """Few, big colonies: (kind, w, h, colour, seed, base x, base y, lean)."""
    terrain = world.terrain
    rng = random.Random(world.seed + 7311)
    top = terrain.water_top
    plan: list[tuple] = []
    placed: list[tuple[float, float, float]] = []
    caves = [(mx, my, r) for cave in terrain.caves for mx, my, r in cave.mouths]

    def blocked(x: float, y: float, w: float, h: float) -> bool:
        box = pygame.Rect(round(x - w / 2), round(y - h), round(w), round(h))
        if any(box.inflate(14, 14).colliderect(pygame.Rect(mx - r, my - r, 2 * r, 2 * r))
               for mx, my, r in caves):
            return True
        return any((x0 - 8 < x < x1 + 8 or x0 + 18 < x + w / 2 and x - w / 2 < x1 - 22) and y > ymin
                   for x0, x1, ymin in _STONES)

    def put(poly, kind, w, color, x, y, spacing=0.62, h=None) -> bool:
        w = round(w)
        h = h or round(w * _ASPECT[kind])
        if y - h < top + 10 or blocked(x, y, w, h):
            return False
        grip = 0.40 if kind in _FLAT else 0.24
        if poly is not None and not all(_inside(poly, x + dx, y - 4) for dx in (-w * grip, 0, w * grip)):
            return False
        r = max(w * 0.5, h * 0.4)
        if any(math.hypot(x - px, y - h * 0.4 - py) < (r + pr) * spacing for px, py, pr in placed):
            return False
        lean = 0.0
        if poly is not None:
            dist, normal = _slope(poly, x, y)
            near = max(0.0, 1.0 - dist / 60)
            out = (normal + math.pi / 2 + math.pi) % math.tau - math.pi
            lean = max(-1.0, min(1.0, out)) * 0.8 * near + rng.uniform(-0.2, 0.2)
        if kind in ("table", "seafan"):       # plates stay level, fans stay upright
            lean *= 0.4
        plan.append((kind, w, h, _OWN.get(kind, color), rng.randrange(1 << 20), x, y, lean))
        placed.append((x, y - h * 0.4, r))
        return True

    def compose(poly, spec, ranges, n_medium, n_small):
        x0, x1, y0, y1 = spec["region"]
        main = spec["main"]
        dom = None
        for _ in range(200):
            x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
            w = rng.uniform(98, 108) if spec["dom"] == "tube" else rng.uniform(150, 200)
            if put(poly, spec["dom"], w, main[0], x, y,
                   h=round(w * 1.45) if spec["dom"] == "tube" else None):
                dom = (x, y, w)
                break
        lo_y, hi_y, left, right = ranges
        medium = 0
        wants = list(spec["medium"]) + [spec["accent_kind"]]
        for n in range(400):
            if medium >= n_medium:
                break
            kind = wants[medium % len(wants)]
            x, y = rng.uniform(left + 8, right - 8), rng.uniform(lo_y, hi_y)
            colour = spec["accent"] if kind == spec["accent_kind"] and medium == n_medium - 1 else rng.choice(main)
            if put(poly, kind, rng.uniform(75, 120), colour, x, y, 0.7):
                medium += 1
        if dom:
            small = 0
            for n in range(80):
                if small >= n_small:
                    break
                side = rng.choice((-1, 1))
                x = dom[0] + side * dom[2] * rng.uniform(0.45, 0.62)
                y = dom[1] + rng.uniform(-4, 12)
                kind = rng.choice(("cluster", "mushroom", "zoa"))
                if put(poly, kind, rng.uniform(28, 44), rng.choice(main), x, y, 0.45):
                    small += 1

    for m, (mound, spec) in enumerate(zip(terrain.reef_mounds, _MOUNDS)):
        high, low = min(p[1] for p in mound), max(p[1] for p in mound)
        compose(mound, spec, (max(high, top + 130) + 60, low - 20, min(p[0] for p in mound),
                              max(p[0] for p in mound)), (4, 5, 4)[m], (3, 2, 3)[m])
    compose(terrain.land_polygon, _WALL, (260, 440, 14, 260), 4, 2)
    # Sand: a few good pieces (the hero branching colony stays between the first two mounds).
    sand = ((95, "leather", 125, (192, 154, 122)), (478, "acro", 170, (198, 140, 116)),
            (716, "cabbage", 104, (150, 148, 92)), (577, "tube", 62, (186, 116, 92)))
    for x, kind, w, colour in sand:
        h = 250 if kind == "acro" else round(w * _ASPECT[kind])
        y = terrain.substrate_y(x) + 1
        plan.append((kind, w, h, colour, rng.randrange(1 << 20), x, y, 0.0))
    return sorted(plan, key=lambda item: item[6])


def _back_plan(world: World) -> list[list[tuple]]:
    """Three depth steps of rear colonies: (kind, w, h, colour, seed, base x, base y)."""
    rng = random.Random(world.seed + 5531)
    terrain = world.terrain
    palette = (
        ("fan", (150, 110, 160)), ("bush", (140, 108, 150)),
        ("algae", (150, 40, 60)), ("algae", (186, 72, 100)), ("algae", (160, 50, 70)),
        ("algae", (130, 108, 44)), ("bush", (134, 108, 62)), ("algae", (108, 126, 48)),
        ("caulerpa", (70, 150, 60)), ("caulerpa", (92, 160, 72)),
        ("fan", (200, 130, 100)), ("bush", (176, 112, 96)),
    )
    ranges = ((285, 600), (770, 1100), (1185, 1275), (600, 770))
    weights = (0.42, 0.40, 0.08, 0.10)
    steps = []
    for step, count in enumerate((13, 14, 14)):
        items: list[tuple] = []
        for _ in range(count * 5):
            if len(items) >= count:
                break
            lo, hi = rng.choices(ranges, weights)[0]
            x = rng.uniform(lo, hi)
            if any(abs(x - px) < 62 for _, _, _, _, _, px, _ in items):
                continue
            kind, color = rng.choice(palette)
            base = terrain.substrate_y(x) - rng.uniform(4, 30) - (2 - step) * 8
            h = int(base - rng.uniform(210, 420))
            wf = rng.uniform(0.8, 1.1) if kind in ("fan", "bush") else rng.uniform(0.5, 0.8)
            items.append((kind, max(60, int(h * wf)), h, color, rng.randrange(1 << 20), x, base))
        steps.append(sorted(items, key=lambda item: item[6]))
    return steps


def _ground(world: World) -> tuple[pygame.Surface, np.ndarray]:
    """Where shadows may fall (rock and sand, not cave mouths) and the rock alone, (H, W) in 0..1."""
    terrain = world.terrain
    white = (255, 255, 255, 255)
    rock = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
    for poly in (terrain.land_polygon, *terrain.reef_mounds):
        pygame.draw.polygon(rock, white, poly)
    for cave in terrain.caves:
        for mx, my, r in cave.mouths:
            pygame.draw.circle(rock, (0, 0, 0, 0), (mx, my), r + 3)
    ground = rock.copy()
    sand = [(x, round(terrain.substrate_y(x)) + 1) for x in range(0, C.WIDTH + 20, 20)]
    pygame.draw.polygon(ground, white, [(0, C.HEIGHT), *sand, (C.WIDTH, C.HEIGHT)])
    ground = pygame.transform.gaussian_blur(ground, 1)
    pygame.draw.polygon(rock, (0, 0, 0, 0), [(0, C.HEIGHT), *sand, (C.WIDTH, C.HEIGHT)])
    return ground, pygame.surfarray.array_alpha(rock).T.astype(np.float32) / 255


def _tint(world: World, rock: np.ndarray) -> np.ndarray:
    """Thin, broken pink-mauve coralline film on the wet rock: RGBA in 0..1."""
    rng = np.random.default_rng(world.seed + 4417)
    size = rock.shape
    broad = render.noise(rng, size, 9, 15, False)
    mid = render.noise(rng, size, 48, 84, False)
    fine = render.noise(rng, size, 240, 430, False)
    film = render.smooth(0.12, 0.75, broad + 0.55 * mid + 0.38 * fine)
    inner = np.clip(render.blur(rock, 5) * 2 - 1.05, 0, 1)
    y = np.arange(size[0], dtype=np.float32)[:, None]
    film = film * inner * render.smooth(world.terrain.water_top + 8, world.terrain.water_top + 60, y)
    out = np.zeros(size + (4,), np.float32)
    hue = np.clip(0.5 + 0.6 * render.noise(rng, size, 5, 9, False), 0, 1)[..., None]
    out[..., :3] = (np.array([168, 104, 134]) * hue + np.array([142, 108, 150]) * (1 - hue)) / 255
    out[..., 3] = 0.50 * film
    return out


def _spread(mask: np.ndarray, pad: int, drop: int, soft: float) -> np.ndarray:
    """A silhouette moved down by `drop` and softened, on a canvas `pad` px larger on every side."""
    h, w = mask.shape
    out = np.zeros((h + 2 * pad, w + 2 * pad), np.float32)
    out[pad + drop:pad + drop + h, pad:pad + w] = mask
    return render.blur(out, soft)


def _cast(mask: np.ndarray, pad: int, big: bool = True) -> np.ndarray:
    """Shadow a colony throws on the ground behind it: a clear core and a wide soft skirt."""
    if not big:
        return _spread(mask, pad, 6, 2.5) * 0.52
    return np.maximum(_spread(mask, pad, 15, 3.5) * 0.60, _spread(mask, pad, 12, 9.0) * 0.50)


def _pool(out: np.ndarray, x: float, y: float, wide: float) -> None:
    """Add the dark contact pool under a foot at (x, y)."""
    yy, xx = np.ogrid[:out.shape[0], :out.shape[1]]
    d = ((xx - x) / wide) ** 2 + ((yy - y) / 10.0) ** 2
    np.maximum(out, 0.65 * np.exp(-(d.astype(np.float32) ** 1.6)), out)


def _foot_width(mask: np.ndarray) -> float:
    """Half width of the colony close to the ground."""
    cols = np.flatnonzero((mask[-16:] > 0.4).any(0))
    return (cols[-1] - cols[0]) / 2 + 3 if len(cols) else 8.0


def _paint_front(world: World, plan: list[tuple], art3d: list[tuple]) -> pygame.Surface:
    """All fixed colonies, back to front, with their shadows on rock, sand and on each other."""
    ground, rock = _ground(world)
    pad = 40
    fall = np.zeros((C.HEIGHT + 2 * pad, C.WIDTH + 2 * pad), np.float32)    # on rock and sand
    under = np.zeros_like(fall)                                             # on lower colonies
    colonies = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)

    def window(field: np.ndarray, x: int, y: int, h: int, w: int):
        """The part of a padded screen field under a box, and the matching part of the box."""
        y0, x0 = max(0, y + pad), max(0, x + pad)
        y1, x1 = min(field.shape[0], y + pad + h), min(field.shape[1], x + pad + w)
        return field[y0:y1, x0:x1], (slice(y0 - y - pad, y1 - y - pad), slice(x0 - x - pad, x1 - x - pad))

    for (_, w, _, _, _, x, y, _), (img, ax, ay) in zip(plan, art3d):
        px, py = round(x - ax), round(y - ay)
        mask = img[..., 3].copy()
        h, w = mask.shape
        there, part = window(under, px, py, h, w)
        img[part][..., :3] *= (1 - 0.70 * there)[..., None]
        colonies.blit(render.surface(img), (px, py))
        big = max(h, w) >= 70
        m = 26
        cast = _cast(mask, m, big)
        _pool(cast, ax + m, ay + m + 5, _foot_width(mask) * 1.15)
        there, part = window(fall, px - m, py - m, *cast.shape)
        np.maximum(there, cast[part], there)
        if big:
            shade = _spread(mask, m, 20, 8.0) * (1 - _spread(mask, m, 4, 6.0))
            there, part = window(under, px - m, py - m, *shade.shape)
            np.maximum(there, shade[part], there)
    dark = np.zeros((C.HEIGHT, C.WIDTH, 4), np.float32)
    dark[..., :3] = np.array(_SHADE) / 255
    dark[..., 3] = fall[pad:-pad, pad:-pad]
    shadows = render.surface(dark)
    shadows.blit(ground, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    front = render.surface(_tint(world, rock))
    front.blit(shadows, (0, 0))
    front.blit(colonies, (0, 0))
    return front


def _group_art(img: np.ndarray, ay: float, w: int, h: int) -> pygame.Surface:
    """Centre a draggable colony on its fixed canvas, foot PAD px above the lower edge."""
    out = pygame.Surface((w + 2 * art.PAD, h + 2 * art.PAD), pygame.SRCALPHA)
    out.blit(render.surface(img), (round((out.get_width() - img.shape[1]) / 2), round(h + art.PAD - ay)))
    return out


_SHADE = (8, 12, 24)
_GROUP_ART = {"macroalgae_a": ("algae_red", (156, 54, 76)), "macroalgae_b": ("algae_brown", (138, 116, 58)),
              "coral_branch": ("acro", (172, 122, 146)), "coral_plate": ("plates", (188, 128, 142)),
              "coral_soft": ("leathers", (186, 156, 122)), "coral_garden": ("garden", (118, 106, 100))}
_SIZES = {"macroalgae_a": (130, 104), "macroalgae_b": (124, 94), "coral_branch": (220, 260),
          "coral_plate": (260, 125), "coral_soft": (172, 182), "coral_garden": (170, 96)}
_DEPTH = ((0.52, 0.78, 3), (0.38, 0.92, 2), (0.26, 1.0, 1))   # haze, dark, blur per step


def _tiles(sheet: pygame.Surface, size: int = 64,
           origin: tuple[int, int] = (0, 0)) -> list[tuple[pygame.Surface, tuple[int, int]]]:
    out = []
    for ty in range(0, sheet.get_height(), size):
        for tx in range(0, sheet.get_width(), size):
            tile = sheet.subsurface((tx, ty, min(size, sheet.get_width() - tx),
                                     min(size, sheet.get_height() - ty)))
            bounds = tile.get_bounding_rect(min_alpha=4)
            if bounds.w and bounds.h:
                out.append((tile.subsurface(bounds).copy(),
                            (origin[0] + tx + bounds.x, origin[1] + ty + bounds.y)))
    return out


def build(world: World) -> Module:
    """Marine art has a separate deterministic disk cache."""
    plan = _plan(world)
    back = _back_plan(world)

    def paint() -> dict[str, pygame.Surface]:
        surfaces = {}
        jobs = [(_GROUP_ART[g][0], world.seed + 8200 + i * 71, *_SIZES[g], _GROUP_ART[g][1])
                for i, g in enumerate(GROUPS)]
        jobs += [(kind, seed, w, h, color, lean) for kind, w, h, color, seed, _, _, lean in plan]
        with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
            models = list(pool.map(lambda job: forms.sprite(*job), jobs))
        for group, (img, _, ay) in zip(GROUPS, models):
            surfaces[group] = _group_art(img, ay, *_SIZES[group])
        keep = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
        keep.fill((255, 255, 255, 255))
        for poly in (world.terrain.land_polygon, *world.terrain.reef_mounds):
            pygame.draw.polygon(keep, (255, 255, 255, 0), poly)      # hidden behind the rock
            pygame.draw.polygon(keep, (255, 255, 255, 255), poly, 14)  # keep a safe 7 px rim
        still = None
        for n, items in enumerate(back):
            sheet = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
            for kind, w, h, color, seed, x, y in items:
                image = art.backdrop(kind, seed, w, h, color)
                sheet.blit(image, (round(x - image.get_width() / 2), round(y - image.get_height() + art.PAD)))
            sheet = art.depth(sheet, *_DEPTH[n])
            sheet.blit(keep, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            if n < 2:                      # the two far steps never move: merge them
                if still is not None:
                    still.blit(sheet, (0, 0))
                    sheet = still
                still = sheet
                if n == 0:
                    continue
                n = 0
            else:
                n = 1
            bounds = sheet.get_bounding_rect(min_alpha=1)
            surfaces[f"rear_{n}"] = sheet.subsurface(bounds).copy()
            surfaces[f"rear_{n}_pos"] = pygame.Surface((bounds.x + 1, bounds.y + 1))
        surfaces["front"] = _paint_front(world, plan, models[len(GROUPS):])
        return {key: surf.convert_alpha() for key, surf in surfaces.items()}

    surfaces = cached_surfaces("plants_saltwater", world.seed, paint)
    rear = []
    for n in range(2):
        pos = tuple(v - 1 for v in surfaces[f"rear_{n}_pos"].get_size())
        rear.append((surfaces[f"rear_{n}"], pos))
    ground = _ground(world)[0].convert_alpha()
    colonies = []
    for i, group in enumerate(GROUPS):
        amplitude = 3.5 if group.startswith("macroalgae") else 2.6 if group == "coral_soft" else 0.0
        colonies.append(_Colony(group, surfaces[group], i * 1.37, amplitude))
    return Module(layers=[_RearReef(_tiles(rear[0][0], 64, rear[0][1]),
                                 _tiles(rear[1][0], 64, rear[1][1])), _Sheets(Z.PLANTS_BACK, _tiles(surfaces["front"])),
                          _Colonies(Z.PLANTS_BACK, colonies[:-1], ground),
                          _Colonies(Z.PLANTS_FRONT, colonies[-1:], ground), *plants_marine_emersed.layers(world)])
