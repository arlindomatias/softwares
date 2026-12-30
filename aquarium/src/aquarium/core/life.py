"""Health, ageing, reproduction and death of the animals (F2, F3, D1). Owned by the orchestrator.

Time: ages are in *biological days*. Animals age as in reality (user decision, 2026-12-18): one tank day is
one day of life (`LIFE_SPEED` 1), so growing up takes months and a full life years. Everything runs on simulated minutes: nothing
changes while the tank is frozen, and an absence is caught up in coarse steps.

Per animal (`world.Fish`): `age`, `sex`, `energy` (1 well fed .. 0 starved to death), `health`, `breed`
(progress 0..1 toward the next brood, or of the incubation while `eggs` > 0), `eggs`.

`Life` is the only writer of those fields and of `alive`. Others read `fish.stage`, `fish.growth`,
`fish.sick` and the events ANIMAL_DIED, EGGS and ANIMAL_ADDED(reason="born").
"""

from __future__ import annotations

import random
from dataclasses import dataclass

import pygame

from . import config as C
from . import events as E

MIN_PER_DAY = 1440.0
LIFE_SPEED = 1.0             # biological days per tank day
BIRTH_SIZE = 0.22            # body length at birth, fraction of the adult
OLD_FRACTION = 0.85          # of the life span: "old" from here on
SICK = 0.5                   # health below this shows (clamped fins, pale, slow)

# Health, in tank days
STRESS_DAYS = 4.0            # stress 1.0 kills a healthy animal in this time
RECOVER_DAYS = 3.0           # from 0 to full health without stress
STRESS_MAX = 4.0
OLD_AGE_STRESS = 0.6
# Food reserves, in tank days. Hunger goes 0 -> 1 in 3 days; only then the reserves are used.
HUNGRY = 0.9
FED = 0.7
STARVE_DAYS = 17.0           # reserves of a well fed adult
REFILL_DAYS = 2.0
WEAK = 0.65                  # energy below this harms the health

MAX_BREEDING = 80            # no more births when the whole tank holds this many animals
STEP_SECONDS = 0.5           # update interval while playing
ABSENCE_STEP = 120.0         # minutes


@dataclass(frozen=True)
class LifeSpec:
    lifespan: float                    # biological days
    mature: float                      # biological days to adult size
    brood: tuple[int, int] = (0, 0)    # surviving young per brood; (0, 0) = does not breed in this tank
    interval: float = 120.0            # biological days of good conditions between broods of one female
    incubation: float = 6.0            # biological days from eggs to free-swimming young
    cap: int = 0                       # births stop when the species reaches this number
    carries: bool = False              # the female carries the eggs (shrimp, crab): drawn on her


# Broods are the few young that survive in a community tank. Species that do not breed in a small freshwater
# tank have no brood: Amano shrimp and nerites need brackish water for the larvae, the Java loach and the
# glass catfish hardly ever spawn in captivity, and the betta is a single male.
LIFE: dict[str, LifeSpec] = {
    "neon_tetra": LifeSpec(1800, 130, (1, 3), 150, 6, 22),
    "harlequin_rasbora": LifeSpec(1900, 140, (1, 3), 150, 6, 16),
    "panda_cory": LifeSpec(2600, 150, (1, 2), 170, 8, 10),
    "otocinclus": LifeSpec(1800, 150, (1, 2), 200, 8, 7),
    "honey_gourami": LifeSpec(1800, 130, (1, 3), 160, 6, 6),
    "cherry_shrimp": LifeSpec(560, 75, (2, 4), 45, 30, 26, carries=True),
    "nerite_snail": LifeSpec(1000, 200),
    "betta": LifeSpec(1200, 130),
    "ramirezi": LifeSpec(1100, 140, (1, 3), 150, 8, 6),
    "pencilfish": LifeSpec(1700, 130, (1, 3), 150, 6, 14),
    "red_devil_crab": LifeSpec(1100, 150, (1, 2), 170, 40, 5, carries=True),
    "dart_frog": LifeSpec(3600, 220, (1, 1), 220, 60, 4),
    "amano_shrimp": LifeSpec(1000, 120),
    "java_loach": LifeSpec(2400, 160),
    "glass_catfish": LifeSpec(2500, 170),
    "goldstripe_rasbora": LifeSpec(1600, 130, (1, 3), 150, 6, 14),
    "ocellaris_clownfish": LifeSpec(3650, 365),
    "royal_gramma": LifeSpec(2200, 240),
    "firefish": LifeSpec(1800, 240),
    "banggai_cardinal": LifeSpec(1800, 300, (1, 2), 150, 25, 6),
    "cleaner_shrimp": LifeSpec(1000, 150),
    "trochus_snail": LifeSpec(1500, 180),
    "blue_tang": LifeSpec(7000, 500),
    "red_starfish": LifeSpec(2600, 300),
}
DEFAULT = LifeSpec(1500, 130)


