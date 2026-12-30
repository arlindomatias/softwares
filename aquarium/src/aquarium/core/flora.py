"""Growth state of the plant groups on the sand (F12). Owned by the orchestrator.

Every placeable plant group (same ids as `core/layout.py`) has a `growth` factor: 1.0 is the
original artwork, `GROWTH_MIN` a hard cut, `GROWTH_MAX` fully overgrown. `ecosystem` raises it
slowly (light, nitrate, temperature); core lowers it when the player prunes (`PRUNE` event).
`scenery` draws the group at its growth.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import marine

GROWTH_MIN = 0.35
GROWTH_MAX = 1.30
PRUNE_REACH = 12.0       # px around the footprint that still count as a hit
MIN_CUT = 0.04           # smaller cuts are ignored


@dataclass
class Plant:
    id: str
    kind: str            # "vallisneria" | "rotala" | "crypt"
    height: float        # px above the sand at growth 1.0
    growth: float = 1.0  # written by ecosystem (growing) and core (pruning, loading)

    @property
    def height_now(self) -> float:
        return self.height * self.growth


def default_plants() -> dict[str, Plant]:
    rows = (("val_a", "vallisneria", 470), ("val_b", "vallisneria", 470), ("rotala_a", "rotala", 150),
            ("rotala_b", "rotala", 335), ("rotala_c", "rotala", 215), ("crypt_a", "crypt", 48),
            ("crypt_b", "crypt", 54), ("crypt_c", "crypt", 58), ("crypt_d", "crypt", 44))
    return {pid: Plant(pid, kind, float(h)) for pid, kind, h in rows}


@dataclass
class Flora:
    plants: dict[str, Plant] = field(default_factory=default_plants)
    tank_id: str = "freshwater"

    def __post_init__(self) -> None:
        if self.tank_id == "saltwater":
            self.plants = {pid: Plant(pid, kind, float(height))
                           for pid, kind, _, _, height in marine.PLANTS}

    def plant_at(self, x: float, y: float, world) -> Plant | None:
        """The plant group under a tank point (the narrowest one when several overlap)."""
        best, best_w = None, 0.0
        for p in self.plants.values():
            item = world.layout.get(p.id)
            floor = world.terrain.substrate_y(item.x)
            if abs(x - item.x) <= item.half_width + PRUNE_REACH and floor - p.height_now - 6 <= y <= floor:
                if best is None or item.half_width < best_w:
                    best, best_w = p, item.half_width
        return best

    def prune(self, x: float, y: float, world) -> tuple[Plant, float] | None:
        """Cut the group under the point at height y. Returns (plant, growth removed) or None."""
        p = self.plant_at(x, y, world)
        if p is None:
            return None
        floor = world.terrain.substrate_y(world.layout.get(p.id).x)
        cut = max(GROWTH_MIN, (floor - y) / p.height)
        removed = p.growth - cut
        if removed < MIN_CUT:
            return None
        p.growth = cut
        return p, removed

    # ------------------------------------------------------------------ save
    def to_dict(self) -> dict:
        return {pid: round(p.growth, 5) for pid, p in self.plants.items()}

    def load(self, data: dict) -> None:
        for pid, value in (data or {}).items():
            if pid in self.plants:
                try:
                    self.plants[pid].growth = min(GROWTH_MAX, max(GROWTH_MIN, float(value)))
                except (TypeError, ValueError):
                    continue
