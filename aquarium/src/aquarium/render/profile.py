"""Per-tank look of the render package: waterline, palette, equipment position.

The freshwater profile holds the original values, so the freshwater tank is unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass

from aquarium.core import config as C


@dataclass(frozen=True)
class Profile:
    tank_id: str
    top: int                                  # waterline y
    marine: bool
    water_surf: tuple = (84.0, 138, 118)      # colour near the surface
    water_mid: tuple = (30.0, 86, 84)
    water_deep: tuple = (9.0, 40, 50)
    alpha_base: float = 0.13
    alpha_gain: float = 0.25
    haze: tuple = (98.0, 112, 84)             # turbidity colour
    glow: tuple = (30.0, 44, 36)              # lamp glow in the water
    caustic: tuple = (190.0, 232, 196)
    ray: tuple = (30.0, 44, 36)
    glint: tuple = (132.0, 170, 160)
    surf_glow: tuple = (20.0, 34, 30)
    particles: tuple = ((150, 176, 150), (160, 180, 150), (150, 170, 146),
                        (196, 204, 170), (214, 220, 196), (170, 150, 110))
    fog: tuple = (168, 184, 182)
    murk: tuple = (112.0, 126, 92)
    lamp_warm: tuple = (255.0, 252, 243)
    lamp_cool: tuple = (226.0, 238, 244)
    night: tuple = (66.0, 94, 146)
    led: tuple = (92.0, 98, 92)
    room: tuple = ((30, 27, 25), (10, 9, 9))
    haze_scale: float = 1.0                   # rock / wood haze strength
    depth_cue: tuple = ((0.17, 0.05, 0.05), (0.07, 0.01, 0.02))
    rock_gain: float = 1.0                    # caustic strength on rock
    sand_gain: float = 1.0                    # caustic strength on the sand
    algae_gain: float = 1.0                   # front glass algae film opacity

    @property
    def wh(self) -> int:
        return C.HEIGHT - self.top

    @property
    def outlet(self) -> tuple[int, int]:
        """Filter spray bar: a little under the waterline."""
        if not self.marine:
            return C.FILTER_OUTLET
        return (C.FILTER_OUTLET[0], self.top + 35)

    @property
    def name(self) -> str:
        return "marinerender" if self.marine else "render"


FRESH = Profile("freshwater", C.WATER_TOP, False)


def profile_for(world) -> Profile:
    if getattr(world, "tank_id", "freshwater") != "saltwater":
        return FRESH
    return Profile(
        "saltwater", int(world.terrain.water_top), True,
        water_surf=(92.0, 178, 202), water_mid=(52.0, 148, 204), water_deep=(26.0, 80, 142),
        alpha_base=0.24, alpha_gain=0.26,
        haze=(132.0, 146, 150), glow=(34.0, 58, 84), caustic=(176.0, 224, 244),
        ray=(34.0, 52, 84), glint=(138.0, 176, 204), surf_glow=(18.0, 32, 42),
        particles=((166, 184, 196), (172, 188, 200), (164, 180, 194),
                   (206, 214, 224), (222, 228, 238), (186, 176, 160)),
        fog=(176, 190, 200), murk=(132.0, 146, 150),
        lamp_warm=(250.0, 250, 252), lamp_cool=(236.0, 242, 250),
        night=(58.0, 82, 150), led=(84.0, 96, 128),
        room=((26, 27, 30), (9, 9, 11)),
        haze_scale=0.3, depth_cue=((0.07, 0.03, 0.02), (0.03, 0.0, 0.01)),
        sand_gain=0.5, rock_gain=0.27, algae_gain=0.45,
    )