def spec(species_id: str) -> LifeSpec:
    return LIFE.get(species_id, DEFAULT)


def breeds(species_id: str) -> bool:
    return spec(species_id).brood[1] > 0


# ------------------------------------------------------------------ per animal
def individual(seed: int, fish_id: int) -> random.Random:
    """Stable random numbers of one animal (sex, starting age): never touches `world.rng`."""
    return random.Random(f"{seed}/{fish_id}")


def lifespan(fish) -> float:
    """Life span of this individual (+-15 %), biological days."""
    return spec(fish.species.id).lifespan * (0.85 + 0.3 * ((fish.id * 0.6180339887) % 1.0))


def start_traits(species_id: str, seed: int, fish_id: int) -> tuple[float, str]:
    """Age and sex of an animal that does not come from a brood (starting stock, shop, old saves)."""
    sp, r = spec(species_id), individual(seed, fish_id)
    age = r.uniform(sp.mature * 1.05, max(sp.mature * 1.2, sp.lifespan * 0.35))
    sex = "m" if species_id == "betta" else ("f" if r.random() < 0.5 else "m")
    return age, sex


def growth(species_id: str, age: float) -> float:
    """Body length relative to the adult: BIRTH_SIZE at birth, 1 when mature."""
    t = min(1.0, max(0.0, age) / spec(species_id).mature)
    return BIRTH_SIZE + (1.0 - BIRTH_SIZE) * (1.0 - (1.0 - t) ** 1.6)


def stage(fish) -> str:
    """"young" (growing), "adult" or "old"."""
    if fish.age < spec(fish.species.id).mature:
        return "young"
    return "old" if fish.age > lifespan(fish) * OLD_FRACTION else "adult"


def age_text(fish) -> str:
    """Age in words: "12 days", "8 months", "2.5 years"."""
    days = int(fish.age)
    if days < 60:
        return f"{days} day" + ("" if days == 1 else "s")
    if days < 730:
        return f"{int(days / 30.44)} months"
    return f"{days / 365.25:.1f} years"


# ------------------------------------------------------------------ conditions
def toxicity(water) -> float:
    """Harm of the water chemistry, 0 = fine, 1 = kills in STRESS_DAYS."""
    over = max(0.0, water.ammonia / 0.25 - 1.0) + max(0.0, water.nitrite / 0.25 - 1.0)
    return min(3.0, over + 0.5 * max(0.0, water.nitrate / 60.0 - 1.0))


def stress_of(fish, tox: float, temperature: float) -> dict[str, float]:
    """Stress by cause ("water", "temperature", "hunger", "old age")."""
    out = {"water": 0.0, "temperature": 0.0}
    if fish.species.habitat == "water":                # land animals breathe air at room temperature
        lo, hi = fish.species.temp_range
        off = max(lo - temperature, temperature - hi, 0.0)
        out["water"] = tox
        out["temperature"] = min(2.0, max(0.0, off - 1.0) / 4.0)
    out["hunger"] = 1.2 * max(0.0, WEAK - fish.energy) / WEAK
    out["old age"] = OLD_AGE_STRESS if fish.age > lifespan(fish) else 0.0
    return out


