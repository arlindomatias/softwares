"""Growth forms of the reef, each built as a small 3D model for `plants_marine_render`.

A form is `build(rng, w, h, colour) -> Scene`, about w px wide and h px tall. The seed changes the
number, layout and proportions of its parts.
"""
from __future__ import annotations

import math
from typing import Callable

import numpy as np

from .plants_marine_render import (DENSITY, EYE, F, RGB, TAU, UP, Scene, grid_normals, jitter, lin,
                                   mix, noise, ring_noise, smooth, spots, tone, tubes, unit)

GOLDEN = 2.39996


def _v(*xyz) -> np.ndarray:
    return np.array(xyz, F)


def _thetas(n: int) -> np.ndarray:
    return (np.arange(n) / n * TAU).astype(F)


# ------------------------------------------------------------------ shared parts
def crust(scene: Scene, rng: np.random.Generator, rx: float, rz: float, h: float, colour: RGB,
          swell=(), x: float = 0.0, z: float = 0.0, rough: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """Lumpy living crust that creeps over the rock and swells up around the stems."""
    rows, cols = max(10, int(max(rx, h) * DENSITY * 1.15)), max(24, int(TAU * rx * DENSITY * 0.9))
    s = np.linspace(0, 1, rows).astype(F)[:, None]
    th = _thetas(cols)[None]
    out = 1 + 0.40 * ring_noise(rng, cols, 7) + 0.14 * ring_noise(rng, cols, 19)
    px, pz = s * out * rx * np.cos(th), s * out * rz * np.sin(th)
    shape = (rows, cols)
    edge = np.sqrt(np.clip(1 - s**2.4, 0, 1))
    y = h * edge * (1 + 0.55 * noise(rng, shape, 3, 9))
    for bx, bz, r in swell:
        y = y + edge * r * 0.9 * np.exp(-((px + x - bx) ** 2 + (pz + z - bz) ** 2) / (r * 1.3) ** 2)
    knob = noise(rng, shape, max(3, rx / 3.2), max(8, rx * 1.4))
    y = y + edge * rough * 0.9 * knob - 2.0 * s**4
    p = np.stack([px + x, y, pz + z], -1).astype(F)
    n = grid_normals(p)
    n = np.where(n[..., 1:2] < 0, -n, n)
    rgb = mix(lin(tone(colour, dark=0.35)), lin(tone(colour, light=0.10)), np.clip(0.45 + 0.55 * knob, 0, 1))
    rock = mix(lin((140, 128, 116)), lin((146, 112, 128)), smooth(-0.3, 0.5, noise(rng, shape, 2, 6)))
    patchy = 0.25 * noise(rng, shape, 4, 12)               # towards its rim the crust becomes the rock itself
    rgb = mix(rgb, rock, smooth(0.30, 0.80, s + patchy) * 0.9)
    scene.add(p, n, rgb, 0.1, np.clip(0.86 + 0.25 * knob, 0.5, 1.1))
    return p, n


def _hollow(scene: Scene, rng: np.random.Generator, base, top, bend, r0: float, r1: float, colour: RGB,
            belly: float = 0.0, ridges: int = 0, wall: float | None = None) -> None:
    """One hollow sponge: outer wall, rounded lip and inner wall as one sheet."""
    base, top, bend = (np.array(v, F) for v in (base, top, bend))
    length = float(np.linalg.norm(top - base))
    d = DENSITY
    wall = wall or 0.12 * r1 + 0.6
    deep_len = min(r1 * 2.2, length * 0.8)
    rows_out, rows_lip, rows_in = int(length * d * 1.1), max(10, int(wall * 4 * d)), int(deep_len * d * 0.8)
    rows = rows_out + rows_lip + rows_in
    big = max(r0, r1) * (1 + belly)
    cols = int(TAU * big * d)
    th = _thetas(cols)
    lip = np.linspace(0, math.pi, rows_lip)
    dn = np.linspace(0, 1, rows_in)
    t = np.concatenate([np.linspace(0, 1, rows_out), 1 + np.sin(lip) * wall / length,
                        1 - dn * deep_len / length]).astype(F)
    inset = np.concatenate([np.zeros(rows_out), (1 - np.cos(lip)) * wall,
                            2 * wall + 0.25 * r1 * dn**1.5]).astype(F)
    outer = np.concatenate([np.ones(rows_out + rows_lip), 1 - dn * 0.8]).astype(F)
    deep = np.concatenate([np.zeros(rows_out + rows_lip // 2),
                           np.linspace(0, 0.12, rows_lip - rows_lip // 2), 0.12 + dn * 0.88]).astype(F)
    tc = np.clip(t, 0, 1.05)
    q = tc[:, None]
    c = (1 - q) ** 2 * base + 2 * (1 - q) * q * bend + q * q * top
    sway = noise(rng, (rows_out, 3), 3, 3)[:, :2] * r1 * (0.36 if not belly else 0.1)
    si = np.clip((tc * (rows_out - 1)).astype(int), 0, rows_out - 1)
    c[:, 0] += sway[si, 0]
    c[:, 2] += sway[si, 1]
    tan = unit(2 * (1 - q) * (bend - base) + 2 * q * (top - bend))
    e1 = unit(np.cross(tan, _v(0, 0, 1)))
    e2 = np.cross(e1, tan)
    girth = (r0 + (r1 - r0) * smooth(0.05, 0.85, tc) + r0 * 0.5 * np.exp(-tc * length / (r0 * 0.6))
             + r1 * 0.13 * smooth(0.86, 1.0, tc) * (not belly))
    girth = girth * (1 + belly * np.sin(np.pi * np.clip(tc, 0, 0.999) ** 0.8) ** 1.3)
    girth *= 1 + 0.12 * noise(rng, (rows_out, 3), max(3, length / 17), 3)[si, 0]
    shape = (rows_out, cols)
    lumps = noise(rng, shape, 3, 4) * 0.12 + noise(rng, shape, max(3, length / 9), 8) * 0.09
    around = TAU * big
    wr = 1 - np.abs(noise(rng, shape, max(4, length / 11), max(9, big * 1.15))) * 1.7
    kn = noise(rng, shape, length / 3.0, around / 3.2)
    pore = spots(rng, shape, length / 1.1, around / 1.1, 0.08)
    pore *= smooth(-0.7, 0.5, noise(rng, shape, max(2, length / 9), 7))
    cone = spots(rng, shape, length / 1.9, around / 1.9, 0.13)
    skin = 0.55 * wr + 0.45 * kn + 0.75 * cone - 0.8 * pore
    if ridges:
        # Uneven upright buttresses that split, merge and break into knobs.
        wander = th[None] + 0.35 * noise(rng, shape, 3, 5)
        rib = np.abs(np.sin(wander * ridges / 2 + 1.5 * noise(rng, shape, 2, 7))) ** 0.8
        rib = rib * (0.7 + 0.7 * noise(rng, shape, max(4, length / 5), ridges * 1.4))
        lumps = lumps + 0.11 * (rib - 0.6)
        skin = skin + 1.3 * (rib - 0.6)
    rr = girth[:, None] * (1 + lumps[si] * outer[:, None])
    rr = rr + skin[si] * outer[:, None] * 0.8 - inset[:, None]
    mouth = (ring_noise(rng, cols, 4) * 0.24 + ring_noise(rng, cols, 9) * 0.09) * r1
    shift = smooth(0.55, 1.0, tc)[:, None] * mouth
    p = (c[:, None] + tan[:, None] * shift[..., None]
         + rr[..., None] * (np.cos(th)[None, :, None] * e1[:, None] + np.sin(th)[None, :, None] * e2[:, None]))
    n = grid_normals(p)
    body = mix(lin(tone(colour, dark=0.10)), lin(tone(colour, light=0.35)), np.clip(0.18 + 0.36 * skin, 0, 0.9))
    body = mix(body, lin(tone(colour, dark=0.55)), pore * 0.6)
    body = mix(body, lin(tone(colour, dark=0.22, grey=0.2)), smooth(0.1, 0.9, noise(rng, shape, max(3, length / 22), 5)) * 0.5)
    low = np.exp(-np.linspace(0, 1, rows_out) * length / 13).astype(F)[:, None]
    body = mix(body, lin(tone(colour, dark=0.35, grey=0.35)), low * 0.7 * np.ones(cols, F))
    one = np.ones(cols, F)
    edge = (smooth(1 - 9 / length, 1.0, tc) * (1 - np.clip(deep * 4, 0, 1)))[:, None] * one
    rgb = mix(body[si], lin(tone(colour, light=0.42)), edge * 0.5)
    rgb = mix(rgb, lin(tone(colour, dark=0.7)), np.clip(deep * 2.2, 0, 1)[:, None] * one)
    scene.add(p, n, rgb, 0.16 + 0.4 * edge, (1 - 0.35 * pore[si]) * np.exp(-deep * 4.2)[:, None])


def grow(rng: np.random.Generator, root: np.ndarray, d: np.ndarray, length: float, radius: float,
         gens: int, kids: tuple[int, int] = (2, 3), spread: float = 0.6, up: float = 0.3,
         shrink: float = 0.78, thin: float = 0.86, flat: float = 1.0, start: float = 0.55,
         wild: float = 0.12) -> dict[str, np.ndarray]:
    """Forking branches, one generation at a time. Returns curves a-b-c, radii,
    generation and the index of the mother branch."""
    out = {k: [] for k in ("a", "b", "c", "r0", "r1", "g", "p")}
    mother, count = np.arange(len(root)), 0
    a, d = root.astype(F), unit(d.astype(F))
    r = np.full(len(a), radius, F) * rng.uniform(0.85, 1.12, len(a)).astype(F)
    size = np.full(len(a), length, F)
    for g in range(gens):
        m = len(a)
        reach = size * rng.uniform(0.72, 1.25, m).astype(F)
        side = rng.normal(size=(m, 3)).astype(F) * _v(1, 1, flat)
        b = a + (d * 0.5 + side * wild) * reach[:, None]
        end = unit(d + _v(0, up * 0.6, 0) + side * wild * 0.6)
        c = b + end * reach[:, None] * 0.5
        r1 = r * thin
        for k, v in zip(out, (a, b, c, r, r1, np.full(m, g), mother)):
            out[k].append(v)
        if g == gens - 1:
            break
        n = rng.integers(kids[0], kids[1] + 1, m)
        who = np.repeat(np.arange(m), n)
        first = np.arange(len(who)) == np.repeat(np.cumsum(n) - n, n)
        mother = who + count
        count += m
        t = np.where(first, 0.97, rng.uniform(start, 0.95, len(who))).astype(F)[:, None]
        pos = (1 - t) ** 2 * a[who] + 2 * t * (1 - t) * b[who] + t * t * c[who]
        rand = unit(np.cross(end[who], rng.normal(size=(len(who), 3)).astype(F)) * _v(1, 1, flat))
        ang = np.where(first, 0.35, 1.0) * spread * rng.uniform(0.75, 1.25, len(who))
        ang = ang.astype(F)[:, None]
        d = unit(end[who] * np.cos(ang) + rand * np.sin(ang) + _v(0, up, 0))
        a, r = pos, r1[who] * np.where(first, 1.0, 0.9).astype(F)
        size = size[who] * shrink
    return {k: np.concatenate(v) for k, v in out.items()}


def fit(k: dict[str, np.ndarray], w: float, h: float) -> None:
    """Stretch a skeleton to the wanted width and height; thickness stays."""
    lo, hi = np.quantile(k["c"], 0.015, axis=0), np.quantile(k["c"], 0.985, axis=0)
    ok = ((k["c"] >= lo - 4) & (k["c"] <= hi + 4)).all(1) | (k["g"] == 0)
    for _ in range(int(k["g"].max())):        # a dropped branch takes its twigs along
        ok &= ok[k["p"]]
    for key in k:
        k[key] = k[key][ok]
    lo, hi = k["c"].min(0) - 2, k["c"].max(0) + 2
    s = _v(w / max(1.0, hi[0] - lo[0]), h / max(1.0, float(hi[1])), 1)
    s[2] = min(s[0], s[1])
    for key in "abc":
        k[key] = k[key] * s


def _fan_roots(rng: np.random.Generator, n: int, spread: float, rx: float, depth: float = 0.6):
    """Stem bases and directions that open like a bouquet."""
    f = (np.arange(n) + 0.5) / n * 2 - 1
    x = f + rng.uniform(-0.12, 0.12, n)
    z = rng.uniform(-1, 1, n) * depth
    root = np.stack([x * rx, np.zeros(n), z * rx * 0.7], 1)
    return root, np.stack([np.sin(x * spread), np.cos(x * spread) + 0.15, z * spread * 0.8], 1)


def colonize(rng: np.random.Generator, goals: np.ndarray, root: np.ndarray, step: float, kill: float,
             reach: float = 1e9,
             parent: np.ndarray | None = None, rounds: int = 110) -> tuple[np.ndarray, np.ndarray]:
    """Space colonisation: twigs grow towards free space and never cross. Returns nodes, parents."""
    nodes = root.astype(F)
    parent = np.full(len(root), -1) if parent is None else parent
    goals = goals.astype(F)
    for _ in range(rounds):
        if not len(goals):
            break
        d2 = (goals * goals).sum(1)[:, None] + (nodes * nodes).sum(1)[None] - 2 * goals @ nodes.T
        near = d2.argmin(1)
        ok = d2.min(1) < max(reach * reach, float(d2.min()) + 1)
        near, pulled = near[ok], goals[ok]
        pull = np.zeros_like(nodes)
        np.add.at(pull, near, unit(pulled - nodes[near]))
        grow_from = np.unique(near)
        new = nodes[grow_from] + step * unit(pull[grow_from] + rng.normal(0, 0.25, (len(grow_from), 3)).astype(F))
        dn = ((goals[:, None] - new[None]) ** 2).sum(-1).min(1)
        goals = goals[(np.minimum(dn, d2.min(1)) > kill * kill)]
        nodes, parent = np.concatenate([nodes, new]), np.concatenate([parent, grow_from])
    return nodes, parent


def _pipe(nodes: np.ndarray, parent: np.ndarray, tip: float, power: float, cap: float) -> np.ndarray:
    """Radius of every node from the number of twigs it feeds."""
    load = np.zeros(len(nodes), F)
    leafy = np.bincount(parent[parent >= 0], minlength=len(nodes)) == 0
    load[leafy] = 1
    for i in range(len(nodes) - 1, -1, -1):
        if parent[i] >= 0:
            load[parent[i]] += load[i]
    return np.minimum(tip * np.maximum(load, 1) ** power, cap)


def sheet(scene: Scene, rng: np.random.Generator, centre, az: float, span: float, size: float,
          rise: float, colour: RGB, ruffle: float = 0.1, curl: float = 0.25, folds: float = 5,
          rim: float = 0.45, inner: float = 0.08, grain: float = 0.5) -> None:
    """Thin ruffled plate: a fan of `span` radians round `az`, rising outward from `centre`."""
    full = span > 6.2
    rows, cols = int(size * DENSITY * 1.15), int(span * size * DENSITY * 0.95)
    s = np.linspace(inner, 1, rows).astype(F)[:, None]
    f = np.linspace(-1, 1, cols, endpoint=not full).astype(F)[None]
    cells = max(3, int(folds * span / 2))
    wave = noise(rng, (4, cols), 1, cells, full)[1] + 0.45 * noise(rng, (4, cols), 1, cells * 2 + 1, full)[1]
    lobe = 1 + 0.24 * noise(rng, (4, cols), 1, max(3, cells // 2), full)[1] + 0.05 * noise(rng, (4, cols), 1, cells * 4, full)[1]
    if not full:
        lobe = lobe * (1 - 0.65 * np.abs(f) ** 5)
    shape = (rows, cols)
    ang = az + f * span / 2 + 0.10 * noise(rng, shape, 3, cells, full) * s
    r = size * s * lobe * (1 - curl * 0.35 * s**2)
    lumps = noise(rng, shape, max(3, size / 7), max(4, span * size / 8), full)
    y = size * (rise * s * (1 - 0.2 * s) + curl * s**3 + ruffle * wave * s**2.2) + 0.5 * lumps
    y = y + 0.25 * np.sin(s * size * 0.9 + 1.5 * lumps)
    p = np.stack([centre[0] + r * np.cos(ang), centre[1] + y, centre[2] + r * np.sin(ang) * 0.9], -1).astype(F)
    n = grid_normals(p, full)
    fine = spots(rng, shape, size / 1.7, max(3, span * size / 2.2), 0.28 * grain * 2)
    rgb = mix(lin(tone(colour, dark=0.22)), lin(tone(colour, light=0.12)), np.clip(0.5 + 0.45 * lumps, 0, 1))
    rgb = mix(rgb, lin(tone(colour, light=0.45)), fine * 0.55 * grain)
    edge = smooth(1 - 3.2 / size - 0.04, 1 - 0.8 / size, s) * np.ones(cols, F)
    rgb = mix(rgb, lin(tone(colour, light=0.68)), edge * rim * 1.6)
    scene.add(p, n, rgb, 0.18 + 0.35 * edge, np.clip(0.55 + 0.6 * s, 0, 1) * (0.93 + 0.10 * lumps))


def discs(scene: Scene, rng: np.random.Generator, at: np.ndarray, face: np.ndarray, radius: np.ndarray,
          inner: np.ndarray, outer: np.ndarray, *, ribs: int = 0, fringe: float = 0.0, cup: float = 0.25,
          wavy: float = 0.0) -> None:
    """Many polyp discs in one go: centre mouth, inner colour, outer ring, optional tentacle fringe."""
    m = len(at)
    rmax = float(radius.max())
    rows, cols = max(5, int(rmax * DENSITY * 1.1)), max(16, int(TAU * rmax * DENSITY))
    s = ((np.arange(rows) + 0.5) / rows).astype(F)[None, :, None]
    th = _thetas(cols)[None, None]
    ph = rng.uniform(0, TAU, (3, m)).astype(F)[:, :, None, None]
    edge = 1 + wavy * (0.5 * np.sin(3 * th + ph[0]) + 0.35 * np.sin(5 * th + ph[1]) + 0.2 * np.sin(11 * th + ph[2]))
    rad = radius[:, None, None] * s * edge
    lift = radius[:, None, None] * (cup * s**2 - 1.2 * cup * s**6 + wavy * 1.3 * s**3 * np.sin(4 * th + ph[1]))
    lift = lift + radius[:, None, None] * 0.13 * np.exp(-(s / 0.16) ** 2)
    if ribs:
        rib = np.cos(ribs * th + ph[0] * 0.2)
        lift = lift + 0.32 * rib * smooth(0.15, 0.5, s)
    up = unit(face)
    e1 = unit(np.cross(up, rng.normal(size=(m, 3)).astype(F)))
    e2 = np.cross(up, e1)
    x, z = rad * np.cos(th), rad * np.sin(th)
    p = (at[:, None, None] + x[..., None] * e1[:, None, None] + z[..., None] * e2[:, None, None]
         + (lift * np.ones_like(x))[..., None] * up[:, None, None])
    n = unit(np.cross(np.gradient(p, axis=1), np.roll(p, -1, 2) - np.roll(p, 1, 2)))
    ci, co = inner[:, None, None], outer[:, None, None]
    ring = smooth(0.42, 0.62, s) * np.ones_like(x)
    rgb = mix(np.broadcast_to(ci, p.shape), np.broadcast_to(co, p.shape), ring)
    if ribs:
        rgb = mix(rgb, np.minimum(rgb * 1.7 + 0.04, 1), np.clip(rib, 0, 1) * 0.55 * smooth(0.2, 0.6, s))
        rgb = mix(rgb, rgb * 0.6, np.clip(-rib, 0, 1) * 0.6 * smooth(0.2, 0.6, s))
    rgb = mix(rgb, np.minimum(ci * 1.6 + 0.06, 1), np.exp(-(s / 0.15) ** 2) * np.ones_like(x) * 0.8)
    dark = np.exp(-((s - 0.24) / 0.08) ** 2)
    scene.add(p, n, rgb, 0.22, (1 - 0.35 * dark) * np.ones_like(x))
    if fringe:
        arms = 14
        a = (_thetas(arms)[None] + ph[0][:, :, 0]).ravel()
        who = np.repeat(np.arange(m), arms)
        out = e1[who] * np.cos(a)[:, None] + e2[who] * np.sin(a)[:, None]
        R = radius[who][:, None]
        root = at[who] + out * R * 0.86 + up[who] * R * cup * 0.4
        reach = fringe * rng.uniform(0.7, 1.2, len(who)).astype(F)[:, None] * R
        tip = root + (out + up[who] * 0.35) * reach
        tubes(scene, rng, root, (root + tip) / 2 + up[who] * reach * 0.25, tip, 0.42, 0.3,
              outer[who] * 0.8, np.minimum(outer[who] * 1.5 + 0.05, 1), glow=0.4)


def _scatter(n: int, rng: np.random.Generator, wobble: float = 0.25) -> tuple[np.ndarray, np.ndarray]:
    """Even golden-angle scatter on the unit disc."""
    r = np.sqrt((np.arange(n) + 0.5) / n)
    a = np.arange(n) * GOLDEN + rng.uniform(0, TAU)
    x, z = r * np.cos(a), r * np.sin(a)
    k = wobble / math.sqrt(n)
    return x + rng.normal(0, k, n), z + rng.normal(0, k, n)


# ------------------------------------------------------------------ sponges
def tube_sponge(rng, w: float, h: float, colour: RGB) -> Scene:
    scene = Scene()
    n = int(rng.integers(4, 7))
    slot = np.linspace(-1, 1, n) + rng.uniform(-0.18, 0.18, n)
    tall = 1 - 0.62 * np.abs(slot - rng.uniform(-0.3, 0.3)) ** 0.9 * rng.uniform(0.75, 1.15, n)
    tall = np.clip(tall / tall.max(), 0.22, 1)
    spots_ = []
    girth = w * 0.115
    for i in range(n):
        hi = tall[i] * h * 0.9
        front = (1 - tall[i]) * w * 0.20 + rng.uniform(-3, 3)
        r1 = girth * (0.62 + 0.42 * tall[i]) * rng.uniform(0.88, 1.12)
        r0 = r1 * rng.uniform(0.55, 0.7)
        bx = slot[i] * w * 0.17
        tx = slot[i] * w * 0.34
        bend = (bx + (tx - bx) * 0.15 + rng.uniform(-0.09, 0.09) * w, hi * 0.6, front * 0.5 - 4)
        _hollow(scene, rng, (bx, 0, front * 0.6), (tx, hi, front + 5), bend, r0, r1, jitter(rng, colour, 0.08))
        spots_.append((bx, front * 0.6, r0))
    crust(scene, rng, w * 0.34, w * 0.17, 5.5, tone(colour, dark=0.12), spots_, z=3)
    return scene


def barrel_sponge(rng, w: float, h: float, colour: RGB) -> Scene:
    """One big rough vase with a wide mouth, and a young one budding at its side."""
    scene = Scene()
    side = -1 if rng.random() < 0.5 else 1
    r = w * 0.31
    hi = h * 0.74
    _hollow(scene, rng, (-side * w * 0.10, 0, 0), (-side * w * 0.13, hi, 3), (-side * w * 0.07, hi * 0.5, 0),
            r * 0.62, r * 0.86, colour, belly=0.20, ridges=int(rng.integers(15, 21)), wall=r * 0.13)
    r2 = r * rng.uniform(0.42, 0.52)
    h2 = hi * rng.uniform(0.42, 0.55)
    _hollow(scene, rng, (side * w * 0.24, 0, 7), (side * w * 0.32, h2, 11), (side * w * 0.25, h2 * 0.5, 9),
            r2 * 0.6, r2 * 0.9, jitter(rng, colour, 0.1), belly=0.18, ridges=11, wall=r2 * 0.16)
    crust(scene, rng, w * 0.36, w * 0.18, 5, tone(colour, dark=0.2), [(-side * w * 0.1, 0, r * 0.6)], z=4)
    return scene


# ------------------------------------------------------------------ leather corals
def _toadstool(scene: Scene, rng, x0: float, z0: float, r: float, h: float, colour: RGB) -> None:
    """Folded cap on a fleshy stalk, felted with fine polyps."""
    drop = r * 0.30
    ctrl = np.array([  # radius, height, from the cap centre, over the margin, down the stalk
        (0, h - drop * 0.8), (r * 0.27, h - drop * 0.35), (r * 0.54, h), (r * 0.78, h - drop * 0.15),
        (r * 0.93, h - drop * 0.55), (r, h - drop * 1.05), (r * 0.97, h - drop * 1.35),
        (r * 0.87, h - drop * 1.3), (r * 0.69, h - drop * 1.2), (r * 0.48, h - drop * 1.35),
        (r * 0.36, h - drop * 1.8), (r * 0.31, h * 0.44), (r * 0.31, h * 0.26), (r * 0.33, h * 0.12),
        (r * 0.37, h * 0.04), (r * 0.43, 0)], F)
    k = len(ctrl)
    pts = np.vstack([ctrl[0] * [-1, 1], ctrl, ctrl[-1] * 2 - ctrl[-2]])
    arc = float(np.linalg.norm(np.diff(ctrl, axis=0), axis=1).sum())
    u = np.interp(np.linspace(0, 1, int(arc * DENSITY * 1.3)),
                  np.append(0, np.cumsum(np.linalg.norm(np.diff(ctrl, axis=0), axis=1))) / arc, np.arange(k))
    u = np.minimum(u, k - 1 - 1e-4)
    i = u.astype(int)
    f = (u - i)[:, None]
    a, b, c, d = pts[i], pts[i + 1], pts[i + 2], pts[i + 3]
    prof = 0.5 * (2 * b + (c - a) * f + (2 * a - 5 * b + 4 * c - d) * f**2 + (3 * b - a - 3 * c + d) * f**3)
    rad, hgt = prof[:, 0].astype(F)[:, None], prof[:, 1].astype(F)[:, None]
    u = u.astype(F)[:, None]
    cols = int(TAU * r * DENSITY * 1.1)
    shape = (len(u), cols)
    th = _thetas(cols)[None]
    cap = 1 - smooth(8.0, 10.6, u)
    reach = np.clip(rad / r, 0, 1)
    warp = th + 0.30 * ring_noise(rng, cols, 5)
    ph = rng.uniform(0, TAU, 3)
    lobes = int(rng.integers(6, 10))
    wave = 0.62 * np.sin(lobes * warp + ph[0]) + 0.25 * np.sin((lobes + 5) * warp + ph[1])
    wave = wave + 0.75 * ring_noise(rng, cols, 9) + 0.3 * ring_noise(rng, cols, 19)
    at = rng.uniform(0.6, 2.5, 2)
    tuck = np.clip(np.exp(-((th - at[0]) / 0.20) ** 2) + 0.7 * np.exp(-((th - at[1]) / 0.15) ** 2), 0, 1)
    wave = wave * (1 - tuck) + 1.2 * tuck
    rr = rad * (1 + cap * (0.07 * np.sin(2 * th + ph[2]) - 0.06 * wave - 0.13 * tuck) * reach**2)
    y = hgt + cap * wave * r * 0.155 * reach**2
    y = y + cap * (1 - smooth(3, 7, u)) * r * 0.045 * noise(rng, shape, 16, 9) * smooth(0, 1, u)
    stalk, foot = smooth(9.0, 11.0, u), smooth(12.0, 15.0, u)
    toes = ring_noise(rng, cols, 8) + 0.5 * ring_noise(rng, cols, 17)
    y = y + smooth(11.0, 14.0, u) * 2.6 * toes * (1 - 0.3 * foot)
    rr = rr * (1 + stalk * 0.09 * noise(rng, shape, 9, 5) + foot * 0.34 * toes)
    rr = rr + stalk * (0.9 * noise(rng, shape, 50, 7) - 1.3 * np.abs(noise(rng, shape, 16, 15)))
    lean = rng.uniform(-0.12, 0.12) * r
    lift = np.clip(hgt / h, 0, 1)
    x = x0 + rr * np.cos(th) + lean * lift**1.6
    z = z0 + rr * np.sin(th) * (0.80 + 0.15 * stalk)
    fold = 1 - 0.50 * cap * reach**1.5 * smooth(-0.1, 1.2, wave)
    p = np.stack([x, y, z], -1).astype(F)
    n = grid_normals(p)
    if (n[:len(u) // 5, :, 1]).mean() < 0:
        n = -n
    mottled = noise(rng, shape, 34, 26)
    rgb = mix(lin(tone(colour, dark=0.25)), lin(tone(colour, dark=0.08)), np.clip(0.5 + 0.5 * mottled, 0, 1))
    one = np.ones(cols, F)
    rgb = mix(rgb, lin(tone(colour, light=0.12)), smooth(5.0, 7.0, u) * one * 0.8)
    margin = np.exp(-((u - 5.0) / 0.9) ** 2) * one
    rgb = mix(rgb, lin(tone(colour, light=0.4)), margin * 0.5)
    scene.add(p, n, rgb, 0.12 + 0.35 * margin + 0.2 * stalk, fold)

    # Polyps: an even scatter over the cap and round the margin, each a hair with a pale star.
    m = int(1.05 * r * r) + 200
    q = (np.arange(m) + 0.5) / m
    ang = (np.arange(m) * GOLDEN + rng.normal(0, 0.05, m)) % TAU
    edge = np.sqrt(q) * 1.05
    top = np.interp(edge, [0, .27, .54, .75, .9, 1.0, 1.05], [0, 1, 2, 3, 4, 5, 5.7])
    ri = np.clip(np.searchsorted(u[:, 0], top), 0, len(u) - 1)
    ci = (ang / TAU * cols).astype(int) % cols
    root, nr = p[ri, ci], n[ri, ci]
    out = np.stack([np.cos(ang), np.zeros(m), np.sin(ang)], 1).astype(F)
    e = smooth(0.6, 1.0, edge).astype(F)[:, None]
    d = unit(nr + out * 0.35 * e - _v(0, 0.3, 0) * e + rng.normal(0, 0.22, (m, 3)).astype(F))
    patch = noise(rng, (64, 64), 5, 5)[(q * 63).astype(int), (ang / TAU * 63).astype(int)]
    size = (2.3 + 0.9 * e[:, 0] + 1.3 * patch + rng.normal(0, 0.3, m)).clip(0.7, 4.0).astype(F)[:, None]
    tip = root + d * size
    shade = np.broadcast_to(fold, shape)[ri, ci]
    pale = lin(tone(colour, light=0.42)) * (0.9 + 0.25 * rng.random((m, 1)).astype(F))
    tubes(scene, rng, root, root + d * size * 0.5, tip, 0.24, 0.22, lin(tone(colour, light=0.1)), pale,
          glow=0.35, cav0=0.7 * shade)
    arms = 6
    a = (np.arange(arms) / arms * TAU + rng.uniform(0, 1, (m, 1))).astype(F).ravel()
    who = np.repeat(np.arange(m), arms)
    e1 = unit(np.cross(d, unit(rng.normal(size=(m, 3)).astype(F))))
    e2 = np.cross(d, e1)
    o = e1[who] * np.cos(a)[:, None] + e2[who] * np.sin(a)[:, None]
    steps = np.linspace(0.1, 0.85, 4).astype(F)[None, :, None]
    star = tip[who][:, None] + o[:, None] * steps + d[who][:, None] * 0.35 * steps
    nn = np.broadcast_to(unit(d[who] * 0.8 + o * 0.4)[:, None], star.shape)
    scene.add(star, nn, pale[who][:, None], 0.4, shade[who][:, None])


def leather(rng, w: float, h: float, colour: RGB) -> Scene:
    scene = Scene()
    _toadstool(scene, rng, 0, 0, w * 0.47, h * 0.72, colour)
    crust(scene, rng, w * 0.22, w * 0.14, 3.5, tone(colour, dark=0.2))
    return scene


def leather_group(rng, w: float, h: float, colour: RGB) -> Scene:
    """Four or five toadstools of different age on one foot."""
    scene = Scene()
    side = -1 if rng.random() < 0.5 else 1
    rows = [(-side * 0.12, -8, 0.35, 0.80), (side * 0.23, 4, 0.26, 0.56), (-side * 0.29, 16, 0.21, 0.37),
            (side * 0.08, 24, 0.19, 0.28)]
    if rng.random() < 0.6:
        rows.append((side * 0.37, 28, 0.12, 0.15))
    for x, z, r, hi in rows:
        _toadstool(scene, rng, x * w, z, r * w, hi * h * rng.uniform(0.94, 1.04), jitter(rng, colour, 0.07))
    crust(scene, rng, w * 0.36, w * 0.2, 5, tone(colour, dark=0.3), z=8)
    return scene


# ------------------------------------------------------------------ stony corals
def _coral(scene: Scene, rng, k: dict[str, np.ndarray], colour: RGB, gens: int, bump: float, cell: float,
           pale: float = 0.55) -> None:
    age = k["g"] / max(1, gens - 1)
    dark, mid, light = lin(tone(colour, dark=0.42)), lin(colour), lin(tone(colour, light=0.18))
    ramp = lambda t: np.where(t[:, None] < 0.5, mix(dark, mid, t * 2), mix(mid, light, t * 2 - 1))  # noqa: E731
    last = k["g"] == gens - 1
    for pick, tip in ((~last, 0.0), (last, 8.0)):
        s = {n: v[pick] for n, v in k.items()}
        tubes(scene, rng, s["a"], s["b"], s["c"], s["r0"], s["r1"], ramp(age[pick]),
              ramp(np.minimum(1, age[pick] + 1 / gens)), bump=bump, cell=cell, tip=tip,
              tip_col=tone(colour, light=pale), cav0=np.where(age[pick] < 0.3, 0.7, 0.9), vary=0.08)


def staghorn(rng, w: float, h: float, colour: RGB) -> Scene:
    """Open thicket of long antlers with pale tips."""
    scene = Scene()
    thick = 2.2 + w * 0.0095
    root, d = _fan_roots(rng, int(rng.integers(10, 14)) + int(w > 180) * 3, 1.05, w * 0.17)
    k = grow(rng, root, d, h * 0.34, thick, 4, (2, 3), 0.62, 0.20, 0.78, 0.83, start=0.35)
    fit(k, w * 0.97, h * 0.90)
    k["r1"] = np.where(k["g"] == 3, k["r1"] * 0.62, k["r1"])
    _coral(scene, rng, k, colour, 4, 0.55, 2.3)
    crust(scene, rng, w * 0.24, w * 0.13, 5, tone(colour, dark=0.35),
          [(x, z, thick) for x, _, z in root], rough=1.4)
    return scene


def bushy(rng, w: float, h: float, colour: RGB) -> Scene:
    """Tight cushion of short finger-like branches."""
    scene = Scene()
    n = int(20 + w * 0.16)
    x, z = _scatter(n, rng)
    root = np.stack([x * w * 0.15, np.zeros(n), z * w * 0.10], 1)
    d = np.stack([x * 1.25, 1.05 - 0.55 * (x * x + z * z), z * 1.1], 1)
    k = grow(rng, root, d, h * 0.42, 1.7 + w * 0.010, 3, (2, 4), 0.55, 0.12, 0.62, 0.90, start=0.55)
    fit(k, w * 0.97, h * 0.86)
    k["r1"] = np.where(k["g"] == 2, k["r1"] * 0.72, k["r1"])
    _coral(scene, rng, k, colour, 3, 0.5, 2.1, 0.55)
    crust(scene, rng, w * 0.22, w * 0.14, 4, tone(colour, dark=0.35), rough=1.3)
    return scene


def table(rng, w: float, h: float, colour: RGB) -> Scene:
    """Table coral: a thin plate on a stout foot, carpeted with short upright branchlets."""
    scene = Scene()
    side = -1 if rng.random() < 0.5 else 1
    tiers = [(-side * 0.02, h * 0.62, w * 0.47, 0.0), (side * 0.14, h * 0.34, w * 0.27, 12.0)]
    if rng.random() < 0.5:
        tiers.append((-side * 0.24, h * 0.24, w * 0.19, 16.0))
    foot = _v(-side * w * 0.05, 0, 0)
    for cx, cy, r, cz in tiers:
        cols = 180
        ring = r * (0.94 + 0.20 * ring_noise(rng, cols, 5) + 0.10 * ring_noise(rng, cols, 13))
        rows, wide = int(r * DENSITY * 1.05), int(TAU * r * DENSITY * 0.8)
        s = np.linspace(0, 1, rows).astype(F)[:, None]
        th = _thetas(wide)[None]
        edge = np.interp(th[0], np.linspace(0, TAU, cols + 1), np.append(ring, ring[0])).astype(F)
        roll = 0.10 * noise(rng, (rows, wide), 2, 5) * r * s
        tilt = side * rng.uniform(0.03, 0.13)
        x = cx * w + s * edge * np.cos(th)
        z = cz + s * edge * np.sin(th) * 0.86
        top = cy + 0.07 * r * s**2 + roll + (x - cx * w) * tilt
        shape = (rows, wide)
        base = mix(lin(tone(colour, dark=0.35)), lin(tone(colour, dark=0.1)), 0.5 + 0.5 * noise(rng, shape, r / 5, r))
        rim = smooth(0.90, 0.99, s) * np.ones(wide, F)
        for off, dim in ((0.0, 1.0), (-1.7, 0.55)):
            y = top + off * np.sqrt(np.clip(1 - s**8, 0, 1)) - (off < 0) * 3.5 * (1 - s) ** 2
            p = np.stack([x, y, z], -1).astype(F)
            scene.add(p, grid_normals(p), mix(base, lin(tone(colour, light=0.5)), rim * 0.8) * F(dim), 0.12 + 0.2 * rim, 1.0)
        m = int(r * r * 0.27)
        ux, uz = _scatter(m, rng, 0.35)
        rr, aa = np.hypot(ux, uz).clip(0, 1), np.arctan2(uz, ux) % TAU
        ri, ci = (rr * (rows - 1)).astype(int), (aa / TAU * wide).astype(int) % wide
        root = np.stack([np.broadcast_to(x, shape)[ri, ci], top[ri, ci], np.broadcast_to(z, shape)[ri, ci]], 1).astype(F)
        out = np.stack([np.cos(aa), np.zeros(m), np.sin(aa)], 1).astype(F)
        d = unit(_v(0, 1, 0) + out * (0.15 + 0.9 * rr[:, None] ** 5) + rng.normal(0, 0.18, (m, 3)).astype(F))
        clump = noise(rng, (48, 48), 7, 7)[(rr * 47).astype(int), (aa / TAU * 47).astype(int)]
        size = (2.2 + 1.5 * rng.random(m) + 1.9 * clump).clip(0.8, 6).astype(F)[:, None]
        tubes(scene, rng, root - d * 0.5, root + d * size * 0.5, root + d * size, 0.95, 0.62,
              lin(tone(colour, dark=0.18)), lin(tone(colour, light=0.30)) * (0.95 + 0.25 * clump[:, None]), glow=0.25, cav0=0.55, vary=0.2)
        neck = _v(cx * w, cy - 2, cz)
        tubes(scene, rng, foot[None], ((foot + neck) / 2 + _v(0, 4, -3))[None], neck[None], w * 0.055, w * 0.075,
              lin(tone(colour, dark=0.35)), lin(tone(colour, dark=0.25)), bump=0.5)
    crust(scene, rng, w * 0.17, w * 0.10, 5, tone(colour, dark=0.35), [(foot[0], 0, w * 0.06)], x=float(foot[0]), z=3)
    return scene


def plates(rng, w: float, h: float, colour: RGB) -> Scene:
    """Montipora whorls: thin, wavy shelves in tiers with pale growing rims."""
    scene = Scene()
    n = int(rng.integers(5, 8))
    for i in range(n):
        f = i / (n - 1)
        r = w * (0.36 - 0.20 * f) * rng.uniform(0.9, 1.12)
        x = (rng.uniform(-0.06, 0.06) + (0.24 * f + 0.02) * (-1) ** i) * w
        y = h * (0.44 * (1 - f) + 0.02)
        sheet(scene, rng, (x, y, -10 + 30 * f), math.pi / 2 + (-1) ** (i + 1) * rng.uniform(0.0, 0.5),
              TAU, r, rng.uniform(0.05, 0.20), jitter(rng, colour, 0.07), 0.085, 0.10,
              folds=4.5, rim=0.5)
    a = np.repeat(_v(0, -1, 0)[None], 3, 0)
    c = np.stack([rng.uniform(-0.12, 0.12, 3) * w, np.full(3, h * 0.42), np.full(3, -6)], 1).astype(F)
    tubes(scene, rng, a, (a + c) / 2, c, w * 0.06, w * 0.05, lin(tone(colour, dark=0.45)), lin(tone(colour, dark=0.35)))
    crust(scene, rng, w * 0.26, w * 0.13, 5, tone(colour, dark=0.35), z=6)
    return scene


def cabbage(rng, w: float, h: float, colour: RGB) -> Scene:
    """Foliose coral: ruffled leaves packed like a lettuce head."""
    scene = Scene()
    n = int(rng.integers(10, 14))
    spin = rng.uniform(0, TAU)
    for i in range(n):
        f = i / (n - 1)                       # 0 outer and low, 1 inner and upright
        az = spin + i * GOLDEN
        r = w * (0.42 - 0.20 * f) * rng.uniform(0.88, 1.1)
        at = (math.cos(az) * w * 0.05 * (1 - f), h * 0.05 + h * 0.10 * f, math.sin(az) * w * 0.05)
        sheet(scene, rng, at, az, rng.uniform(1.7, 2.6), r, 0.35 + 1.25 * f, jitter(rng, colour, 0.08),
              ruffle=0.17, curl=0.18, folds=7, rim=0.5, grain=0.35)
    crust(scene, rng, w * 0.15, w * 0.10, 5, tone(colour, dark=0.35))
    return scene


def brain(rng, w: float, h: float, colour: RGB) -> Scene:
    """Boulder with winding valleys between rounded ridges."""
    scene = Scene()
    rx, ry, rz = w * 0.49, h * 0.86, w * 0.36
    rows, cols = int((rx + ry) * DENSITY), int(TAU * rx * DENSITY)
    v = np.linspace(0.01, 1.62, rows).astype(F)[:, None]
    th = _thetas(cols)[None]
    d = np.stack([np.sin(v) * np.cos(th), np.cos(v) * np.ones(cols, F), np.sin(v) * np.sin(th)], -1).astype(F)
    shape = (rows, cols)
    lump = 1 + 0.15 * noise(rng, shape, 3, 5) * np.sin(v) + 0.03 * noise(rng, shape, 6, 10) * np.sin(v)
    p = d * _v(rx, ry, rz) * lump[..., None]
    # Single-wavelength random waves draw a labyrinth on the skin.
    wave = rng.uniform(5.0, 6.4) + w * 0.010
    k = unit(rng.normal(size=(26, 3)).astype(F)) * F(TAU / wave)
    ph = rng.uniform(0, TAU, 26).astype(F)
    flat = p.reshape(-1, 3)
    warp = noise(rng, shape, 6, 9).ravel() * 1.2
    maze = np.zeros(len(flat), F)
    for kk, q in zip(k, ph):
        maze += np.cos(flat @ kk + q + warp)
    maze = (maze / 3.6).reshape(shape)
    ridge = smooth(-0.62, 0.02, maze)
    fine = noise(rng, shape, rows / 5, cols / 5)
    foot = smooth(1.35, 1.6, v)
    p = p + d * ((ridge * 2.3 + 0.2 * fine) * (1 - 0.7 * foot))[..., None]
    n = grid_normals(p)
    n = np.where((n * d).sum(-1, keepdims=True) < 0, -n, n)
    rgb = mix(lin(tone(colour, dark=0.26)), lin(tone(colour, light=0.14)), ridge)
    rgb = mix(rgb, lin(tone(colour, dark=0.10)), smooth(0.5, 1.1, maze) * 0.6)
    rgb = mix(rgb, lin(tone(colour, dark=0.2, grey=0.3)), smooth(0.1, 0.9, noise(rng, shape, 4, 7)) * 0.45)
    rgb = mix(rgb, lin(tone(colour, dark=0.5, grey=0.4)), foot * 0.6)
    scene.add(p, n, rgb, 0.12, (0.52 + 0.5 * ridge) * (1 - 0.35 * foot))
    crust(scene, rng, rx * 0.98, rz * 0.95, 3, tone(colour, dark=0.42, grey=0.3), z=2)
    return scene


# ------------------------------------------------------------------ gorgonians
def sea_fan(rng, w: float, h: float, colour: RGB) -> Scene:
    """Flat net of fine twigs that fill the fan without crossing."""
    scene = Scene()
    phase, waves = rng.uniform(0, 6), rng.uniform(3, 5)
    skew = rng.uniform(-0.18, 0.18)

    def cloud(m: int) -> np.ndarray:
        a, r = rng.uniform(-1.45, 1.45, m), np.sqrt(rng.uniform(0.02, 1, m))
        r = r * (1 - 0.13 * np.abs(np.sin(a * waves + phase)))
        x = np.sin(a) * r * w * 0.50 + skew * r * w * 0.5
        y = h * 0.09 + (np.cos(a) + 0.12) / 1.12 * r * h * 0.86
        return np.stack([x, y, 5 * np.sin(x / w * 5 + phase) + rng.normal(0, 1.2, m)], 1)

    trunk = np.stack([np.zeros(3), np.linspace(0, h * 0.07, 3), np.zeros(3)], 1)
    nodes, parent = colonize(rng, cloud(int(150 + w * h / 60)), trunk, 3.0, 4.5, 40)
    parent[1:3] = (0, 1)
    # A second, denser wave of twigs fills the gaps between the main branches.
    nodes, parent = colonize(rng, cloud(int(w * h / 13)), nodes, 2.4, 2.7, 12, parent, 14)
    rad = _pipe(nodes, parent, 0.52, 0.27, w * 0.013 + 1.2)
    kid = np.nonzero(parent >= 0)[0]
    a, c = nodes[parent[kid]], nodes[kid]
    t = smooth(0, 1, np.clip(1.6 / rad[kid], 0, 1))
    col = mix(lin(tone(colour, dark=0.28)), lin(tone(colour, light=0.18)), t)
    tubes(scene, rng, a, (a + c) / 2, c, np.minimum(rad[parent[kid]], rad[kid] * 1.25), rad[kid], col, col, bump=0.30, cell=1.7,
          glow=0.3, vary=0.10)
    crust(scene, rng, w * 0.10, w * 0.06, 4, tone(colour, dark=0.4))
    return scene


# ------------------------------------------------------------------ colonies of single polyps
def _mound(scene: Scene, rng, w: float, h: float, colour: RGB, n: int, deep: float = 0.28):
    """A low hump and n evenly spread seats on it."""
    p, nrm = crust(scene, rng, w * 0.46, w * deep, h, tone(colour, dark=0.3))
    x, z = _scatter(n, rng, 0.45)
    r, a = np.hypot(x, z).clip(0, 0.99), np.arctan2(z, x) % TAU
    ri, ci = (r * (p.shape[0] - 1)).astype(int), (a / TAU * p.shape[1]).astype(int) % p.shape[1]
    return p[ri, ci], nrm[ri, ci], r


def _stems(scene, rng, at, face, radius, colour) -> None:
    tubes(scene, rng, at - face * radius[:, None] * 1.1, at - face * radius[:, None] * 0.5, at, radius * 0.45,
          radius * 0.62, lin(tone(colour, dark=0.5)), lin(tone(colour, dark=0.25)))


def zoanthids(rng, w: float, h: float, colour: RGB) -> Scene:
    """Mat of small button polyps with contrasting centres."""
    scene = Scene()
    n = int(22 + w * 0.75)
    at, nrm, r = _mound(scene, rng, w, h * 0.42, colour, n)
    size = (w / math.sqrt(n) * 0.52 * rng.uniform(0.72, 1.18, n) * (1.08 - 0.25 * r)).clip(2.3, 5.2).astype(F)
    face = unit(nrm * 0.8 + EYE * 0.55 + UP * 0.2 + rng.normal(0, 0.16, (n, 3)).astype(F))
    seat = at + nrm * size[:, None] * rng.uniform(0.5, 1.1, (n, 1)).astype(F)
    _stems(scene, rng, seat, face, size, colour)
    heart = lin(tone((206, 176, 104), dark=0.1)) if rng.random() < 0.5 else lin(tone(colour, light=0.5))
    shade = 1 + 0.28 * rng.uniform(-1, 1, (n, 1)).astype(F)
    discs(scene, rng, seat, face, size, heart * shade, lin(colour) * shade, fringe=0.45, cup=0.3)
    return scene


def mushrooms(rng, w: float, h: float, colour: RGB) -> Scene:
    """Overlapping mushroom corals with ribbed, wavy discs."""
    scene = Scene()
    n = int(rng.integers(8, 12)) + int(w / 24)
    at, nrm, r = _mound(scene, rng, w, h * 0.34, colour, n)
    size = (w / math.sqrt(n) * 0.62 * rng.uniform(0.55, 1.2, n)).clip(3.5, 17).astype(F)
    face = unit(nrm * 0.7 + EYE * 0.6 + UP * 0.35 + rng.normal(0, 0.18, (n, 3)).astype(F))
    seat = at + nrm * (size * rng.uniform(0.35, 0.75, n).astype(F))[:, None]
    _stems(scene, rng, seat, face, size, colour)
    outer = np.stack([lin(jitter(rng, colour, 0.16)) for _ in range(n)])
    discs(scene, rng, seat, face, size, outer * 0.62, outer, ribs=20, cup=0.22, wavy=0.10)
    return scene


def garden(rng, w: float, h: float, colour: RGB) -> Scene:
    """Natural cluster: a few big mushroom corals, drifts of zoanthids and one little bush."""
    scene = Scene()
    n = 170
    at, nrm, r = _mound(scene, rng, w * 1.02, h * 0.40, colour, n, 0.20)
    x = at[:, 0] / (w * 0.46)
    kinds = ((132, 92, 138), (166, 96, 112), (104, 134, 104))
    cx = rng.permutation([-0.62, 0.02, 0.60]) + rng.uniform(-0.1, 0.1, 3)
    big = np.zeros(n, bool)
    taken: list[tuple[np.ndarray, float]] = []
    size = np.zeros(n, F)
    for i in rng.permutation(n):              # mushrooms take the space they need first
        s = rng.uniform(10, 18)
        if len(taken) < 10 and r[i] < 0.88 and all(np.linalg.norm(at[i] - p) > (s + q) * 0.80 for p, q in taken):
            taken.append((at[i], s))
            big[i], size[i] = True, s
    free = np.array([all(np.linalg.norm(a - p) > q * 0.75 for p, q in taken) for a in at])
    small = ~big & free
    size[small] = rng.uniform(3.8, 6.4, small.sum())
    face = unit(nrm * 0.7 + EYE * 0.6 + UP * 0.3 + rng.normal(0, 0.17, (n, 3)).astype(F))
    seat = at + nrm * (np.maximum(size, 1) * rng.uniform(0.4, 0.95, n).astype(F))[:, None]
    near = np.abs(x[:, None] + rng.normal(0, 0.16, (n, 1)) - cx[None]).argmin(1)
    tint = np.stack([lin(jitter(rng, kinds[k], 0.14)) for k in near])
    for pick, kw in ((big, dict(ribs=22, cup=0.2, wavy=0.11)), (small, dict(fringe=0.45, cup=0.3))):
        if pick.any():
            _stems(scene, rng, seat[pick], face[pick], size[pick], colour)
            inner = tint[pick] * 0.6 if pick is big else np.broadcast_to(lin((196, 170, 108)), (pick.sum(), 3))
            discs(scene, rng, seat[pick], face[pick], size[pick], inner, tint[pick], **kw)
    return scene


def frogspawn(rng, w: float, h: float, colour: RGB) -> Scene:
    """Heads of swollen tentacles with pale round tips."""
    scene = Scene()
    n = int(rng.integers(4, 7))
    x, z = _scatter(n, rng, 0.3)
    heads = np.stack([x * w * 0.27, h * (0.42 - 0.10 * (x * x + z * z)) + rng.uniform(-3, 3, n), z * w * 0.17], 1).astype(F)
    foot = heads * _v(0.35, 0, 0.35)
    tubes(scene, rng, foot, (foot + heads) / 2, heads, w * 0.035, w * 0.06, lin(tone(colour, dark=0.5)),
          lin(tone(colour, dark=0.35)), bump=0.4)
    m = 58
    who = np.repeat(np.arange(n), m)
    u = np.tile((np.arange(m) + 0.5) / m, n)
    a = np.tile(np.arange(m) * GOLDEN, n) + who
    pol = np.arccos(1 - 1.35 * u)
    d = np.stack([np.sin(pol) * np.cos(a), np.cos(pol), np.sin(pol) * np.sin(a)], 1)
    d = unit((d + rng.normal(0, 0.18, d.shape)).astype(F))
    size = (w * 0.155 * rng.uniform(0.72, 1.15, len(who))).astype(F)[:, None]
    root = heads[who] + d * size * 0.25
    tip = root + d * size * 0.8 - _v(0, 1, 0) * size * 0.18 * (1 - d[:, 1:2])
    thick = 1.3 + w * 0.006
    tubes(scene, rng, root, (root + tip) / 2 + _v(0, 1, 0) * size * 0.1, tip, thick * 0.75, thick, lin(tone(colour, dark=0.25)),
          lin(tone(colour, light=0.12)), glow=0.4, tip=thick * 1.7, tip_col=tone(colour, light=0.62), cav0=0.55)
    crust(scene, rng, w * 0.24, w * 0.13, 5, tone(colour, dark=0.4))
    return scene


# ------------------------------------------------------------------ macroalgae
def red_algae(rng, w: float, h: float, colour: RGB) -> Scene:
    """Feathery red bush: hundreds of fine forking threads."""
    scene = Scene()
    root, d = _fan_roots(rng, int(rng.integers(15, 19)), 1.0, w * 0.11, 0.8)
    k = grow(rng, root, d, h * 0.30, 1.5, 5, (2, 3), 0.55, 0.12, 0.76, 0.78, start=0.3, wild=0.30)
    fit(k, w * 0.98, h * 0.93)
    k["r0"], k["r1"] = np.maximum(k["r0"], 0.5), np.maximum(k["r1"], 0.42)
    age = k["g"] / 4
    dark, light = lin(tone(colour, dark=0.38)), lin(tone(colour, light=0.14))
    tubes(scene, rng, k["a"], k["b"], k["c"], k["r0"], k["r1"], mix(dark, light, age),
          mix(dark, light, np.minimum(1, age + 0.25)), glow=0.5, vary=0.22, cav0=0.55 + 0.4 * age)
    crust(scene, rng, w * 0.13, w * 0.09, 3, tone(colour, dark=0.5))
    return scene


def brown_algae(rng, w: float, h: float, colour: RGB) -> Scene:
    """Sargassum: wiry stems with wavy blades and small gas bladders."""
    scene = Scene()
    root, d = _fan_roots(rng, int(rng.integers(9, 13)), 0.95, w * 0.12, 0.8)
    k = grow(rng, root, d, h * 0.42, 1.3, 3, (2, 3), 0.5, 0.25, 0.72, 0.8, start=0.3, wild=0.14)
    fit(k, w * 0.86, h * 0.88)
    dark, light = lin(tone(colour, dark=0.35)), lin(tone(colour, light=0.12))
    tubes(scene, rng, k["a"], k["b"], k["c"], k["r0"], k["r1"], dark, lin(colour), glow=0.2)
    m = len(k["a"])
    each = 10
    who = np.repeat(np.arange(m), each)
    t = np.tile((np.arange(each) + 0.6) / each, m).astype(F)[:, None]
    a, b, c = k["a"][who], k["b"][who], k["c"][who]
    at = (1 - t) ** 2 * a + 2 * t * (1 - t) * b + t * t * c
    keep = at[:, 1] > h * 0.08
    who, at = who[keep], at[keep]
    n = len(at)
    tan = unit(c[keep] - a[keep])
    out = unit(tan * 0.55 + unit(np.cross(tan, rng.normal(size=(n, 3)).astype(F))) * 0.9 + _v(0, 0.15, 0))
    size = (rng.uniform(6, 11, n) * (0.8 + h / 500)).astype(F)
    wide = size * rng.uniform(0.15, 0.21, n).astype(F)
    side = unit(np.cross(out, unit(EYE + rng.normal(0, 0.5, (n, 3)).astype(F))))
    face = np.cross(side, out)
    rows, cols = int(10.5 * DENSITY), int(4.4 * DENSITY)
    s = np.linspace(0, 1, rows).astype(F)[None, :, None]
    q = np.linspace(-1, 1, cols).astype(F)[None, None]
    prof = np.sin(np.pi * np.clip(s, 0.02, 0.985) ** 0.75) ** 0.8 * (1 + 0.12 * np.sin(s * 26))
    ph = rng.uniform(0, TAU, n).astype(F)[:, None, None]
    x = size[:, None, None] * s
    y = wide[:, None, None] * q * prof
    z = size[:, None, None] * (0.10 * np.sin(s * 5 + ph) - 0.22 * s**2) + 0.5 * np.abs(q) * prof
    p = at[:, None, None] + (x * np.ones_like(q))[..., None] * out[:, None, None] + y[..., None] * side[:, None, None] + z[..., None] * face[:, None, None]
    nn = unit(np.cross(np.gradient(p, axis=1), np.gradient(p, axis=2)))
    leaf = mix(dark, light, rng.random(n).astype(F))[:, None, None] * np.ones((1, rows, cols, 1), F)
    leaf = mix(leaf, leaf * 0.62, np.exp(-(q / 0.18) ** 2) * np.ones_like(prof))
    scene.add(p, nn, leaf, 0.45, 0.8 + 0.2 * s * np.ones_like(q))
    pick = rng.random(n) < 0.20
    ball = at[pick] + out[pick] * 1.8
    tubes(scene, rng, ball, ball + tan[pick] * 0.5, ball + tan[pick], 1.35, 1.35, light, lin(tone(colour, light=0.3)), glow=0.4)
    crust(scene, rng, w * 0.13, w * 0.09, 3, tone(colour, dark=0.5))
    return scene


def knobs(rng: np.random.Generator, half: float, edge: Callable[[np.ndarray], np.ndarray]) -> Scene:
    """A few clumps of coralline knobs on the line where a foot enters the rock; `edge(x)` is its height."""
    scene = Scene()
    x = np.concatenate([rng.uniform(-0.95, 0.95) * half + rng.normal(0, 2.6, rng.integers(2, 5))
                        for _ in range(max(2, round(half / 11)))])
    n = len(x)
    r = 0.9 + 1.9 * rng.random(n) ** 1.5
    at = np.stack([x, edge(x) + r * 0.10 + rng.uniform(-0.8, 0.8, n), 4 + rng.uniform(0, 3, n)], 1).astype(F)
    way = np.stack([rng.uniform(0.8, 2.2, n) * r, rng.uniform(-0.4, 0.4, n) * r, np.zeros(n)], 1).astype(F)
    tones = lin(np.array([(134, 124, 108), (142, 114, 124), (120, 112, 102)]))
    col = tones[rng.integers(0, 3, n)] * rng.uniform(0.6, 0.95, (n, 1)).astype(F)
    tubes(scene, rng, at - way / 2, at, at + way / 2, r, r * 0.8, col, col, bump=0.35)
    return scene


FORMS = {
    "tube": tube_sponge, "vase": barrel_sponge, "leather": leather, "leathers": leather_group,
    "table": table, "plates": plates, "acro": staghorn, "bushy": bushy, "brain": brain,
    "seafan": sea_fan, "cabbage": cabbage, "zoa": zoanthids, "mushroom": mushrooms, "garden": garden,
    "frogspawn": frogspawn, "algae_red": red_algae, "algae_brown": brown_algae, "cluster": bushy,
}


def sprite(kind: str, seed: int, w: int, h: int, colour: RGB, lean: float = 0.0) -> tuple[np.ndarray, float, float]:
    """RGBA image in 0..1 and the pixel in it that sits on the ground. `lean` is in radians."""
    rng = np.random.default_rng(seed)
    size = (max(w, h),) * 2 if abs(lean) > 0.5 else (w, h)
    return FORMS[kind](rng, float(w), float(h), colour).render(*size, lean, seed)
