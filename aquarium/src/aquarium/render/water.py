"""Room, water volume, caustics and the water surface."""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import events as E
from aquarium.core import layers as Z
from aquarium.core.layout import Layout
from aquarium.core.terrain import Terrain

from .profile import FRESH, Profile, profile_for
from .state import FALL_HIT_X, RenderState
from .util import smoothstep, surface_rgb, surface_rgba, value_noise

W, H = C.WIDTH, C.HEIGHT
ADD = pygame.BLEND_ADD


class Room:
    """Dark warm grey wall behind everything."""

    z = Z.ROOM

    @staticmethod
    def make(prof: Profile = FRESH) -> dict[str, pygame.Surface]:
        t = np.linspace(0.0, 1.0, H)[:, None, None]
        rgb = np.array(prof.room[0]) * (1 - t) + np.array(prof.room[1]) * t
        rgb = np.repeat(rgb, W, axis=1)
        rgb += np.random.default_rng(3).uniform(-0.7, 0.7, (H, W, 1))
        return {"room": surface_rgb(rgb)}

    def __init__(self, assets: dict[str, pygame.Surface], prof: Profile = FRESH) -> None:
        self.surf = assets["room"]
        self.top = prof.top

    def draw(self, screen, world) -> None:
        # Below the water line the backdrop and the water cover everything.
        screen.blit(self.surf, (0, 0), (0, 0, W, self.top + 4))


def water_tint(tannin: float, turbidity: float, depth: np.ndarray,
               prof: Profile = FRESH) -> tuple[np.ndarray, np.ndarray]:
    """Colour (N, 3) and opacity (N,) 0..1 of the water for depth fractions 0..1."""
    d = depth[:, None]
    mid = smoothstep(d, 0.0, 0.55)
    low = smoothstep(d, 0.45, 1.0)
    rgb = np.array(prof.water_surf) * (1 - mid) + np.array(prof.water_mid) * mid
    rgb = rgb * (1 - low) + np.array(prof.water_deep) * low
    alpha = prof.alpha_base + prof.alpha_gain * d[:, 0] ** 1.2
    # Tea stain from the driftwood.
    k = min(max(tannin, 0.0), 1.0)
    rgb = rgb * (1 - 0.55 * k) + np.array([106.0, 74, 28]) * (0.55 * k)
    alpha = alpha + 0.12 * k
    # Grey-green haze.
    u = min(max(turbidity, 0.0), 1.0)
    rgb = rgb * (1 - 0.7 * u) + np.array(prof.haze) * (0.7 * u)
    alpha = alpha + 0.34 * u
    return rgb, np.clip(alpha, 0.0, 0.9)


class WaterValues:
    """Quantised tannin / turbidity, so surfaces are rebuilt only on visible changes."""

    def __init__(self) -> None:
        self.key: tuple[int, int] | None = None

    def changed(self, world) -> bool:
        key = (round(world.water.tannin * 40), round(world.water.turbidity * 40))
        if key == self.key:
            return False
        self.key = key
        return True


_GLOW_SURF: dict[str, pygame.Surface] = {}


def glow_surface(prof: Profile = FRESH) -> pygame.Surface:
    """Lamp glow of the water as an opaque RGB surface (with a positive 0..1.2 dither), built once per tank."""
    if prof.tank_id not in _GLOW_SURF:
        rng = np.random.default_rng(12)
        glow = lamp_glow(prof)[:, :, None] * np.array(prof.glow)
        glow += rng.uniform(0.0, 1.2, (prof.wh, W, 1)).astype(np.float32)
        _GLOW_SURF[prof.tank_id] = surface_rgb(glow)
    return _GLOW_SURF[prof.tank_id]


