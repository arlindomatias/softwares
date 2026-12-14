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

TURBIDITY_PER_FEED = 0.01
TURBIDITY_PER_ALGAE = 0.0006   # per unit of scraped algae
TURBIDITY_PER_SCRUB = 0.001    # glass stirred, even when already clean
TURBIDITY_PER_SIPHON = 0.008
HUNGER_STRESS = 0.9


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
        water_change(self.world.water, fraction)

    def _on_mist(self, pos) -> None:
        self.world.wetness = min(1.0, self.world.wetness + 0.35)

    # ------------------------------------------------------------------ update
    def update(self, world, dt: float) -> None:
        if dt <= 0.0:
            return
        dt_min = dt * C.SIM_MINUTES_PER_SECOND
        self.particles.update(world, dt)
        self.model.update(world.water, dt_min, world.light, world.hour,
                          fish_biomass(world.fish), world.sim_minutes)
        self._update_health(world, dt_min)
        world.wetness = decay_wetness(world.wetness, dt_min)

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
