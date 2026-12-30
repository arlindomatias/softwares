"""Marine colonies follow layout, growth, pruning, and currents."""
from __future__ import annotations

import math
import random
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

if TYPE_CHECKING:
    from aquarium.core.world import World

GROUPS = ("macroalgae_a", "macroalgae_b", "coral_branch",
          "coral_plate", "coral_soft", "coral_garden")


@dataclass
class _Colony:
    """A colony stores only its current size and mirror pair."""
    group: str
    image: pygame.Surface
    phase: float
    amplitude: float
    pieces: list[tuple[pygame.Surface, pygame.Surface, int, float]] = field(default_factory=list)
    size: tuple[int, int] = (0, 0)

    def resize(self, width: int, height: int) -> None:
        if self.size == (width, height):
            return
        self.size = width, height
        image = pygame.transform.smoothscale(self.image, self.size)
        mirror = pygame.transform.flip(image, True, False)
        self.pieces = []
        step = 6 if self.amplitude > 1 else height
        for y in range(0, height, step):
            rect = (0, y, width, min(step, height - y))
            normal, flipped = image.subsurface(rect), mirror.subsurface(rect)
            self.pieces.append((normal, flipped, y, (1.0 - y / height) ** 1.6))


class _Colonies:
    """Cached reef sprites move without changing shared world state."""

    def __init__(self, z: int, colonies: list[_Colony]) -> None:
        self.z = z
        self.colonies = colonies

    def draw(self, screen: pygame.Surface, world: World) -> None:
        clip = screen.get_clip()
        top = int(world.terrain.water_top) + 3
        screen.set_clip(clip.clip(pygame.Rect(0, top, C.WIDTH, C.HEIGHT - top)))
        seq = []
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
            current = world.current(x, floor - height * 0.65).x
            phase = world.time * 0.75 + colony.phase
            bend = colony.amplitude * (math.sin(phase) + 0.25 * math.sin(phase * 1.7)
                                       + max(-1.0, min(1.0, current / 45)) * 0.6)
            for normal, mirrored, y, free in colony.pieces:
                sway = bend * free
                seq.append((mirrored if flip else normal,
                            (round(x - width / 2 + sway), round(floor - height + y))))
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


def _outline_y(poly: list[tuple[int, int]], x: float) -> float:
    return min(ay + (by - ay) * (x - ax) / (bx - ax)
               for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1])
               if min(ax, bx) <= x < max(ax, bx))


def _slope(poly: list[tuple[int, int]], x: float, y: float) -> tuple[float, float, float]:
    """Distance to the outline, slope angle of the nearest edge, outward normal angle."""
    best = (1e9, 0.0, -math.pi / 2)
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
        d = math.hypot(x - ax - dx * t, y - ay - dy * t)
        if d < best[0]:
            length = math.hypot(dx, dy)
            nx, ny = dy / length, -dx / length
            if _inside(poly, x + nx * 8, y + ny * 8):
                nx, ny = -nx, -ny
            ang = math.atan2(dy, dx)
            ang = ang - math.pi if ang > math.pi / 2 else ang + math.pi if ang < -math.pi / 2 else ang
            best = (d, ang, math.atan2(ny, nx))
    return best


_STONES = ((860, 1030, 560), (1085, 1185, 590))   # default stone footprints: x0, x1, min y
_ASPECT = {"table": 0.55, "acro": 0.85, "tube": 1.0, "seafan": 1.25, "brain": 0.55, "leather": 0.75,
           "plate": 0.38, "vase": 1.1, "zoa": 0.34, "cluster": 0.8, "mushroom": 0.45}
# One dominant colony, a few medium ones, a few small ones at the feet; related tones and one accent.
_MOUNDS = (
    dict(main=((214, 150, 120), (200, 130, 112), (188, 150, 112)), accent=(102, 151, 132),
         dom="table", region=(60, 215, 440, 610), medium=("acro", "brain", "leather", "zoa"),
         accent_kind="brain"),
    dict(main=((120, 128, 76), (138, 148, 96), (104, 126, 84)), accent=(184, 118, 80),
         dom="acro", region=(585, 765, 380, 560), medium=("brain", "leather", "seafan", "zoa"),
         accent_kind="vase"),
    dict(main=((150, 120, 170), (172, 140, 188), (176, 120, 142)), accent=(204, 172, 72),
         dom="tube", region=(1020, 1190, 330, 540), medium=("acro", "leather", "seafan", "brain"),
         accent_kind="vase"),
)
_WALL = dict(main=((190, 100, 118), (214, 150, 120), (176, 120, 142)), accent=(120, 128, 76),
             dom="seafan", region=(30, 210, 270, 440), medium=("brain", "leather", "zoa", "acro"),
             accent_kind="brain")