def water_rgb_surface(tannin: float, turbidity: float, prof: Profile = FRESH) -> pygame.Surface:
    """Opaque (W, WH) water colour: a vertical gradient plus the lamp glow, built with blits (~1 ms)."""
    rgb, _ = water_tint(tannin, turbidity, np.linspace(0.0, 1.0, prof.wh), prof)
    col = pygame.Surface((1, prof.wh)).convert()
    pygame.surfarray.blit_array(col, np.clip(np.rint(rgb), 0, 255).astype(np.uint8)[None, :, :])
    surf = pygame.transform.scale(col, (W, prof.wh)).convert()
    surf.blit(glow_surface(prof), (0, 0), special_flags=ADD)
    return surf


def _finish(rgb_surf: pygame.Surface, alpha: np.ndarray) -> pygame.Surface:
    surf = rgb_surf.convert_alpha()
    px = pygame.surfarray.pixels_alpha(surf)
    px[:] = alpha            # float32 (W, WH) 0..255 -> truncating cast
    del px
    return surf.premul_alpha()


def water_back_surface(tannin: float, turbidity: float, noise_t: np.ndarray,
                       prof: Profile = FRESH) -> pygame.Surface:
    """Water volume over the backdrop. `noise_t` is (W, WH): soft cloud plus dither, already * 255."""
    _, a = water_tint(tannin, turbidity, np.linspace(0.0, 1.0, prof.wh), prof)
    buf = np.multiply(a.astype(np.float32)[None, :], np.float32(255.0))
    buf = buf + noise_t
    np.clip(buf, 0.0, 255.0, out=buf)
    return _finish(water_rgb_surface(tannin, turbidity, prof), buf)


def rock_haze_surface(tannin: float, turbidity: float, mask_t: np.ndarray,
                      prof: Profile = FRESH) -> pygame.Surface:
    """Haze over the rock and wood at the back of the tank. `mask_t` is (W, WH) in 0..1."""
    _, a = water_tint(tannin, turbidity, np.linspace(0.0, 1.0, prof.wh), prof)
    row = ((a * 1.05 + 0.04) * 255.0 * prof.haze_scale).astype(np.float32)[None, :]
    buf = np.multiply(mask_t, row)
    np.clip(buf, 0.0, 255.0, out=buf)
    return _finish(water_rgb_surface(tannin, turbidity, prof), buf)


def lamp_glow(prof: Profile = FRESH) -> np.ndarray:
    """Lamp light scattered in the upper water, centre-right."""
    yy, xx = np.mgrid[0:prof.wh, 0:W].astype(np.float32)
    return np.exp(-(((xx - 820) / 520.0) ** 2 + (yy / 170.0) ** 2)).astype(np.float32)


class WaterBack:
    """Semi-transparent water volume over the backdrop."""

    z = Z.WATER_BACK

    BAND_H = 36
    MARGIN = 26  # px of water kept under the ragged painted edge of the rock

    def __init__(self, terrain, prof: Profile = FRESH) -> None:
        self.prof = prof
        TOP, WH = prof.top, prof.wh
        self.top = TOP
        rng = np.random.default_rng(11)
        # Soft vertical variation (light columns in the volume) plus dithering.
        cloud = (value_noise(rng, WH, W, 260, 150) - 0.5) * 0.05
        dither = rng.uniform(-0.6, 0.6, (WH, W))
        self.noise_t = np.ascontiguousarray((cloud * 255.0 + dither).T, dtype=np.float32)  # (W, WH)
        self.values = WaterValues()
        self.surf: pygame.Surface | None = None
        land = pygame.Surface((W, H))
        pygame.draw.polygon(land, (255, 255, 255), terrain.land_polygon)
        open_water = pygame.surfarray.array_red(land).T[TOP:] == 0
        first = np.where(open_water.any(axis=1), open_water.argmax(axis=1), W)
        bottom = int(max(terrain.substrate_y(x) for x in range(0, W, 4))) + 8 - TOP
        self.areas = []
        for y in range(0, bottom, self.BAND_H):
            h = min(self.BAND_H, bottom - y)
            x = max(0, int(first[y:y + h].min()) - self.MARGIN)
            self.areas.append(pygame.Rect(x, y, W - x, h))

    def draw(self, screen, world) -> None:
        if self.values.changed(world) or self.surf is None:
            self.surf = water_back_surface(world.water.tannin, world.water.turbidity, self.noise_t, self.prof)
        screen.blits([(self.surf, (r.x, self.top + r.y), r, pygame.BLEND_PREMULTIPLIED) for r in self.areas], False)