class Life:
    """Core system: ages, feeds on reserves, heals, breeds and kills. Listens to SIPHON (removes bodies)."""

    def __init__(self, world) -> None:
        self.world = world
        self.rng = random.Random(world.seed + 9157)
        self._wait = 0.0
        self._minutes = 0.0
        self._hunger0: dict[int, float] = {}
        world.events.on(E.SIPHON, self._on_siphon)

    # -------------------------------------------------------------- playing
    def update(self, world, dt: float) -> None:
        self._minutes += world.sim_dt_minutes
        self._wait += dt
        if self._wait < STEP_SECONDS or self._minutes <= 0.0:
            return
        minutes, self._wait, self._minutes = self._minutes, 0.0, 0.0
        self.step(minutes, toxicity(world.water), world.water.temperature)

    def step(self, minutes: float, tox: float, temperature: float, hunger=None) -> None:
        """Advance every living animal. `hunger`: function fish -> hunger (default: its current one)."""
        days = minutes / MIN_PER_DAY
        world = self.world
        living = [f for f in world.fish if f.alive]
        males = {f.species.id for f in living if f.sex == "m" and stage(f) != "young" and f.health > 0.6}
        count: dict[str, int] = {}
        for f in living:
            count[f.species.id] = count.get(f.species.id, 0) + 1
        for f in living:
            h = f.hunger if hunger is None else hunger(f)
            f.age += days * LIFE_SPEED
            if h > HUNGRY:
                f.energy = max(0.0, f.energy - days / STARVE_DAYS)
            elif h < FED:
                f.energy = min(1.0, f.energy + days / REFILL_DAYS)
            causes = stress_of(f, tox, temperature)
            s = min(STRESS_MAX, sum(causes.values()))
            if s > 0.02:
                f.health = max(0.0, f.health - s * days / STRESS_DAYS)
            else:
                f.health = min(1.0, f.health + days / RECOVER_DAYS)
            if f.energy <= 0.0:
                f.health = 0.0
            if f.health <= 0.0:
                self._die(f, max(causes, key=causes.get))
                count[f.species.id] -= 1
                continue
            self._breed(f, days, s, males, count)

    def _die(self, f, cause: str) -> None:
        f.alive, f.state, f.health, f.eggs = False, "dead", 0.0, 0
        self.world.events.emit(E.ANIMAL_DIED, fish_id=f.id, species_id=f.species.id, cause=cause)

    def _breed(self, f, days: float, stress: float, males: set[str], count: dict[str, int]) -> None:
        sid = f.species.id
        sp = spec(sid)
        if sp.brood[1] <= 0 or f.sex != "f" or f.age < sp.mature:
            return
        bio = days * LIFE_SPEED
        if f.eggs > 0:
            f.breed += bio / sp.incubation
            if f.breed >= 1.0:
                self._hatch(f, sp, count)
            return
        good = stress <= 0.02 and f.health > 0.8 and f.energy > 0.8 and stage(f) == "adult"
        if not good:
            return
        room = 1.0 - count[sid] / max(1, sp.cap)         # slower in a crowded tank
        if room <= 0.0:
            return
        f.breed = min(1.0, f.breed + bio / sp.interval * (0.35 + 0.65 * room))
        if f.breed >= 1.0 and sid in males and sum(count.values()) < MAX_BREEDING:
            f.eggs, f.breed = self.rng.randint(*sp.brood), 0.0
            self.world.events.emit(E.EGGS, fish_id=f.id, species_id=sid, n=f.eggs)

    def _hatch(self, mother, sp: LifeSpec, count: dict[str, int]) -> None:
        world, sid = self.world, mother.species.id
        n = min(mother.eggs, max(0, sp.cap - count[sid]), max(0, MAX_BREEDING - sum(count.values())))
        mother.eggs, mother.breed = 0, -self.rng.uniform(0.0, 0.4)     # broods do not stay in step
        for _ in range(n):
            pos = pygame.Vector2(mother.pos)
            if mother.species.habitat == "water":
                pos += pygame.Vector2(self.rng.uniform(-14, 14), self.rng.uniform(-10, 2))
                if not world.terrain.in_water(*pos) or world.terrain.solid(*pos):
                    pos = pygame.Vector2(mother.pos)
            world.add_animal(sid, pos=pos, reason="born", age=0.0)
            count[sid] += 1

    # ------------------------------------------------------------- absence
    def begin_absence(self) -> None:
        """Before the modules catch up: remember how hungry everybody was."""
        self._hunger0 = {f.id: f.hunger for f in self.world.fish}

    def end_absence(self, minutes: float) -> None:
        """After the modules caught up: replay the absence with the water `ecosystem` logged."""
        world = self.world
        log = list(world.water_log) or [(minutes, toxicity(world.water), world.water.temperature)]
        world.water_log.clear()
        total = sum(m for m, _, _ in log) or 1.0
        slope = {}
        for f in world.fish:
            h0 = self._hunger0.get(f.id, f.hunger)
            full = 1.0 / C.HUNGER_FULL_MINUTES
            slope[f.id] = (h0, full if f.hunger >= 0.999 else max(0.0, (f.hunger - h0) / total))
        t = 0.0

        def hunger(f) -> float:
            h0, k = slope.get(f.id, (0.4, 0.0))          # born meanwhile: lives on what it finds
            return min(1.0, h0 + k * t)

        acc = tox = temp = 0.0
        for i, (m, x, c) in enumerate(log):
            acc, tox, temp = acc + m, tox + x * m, temp + c * m
            if acc >= ABSENCE_STEP or i == len(log) - 1:
                t += acc
                self.step(acc, tox / acc, temp / acc, hunger)
                acc = tox = temp = 0.0

    # -------------------------------------------------------------- bodies
    def _on_siphon(self, pos, radius: float) -> None:
        for f in [f for f in self.world.fish if not f.alive]:
            if f.pos.distance_to(pos) <= radius + f.length_px * 0.5:
                self.world.remove_animal(f, reason="siphoned")

    def save_state(self, world) -> dict:
        return {"minutes": self._minutes}

    def load_state(self, world, state: dict) -> None:
        self._minutes = max(0.0, float(state.get("minutes", 0.0)))
