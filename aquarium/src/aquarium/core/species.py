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
    kind: str                     # "fish" | "shrimp" | "snail" | "crab" | "frog" | "star"
    count: int                    # how many start in a new tank (0 = only from the shop / --stock)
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
    # --- added for milestone 2 (2026-12-17) ---
    habitat: str = "water"        # "water" | "land" (stays on the land above the water)
                                  # | "amphibious" (lives on land, walks down into the water)
    temp_range: tuple[float, float] = (22.0, 28.0)  # comfortable water temperature, deg C
    territorial: float = 0.0      # 0 peaceful .. 1 chases others away from its spot
    price: int = 0                # coins in the shop (per animal)
    tank_id: str = "freshwater"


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
        temp_range=(20.0, 26.0), price=4,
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
        temp_range=(22.0, 27.0), price=4,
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
        temp_range=(20.0, 25.0), price=8,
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
        temp_range=(21.0, 27.0), price=7,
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
        temp_range=(22.0, 28.0), price=10,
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
        temp_range=(18.0, 28.0), price=3,
    ),
    # --- milestone 2: sold in the shop, none in a new tank (count 0) ---
    Species(
        id="nerite_snail", common_name="Zebra nerite", scientific_name="Neritina natalensis",
        kind="snail", count=0, length_cm=2.0, body_ratio=0.75,
        cruise_speed=0.04, burst_speed=0.04, depth_band=(0.0, 1.0),
        schooling=0.0, bottom_dweller=True, grazer=True,
        colors={
            "shell": (196, 164, 58),     # olive-golden shell
            "stripe": (34, 28, 22),      # black zebra stripes along the whorl
            "foot": (186, 176, 156),     # pale grey foot
            "tentacle": (150, 140, 120),
            "eye": (20, 20, 20),
        },
        notes="Glides on glass, rocks and wood eating algae; best algae cleaner; cannot breed in fresh water.",
        temp_range=(22.0, 28.0), price=6,
    ),
    Species(
        id="betta", common_name="Betta (male)", scientific_name="Betta splendens",
        kind="fish", count=0, length_cm=6.0, body_ratio=0.30,
        cruise_speed=0.35, burst_speed=4.0, depth_band=(0.0, 0.5),
        schooling=0.0, bottom_dweller=False, grazer=False,
        colors={
            "body": (48, 62, 156),       # royal blue
            "sheen": (96, 150, 236),     # iridescent scales
            "fin": (150, 28, 58),        # long red veil fins (halfmoon)
            "fin_edge": (210, 70, 90),
            "eye": (20, 20, 24),
        },
        notes="Long flowing fins, slow; rests on leaves near the surface; flares at rivals; one male per tank.",
        territorial=0.8, temp_range=(24.0, 28.0), price=25,
    ),
    Species(
        id="ramirezi", common_name="Ram cichlid", scientific_name="Mikrogeophagus ramirezi",
        kind="fish", count=0, length_cm=5.0, body_ratio=0.45,
        cruise_speed=0.6, burst_speed=5.0, depth_band=(0.6, 1.0),
        schooling=0.1, bottom_dweller=False, grazer=False,
        colors={
            "body": (226, 196, 112),     # golden-yellow front, blue-violet rear
            "spangle": (72, 140, 224),   # electric blue spangles
            "bar": (28, 28, 34),         # black bar through the red eye, dorsal spot
            "red": (210, 58, 46),        # red eye ring and belly blush
            "fin": (220, 170, 110),
            "eye": (200, 40, 40),
        },
        notes="Dwarf cichlid in pairs; hovers just above the sand and picks at it; needs warm water.",
        territorial=0.5, temp_range=(26.0, 30.0), price=18,
    ),
    Species(
        id="pencilfish", common_name="Golden pencilfish", scientific_name="Nannostomus beckfordi",
        kind="fish", count=0, length_cm=3.5, body_ratio=0.18,
        cruise_speed=0.8, burst_speed=6.0, depth_band=(0.0, 0.35),
        schooling=0.5, bottom_dweller=False, grazer=False,
        colors={
            "back": (196, 158, 86),      # golden back
            "stripe": (40, 30, 26),      # dark stripe from snout to tail
            "red": (204, 52, 40),        # red on the lower tail lobe and fins (male)
            "belly": (232, 222, 200),
            "fin": (220, 200, 170),
            "eye": (20, 20, 24),
        },
        notes="Slim, small mouth; loose groups near the surface; tilts nose up to pick food.",
        temp_range=(24.0, 28.0), price=5,
    ),
    Species(
        id="red_devil_crab", common_name="Red devil crab", scientific_name="Geosesarma hagen",
        kind="crab", count=0, length_cm=2.0, body_ratio=0.80,
        cruise_speed=0.3, burst_speed=3.0, depth_band=(0.85, 1.0),
        schooling=0.0, bottom_dweller=True, grazer=False,
        colors={
            "carapace": (92, 28, 30),    # deep red-brown carapace
            "claw": (226, 74, 36),       # bright orange-red claws
            "legs": (130, 44, 38),
            "eye": (240, 196, 60),       # yellow eyes on stalks
        },
        notes="Paludarium crab: lives on the land and the moss, climbs, walks into the water to eat and moult; hides in crevices.",
        habitat="amphibious", temp_range=(22.0, 28.0), price=15,
    ),
    Species(
        id="dart_frog", common_name="Yellow-banded dart frog", scientific_name="Dendrobates leucomelas",
        kind="frog", count=0, length_cm=3.5, body_ratio=0.50,
        cruise_speed=0.2, burst_speed=3.0, depth_band=(0.0, 0.0),
        schooling=0.0, bottom_dweller=False, grazer=False,
        colors={
            "yellow": (246, 200, 34),    # bright yellow bands
            "black": (20, 20, 22),       # black body pattern with dots
            "belly": (40, 40, 44),
            "eye": (12, 12, 12),
        },
        notes="Day-active land frog; hops on moss and leaves, hunts tiny prey, likes the wet misted area; does not swim.",
        habitat="land", temp_range=(21.0, 27.0), price=30,
    ),
    # --- 2026-12-18: from ../new_species (names and proportions corrected) ---
    Species(
        id="amano_shrimp", common_name="Amano shrimp", scientific_name="Caridina multidentata",
        kind="shrimp", count=0, length_cm=4.0, body_ratio=0.30,
        cruise_speed=0.3, burst_speed=8.0, depth_band=(0.8, 1.0),
        schooling=0.0, bottom_dweller=True, grazer=True,
        colors={
            "body": (146, 140, 112),     # translucent grey-tan
            "shell": (182, 178, 150),
            "legs": (158, 146, 118),
            "eye": (20, 20, 20),
        },
        notes="Large, tireless algae eater; see-through with rows of reddish dots; does not breed in fresh water.",
        temp_range=(20.0, 27.0), price=5,
    ),
    Species(
        id="java_loach", common_name="Java loach", scientific_name="Pangio oblonga",
        kind="fish", count=0, length_cm=7.0, body_ratio=0.11,
        cruise_speed=0.35, burst_speed=4.0, depth_band=(0.9, 1.0),
        schooling=0.2, bottom_dweller=True, grazer=False,
        colors={
            "body": (150, 98, 58),       # plain cinnamon brown
            "back": (104, 66, 40),
            "belly": (198, 158, 112),
            "fin": (176, 134, 92),
            "eye": (30, 26, 24),
        },
        notes="Eel-like and shy; winds over the sand in small groups looking for leftovers.",
        temp_range=(22.0, 28.0), price=8,
    ),
    Species(
        id="glass_catfish", common_name="Glass catfish", scientific_name="Kryptopterus vitreolus",
        kind="fish", count=0, length_cm=6.5, body_ratio=0.22,
        cruise_speed=0.4, burst_speed=6.0, depth_band=(0.35, 0.75),
        schooling=0.6, bottom_dweller=False, grazer=False,
        colors={
            "body": (190, 208, 204),     # almost transparent flank
            "stripe": (132, 176, 226),   # blue iridescence
            "belly": (222, 230, 226),    # silver gut sac and cheek
            "fin": (204, 216, 210),
            "eye": (20, 20, 22),
        },
        notes="See-through: only the head, gut and spine show; hangs in mid-water in a group.",
        temp_range=(22.0, 27.0), price=9,
    ),
    Species(
        id="goldstripe_rasbora", common_name="Goldstripe rasbora", scientific_name="Rasbora chrysotaenia",
        kind="fish", count=0, length_cm=4.5, body_ratio=0.26,
        cruise_speed=0.9, burst_speed=7.0, depth_band=(0.25, 0.70),
        schooling=0.8, bottom_dweller=False, grazer=False,
        colors={
            "body": (226, 176, 84),
            "back": (150, 116, 52),
            "stripe": (255, 214, 92),    # gold line from the eye to the tail
            "line": (70, 56, 40),        # dark line right under it
            "belly": (238, 224, 188),
            "fin": (226, 178, 96),
            "eye": (24, 22, 20),
        },
        notes="Lively schooling fish with a bright gold line over a dark one.",
        temp_range=(23.0, 27.0), price=5,
    ),
]

