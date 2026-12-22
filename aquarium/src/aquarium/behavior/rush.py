"""Turn taking at the food: who darts at which flake, and where the others wait."""

from __future__ import annotations

from ..core.terrain import Terrain
from ..core.world import Fish, Food
from .mind import Mind

EVERY = 0.12                # s between hand-outs
PATIENCE = 2.5              # s a turn lasts if the flake is not reached
CHOICES = 16                # nearest flakes a waiting fish considers
ROOM_X = 1.0                # room between two darting bodies, in mean body lengths
ROOM_Y = 1.8                # and in mean body heights
HUNGER_HEAD_START = 3.0     # s of queueing that full starvation is worth


class Rush:
    """One flake per fish, and only flakes whose takers would not pile into each other."""

    def __init__(self) -> None:
        #: fish id -> (flake, body x, body y, length, height, expires)
        self.turns: dict[int, tuple] = {}
        #: (fish, mind, flakes it can see) of everyone who came for food this frame
        self.queue: list[tuple[Fish, Mind, list[Food]]] = []
        self.next_at = 0.0

    def join(self, f: Fish, m: Mind, foods: list[Food]) -> Food | None:
        """Ask for food; returns the flake of this fish's turn, or None while it waits."""
        self.queue.append((f, m, foods))
        turn = self.turns.get(f.id)
        return turn[0] if turn is not None and not turn[0].eaten else None

    def assign(self, now: float, terrain: Terrain) -> None:
        """Hand out free flakes to those who asked last frame, longest waiting first."""
        if now < self.next_at:
            self.queue = []
            return
        self.next_at = now + EVERY
        queue, self.queue = self.queue, []
        asking = {f.id for f, _, _ in queue}
        self.turns = {i: t for i, t in self.turns.items()
                      if i in asking and not t[0].eaten and now < t[5]}
        waiting = [q for q in queue if q[0].id not in self.turns and now >= q[1].bite_at]
        if not waiting:
            return
        waiting.sort(key=lambda q: q[1].queued_at - q[0].hunger * HUNGER_HEAD_START)
        taken = {id(t[0]) for t in self.turns.values()}
        top = terrain.water_top
        for f, m, foods in waiting:
            px, py = f.pos.x, f.pos.y
            near = sorted((x for x in foods if not x.eaten and id(x) not in taken),
                          key=lambda x: (x.pos.x - px) ** 2 + (x.pos.y - py) ** 2)
            height = m.half_h * 2.0
            for food in near[:CHOICES]:
                gx = food.pos.x - (m.length * 0.5 if food.pos.x >= px else -m.length * 0.5)
                gy = max(food.pos.y, top + m.half_h + 1.5)
                for _, x, y, length, h, _ in self.turns.values():
                    rx = ROOM_X * 0.5 * (m.length + length)
                    ry = ROOM_Y * 0.5 * (height + h)
                    if ((gx - x) / rx) ** 2 + ((gy - y) / ry) ** 2 < 1.0:
                        break
                else:
                    self.turns[f.id] = (food, gx, gy, m.length, height, now + PATIENCE)
                    taken.add(id(food))
                    m.queued_at = now
                    break
