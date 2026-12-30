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
from aquarium.core import marine
from aquarium.core.cache import cached_surfaces
from aquarium.core.protocols import Module
from aquarium.core.terrain import boulder_polygon

from . import plants_marine_anemone as anemone
from . import plants_marine_art as art
from . import plants_marine_emersed
from . import plants_marine_forms as forms
from . import plants_marine_hair as hair
from . import plants_marine_render as render

if TYPE_CHECKING:
    from aquarium.core.world import World

_MARGIN = 26                            # room for the soft shadow around a sprite
_DRIFT = 26                             # px of drifted sand on the rock above the edge of the bed
_SINK = 5                               # a foot stands this far below the edge of the sand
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
    shade: pygame.Surface | None = None       # thrown on the rock behind
    base: pygame.Surface | None = None        # on the sand it stands in
    cast: pygame.Surface | None = None
    spot: tuple = ()
    at: tuple[int, int] = (0, 0)

    def shadow(self, x: int, y: int, flip: bool, rock: pygame.Surface,
               sand: pygame.Surface) -> tuple[pygame.Surface, tuple[int, int]]:
        """Soft shadow for the sprite at (x, y), on the rock behind and at its foot in the sand; redone only after a move."""
        m = _MARGIN
        if self.spot != (x, y, flip, self.size):
            self.spot = x, y, flip, self.size
            self.cast, base = (pygame.transform.flip(s, flip, False) for s in (self.shade, self.base))
            self.cast.blit(rock, (m - x, m - y), special_flags=pygame.BLEND_RGBA_MULT)
            base.blit(sand, (m - x, m - y), special_flags=pygame.BLEND_RGBA_MULT)
            self.cast.blit(base, (0, 0))
            out = self.cast.get_bounding_rect(min_alpha=10)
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
        foot = height - round(art.PAD * height / self.image.get_height())
        self.shade, self.base = (_shade_surface(a) for a in (_cast(mask, _MARGIN), _contact(mask, _MARGIN, foot)))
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

    def __init__(self, z: int, colonies: list[_Colony], rock: pygame.Surface,
                 sand: pygame.Surface) -> None:
        self.z = z
        self.rock, self.sand = rock, sand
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
            floor = world.terrain.substrate_y(x) + 1 + _SINK
            iw, ih = colony.image.get_size()
            growth = flora.height_now / flora.height
            height = max(2, round(min(ih * growth, floor - top - 4)))
            width = max(4, round(iw * growth ** 0.35))
            colony.resize(width, height)
            floor += round(art.PAD * height / ih)
            shadows.append(colony.shadow(round(x - width / 2), round(floor - height), flip,
                                         self.rock, self.sand))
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


def _inside(poly: list[tuple[float, float]], x: float, y: float) -> bool:
    inside = False
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        if (ay > y) != (by > y) and x < ax + (bx - ax) * (y - ay) / (by - ay):
            inside = not inside
    return inside


_STONES = ((860, 1030, 560), (1085, 1185, 590))   # default stone footprints: x0, x1, min y
_ASPECT = {"table": 0.55, "acro": 0.85, "bushy": 0.8, "tube": 1.0, "seafan": 1.25, "brain": 0.6, "leather": 0.75,
           "vase": 1.1, "cabbage": 0.78, "frogspawn": 0.75, "zoa": 0.36, "cluster": 0.8, "mushroom": 0.5,
           "algae_red": 0.85, "algae_brown": 0.8}
