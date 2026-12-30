"""Draw order (z) of every layer, back to front. Owned by the orchestrator.

Modules draw fully lit, daytime colours. Night darkening, depth fog of the
whole frame and the glass are applied by `render` in its own layers.
"""

ROOM = 0             # render: room wall seen above the water, behind the tank
BACKDROP = 5         # scenery: tank back wall / background behind the water
BACK_FAR = 7         # scenery: far underwater aquascape (roots, stones, plants), tinted by WATER_BACK
WATER_BACK = 10      # render: water colour and distance fog over the backdrop
BACK_MID = 12        # scenery: nearer underwater aquascape behind the fish (pre-hazed, no collision)
TERRAIN = 15         # scenery: land mass, moss, substrate, rocks, driftwood
CREATURES_CAVE = 16  # creatures: animals inside a cave of the left rock (fish.shelter >= 0 or fish.rim)
ROCK_FRONT = 17      # scenery (hardscape): cave rims, the grotto overhang, the tunnel bridge (over animals in caves)
CAUSTICS = 18        # render: caustic light on terrain and substrate (underwater only)
PLANTS_BACK = 20     # scenery: plants behind the fish
BOTTOM_PARTICLES = 25  # ecosystem: waste/detritus and sunken food on the substrate
CREATURES_BACK = 28  # creatures: animals with depth < config.PROP_DEPTH (behind the wreck)
PROPS = 29           # scenery (hardscape): sunken shipwreck ornament, between the two fish groups
CREATURES = 30       # creatures: animals with depth >= config.PROP_DEPTH (in front of the wreck)
FOOD = 35            # ecosystem: floating and sinking food
PLANTS_FRONT = 40    # scenery: foreground plants, emersed plants on the land
WATER_FRONT = 50     # render: light shafts, suspended particles, bubbles, turbidity, waterfall
SURFACE = 55         # render: water surface, meniscus, ripples
MIST = 60            # render: mist and droplets above the water
LIGHTING = 65        # render: day/night light over the whole tank
GLASS = 70           # render: algae film, reflections, glass edges, vignette
UI = 100             # ui: toolbar, cursor, panels, tooltips
DEBUG = 200          # core: F3 overlay