MARINE_SPECIES: list[Species] = [
    Species(
        "ocellaris_clownfish", "Ocellaris clownfish", "Amphiprion ocellaris",
        "fish", 2, 7.0, 0.42, 0.55, 4.0, (0.25, 0.75), 0.15, False, False,
        colors={"body": (224, 120, 42), "back": (172, 85, 32),
                "belly": (242, 177, 100), "stripe": (232, 230, 215),
                "bar": (232, 230, 215), "edge": (45, 37, 36),
                "fin": (210, 110, 38), "eye": (26, 24, 22)},
        notes="Paired reef fish with three pale bars.",
        temp_range=(24.0, 28.0), territorial=0.45, price=18, tank_id="saltwater",
    ),
    Species(
        "royal_gramma", "Royal gramma", "Gramma loreto",
        "fish", 1, 6.0, 0.30, 0.5, 5.0, (0.35, 0.85), 0.0, False, False,
        colors={"body": (133, 74, 162), "back": (96, 57, 122),
                "belly": (174, 118, 184), "tail": (224, 188, 65),
                "gold": (224, 188, 65), "fin": (155, 106, 167),
                "eye": (24, 22, 28)},
        notes="Purple forebody, golden tail; shelters near reef ledges.",
        temp_range=(24.0, 28.0), territorial=0.55, price=20, tank_id="saltwater",
    ),
    Species(
        "firefish", "Firefish", "Nemateleotris magnifica",
        "fish", 2, 6.0, 0.22, 0.45, 6.0, (0.25, 0.65), 0.12, False, False,
        colors={"body": (221, 211, 193), "back": (191, 179, 163),
                "belly": (238, 228, 211), "tail": (192, 70, 57),
                "red": (192, 70, 57), "fin": (212, 127, 103),
                "eye": (34, 25, 30)},
        notes="Hovers above rockwork; tall dorsal spine and red tail.",
        temp_range=(24.0, 28.0), price=16, tank_id="saltwater",
    ),
    Species(
        "banggai_cardinal", "Banggai cardinalfish", "Pterapogon kauderni",
        "fish", 2, 6.0, 0.46, 0.3, 3.5, (0.25, 0.70), 0.35, False, False,
        colors={"body": (194, 197, 184), "back": (142, 148, 140),
                "belly": (224, 221, 204), "bar": (40, 41, 43),
                "stripe": (40, 41, 43), "spot": (234, 232, 217),
                "fin": (168, 173, 161), "eye": (25, 25, 27)},
        notes="Silver with dark bars, pale spots, and extended fins.",
        temp_range=(24.0, 28.0), price=18, tank_id="saltwater",
    ),
    Species(
        "cleaner_shrimp", "Skunk cleaner shrimp", "Lysmata amboinensis",
        "shrimp", 2, 5.0, 0.24, 0.3, 7.0, (0.75, 1.0), 0.0, True, True,
        colors={"body": (192, 84, 64), "shell": (217, 128, 92),
                "stripe": (235, 226, 200), "legs": (221, 184, 142),
                "eye": (27, 24, 24)},
        notes="Pale dorsal stripe and long white antennae.",
        temp_range=(24.0, 28.0), price=12, tank_id="saltwater",
    ),
    Species(
        "trochus_snail", "Trochus snail", "Trochus histrio",
        "snail", 3, 3.0, 0.80, 0.035, 0.035, (0.0, 1.0), 0.0, True, True,
        colors={"shell": (171, 153, 132), "stripe": (119, 77, 77),
                "foot": (194, 183, 155), "tentacle": (165, 153, 128),
                "eye": (28, 26, 25)},
        notes="Conical mottled shell; grazes algae from rock and glass.",
        temp_range=(24.0, 28.0), price=6, tank_id="saltwater",
    ),
    Species(
        "blue_tang", "Blue tang", "Paracanthurus hepatus",
        "fish", 1, 9.0, 0.46, 0.55, 4.5, (0.20, 0.80), 0.0, False, True,
        colors={"body": (34, 88, 196), "back": (24, 58, 146),
                "belly": (58, 120, 214), "black": (14, 17, 32),
                "tail": (240, 202, 48), "fin": (30, 78, 180),
                "eye": (20, 20, 26)},
        notes="Royal blue with a black palette mark and a yellow tail; a young fish at this size.",
        temp_range=(24.0, 28.0), territorial=0.2, price=32, tank_id="saltwater",
    ),
    Species(
        "red_starfish", "Red starfish", "Echinaster sepositus",
        "star", 1, 6.6, 0.95, 0.03, 0.03, (0.2, 0.9), 0.0, False, True,
        colors={"body": (206, 46, 26), "light": (240, 104, 62),
                "dark": (128, 20, 18)},
        notes="Five slender arms; creeps over the rock face and grazes films.",
        temp_range=(23.0, 28.0), price=14, tank_id="saltwater",
    ),
]

TANK_SPECIES = {"freshwater": SPECIES, "saltwater": MARINE_SPECIES}
SPECIES_BY_ID: dict[str, Species] = {s.id: s for s in SPECIES + MARINE_SPECIES}