_FLAT = {"zoa", "mushroom", "cluster", "brain", "cabbage"}
_WINE, _OCHRE = (152, 56, 76), (136, 112, 58)
_OWN = {"algae_red": _WINE, "algae_brown": _OCHRE}      # algae keep their natural colour
# Per rock pile (the land first): related tones, one accent and what grows there, biggest first, as
# (kind, narrowest, widest, colour); colour 0-2 picks a tone, 3 is the accent.
_PILES = (
    (((184, 104, 114), (196, 138, 112), (170, 116, 138), (128, 138, 88)),
     (("table", 120, 150, 1), ("seafan", 80, 100, 0), ("algae_red", 78, 92, 0), ("brain", 70, 88, 3),
      ("cabbage", 58, 72, 2), ("cluster", 34, 42, 1))),
    (((196, 142, 116), (184, 118, 112), (186, 150, 112), (104, 146, 122)),
     (("frogspawn", 84, 100, 0), ("bushy", 70, 86, 1), ("zoa", 56, 72, 3))),
    (((126, 136, 82), (142, 150, 100), (106, 128, 92), (180, 108, 90)),
     (("acro", 140, 175, 0), ("vase", 72, 88, 3), ("brain", 84, 104, 1), ("algae_brown", 76, 90, 0),
      ("cabbage", 72, 88, 2), ("zoa", 56, 72, 1), ("cluster", 34, 42, 2))),
    (((146, 118, 168), (166, 134, 180), (168, 114, 138), (196, 162, 88)),
     (("tube", 84, 104, 0), ("bushy", 80, 98, 2), ("seafan", 74, 92, 1), ("cabbage", 72, 88, 1),
      ("zoa", 56, 72, 3), ("mushroom", 40, 50, 0))),
    (((188, 116, 126), (200, 146, 120), (160, 122, 168), (196, 162, 88)),
     (("bushy", 62, 74, 1), ("mushroom", 48, 58, 2))),
)
# Hanging under the arch: (kind, place along the arch 0-1, width, height, colour).
_HANGING = (("seafan", 0.24, 50, 58, (188, 104, 120)), ("algae_red", 0.62, 50, 38, (176, 92, 104)))
# On the sunken branches: (chain, place along it 0-1, kind, width, colour).
_ON_WOOD = ((0, 0.52, "zoa", 40, (190, 130, 104)), (0, 0.80, "seafan", 44, (184, 100, 118)),
            (1, 0.62, "algae_red", 42, _WINE), (2, 0.55, "tube", 34, (186, 150, 92)),
            (3, 0.52, "algae_red", 46, _WINE), (4, 0.55, "cluster", 32, (170, 136, 178)),
            (5, 0.55, "mushroom", 44, (150, 112, 160)))


def _mouths(world: World) -> list[pygame.Rect]:
    """Every opening an animal passes through, with the free margin round it."""
    out = []
    for cave in world.terrain.caves:
        if cave.kind in ("tunnel", "crevice"):
            out += [pygame.Rect(x - r, y - r, 2 * r, 2 * r) for x, y, r in cave.mouths]
        else:
            xs, ys = zip(*cave.interior)
            out.append(pygame.Rect(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)))
    return [rect.inflate(26, 26) for rect in out]


def _seats(rng: random.Random, pile: list[tuple], count: int) -> list[tuple[float, float, float]]:
    """Places on the visible crowns and shoulders of a pile: (x, y, outward normal from upright)."""
    out = []
    shapes = [boulder_polygon(b) for b in pile]
    for _ in range(count * 6):
        if len(out) >= count:
            break
        i = rng.randrange(len(pile))
        cx, cy, rx, ry, tilt = pile[i]
        a = rng.triangular(-1.15, 1.15, 0)               # 0 is the crown
        deep = rng.uniform(5, 9) + rng.random() ** 2 * 34
        u, v = math.sin(a) * (rx - deep * 0.5), -math.cos(a) * (ry - deep)
        x, y = cx + u * math.cos(tilt) - v * math.sin(tilt), cy + u * math.sin(tilt) + v * math.cos(tilt)
        if not any(_inside(shape, x, y) for shape in shapes[i + 1:]):
            out.append((x, y, math.atan2(math.sin(a) / rx, math.cos(a) / ry)))
    return out


def _along(chain: list[tuple], t: float) -> tuple[float, float, float, float]:
    """Point, radius and direction at a fraction of the length of a branch."""
    parts = [math.dist(p[:2], q[:2]) for p, q in zip(chain, chain[1:])]
    left = t * sum(parts)
    for p, q, length in zip(chain, chain[1:], parts):
        if left <= length:
            break
        left -= length
    f = min(1.0, left / length)
    x, y, r = (u + (v - u) * f for u, v in zip(p, q))
    return x, y, r, math.atan2(q[1] - p[1], q[0] - p[0])