def _plan(world: World) -> list[tuple]:
    """Few, big colonies: (kind, w, h, colour, seed, base x, base y, lean, rot)."""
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
        return any(x0 - 8 < x < x1 + 8 and y > ymin for x0, x1, ymin in _STONES)

    def put(poly, kind, w, color, x, y, spacing=0.62, h=None) -> bool:
        w = round(w)
        h = h or round(w * _ASPECT[kind])
        if y - h < top + 10 or blocked(x, y, w, h):
            return False
        if poly is not None and not all(_inside(poly, x + dx, y - 4) for dx in (-w * 0.22, 0, w * 0.22)):
            return False
        r = max(w * 0.5, h * 0.4)
        if any(math.hypot(x - px, y - h * 0.4 - py) < (r + pr) * spacing for px, py, pr in placed):
            return False
        lean = rot = 0.0
        if poly is not None:
            dist, slope, normal = _slope(poly, x, y)
            near = max(0.0, 1.0 - dist / 60)
            out = (normal + math.pi / 2 + math.pi) % math.tau - math.pi
            lean = max(-1.0, min(1.0, out)) * 0.8 * near + rng.uniform(-0.2, 0.2)
        if kind == "table":
            lean = math.copysign(max(0.3, abs(lean)), lean)
        plan.append((kind, w, h, color, rng.randrange(1 << 20), x, y, lean, rot))
        placed.append((x, y - h * 0.4, r))
        return True

    def compose(poly, spec, ranges, n_medium, n_small):
        x0, x1, y0, y1 = spec["region"]
        main = spec["main"]
        dom = None
        for _ in range(200):
            x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
            w = rng.uniform(150, 200)
            if put(poly, spec["dom"], w, main[0], x, y):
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
    sand = ((95, "leather", 125, (214, 150, 120)), (478, "acro", 170, (214, 150, 120)),
            (716, "brain", 100, (138, 148, 96)), (612, "tube", 90, (196, 112, 62)))
    for x, kind, w, colour in sand:
        h = 250 if kind == "acro" else round(w * _ASPECT[kind])
        y = terrain.substrate_y(x) + 1
        plan.append((kind, w, h, colour, rng.randrange(1 << 20), x, y, 0.0, 0.0))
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


_MATS = {"film": (3, ((170, 142, 156), (158, 140, 158), (176, 148, 148))),
         "turf": (3, ((136, 128, 98), (122, 130, 102), (140, 124, 102)))}
_TARGETS = (0.62, 0.60, 0.60, 0.52, 0.5)   # mounds below y=230, the left wall, the lower wall


def _clips(world: World, pad: int = 200) -> tuple[pygame.Surface, pygame.Surface]:
    """Where growth may be painted: the rock (padded), and rock plus sand (screen sized)."""
    terrain = world.terrain
    clip = pygame.Surface((C.WIDTH + 2 * pad, C.HEIGHT + 2 * pad), pygame.SRCALPHA)
    for poly in (terrain.land_polygon, *terrain.reef_mounds):
        shifted = [(x + pad, y + pad) for x, y in poly]
        pygame.draw.polygon(clip, (255, 255, 255, 255), shifted)
        pygame.draw.polygon(clip, (255, 255, 255, 255), shifted, 8)
    ground = clip.subsurface((pad, pad, C.WIDTH, C.HEIGHT)).copy()
    sand = [(0, C.HEIGHT)] + [(x, round(terrain.substrate_y(x)) + 2) for x in range(0, C.WIDTH + 20, 20)]
    pygame.draw.polygon(ground, (255, 255, 255, 255), [*sand, (C.WIDTH, C.HEIGHT)])
    for surf, off in ((clip, pad), (ground, 0)):
        for x0, x1, ymin in _STONES:
            surf.fill((0, 0, 0, 0), pygame.Rect(x0 + off, ymin + off, x1 - x0, C.HEIGHT))
        for cave in terrain.caves:
            for mx, my, r in cave.mouths:
                pygame.draw.circle(surf, (0, 0, 0, 0), (mx + off, my + off), r + 5)
    return clip, ground


