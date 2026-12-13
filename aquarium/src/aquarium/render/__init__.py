"""Water, light and glass rendering. Owner: render agent. PLACEHOLDER: replace."""
from aquarium.core import layers as Z
from aquarium.core.protocols import Module


class _Water:
    z = Z.WATER_BACK

    def draw(self, screen, world):
        top = world.terrain.water_top
        screen.fill((48, 44, 40), (0, 0, screen.get_width(), top))
        screen.fill((26, 70, 62), (0, top, screen.get_width(), screen.get_height() - top))


def build(world) -> Module:
    return Module(layers=[_Water()])
