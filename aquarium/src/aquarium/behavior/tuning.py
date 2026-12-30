"""Per-species behaviour tuning (keyed by ``Species.id``).

The numbers here are not in `core/species.py` on purpose: they are how this
package steers each animal (radii in body lengths, response times, night rest
band).  Species lengths/speeds still come from `core/species.py`.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Tuning:
    """Steering parameters for one species."""

    style: str                    # burst_glide | cory | grazer | hover | shrimp | snail | betta | ram | pencil | crab | frog | clown | gramma | firefish | reef_school | cleaner | tang | star
    school_seek: float = 1.0      # pull toward the shared school target
    align: float = 1.0            # match neighbours' heading
    cohere: float = 0.8           # pull toward the neighbour centroid
    sep: float = 1.5              # push away from neighbours
    sep_r: float = 1.2            # separation radius, body lengths
    align_r: float = 4.0          # alignment / cohesion radius, body lengths
    cohere_r: float = 5.0
    wander: float = 0.6           # heading random walk strength
    wander_rate: float = 0.9      # heading random walk rate, rad/sqrt(s)
    response: float = 5.0         # 1/s, how fast vel follows the desired vel
    pulse_gain: float = 2.0       # cruise multiplier during a tail-beat pulse
    pulse_on: tuple[float, float] = (0.18, 0.38)
    pulse_off: tuple[float, float] = (0.5, 1.2)
    rest_depth: float = 0.24      # depth target while resting (0 back .. 1 front)
    rest_band: tuple[float, float] = (0.5, 0.8)   # rest band, water column fraction
    night_speed: float = 0.25     # speed multiplier when the light is off
    look: float = 0.9             # obstacle look-ahead, body lengths
    space: float = 0.0            # personal space radius, body lengths (0 = none)
    feed_space: float = 0.0       # personal space while feeding, body lengths
    bias: float = 0.0             # per-fish heading bias inside a school, rad
    spacing: float = 1.0          # scale of the formation slots
    gulp: float = 1.0             # cory style: scale of the time between gulps of air
    nose: float = 1.0             # cory style: how far it tips nose down into the sand


NEON_TETRA = Tuning(
    style="burst_glide", school_seek=1.15, align=1.0, cohere=0.9, sep=1.6,
    sep_r=1.1, align_r=4.5, cohere_r=5.5, wander=0.55, wander_rate=1.1,
    response=5.5, pulse_gain=2.3, pulse_on=(0.16, 0.34), pulse_off=(0.45, 1.1),
    rest_depth=0.20, rest_band=(0.50, 0.82), look=0.9,
    feed_space=0.8, bias=0.18,
)

HARLEQUIN = Tuning(
    style="burst_glide", school_seek=0.95, align=0.55, cohere=0.85, sep=1.5,
    sep_r=0.85, align_r=4.0, cohere_r=4.5, wander=0.65, wander_rate=1.3,
    response=5.0, pulse_gain=2.1, pulse_on=(0.18, 0.40), pulse_off=(0.5, 1.2),
    rest_depth=0.26, rest_band=(0.54, 0.86), look=0.9,
    feed_space=1.0, bias=0.30, spacing=0.7,
)

PANDA_CORY = Tuning(
    style="cory", school_seek=0.40, align=0.5, cohere=0.7, sep=1.3,
    sep_r=1.2, align_r=3.0, cohere_r=5.0, wander=0.7, wander_rate=1.0,
    response=6.0, pulse_gain=1.9, pulse_on=(0.30, 0.60), pulse_off=(0.7, 1.6),
    rest_depth=0.35, rest_band=(0.82, 0.97), look=0.8,
    space=1.2, feed_space=0.7,
)

OTOCINCLUS = Tuning(
    style="grazer", school_seek=0.0, align=0.0, cohere=0.0, sep=1.0,
    sep_r=1.0, align_r=2.0, cohere_r=2.0, wander=0.15, wander_rate=0.3,
    response=1.8, pulse_gain=1.0, rest_depth=0.4, look=0.7,
)

HONEY_GOURAMI = Tuning(
    style="hover", school_seek=0.22, align=0.18, cohere=0.18, sep=1.0,
    sep_r=1.5, align_r=3.0, cohere_r=3.0, wander=0.5, wander_rate=0.55,
    response=2.0, pulse_gain=1.0, rest_depth=0.20, rest_band=(0.45, 0.75),
    night_speed=0.3, look=0.8, feed_space=1.3,
)

CHERRY_SHRIMP = Tuning(
    style="shrimp", school_seek=0.0, align=0.0, cohere=0.0, sep=0.9,
    sep_r=0.8, align_r=1.5, cohere_r=1.5, wander=0.2, wander_rate=0.4,
    response=9.0, pulse_gain=1.0, rest_depth=0.9, look=0.5,
)

# --- milestone 2 species ---
NERITE_SNAIL = Tuning(style="snail", response=2.0, look=0.5, wander=0.0)

BETTA = Tuning(
    style="betta", school_seek=0.1, align=0.1, cohere=0.1, sep=1.0,
    sep_r=2.0, wander=0.4, wander_rate=0.5, response=1.8, pulse_gain=1.0,
    rest_depth=0.25, rest_band=(0.12, 0.40), night_speed=0.3, look=0.9, feed_space=1.5,
)

RAMIREZI = Tuning(
    style="ram", school_seek=0.2, align=0.2, cohere=0.3, sep=1.0, sep_r=1.0,
    wander=0.4, wander_rate=0.6, response=6.0, pulse_gain=1.5,
    rest_depth=0.40, rest_band=(0.84, 0.97), night_speed=0.25, look=0.8,
    space=1.0, feed_space=0.7,
)

PENCILFISH = Tuning(
    style="pencil", school_seek=0.7, align=0.6, cohere=0.6, sep=1.2,
    sep_r=0.9, align_r=4.0, cohere_r=5.0, wander=0.6, wander_rate=1.0,
    response=5.0, pulse_gain=1.8, pulse_on=(0.2, 0.5), pulse_off=(0.6, 1.6),
    rest_depth=0.30, rest_band=(0.15, 0.45), look=0.9, feed_space=0.8, bias=0.2,
)

RED_DEVIL_CRAB = Tuning(style="crab", response=6.0, look=0.5, wander=0.0)

DART_FROG = Tuning(style="frog", response=6.0, look=0.5, wander=0.0)

# --- 2026-12-18 shop species ---
AMANO_SHRIMP = Tuning(
    style="shrimp", school_seek=0.0, align=0.0, cohere=0.0, sep=0.9,
    sep_r=0.8, align_r=1.5, cohere_r=1.5, wander=0.2, wander_rate=0.4,
    response=8.0, pulse_gain=1.0, rest_depth=0.9, look=0.5,
)

JAVA_LOACH = Tuning(
    style="cory", school_seek=0.3, align=0.3, cohere=0.6, sep=1.0,
    sep_r=0.6, align_r=2.0, cohere_r=3.0, wander=0.7, wander_rate=1.0,
    response=5.0, pulse_gain=1.6, rest_depth=0.35, rest_band=(0.84, 0.98), look=0.5,
    space=0.5, feed_space=0.4, gulp=5.0, nose=0.35,
)

GLASS_CATFISH = Tuning(                  # no bursts: the long anal fin ripples all the time
    style="burst_glide", school_seek=0.7, align=0.8, cohere=0.9, sep=1.4,
    sep_r=0.8, align_r=3.0, cohere_r=4.0, wander=0.30, wander_rate=0.5,
    response=2.5, pulse_gain=1.3, pulse_on=(0.8, 1.8), pulse_off=(0.3, 0.8),
    rest_depth=0.25, rest_band=(0.45, 0.75), look=0.8, feed_space=0.8, bias=0.12, spacing=0.6,
)

GOLDSTRIPE_RASBORA = Tuning(
    style="burst_glide", school_seek=1.05, align=0.9, cohere=0.9, sep=1.5,
    sep_r=1.0, align_r=4.5, cohere_r=5.0, wander=0.6, wander_rate=1.2,
    response=5.5, pulse_gain=2.2, pulse_on=(0.16, 0.36), pulse_off=(0.45, 1.1),
    rest_depth=0.24, rest_band=(0.50, 0.82), look=0.9, feed_space=0.9, bias=0.22, spacing=0.85,
)

# --- saltwater species (see reef.py) ---
OCELLARIS_CLOWNFISH = Tuning(
    style="clown", school_seek=0.2, align=0.2, cohere=0.3, sep=1.2, sep_r=1.3,
    wander=0.4, wander_rate=0.7, response=4.0, pulse_gain=1.4,
    rest_band=(0.05, 0.92), rest_depth=0.45, night_speed=0.2, look=0.9, feed_space=1.0,
)

ROYAL_GRAMMA = Tuning(
    style="gramma", school_seek=0.0, align=0.0, cohere=0.0, sep=1.4, sep_r=2.0,
    wander=0.4, wander_rate=0.6, response=4.5, pulse_gain=1.5,
    rest_band=(0.05, 0.92), rest_depth=0.3, night_speed=0.2, look=0.9, feed_space=1.3,
)

FIREFISH = Tuning(
    style="firefish", school_seek=0.2, align=0.2, cohere=0.3, sep=1.3, sep_r=1.6,
    wander=0.3, wander_rate=0.5, response=5.0, pulse_gain=1.6,
    rest_band=(0.05, 0.92), rest_depth=0.3, night_speed=0.15, look=1.0, feed_space=1.0,
)

BANGGAI_CARDINAL = Tuning(
    style="reef_school", school_seek=0.8, align=0.7, cohere=0.9, sep=1.4,
    sep_r=1.2, align_r=4.0, cohere_r=5.0, wander=0.35, wander_rate=0.6,
    response=3.0, pulse_gain=1.5, pulse_on=(0.5, 1.2), pulse_off=(0.8, 2.2),
    rest_band=(0.05, 0.92), rest_depth=0.4, night_speed=0.2, look=0.9,
    feed_space=1.0, bias=0.15, spacing=0.9,
)

CLEANER_SHRIMP = Tuning(
    style="cleaner", sep=0.9, sep_r=0.8, wander=0.2, wander_rate=0.4,
    response=8.0, pulse_gain=1.0, rest_depth=0.9, look=0.5,
)

BLUE_TANG = Tuning(
    style="tang", school_seek=0.0, align=0.0, cohere=0.0, sep=1.4, sep_r=1.4,
    wander=0.3, wander_rate=0.5, response=2.6, pulse_gain=1.5,
    rest_band=(0.05, 0.92), rest_depth=0.4, night_speed=0.2, look=0.9, feed_space=1.2,
)

RED_STARFISH = Tuning(style="star", response=1.0, look=0.3, wander=0.0)

TROCHUS_SNAIL = Tuning(style="snail", response=2.0, look=0.5, wander=0.0)

DEFAULT = Tuning(style="burst_glide")

TUNING: dict[str, Tuning] = {
    "neon_tetra": NEON_TETRA,
    "harlequin_rasbora": HARLEQUIN,
    "panda_cory": PANDA_CORY,
    "otocinclus": OTOCINCLUS,
    "honey_gourami": HONEY_GOURAMI,
    "cherry_shrimp": CHERRY_SHRIMP,
    "nerite_snail": NERITE_SNAIL,
    "betta": BETTA,
    "ramirezi": RAMIREZI,
    "pencilfish": PENCILFISH,
    "red_devil_crab": RED_DEVIL_CRAB,
    "dart_frog": DART_FROG,
    "amano_shrimp": AMANO_SHRIMP,
    "java_loach": JAVA_LOACH,
    "glass_catfish": GLASS_CATFISH,
    "goldstripe_rasbora": GOLDSTRIPE_RASBORA,
    "ocellaris_clownfish": OCELLARIS_CLOWNFISH,
    "royal_gramma": ROYAL_GRAMMA,
    "firefish": FIREFISH,
    "banggai_cardinal": BANGGAI_CARDINAL,
    "cleaner_shrimp": CLEANER_SHRIMP,
    "trochus_snail": TROCHUS_SNAIL,
    "blue_tang": BLUE_TANG,
    "red_starfish": RED_STARFISH,
}