def _mats(world: World, colonies: pygame.Surface, clip: pygame.Surface, pad: int = 200) -> pygame.Surface:
    """Continuous low films and turf fill the rock between the big colonies until the cover goal."""
    terrain = world.terrain
    rng = random.Random(world.seed + 4417)
    inside = pygame.surfarray.array_alpha(clip)[pad:-pad, pad:-pad] > 0
    mats = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
    live = pygame.surfarray.array_alpha(colonies) > 60
    polys = [*terrain.reef_mounds, terrain.land_polygon, terrain.land_polygon]
    for n, (poly, target) in enumerate(zip(polys, _TARGETS)):
        shape = pygame.Surface((C.WIDTH, C.HEIGHT))
        pygame.draw.polygon(shape, (255, 255, 255), poly)
        region = (pygame.surfarray.array3d(shape)[:, :, 0] > 0) & inside
        if n == 3:
            region[280:] = False
            region[:, :190] = False
            region[:, 450:] = False
        elif n == 4:
            region[170:] = False
            region[:, :500] = False
            region[:, 660:] = False
        else:
            region[:, :230] = False
        total = max(1, int(region.sum()))
        skip = np.zeros_like(region)
        for _ in range(700):
            free = np.flatnonzero(region & ~live & ~skip)
            if not len(free) or (live & region).sum() / total >= target:
                break
            x, y = divmod(int(free[rng.randrange(len(free))]), C.HEIGHT)
            skip[x, y] = True
            cell = random.Random((x // 130) * 977 + (y // 110) * 131 + n)
            kind = cell.choices(list(_MATS), [v[0] for v in _MATS.values()])[0]
            color = cell.choice(_MATS[kind][1])
            w = rng.uniform(90, 210)
            h = w * rng.uniform(0.30, 0.46)
            _, slope, _ = _slope(poly, x, y)
            image, ax, ay = art.sprite(kind, rng.randrange(1 << 20), round(w), round(h), color, 0.0,
                                       max(-0.2, min(0.2, slope * 0.25)))
            image = pygame.transform.gaussian_blur(image, 2)
            image.fill((255, 255, 255, 190), special_flags=pygame.BLEND_RGBA_MULT)
            px, py = x - ax, y - ay
            image.blit(clip, (0, 0), area=pygame.Rect(px + pad, py + pad, *image.get_size()),
                       special_flags=pygame.BLEND_RGBA_MIN)
            mats.blit(image, (px, py))
            x0, y0 = max(0, px), max(0, py)
            x1, y1 = min(C.WIDTH, px + image.get_width()), min(C.HEIGHT, py + image.get_height())
            if x1 > x0 and y1 > y0:
                live[x0:x1, y0:y1] |= pygame.surfarray.array_alpha(
                    mats.subsurface((x0, y0, x1 - x0, y1 - y0))) > 60
    return mats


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
        for i, group in enumerate(GROUPS):
            surfaces[group] = art.colony(group, world.seed + 8200 + i * 71, *_SIZES[group])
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
        colonies = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
        shadows = pygame.Surface((C.WIDTH, C.HEIGHT), pygame.SRCALPHA)
        clip, ground = _clips(world)
        shade_rng = random.Random(world.seed + 31)
        for kind, w, h, color, seed, x, y, lean, rot in plan:
            image, ax, ay = art.sprite(kind, seed, w, h, color, lean, rot)
            pos = (round(x - ax), round(y - ay))
            if max(image.get_size()) >= 70:
                cast, pad = art.drop_shadow(image, shade_rng.randint(5, 8), 120)
                shadows.blit(cast, (pos[0] - pad, pos[1] - pad + shade_rng.randint(8, 16)))
            else:
                shadows.blit(art.shadow(image), (pos[0] + 1, pos[1] + 3))
            colonies.blit(image, pos)
        shadows.blit(ground, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        front = _mats(world, colonies, clip)
        front.blit(shadows, (0, 0))
        front.blit(colonies, (0, 0))
        surfaces["front"] = front
        return surfaces

    surfaces = cached_surfaces("plants_saltwater", world.seed, paint)
    rear = []
    for n in range(2):
        pos = tuple(v - 1 for v in surfaces[f"rear_{n}_pos"].get_size())
        rear.append((surfaces[f"rear_{n}"], pos))
    colonies = []
    for i, group in enumerate(GROUPS):
        amplitude = 3.5 if group.startswith("macroalgae") else 2.6 if group == "coral_soft" else 0.0
        colonies.append(_Colony(group, surfaces[group], i * 1.37, amplitude))
    return Module(layers=[_RearReef(_tiles(rear[0][0], 64, rear[0][1]),
                                 _tiles(rear[1][0], 64, rear[1][1])), _Sheets(Z.PLANTS_BACK, _tiles(surfaces["front"])),
                          _Colonies(Z.PLANTS_BACK, colonies[:-1]),
                          _Colonies(Z.PLANTS_FRONT, colonies[-1:]), *plants_marine_emersed.layers(world)])
