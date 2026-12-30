"""Saltwater render: waterline, no waterfall or diver effects, cache separation."""

import numpy as np
import pygame

from aquarium.core import config as C
from aquarium.core import events as E
from aquarium.core.world import World
from aquarium.render import build
from aquarium.render.state import RenderState

V = pygame.Vector2


def gray():
    s = pygame.Surface((C.WIDTH, C.HEIGHT))
    s.fill((120, 130, 125))
    return s


def frame(mod, world, n=4):
    for _ in range(n):
        s = gray()
        for l in sorted(mod.layers, key=lambda l: l.z):
            l.draw(s, world)
    return s


def run(mod, world, steps):
    for _ in range(steps):
        world.advance_clock(1 / 60)
        for s in mod.systems:
            s.update(world, 1 / 60)


def test_marine_render_builds_updates_and_draws_all_events():
    w = World(seed=1, tank_id="saltwater")
    mod = build(w)
    assert mod.layers
    run(mod, w, 30)
    w.events.emit(E.FEED, pos=V(700, 300), amount=10)
    w.events.emit(E.TAP_GLASS, pos=V(500, 500), strength=1.0)
    w.events.emit(E.MIST, pos=V(300, 200))
    w.events.emit(E.WATER_CHANGE, fraction=0.25)
    w.events.emit(E.LIGHTS, on=False)
    run(mod, w, 120)
    s = frame(mod, w)
    assert s.get_size() == (C.WIDTH, C.HEIGHT)


def test_marine_render_state_uses_marine_waterline_and_no_air_or_fall():
    w = World(seed=1, tank_id="saltwater")
    st = RenderState(w)
    for _ in range(240):
        st.update(w, 1 / 60)
    assert st.water_top == 180
    assert not st.has_fall and not st.has_air
    assert (st.p_pos[:, 1] >= 180).all()
    assert np.isfinite(st.p_pos).all() and np.isfinite(st.b_pos).all()


def test_marine_waterline_follows_terrain_and_frames_differ_from_freshwater():
    w = World(seed=1, tank_id="saltwater")
    f0 = World(seed=1)
    assert w.terrain.water_top == f0.terrain.water_top == 180
    a, b = frame(build(w), w), frame(build(f0), f0)
    assert pygame.image.tobytes(a, "RGB") != pygame.image.tobytes(b, "RGB")


def test_marine_draw_does_not_change_world_and_zero_dt_is_stable():
    w = World(seed=1, tank_id="saltwater")
    mod = build(w)
    run(mod, w, 20)
    snap = (w.frame, w.sim_minutes, w.light, w.water.turbidity, len(w.fish), len(w.food))
    frame(mod, w)
    assert (w.frame, w.sim_minutes, w.light, w.water.turbidity, len(w.fish), len(w.food)) == snap
    for s in mod.systems:
        s.update(w, 0.0)


def test_freshwater_still_builds_with_waterfall_and_diver_after_marine():
    m = World(seed=1, tank_id="saltwater")
    mm = build(m)
    f = World(seed=1)
    fm = build(f)
    run(fm, f, 60)
    frame(fm, f)
    run(mm, m, 60)
    frame(mm, m)
    st = RenderState(f)
    assert st.water_top == 180 and st.has_fall and st.has_air


def test_marine_render_has_no_waterfall_layers_drawn_without_crash_on_empty_world():
    w = World(seed=1, tank_id="saltwater")
    mod = build(w)
    for fish in list(w.fish):
        w.remove_animal(fish)
    run(mod, w, 10)
    frame(mod, w)


def test_marine_tank_has_a_pump_where_the_current_starts():
    from aquarium.render.pipes import FilterPipes
    outlet = (1215, 215)
    pump, corner = FilterPipes(outlet, True).pipes[-1]
    glass, at = FilterPipes(outlet).pipes[0]
    x, y = outlet[0] + 8, outlet[1]
    assert pump.get_at((x - corner[0], y - corner[1])).a > 240          # solid housing
    assert glass.get_at((x - at[0], y - at[1])).a < 200                 # freshwater keeps its glass pipe
    assert corner[0] + pump.get_width() <= C.WIDTH - 5                  # held on the pane, inside the tank


def test_corals_modelled_in_parallel_equal_the_ones_modelled_alone():
    from concurrent.futures import ThreadPoolExecutor
    from aquarium.scenery import plants_marine as P
    from aquarium.scenery import plants_marine_forms as forms
    jobs = [(kind, seed, w, h, color, lean) for kind, w, h, color, seed, _, _, lean
            in P._plan(World(tank_id="saltwater")) if kind in ("brain", "vase", "cabbage", "frogspawn", "bushy")]
    alone = [forms.sprite(*job)[0] for job in jobs]
    for _ in range(3):
        with ThreadPoolExecutor(8) as pool:
            together = list(pool.map(lambda job: forms.sprite(*job)[0], jobs))
        for job, a, b in zip(jobs, alone, together):
            assert a.shape == b.shape and np.array_equal(a, b), job[0]
