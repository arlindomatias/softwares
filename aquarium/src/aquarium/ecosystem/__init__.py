"""Food, waste, algae and water chemistry. Owner: ecosystem agent.

Handles the FEED, SCRUB, SIPHON, WATER_CHANGE and MIST events, writes
`world.food`, `world.waste`, `world.water`, `world.wetness` and `Fish.decay`
(health and life are core/life.py; this module logs the water of an absence for it),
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
    decompose,
    decay_wetness,
    fish_biomass,
    scrub_algae,
    water_change,
)
from .growth import PRUNE_NITROGEN, grow, leaf_mass
from .particles import MAX_WASTE, ParticleField
from .sprites import Sprites

TURBIDITY_PER_FEED = 0.003   # a pinch (16) clouds by ~0.012 (was 0.01: demo-clock tuning, 2026-12-17)
TURBIDITY_PER_ALGAE = 0.0006   # per unit of scraped algae
TURBIDITY_PER_SCRUB = 0.001    # glass stirred, even when already clean
TURBIDITY_PER_SIPHON = 0.008


class Ecosystem:
    """Update system: particles, water model, dead bodies and land wetness."""

    def __init__(self, world) -> None:
        self.world = world
        ref = None
        if world.tank_id != "freshwater":   # the starting stock of this tank sets the biomass reference
            ref = sum(sp.count * (sp.length_cm * C.PX_PER_CM / 50.0) ** 2 for sp in world.species)
        self.model = WaterModel.build(world.seed, world.tank_id, world.terrain.water_top, ref)
        self.particles = ParticleField(world, self.model)
        self.sprites = Sprites(world.seed, world.terrain, world.tank_id)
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
        events.on(E.PRUNED, self._on_pruned)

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
        water_change(self.world.water, fraction, self.world.room_temperature(), self.model.marine)

    def _on_layout(self, item_id: str) -> None:
        self.sprites.relayout(self.world.terrain)
        self.particles.relayout(self.world)

    def _on_pruned(self, plant_id: str, pos, amount: float) -> None:
        """Cut leaves float away (1-3 pieces) and rot like other plant waste."""
        world = self.world
        plant = world.flora.plants.get(plant_id)
        total = sum(p.height for p in world.flora.plants.values()) or 1.0
        height = plant.height if plant else 100.0
        share = min(1.0, max(0.0, amount) * height / total)   # share of all leaf mass that was cut
        pieces = max(1, min(3, 1 + int(amount * 3.0)))
        pieces = min(pieces, max(0, MAX_WASTE - len(world.waste)))
        for _ in range(pieces):
            self.particles.spawn_waste(world, pos.x + self.particles.rng.uniform(-10.0, 10.0),
                                       pos.y + self.particles.rng.uniform(-4.0, 4.0),
                                       size=self.particles.rng.uniform(2.5, 3.5), kind="plant")
        if pieces:
            self.model.add_rotted_food(PRUNE_NITROGEN * share)

    def _on_mist(self, pos) -> None:
        self.world.wetness = min(1.0, self.world.wetness + 0.35)

    # ------------------------------------------------------------------ update
    def update(self, world, dt: float) -> None:
        if dt <= 0.0:
            return
        dt_min = dt * world.minutes_per_second   # simulated minutes (real time in real mode)
        self.particles.update(world, dt)
        self._sync_heater(world)
        grow(world.flora, dt_min, world.light, world.water.nitrate, world.water.temperature)
        self.model.plant_mass = leaf_mass(world.flora)
        self.model.update(world.water, dt_min, world.light, world.hour,
                          fish_biomass(world.fish), world.sim_minutes)
        world.heater_heating = self.model.heating
        self.model.add_eaten_food(decompose(world.fish, dt_min))
        world.wetness = decay_wetness(world.wetness, dt_min)

    # -------------------------------------------------------- catch-up and saves
    def fast_forward(self, world, minutes: float) -> None:
        """The game was closed for `minutes` simulated minutes: advance the slow processes."""
        minutes = min(float(minutes), C.CATCH_UP_MAX_DAYS * 1440.0)
        if minutes <= 0.0:
            return
        biomass = fish_biomass(world.fish)
        self._sync_heater(world)
        self.model.plant_mass = leaf_mass(world.flora)
        self.model.mulm += decompose(world.fish, minutes)
        world.water_log[:] = self.model.fast_forward(world.water, minutes, world.hour, world.sim_minutes, biomass,
                                      flora=world.flora)
        world.heater_heating = self.model.heating
        self.particles.fast_forward(world, minutes, biomass / self.model.biomass_ref)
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


def build(world) -> Module:
    """Create the ecosystem module for one world."""
    eco = Ecosystem(world)
    return Module(
        systems=[eco],
        layers=[BottomLayer(eco.sprites, eco.particles),
                FoodLayer(eco.sprites, eco.particles)],
    )
