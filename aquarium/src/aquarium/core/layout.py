"""Movable layout of the tank (layout editor, F9). Owned by the orchestrator.

User decision D6 (2026-12-17): free placement inside the water area; the land, its caves and the
waterfall stay fixed. Version 1 moves items **along the sand**: every item has an anchor x on the
floor and follows the substrate profile (y is derived), and can be mirrored (flip). The driftwood
stays attached to the land.

`World.layout` holds the placements; `Terrain` derives its geometry from it (rocks, diver,
wreck box, air outlet). ui emits `MOVE_ITEM` (on drop) or `LAYOUT_RESET`; core validates, updates
the layout, rebuilds the terrain in place and emits `LAYOUT_CHANGED(item_id)`. While dragging, ui
writes `world.drag_preview` so scenery can draw the item at the cursor without a rebuild.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import config as C
from . import marine
from .terrain import CAVES

NAMES = {"stone_big": "big stone", "stone_small": "small stone"}   # for messages


@dataclass
class Placement:
    id: str
    kind: str            # "stone" | "ornament" (diver) | "wreck" | "plant"
    x: float             # anchor x on the sand (screen px); the default is the original layout
    default_x: float
    half_width: float    # footprint half width on the sand (px), for limits and overlap
    flip: bool = False   # mirrored left-right around the anchor
    solid: bool = False  # collides with animals (stones, diver): solid items may not overlap

    @property
    def dx(self) -> float:
        """Shift from the original layout (scenery draws the item's sprite moved by this)."""
        return self.x - self.default_x


def default_placements(tank_id: str = "freshwater") -> list[Placement]:
    """The original layout (what the constants in terrain.py and config.py describe)."""
    if tank_id == "saltwater":
        return [
            Placement("stone_big", "stone", 943.0, 943.0, 64.0, solid=True),
            Placement("stone_small", "stone", 1134.0, 1134.0, 35.0, solid=True),
            *(Placement(pid, "plant", float(x), float(x), float(hw))
              for pid, _, x, hw, _ in marine.PLANTS),
        ]
    x0, _, x1, _ = C.WRECK_BOX
    items = [
        Placement("stone_big", "stone", 943.0, 943.0, 64.0, solid=True),
        Placement("stone_small", "stone", 1134.0, 1134.0, 35.0, solid=True),
        Placement("diver", "ornament", float(C.DIVER_BASE[0]), float(C.DIVER_BASE[0]), 26.0, solid=True),
        Placement("wreck", "wreck", (x0 + x1) / 2, (x0 + x1) / 2, (x1 - x0) / 2),
    ]
    # Plant groups on the sand (plants module draws them; ids must match its placeable groups).
    for pid, x, hw in (("val_a", 728, 40), ("val_b", 884, 40), ("rotala_a", 1076, 26),
                       ("rotala_b", 1164, 30), ("rotala_c", 1268, 22), ("crypt_a", 662, 24),
                       ("crypt_b", 852, 26), ("crypt_c", 1190, 28), ("crypt_d", 1240, 22)):
        items.append(Placement(pid, "plant", float(x), float(x), float(hw)))
    return items


@dataclass
class Layout:
    items: dict[str, Placement] = field(default_factory=lambda: {p.id: p for p in default_placements()})
    tank_id: str = "freshwater"

    def __post_init__(self) -> None:
        if self.tank_id == "saltwater":
            self.items = {p.id: p for p in default_placements(self.tank_id)}

    def get(self, item_id: str) -> Placement:
        return self.items[item_id]

    def limits(self, item_id: str) -> tuple[float, float]:
        """Allowed anchor x range: the whole sand, keeping the footprint inside the glass."""
        p = self.items[item_id]
        hw = p.half_width
        # The original spot is always allowed (rotala_c stands closer to the glass than its width).
        return min(hw + 2.0, p.default_x), max(C.WIDTH - hw - 2.0, p.default_x)

    def problem(self, item_id: str, x: float) -> str | None:
        """Why the item cannot go to x (None = fine). Solid items may not overlap each other
        nor block a cave mouth by the sand."""
        p = self.items.get(item_id)
        if p is None:
            return "unknown item"
        lo, hi = self.limits(item_id)
        if not lo <= x <= hi:
            return "outside the tank"
        if p.solid:
            for cave in CAVES if self.tank_id == "freshwater" else ():
                if any(my > 560 and abs(mx - x) < p.half_width * 0.85 + r for mx, my, r in cave.mouths):
                    return f"it would block the {cave.kind} cave"
            for other in self.items.values():
                if other.id != item_id and other.solid and abs(other.x - x) < (other.half_width + p.half_width) * 0.85:
                    return f"too close to the {NAMES.get(other.id, other.id)}"
        return None

    def move(self, item_id: str, x: float, flip: bool | None = None) -> str | None:
        """Clamp to the limits and move; returns a problem (nothing moved) or None."""
        lo, hi = self.limits(item_id) if item_id in self.items else (0.0, 0.0)
        x = min(max(float(x), lo), hi)
        problem = self.problem(item_id, x)
        if problem:
            return problem
        p = self.items[item_id]
        p.x = x
        if flip is not None:
            p.flip = bool(flip)
        return None

    def reset(self) -> None:
        self.items = {p.id: p for p in default_placements(self.tank_id)}

    def item_at(self, x: float, y: float, terrain) -> Placement | None:
        """The item whose footprint is under a screen point (ui picking): x within the footprint
        and y between the floor and a height that depends on the kind."""
        heights = {"stone": 90.0, "ornament": 110.0, "wreck": 340.0, "plant": 260.0}
        best = None
        for p in self.items.values():
            floor = terrain.substrate_y(p.x)
            if abs(x - p.x) <= p.half_width and floor - heights[p.kind] <= y <= floor + 12:
                # Prefer the smallest footprint (a stone in front of the wreck wins).
                if best is None or p.half_width < best.half_width:
                    best = p
        return best

    # ------------------------------------------------------------------ save
    def to_dict(self) -> dict:
        return {pid: {"x": round(p.x, 1), "flip": p.flip} for pid, p in self.items.items()}

    def load(self, data: dict) -> None:
        for pid, d in (data or {}).items():
            p = self.items.get(pid)
            if p is None or not isinstance(d, dict):
                continue
            try:
                lo, hi = self.limits(pid)
                p.x = min(max(float(d.get("x", p.x)), lo), hi)
                p.flip = bool(d.get("flip", p.flip))
            except (TypeError, ValueError):
                continue