def _plan(world: World) -> list[tuple]:
    """Few, big colonies: (kind, w, h, colour, seed, base x, base y, lean in radians)."""
    terrain = world.terrain
    rng = random.Random(world.seed + 7311)
    top = terrain.water_top
    rock = pygame.Surface((C.WIDTH, C.HEIGHT))
    for poly in (terrain.land_polygon, *terrain.reef_mounds):
        pygame.draw.polygon(rock, (255, 255, 255), poly)
    solid = pygame.mask.from_threshold(rock, (255, 255, 255), (1, 1, 1, 255))
    mouths = _mouths(world)
    groups = [pygame.Rect(_PLANNED.get(g, x) - _SIZES[g][0] // 2, C.HEIGHT - 48 - _SIZES[g][1], *_SIZES[g])
              for g, _, x, _, _ in marine.PLANTS]
    plan: list[tuple] = []
    placed: list[tuple[float, float, float]] = []

    def free(kind: str, w: int, h: int, x: float, y: float) -> bool:
        box = pygame.Rect(round(x - w / 2), round(y - h), w, h + 4)
        if box.top < top + 10 or box.left < -w * 0.15 or box.right > C.WIDTH + w * 0.15:
            return False
        if box.collidelist(mouths) >= 0:
            return False
        if any((x0 - 8 < x < x1 + 8 or x0 + 18 < box.right and box.left < x1 - 22) and y > ymin
               for x0, x1, ymin in _STONES):
            return False
        grip = w * (0.36 if kind in _FLAT else 0.22)
        for dx in (-grip, 0, grip):
            spot = min(C.WIDTH - 1, max(0, round(x + dx))), round(y + 2)
            if spot[1] >= C.HEIGHT or not solid.get_at(spot):
                return False
        r = max(w * 0.5, h * 0.4)
        return all(math.hypot(x - px, y - h * 0.4 - py) > (r + pr) * 0.72 for px, py, pr in placed)

    def settle(kind: str, w: int, h: int, color, x: float, y: float, lean: float) -> None:
        plan.append((kind, w, h, _OWN.get(kind, color), rng.randrange(1 << 20), x, y, lean))
        placed.append((x, y - h * 0.4, max(w * 0.5, h * 0.4)))

    for pile, (tones, wants) in zip(terrain.boulders, _PILES):
        for kind, small, wide, tone in wants:
            seats = _seats(rng, pile, 130)
            full = rng.uniform(small, wide)
            for scale in (1.0, 0.9, 0.8, 0.7, 0.6):      # the largest size that fits somewhere
                w = round(full * scale)
                h = round(w * (1.45 if kind == "tube" else _ASPECT[kind]))
                fits = []
                for x, y, out in seats:
                    if free(kind, w, h, x, y):
                        box = pygame.Rect(round(x - w / 2), round(y - h), w, h)
                        hidden = sum(box.clip(g).w * box.clip(g).h for g in groups) / (w * h)
                        fits.append((math.cos(out) - 2.0 * hidden + rng.uniform(0, 0.35), x, y, out))
                if fits and max(fits)[0] > 0.1:
                    _, x, y, out = max(fits)
                    level = 0.10 if kind in ("table", "seafan") else 0.28
                    settle(kind, w, h, tones[tone], x, y, max(-0.45, min(0.45, out * level + rng.uniform(-0.06, 0.06))))
                    break

    for kind, t, w, h, color in _HANGING:
        arch = pygame.Rect(terrain.reef_mounds[-1][0], (1, 1)).unionall(
            [pygame.Rect(p, (1, 1)) for p in terrain.reef_mounds[-1]])
        x = round(arch.left + arch.w * (t + rng.uniform(-0.04, 0.04)))
        y = max((yy for yy in range(arch.top, arch.bottom) if solid.get_at((x, yy))), default=arch.bottom)
        plan.append((kind, w, h, color, rng.randrange(1 << 20), x, y - 4, math.pi + rng.uniform(-0.12, 0.12)))
    for chain, t, kind, w, color in _ON_WOOD:
        x, y, r, along = _along(terrain.sunken_wood[chain], t + rng.uniform(-0.05, 0.05))
        side = along - math.pi / 2 if math.cos(along) > 0 else along + math.pi / 2   # the upper side
        lean = ((side + math.pi * 1.5) % math.tau - math.pi) * (0.35 if kind in ("seafan", "algae_red", "tube") else 0.85)
        x, y = x + math.cos(side) * r * 0.5, y + math.sin(side) * r * 0.5
        h = round(w * _ASPECT[kind])
        plan.append((kind, w, h, color, rng.randrange(1 << 20), x, y, lean))
    # Sand: low pieces that leave the nest cave and the gap between the piles open.
    for x, kind, w, h, color in ((30, "leather", 62, 50, (192, 154, 122)), (470, "acro", 128, 150, (198, 140, 116)),
                                 (712, "mushroom", 88, 42, (150, 148, 92))):
        plan.append((kind, w, h, color, rng.randrange(1 << 20), x, terrain.substrate_y(x) + 1 + _SINK, 0.0))
    ax, ay, aw, ah = terrain.anemone                   # its ledge is taken; the other places stay as they were
    plan = [p for p in plan if not (abs(p[5] - ax) < aw * 0.40 and ay - ah < p[6] < ay + 22)]
    return sorted(plan, key=lambda item: item[6])


def _back_plan(world: World) -> list[list[tuple]]:
    """Three depth steps of rear colonies: (kind, w, h, colour, seed, base x, base y)."""
    rng = random.Random(world.seed + 5531)
    terrain = world.terrain
    palette = (
        ("fan", (150, 110, 160)), ("bush", (140, 108, 150)),
        ("algae", (118, 74, 98)), ("bush", (150, 92, 112)), ("algae", (128, 84, 104)),
        ("algae", (130, 108, 44)), ("bush", (134, 108, 62)), ("algae", (108, 126, 48)),
        ("algae", (92, 122, 66)), ("bush", (104, 118, 74)),
        ("fan", (200, 130, 100)), ("bush", (176, 112, 96)),
    )
    # Only the open water between the piles shows this reef; it stays thin and low there so that the
    # sunken branches and the fish read clearly.
    ranges, weights = ((290, 560), (830, 1080)), (0.5, 0.5)
    steps = []
    for step, count in enumerate((8, 7, 6)):
        items: list[tuple] = []
        for _ in range(count * 5):
            if len(items) >= count:
                break
            lo, hi = rng.choices(ranges, weights)[0]
            x = rng.uniform(lo, hi)
            if any(abs(x - px) < 66 for _, _, _, _, _, px, _ in items):
                continue
            kind, color = rng.choice(palette)
            base = terrain.substrate_y(x) - rng.uniform(4, 30) - (2 - step) * 8
            h = int(base - rng.uniform(300, 470))
            wf = rng.uniform(0.8, 1.1) if kind in ("fan", "bush") else rng.uniform(0.5, 0.8)
            items.append((kind, max(60, int(h * wf)), h, color, rng.randrange(1 << 20), x, base))
        steps.append(sorted(items, key=lambda item: item[6]))
    return steps


def _ground(world: World) -> tuple[pygame.Surface, pygame.Surface]:
    """Where shadows may fall: rock and branches (not cave mouths), and the sand."""
    terrain = world.terrain
    white = (255, 255, 255, 255)
    rock = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
    for chain in terrain.sunken_wood:
        for (ax, ay, ar), (bx, by, br) in zip(chain, chain[1:]):
            pygame.draw.line(rock, (255, 255, 255, 185), (ax, ay), (bx, by), max(2, round((ar + br) * 0.85)))
    for poly in (terrain.land_polygon, *terrain.reef_mounds):
        pygame.draw.polygon(rock, white, poly)
    for cave in terrain.caves:
        if cave.kind == "tunnel":             # the passage itself runs behind the rock
            for mx, my, r in cave.mouths:
                pygame.draw.circle(rock, (0, 0, 0, 0), (mx, my), r + 2)
        else:
            pygame.draw.polygon(rock, (0, 0, 0, 0), cave.interior)
            pygame.draw.polygon(rock, (0, 0, 0, 0), cave.interior, 5)
    edge = [(x, round(terrain.substrate_y(x)) + 1) for x in range(0, C.WIDTH + 20, 20)]
    bed = [(0, C.HEIGHT), *edge, (C.WIDTH, C.HEIGHT)]
    sand = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
    sand.fill((255, 255, 255, 0))
    pygame.draw.polygon(sand, white, bed)
    pygame.draw.polygon(rock, (255, 255, 255, 0), bed)
    for up in range(_DRIFT):                  # sand drifts up the rock: one kind of shadow fades into the other
        share = int(255 * up / _DRIFT)
        line = [(x, y - up) for x, y in edge]
        pygame.draw.lines(sand, (255, 255, 255, 255 - share), False, line)
        cut = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
        cut.fill((255, 255, 255, 255))
        pygame.draw.lines(cut, (255, 255, 255, share), False, line)
        rock.blit(cut, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return rock, sand


def _coverage(surf: pygame.Surface) -> np.ndarray:
    return pygame.surfarray.array_alpha(surf).T.astype(np.float32) / 255


def _tint(world: World, rock: np.ndarray) -> np.ndarray:
    """Thin, broken pink-mauve coralline film on the wet rock: RGBA in 0..1."""
    rng = np.random.default_rng(world.seed + 4417)
    size = rock.shape
    broad = render.noise(rng, size, 9, 15, False)
    mid = render.noise(rng, size, 48, 84, False)
    fine = render.noise(rng, size, 240, 430, False)
    film = render.smooth(0.34, 0.95, broad + 0.55 * mid + 0.38 * fine)
    inner = np.clip(render.blur(rock, 5) * 2 - 1.05, 0, 1)
    y = np.arange(size[0], dtype=np.float32)[:, None]
    film = film * inner * render.smooth(world.terrain.water_top + 8, world.terrain.water_top + 60, y)
    film = film * render.smooth(645, 595, y)              # sand drifts up against the lowest rock
    out = np.zeros(size + (4,), np.float32)
    hue = np.clip(0.5 + 0.6 * render.noise(rng, size, 5, 9, False), 0, 1)[..., None]
    out[..., :3] = (np.array([168, 104, 134]) * hue + np.array([142, 108, 150]) * (1 - hue)) / 255
    out[..., 3] = 0.40 * film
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


def _pool(out: np.ndarray, x: float, y: float, wide: float, high: float = 6.0, dark: float = 0.6) -> None:
    """Add the dark contact pool under a foot at (x, y)."""
    yy, xx = np.ogrid[:out.shape[0], :out.shape[1]]
    d = ((xx - x) / wide) ** 2 + ((yy - y) / high) ** 2
    np.maximum(out, dark * np.exp(-(d.astype(np.float32) ** 1.6)), out)


def _bottoms(mask: np.ndarray, foot: int) -> np.ndarray:
    """Lowest covered row of every column that reaches the ground near row `foot`, else -1."""
    lo = max(0, foot - 8)
    band = mask[lo:] > 0.4
    return np.where(band.any(0), lo + band.shape[0] - 1 - band[::-1].argmax(0), -1)


def _contact(mask: np.ndarray, pad: int, foot: int) -> np.ndarray:
    """Shadow on level sand under light from above: it starts right where the colony goes into the
    sand and dies out within a few pixels, so nothing seems to hover."""
    h, w = mask.shape
    out = np.zeros((h + 2 * pad, w + 2 * pad), np.float32)
    low = _bottoms(mask, foot)
    cols = np.flatnonzero(low >= 0)
    if not len(cols):
        return out
    middle, half = (cols[0] + cols[-1]) / 2 + pad, (cols[-1] - cols[0]) / 2 + 4
    _pool(out, w / 2 + pad, foot + pad - 1, max(half * 1.1, w * 0.42), 9.0, 0.24)    # dim light below the crown
    _pool(out, middle, foot + pad - 2, half * 1.12, 5.5, 0.42)
    below = np.arange(out.shape[0], dtype=np.float32)[:, None] - pad - low[cols][None]
    touch = np.zeros_like(out)
    touch[:, cols + pad] = np.where(below > -3, 0.62 * np.exp(-np.maximum(below, 0) / 2.8), 0)
    return np.maximum(out, render.blur(touch, 1.0))


def _bury(img: np.ndarray, foot: int, seed: int) -> None:
    """Let the sand cover the lower edge of a foot: an uneven, grainy line instead of a clean rim."""
    rng = np.random.default_rng(seed)
    low = _bottoms(img[..., 3], foot)
    w = len(low)
    knots = np.arange(0, w + 9, 9)
    wave = np.interp(np.arange(w), knots, rng.random(len(knots)))
    grip = np.clip((low - foot + 8) / 5, 0, 1)            # the edge rises out of the sand at the sides
    line = low + 1 - grip * (2.5 + 4.5 * wave + rng.uniform(-0.7, 0.7, w))
    y = np.arange(img.shape[0], dtype=np.float32)[:, None] + rng.uniform(-0.6, 0.6, img.shape[:2])
    keep = np.where(low >= 0, np.clip(line[None] - y + 0.5, 0, 1), 1)
    shade = np.where(low >= 0, 0.35 * grip * np.exp(-np.maximum(line[None] - y, 0) / 4.0), 0)      # dark crease
    img[..., :3] *= (1 - shade)[..., None]
    img[..., 3] *= keep


def _root(img: np.ndarray, foot: int, seed: int, deep: float) -> np.ndarray:
    """Let the rock close over a foot, the way sand banks against the ornaments of the other tank:
    an uneven crest covers the lower edge and the contact shadow lies on the colony, above it.
    Returns the row of the crest in every column."""
    rng = np.random.default_rng(seed)
    low = _bottoms(img[..., 3], foot)
    w = len(low)
    x = np.arange(w)
    wave = np.interp(x, np.arange(0, w + 11, 11), rng.random(len(np.arange(0, w + 11, 11))))
    wave = 0.7 * wave + 0.3 * np.interp(x, np.arange(0, w + 4, 4), rng.random(len(np.arange(0, w + 4, 4))))
    cols = np.flatnonzero(low >= 0)
    if not len(cols):
        return np.full(w, float(foot))
    side = (x - (cols[0] + cols[-1]) / 2) / max(4.0, (cols[-1] - cols[0]) / 2)
    crest = foot + 1 - deep * (0.95 * wave + 0.75 * np.clip(np.abs(side), 0, 1) ** 2.2)      # round, like the foot
    line = np.minimum(crest, low - 1.0)
    y = np.arange(img.shape[0], dtype=np.float32)[:, None]
    above = line[None] - y
    held = low >= 0
    keep = np.where(held, np.clip((above + rng.uniform(-0.5, 0.5, img.shape[:2])) / 1.8 + 0.5, 0, 1), 1)
    dark = np.where(held, 0.36 * np.clip(1 - above / 13, 0, 1) ** 1.4, 0)
    img[..., :3] *= (1 - dark)[..., None]
    img[..., 3] *= keep
    return np.where(held, line, crest)


def _lay(mask: np.ndarray, pad: int, foot: float, big: bool) -> np.ndarray:
    """Shadow on the rock a colony grows from: joined to it at the foot, further off towards the crown."""
    h, w = mask.shape
    reach = 15.0 if big else 7.0
    rise = foot - np.arange(h + 2 * pad, dtype=np.float32) + pad          # height of every shadow row
    tall = np.where(rise < reach * 3, rise * 4 / 3, rise + reach)       # height of what throws it
    row = np.round(foot - tall).astype(int)
    out = np.zeros((h + 2 * pad, w + 2 * pad), np.float32)
    ok = (row >= 0) & (row < h) & (rise > -1)
    out[ok, pad + 3:pad + 3 + w] = mask[row[ok]]
    out = np.maximum(render.blur(out, 2.5) * 0.60, render.blur(out, 7.0) * 0.45)
    return out * np.exp(-np.maximum(-rise, 0) / 2.0)[:, None]


def _shade_surface(dark: np.ndarray) -> pygame.Surface:
    rgba = np.zeros(dark.shape + (4,), np.float32)
    rgba[..., :3], rgba[..., 3] = np.array(_SHADE) / 255, dark
    return render.surface(rgba).convert_alpha()


def _foot_width(mask: np.ndarray) -> float:
    """Half width of the colony close to the ground."""
    cols = np.flatnonzero((mask[-16:] > 0.4).any(0))
    return (cols[-1] - cols[0]) / 2 + 3 if len(cols) else 8.0


def _paint_front(world: World, plan: list[tuple], art3d: list[tuple], home: tuple) -> tuple[pygame.Surface, pygame.Surface]:
    """All fixed colonies, back to front, with their shadows on rock, sand and on each other;
    and the colonies alone."""
    rock, sand = (_coverage(s) for s in _ground(world))
    pad = 40
    fall = np.zeros((C.HEIGHT + 2 * pad, C.WIDTH + 2 * pad), np.float32)    # on rock
    floor = np.zeros_like(fall)                                             # on sand
    under = np.zeros_like(fall)                                             # on lower colonies
    colonies = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)

    def window(field: np.ndarray, x: int, y: int, h: int, w: int):
        """The part of a padded screen field under a box, and the matching part of the box."""
        y0, x0 = max(0, y + pad), max(0, x + pad)
        y1, x1 = min(field.shape[0], y + pad + h), min(field.shape[1], x + pad + w)
        return field[y0:y1, x0:x1], (slice(y0 - y - pad, y1 - y - pad), slice(x0 - x - pad, x1 - x - pad))

    mask, (px, py), foot = home                       # the anemone moves; only its shadow is painted here
    cast = _lay(mask, 26, foot, True)
    there, part = window(fall, px - 26, py - 26, *cast.shape)
    np.maximum(there, cast[part], there)
    for (_, w, _, _, _, x, y, _), (img, ax, ay) in zip(plan, art3d):
        px, py = round(x - ax), round(y - ay)
        planted = y > world.terrain.substrate_y(x)
        if planted:
            _bury(img, round(ay), round(x))
        upright = ay > img.shape[0] / 2
        spot = min(C.HEIGHT - 1, round(y)), min(C.WIDTH - 1, max(0, round(x)))
        rooted = upright and not planted and rock[spot] + sand[spot] > 0.9      # a branch is too thin to close over a foot
        if rooted:
            half = _foot_width(img[..., 3])
            crest = _root(img, round(ay), round(x), min(8.0, 2.0 + half * 0.18, img.shape[0] * 0.11))
        mask = img[..., 3].copy()
        h, w = mask.shape
        there, part = window(under, px, py, h, w)
        img[part][..., :3] *= (1 - 0.70 * there)[..., None]
        colonies.blit(render.surface(img), (px, py))
        if rooted:
            edge = ay - np.interp(np.arange(-40, 41) + ax, np.arange(w), crest)
            grown = forms.knobs(np.random.default_rng(round(x * 7 + y)), min(half, 36),
                                lambda at: np.interp(at, np.arange(-40, 41), edge))
            knobs, kx, ky = grown.render(0, 0, held=True)
            colonies.blit(render.surface(knobs), (round(x - kx), round(y - ky)))
        big = max(h, w) >= 70
        m = 26
        if rooted:
            cast = _lay(mask, m, ay, big)
        else:
            cast = _cast(mask, m, big)
            if upright:                       # no loose shadow below the foot
                below = np.arange(cast.shape[0], dtype=np.float32)[:, None] - (ay + m)
                cast *= np.exp(-np.maximum(below, 0) / 5.0)
            _pool(cast, ax + m, ay + m + 1, _foot_width(mask if upright else mask[::-1]) * 1.1)
        if planted:
            there, part = window(floor, px - m, py - m, *cast.shape)
            np.maximum(there, _contact(mask, m, round(ay))[part], there)
        there, part = window(fall, px - m, py - m, *cast.shape)
        np.maximum(there, cast[part], there)
        if big:
            shade = _spread(mask, m, 20, 8.0) * (1 - _spread(mask, m, 4, 6.0))
            there, part = window(under, px - m, py - m, *shade.shape)
            np.maximum(there, shade[part], there)
    # Shadow over tint is blended in floats: 8-bit blits leave blotches where both are faint.
    film = _tint(world, rock)
    dark = np.maximum(fall[pad:-pad, pad:-pad] * rock, floor[pad:-pad, pad:-pad] * sand)
    keep = film[..., 3] * (1 - dark)
    film[..., :3] = ((np.array(_SHADE, np.float32) / 255 * dark[..., None] + film[..., :3] * keep[..., None])
                     / np.maximum(dark + keep, 1e-4)[..., None])
    film[..., 3] = np.where(dark + keep < 0.035, 0, dark + keep)      # invisible, but costly to draw
    front = render.surface(film)
    front.blit(colonies, (0, 0))
    return front, colonies


def _group_art(img: np.ndarray, ay: float, w: int, h: int) -> pygame.Surface:
    """Centre a draggable colony on its fixed canvas, foot PAD px above the lower edge, set in the sand."""
    _bury(img, round(ay), w * 7 + h)
    out = pygame.Surface((w + 2 * art.PAD, h + 2 * art.PAD), pygame.SRCALPHA)
    out.blit(render.surface(img), (round((out.get_width() - img.shape[1]) / 2), round(h + art.PAD - ay)))
    return out


_SHADE = (8, 12, 24)
_GROUP_ART = {"macroalgae_a": ("algae_red", (156, 54, 76)), "macroalgae_b": ("algae_brown", (138, 116, 58)),
              "coral_branch": ("acro", (172, 122, 146)), "coral_plate": ("plates", (188, 128, 142)),
              "coral_soft": ("leathers", (186, 156, 122)), "coral_garden": ("garden", (118, 106, 100))}
_SIZES = {"macroalgae_a": (130, 104), "macroalgae_b": (124, 94), "coral_branch": (220, 260),
          "coral_plate": (260, 125), "coral_soft": (172, 182), "coral_garden": (170, 96)}
# The fixed colonies were composed round these places; the groups later moved a little, off the caves.
_PLANNED = {"coral_branch": 282, "coral_plate": 570, "coral_soft": 826}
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
    loops, *home = anemone.load(world)

    def paint() -> dict[str, pygame.Surface]:
        plan, back = _plan(world), _back_plan(world)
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
        rear = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
        for n, items in enumerate(back):
            sheet = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
            for kind, w, h, color, seed, x, y in items:
                image = art.backdrop(kind, seed, w, h, color)
                sheet.blit(image, (round(x - image.get_width() / 2), round(y - image.get_height() + art.PAD)))
            rear.blit(art.depth(sheet, *_DEPTH[n]), (0, 0))
        rear.blit(keep, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        surfaces["rear"] = rear
        surfaces["front"], surfaces["cover"] = _paint_front(world, plan, models[len(GROUPS):], home)
        return {key: surf.convert_alpha() for key, surf in surfaces.items()}

    surfaces = cached_surfaces("plants_saltwater", world.seed, paint)
    front = _tiles(surfaces["front"], 96)
    for tile, _ in front:
        tile.set_alpha(255, pygame.RLEACCEL)      # large clear and solid runs: cheaper to draw
    rock, sand = (s.convert_alpha() for s in _ground(world))
    world.bare_rock = pygame.mask.from_surface(rock, 200)
    world.bare_rock.erase(pygame.mask.from_surface(surfaces["cover"], 60), (0, 0))
    world.bare_rock.erase(pygame.mask.from_surface(_shade_surface(home[0]), 60), home[1])
    colonies = []
    for i, group in enumerate(GROUPS):
        amplitude = 3.5 if group.startswith("macroalgae") else 2.6 if group == "coral_soft" else 0.0
        colonies.append(_Colony(group, surfaces[group], i * 1.37, amplitude))
    return Module(layers=[_Sheets(Z.BACK_MID, _tiles(surfaces["rear"])), hair.HairLayer(world),
                          _Sheets(Z.PLANTS_BACK, front), *loops,
                          _Colonies(Z.PLANTS_BACK, colonies[:-1], rock, sand),
                          _Colonies(Z.PLANTS_FRONT, colonies[-1:], rock, sand), *plants_marine_emersed.layers(world)])
