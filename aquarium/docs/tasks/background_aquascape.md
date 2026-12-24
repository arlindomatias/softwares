# Task: underwater background aquascape (hardscape + plants)

User request 2026-12-13: the open water column (the part without the left rock, x ≈ 560–1280,
y 180–650) shows only a blurred backdrop. Fill it with plants and branches **as a background**,
so the tank looks deep and lush, **without hindering the fish** (nothing here has collision:
it is all behind the swimming volume).

Reference photo of the user (style): a paludarium seen at the waterline; under water, dark tangled
spider-wood roots and a large dark boulder recede into shadow, with Cryptocoryne (wavy
brown-green leaves), Bucephalandra, a few red Ludwigia/Alternanthera, bright green Hygrophila and
Java fern, mosses hanging from the roots, rounded river pebbles; deep dark gaps between them give
depth; light from above makes the top of every leaf brighter. The water is very clear: the
background is darker and slightly blue-green, not blurred into mush.

## Layers (see `core/layers.py`)

| z | What | Who |
|---|---|---|
| `BACK_FAR` (7) | Far row, drawn before `WATER_BACK` so render tints it: silhouettes of tall roots and branches rising from the back toward the surface, dark stones, tall stem plants and crypts. Low contrast, darker, slightly blurred (gaussian ~1.5 px). | hardscape: roots/stones; plants: plants |
| `BACK_MID` (12) | Middle row, after `WATER_BACK`: a second tangle of spider-wood roots (some reaching up to near the surface, some arching), a large dark boulder partly hidden, mosses hanging from the wood, Bucephalandra / Anubias on the wood, crypts and red plants at their base. Sharp but **pre-hazed**: blend 25–35 % toward the water colour (teal ~ (30, 70, 64)) and darken 20 %, so it reads as behind the fish. | hardscape: roots/boulder/moss; plants: plants on and around them |

Rules:
- Coverage: about 35–50 % of the open-water background area covered, with dark gaps between groups;
  denser on the right and toward the bottom, sparser in the centre so the fish stay readable.
  Keep the area just below the surface (y 180–240) mostly clear except a couple of roots.
- Nothing in front of the fish and no collision (the collision terrain stays as it is).
- Bases sit at the back edge of the sand (≈ `terrain.substrate_y(x) - 10`); the foreground sand
  drawn later by TERRAIN covers them, which is what makes them look behind.
- Coordinate: hardscape builds the roots/boulder geometry in a deterministic way and exposes it as
  module-level data in `scenery/hardscape_back.py` (e.g. `BACK_ROOTS: list of polylines with radii`,
  `BACK_BOULDERS: list of polygons`) so plants can attach epiphytes (Bucephalandra, Anubias, moss)
  to it by importing that file (allowed exception to "never import another agent's module": the
  scenery package is shared by both agents). Plants must not edit it.
- Static except a very slow sway of stem plants in `BACK_MID` (cheap: few pre-rendered poses).
- Budget: both layers together ≤ 1.2 ms (pre-render each row into one surface per layer, `convert()`
  / `convert_alpha()`); the whole scenery module must stay ≤ 3.5 ms.
