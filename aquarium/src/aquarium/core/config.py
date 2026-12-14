"""Global constants shared by every module. Owned by the orchestrator.

Coordinates are screen pixels: origin top-left, x to the right, y down.
The view is the front glass of a 90 x 50 cm paludarium: water fills the
lower part, a rock/driftwood land mass rises above the water on the left.
"""

WIDTH, HEIGHT = 1280, 720
FPS = 60
TITLE = "Paludarium"

# Scale: 14 px per cm (the 1280 px view is ~91 cm wide; water column is ~35 cm).
PX_PER_CM = 14.0

# Water surface (flat reference; the visible ripples are drawn by `render`).
WATER_TOP = 180  # water fills ~75 % of the height (user decision 2026-12-13)

# Time. Simulated minutes per real second; a full day lasts 24 real minutes.
SIM_MINUTES_PER_SECOND = 1.0
START_HOUR = 10.0
LIGHTS_ON_HOUR = 8.0
LIGHTS_OFF_HOUR = 20.0
LIGHT_RAMP_MINUTES = 30.0  # sunrise / sunset ramp of the tank lamp

# Glass algae grid: one cell per ALGAE_CELL x ALGAE_CELL pixels of the front glass.
ALGAE_CELL = 8

# Air stone: a diver ornament standing on the sand; the bubble stream rises from the top of its
# helmet (user request 2026-12-13). DIVER_BASE = centre of its feet on the sand.
DIVER_BASE = (760, 662)
DIVER_HEIGHT = 112
AIR_OUTLET = (760, 552)  # top of the helmet: where the bubbles come out

# Filter: outlet (spray bar) on the right, intake on the right near the bottom.
# The spray bar only ripples the surface; the visible bubble stream comes from AIR_OUTLET.
FILTER_OUTLET = (1215, 215)
FILTER_INTAKE = (1235, 560)

# Depth (Fish.depth, 0 back .. 1 front) of the sunken shipwreck ornament on the left: animals
# with a smaller depth are drawn behind it (layer CREATURES_BACK), the others in front (CREATURES).
# The wreck has no collision: fish pass in front of it or behind it (user request 2026-12-13).
PROP_DEPTH = 0.5
WRECK_BOX = (70, 330, 560, 668)  # x0, y0, x1, y1: area the wreck (hull, masts, rigging) may occupy

# Coarse grid used for the terrain distance field.
GRID_CELL = 8

# Per-module frame-time budget in milliseconds (60 fps = 16.7 ms total).
BUDGET_MS = {
    "ui": 1.0,
    "ecosystem": 1.0,
    "behavior": 2.0,
    "scenery": 3.5,
    "creatures": 3.0,
    "render": 5.0,
    "audio": 0.5,
}
