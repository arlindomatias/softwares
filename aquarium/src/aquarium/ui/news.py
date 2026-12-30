"""Toasts about the life of the tank: eggs, births and deaths, grouped so a brood or a long absence is one message."""

from __future__ import annotations

from aquarium.core import events as E
from aquarium.core import life
from aquarium.core.species import SPECIES_BY_ID

NAMES = {sid: sp.common_name for sid, sp in SPECIES_BY_ID.items()}
CAUSES = {"water": "poor water quality", "temperature": "wrong temperature", "hunger": "starvation",
          "old age": "old age"}
GROUP_WINDOW = 0.35        # s: events within this window of the first one share a toast
AWAY_WINDOW = 4.0          # s: events in the first seconds after the start happened while the game was closed


def name_of(species_id: str) -> str:
    return NAMES.get(species_id, species_id.replace("_", " ").capitalize())


class LifeNews:
    """Collects ANIMAL_DIED / ANIMAL_ADDED(born) / EGGS and turns them into a few toasts."""

    def __init__(self, world, toasts) -> None:
        self.toasts = toasts
        self.now = 0.0
        self.born: dict[str, int] = {}
        self.died: list[tuple[str, str]] = []
        self.first: dict[str, float] = {}
        world.events.on(E.EGGS, self._on_eggs)
        world.events.on(E.ANIMAL_ADDED, self._on_added)
        world.events.on(E.ANIMAL_DIED, self._on_died)

    def _stamp(self, kind: str) -> None:
        self.first.setdefault(kind, self.now)

    def _on_eggs(self, fish_id: int, species_id: str, n: int) -> None:
        if self.now == 0.0:      # caught up before the first frame: the births tell the story
            return
        name = name_of(species_id)
        text = f"{name} is carrying eggs" if life.spec(species_id).carries else f"{name} spawned"
        self.toasts.add(text, self.now, "eggs")

    def _on_added(self, fish_id: int, species_id: str, reason: str) -> None:
        if reason == "born":
            self.born[species_id] = self.born.get(species_id, 0) + 1
            self._stamp("born")

    def _on_died(self, fish_id: int, species_id: str, cause: str) -> None:
        self.died.append((species_id, cause))
        self._stamp("died")

    def update(self, now: float) -> None:
        self.now = now
        if "born" in self.first and now - self.first["born"] >= GROUP_WINDOW:
            self._flush_born(self.first.pop("born") < AWAY_WINDOW)
        if "died" in self.first and now - self.first["died"] >= GROUP_WINDOW:
            self._flush_died(self.first.pop("died") < AWAY_WINDOW)

    def _flush_born(self, away: bool) -> None:
        born, self.born = self.born, {}
        total = sum(born.values())
        if away and total > 1:
            text = f"{total} animals were born while you were away"
        elif len(born) == 1:
            (sid, n), = born.items()
            text = f"New brood: {n} {name_of(sid)}"
        else:
            text = f"New brood: {total} young animals"
        self.toasts.add(text, self.now, "born")

    def _flush_died(self, away: bool) -> None:
        died, self.died = self.died, []
        if len(died) == 1:
            sid, cause = died[0]
            text = f"{name_of(sid)} died: {CAUSES.get(cause, cause)}"
            if away:
                text += " (while you were away)"
        elif away:
            text = f"{len(died)} animals died while you were away"
        else:
            causes: dict[str, int] = {}
            for _, cause in died:
                causes[cause] = causes.get(cause, 0) + 1
            detail = ", ".join(f"{n} {CAUSES.get(c, c)}" for c, n in causes.items())
            text = f"{len(died)} animals died ({detail})"
        self.toasts.add(text, self.now, "died")