# ---------------------------------------------------------------- caustics
TILE_W, TILE_H = 320, 160
N_FRAMES = 32
STRIP = 12
# Two nets of different scale and speed, so no period is ever visible:
# (tile scale, loop seconds, horizontal drift px/s, weight, phase offset in frames)
CAUSTIC_GAIN = 1.0
NET_LAYERS = ((1.0, 4.9, 5.0, 0.85, 0), (1.73, 7.3, -3.1, 0.7, 13))


def caustic_frames(seed: int, tint: tuple = (190.0, 232, 196), soft: bool = False) -> list[pygame.Surface]:
    """Tileable, looping caustic net: ridges between drifting Voronoi cells, domain warped."""
    rng = np.random.default_rng(seed)
    nx, ny = 6, 5
    cw, ch = TILE_W / nx, TILE_H / ny
    base = np.array([[(i + rng.uniform(0.05, 0.95)) * cw, (j + rng.uniform(0.05, 0.95)) * ch]
                     for j in range(ny) for i in range(nx)], np.float32)
    phase = rng.uniform(0, 6.283, len(base))
    spin = rng.choice([-1.0, 1.0], len(base))
    yy, xx = np.mgrid[0:TILE_H, 0:TILE_W].astype(np.float32)
    tau = 2.0 * math.pi
    frames = []
    for f in range(N_FRAMES):
        a = tau * f / N_FRAMES
        wx = xx + 10.0 * np.sin(tau * (2 * yy / TILE_H + xx / TILE_W) + a)
        wy = yy + 6.0 * np.sin(tau * (3 * xx / TILE_W - yy / TILE_H) - a)
        pts = base + np.stack([np.cos(a * spin + phase) * cw * 0.22,
                               np.sin(a * spin + phase * 1.3) * ch * 0.22], axis=1)
        f1 = np.full(xx.shape, 1e9, np.float32)
        f2 = f1.copy()
        for px, py in pts:
            dx = (wx - px + TILE_W / 2) % TILE_W - TILE_W / 2
            dy = ((wy - py + TILE_H / 2) % TILE_H - TILE_H / 2) * 1.55  # floor foreshortening
            d = np.sqrt(dx * dx + dy * dy, dtype=np.float32)
            closer = d < f1
            f2 = np.where(closer, f1, np.minimum(f2, d))
            f1 = np.where(closer, d, f1)
        edge = f2 - f1
        line = np.exp(-edge / 3.4) * 0.8 + np.exp(-edge / 14.0) * 0.2
        # Uneven brightness along the net, so it never reads as a honeycomb.
        line *= 0.62 + 0.75 * (0.5 + 0.5 * np.sin(tau * (xx / TILE_W + 2 * yy / TILE_H) + a)
                               * np.cos(tau * (2 * xx / TILE_W - yy / TILE_H) - a))
        img = surface_rgb(line[:, :, None] * np.array(tint))
        frames.append(pygame.transform.box_blur(img, 1) if soft else img)
    return frames


