"""Fish and shrimp behaviour. Owner: behavior agent. PLACEHOLDER: replace."""
from aquarium.core.protocols import Module


class _Wander:
    def update(self, world, dt):
        t = world.terrain
        for f in world.fish:
            f.vel = f.vel.rotate(world.rng.uniform(-40, 40) * dt)
            f.vel += t.repel(*f.pos) * 60 * dt * max(0.0, 1 - t.clearance(*f.pos) / 40)
            if f.pos.y < t.water_top + 15:
                f.vel.y += 40 * dt
            if f.vel.length() > 0:
                f.vel.scale_to_length(f.species.cruise_speed * f.length_px)
            new = f.pos + f.vel * dt
            if t.in_water(*new):
                f.pos = new
            else:
                f.vel = -f.vel
            f.facing = 1.0 if f.vel.x >= 0 else -1.0


def build(world) -> Module:
    return Module(systems=[_Wander()])
