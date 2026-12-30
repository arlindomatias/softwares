"""Event bus: how modules talk without importing each other. Owned by the orchestrator.

Handlers run immediately inside `emit`. Every event name and its payload is
listed here; do not invent new events without adding them to this file.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Callable

# name                 payload (keyword arguments)                   emitted by -> handled by
FEED = "feed"              # pos: Vector2, amount: int (flakes)        ui -> ecosystem, behavior, audio
TAP_GLASS = "tap_glass"    # pos: Vector2, strength: float 0..1        ui -> behavior, audio
SCRUB = "scrub"            # pos: Vector2, radius: float               ui -> ecosystem, audio
SIPHON = "siphon"          # pos: Vector2, radius: float               ui -> ecosystem, render, audio
WATER_CHANGE = "water_change"  # fraction: float 0..1                  ui -> ecosystem, render, audio
MIST = "mist"              # pos: Vector2                              ui -> scenery, render, audio
LIGHTS = "lights"          # on: bool | None (None = back to schedule) ui -> core, audio
FREEZE = "freeze"          # on: bool | None (None = toggle)            ui -> core (core sets world.frozen), audio
FULLSCREEN = "fullscreen"  # on: bool | None (None = toggle)            ui -> core (core also handles F11, Alt+Enter)
SWITCH_TANK = "switch_tank"  # tank_id: str | None (toggle)              ui -> core, between frames
ANIMAL_ADDED = "animal_added"      # fish_id: int, species_id: str, reason: str ("shop" | "stock" | "born")   core -> all
ANIMAL_REMOVED = "animal_removed"  # fish_id: int, species_id: str, reason: str ("sold" | "removed" | "siphoned") core -> all
ANIMAL_DIED = "animal_died"        # fish_id: int, species_id: str, cause: str ("water" | "temperature" | "hunger" | "old age"); the body stays  core -> all
EGGS = "eggs"              # fish_id: int (the mother), species_id: str, n: int   core -> ui, audio (ANIMAL_ADDED "born" follows)
BUY = "buy"                # item_id: str, n: int                      ui -> core (economy checks coins and limits)
SELL = "sell"              # fish_id: int                              ui -> core (economy)
COINS = "coins"            # delta: int, balance: int, reason: str     core -> ui (toast), audio (coin sound)
SHOP_REFUSED = "shop_refused"  # item_id: str, reason: str (human readable)  core -> ui
MOVE_ITEM = "move_item"    # item_id: str, x: float, flip: bool | None   ui -> core (validates, rebuilds terrain)
LAYOUT_RESET = "layout_reset"  # (no payload)                           ui -> core (back to the original layout)
LAYOUT_CHANGED = "layout_changed"  # item_id: str ("*" = all)            core -> all (terrain already rebuilt)
LAYOUT_REFUSED = "layout_refused"  # item_id: str, reason: str           core -> ui
PRUNE = "prune"            # pos: Vector2 (tank coordinates)            ui -> core (cuts the plant group there at that height)
PRUNED = "pruned"          # plant_id: str, pos: Vector2, amount: float (growth removed)  core -> scenery, ecosystem, ui, audio
PHOTO = "photo"            # (no payload)                              ui -> core (saves the view without ui), audio (shutter)
STREAM = "stream"          # on: bool: start / stop the live stream   ui (after the player confirms) -> core
PHOTO_SAVED = "photo_saved"  # path: str ("" = could not save)         core -> ui (toast)
FOOD_EATEN = "food_eaten"  # pos: Vector2, fish_id: int                behavior -> audio
STARTLED = "startled"      # pos: Vector2, fish_id: int                behavior -> audio
SURFACE_GULP = "surface_gulp"  # pos: Vector2                          behavior -> render, audio
SPLASH = "splash"          # pos: Vector2, size: float (radius in px, ~2 drop .. 12 big)  ecosystem/render -> render, audio

ALL = {FEED, TAP_GLASS, SCRUB, SIPHON, WATER_CHANGE, MIST, LIGHTS, FREEZE, FULLSCREEN, SWITCH_TANK,
       ANIMAL_ADDED, ANIMAL_REMOVED, ANIMAL_DIED, EGGS, BUY, SELL, COINS, SHOP_REFUSED,
       MOVE_ITEM, LAYOUT_RESET, LAYOUT_CHANGED, LAYOUT_REFUSED, PRUNE, PRUNED, PHOTO, PHOTO_SAVED, STREAM,
       FOOD_EATEN, STARTLED, SURFACE_GULP, SPLASH}


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[str, list[Callable[..., Any]]] = defaultdict(list)
        self.log: list[tuple[float, str]] = []  # (world time, name), for tests and debugging
        self.clock: Callable[[], float] = lambda: 0.0

    def on(self, name: str, handler: Callable[..., Any]) -> None:
        if name not in ALL:
            raise ValueError(f"unknown event {name!r}; add it to core/events.py")
        self._handlers[name].append(handler)

    def emit(self, name: str, **payload: Any) -> None:
        if name not in ALL:
            raise ValueError(f"unknown event {name!r}; add it to core/events.py")
        self.log.append((self.clock(), name))
        if len(self.log) > 1000:
            del self.log[:500]
        for handler in list(self._handlers[name]):
            handler(**payload)
