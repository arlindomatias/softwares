"""Marine geometry and planting anchors."""

WATER_TOP = 180
LAND_POLYGON = [
    (0, 720), (0, 118), (36, 98), (92, 82), (156, 92),
    (198, 114), (242, 150), (268, 205), (286, 310),
    (322, 400), (354, 505), (386, 600), (420, 660), (420, 720),
]
REEF_MOUNDS = [
    [(55, 661), (72, 548), (108, 478), (146, 454), (178, 386),
     (228, 368), (278, 408), (312, 460), (356, 500), (394, 594), (410, 662)],
    [(490, 670), (514, 580), (552, 520), (582, 430), (612, 300),
     (644, 160), (680, 122), (714, 156), (742, 270), (776, 380),
     (804, 478), (836, 576), (854, 670)],
    [(968, 650), (992, 580), (1018, 520), (1052, 460), (1082, 380),
     (1106, 270), (1128, 158), (1152, 180), (1172, 300),
     (1192, 410), (1222, 530), (1252, 654)],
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
    [(880, 678), (886, 630), (916, 592), (946, 582),
     (978, 602), (1000, 640), (1006, 678)],
    [(1100, 670), (1102, 632), (1124, 608), (1150, 612),
     (1166, 638), (1168, 670)],
]
# Cave centres and radii. Reef mounds remain background geometry.
CAVES = [(216, 466, 32, 20), (658, 470, 38, 24),
         (1114, 502, 28, 19), (628, 602, 22, 15)]
PLANTS = [
    ("macroalgae_a", "macroalgae", 418, 50, 104),
    ("macroalgae_b", "macroalgae", 1208, 48, 94),
    ("coral_branch", "coral", 282, 100, 260),
    ("coral_plate", "coral", 570, 120, 125),
    ("coral_soft", "coral", 826, 80, 182),
    ("coral_garden", "coral", 1048, 78, 96),
]
