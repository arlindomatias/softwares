"""Growth, health and age as seen by behaviour: sizes and speeds follow them, young and sick animals hide.

`core/life.py` owns the life fields; this module only reads them. Everything is refreshed twice a second,
so a whole day of 80 animals costs almost nothing.
"""

from __future__ import annotations

from ..core import life
from .mind import Mind

REFRESH = 0.5               # s between refreshes
SHY_GROWN = 0.55            # young animals stop being shy after this share of their growth
SICK_SHY = 0.7              # shyness of a sick animal
OLD_VIGOR = 0.9             # old animals are a little slower
FORAGE = 3.0                # newborns pick this many times their hunger rise off plants and glass
HIDE_EVERY = (15.0, 40.0)   # s between chances to start a hiding spell
HIDE_FOR = (15.0, 45.0)     # s a spell lasts at full shyness


def progress(f) -> float:
    """Growth as 0 (newborn) .. 1 (adult size)."""
    return max(0.0, min(1.0, (f.growth - life.BIRTH_SIZE) / (1.0 - life.BIRTH_SIZE)))


def refresh(f, m: Mind, now: float, force: bool = False) -> None:
    """Follow growth, health and age: lengths, speeds, shyness and sociability."""
    if now < m.vit_at and not force:
        return
    m.vit_at = now + REFRESH
    sp = f.species
    length = f.length_px
    m.length = length
    m.half_h = length * sp.body_ratio * 0.5
    grown = progress(f)
    vigor = OLD_VIGOR if f.stage == "old" else 1.0
    if f.health < life.SICK:
        vigor *= 0.4 + 1.2 * f.health                  # 1.0 at the threshold, 0.4 near death
    youth = 1.0 if grown >= 1.0 else min(1.5, f.growth ** -0.3)   # small bodies beat the tail faster
    m.cruise = sp.cruise_speed * length * vigor * youth
    m.burst = sp.burst_speed * length * vigor * youth
    m.young = max(0.0, 1.0 - grown)
    shy = max(0.0, 1.0 - grown / SHY_GROWN)
    if f.sick:
        shy = max(shy, SICK_SHY * (1.0 if f.health < 0.3 else 0.8))
    m.shy = shy
    m.social = 1.0 - 0.75 * shy


def hiding_spells(sys, f, m: Mind, dt: float) -> None:
    """Shy animals start hiding spells now and then, and leave them for food when hungry."""
    now = sys.now
    if m.shy_hiding:
        if now >= m.hide_until:
            m.shy_hiding = False
        elif f.hunger > 0.4 and (sys.food_water or sys.food_settled) and sys.rng.random() < dt * 0.5:
            m.hide_until, m.shy_hiding = -1.0, False       # comes out for the flakes
    if m.shy < 0.05 or now < m.shy_at:
        return
    m.shy_at = now + sys.rng.uniform(*HIDE_EVERY)
    if (now >= m.hide_until and not sys.fleeing(m) and f.state not in ("feed", "gulp", "flee")
            and f.hunger < 0.8 and sys.rng.random() < 0.4 + 0.5 * m.shy):
        m.hide_until = now + sys.rng.uniform(*HIDE_FOR) * (0.5 + 0.5 * m.shy)
        m.hide_spot = None
        m.shy_hiding = True


def forage(f, m: Mind, minutes: float, rise: float) -> None:
    """Small animals pick microfauna off plants and glass, so growing up never starves them."""
    if m.young <= 0.0 or f.hunger <= 0.4:
        return
    take = min(f.hunger - 0.4, minutes * rise * FORAGE * m.young)
    f.hunger -= take
    f.gut += take * 0.5
