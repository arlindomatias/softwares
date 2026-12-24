# M2 step 2: new species and dynamic population

User priority (2026-12-17): new species, shop and the left rock come **before** health and the life
cycle. This step adds the six new species and the core for adding/removing animals at run time
(the shop, step 3, uses it). Health effects (temperature out of range, dirty water, death) are NOT
part of this step.

## Core (done by the orchestrator)

- `core/species.py`: new fields `habitat` ("water" | "land" | "amphibious"), `temp_range` (deg C,
  used later by health and shown by the shop), `territorial` (0..1), `price` (coins). New species,
  all with `count = 0` (bought in the shop; for testing use `--stock`):

  | id | animal | kind | habitat | notes |
  |---|---|---|---|---|
  | `nerite_snail` | Zebra nerite (*Neritina natalensis*), 2 cm | snail | water | glides on glass, rocks, wood, eats algae (grazer) |
  | `betta` | Male betta (*Betta splendens*), 6 cm body, long red veil fins | fish | water | slow, near the surface, rests on leaves, flares at rivals, territorial 0.8 |
  | `ramirezi` | Ram cichlid (*Mikrogeophagus ramirezi*), 5 cm | fish | water | pairs, hovers just above the sand, picks at it; territorial 0.5; likes 26–30 °C |
  | `pencilfish` | Golden pencilfish (*Nannostomus beckfordi*), 3.5 cm | fish | water | slim, loose group near the surface, nose-up feeding |
  | `red_devil_crab` | Red devil crab (*Geosesarma hagen*), 2 cm carapace | crab | amphibious | lives on the land/moss, walks down the land slope into the water to eat, hides |
  | `dart_frog` | Yellow-banded dart frog (*Dendrobates leucomelas*), 3.5 cm | frog | land | day-active, hops on the land, hunts tiny prey, likes the misted area; never swims |

- `World.add_animal(species_id, pos=None, reason="shop")` → `Fish` (fresh id from
  `world.next_animal_id`, spawn point by habitat: land/amphibious on the land surface, bottom
  dwellers on the sand, others in their depth band), emits `ANIMAL_ADDED(fish_id, species_id,
  reason)`. `World.remove_animal(fish, reason)` emits `ANIMAL_REMOVED`. Only these two change
  `world.fish`; modules must cope with animals appearing and disappearing at any frame.
- `Terrain.land_y(x)` (top of the land polygon), `Terrain.random_land_point(rng)`,
  `terrain.land_walk_x` = (14, 436): land animals stay on the land surface above the water between
  these x; the crab may also walk down the land slope under water (along `land_y`) to the sand.
- Save: `next_animal_id`; land animals keep their position on load.
- Testing: `python run.py --stock "betta:1,dart_frog:2"` and the scripted action
  `t:stock:species_id,n`.
- Land animals are drawn in the normal creature layers (in front of the land at `TERRAIN`, behind
  `PLANTS_FRONT`); use `depth` as for fish.

## creatures

Sprites for the six new species in the existing style (procedural, supersampled, cached with
`cached_surfaces`, animation frames): snail (spiral zebra shell, foot and tentacles, slow glide,
may be upside down on the glass/rock: draw rotated to the surface normal behavior gives in
`f.pitch`), betta (long flowing veil fins that trail and wave, slower frames), ram (tall body,
spangles, black eye bar, red eye, dorsal spot), pencilfish (slim pencil, dark stripe), crab
(top-side 3/4 view: carapace, two claws, 8 legs with walking cycle, eye stalks; claws can raise),
frog (side view sitting, crouch/jump frames, yellow bands on black, visible eye). Build sprites
**lazily per species** (only species present, plus when `ANIMAL_ADDED` brings a new one), so
start-up time does not grow and unknown species never crash (fall back to a generic fish).
Update `preview.py` to show all 12 species. Keep creatures draw ≤ 3 ms with all species stocked.

## behavior

Movement styles for the new species (keep `STYLES` structure): snail (very slow glide along any
surface: glass = front of the water area, rocks, substrate, driftwood, land slope under water;
sets `pitch` to the surface angle; sets `state = "graze"` while eating; ecosystem (later) clears glass algae where grazing snails are), betta (slow, hangs near the surface, rests on leaves
or the driftwood, flares (short burst, fins spread: set `state = "display"`) and chases other
males/long-finned fish briefly — mild, no harm), ram (pair stays together near the sand, hovers,
picks at the substrate, defends a small spot from bottom dwellers), pencilfish (loose group near
the surface, nose-up picking), crab (walks on the land surface between `land_walk_x`, follows
`land_y`, occasionally goes down the slope into the water to forage on the sand and returns,
hides still for long periods, flees sideways when startled), frog (sits still most of the time,
short hops along the land surface, catches tiny prey with a tongue flick (visual only), prefers
wet/misted spots after `MIST`, never enters the water: hops back if it would). Land animals must
never fall into or float in the water. Feeding: frogs ignore flakes; crabs eat food that settled
near the shore; others as fish. `fast_forward` and simulated-minute rules unchanged (hunger etc.).
Keep behavior ≤ 2 ms with all species stocked.

## Not in this step

Shop UI and coins (step 3), health/temperature effects and death (later), reproduction.
