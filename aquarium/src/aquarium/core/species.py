"""Species stocked in the paludarium. Owned by the orchestrator.

Values follow the real animals (adult length, colours, where they swim).
`behavior` uses the movement fields, `creatures` uses the shape and colour
fields. Modules may keep extra per-species tuning in their own package,
keyed by `Species.id`, but must not change this table.
"""

from __future__ import annotations

from dataclasses import dataclass, field

RGB = tuple[int, int, int]


@dataclass(frozen=True)
class Species:
    id: str
    common_name: str
    scientific_name: str
    kind: str                     # "fish" or "shrimp"
    count: int                    # how many start in the tank
    length_cm: float              # adult standard length
    body_ratio: float             # body height / body length (side view)
    cruise_speed: float           # body lengths per second while cruising
    burst_speed: float            # body lengths per second when fleeing / chasing food
    depth_band: tuple[float, float]  # preferred water depth fraction (0 surface, 1 bottom)
    schooling: float              # 0 solitary .. 1 tight school
    bottom_dweller: bool          # forages on the substrate
    grazer: bool                  # rasps algae from glass, wood and leaves
    colors: dict[str, RGB] = field(default_factory=dict)
    notes: str = ""


SPECIES: list[Species] = [
    Species(
        id="neon_tetra", common_name="Neon tetra", scientific_name="Paracheirodon innesi",
        kind="fish", count=12, length_cm=3.5, body_ratio=0.24,
        cruise_speed=1.2, burst_speed=8.0, depth_band=(0.30, 0.70),
        schooling=0.85, bottom_dweller=False, grazer=False,
        colors={
            "back": (98, 92, 70),        # olive-brown dorsum
            "stripe": (40, 175, 255),    # iridescent blue-cyan lateral line
            "red": (215, 38, 42),        # red band from mid-body to tail base
            "belly": (225, 228, 232),    # silvery white belly
            "fin": (220, 225, 230),      # almost transparent fins
            "eye": (20, 20, 24),
        },
        notes="Blue stripe from eye to adipose fin; red covers lower rear half.",
    ),
    Species(
        id="harlequin_rasbora", common_name="Harlequin rasbora",
        scientific_name="Trigonostigma heteromorpha",
        kind="fish", count=8, length_cm=4.5, body_ratio=0.34,
        cruise_speed=1.0, burst_speed=7.0, depth_band=(0.15, 0.55),
        schooling=0.7, bottom_dweller=False, grazer=False,
        colors={
            "body": (232, 146, 98),      # copper-pink flank
            "back": (178, 120, 90),
            "patch": (28, 22, 30),       # black triangular wedge on the rear half
            "belly": (236, 214, 200),
            "fin": (236, 130, 100),      # reddish translucent fins
            "eye": (20, 20, 24),
        },
        notes="Black wedge starts under the dorsal fin and narrows to the tail base.",
    ),
    Species(
        id="panda_cory", common_name="Panda corydoras", scientific_name="Corydoras panda",
        kind="fish", count=5, length_cm=4.5, body_ratio=0.40,
        cruise_speed=0.6, burst_speed=5.0, depth_band=(0.88, 1.0),
        schooling=0.5, bottom_dweller=True, grazer=False,
        colors={
            "body": (236, 226, 214),     # pinkish white
            "mask": (30, 30, 36),        # black band over the eye
            "dorsal": (30, 30, 36),      # black dorsal fin
            "tailspot": (30, 30, 36),    # black spot on the caudal peduncle
            "belly": (244, 236, 228),
            "fin": (230, 225, 215),
            "eye": (60, 60, 70),
        },
        notes="Armoured catfish with barbels; dashes to the surface for air now and then.",
    ),
    Species(
        id="otocinclus", common_name="Otocinclus", scientific_name="Otocinclus vittatus",
        kind="fish", count=3, length_cm=4.0, body_ratio=0.22,
        cruise_speed=0.5, burst_speed=4.0, depth_band=(0.0, 1.0),
        schooling=0.3, bottom_dweller=False, grazer=True,
        colors={
            "back": (176, 160, 122),     # sandy tan
            "stripe": (62, 56, 46),      # dark lateral stripe nose to tail
            "belly": (226, 220, 200),
            "fin": (190, 180, 150),
            "eye": (30, 30, 30),
        },
        notes="Sucker-mouth grazer; sits still on glass and leaves for long periods.",
    ),
    Species(
        id="honey_gourami", common_name="Honey gourami", scientific_name="Trichogaster chuna",
        kind="fish", count=2, length_cm=5.0, body_ratio=0.46,
        cruise_speed=0.5, burst_speed=4.0, depth_band=(0.0, 0.45),
        schooling=0.1, bottom_dweller=False, grazer=False,
        colors={
            "body": (242, 164, 44),      # honey orange
            "back": (214, 140, 40),
            "throat": (46, 46, 72),      # dark blue-black throat (male)
            "belly": (246, 200, 120),
            "fin": (246, 186, 80),
            "feeler": (250, 220, 160),   # thread-like pelvic fins
            "eye": (20, 20, 24),
        },
        notes="Slow, hovers near the surface; long thread-like pelvic fins.",
    ),
    Species(
        id="cherry_shrimp", common_name="Cherry shrimp", scientific_name="Neocaridina davidi",
        kind="shrimp", count=10, length_cm=2.5, body_ratio=0.30,
        cruise_speed=0.4, burst_speed=10.0, depth_band=(0.9, 1.0),
        schooling=0.0, bottom_dweller=True, grazer=True,
        colors={
            "body": (205, 32, 30),
            "shell": (230, 70, 60),
            "legs": (220, 120, 110),
            "eye": (15, 15, 15),
        },
        notes="Walks on every surface picking biofilm; tail-flicks backwards when startled.",
    ),
]

SPECIES_BY_ID: dict[str, Species] = {s.id: s for s in SPECIES}
