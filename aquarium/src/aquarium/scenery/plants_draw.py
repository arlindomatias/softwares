"""Drawing toolkit for the plants: supersampled canvas, leaf painter and sway layer.

Owner: plants agent. Everything is painted once at build time; per frame the
layer only shifts pre-cut horizontal slices of each sprite (smooth, sub-pose
motion with very little overdraw).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Sequence

import numpy as np
import pygame

SS = 2  # supersampling factor of the build canvases

RGB = tuple[int, int, int]
Point = tuple[float, float]


def mix(a: Sequence[float], b: Sequence[float], t: float) -> RGB:
    """Linear blend of two colours."""
    t = min(1.0, max(0.0, t))
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t), int(a[2] + (b[2] - a[2]) * t))


def shade(c: Sequence[float], f: float) -> RGB:
    """Scale the brightness of a colour."""
    return (min(255, int(c[0] * f)), min(255, int(c[1] * f)), min(255, int(c[2] * f)))


def jitter(c: Sequence[float], rng, amount: float = 0.1) -> RGB:
    """Random brightness and hue variation."""
    f = 1.0 + rng.uniform(-amount, amount)
    warm = rng.uniform(-amount, amount) * 40
    return (min(255, max(0, int(c[0] * f + warm))), min(255, max(0, int(c[1] * f))),
            min(255, max(0, int(c[2] * f - warm * 0.5))))


# --------------------------------------------------------------- leaf profiles
# Half-width (0..1) as a function of the position t (0 base .. 1 tip).
def lance(t: float) -> float:
    return math.sin(math.pi * min(1.0, t ** 0.8)) ** 0.85


def ovate(t: float) -> float:
    return math.sin(math.pi * min(1.0, t ** 0.7)) ** 0.6


def rounded(t: float) -> float:
    return math.sqrt(max(0.0, 1.0 - (2.0 * t - 1.0) ** 2))


def strap(t: float) -> float:
    return min(1.0, 0.65 + t * 1.2) * min(1.0, (1.0 - t) * 3.2) ** 0.7


def ribbon(t: float) -> float:
    return min(1.0, 0.75 + 2.0 * t) * (1.0 - 0.93 * max(0.0, (t - 0.35) / 0.65) ** 1.7)


def fan(t: float) -> float:
    return min(1.0, t ** 0.9 * 1.15) * min(1.0, (1.0 - t) * 5.0) ** 0.5


class Canvas:
    """Supersampled SRCALPHA canvas addressed in screen coordinates."""

    def __init__(self, x0: float, y0: float, w: float, h: float, ground: RGB, ss: int = SS) -> None:
        self.ss = ss
        self.x0, self.y0 = int(x0), int(y0)
        self.w, self.h = max(2, int(w)), max(2, int(h))
        self.surf = pygame.Surface((self.w * ss, self.h * ss), pygame.SRCALPHA)
        # Transparent pixels carry the plant colour, so smoothscale makes no dark fringe.
        self.surf.fill((*ground, 0))

    def p(self, x: float, y: float) -> Point:
        return ((x - self.x0) * self.ss, (y - self.y0) * self.ss)

    def poly(self, pts: Sequence[Point], col: Sequence[int]) -> None:
        pygame.draw.polygon(self.surf, col, [self.p(x, y) for x, y in pts])

    def line(self, pts: Sequence[Point], col: Sequence[int], width: float = 1.0) -> None:
        pygame.draw.lines(self.surf, col, False, [self.p(x, y) for x, y in pts], max(1, round(width * self.ss)))

    def stroke(self, pts: Sequence[Point], col: Sequence[int], w0: float, w1: float) -> None:
        """Tapering line with rounded joints (stems, roots)."""
        n = len(pts) - 1
        for i in range(n):
            w = max(1, round((w0 + (w1 - w0) * i / max(1, n - 1)) * self.ss))
            a, b = self.p(*pts[i]), self.p(*pts[i + 1])
            pygame.draw.line(self.surf, col, a, b, w)
            if w > 2:
                pygame.draw.circle(self.surf, col, b, w / 2)

    def dot(self, x: float, y: float, r: float, col: Sequence[int]) -> None:
        pygame.draw.circle(self.surf, col, self.p(x, y), max(1.0, r * self.ss))

    def bake(self, nrng: np.random.Generator, grain: float = 0.12, top: float = 1.08,
             bottom: float = 0.90, haze: tuple[RGB, float] | None = None, dark: float = 1.0,
             blur: int = 0) -> tuple[pygame.Surface, int, int]:
        """Downscale, add leaf-surface grain and top light; return (surface, x, y)."""
        out = pygame.transform.smoothscale(self.surf, (self.w, self.h))
        rgb = pygame.surfarray.pixels3d(out)
        fine = nrng.random((self.w, self.h), dtype=np.float32) - 0.5
        coarse = nrng.random((self.w // 5 + 2, self.h // 5 + 2), dtype=np.float32) - 0.5
        coarse = np.repeat(np.repeat(coarse, 5, axis=0), 5, axis=1)[: self.w, : self.h]
        coarse = (coarse + np.roll(coarse, 2, axis=0) + np.roll(coarse, 2, axis=1)) / 3.0
        light = np.linspace(top, bottom, self.h, dtype=np.float32)[None, :]
        gain = (1.0 + grain * fine + grain * 1.6 * coarse) * light
        col = rgb * gain[:, :, None]
        if haze is not None:  # blend toward the water colour: reads as further back
            col = col * (1.0 - haze[1]) + np.array(haze[0], dtype=np.float32) * haze[1]
        rgb[:] = np.clip(col * dark, 0, 255).astype(np.uint8)
        del rgb
        if blur:
            out = pygame.transform.gaussian_blur(out, blur)
        return out, self.x0, self.y0


def spine(x: float, y: float, ang: float, length: float, curve: float, n: int,
          droop: float = 0.0) -> list[tuple[float, float, float]]:
    """Curved midline as (x, y, direction). ``droop`` bends the direction toward down."""
    pts = [(x, y, ang)]
    step = length / n
    a = ang
    for i in range(n):
        a += curve / n
        if droop:
            diff = math.atan2(math.sin(math.pi / 2 - a), math.cos(math.pi / 2 - a))
            a += diff * droop / n
        x += math.cos(a) * step
        y += math.sin(a) * step
        pts.append((x, y, a))
    return pts


def leaf(cv: Canvas, x: float, y: float, ang: float, length: float, width: float, col: RGB,
         *, profile: Callable[[float], float] = lance, curve: float = 0.0, droop: float = 0.0,
         alpha: int = 255, midrib: RGB | None = None, veins: int = 0, vein_col: RGB | None = None,
         wave: float = 0.0, waves: float = 3.0, gloss: float = 0.0, base_dark: float = 0.72,
         tip_col: RGB | None = None, n: int = 12) -> Point:
    """Paint one leaf (two shaded halves, gradient, midrib, veins). Returns its tip."""
    mid = spine(x, y, ang, length, curve, n, droop)
    left: list[Point] = []
    right: list[Point] = []
    for i, (px, py, a) in enumerate(mid):
        t = i / n
        half = width * 0.5 * profile(t)
        nx, ny = -math.sin(a), math.cos(a)
        wl = half * (1.0 + wave * math.sin(t * waves * 6.28))
        wr = half * (1.0 + wave * math.sin(t * waves * 6.28 + 2.2))
        left.append((px + nx * wl, py + ny * wl))
        right.append((px - nx * wr, py - ny * wr))
    # The half whose normal points up catches the lamp.
    left_lit = math.cos(ang) < 0
    for i in range(n):
        t = i / n
        c = col if tip_col is None else mix(col, tip_col, max(0.0, t * 1.5 - 0.5))
        g = base_dark + (1.12 - base_dark) * min(1.0, t * 1.4)
        for edge, lit in ((left, left_lit), (right, not left_lit)):
            quad = [mid[i][:2], edge[i], edge[i + 1], mid[i + 1][:2]]
            cv.poly(quad, (*shade(c, g * (1.10 if lit else 0.84)), alpha))
    if veins:
        vc = vein_col or shade(col, 1.3)
        for k in range(veins):
            i = 1 + int(k * (n - 3) / max(1, veins))
            j = min(n, i + 2)
            for edge in (left, right):
                ex = mid[j][0] + (edge[j][0] - mid[j][0]) * 0.82
                ey = mid[j][1] + (edge[j][1] - mid[j][1]) * 0.82
                cv.line([mid[i][:2], (ex, ey)], (*vc, alpha), 0.5)
    if gloss:
        lit_edge = left if left_lit else right
        pts = [((mid[i][0] + lit_edge[i][0]) / 2, (mid[i][1] + lit_edge[i][1]) / 2)
               for i in range(n // 4, n - n // 4)]
        if len(pts) > 1:
            cv.line(pts, (*mix(col, (215, 232, 220), gloss), alpha), max(0.8, width * 0.09))
    if midrib is not None:
        cv.stroke([m[:2] for m in mid[: n]], (*midrib, alpha), max(0.6, width * 0.09), 0.4)
    return mid[-1][0], mid[-1][1]


# ------------------------------------------------------------------ animation
@dataclass
class Sprite:
    """A baked plant part and how it moves."""
    surf: pygame.Surface
    x: int
    y: int
    base_y: float = 0.0      # attachment height: zero motion here
    span: float = 1.0        # distance from the attachment to the free end
    amp: float = 0.0         # sway amplitude at the free end, px (0 = static)
    speed: float = 0.8       # rad/s
    phase: float = 0.0
    wave: float = 2.0        # phase lag between base and tip
    current: float = 0.0     # px of bend at the free end per 45 px/s of current
    power: float = 1.6
    slice_h: int = 10
    group: str = ""          # layout placement id this sprite moves with ("" = fixed)
    fine: bool = False       # thin blades: short slices and half-pixel sway (no stair steps)


def _shifted(piece: pygame.Surface, f: float) -> pygame.Surface:
    """``piece`` moved ``f`` px to the right (0 < f < 1) on a canvas one pixel wider."""
    w, h = piece.get_size()
    out = pygame.Surface((w + 1, h), pygame.SRCALPHA)
    a = np.zeros((w + 1, h), dtype=np.float32)
    rgb = np.zeros((w + 1, h, 3), dtype=np.float32)
    src_a = pygame.surfarray.pixels_alpha(piece).astype(np.float32)
    src = pygame.surfarray.pixels3d(piece) * src_a[:, :, None]  # premultiplied: no dark fringe
    for off, k in ((0, 1.0 - f), (1, f)):
        a[off:off + w] += src_a * k
        rgb[off:off + w] += src * k
    pygame.surfarray.pixels3d(out)[:] = (rgb / np.maximum(a, 1.0)[:, :, None] + 0.5).astype(np.uint8)
    pygame.surfarray.pixels_alpha(out)[:] = (a + 0.5).astype(np.uint8)
    return out


def _segments(band: pygame.Surface, gap: int = 48) -> list[pygame.Rect]:
    """Columns of ``band`` that hold pixels, split where at least ``gap`` px are empty."""
    used = np.flatnonzero(pygame.surfarray.pixels_alpha(band).max(axis=1) >= 4)
    if not used.size:
        return []
    cuts = np.flatnonzero(np.diff(used) > gap)
    starts = used[np.concatenate(([0], cuts + 1))]
    ends = used[np.concatenate((cuts, [used.size - 1]))]
    h = band.get_height()
    return [pygame.Rect(int(a), 0, int(b - a) + 1, h) for a, b in zip(starts, ends)]


class SwayLayer:
    """Draws all sprites in order; moving ones are sheared row slice by row slice."""

    def __init__(self, z: int, sprites: list[Sprite]) -> None:
        self.z = z
        self.sprites = list(sprites)
        self.group_ids: list[str] = sorted({s.group for s in sprites if s.group})
        self.gindex = {g: i + 1 for i, g in enumerate(self.group_ids)}
        self.pieces = [self.slice_sprite(s) for s in self.sprites]
        self.amp = np.array([s.amp for s in sprites], dtype=np.float32)
        self.speed = np.array([s.speed for s in sprites], dtype=np.float32)
        self.phase = np.array([s.phase for s in sprites], dtype=np.float32)
        self.gain = [s.current for s in sprites]
        self.probe = [(s.x + s.surf.get_width() * 0.5, s.base_y - s.span * 0.7) for s in sprites]
        self.cur = np.zeros(len(sprites), dtype=np.float32)
        # Reactions: damped spring per sprite (px at the free end) kicked by passing fish.
        self.kd = np.zeros(len(sprites), dtype=np.float32)
        self.kv = np.zeros(len(sprites), dtype=np.float32)
        self.taps: list[tuple[float, float, float]] = []
        self.last_t = 0.0
        self.tick = 0
        self.world = None
        self.assemble()

    @staticmethod
    def slice_sprite(s: Sprite) -> list[tuple]:
        """Cut one sprite into row slices (the unit that is sheared): (surf, x, y, t, hp, w, h, alt) each.

        ``alt`` is None, or for ``fine`` sprites the same slice half a pixel further right."""
        out = []
        w, h = s.surf.get_size()
        step = (10 if s.fine else s.slice_h) if s.amp or s.current else 64
        for top in range(0, h, step):
            band = s.surf.subsurface((0, top, w, min(step, h - top)))
            for part in _segments(band):
                r = band.subsurface(part).get_bounding_rect(min_alpha=4).move(part.topleft)
                if not r.width or not r.height:
                    continue
                y = s.y + top + r.y
                t = min(1.2, abs(s.base_y - (s.y + top + band.get_height() / 2)) / max(1.0, s.span))
                piece = band.subsurface(r).convert_alpha()
                alt = None
                if s.fine:
                    piece, alt = _shifted(piece, 0.25), _shifted(piece, 0.75)
                    alt.set_alpha(255, pygame.RLEACCEL)
                piece.set_alpha(255, pygame.RLEACCEL)  # skip transparent runs when blitting
                out.append((piece, s.x + r.x, y, t, t ** s.power if s.amp or s.current else 0.0,
                            piece.get_width(), r.height, alt))
        return out

    def assemble(self) -> None:
        """(Re)build the per-piece arrays from the per-sprite slices (start-up and growth changes)."""
        sprites = self.sprites
        surfs, alts, xs, ys, hp, hh, owner, pgrp, pw, ph = [], [], [], [], [], [], [], [], [], []
        for i, (s, pieces) in enumerate(zip(sprites, self.pieces)):
            g = self.gindex.get(s.group, 0)
            for piece, x, y, t, h, w, hgt, alt in pieces:
                surfs.append(piece)
                alts.append(alt)
                xs.append(x)
                ys.append(y)
                hh.append(t)
                hp.append(h)
                owner.append(i)
                pgrp.append(g)
                pw.append(w)
                ph.append(hgt)
        self.surfs = surfs
        self.xs0 = np.array(xs, dtype=np.float32)      # positions at the default layout
        self.xs = self.xs0.copy()
        self.ys0 = np.array(ys, dtype=np.int32)
        self.ys = ys
        self.pg = np.array(pgrp, dtype=np.intp)
        self.alts = alts
        self.base_surfs = list(self.surfs)
        self.base_alts = alts
        self.fine = np.array([j for j, a in enumerate(alts) if a is not None], dtype=np.intp)
        self.flip_surfs: dict[int, pygame.Surface] = {}
        self.gstate: tuple = ()
        self.gpieces = {g: np.flatnonzero(self.pg == self.gindex[g]) for g in self.group_ids}
        self.pw = np.array(pw, dtype=np.float32)
        self.ph = np.array(ph, dtype=np.float32)
        self.hp = np.array(hp, dtype=np.float32)
        self.owner = np.array(owner, dtype=np.intp)
        self.lag = np.array(hh, dtype=np.float32) * np.array([sprites[i].wave for i in owner], dtype=np.float32)
        moving = np.flatnonzero(self.hp > 0)
        self.mv = moving
        self.mv_owner = self.owner[moving]
        self.mv_cx = self.xs[moving] + self.pw[moving] * 0.5
        self.mv_cy = np.array([self.ys[j] for j in moving], dtype=np.float32) + self.ph[moving] * 0.5
        self.mv_hw = self.pw[moving] * 0.5
        self.mv_hh = self.ph[moving] * 0.5
        self.mv_cx0 = self.mv_cx.copy()
        self.mv_cy0 = self.mv_cy.copy()

    def replace(self, new: dict[int, tuple[Sprite, list[tuple]]]) -> None:
        """Swap sprites (same slots, new art) with their pre-cut slices, then rebuild the arrays."""
        for i, (sprite, pieces) in new.items():
            self.sprites[i] = sprite
            self.pieces[i] = pieces
            self.probe[i] = (sprite.x + sprite.surf.get_width() * 0.5, sprite.base_y - sprite.span * 0.7)
        self.assemble()

    def bind(self, world) -> None:
        """Subscribe to glass taps (global wave) and remember the world for timing."""
        from aquarium.core import events
        self.world = world
        self.last_t = world.time
        world.events.on(events.TAP_GLASS, self.on_tap)

    def on_tap(self, pos=None, strength: float = 0.6, **_) -> None:
        if self.world is not None and self.mv.size:
            x = float(pos[0]) if pos is not None else 640.0
            self.taps.append((self.world.time, x, float(strength)))

    def _kick(self, world, dt: float) -> None:
        """Fish swimming close to a stem or blade give it a small damped impulse."""
        if not self.mv.size:
            return
        fish = [f for f in world.fish if f.alive]
        if fish:
            fx = np.fromiter((f.pos.x for f in fish), np.float32, len(fish))
            fy = np.fromiter((f.pos.y for f in fish), np.float32, len(fish))
            sp = np.fromiter((f.vel.length() for f in fish), np.float32, len(fish))
            ok = sp > 12.0
            if ok.any():
                fx, fy, sp = fx[ok], fy[ok], sp[ok]
                dx = np.abs(fx[None, :] - self.mv_cx[:, None]) - self.mv_hw[:, None]
                dy = np.abs(fy[None, :] - self.mv_cy[:, None]) - self.mv_hh[:, None]
                d = np.hypot(np.maximum(dx, 0), np.maximum(dy, 0))
                near = d < 22.0
                if near.any():
                    side = np.sign(self.mv_cx[:, None] - fx[None, :])
                    w = near * (1.0 - d / 22.0) * np.minimum(1.0, sp / 70.0)[None, :] * side
                    imp = np.bincount(self.mv_owner, weights=w.sum(axis=1), minlength=self.kv.size)
                    self.kv += np.clip(imp, -1.5, 1.5).astype(np.float32) * 9.0
        # spring: period about 0.9 s, e-fold decay about 0.6 s
        self.kv += (-48.7 * self.kd - 3.4 * self.kv) * dt
        self.kd += self.kv * dt
        np.clip(self.kd, -5.0, 5.0, out=self.kd)

    def _apply_layout(self, world) -> None:
        """Re-position the sprites of every moved group (cheap: no repaint, only offsets).

        A group follows its placement (or the drag preview): shifted by dx, by the sand height
        change, and mirrored around the anchor when flipped.
        """
        layout, terrain = world.layout, world.terrain
        preview = world.drag_preview
        state = []
        for g in self.group_ids:
            p = layout.items.get(g)
            if p is None:
                state.append((0.0, False))
                continue
            x, flip = preview.get(g, (p.x, p.flip))
            state.append((round(float(x), 1), bool(flip)))
        state = tuple(state)
        if state == self.gstate:
            return
        self.gstate = state
        xs = self.xs0.copy()
        ys = self.ys0.copy()
        surfs = list(self.base_surfs)
        alts = list(self.base_alts)
        for g, (x, flip) in zip(self.group_ids, state):
            p = layout.items.get(g)
            if p is None:
                continue
            idx = self.gpieces[g]
            dy = int(round(terrain.substrate_y(x) - terrain.substrate_y(p.default_x)))
            if flip:
                for j in idx.tolist():
                    pair = self.flip_surfs.get(j)
                    if pair is None:
                        a, b = self.base_surfs[j], self.base_alts[j]
                        # mirroring swaps the two half-pixel phases
                        pair = self.flip_surfs[j] = tuple(
                            None if s is None else pygame.transform.flip(s, True, False)
                            for s in ((a, None) if b is None else (b, a)))
                    surfs[j], alts[j] = pair
                # mirror around the anchor (default x), then move by dx
                xs[idx] = 2.0 * p.default_x - (self.xs0[idx] + self.pw[idx]) + (x - p.default_x)
            else:
                xs[idx] = self.xs0[idx] + (x - p.default_x)
            ys[idx] = self.ys0[idx] + dy
        self.xs = xs
        self.ys = ys.tolist()
        self.surfs = surfs
        self.alts = alts
        if self.mv.size:
            self.mv_cx = self.xs[self.mv] + self.pw[self.mv] * 0.5
            self.mv_cy = ys[self.mv].astype(np.float32) + self.ph[self.mv] * 0.5

    def draw(self, screen: pygame.Surface, world) -> None:
        if not self.surfs:
            return
        if self.group_ids:
            self._apply_layout(world)
        t = world.time
        self.tick += 1
        if self.tick % 3 == 0:  # reactions run at third rate: cheap and still smooth
            dt = min(0.1, max(0.0, t - self.last_t))
            self.last_t = t
            self._kick(world, dt)
        for i, gain in enumerate(self.gain):
            if gain:
                self.cur[i] = world.current(*self.probe[i]).x * gain / 45.0
        o = self.owner
        a = self.phase[o] + self.speed[o] * t - self.lag
        sway = np.sin(a) + 0.35 * np.sin(a * 1.93 + 1.7)
        push = self.kd[o]
        if self.taps:
            self.taps = [k for k in self.taps if t - k[0] < 2.6]
            for t0, tx, st in self.taps:
                arg = t - t0 - np.abs(self.xs - tx) / 520.0
                env = np.where(arg > 0, np.exp(-2.2 * np.maximum(arg, 0)), 0.0)
                push = push + st * 3.2 * env * np.sin(9.0 * arg)
        dx = self.hp * (self.amp[o] * sway + self.cur[o] + push)
        pos = self.xs + dx
        xs = np.rint(pos).astype(np.int32)
        surfs = self.surfs
        if self.fine.size:
            half = np.floor(pos[self.fine] * 2.0).astype(np.int32)
            xs[self.fine] = half >> 1
            surfs = list(surfs)
            for j in self.fine[(half & 1).astype(bool)].tolist():
                surfs[j] = self.alts[j]
        screen.fblits(list(zip(surfs, zip(xs.tolist(), self.ys))))
