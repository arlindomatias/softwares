"""The behaviour system: steering, schooling, feeding, fear and rest.

This is the only package that writes the movement fields of `core.world.Fish`.
It reaches other modules only through `World` fields and `core.events`.
No drawing happens here.
"""

from __future__ import annotations

import math
import random

import pygame

from ..core import config as C
from ..core import events as E
from ..core.terrain import Terrain
from ..core.world import Fish, Food, World
from . import motion, senses, tuning
from .tuning import TUNING

V = pygame.Vector2

FULL = 0.05                 # hunger below this: food is ignored
HUNGER_PER_SECOND = C.SIM_MINUTES_PER_SECOND / (24.0 * 60.0)
BITE_PX = 6.0               # mouth-to-flake bite distance
TAP_RADIUS = 350.0
TAP_WINDOW = 6.0            # s, taps counted for hiding
SIPHON_LIFE = 0.35          # s an emitted SIPHON keeps pushing animals


class BehaviorSystem:
    """Updates every animal once per frame."""

    def __init__(self, world: World) -> None:
        self._world = world
        self.rng = random.Random(world.seed * 7919 + 17)
        self._siphon_pos = V()
        self._siphon_radius = 0.0
        self._siphon_until = -1.0
        self._cling = senses.cling_spots(world.terrain)
        self._paths: dict[str, senses.SchoolPath] = {}
        seen: set[str] = set()
        for f in world.fish:
            sp = f.species
            if sp.id in seen:
                continue
            seen.add(sp.id)
            if sp.schooling > 0.05 and not sp.bottom_dweller:
                self._paths[sp.id] = senses.SchoolPath(world, sp, self.rng)
        world.events.on(E.FEED, self._on_feed)
        world.events.on(E.TAP_GLASS, self._on_tap)
        world.events.on(E.SIPHON, self._on_siphon)

    # ----------------------------------------------------------------- events
    def _on_feed(self, pos: pygame.Vector2, amount: int) -> None:
        """A feed at the surface: each hungry animal starts noticing now."""
        now = self._now
        for f in self._world.fish:
            if f.hunger <= FULL:
                continue
            delay = senses.notice_delay(f, pos, self.rng)
            stamp = f.memory.get("feed_notice_at")
            if stamp is None or stamp > now + delay:
                f.memory["feed_notice_at"] = now + delay

    def _on_tap(self, pos: pygame.Vector2, strength: float) -> None:
        world = self._world
        now = self._now
        radius = TAP_RADIUS * max(0.4, min(1.0, strength))
        for f in world.fish:
            if f.pos.distance_to(pos) > radius:
                continue
            m = f.memory
            taps = [t for t in m.get("taps", []) if now - t < TAP_WINDOW]
            taps.append(now)
            m["taps"] = taps
            m["threat"] = V(pos)
            m["flee_until"] = max(m.get("flee_until", -1.0), now + self.rng.uniform(0.4, 1.2))
            if len(taps) >= 2:
                m["hide_until"] = now + self.rng.uniform(8.0, 16.0)
                m["hide_spot"] = None
            if f.species.kind == "shrimp":
                flick = f.pos - pos
                if flick.length_squared() < 1e-6:
                    flick = V(-f.facing, 0.0)
                m["flick_dir"] = flick.normalized()
                m["flick_until"] = now + 0.15
            world.events.emit(E.STARTLED, pos=V(f.pos), fish_id=f.id)

    def _on_siphon(self, pos: pygame.Vector2, radius: float) -> None:
        self._siphon_pos = V(pos)
        self._siphon_radius = float(radius)
        self._siphon_until = self._now + SIPHON_LIFE

    # ----------------------------------------------------------------- update
    @property
    def _now(self) -> float:
        return self._world.time

    def update(self, world: World, dt: float) -> None:
        if dt <= 0.0:
            return
        self._world = world
        now = world.time
        for path in self._paths.values():
            path.update(world, now)
        by_species: dict[str, list[Fish]] = {}
        for f in world.fish:
            by_species.setdefault(f.species.id, []).append(f)
        for f in world.fish:
            if not f.alive:
                continue
            self._update_fish(world, f, dt, now, by_species.get(f.species.id, ()))
        self._spread_depth(world, dt)

    def _active_siphon(self, world: World) -> tuple[pygame.Vector2, float] | None:
        if world.time < self._siphon_until:
            return self._siphon_pos, self._siphon_radius
        if world.tool == "siphon" and world.input.mouse_buttons[0]:
            pos = world.input.mouse_pos
            if pos[1] > world.terrain.water_top:
                return V(pos), 30.0
        return None

    def _spread_depth(self, world: World, dt: float) -> None:
        """Animals that overlap on screen separate a little in depth."""
        fish = world.fish
        for i, a in enumerate(fish):
            for b in fish[i + 1:]:
                if a.pos.distance_squared_to(b.pos) > 26.0 * 26.0:
                    continue
                if abs(a.depth - b.depth) > 0.09:
                    continue
                step = min(0.5 * dt, 0.01)
                lo, hi = (a, b) if a.id <= b.id else (b, a)
                lo.depth = max(0.08, lo.depth - step)
                hi.depth = min(1.0, hi.depth + step)

    # -------------------------------------------------------------- utilities
    def _ensure(self, f: Fish, now: float, t: tuning.Tuning) -> None:
        m = f.memory
        if m.get("_ready"):
            return
        m["_ready"] = True
        m["flee_until"] = -1.0
        m["hide_until"] = -1.0
        m["taps"] = []
        m["depth_target"] = min(0.94, max(0.12, f.depth))
        m["walk_dir"] = 1.0 if self.rng.getrandbits(1) else -1.0
        if t.style == "cory":
            m["gulp_at"] = now + self.rng.uniform(150.0, 420.0)
            m["cory_state"] = "forage"
            m["hop_dir"] = 1.0 if self.rng.getrandbits(1) else -1.0
            m["hop_until"] = now + self.rng.uniform(0.0, 1.0)
            m["rest_until"] = now + 2.0
        if t.style == "grazer":
            m["spot"] = None
            m["cling_until"] = now
            m["dart_at"] = now + self.rng.uniform(10.0, 30.0)
        m["decision_at"] = now + self.rng.uniform(1.0, 4.0)

    def _mouth(self, f: Fish) -> pygame.Vector2:
        c = math.cos(f.pitch)
        s = math.sin(f.pitch)
        half = f.length_px * 0.5
        return V(f.pos.x + f.facing * c * half, f.pos.y + s * half)

    def _appetite_target(self, f: Fish, food: Food, length: float) -> pygame.Vector2:
        """Aim so the *mouth* reaches the flake, not the body centre."""
        d = f.pos - food.pos
        if d.length_squared() < 1e-4:
            d = V(-f.facing, 0.0)
        return food.pos + d.normalized() * (length * 0.42)

    def _food_for(self, world: World, f: Fish, now: float) -> Food | None:
        """Nearest food after the notice delay; None while ignoring food."""
        m = f.memory
        if f.hunger <= FULL:
            m.pop("feed_notice_at", None)
            return None
        food = senses.food_target(world, f)
        if food is None:
            m.pop("feed_notice_at", None)
            return None
        stamp = m.get("feed_notice_at")
        if stamp is None:
            m["feed_notice_at"] = now + senses.notice_delay(f, food.pos, self.rng)
            return None
        if now < stamp:
            return None
        return food

    def _bite(self, world: World, f: Fish, food: Food) -> bool:
        mouth = self._mouth(f)
        if mouth.distance_to(food.pos) <= BITE_PX + food.size * 0.5:
            food.eaten = True
            f.hunger = max(0.0, f.hunger - 0.06)
            f.gut += 0.06
            f.mouth_open = 1.0
            world.events.emit(E.FOOD_EATEN, pos=V(food.pos), fish_id=f.id)
            return True
        if mouth.distance_squared_to(food.pos) < 18.0 * 18.0:
            f.mouth_open = max(f.mouth_open, 0.55)
        return False

    # ---------------------------------------------------------- shared drives
    def _fear(self, world: World, f: Fish, now: float, t: tuning.Tuning,
              length: float, cruise: float, burst: float):
        """Flee or hide drive, or None."""
        m = f.memory
        if now < m.get("flee_until", -1.0):
            threat = m.get("threat", f.pos)
            away = f.pos - threat
            if away.length_squared() < 1.0:
                away = V(-f.facing, 0.0)
            target = f.pos + away.normalized() * (length * 5.0)
            return motion.steer_to(f, target, burst), burst, "flee", None
        if now < m.get("hide_until", -1.0):
            spot = m.get("hide_spot")
            if spot is None:
                spot = senses.hide_spot(world, f, self.rng)
                m["hide_spot"] = spot
            m["depth_target"] = 0.16
            speed = cruise * 1.15
            return motion.steer_to(f, spot, speed, arrive=26.0), speed, "cruise", None
        return None

    def _night(self, world: World, f: Fish, now: float, t: tuning.Tuning,
               length: float, half_h: float, cruise: float):
        """Hold position low near plants/wood at night, or None while awake."""
        m = f.memory
        spot = m.get("rest_spot")
        if spot is None or now > m.get("rest_until", -1.0):
            spot = senses.rest_spot(world, f, t, self.rng)
            m["rest_spot"] = spot
            m["rest_until"] = now + self.rng.uniform(8.0, 20.0)
        m["depth_target"] = t.rest_depth
        dist = f.pos.distance_to(spot)
        speed = cruise * t.night_speed + 4.0
        if dist < length * 0.7:
            desired = (spot - f.pos) * 0.5 + V(self.rng.uniform(-0.3, 0.3),
                                              self.rng.uniform(-0.2, 0.2))
        else:
            desired = motion.steer_to(f, spot, speed, arrive=length * 1.2)
        return desired, speed, "rest", None

    def _tail(self, world: World, f: Fish, dt: float, t: tuning.Tuning,
              length: float, half_h: float, cruise: float, burst: float,
              desired: pygame.Vector2, speed: float, state: str,
              pitch_override: float | None = None, surface_ok: bool = False,
              current: float = 0.3) -> None:
        """Turn a desired direction into safe motion and advance the animation."""
        siphon = self._active_siphon(world)
        if siphon is not None:
            tube, radius = siphon
            away = f.pos - tube
            dist = away.length()
            if dist < radius + 22.0:
                if away.length_squared() < 1.0:
                    away = V(-f.facing, 0.0)
                desired += away.normalized() * 3.0
                speed = max(speed, cruise * 1.4)
        desired = motion.avoid(world.terrain, f, desired, speed, t, half_h,
                               length, surface_ok)
        if desired.length_squared() > 1e-6:
            desired.scale_to_length(speed)
        else:
            desired = f.vel.copy()
        if current > 0.0:
            desired += world.current(f.pos.x, f.pos.y) * current
        f.vel += (desired - f.vel) * min(1.0, t.response * dt)
        cap = burst * 1.05
        if f.vel.length() > cap:
            f.vel.scale_to_length(cap)
        top_limit = (world.terrain.water_top + 1.0 if surface_ok
                     else world.terrain.water_top + half_h + 1.5)
        motion.move_safe(world.terrain, f, dt, top_limit)
        f.state = state
        motion.animate(f, dt, burst, resting=(state == "rest"))
        if pitch_override is not None:
            f.pitch += (pitch_override - f.pitch) * min(1.0, dt * 12.0)
            motion.clamp_pitch(f, 0.9 if t.style == "cory" else 0.5)
        else:
            motion.clamp_pitch(f, 0.9 if t.style == "cory" else 0.5)
        target_depth = f.memory.get("depth_target", f.depth)
        f.depth += (target_depth - f.depth) * min(1.0, dt * 0.6)
        f.depth = min(1.0, max(0.08, f.depth))

    # -------------------------------------------------------------- dispatch
    def _update_fish(self, world: World, f: Fish, dt: float, now: float,
                     others: tuple[Fish, ...]) -> None:
        t = TUNING.get(f.species.id, tuning.DEFAULT)
        length, _h, half_h, cruise, burst = motion.body(f)
        self._ensure(f, now, t)
        f.hunger = min(1.0, f.hunger + dt * HUNGER_PER_SECOND)
        f.mouth_open = max(0.0, f.mouth_open - dt * 5.0)
        act = senses.activity(world.light, f.species)
        if t.style == "cory":
            self._cory(world, f, dt, now, t, length, half_h, cruise, burst)
        elif t.style == "grazer":
            self._oto(world, f, dt, now, t, length, half_h, cruise, burst)
        elif t.style == "shrimp":
            self._shrimp(world, f, dt, now, t, length, half_h, cruise, burst)
        elif t.style == "hover":
            self._hover(world, f, dt, now, t, length, half_h, cruise, burst, act)
        else:
            self._midwater(world, f, dt, now, t, length, half_h, cruise, burst, act, others)

    # ------------------------------------------------------------- feeding
    def _feed_drive(self, world: World, f: Fish, now: float, length: float,
                    cruise: float):
        """Chase the nearest flake; returns (desired, speed, state, pitch) or None."""
        food = self._food_for(world, f, now)
        if food is None:
            return None
        speed = cruise * 1.9
        target = self._appetite_target(f, food, length)
        desired = motion.steer_to(f, target, speed, arrive=length * 0.9)
        pitch = None
        if f.pos.distance_squared_to(food.pos) < (length * 1.7) ** 2:
            pitch = -0.45 if food.pos.y < f.pos.y - 2.0 else 0.45
        f.memory["depth_target"] = min(0.72, max(0.5, f.depth))
        self._bite(world, f, food)
        return desired, speed, "feed", pitch

    # ------------------------------------------------------------- mid-water
    def _midwater(self, world: World, f: Fish, dt: float, now: float, t: tuning.Tuning,
                  length: float, half_h: float, cruise: float, burst: float,
                  act: float, others: tuple[Fish, ...]) -> None:
        m = f.memory
        state = "school" if len(others) > 2 else "cruise"
        block = self._fear(world, f, now, t, length, cruise, burst)
        if block is None:
            block = self._feed_drive(world, f, now, length, cruise)
        if block is None and act < 0.3:
            block = self._night(world, f, now, t, length, half_h, cruise)
        if block is not None:
            desired, speed, state, pitch = block
            self._tail(world, f, dt, t, length, half_h, cruise, burst,
                       desired, speed, state, pitch_override=pitch)
            return

        path = self._paths.get(f.species.id)
        desired = V()
        if path is not None:
            desired += motion.steer_to(f, path.target, 1.0) * (t.school_seek * max(act, 0.2))
        sep = motion.separation(f, world.fish, t.sep_r * length)
        if sep.length_squared() > 0.0:
            desired += sep * t.sep
        if others and act > 0.3:
            al = motion.alignment(f, others, t.align_r * length)
            if al.length_squared() > 0.0:
                desired += al * t.align
            co = motion.cohesion(f, others, t.cohere_r * length)
            if co.length_squared() > 0.0:
                desired += co * t.cohere
        desired = desired.rotate_rad(motion.wander_offset(f, t, dt, self.rng))
        speed = cruise * (t.night_speed + (1.0 - t.night_speed) * act)
        if act > 0.2:
            drive = motion.pulse_drive(f, t, dt, self.rng, active=True)
            speed *= 0.60 + (t.pulse_gain - 0.60) * drive
        if desired.length_squared() < 1e-6:
            desired = V(f.facing, 0.05)
        m["depth_target"] = 0.5 + 0.32 * math.sin(now * 0.05 + f.id * 1.7)
        self._tail(world, f, dt, t, length, half_h, cruise, burst,
                   desired, speed, state)

    # ----------------------------------------------------------- honey gourami
    def _hover(self, world: World, f: Fish, dt: float, now: float, t: tuning.Tuning,
               length: float, half_h: float, cruise: float, burst: float,
               act: float) -> None:
        m = f.memory
        block = self._fear(world, f, now, t, length, cruise, burst)
        if block is None:
            block = self._feed_drive(world, f, now, length, cruise)
        if block is None and act < 0.3:
            block = self._night(world, f, now, t, length, half_h, cruise)
        if block is not None:
            desired, speed, state, pitch = block
            self._tail(world, f, dt, t, length, half_h, cruise, burst,
                       desired, speed, state, pitch_override=pitch)
            return

        terrain = world.terrain
        target = m.get("hover_target")
        if target is None or now >= m.get("hover_next", -1.0):
            lo, hi = f.species.depth_band
            col = senses._column(terrain)
            y_lo = terrain.water_top + max(0.02, lo) * col + length * 0.6
            y_hi = terrain.water_top + hi * col
            if self.rng.random() < 0.35:
                target = self._feature_point(world, y_lo, y_hi)
            if target is None:
                target = senses.water_point(terrain, self.rng, 560.0, 1180.0, y_lo, y_hi, 26.0)
            m["hover_target"] = target
            m["hover_next"] = now + self.rng.uniform(7.0, 18.0)
        dist = f.pos.distance_to(target)
        if dist < length * 0.8:
            # hover: tiny drifting, probing the water ahead now and then
            desired = V(self.rng.uniform(-0.6, 0.6), self.rng.uniform(-0.25, 0.25))
            speed = cruise * 0.18 + 2.0
            state = "cruise"
            if now >= m.get("probe_at", -1.0):
                f.mouth_open = 1.0
                m["probe_at"] = now + self.rng.uniform(3.0, 7.0)
        else:
            desired = motion.steer_to(f, target, 1.0)
            speed = cruise * (0.35 + 0.65 * act)
            state = "cruise"
        m["depth_target"] = 0.52
        self._tail(world, f, dt, t, length, half_h, cruise, burst,
                   desired, speed, state)

    def _feature_point(self, world: World, y_lo: float, y_hi: float) -> pygame.Vector2 | None:
        """A near-surface thing to inspect: wood tip, rock top or a plant-ish spot."""
        terrain = world.terrain
        candidates = [V(812, 520), V(940, 588), V(1140, 616), V(700, 470), V(1000, 560)]
        self.rng.shuffle(candidates)
        for p in candidates:
            if (terrain.in_water(p.x, p.y) and y_lo <= p.y <= y_hi
                    and terrain.clearance(p.x, p.y) > 18.0):
                return p
        return None

