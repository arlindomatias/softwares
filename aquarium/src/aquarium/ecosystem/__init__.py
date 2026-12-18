"""Food, waste, algae and water chemistry. Owner: ecosystem agent.

Handles the FEED, SCRUB, SIPHON, WATER_CHANGE and MIST events, writes
`world.food`, `world.waste`, `world.water`, `world.wetness` and `Fish.health`,
and draws the food and bottom-particle layers.
"""

from __future__ import annotations

import math

from aquarium.core import config as C
from aquarium.core import events as E
from aquarium.core.protocols import Module
from .draw import BottomLayer, FoodLayer
from .model import (
    FISH_BIOMASS_REF,
    WaterModel,
    add_turbidity,
    clear_turbidity,
    decay_wetness,
    fish_biomass,
    health_step,
    scrub_algae,
    water_change,
    water_is_bad,
)
from .particles import ParticleField
from .sprites import Sprites

TURBIDITY_PER_FEED = 0.003   # a pinch (16) clouds by ~0.012 (was 0.01: demo-clock tuning, 2026-12-17)
TURBIDITY_PER_ALGAE = 0.0006   # per unit of scraped algae
TURBIDITY_PER_SCRUB = 0.001    # glass stirred, even when already clean
TURBIDITY_PER_SIPHON = 0.008
HUNGER_STRESS = 0.9
HUNGER_FULL_MIN = 72.0 * 60.0   # behavior: hunger 0 -> 1 in 72 simulated hours


class Ecosystem:
    """Update system: particles, water model, fish health and land wetness."""

    def __init__(self, world) -> None:
        self.world = world
        self.model = WaterModel.build(world.seed)
        self.particles = ParticleField(world, self.model)
        self.sprites = Sprites(world.seed, world.terrain)
        self._subscribe()

    # ------------------------------------------------------------------ events
    def _subscribe(self) -> None:
        events = self.world.events
        events.on(E.FEED, self._on_feed)
        events.on(E.SCRUB, self._on_scrub)
        events.on(E.SIPHON, self._on_siphon)
        events.on(E.WATER_CHANGE, self._on_water_change)
        events.on(E.MIST, self._on_mist)
        events.on(E.LAYOUT_CHANGED, self._on_layout)

    def _on_feed(self, pos, amount: int) -> None:
        self.particles.spawn_food(self.world, pos, amount)
        add_turbidity(self.world.water, TURBIDITY_PER_FEED * math.sqrt(max(1, amount)))

    def _on_scrub(self, pos, radius: float) -> None:
        removed = scrub_algae(self.world.water, pos.x, pos.y, radius)
        add_turbidity(self.world.water, TURBIDITY_PER_SCRUB + TURBIDITY_PER_ALGAE * removed)
        self.particles.scraped(self.world, pos, radius, removed)

    def _on_siphon(self, pos, radius: float) -> None:
        self.particles.suck(self.world, pos, radius)
        clear_turbidity(self.world.water, TURBIDITY_PER_SIPHON)

    def _on_water_change(self, fraction: float) -> None:
        water_change(self.world.water, fraction, self.world.room_temperature())

    def _on_layout(self, item_id: str) -> None:
        self.sprites.relayout(self.world.terrain)
        self.particles.relayout(self.world)

    def _on_mist(self, pos) -> None:
        self.world.wetness = min(1.0, self.world.wetness + 0.35)

    # ------------------------------------------------------------------ update
    def update(self, world, dt: float) -> None:
        if dt <= 0.0:
            return
        dt_min = dt * world.minutes_per_second   # simulated minutes (real time in real mode)
        self.particles.update(world, dt)
        self._sync_heater(world)
        self.model.update(world.water, dt_min, world.light, world.hour,
                          fish_biomass(world.fish), world.sim_minutes)
        world.heater_heating = self.model.heating
        self._update_health(world, dt_min)
        world.wetness = decay_wetness(world.wetness, dt_min)

    # -------------------------------------------------------- catch-up and saves
    def fast_forward(self, world, minutes: float) -> None:
        """The game was closed for `minutes` simulated minutes: advance the slow processes."""
        minutes = min(float(minutes), C.CATCH_UP_MAX_DAYS * 1440.0)
        if minutes <= 0.0:
            return
        biomass = fish_biomass(world.fish)
        self._sync_heater(world)
        bad = self.model.fast_forward(world.water, minutes, world.hour, world.sim_minutes, biomass)
        world.heater_heating = self.model.heating
        self.particles.fast_forward(world, minutes, biomass / FISH_BIOMASS_REF)
        n = len(bad)
        step = minutes / max(1, n)
        for f in world.fish:     # hunger grows as in `behavior` (1 per 72 h) while the tank is closed
            h0 = f.hunger
            health = f.health
            for i, b in enumerate(bad):
                hungry = h0 + (i + 1) * step / HUNGER_FULL_MIN > HUNGER_STRESS
                health = health_step(health, b or hungry, step)
            f.health = health
        world.wetness = decay_wetness(world.wetness, minutes)

    def _sync_heater(self, world) -> None:
        self.model.heater_on = bool(world.heater_on)
        self.model.setpoint = float(world.heater_setpoint)

    def save_state(self, world) -> dict:
        m = self.model
        return {"digest": m.digest, "mulm": m.mulm, "lit_minutes": m.lit_minutes, "heating": m.heating,
                "particles": self.particles.save_state()}

    def load_state(self, world, state: dict) -> None:
        m = self.model
        for key in ("digest", "mulm", "lit_minutes"):
            try:
                setattr(m, key, max(0.0, float(state.get(key, getattr(m, key)))))
            except (TypeError, ValueError):
                pass
        m.heating = bool(state.get("heating", False)) and bool(world.heater_on)
        world.heater_heating = m.heating
        if isinstance(state.get("particles"), dict):
            self.particles.load_state(state["particles"])

    @staticmethod
    def _update_health(world, dt_min: float) -> None:
        bad = water_is_bad(world.water)
        for fish in world.fish:
            fish.health = health_step(fish.health, bad or fish.hunger > HUNGER_STRESS, dt_min)


def build(world) -> Module:
    """Create the ecosystem module for one world."""
    eco = Ecosystem(world)
    return Module(
        systems=[eco],
        layers=[BottomLayer(eco.sprites, eco.particles),
                FoodLayer(eco.sprites, eco.particles)],
    )
