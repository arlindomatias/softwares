"""Playback: event handlers, channel management, panning, fades and rate limits.

Timing uses a real clock, not the simulation `dt` (which is 0 when paused and
multiplied by the game speed, while sounds always play at real speed).
"""

from __future__ import annotations

import math
import random
import time
from collections import deque
from typing import TYPE_CHECKING, Callable

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import events as E

from . import synth

if TYPE_CHECKING:
    from aquarium.core.world import World

CHANNELS = 24
# Channels reserved for long sounds; the rest is the one-shot pool.
RESERVED = ("filter", "waterfall", "airstone", "scrub", "siphon", "water_change")

NIGHT_LIGHT = 0.2       # world.light below this is night
NIGHT_GAIN = 0.7        # loops and bubbles are 30 % quieter at night
FADE_S = 0.08           # scrub / siphon fade in and out
HOLD_S = 0.2            # scrub / siphon stop this long after the last event
PAN_WIDTH = 0.8         # 1 = a sound at the screen edge is fully on one side
MAX_PER_SECOND = {"food_eaten": 4, "feed_plop": 4, "feed_rustle": 6, "gulp": 4,
                  "splash": 5, "tap": 8, "mist": 4, "click": 8,
                  "coin_earn": 4, "coin_earn2": 3, "coin_spend": 4, "nope": 3,
                  "release": 3, "rustle_small": 3, "crab_click": 3,
                  "shutter": 2, "snip": 4}
LAND_HABITATS = ("land", "amphibious")
FROG_LIGHT = 0.35        # frogs call only when it is clearly day
FROG_GAP = (60.0, 180.0)  # seconds between two calls of one frog
CRAB_GAP = (12.0, 40.0)   # seconds between two scuttles of one crab
CRAB_SPEED = 6.0          # px/s of real walking before a crab can click


def pan(x: float) -> tuple[float, float]:
    """Constant-power (left, right) gains for a source at screen column x."""
    p = min(max(x / C.WIDTH, 0.0), 1.0)
    angle = (0.5 + (p - 0.5) * PAN_WIDTH) * math.pi / 2
    return math.cos(angle), math.sin(angle)


def to_pcm(mono: np.ndarray, size: int, channels: int) -> np.ndarray:
    """Convert a mono float array to the mixer's sample format and channel count."""
    x = np.clip(mono, -1.0, 1.0)
    if size == -16:
        data = np.round(x * 32767).astype(np.int16)
    elif size in (32, -32):
        data = x.astype(np.float32) if size == 32 else np.round(x * 2147483647).astype(np.int32)
    elif size == 16:
        data = np.round(x * 32767 + 32768).astype(np.uint16)
    elif size == -8:
        data = np.round(x * 127).astype(np.int8)
    else:
        data = np.round(x * 127 + 128).astype(np.uint8)
    if channels == 1:
        return np.ascontiguousarray(data)
    return np.ascontiguousarray(np.repeat(data[:, None], channels, axis=1))


class _Held:
    """A loop that sounds while its events keep coming (scrub, siphon)."""

    def __init__(self) -> None:
        self.last = -math.inf
        self.level = 0.0
        self.x = C.WIDTH / 2


