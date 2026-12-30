"""Marine geometry and planting anchors."""

WATER_TOP = 180
# Rockwork: piles of overlapping boulders (cx, cy, rx, ry, tilt in radians), listed back to front.
# `terrain.boulders` hands them to the painters; the silhouettes (`land_polygon`, `reef_mounds`) are
# the outlines of the piles, so nothing looks like a cone.
LAND_BOULDERS = [
    (50, 190, 125, 105, 0.0), (190, 192, 112, 88, 0.12), (80, 350, 150, 120, 0.0),
    (222, 338, 92, 92, -0.2), (50, 540, 150, 150, 0.0), (262, 492, 112, 108, 0.2),
]
REEF_BOULDERS = [
    [(108, 604, 112, 82, -0.1), (246, 592, 108, 92, 0.1), (366, 624, 78, 62, 0.15)],
    [(690, 192, 108, 74, 0.06), (640, 298, 96, 84, -0.25), (752, 306, 88, 80, 0.2),
     (612, 418, 78, 82, 0.15), (716, 432, 116, 96, -0.1), (556, 592, 98, 92, -0.15),
     (694, 602, 118, 98, 0.0), (816, 618, 82, 74, 0.2)],
    [(1192, 204, 98, 64, -0.05), (1246, 322, 104, 104, 0.2), (1146, 416, 88, 76, -0.25),
     (1254, 486, 112, 104, 0.0), (1076, 606, 98, 80, -0.12), (1222, 602, 112, 98, 0.1)],
    [(908, 366, 82, 33, 0.02), (1012, 388, 82, 36, 0.28)],     # natural arch between two piles
]
# Emersed wood: a gnarled trunk lying on the left rock and the centre peak, forks, and a second
# trunk leaning on the right peak. Everything stays above the water; prop roots are paint only.
DRIFTWOOD = [
    ((58, 112), (170, 136), 18),
    ((170, 136), (300, 116), 17),
    ((300, 116), (430, 148), 15),
    ((430, 148), (560, 126), 14),
    ((560, 126), (668, 146), 13),
    ((300, 116), (372, 84), 7),
    ((560, 126), (612, 94), 6),
    ((1128, 160), (1010, 142), 11),
    ((1010, 142), (926, 162), 8),
]
# Lamp pods hanging in the air, below the toolbar: centres (x, y).
LAMPS = [(200, 66), (560, 66), (800, 66), (1010, 66)]
# Emersed planting: mangrove saplings (stem base x, y, height) and epiphytes (kind, x, y, width).
# Anchors sit on the wood or rock; painters may move them a few pixels to touch the painted surface.
MANGROVES = [(318, 106, 90), (404, 134, 120), (470, 134, 104), (716, 156, 88),
             (1100, 152, 84), (1146, 170, 104)]
EPIPHYTES = [
    ("bromeliad", 128, 106, 58), ("bromeliad", 262, 104, 50), ("bromeliad", 432, 134, 46),
    ("bromeliad", 642, 132, 50), ("fern", 40, 98, 74), ("fern", 214, 112, 64),
    ("fern", 520, 120, 60), ("fern", 690, 126, 88), ("fern", 1130, 156, 60),
    ("tillandsia", 372, 80, 48), ("tillandsia", 612, 90, 40), ("tillandsia", 1010, 132, 46),
    ("moss", 170, 120, 90), ("moss", 344, 118, 70), ("moss", 478, 128, 80),
    ("moss", 592, 122, 70), ("moss", 1066, 142, 70),
    ("trailing", 246, 130, 34), ("trailing", 452, 156, 30), ("trailing", 956, 160, 28),
]
SUBSTRATE_POINTS = [(0, 664), (240, 668), (480, 676),
                    (720, 672), (960, 678), (1280, 662)]
ROCKS = [
    [(880, 678), (877, 648), (883, 620), (898, 599), (920, 588), (947, 585),
     (973, 593), (993, 611), (1004, 636), (1008, 660), (1006, 678)],
    [(1100, 670), (1102, 632), (1124, 608), (1150, 612),
     (1166, 638), (1168, 670)],
]
# Branches under water, painted only (no collision): chains of (x, y, radius), thick end first. The
# first leaves the main trunk, the second the right trunk; the last leans on the sand under the arch.
SUNKEN_WOOD = [
    ((352, 134, 13), (372, 214, 12), (404, 300, 10), (452, 372, 8), (474, 446, 5)),
    ((372, 214, 7), (334, 284, 5), (326, 330, 3)),
    ((404, 300, 7), (474, 316, 5), (520, 288, 3)),
    ((1010, 146, 10), (984, 226, 9), (940, 292, 7), (886, 336, 5)),
    ((984, 226, 6), (1030, 292, 5), (1044, 336, 3)),
    ((850, 656, 11), (896, 572, 9), (962, 506, 7), (1016, 452, 4)),
    ((896, 572, 6), (880, 500, 4), (900, 452, 3)),
]
# Openings in the rockwork that animals enter (kind, geometry, longest animal in cm).
# "grotto", "hole", "nest": (cx, cy, rx, ry). "tunnel", "crevice": (centre line, width); a tunnel
# has a mouth at both ends.
CAVES = [
    ("grotto", (648, 424, 50, 28), 9.0),
    ("tunnel", (((768, 288), (804, 302), (808, 384), (780, 400)), 38), 9.0),
    ("grotto", (212, 338, 44, 26), 9.0),
    ("hole", (96, 300, 24, 18), 8.0),
    ("hole", (54, 456, 22, 17), 8.0),
    ("crevice", (((118, 386), (148, 408), (174, 444)), 18), 5.0),
    ("grotto", (1150, 428, 42, 25), 9.0),
    ("hole", (1232, 326, 24, 19), 8.0),
    ("hole", (1214, 536, 25, 18), 8.0),
    ("nest", (112, 590, 38, 23), 9.0),
    ("hole", (700, 240, 22, 16), 7.0),
    ("hole", (718, 594, 20, 15), 7.0),
]
# The clownfish's home on a ledge of the centre pile: x and y of the foot, width of the body, height
# (the tentacles spread to about 1.4 times the width).
ANEMONE = (652, 546, 140, 88)
PLANTS = [
    ("macroalgae_a", "macroalgae", 418, 50, 104),
    ("macroalgae_b", "macroalgae", 1208, 48, 94),
    ("coral_branch", "coral", 310, 100, 260),
    ("coral_plate", "coral", 565, 120, 125),
    ("coral_soft", "coral", 841, 80, 182),
    ("coral_garden", "coral", 1048, 78, 96),
]
