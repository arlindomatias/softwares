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
    scrub_algae,
    water_change,
)
from .particles import ParticleField
from .sprites import Sprites

HEALTH_LOSS_PER_MIN = 0.015    # under bad water or hunger
HEALTH_RECOVER_MIN = 240.0     # time constant back to 1 when comfortable
TURBIDITY_PER_FEED = 0.01
TURBIDITY_PER_SCRUB = 0.004
TURBIDITY_PER_SIPHON = 0.008
SCRUB_ALGAE_FLAKES = 5


class Ecosystem:
    """Update system: particles, water model, fish health and land wetness."""

    def __init__(self, world) -> None:
        self.world = world
        self.model = WaterModel.build(world.seed)
        self.particles = ParticleField(world, self.model)
        self.sprites = Sprites(world.seed)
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
        scrub_algae(self.world.water, pos.x, pos.y, radius)
        add_turbidity(self.world.water, TURBIDITY_PER_SCRUB)
        rng = self.particles.rng
        for _ in range(SCRUB_ALGAE_FLAKES):
            x = pos.x + rng.uniform(-radius * 0.6, radius * 0.6)
            y = pos.y + rng.uniform(-radius * 0.6, radius * 0.6)
            self.particles.spawn_waste(self.world, x, y, size=rng.uniform(1.5, 2.8))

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
        water = world.water
        stress = (water.ammonia > 0.25 or water.nitrite > 0.25 or water.nitrate > 60.0)
        recover = 1.0 - math.exp(-dt_min / HEALTH_RECOVER_MIN)
        for fish in world.fish:
            if stress or fish.hunger > 0.9:
                fish.health = max(0.0, fish.health - HEALTH_LOSS_PER_MIN * dt_min)
            else:
                fish.health += (1.0 - fish.health) * recover
            fish.health = min(max(fish.health, 0.0), 1.0)


def build(world) -> Module:
    """Create the ecosystem module for one world."""
    eco = Ecosystem(world)
    return Module(
        systems=[eco],
        layers=[BottomLayer(eco.sprites, eco.particles),
                FoodLayer(eco.sprites, eco.particles)],
    )