class RockHaze:
    """Water between the glass and the land mass / driftwood, which stand at the back of the tank."""

    @staticmethod
    def make(terrain, prof: Profile = FRESH) -> dict[str, pygame.Surface]:
        """Soft silhouette (0..255 grey) of the land mass and driftwood below the water line."""
        TOP = prof.top
        mask = pygame.Surface((W, H))
        white = (255, 255, 255)
        pygame.draw.polygon(mask, white, terrain.land_polygon)
        for mound in terrain.reef_mounds:
            pygame.draw.polygon(mask, white, mound)
        for a, b, r in terrain.driftwood:
            pygame.draw.line(mask, white, a, b, r * 2)
            pygame.draw.circle(mask, white, a, r)
            pygame.draw.circle(mask, white, b, r)
        m = pygame.surfarray.array_red(pygame.transform.box_blur(mask, 2)).T.astype(np.float32) / 255.0
        # The sand and the stones on it are in the foreground: no haze there.
        sub = np.array([terrain.substrate_y(x) for x in range(W)], np.float32)
        m *= 1.0 - smoothstep(np.arange(H, dtype=np.float32)[:, None] - sub[None, :], -14.0, 2.0)
        m = m[TOP:]
        return {"hazemask": surface_rgb(np.repeat(m[:, :, None] * 255.0, 3, axis=2))}

    def __init__(self, assets: dict[str, pygame.Surface], prof: Profile = FRESH) -> None:
        self.prof = prof
        self.top = prof.top
        m = pygame.surfarray.array_red(assets["hazemask"]).T.astype(np.float32) / 255.0
        # Blit only the runs that contain rock or wood, band by band.
        self.areas = []
        step, thr = (8, 0.03) if prof.marine else (16, 0.01)   # finer bands: less wasted area
        for y in range(0, m.shape[0], step):
            cols = np.flatnonzero((m[y:y + step] > thr).any(axis=0))
            if not len(cols):
                continue
            for run in np.split(cols, np.flatnonzero(np.diff(cols) > 16) + 1):
                self.areas.append(pygame.Rect(int(run[0]), y, int(run[-1] - run[0]) + 1,
                                              min(step, m.shape[0] - y)))
        self.base_t = np.ascontiguousarray(m.T, dtype=np.float32)   # (W, WH)
        self.mask_t = self.base_t
        self.values = WaterValues()
        self.surf: pygame.Surface | None = None
        self.stale = False   # rebuilt one frame after WaterBack, so the two rebuilds do not share a frame

    def set_layout(self, terrain) -> None:
        """Stones and the diver stand in front of the water haze, wherever they were moved."""
        items = pygame.Surface((W, H))
        for rock in terrain.rocks:
            pygame.draw.polygon(items, (255, 255, 255), rock)
        if terrain.has_diver:
            _draw_capsule(items, *terrain.diver)
        self.mask_t = np.where(pygame.surfarray.array_red(items)[:, self.top:] > 0, 0.0, self.base_t).astype(np.float32)
        self.surf = None

    def draw(self, screen, world) -> None:
        if self.values.changed(world) or self.surf is None:
            self.stale = self.surf is not None
            if not self.stale:
                self.surf = rock_haze_surface(world.water.tannin, world.water.turbidity, self.mask_t, self.prof)
        elif self.stale:
            self.stale = False
            self.surf = rock_haze_surface(world.water.tannin, world.water.turbidity, self.mask_t, self.prof)
        screen.blits([(self.surf, (r.x, self.top + r.y), r, pygame.BLEND_PREMULTIPLIED) for r in self.areas], False)


def _draw_capsule(surf: pygame.Surface, a, b, radius: int) -> None:
    pygame.draw.line(surf, (255, 255, 255), a, b, radius * 2)
    for end in (a, b):
        pygame.draw.circle(surf, (255, 255, 255), end, radius)


@lru_cache(maxsize=2)
def _net_noise(seed: int) -> tuple[np.ndarray, np.ndarray]:
    """(patchiness, broad areas where the net dies out): fixed per seed, reused on layout changes."""
    rng = np.random.default_rng(seed + 6)
    patch = 0.55 + 0.9 * value_noise(rng, H, W, 90, 120)
    return patch, 0.6 + 0.9 * smoothstep(value_noise(rng, H, W, 55, 170), 0.1, 0.7)


