# Task: sunken shipwreck ornament (hardscape + creatures)

User request 2026-12-13: on the left side, a sunken-ship ornament like the user's reference photo
(`/home/arlindo/Desktop/images.jpeg`): a small wooden sailing ship lying tilted on the sand, hull
broken open with exposed ribs and planks, a stern castle with a railing and broken window frames,
one or two masts (one broken, one tilted) with rigging lines and a spar, everything weathered
dark brown/grey wood and **heavily overgrown with moss** (bright green clumps on the top surfaces,
strands hanging from the rigging), a few dark stones and loose planks around the base, a slight
reddish-brown scattered debris on the sand. The fish may pass **in front of it or behind it**.

## Geometry and depth (core, done by the orchestrator)

- `config.WRECK_BOX = (70, 330, 560, 668)`: the wreck (including masts and rigging) stays inside
  this box, in front of the left rock, resting on the sand (`terrain.substrate_y(x)` ≈ 650 there;
  the keel may sink 5–15 px into the sand so it looks buried).
- `config.PROP_DEPTH = 0.5`: the wreck stands at mid depth. No collision at all.
- Draw order: `CREATURES_BACK` (28) → `PROPS` (29) → `CREATURES` (30) (`core/layers.py`).

## Hardscape agent: draw it

- New file `scenery/hardscape_wreck.py`, layer `PROPS`, pre-rendered once into one surface
  (`convert_alpha()`), blitted per frame (≤ 0.4 ms). Optionally a very slow sway of the hanging
  moss strands (2–3 pre-rendered poses).
- Look: realistic resin/wood ornament as in the photo, not a cartoon: wood grain on planks,
  plank seams, nail dots, broken jagged ends, dark gaps inside the hull (you see the ribs against
  the dark interior), top surfaces lit by the lamp, moss clumps with several greens and fuzzy edges.
- Pre-haze it lightly (blend ~12 % toward the water colour) since it is at mid depth, and add a
  soft contact shadow / occlusion on the sand under the hull (draw that part in `TERRAIN` or in the
  same PROPS surface).
- Silhouette must read clearly against the stone wall behind it (slightly warmer and lighter than
  the rock; the moss echoes the moss on the rock).

## Creatures agent: split the animals in two layers

- Replace the single layer with two: `CREATURES_BACK` draws animals with `depth < PROP_DEPTH`,
  `CREATURES` draws the rest, each sorted by depth. Shadows go with their animal. No other change;
  draw cost must stay the same (~1.5 ms total).
