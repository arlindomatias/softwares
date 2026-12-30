"""Animation state shared by the render layers: own clock, events, ripples, particles, bubbles."""

from __future__ import annotations

import math

import numpy as np

from aquarium.core import config as C
from aquarium.core import events as E

# Waterfall path (quadratic Bezier from the ledge into the pool).
FALL_HIT_X = 464.0

N_PARTICLES = 380          # 150 always visible, the rest only in murky / stirred water
BASE_PARTICLES = 150
N_BUBBLES = 300

# Bubble kinds (AIR = the column from the diver's helmet, OUTLET = a few under the spray bar)
OUTLET, PEARL, PLUME, CHANGE, AIR = range(5)
POP_SECONDS = 0.28
COLUMN_Y = (180.0, 300.0, 420.0, 560.0)  # heights where the current is sampled for the column


class RenderState:
    """Everything that moves in the render package. Updated once per frame."""

    def __init__(self, world) -> None:
        self.rng = np.random.default_rng(world.seed + 7151)
        self.water_top = float(world.terrain.water_top)
        self.marine = world.tank_id == "saltwater"
        self.has_fall = bool(world.terrain.has_waterfall)
        self.has_air = bool(world.terrain.has_diver)
        self.outlet = (float(C.FILTER_OUTLET[0]), self.water_top + 35.0) if self.marine else C.FILTER_OUTLET
        self.t = 0.0
        self.mist_boost = 0.0      # 0..1, set by MIST, fades over ~20 s
        self.mist_at = (640.0, 120.0)   # where the last MIST happened
        self._owed = 0.0
        self._turn = 0
        self.change = 0.0          # seconds of WATER_CHANGE turbulence left
        self.stir = 0.0            # 0..1, temporary extra particles
        self.ripples: list[tuple[float, float, float]] = []  # (x, start time, amplitude px)
        self.pops: list[tuple[float, float, float]] = []     # (x, start time, bubble radius)
        self.column_x = float(world.terrain.air_outlet[0])  # where the air column reaches the surface
        self.air = world.terrain.air_outlet     # top of the diver's helmet
        self._bend = None
        self.frame = 0
        self._glug_in = 1.0                     # seconds until the next glug
        self._glug_left = 0                     # bubbles still to leave the helmet in this glug

        rng = self.rng
        # Suspended micro-particles.
        n = N_PARTICLES
        self.p_pos = np.empty((n, 2), np.float32)
        self.p_pos[:, 0] = rng.uniform(0, C.WIDTH, n)
        self.p_pos[:, 1] = rng.uniform(self.water_top + 6, C.HEIGHT - 60, n)
        for i in range(n):  # keep them out of the land mass at start
            while world.terrain.solid(*self.p_pos[i]):
                self.p_pos[i] = (rng.uniform(0, C.WIDTH), rng.uniform(self.water_top + 6, C.HEIGHT - 60))
        self.p_vel = np.zeros((n, 2), np.float32)
        self.p_extra = np.zeros((n, 2), np.float32)  # stirred velocity, decays
        self.p_seed = rng.uniform(0, 6.283, n).astype(np.float32)
        self.p_sprite = rng.integers(0, 6, n)
        self._p_cursor = 0
        for i in range(n):
            self.p_vel[i] = world.current(*self.p_pos[i])

        # Bubble pool.
        m = N_BUBBLES
        self.b_pos = np.zeros((m, 2), np.float32)
        self.b_vel = np.zeros((m, 2), np.float32)
        self.b_r = np.zeros(m, np.float32)
        self.b_phase = rng.uniform(0, 6.283, m).astype(np.float32)
        self.b_kind = np.zeros(m, np.int8)
        self.b_alive = np.zeros(m, bool)
        self._acc = [0.0] * 6

        self.pearl_spots = self._pearl_spots(world)

        ev = world.events
        ev.on(E.LAYOUT_CHANGED, lambda item_id: self._on_layout(world))
        ev.on(E.FEED, self._on_feed)
        ev.on(E.SURFACE_GULP, self._on_gulp)
        ev.on(E.SPLASH, self._on_splash)
        ev.on(E.SIPHON, self._on_siphon)
        ev.on(E.WATER_CHANGE, self._on_water_change)
        ev.on(E.MIST, self._on_mist)

    # ------------------------------------------------------------------ events
    def _ripple(self, x: float, amp: float) -> None:
        self.ripples.append((float(x), self.t, amp))
        del self.ripples[:-20]

    def _on_feed(self, pos, amount=12) -> None:
        for dx in self.rng.uniform(-22, 22, 3):
            self._ripple(pos[0] + dx, 1.4)

    def _on_gulp(self, pos) -> None:
        self._ripple(pos[0], 1.8)

    def _on_splash(self, pos, size=1.0) -> None:
        self._ripple(pos[0], min(4.0, 1.5 + float(size)))

    def _on_siphon(self, pos, radius) -> None:
        self.stir = min(1.0, self.stir + 0.12)
        d = self.p_pos - np.array([pos[0], pos[1]], np.float32)
        near = (d * d).sum(axis=1) < (radius * 2.2) ** 2
        k = int(near.sum())
        if k:
            self.p_extra[near] = self.rng.uniform(-38, 38, (k, 2)).astype(np.float32)
        # A puff of stirred detritus: move some idle particles to the spot.
        idx = self.rng.integers(BASE_PARTICLES, N_PARTICLES, 24)
        self.p_pos[idx] = np.array([pos[0], pos[1]], np.float32) + self.rng.normal(0, radius * 0.45, (24, 2))
        self.p_extra[idx] = self.rng.normal(0, 24, (24, 2)) - np.array([0, 12])

    def _on_water_change(self, fraction) -> None:
        self.change = 3.0 + 5.0 * float(fraction)
        self.stir = 1.0
        for x in self.rng.uniform(700, 1250, 6):
            self._ripple(x, 2.5)

    def _on_mist(self, pos) -> None:
        self.mist_at = (float(pos[0]), float(pos[1]))
        self.mist_boost = min(1.0, self.mist_boost + 0.6)

    # ------------------------------------------------------------------ update
    def update(self, world, dt: float) -> None:
        dt = min(dt, 0.05)  # game speed x10 must not make the water flicker
        if dt <= 0.0:
            return
        self.t += dt
        self.mist_boost = max(0.0, self.mist_boost - dt / 20.0)
        self.change = max(0.0, self.change - dt)
        self.stir = max(0.0, self.stir - dt / 9.0)
        self.ripples = [r for r in self.ripples if self.t - r[1] < 4.0]
        self.pops = [p for p in self.pops if self.t - p[1] < POP_SECONDS]
        if self.marine:
            # Drifting particles and bubbles move a pixel or so per frame: step them every other frame.
            self._owed += dt
            self._turn ^= 1
            if self._turn:
                return
            dt, self._owed = self._owed, 0.0
        self._update_particles(world, dt)
        self._update_bubbles(world, dt)

    def _update_particles(self, world, dt: float) -> None:
        if self.marine:
            self._update_particles_marine(world, dt)
            return
        # Refresh the current for a slice of the particles each frame.
        a = self._p_cursor
        b = min(a + 8, N_PARTICLES)
        for i in range(a, b):
            x, y = self.p_pos[i]
            self.p_vel[i] = world.current(x, y)
        self._p_cursor = 0 if b >= N_PARTICLES else b

        wob = np.empty_like(self.p_pos)
        wob[:, 0] = np.sin(self.t * 0.7 + self.p_seed) * 3.0
        wob[:, 1] = np.cos(self.t * 0.53 + self.p_seed * 1.7) * 2.5 + 0.8
        depth = np.where(self.p_sprite < 3, 0.55, 0.85)[:, None]
        self.p_pos += (self.p_vel * depth + wob + self.p_extra) * dt
        self.p_extra *= np.float32(np.exp(-dt / 0.9))

        x, y = self.p_pos[:, 0], self.p_pos[:, 1]
        x[x < -5] += C.WIDTH + 8
        x[x > C.WIDTH + 5] -= C.WIDTH + 8
        low = y > C.HEIGHT - 55
        y[low] = self.water_top + 10
        y[y < self.water_top + 4] = self.water_top + 4

    def _update_particles_marine(self, world, dt: float) -> None:
        """Same motion, but only for the particles that can be drawn (the rest wait unseen)."""
        extra = max(self.stir, min(1.0, world.water.turbidity * 1.6))
        n = min(N_PARTICLES, int(BASE_PARTICLES + (N_PARTICLES - BASE_PARTICLES) * extra) + 8)
        a = self._p_cursor
        b = min(a + 8, n)
        for i in range(a, b):
            x, y = self.p_pos[i]
            self.p_vel[i] = world.current(x, y)
        self._p_cursor = 0 if b >= n else b
        pos, vel, ext = self.p_pos[:n], self.p_vel[:n], self.p_extra[:n]
        wob = np.empty_like(pos)
        wob[:, 0] = np.sin(self.t * 0.7 + self.p_seed[:n]) * 3.0
        wob[:, 1] = np.cos(self.t * 0.53 + self.p_seed[:n] * 1.7) * 2.5 + 0.8
        depth = np.where(self.p_sprite[:n] < 3, 0.55, 0.85)[:, None]
        pos += (vel * depth + wob + ext) * dt
        ext *= np.float32(np.exp(-dt / 0.9))
        x, y = pos[:, 0], pos[:, 1]
        x[x < -5] += C.WIDTH + 8
        x[x > C.WIDTH + 5] -= C.WIDTH + 8
        y[y > C.HEIGHT - 55] = self.water_top + 10
        y[y < self.water_top + 4] = self.water_top + 4

    def _spawn(self, kind: int, x: float, y: float, vx: float, vy: float, r: float) -> None:
        free = np.flatnonzero(~self.b_alive)
        if not len(free):
            return
        i = free[0]
        self.b_alive[i] = True
        self.b_kind[i] = kind
        self.b_pos[i] = (x, y)
        self.b_vel[i] = (vx, vy)
        self.b_r[i] = r

    def _emit(self, slot: int, rate: float, dt: float) -> int:
        self._acc[slot] += rate * dt
        n = int(self._acc[slot])
        self._acc[slot] -= n
        return n

    def _air_bubble(self, r: float, spread: float) -> None:
        rng = self.rng
        x, y = self.air
        self._spawn(AIR, x + rng.normal(0, spread), y - rng.uniform(0, 4),
                    rng.normal(0, 8), -rng.uniform(30, 70), r)

    def _emit_air(self, dt: float) -> None:
        """Steady stream in short bursts, plus a bigger glug every 2-4 s."""
        rng = self.rng
        puff = max(0.0, math.sin(self.t * 5.3) + 0.5 * math.sin(self.t * 2.1))
        for _ in range(self._emit(AIR, 11.0 + 17.0 * puff, dt)):
            self._air_bubble(min(1.0 + rng.gamma(1.4, 0.65), 3.6), 1.6)
        self._glug_in -= dt
        if self._glug_in <= 0.0:
            self._glug_in = rng.uniform(2.0, 4.0)
            self._glug_left = int(rng.integers(10, 16))
        for _ in range(min(self._glug_left, self._emit(5, 55.0, dt))):
            self._glug_left -= 1
            big = self._glug_left % 5 == 0
            self._air_bubble(rng.uniform(3.6, 4.4) if big else rng.uniform(1.4, 3.0), 3.0)

    def _on_layout(self, world) -> None:
        """The diver or a plant moved: its bubbles start at the new place."""
        self.pearl_spots = self._pearl_spots(world)
        if self.has_air and self.air != world.terrain.air_outlet:
            self.air = world.terrain.air_outlet
            self.column_x = float(self.air[0])
            self._bend = None

    def _pearl_spots(self, world) -> list[tuple[float, float]]:
        terr = world.terrain
        spots = []
        if self.marine:
            return self._marine_pearl_spots(world)
        for gid, off in (("val_a", -38), ("crypt_b", -24), ("rotala_a", -30), ("rotala_a", 6), ("crypt_c", 20)):
            p = world.layout.get(gid)
            x = min(max(p.x + (-off if p.flip else off), 8.0), C.WIDTH - 8.0)
            spots.append((x, terr.substrate_y(x) - self.rng.uniform(12, 70)))
        spots += [(563.0, 224.0), (712.0, 372.0)]  # moss on the driftwood
        return spots

    def _marine_pearl_spots(self, world) -> list[tuple[float, float]]:
        """Oxygen pearls on macroalgae fronds and a few on the corals."""
        terr = world.terrain
        spots = []
        for pid, p in world.layout.items.items():
            if p.kind != "plant":
                continue
            offs = (-16, 0, 14) if pid.startswith("macroalgae") else (-10, 8)
            for off in offs:
                x = min(max(p.x + (-off if p.flip else off), 8.0), C.WIDTH - 8.0)
                spots.append((x, terr.substrate_y(x) - self.rng.uniform(40, 140)))
        return spots or [(640.0, self.water_top + 200.0)]

    def _update_bubbles(self, world, dt: float) -> None:
        rng = self.rng
        if self.has_air:
            self._emit_air(dt)
        ox = self.outlet[0]
        for _ in range(self._emit(OUTLET, 3.0, dt)):  # spray bar: only surface agitation
            self._spawn(OUTLET, ox - rng.uniform(5, 110), self.water_top + rng.uniform(8, 34),
                        rng.uniform(-50, -20), rng.uniform(-4, 14), rng.uniform(0.9, 1.4))
        if world.light > 0.7:
            for _ in range(self._emit(PEARL, 3.0 * world.light, dt)):
                sx, sy = self.pearl_spots[rng.integers(len(self.pearl_spots))]
                self._spawn(PEARL, sx + rng.uniform(-3, 3), sy, 0.0, -rng.uniform(12, 24),
                            rng.uniform(0.9, 1.7))
        for _ in range(self._emit(PLUME, 30.0, dt) if self.has_fall else 0):
            self._spawn(PLUME, FALL_HIT_X + rng.normal(0, 4), self.water_top + 3,
                        rng.normal(6, 9), rng.uniform(45, 105), rng.uniform(0.8, 2.3))
        if self.change > 0.0:
            for _ in range(self._emit(CHANGE, 45.0, dt)):
                self._spawn(CHANGE, rng.uniform(1080, 1240), self.water_top + rng.uniform(20, 180),
                            rng.uniform(-70, 10), rng.uniform(-20, 60), rng.uniform(1.0, 4.0))

        al = self.b_alive
        if not al.any():
            return
        kind = self.b_kind
        air = kind == AIR
        vx, vy = self.b_vel[:, 0], self.b_vel[:, 1]
        # Horizontal drag and buoyancy towards a size-dependent terminal speed.
        keep = np.float32(np.exp(-dt * 0.9))
        vx *= np.where(air, 1.0, keep).astype(np.float32)
        # The air column bends with the water current; each bubble also keeps a little spread.
        if self.has_air and (self._bend is None or self.frame % 6 == 0):
            self._bend = [world.current(self.air[0], max(y, self.water_top + 30)).x for y in COLUMN_Y]
        self.frame += 1
        if self.has_air:
            bend = np.interp(self.b_pos[:, 1], COLUMN_Y, self._bend)
            spread = np.sin(self.b_phase * 5.0) * 7.0
            vx[air] += ((0.45 * bend + spread - vx) * min(1.0, dt * 1.4))[air].astype(np.float32)
        terminal = -np.where(air, 72.0 + 20.0 * self.b_r, 14.0 + 13.0 * self.b_r)
        accel = np.select([air, kind == PLUME], [190.0, 140.0], 70.0).astype(np.float32)
        vy[:] = np.maximum(vy - accel * dt, terminal)
        drift = np.where(kind == OUTLET, -9.0, 0.0).astype(np.float32)
        # Big air bubbles zig-zag wider.
        wobble = np.where(air, 5.0 + 4.0 * self.b_r, 6.0)
        self.b_pos[:, 0] += (vx + drift + np.sin(self.t * 7.0 + self.b_phase) * wobble) * dt
        self.b_pos[:, 1] += vy * dt
        self.b_r += np.where(al, 0.10 * dt, 0.0).astype(np.float32)

        top = al & (self.b_pos[:, 1] <= self.water_top + 2)
        for i in np.flatnonzero(top):
            x, r = float(self.b_pos[i, 0]), float(self.b_r[i])
            if kind[i] == AIR:
                self.column_x += (x - self.column_x) * 0.06
                self.pops.append((x, self.t, r))
                if r > 3.4:
                    self._ripple(x, 1.1)
            elif r > 1.9 and rng.random() < 0.5:
                self._ripple(x, 0.5)
        al[top] = False
        al[(self.b_pos[:, 0] < 0) | (self.b_pos[:, 0] > C.WIDTH)] = False
        al[(kind == PLUME) & (vy < -18.0) & (self.b_r < 1.5)] = False  # fine foam dissolves
