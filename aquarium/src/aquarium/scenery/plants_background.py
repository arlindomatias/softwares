"""Background aquascape plants for ``BACK_FAR`` and ``BACK_MID``. Owner: plants agent.

Planted around the roots and stones of :mod:`hardscape_back` (read only). Each
row is one pre-hazed static surface; only a few ``BACK_MID`` stems sway.
"""
from __future__ import annotations

from aquarium.core import config as C

from . import hardscape_back as HB
from . import plants_species as P
from .plants_draw import Canvas, jitter

SURF = C.WATER_TOP
TEAL = (30, 70, 64)
NONE = (TEAL, 0.0)  # painters get no haze of their own; the whole row is hazed at bake time

FAR_LOOK = {"haze": (TEAL, 0.36), "dark": 0.74, "blur": 1}
MID_LOOK = {"haze": (TEAL, 0.27), "dark": 0.82}


def _canvas() -> Canvas:
    """A canvas over the whole open-water background."""
    return Canvas(540, SURF + 20, 740, 670 - SURF - 20, (66, 104, 56))


def plant_far(b) -> None:
    """Far row: tall stems, ribbons, crypt and fern silhouettes."""
    rng, terrain = b.rng, b.terrain
    cv = _canvas()

    def base(x: float) -> float:
        return terrain.substrate_y(x) - 10

    # Ribbons and stems behind the right-hand group.
    for x, count in ((1258, 4), (636, 2)):
        for i in range(count):
            side = i / count - 0.4
            lie = 0.0 if i % 3 != 1 else rng.uniform(20, 80)
            P.vallisneria(cv, rng, x + side * 24, base(x), SURF + 62, rng.uniform(5.0, 7.5),
                          jitter((88, 132, 54), rng, 0.15), lie, side * 70)
    for x, h, kind, n in ((1070, 240, "limno", 2), (1150, 320, "rotala", 2), (1222, 370, "limno", 2)):
        paint = P.rotala if kind == "rotala" else P.limnophila
        for i in range(n):
            paint(cv, rng, x + (i - 1) * 19 + rng.uniform(-6, 6), base(x), h * rng.uniform(0.7, 1.0),
                  rng.uniform(-0.12, 0.1), NONE)
    for x, size in ((640, 56), (912, 44), (1190, 60)):
        P.crypt(cv, rng, x, base(x) + 2, size, NONE)
    for spot in HB.EPIPHYTE_SPOTS:
        if spot.layer == "far":
            P.java_fern(cv, rng, spot.x, spot.y + 4, rng.uniform(34, 46), NONE)
    b.add(b.far, cv, **FAR_LOOK)


def plant_mid(b) -> None:
    """Middle row: epiphytes on the wood, crypts and red plants at the bases."""
    rng, terrain = b.rng, b.terrain
    cv = _canvas()

    def base(x: float) -> float:
        return terrain.substrate_y(x) - 10

    # Epiphytes. Index order follows hardscape_back.EPIPHYTE_SPOTS (mid spots only).
    spots = [s for s in HB.EPIPHYTE_SPOTS if s.layer == "mid"]
    for i, s in enumerate(spots):
        central = 650 < s.x < 950 and 250 < s.y < 500
        scale = 0.7 if central else 1.0
        if s.host == "big_boulder":
            P.moss(cv, rng, s.x, s.y + 6, 24, 9, (80, 118, 50), density=0.8)
        if i % 3 == 1:
            P.anubias(cv, rng, s.x, s.y + 4, 34 * scale)
        else:
            P.bucephalandra(cv, rng, s.x, s.y + 4, rng.uniform(26, 34) * scale)
    for name, t, size in (("web_low", 0.22, 26), ("high_right", 0.62, 30), ("trunk", 0.47, 30)):
        root = next(r for r in HB.BACK_ROOTS if r.name == name)
        x, y, radius = root.at(t)
        P.bucephalandra(cv, rng, x, y - radius * 0.6, size)
    for x, y, size in ((1152, 474, 56),):
        P.java_fern(cv, rng, x, y, size, NONE)

    # Ground plants in front of the root feet and stones.
    for x, size in ((668, 70), (770, 54), (944, 70), (1112, 76)):
        P.crypt(cv, rng, x, base(x) + 3, size, NONE)
    for x, size in ((1246, 92), (868, 54)):
        P.java_fern(cv, rng, x, base(x), size, NONE)
    for x in (736, 1000, 1232):
        P.moss(cv, rng, x, base(x) - 2, rng.uniform(18, 30), rng.uniform(8, 13), (76, 112, 48), density=0.7)
    b.add(b.mid, cv, **MID_LOOK)

    for x, height, n in ((694, 104, 4), (962, 130, 5), (1196, 138, 5)):
        cv = Canvas(x - 70, base(x) - height - 34, 140, height + 46, (170, 80, 70))
        for i in range(n):
            P.ludwigia(cv, rng, x + (i - n / 2) * 14 + rng.uniform(-4, 4), base(x),
                       height * rng.uniform(0.6, 1.0), (i - n / 2) * 0.1)
        b.add(b.mid, cv, haze=(TEAL, 0.14), dark=0.92)

    # Hygrophila clumps: the only moving part, very slowly.
    for x, height, n in ((652, 150, 3), (1008, 184, 2), (1252, 170, 3)):
        floor = base(x)
        cv = Canvas(x - 80, floor - height - 34, 160, height + 46, (110, 160, 60))
        for i in range(n):
            P.hygrophila(cv, rng, x + (i - (n - 1) / 2) * 17 + rng.uniform(-5, 5), floor,
                         height * rng.uniform(0.62, 1.0), (i - (n - 1) / 2) * 0.1 + rng.uniform(-0.06, 0.06))
        b.add(b.mid, cv, base_y=floor, span=height, amp=2.5, speed=rng.uniform(0.25, 0.4), wave=1.2,
              power=1.6, slice_h=24, **MID_LOOK)

