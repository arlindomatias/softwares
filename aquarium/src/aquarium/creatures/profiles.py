"""Per-species shape tuning for the procedural creature sprites.

The authoritative colours stay in ``core.species``; this module only holds the
extra geometry numbers the drawing code needs (where the body is deepest, how
large the fins are, which markings to paint, ...). Kept separate from the
renderer so the artistic choices are easy to adjust.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    """Geometry and marking recipe of one species."""

    peak: float = 0.62          # u (0 = tail base, 1 = snout) of maximum depth
    peduncle: float = 0.12      # half-height at the tail base, in units of max half-height
    snout: float = 0.08         # half-height at the snout
    flat_belly: bool = False
    amp: float = 0.085          # tail-tip amplitude, in body lengths
    waves: float = 1.15         # travelling-wave cycles along the body
    caudal: str = "fork"        # fork | round
    dorsal: tuple[float, float, float] = (0.38, 0.70, 0.18)  # u0, u1, height in body heights
    anal: tuple[float, float, float] | None = (0.42, 0.74, 0.18)
    fin_alpha: int = 95
    eye_u: float = 0.86
    eye_y: float = -0.18        # in max half-heights
    gill_u: float = 0.73
    markings: str = ""          # neon | harlequin | panda | oto | gourami | shrimp
    variants: int = 1           # pre-rendered brightness variants (neon shimmer)
    scutes: bool = False        # faint armoured scutes (cory)


PROFILES: dict[str, Profile] = {
    "neon_tetra": Profile(
        peak=0.62, peduncle=0.10, snout=0.05, amp=0.090,
        caudal="fork", dorsal=(0.40, 0.70, 0.17), anal=(0.44, 0.76, 0.16),
        fin_alpha=56, eye_u=0.87, eye_y=-0.20, gill_u=0.76,
        markings="neon", variants=3,
    ),
    "harlequin_rasbora": Profile(
        peak=0.60, peduncle=0.12, snout=0.10, amp=0.080,
        caudal="fork", dorsal=(0.36, 0.66, 0.23), anal=(0.40, 0.74, 0.24),
        fin_alpha=82, eye_u=0.86, eye_y=-0.16, gill_u=0.74,
        markings="harlequin",
    ),
    "panda_cory": Profile(
        peak=0.54, peduncle=0.20, snout=0.26, flat_belly=True, amp=0.065,
        waves=1.0, caudal="fork", dorsal=(0.44, 0.68, 0.46),
        anal=(0.34, 0.54, 0.18), fin_alpha=100,
        eye_u=0.83, eye_y=-0.42, gill_u=0.70,
        markings="panda", scutes=True,
    ),
    "otocinclus": Profile(
        peak=0.58, peduncle=0.13, snout=0.14, amp=0.060,
        caudal="fork", dorsal=(0.36, 0.64, 0.20), anal=(0.42, 0.64, 0.14),
        fin_alpha=74, eye_u=0.85, eye_y=-0.28, gill_u=0.72,
        markings="oto",
    ),
    "honey_gourami": Profile(
        peak=0.52, peduncle=0.17, snout=0.24, amp=0.048,
        waves=1.0, caudal="round", dorsal=(0.26, 0.78, 0.20),
        anal=(0.18, 0.90, 0.50), fin_alpha=92,
        eye_u=0.85, eye_y=-0.30, gill_u=0.70,
        markings="gourami",
    ),
    "cherry_shrimp": Profile(
        peak=0.60, peduncle=0.16, snout=0.20, amp=0.035,
        waves=1.0, caudal="fan", dorsal=None, anal=None,
        fin_alpha=140, eye_u=0.86, eye_y=-0.35,
        markings="shrimp",
    ),
}


def mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    """Linear RGB blend, clamped to byte range."""
    return tuple(max(0, min(255, round(x + (y - x) * t))) for x, y in zip(a, b))


def scale_rgb(c: tuple[int, int, int], f: float) -> tuple[int, int, int]:
    """Brighten (f > 1) or dim (f < 1) a colour without making it garish."""
    return mix(c, (255, 255, 255) if f > 1 else (0, 0, 0), abs(f - 1.0))
