# M2 step 4: caves in the left rock (F10)

User request (2026-12-17): the left rock gets holes, recesses, crevices and caves that animals can
enter, leave, hide in and nest in.

## Core (done by the orchestrator)

- `terrain.CAVES` / `world.terrain.caves`: `Cave(id, kind, interior, mouths, path, max_len_cm,
  nest, habitat)`:

  | id | kind | where (screen px) | for |
  |---|---|---|---|
  | 0 | grotto | ellipse centre (330, 240), 124×64, wide opening under an overhanging lip | gourami, betta, rasboras, rams rest; up to 6.5 cm |
  | 1 | tunnel | mouths (62, 214) and (186, 300), passage 34 px wide between them | swim in one mouth, out the other; up to 5 cm |
  | 2–4 | hole | (236, 318), (408, 300), (26, 312), radius 9–15 | neons, pencilfish, otos, shrimp, snails; 3–4 cm |
  | 5 | crevice | slanted crack (424, 208) → (452, 332), 12 px wide | shrimp, otos, snails, the crab under water; 2.6 cm |
  | 6 | nest | by the sand left of the wreck, centre (34, 612), mouth (40, 630) | ram spawning site (nest=True), corys and the crab rest |
  | 7–8 | burrow | on the land above the water, (178, 112) and (338, 128) | crab hides, frog sits in the opening |

- Queries: `terrain.cave_at(x, y)`, `terrain.in_cave(cave, x, y)`, `terrain.caves_for(length_cm,
  habitat)`.
- `Fish.shelter` (behavior writes): id of the cave the animal is inside, −1 outside.
- Layers: `CREATURES_CAVE` (16) for animals with `shelter >= 0`, `ROCK_FRONT` (17) for the rock
  parts in front of them. Seen from the front, an animal reaches a mouth while swimming in front of
  the rock, then "enters" (shelter set) and is drawn behind the rims; in the tunnel it disappears
  behind the bridge between the two mouths and reappears at the other one.
- The land stays a non-collision solid: animals that are not in a cave still swim in front of the
  rock (user decision 2026-12-13).

## hardscape

Carve the caves into the painted rock (static, cached): each `interior` is a dark hollow with
depth (darker toward the back, inner wall shading lit from above, a few pebbles/sand on the floor of
the grotto and the nest, moss and algae on the rims, roots/plants hanging over the grotto lip);
holes look like real eroded pockets (not perfect ellipses: irregular rims); the crevice is a
narrow dark crack with sharp edges. On `ROCK_FRONT` draw only what must cover an animal inside:
rims/lips around each mouth (thin, so the animal stays visible in the opening), the grotto's
overhanging lip, and the rock **bridge** over the tunnel passage between its two mouths (so a fish
in the middle of the tunnel is hidden). The burrows on the land: dark openings in the soil/moss
above the water; coordinate with nothing — if emersed plants (plants module) cover them, report it
and the orchestrator will ask plants to leave them visible. Keep scenery draw ≤ 3.5 ms (ROCK_FRONT
should be one cached blit).

## creatures

New layer at `CREATURES_CAVE` drawing animals with `shelter >= 0` (darkened by ~35 %, less near
the mouth: use the distance from `f.pos` to the nearest mouth vs the mouth radius); the existing
creature layers skip them.

## behavior

Use the caves: per species and time of day — startled animals dash to the nearest cave that fits
(`caves_for`), shrimp/otos/snails graze in holes and the crevice, rasboras/neons/pencilfish
sometimes swim through the tunnel (in one mouth, along `path`, out the other), gourami/betta rest
in the grotto, corys rest in the nest cave at night, a ram pair claims the nest cave as territory
(chase others away from its mouth, guard it), the crab hides in the crevice/burrows/nest cave,
the frog sits in a burrow opening. Inside a cave keep the animal inside its `interior`
(`in_cave`), move slowly, and leave by a mouth. Not everyone at once: caves are occasional
behaviour, the tank must still look lively. ≤ 2 ms.

## Later

Holes in the wreck (windows, hull) as more caves; nests used by the life cycle (eggs, fry).

## hardscape bug to fix in the same pass (user report 2026-12-17)

The wreck's main mast looks cut: it is painted in separate segments (above the torn sail, below it,
and again lower down near the deck) whose colour and lighting do not match, so there is a hard
horizontal seam under the sail and another one lower down where the tone jumps. Paint each mast as
ONE continuous piece of wood (same base colour, one light direction, grain running the whole
length, gradual weathering/moss changes only), with the sail and rigging drawn over it; check the
other mast and the bowsprit for the same problem. Crop and enlarge the mast in a screenshot to
verify there is no seam.