class AudioSystem:
    """Update-only system; `build_sounds` needs an initialised mixer."""

    def __init__(self, world: "World", clock: Callable[[], float] = time.monotonic) -> None:
        self.world = world
        self.clock = clock
        self.rng = random.Random(world.seed ^ 0x50D4)
        self.sounds: dict[str, list[pygame.mixer.Sound]] = {}
        self.channels: dict[str, pygame.mixer.Channel] = {}
        self.stereo = True
        self.queue: list[tuple[str, float, float]] = []          # (name, x, strength)
        self.delayed: list[tuple[float, str, float, float]] = []  # (due, name, x, strength)
        self.recent: dict[str, deque[float]] = {n: deque() for n in MAX_PER_SECOND}
        self.voices: list[tuple[pygame.mixer.Channel, pygame.mixer.Sound, float, float]] = []
        self.held = {"scrub": _Held(), "siphon": _Held()}
        self.pour_requested = False
        self.pour_pan = pan(C.FILTER_OUTLET[0])
        self.night = 1.0
        self.master = 0.0
        self.last_time: float | None = None
        self.next_bubble = 0.0
        self.glug_rng = random.Random(world.seed ^ 0x9106)
        self.next_glug = 0.0
        self.next_call: dict[int, float] = {}     # fish id -> clock time of the next frog call / crab scuttle
        self.last_pos: dict[int, tuple[float, float]] = {}
        self.frog_voice: pygame.mixer.Channel | None = None

    # ------------------------------------------------------------------ setup
    def build_sounds(self) -> None:
        freq, size, channels = pygame.mixer.get_init()
        self.stereo = channels > 1
        for name, takes in synth.build_bank(freq, self.world.seed).items():
            self.sounds[name] = [pygame.sndarray.make_sound(to_pcm(a, size, channels))
                                 for a in takes]
        pygame.mixer.set_num_channels(CHANNELS)
        pygame.mixer.set_reserved(len(RESERVED))
        self.channels = {n: pygame.mixer.Channel(i) for i, n in enumerate(RESERVED)}

    def register_events(self) -> None:
        on = self.world.events.on
        on(E.FEED, self._on_feed)
        on(E.TAP_GLASS, self._on_tap)
        on(E.SCRUB, self._on_scrub)
        on(E.SIPHON, self._on_siphon)
        on(E.WATER_CHANGE, self._on_water_change)
        on(E.MIST, self._on_mist)
        on(E.LIGHTS, self._on_lights)
        on(E.FOOD_EATEN, self._on_food_eaten)
        on(E.SURFACE_GULP, self._on_surface_gulp)
        on(E.SPLASH, self._on_splash)
        on(E.COINS, self._on_coins)
        on(E.SHOP_REFUSED, self._on_refused)
        on(E.ANIMAL_ADDED, self._on_animal_added)
        on(E.PHOTO, self._on_photo)
        on(E.PRUNED, self._on_pruned)
        # STARTLED makes no sound: fish are silent.

    # ------------------------------------------------------------------ handlers
    def _on_feed(self, pos: pygame.Vector2, amount: int) -> None:
        strength = min(1.0, 0.6 + amount / 30)
        self.queue.append(("feed_rustle", pos.x, strength))
        now = self.clock()
        for i in range(self.rng.randint(2, 3)):
            due = now + 0.12 + 0.13 * i + self.rng.uniform(0.0, 0.08)
            x = pos.x + self.rng.uniform(-25, 25)
            self.delayed.append((due, "feed_plop", x, self.rng.uniform(0.6, 1.0)))
        del self.delayed[:-12]  # rapid clicking must not build a backlog

    def _on_tap(self, pos: pygame.Vector2, strength: float) -> None:
        self.queue.append(("tap", pos.x, 0.25 + 0.75 * min(max(strength, 0.0), 1.0)))

    def _on_scrub(self, pos: pygame.Vector2, radius: float) -> None:
        self.held["scrub"].last, self.held["scrub"].x = self.clock(), pos.x

    def _on_siphon(self, pos: pygame.Vector2, radius: float) -> None:
        self.held["siphon"].last, self.held["siphon"].x = self.clock(), pos.x

    def _on_water_change(self, fraction: float) -> None:
        if fraction > 0:
            self.pour_requested = True

    def _on_mist(self, pos: pygame.Vector2) -> None:
        self.queue.append(("mist", pos.x, 1.0))

    def _on_lights(self, on: bool | None) -> None:
        self.queue.append(("click", C.WIDTH / 2, 1.0))

    def _on_food_eaten(self, pos: pygame.Vector2, fish_id: int) -> None:
        self.queue.append(("food_eaten", pos.x, 1.0))

    def _on_surface_gulp(self, pos: pygame.Vector2) -> None:
        self.queue.append(("gulp", pos.x, 1.0))

    def _on_splash(self, pos: pygame.Vector2, size: float) -> None:
        self.queue.append(("splash", pos.x, min(max(0.4 + 0.1 * size, 0.4), 1.0)))

    def _on_coins(self, delta: int, balance: int = 0, reason: str = "") -> None:
        if delta > 0:
            self.queue.append(("coin_earn2" if delta >= 5 else "coin_earn", C.WIDTH * 0.5, 1.0))
        elif delta < 0:
            self.queue.append(("coin_spend", C.WIDTH * 0.5, 1.0))

    def _on_refused(self, item_id: str = "", reason: str = "") -> None:
        self.queue.append(("nope", C.WIDTH * 0.5, 1.0))

    def _on_photo(self) -> None:
        self.queue.append(("shutter", C.WIDTH * 0.5, 1.0))

    def _on_pruned(self, plant_id: str = "", pos: pygame.Vector2 | None = None,
                   amount: float = 0.0) -> None:
        x = C.WIDTH * 0.5 if pos is None else pos.x
        self.queue.append(("snip", x, 1.0))

    def _on_animal_added(self, fish_id: int, species_id: str, reason: str = "") -> None:
        if reason != "shop":
            return
        fish = next((f for f in self.world.fish if f.id == fish_id), None)
        if fish is None:
            return
        land = fish.species.habitat in LAND_HABITATS
        self.queue.append(("rustle_small" if land else "release", fish.pos.x, 1.0))

    # ------------------------------------------------------------------ playback
    def _pan_channel(self, channel: pygame.mixer.Channel, left: float, right: float) -> None:
        if self.stereo:
            channel.set_volume(left, right)
        else:  # SDL cannot pan a mono device; two arguments would play at full volume
            channel.set_volume((left + right) / 2)

    def _start(self, channel: pygame.mixer.Channel, sound: pygame.mixer.Sound,
               left: float, right: float, loops: int = 0) -> None:
        """Play with the volume set before the first sample is mixed."""
        channel.play(sound, loops=loops)
        channel.pause()
        self._pan_channel(channel, left, right)
        channel.unpause()

    def _allow(self, name: str, now: float) -> bool:
        times = self.recent[name]
        while times and now - times[0] >= 1.0:
            times.popleft()
        if len(times) >= MAX_PER_SECOND[name]:
            return False
        times.append(now)
        return True

    def _one_shot(self, name: str, x: float, gain: float, now: float) -> None:
        if self.master <= 0 or not self._allow(name, now):
            return
        channel = pygame.mixer.find_channel()
        if channel is None:  # all busy: drop rather than cut another sound
            return
        sound = self.rng.choice(self.sounds[name])
        left, right = pan(x)
        left, right = left * gain, right * gain
        self._start(channel, sound, left * self.master, right * self.master)
        self.voices.append((channel, sound, left, right))

    def _loop(self, name: str, left: float, right: float) -> None:
        channel = self.channels[name]
        if channel.get_busy():
            self._pan_channel(channel, left, right)
        else:
            self._start(channel, self.sounds[name][0], left, right, loops=-1)

    # ------------------------------------------------------------------ frame
    def update(self, world: "World", dt: float) -> None:
        now = self.clock()
        step = 0.0 if self.last_time is None else min(now - self.last_time, 0.1)
        self.last_time = now

        master = 0.0 if world.muted else min(max(world.volume, 0.0), 1.0)
        changed = master != self.master
        self.master = master

        # One-shots already playing follow mute / volume changes.
        self.voices = [v for v in self.voices if v[0].get_busy() and v[0].get_sound() is v[1]]
        if changed:
            for channel, _, left, right in self.voices:
                self._pan_channel(channel, left * master, right * master)

        # Ambient loops; the day/night change glides over about a second.
        target = NIGHT_GAIN if world.light < NIGHT_LIGHT else 1.0
        self.night += min(max(target - self.night, -0.3 * step), 0.3 * step)
        ambient = master * self.night
        for name, x in (("filter", 1000.0),
                        ("waterfall", world.terrain.waterfall_top[0] + world.terrain.waterfall_width),
                        ("airstone", world.terrain.air_outlet[0])):
            left, right = pan(x)
            self._loop(name, left * ambient, right * ambient)

        # Larger bubbles of the diver's air stone, over the gurgle loop.
        if now >= self.next_bubble:
            if self.next_bubble > 0 and master > 0:
                self._bubble("bubble", self.rng)
            gap = self.rng.uniform(0.05, 0.12) if self.rng.random() < 0.3 else \
                0.15 + self.rng.expovariate(1 / 0.35)
            self.next_bubble = now + gap

        if now >= self.next_glug:
            if self.next_glug > 0 and master > 0:
                self._bubble("glug", self.glug_rng)
            self.next_glug = now + self.glug_rng.uniform(2.0, 4.0)

        # Scrub and siphon: continuous while events keep coming.
        for name, held in self.held.items():
            active = now - held.last <= HOLD_S
            delta = step / FADE_S
            held.level = min(1.0, held.level + delta) if active else max(0.0, held.level - delta)
            if active or held.level > 0:
                left, right = pan(held.x)
                gain = held.level * master
                self._loop(name, left * gain, right * gain)
            elif self.channels[name].get_busy():
                self.channels[name].stop()

        # Water change: one pour; repeated events while it runs do not restart it.
        pour = self.channels["water_change"]
        left, right = self.pour_pan
        if self.pour_requested and not pour.get_busy() and master > 0:
            self._start(pour, self.rng.choice(self.sounds["water_change"]),
                        left * master, right * master)
        elif changed and pour.get_busy():
            self._pan_channel(pour, left * master, right * master)
        self.pour_requested = False

        self._land_animals(now, master, step)

        for name, x, gain in self.queue:
            self._one_shot(name, x, gain, now)
        self.queue.clear()
        if self.delayed:
            due = [d for d in self.delayed if d[0] <= now]
            self.delayed = [d for d in self.delayed if d[0] > now]
            for _, name, x, gain in due:
                self._one_shot(name, x, gain, now)

    def _bubble(self, name: str, rng: random.Random) -> None:
        channel = pygame.mixer.find_channel()
        if channel is None:
            return
        sound = rng.choice(self.sounds[name])
        left, right = pan(self.world.terrain.air_outlet[0])
        gain = rng.uniform(0.6 if name == "glug" else 0.4, 1.0) * self.night
        left, right = left * gain, right * gain
        self._start(channel, sound, left * self.master, right * self.master)
        self.voices.append((channel, sound, left, right))

    def _land_animals(self, now: float, master: float, step: float) -> None:
        """Rare dart frog calls (day only, one at a time) and crab scuttles; they go on
        while the tank is frozen because the animals keep moving."""
        world = self.world
        day = world.light >= FROG_LIGHT
        seen: set[int] = set()
        for f in world.fish:
            kind = f.species.kind
            if kind not in ("frog", "crab") or not f.alive:
                continue
            seen.add(f.id)
            if f.id not in self.next_call:
                gap = FROG_GAP if kind == "frog" else CRAB_GAP
                self.next_call[f.id] = now + self.rng.uniform(0.2 * gap[0], gap[1])
            prev = self.last_pos.get(f.id)
            self.last_pos[f.id] = (f.pos.x, f.pos.y)
            if now < self.next_call[f.id] or master <= 0:
                continue
            if kind == "frog":
                busy = self.frog_voice is not None and self.frog_voice.get_busy()
                if not day or busy or world.terrain.in_water(f.pos.x, f.pos.y):
                    self.next_call[f.id] = now + 5.0  # try again soon, not every frame
                    continue
                self.next_call[f.id] = now + self.rng.uniform(*FROG_GAP)
                channel = pygame.mixer.find_channel()
                if channel is None:
                    continue
                sound = self.rng.choice(self.sounds["frog_call"])
                left, right = pan(f.pos.x)
                left, right = left * self.night, right * self.night
                self._start(channel, sound, left * master, right * master)
                self.voices.append((channel, sound, left, right))
                self.frog_voice = channel
            else:
                walking = (prev is not None and step > 0 and
                           math.hypot(f.pos.x - prev[0], f.pos.y - prev[1]) / step > CRAB_SPEED)
                if not walking or world.terrain.in_water(f.pos.x, f.pos.y):
                    continue
                self.next_call[f.id] = now + self.rng.uniform(*CRAB_GAP)
                self.queue.append(("crab_click", f.pos.x, 1.0))
        for table in (self.next_call, self.last_pos):
            for fid in [k for k in table if k not in seen]:
                del table[fid]
