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
ANIMAL_ADDED = "animal_added"      # fish_id: int, species_id: str, reason: str ("shop" | "stock" | "born")   core -> all
ANIMAL_REMOVED = "animal_removed"  # fish_id: int, species_id: str, reason: str ("sold" | "removed" | "died") core -> all
BUY = "buy"                # item_id: str, n: int                      ui -> core (economy checks coins and limits)
SELL = "sell"              # fish_id: int                              ui -> core (economy)
COINS = "coins"            # delta: int, balance: int, reason: str     core -> ui (toast), audio (coin sound)
SHOP_REFUSED = "shop_refused"  # item_id: str, reason: str (human readable)  core -> ui
MOVE_ITEM = "move_item"    # item_id: str, x: float, flip: bool | None   ui -> core (validates, rebuilds terrain)
LAYOUT_RESET = "layout_reset"  # (no payload)                           ui -> core (back to the original layout)
LAYOUT_CHANGED = "layout_changed"  # item_id: str ("*" = all)            core -> all (terrain already rebuilt)
LAYOUT_REFUSED = "layout_refused"  # item_id: str, reason: str           core -> ui
FOOD_EATEN = "food_eaten"  # pos: Vector2, fish_id: int                behavior -> audio
STARTLED = "startled"      # pos: Vector2, fish_id: int                behavior -> audio
SURFACE_GULP = "surface_gulp"  # pos: Vector2                          behavior -> render, audio
SPLASH = "splash"          # pos: Vector2, size: float (radius in px, ~2 drop .. 12 big)  ecosystem/render -> render, audio

ALL = {FEED, TAP_GLASS, SCRUB, SIPHON, WATER_CHANGE, MIST, LIGHTS, FREEZE, FULLSCREEN,
       ANIMAL_ADDED, ANIMAL_REMOVED, BUY, SELL, COINS, SHOP_REFUSED,
       MOVE_ITEM, LAYOUT_RESET, LAYOUT_CHANGED, LAYOUT_REFUSED, FOOD_EATEN, STARTLED, SURFACE_GULP, SPLASH}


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
