"""Private per-animal state, stored in ``Fish.memory["mind"]``."""

from __future__ import annotations

from dataclasses import dataclass, field

import pygame

from ..core.world import Fish, Food
from .tuning import DEFAULT, TUNING, Tuning

V = pygame.Vector2


@dataclass
class Mind:
    """Everything behaviour remembers about one animal."""

    tune: Tuning
    length: float                 # body length, px
    half_h: float                 # half body height, px
    cruise: float                 # px/s
    burst: float                  # px/s

    depth_target: float = 0.5
    depth_bias: float = 0.0       # separates animals that overlap on screen

    # fear
    taps: list[float] = field(default_factory=list)
    flee_at: float = -1.0         # reaction starts
    flee_until: float = -1.0
    flee_dir: pygame.Vector2 = field(default_factory=V)
    alarm_until: float = -1.0     # school stays compact
    hide_until: float = -1.0
    hide_spot: pygame.Vector2 | None = None

    # feeding
    notice_at: float | None = None
    food: Food | None = None
    retarget_at: float = -1.0
    bite_at: float = -1.0         # earliest next bite
    queued_at: float = 0.0        # start of the wait for a turn at the food

    # rest
    wake_level: float = 0.3       # sleeps while activity is below this
    rest_spot: pygame.Vector2 | None = None
    rest_until: float = -1.0

    # swimming
    wander: float = 0.0
    pulse_on: bool = False
    pulse_left: float = 0.0
    slot: pygame.Vector2 = field(default_factory=V)   # offset inside the school

    slot_at: float = 0.0          # next reshuffle of the formation slot
    bias: float = 0.0             # heading bias inside the school, rad

    explore_at: float = 0.0       # schooling fish: next visit to the shipwreck

    # style specific (school excursions, hover, cory, grazer, shrimp)
    mode: str = ""
    mode_until: float = 0.0
    target: pygame.Vector2 | None = None
    direction: float = 1.0
    gulp_at: float = 0.0
    act_at: float = 0.0           # next small action (probe, creep, pick)
    space_at: float = 0.0         # shrimp: next look for a neighbour that is too close
    spot: int = -1                # otocinclus cling spot index

    # new species (milestone 2)
    kind: str = ""                # snail: surface it is heading for (floor | wood | slope | glass)
    u: float = 0.0                # snail on the driftwood: arc length along the branch, px
    partner: int = -1             # betta: id of the rival it displays to
    perch_at: float = 0.0         # betta: next rest on the driftwood; ram: end of the defend cooldown
    hops_left: int = 0            # frog: hops still to make in this series
    hop_from: float = 0.0         # frog: x where the current hop started
    hop_to: float = 0.0           # frog: x where it lands
    hop_t: float = 0.0            # frog: seconds into the current hop
    hop_len: float = 0.3          # frog: duration of the current hop, s
    mist_seen: float = -1.0       # frog: time stamp of the last mist it reacted to
    pause_state: str = "graze"    # snail: state shown during a pause

    # saltwater (see reef.py)
    home_x: float = -1.0          # cleaner shrimp: column of its perch
    dart_until: float = 0.0       # reef fish: end of the current dart / nuzzle
    perch_hop_at: float = 0.0     # cleaner shrimp: next hop toward the perch allowed

    # life stage and health (see vitals.py)
    vit_at: float = 0.0           # next refresh of length and speeds (they follow growth and health)
    shy: float = 0.0              # 0..1: newborn or sick animals keep low and hide
    social: float = 1.0           # 0..1: how much it joins the school
    young: float = 0.0            # 0..1: 1 at birth, 0 when grown (micro-forage while growing)
    shy_at: float = 0.0           # next chance to start a hiding spell
    shy_hiding: bool = False      # the current hide_until was started by shyness
    dead_t: float = 0.0           # seconds a body has been sinking

    # cave visits (see caves.py)
    cave: int = -1                # cave booked or occupied (-1 none)
    cave_phase: str = ""          # "" | go | stay | out | done
    cave_mode: str = "stay"       # stay | pass (tunnel)
    cave_route: list = field(default_factory=list)
    cave_exit: list = field(default_factory=list)
    cave_gate: tuple | None = None  # saltwater: (spot outside, mouth) of the visit
    cave_i: int = 0
    cave_stay: float = 0.0
    cave_until: float = 0.0
    cave_hold: float = 0.0
    cave_speed: float = 30.0
    cave_night: bool = False
    cave_next: float = 0.0
    cave_pause: float = 0.0       # saltwater: holds still (turning in / peeking out) until this time
    cave_plan: tuple | None = None  # saltwater: (cave id, mode, stay, start time) called by a mate
    cave_dead: float = 0.0        # a visit that lasts past this is cancelled (safety net)


def mind_of(f: Fish, rng, now: float) -> Mind:
    """Return the mind of ``f``, creating it on first use."""
    m = f.memory.get("mind")
    if m is not None:
        return m
    tune = TUNING.get(f.species.id, DEFAULT)
    length = f.length_px
    m = Mind(
        tune=tune, length=length, half_h=length * f.species.body_ratio * 0.5,
        cruise=f.species.cruise_speed * length, burst=f.species.burst_speed * length,
    )
    m.depth_target = min(0.92, max(0.15, f.depth))
    m.wake_level = rng.uniform(0.2, 0.6)
    m.slot = V(rng.uniform(-1.8, 1.8) * length, rng.uniform(-0.9, 0.9) * length)
    m.pulse_left = rng.uniform(0.0, 0.8)
    m.direction = 1.0 if rng.random() < 0.5 else -1.0
    m.gulp_at = now + rng.uniform(15.0, 120.0) * tune.gulp
    m.mode_until = now + rng.uniform(0.5, 4.0)
    m.explore_at = now + rng.uniform(2.0, 45.0)
    m.shy_at = now + rng.uniform(3.0, 20.0)
    f.memory["mind"] = m
    from . import vitals            # local: vitals imports Mind
    vitals.refresh(f, m, now, force=True)
    return m
