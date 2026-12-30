"""Coins, shop catalogue, buying and selling, care rewards. Owned by the orchestrator.

User decisions (D4, 2026-12-17): coins come from daily care (feeding on time, cleaning, water
changes), a daily bonus for clean water and healthy animals, selling animals back to the shop
(grown fry, later), and a starting amount.

Flow: ui emits `BUY(item_id, n)` / `SELL(fish_id)`; core checks and applies them here, then
emits `COINS(delta, balance, reason)` for every change (ui shows a toast, audio a coin sound) or
`SHOP_REFUSED(item_id, reason)` with a short human-readable reason.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import config as C
from . import events as E
from .species import TANK_SPECIES, Species

# ---------------------------------------------------------------- catalogue
SELL_FRACTION = 0.5          # the shop buys animals back at half price
MAX_ANIMALS = 90             # whole-tank stocking limit (bioload of ~150 L, small species)
MAX_PER_SPECIES = {          # social / territorial limits for one tank this size
    "betta": 1,              # one male only
    "ramirezi": 2,           # one pair
    "honey_gourami": 4,
    "dart_frog": 3,          # small land area
    "red_devil_crab": 4,
    "ocellaris_clownfish": 2,
    "royal_gramma": 1,
    "firefish": 2,
    "banggai_cardinal": 6,
    "cleaner_shrimp": 4,
    "blue_tang": 1,          # needs a lot of room
    "red_starfish": 3,
}
GROUP_MIN = {                # shown as advice in the shop: schooling fish want company
    "neon_tetra": 6, "harlequin_rasbora": 6, "pencilfish": 5, "panda_cory": 4, "otocinclus": 3,
    "glass_catfish": 5, "goldstripe_rasbora": 6, "java_loach": 4,
}


@dataclass(frozen=True)
class ShopItem:
    id: str                  # species id for animals
    kind: str                # "animal" (plants and ornaments: later, with the layout editor)
    name: str
    price: int
    species: Species | None
    max_in_tank: int


def catalogue(tank_id: str = "freshwater") -> list[ShopItem]:
    """Everything the shop sells, in display order."""
    return [ShopItem(sp.id, "animal", sp.common_name, sp.price, sp,
                     MAX_PER_SPECIES.get(sp.id, MAX_ANIMALS))
            for sp in TANK_SPECIES[tank_id] if sp.price > 0]


CATALOGUE = {item.id: item for tank in TANK_SPECIES for item in catalogue(tank)}

# ---------------------------------------------------------------- rewards
REWARD_FEED = 1              # feeding hungry animals (mean hunger above FEED_HUNGRY)
FEED_HUNGRY = 0.35
REWARD_CLEAN = 1             # siphoning waste or scrubbing algae that is really there
REWARD_WATER_CHANGE = 3
DAILY_CAP = {"feed": 3, "clean": 4, "water_change": 1}   # rewards per tank day and kind
DAILY_BONUS = 5              # once per day: clean water and healthy animals
DAILY_BONUS_HOUR = 20.0      # paid when the tank clock passes 20:00 while the game is open


def stock_problems(world, item: ShopItem, n: int) -> str | None:
    """Why `n` of `item` cannot go into the tank now (None = fine)."""
    if item.species.tank_id != world.tank_id:
        return f"requires {item.species.tank_id}"
    alive = [f for f in world.fish if f.alive]
    have = sum(1 for f in alive if f.species.id == item.id)
    if have + n > item.max_in_tank:
        return f"at most {item.max_in_tank} {item.name} in this tank"
    if len(alive) + n > MAX_ANIMALS:
        return "the tank is fully stocked"
    return None


def sell_value(fish) -> int:
    return max(1, int(fish.species.price * SELL_FRACTION))


def sell_problem(fish) -> str | None:
    """Why the shop does not take this animal, as "the shop only takes ..." (None = it does)."""
    if not fish.alive:
        return "live animals"
    if fish.stage == "young":
        return "grown animals"
    if fish.sick:
        return "healthy animals"
    return None


def temperature_warning(world, sp: Species) -> str | None:
    """Advice shown in the shop when the thermostat does not suit the species (outside it they weaken)."""
    lo, hi = sp.temp_range
    t = world.heater_setpoint if world.heater_on else world.room_temperature()
    if t < lo:
        return f"likes {lo:.0f}-{hi:.0f} °C (tank {t:.1f} °C)"
    if t > hi:
        return f"likes {lo:.0f}-{hi:.0f} °C (tank {t:.1f} °C)"
    return None


class Economy:
    """Core system: handles BUY / SELL and pays care rewards. State is saved in `save_state`."""

    def __init__(self, world) -> None:
        self.world = world
        self.day = world.day
        self.counts: dict[str, int] = {}     # rewards paid today, by kind
        self.bonus_paid_day = -1
        ev = world.events
        ev.on(E.BUY, self._on_buy)
        ev.on(E.SELL, self._on_sell)
        ev.on(E.FEED, self._on_feed)
        ev.on(E.SIPHON, self._on_clean)
        ev.on(E.SCRUB, self._on_clean)
        ev.on(E.WATER_CHANGE, self._on_water_change)

    # ------------------------------------------------------------- coins
    def pay(self, delta: int, reason: str) -> None:
        w = self.world
        w.coins = max(0, w.coins + int(delta))
        w.events.emit(E.COINS, delta=int(delta), balance=w.coins, reason=reason)

    def _reward(self, kind: str, amount: int, reason: str) -> None:
        self._roll_day()
        if self.world.frozen or self.counts.get(kind, 0) >= DAILY_CAP[kind]:
            return
        self.counts[kind] = self.counts.get(kind, 0) + 1
        self.pay(amount, reason)

    def _roll_day(self) -> None:
        if self.world.day != self.day:
            self.day = self.world.day
            self.counts = {}

    # ------------------------------------------------------------- shop
    def _on_buy(self, item_id: str, n: int = 1) -> None:
        w = self.world
        item = CATALOGUE.get(item_id)
        n = max(1, int(n))
        if item is None:
            w.events.emit(E.SHOP_REFUSED, item_id=item_id, reason="not sold here")
            return
        cost = item.price * n
        if cost > w.coins:
            w.events.emit(E.SHOP_REFUSED, item_id=item_id, reason=f"needs {cost} coins")
            return
        problem = stock_problems(w, item, n)
        if problem:
            w.events.emit(E.SHOP_REFUSED, item_id=item_id, reason=problem)
            return
        for _ in range(n):
            w.add_animal(item.id, reason="shop")
        self.pay(-cost, f"bought {n} {item.name}")

    def _on_sell(self, fish_id: int) -> None:
        w = self.world
        fish = next((f for f in w.fish if f.id == fish_id), None)
        if fish is None:
            return
        if not fish.alive:
            w.events.emit(E.SHOP_REFUSED, item_id=fish.species.id, reason="the shop only takes live animals")
            return
        problem = sell_problem(fish)
        if problem:
            w.events.emit(E.SHOP_REFUSED, item_id=fish.species.id, reason=f"the shop only takes {problem}")
            return
        value = sell_value(fish)
        w.remove_animal(fish, reason="sold")
        self.pay(value, f"sold a {fish.species.common_name}")

    # ------------------------------------------------------------- care rewards
    def _on_feed(self, pos=None, amount: int = 1) -> None:
        alive = [f for f in self.world.fish if f.alive and f.species.habitat == "water"]
        if alive and sum(f.hunger for f in alive) / len(alive) >= FEED_HUNGRY:
            self._reward("feed", REWARD_FEED, "fed hungry fish")

    def _on_clean(self, pos=None, radius: float = 0.0) -> None:
        w = self.world
        r2 = (max(radius, 20.0) * 1.5) ** 2
        dirty = any((p.pos - pos).length_squared() <= r2 for p in w.waste) if pos is not None else False
        if not dirty and pos is not None:                  # a dead animal (core/life.py removes it after this)
            dirty = any(not f.alive and (f.pos - pos).length_squared() <= r2 for f in w.fish)
        if not dirty and pos is not None:
            cs = C.ALGAE_CELL
            row, col = int(pos.y // cs), int(pos.x // cs)
            g = w.water.glass_algae
            if 0 <= row < g.shape[0] and 0 <= col < g.shape[1]:
                dirty = g[max(0, row - 2):row + 3, max(0, col - 2):col + 3].max() > 0.15
        if dirty:
            self._reward("clean", REWARD_CLEAN, "cleaned the tank")

    def _on_water_change(self, fraction: float = 0.25) -> None:
        if fraction >= 0.1:
            self._reward("water_change", REWARD_WATER_CHANGE, "water change")

    # ------------------------------------------------------------- daily bonus
    def update(self, world, dt: float) -> None:
        self._roll_day()
        if world.frozen or self.bonus_paid_day == world.day or world.hour < DAILY_BONUS_HOUR:
            return
        self.bonus_paid_day = world.day
        if daily_bonus_ok(world):
            self.pay(DAILY_BONUS, "clean water and healthy animals today")

    def fast_forward(self, world, minutes: float) -> None:
        """Nobody cared for the tank while the game was closed: no rewards for those days."""
        self.day = world.day
        self.counts = {}
        if world.hour >= DAILY_BONUS_HOUR:
            self.bonus_paid_day = world.day

    def save_state(self, world) -> dict:
        return {"day": self.day, "counts": dict(self.counts), "bonus_paid_day": self.bonus_paid_day}

    def load_state(self, world, state: dict) -> None:
        try:
            self.day = int(state.get("day", self.day))
            self.counts = {str(k): int(v) for k, v in dict(state.get("counts", {})).items()}
            self.bonus_paid_day = int(state.get("bonus_paid_day", -1))
        except (TypeError, ValueError):
            pass


def daily_bonus_ok(world) -> bool:
    w = world.water
    alive = [f for f in world.fish if f.alive]
    healthy = all(f.health > 0.7 for f in alive) if alive else False
    return w.ammonia < 0.25 and w.nitrite < 0.25 and w.turbidity < 0.2 and healthy