class Caustics:
    """Moving light net on submerged terrain (land, wood, rocks, substrate).

    The same layer first hazes the rock and wood that stand behind the water."""

    z = Z.CAUSTICS
    BLOCK = (80, 36)

    @staticmethod
    def make(world) -> dict[str, pygame.Surface]:
        """The light net of the original layout, cached on disk (never the current layout)."""
        prof = profile_for(world)
        return {"cweight": Caustics.weight_surface(Terrain(Layout(tank_id=world.tank_id)), world.seed, prof)}

    @staticmethod
    def weight_surface(terrain, seed: int, prof: Profile = FRESH) -> pygame.Surface:
        """Where and how strongly the light net falls (0..255 grey) on this terrain."""
        TOP = prof.top
        raw = pygame.surfarray.array_red(terrain.solid_surface).T > 0
        solid = raw.copy()
        solid[:TOP + 2] = False
        # Distance below the closest upper face: light hits tops, much less the cut faces.
        since = np.zeros((H, W), np.float32)
        run = np.zeros(W, np.float32)
        for y in range(H):
            run = np.where(raw[y], run + 1.0, 0.0)
            since[y] = run
        depth = np.clip((np.arange(H) - TOP) / (H - TOP), 0.0, 1.0)[:, None]
        patch, broad = _net_noise(seed)
        face = 0.24 * np.clip(1.0 - depth / 0.38, 0.0, 1.0)
        weight = (face + 0.9 * np.exp(-since / 34.0)) * (1.0 - 0.4 * depth) * patch
        sub = np.array([terrain.substrate_y(x) for x in range(W)], np.float32)
        on_sand = np.arange(H)[:, None] >= sub[None, :] - 2
        sand = 1.1 * patch * np.clip(1.1 - (np.arange(H)[:, None] - sub[None, :]) / 75.0, 0.0, 1.0)
        if prof.marine:
            # Faint shimmer on rock, fading with depth, and kept inside the painted outline (no bright rims).
            core = pygame.transform.box_blur(surface_rgb(np.repeat(np.where(solid, 255.0, 0.0)[:, :, None], 3, axis=2)), 4)
            core = smoothstep(pygame.surfarray.array_red(core).T.astype(np.float32) / 255.0, 0.85, 1.0)
            weight = weight * prof.rock_gain * (1.0 - 0.6 * depth) * core
        weight = np.where(on_sand, np.maximum(weight, sand) * 0.75 * prof.sand_gain, weight)
        yy, xx = np.arange(H, dtype=np.float32)[:, None], np.arange(W, dtype=np.float32)[None, :]
        lamp = np.exp(-(((xx - 760.0) / 640.0) ** 2 + ((yy - TOP) / 760.0) ** 2))
        weight *= (0.65 + 0.55 * lamp) * (1.0 - 0.25 * depth)
        # Broad low-frequency patches where the net dies out.
        weight *= broad
        # The diver's capsule is wider than its silhouette: no light net there.
        if terrain.has_diver:
            diver = pygame.Surface((W, H))
            _draw_capsule(diver, *terrain.diver)
            solid &= ~((pygame.surfarray.array_red(diver).T > 0) & (np.arange(H)[:, None] < sub[None, :] - 2))
        weight = np.clip(weight * 1.05 - 0.05, 0.0, 1.0) * solid  # faint tail cut: smaller blits
        # Deep, steep flanks of the land mass turn away from the lamp: dim there, or the net reads as mist.
        land = pygame.Surface((W, H))
        pygame.draw.polygon(land, (255, 255, 255), terrain.land_polygon)
        land = pygame.surfarray.array_red(land).T > 0
        steep = smoothstep(np.abs(np.gradient(np.argmax(land, axis=0).astype(np.float32))), 0.8, 1.6)
        deep = smoothstep(np.arange(H, dtype=np.float32), TOP + 150.0, TOP + 250.0)[:, None]
        flank = land & ~on_sand
        for rock in terrain.rocks:   # a stone moved onto the flank keeps its light
            stone = pygame.Surface((W, H))
            pygame.draw.polygon(stone, (255, 255, 255), rock)
            flank &= pygame.surfarray.array_red(stone).T == 0
        weight *= 1.0 - 0.55 * deep * steep[None, :] * flank
        soft = surface_rgb(np.repeat(weight[:, :, None] * 255.0, 3, axis=2))
        return pygame.transform.box_blur(soft, 1)

    def __init__(self, state: RenderState, world, assets: dict[str, pygame.Surface],
                 prof: Profile = FRESH) -> None:
        self.state = state
        self.prof = prof
        self.haze = RockHaze(assets, prof)
        self.rate = 8.0
        self.frames = [assets[f"caustic{i:02d}"] for i in range(N_FRAMES)]
        self._set_weight(assets["cweight"])
        rng = np.random.default_rng(world.seed + 7)
        self.work = pygame.Surface((W, H)).convert()
        self.layers = []
        for scale, loop, drift, gain, shift in NET_LAYERS:
            size = (int(TILE_W * scale), int(TILE_H * scale))
            frames = []
            for f in self.frames:
                big = pygame.transform.smoothscale(f, size) if scale != 1.0 else f.copy()
                big.fill((int(255 * gain),) * 3, special_flags=pygame.BLEND_MULT)
                frames.append(big.convert())
            self.layers.append((frames, pygame.Surface(size).convert(), loop, drift, shift))
        del self.frames
        # Low-frequency horizontal distortion, one smooth random offset per strip.
        self.warp = (value_noise(rng, H // STRIP + 1, len(NET_LAYERS), 12, 1) - 0.5) * 18.0
        self.tick = -1
        if any(p.dx or p.flip for p in world.layout.items.values() if p.solid):
            self._on_layout(world)
        world.events.on(E.LAYOUT_CHANGED, lambda item_id: self._layout_changed(world, item_id))

    def _layout_changed(self, world, item_id: str) -> None:
        if item_id == "*" or world.layout.get(item_id).solid:   # plants and the wreck cast no net
            self._on_layout(world)

    def _on_layout(self, world) -> None:
        """Stones or the diver moved: the light net follows them."""
        self._set_weight(self.weight_surface(world.terrain, world.seed, self.prof))
        self.haze.set_layout(world.terrain)
        self.tick = -1

    def _set_weight(self, surf: pygame.Surface) -> None:
        self.weight = surf
        weight = pygame.surfarray.array_red(surf).T / 255.0
        # Only the blocks that receive light are composed and blitted.
        bw, bh = self.BLOCK
        thr = 0.04 if self.prof.marine else 0.01   # the faintest tails are invisible and cost blit area
        self.rects: list[pygame.Rect] = []
        for y in range(0, H, bh):
            run_rect = None
            for x in range(0, W, bw):
                if (weight[y:y + bh, x:x + bw] > thr).any():
                    r = pygame.Rect(x, y, bw, min(bh, H - y))
                    run_rect = r if run_rect is None else run_rect.union(r)
                elif run_rect is not None:
                    self.rects.append(run_rect)
                    run_rect = None
            if run_rect is not None:
                self.rects.append(run_rect)

    def _compose(self, world) -> None:
        t = self.state.t
        level = world.light * max(0.15, 1.0 - 0.85 * world.water.turbidity) * CAUSTIC_GAIN
        level += 0.02 * (1.0 - world.light)  # faint moonlight net
        work = self.work
        for n, (frames, tile, loop, drift, shift) in enumerate(self.layers):
            f = t / loop * N_FRAMES + shift
            i = int(f)
            tile.blit(frames[i % N_FRAMES], (0, 0))
            nxt = frames[(i + 1) % N_FRAMES]
            nxt.set_alpha(int((f % 1.0) * 255))
            tile.blit(nxt, (0, 0))
            nxt.set_alpha(None)
            tile.fill((int(255 * level),) * 3, special_flags=pygame.BLEND_MULT)
            tw, th = tile.get_size()
            flag = 0 if n == 0 else ADD
            warp = self.warp[:, n]
            for rect in self.rects:
                blits = []
                for y in range(rect.y, rect.bottom, STRIP):
                    k = y // STRIP
                    dx = drift * t + warp[k] + 4.0 * math.sin(k * 0.23 + t * 0.35 + n * 2.0)
                    ay = y % th
                    area = (0, ay, tw, min(STRIP, th - ay, rect.bottom - y))
                    for x in range(rect.x - int(rect.x - dx) % tw, rect.right, tw):
                        blits.append((tile, (x, y), area, flag))
                    if area[3] < min(STRIP, rect.bottom - y):  # wrap the tile vertically
                        area2 = (0, 0, tw, min(STRIP, rect.bottom - y) - area[3])
                        for x in range(rect.x - int(rect.x - dx) % tw, rect.right, tw):
                            blits.append((tile, (x, y + area[3]), area2, flag))
                work.set_clip(rect)
                work.blits(blits, False)
        for rect in self.rects:
            work.set_clip(rect)
            work.blit(self.weight, rect.topleft, rect, pygame.BLEND_MULT)
        work.set_clip(None)

    def draw(self, screen, world) -> None:
        self.haze.draw(screen, world)
        tick = int(self.state.t * self.rate)
        if tick != self.tick:
            self.tick = tick
            self._compose(world)
        screen.blits([(self.work, r.topleft, r, ADD) for r in self.rects], False)


# ---------------------------------------------------------------- surface
BAND = 30
STEP = 6


class Surface:
    """Water line seen from the side: meniscus, ripples, total internal reflection."""

    z = Z.SURFACE

    def __init__(self, state: RenderState, prof: Profile = FRESH, world=None) -> None:
        self.state = state
        self.prof = prof
        self.top = TOP = prof.top
        self.rate = 20.0 if prof.marine else 30.0   # line and waves are redrawn this often
        terr = world.terrain if world is not None else None
        self.fall = terr is None or terr.has_waterfall
        self.diver = terr is None or terr.has_diver
        self.x = np.arange(0, W + STEP, STEP, dtype=np.float32)
        self.line = pygame.Surface((W, 24)).convert()
        # Soft light just under the surface.
        y = np.arange(BAND + 8, dtype=np.float32)
        g = np.exp(-y / 9.0)[:, None, None] * np.array(prof.surf_glow)
        noise = 0.7 + 0.6 * value_noise(np.random.default_rng(23), len(y), W, 6, 90)[:, :, None]
        self.glow = surface_rgb(g * noise)
        self.film = self._film_surface()
        glint = 0.62 + 0.75 * value_noise(np.random.default_rng(29), 1, W, 1, 46)[0]
        glint = np.concatenate([glint, glint])
        self.glint = surface_rgb(np.tile(glint[None, :, None] * np.array(prof.glint), (24, 1, 1)))
        self.tone = pygame.Surface((W, 24)).convert()
        self.rim = pygame.Surface((W, 24)).convert()
        self.tick = -1
        self.h = np.zeros(len(self.x), np.float32)
        self.ys = TOP + self.h

    def _film_surface(self) -> pygame.Surface:
        rng = np.random.default_rng(31)
        h = 7
        n = value_noise(rng, h, W, 3, 40)
        fine = value_noise(rng, h, W, 1.5, 6)
        alpha = smoothstep(n * 0.75 + fine * 0.25, 0.38, 0.75) * 255.0
        alpha *= np.array([0.3, 0.8, 1.0, 0.9, 0.7, 0.45, 0.2])[:, None]
        rgb = np.zeros((h, W, 3)) + np.array([150.0, 146, 118])
        rgb += (value_noise(rng, h, W, 7, 120)[:, :, None] - 0.5) * np.array([60.0, -10, 50])
        return surface_rgba(rgb, alpha)

    def heights(self) -> np.ndarray:
        """Surface offset in px (positive = down) at columns self.x."""
        t, x = self.state.t, self.x
        h = (0.55 * np.sin(x * 0.043 + t * 2.1) + 0.40 * np.sin(x * 0.101 - t * 3.3)
             + 0.30 * np.sin(x * 0.019 + t * 1.2))
        sources = [(self.prof.outlet[0] - 30.0, 1.3, 11.0, 0.19, 130.0)]
        if self.fall:
            sources.insert(0, (FALL_HIT_X, 2.3, 17.0, 0.27, 75.0))
        for x0, amp, speed, k, reach in sources:
            d = np.abs(x - x0)
            h += amp * np.exp(-d / reach) * np.sin(d * k - t * speed)
        # Boil where the air column from the diver arrives.
        if self.diver:
            d = np.abs(x - self.state.column_x)
            h += np.exp(-d / 55.0) * (1.5 * np.sin(d * 0.24 - t * 13.0) - 1.1 * np.exp(-(d / 20.0) ** 2))
        if self.state.ripples:
            x0, start, amp = np.array(self.state.ripples, np.float32).T
            age = t - start
            d = np.abs(x[None, :] - x0[:, None])
            front = 75.0 * age[:, None]
            env = (amp * np.exp(-age * 1.1))[:, None] * np.exp(-((d - front * 0.7) / (14.0 + front * 0.4)) ** 2)
            h += (env * np.sin((d - front) * 0.32)).sum(axis=0)
        return h

    def draw(self, screen, world) -> None:
        TOP = self.top
        t = self.state.t
        tick = int(t * self.rate)
        fresh = tick != self.tick
        if fresh:
            self.tick = tick
            self.h = self.heights()
        h = self.h
        light = 0.2 + 0.62 * world.light

        # Refraction: the strip right under the line is shifted sideways by a slow wobble.
        strip = screen.subsurface((0, TOP + 2, W, 12)).copy()
        seg = 64
        screen.blits([(strip, (i * seg + round(1.5 * math.sin(i * 0.9 + t * 1.3)), TOP + 2),
                       (i * seg, 0, seg, 12)) for i in range(W // seg)], False)

        # Total internal reflection: wavy mirrored copy of what is just below.
        src = screen.subsurface((0, TOP + 12, W, BAND))
        mirror = pygame.transform.flip(src, False, True)
        seg = 64
        for part, alpha in enumerate((105, 68, 30)):
            mirror.set_alpha(alpha)
            y0 = part * BAND // 3
            blits = []
            for i in range(W // seg):
                dy = round(1.3 * math.sin(i * 0.9 + t * 1.9 + part * 1.7) + float(h[i * seg // STEP]))
                dx = round(2.0 * math.sin(i * 1.7 - t * 1.4 + part))
                blits.append((mirror, (i * seg + dx, TOP + 3 + y0 + dy), (i * seg, y0, seg, BAND // 3)))
            screen.blits(blits, False)
        screen.blit(self.glow, (0, TOP), special_flags=pygame.BLEND_ADD)

        film = world.water.surface_film
        if film > 0.03:
            self.film.set_alpha(int(min(1.0, film * 1.2) * 170))
            screen.blit(self.film, (int(6 * math.sin(t * 0.11)) - 0, TOP - 2))

        ys = TOP + h
        if fresh:
            self._draw_line(ys, light, film, t)
        # Thin edge of the meniscus above the bright line: it dims what is behind, never black.
        screen.blit(self.rim, (0, TOP - 8), special_flags=pygame.BLEND_MULT)
        screen.blit(self.line, (0, TOP - 8), special_flags=ADD)

    def _draw_line(self, ys: np.ndarray, light: float, film: float, t: float) -> None:
        TOP = self.top
        line = self.line
        line.fill((0, 0, 0))
        local = ys - TOP + 8.0
        xs = self.x.tolist()
        self.rim.fill((255, 255, 255))
        pygame.draw.aalines(self.rim, (138, 156, 152), False, list(zip(xs, (local - 1.6).tolist())))
        # Faint far edge of the surface, then the bright meniscus and its soft underside.
        back = 8.0 + 6.0 - (local - 8.0) * 0.8
        pygame.draw.lines(line, (30, 30, 30), False, list(zip(xs, back.tolist())))
        pygame.draw.lines(line, (84, 84, 84), False, list(zip(xs, (local + 1.4).tolist())))
        pygame.draw.aalines(line, (255, 255, 255), False, list(zip(xs, local.tolist())))
        level = int(255 * light * (1.0 - 0.35 * film))
        self.tone.fill((level, level, level))
        self.tone.blit(self.glint, (-int(t * 14) % W - W, 0), special_flags=pygame.BLEND_MULT)
        line.blit(self.tone, (0, 0), special_flags=pygame.BLEND_MULT)
