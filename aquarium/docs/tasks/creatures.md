# Task: creatures (drawing fish and shrimp)

Package: `src/aquarium/creatures/`. Budget: **3 ms** per frame for all ~40 animals.
Read `AGENTS.md` and `src/aquarium/core/` first, especially `core/species.py` and `Fish` in
`core/world.py`. You only DRAW: `behavior` moves the animals and fills `pos`, `vel`, `facing`,
`pitch`, `swim_phase`, `state`, `mouth_open`, `depth`, `size`. Read-only for you.

Layer: `CREATURES`. Draw animals sorted by `depth` (back first).

## Approach (procedural sprites, cached)

1. At `build()`, for each species pre-render a **tail-beat cycle of ~12 frames** at 3–4× then
   smoothscale down to the real size (`species.length_cm * config.PX_PER_CM`). The body is built from
   a spine: a smooth outline from a width profile (pointed snout, deepest at ~35% of the length,
   narrow caudal peduncle) bent by a travelling wave whose amplitude grows toward the tail
   (`swim_phase` picks the frame).
2. Shading: darker back, lighter belly (vertical gradient within the body), soft rim light on the
   back, subtle scale texture, gill-cover line, round eye with dark pupil and a tiny white highlight.
3. Fins: translucent (alpha 50–140), with fine rays, slightly trailing the body motion. Caudal fin
   forked for tetras/rasboras, rounded for gourami.
4. Turning: `facing` goes smoothly from -1 to 1; draw the sprite mirrored by sign and squashed
   horizontally by `max(abs(facing), 0.15)` so turns look 3-D. Pitch: rotate by `pitch` (cache
   rotations in 4–5° steps, lazily).
5. Depth: scale by `0.78 + 0.27 * depth` and blend toward the water colour (teal-blue, darker)
   for small `depth`; quantise to ~4 depth buckets to keep the cache small.
6. Night: when `world.light` < 0.3 neon tetras fade (stripe and red dimmer, body paler), like real
   neons at night. Other species just render normally (`render` darkens the frame).
7. Cache everything by (species, frame, mirrored, squash bucket, rotation bucket, size bucket, depth
   bucket); evict with a simple LRU if it grows above ~3000 surfaces.

## Species details (colours in `species.colors`)

- **Neon tetra**: slender; iridescent blue-cyan stripe from the eye to the adipose fin that
  shimmers with angle (vary brightness with `pitch` and `facing`); red on the lower rear half;
  silvery belly; nearly clear fins.
- **Harlequin rasbora**: deeper copper-pink body, black triangular wedge from under the dorsal fin
  narrowing to the tail base, reddish fins.
- **Panda cory**: stocky armoured body, flat belly, black eye mask, black dorsal fin, black spot at
  the tail base, two pairs of short barbels that wiggle, eyes high on the head.
- **Otocinclus**: slender sandy body with a dark lateral stripe, sucker mouth underneath.
- **Honey gourami**: tall oval body, honey orange, dark throat, long thread-like pelvic feelers that
  trail and wave (draw as thin animated lines), long anal fin.
- **Cherry shrimp**: side view, curved segmented abdomen, translucent red shell with a lighter
  saddle, carapace, eye on a stalk, two long thin antennae that sweep, walking legs moving when
  `vel` > 0 and swimmerets fluttering; tail fan. Use `swim_phase` for leg cycle.

Extras: `mouth_open` opens the mouth; a faint soft shadow on the substrate under animals within
~40 px of `terrain.floor_y(x)`; tiny gill movement.

## Done when

`tools/check.sh` passes, `screenshots/day.png` and `screenshots/feeding.png` show recognisable,
realistic species (compare with photos you know), no flicker, turns look smooth in the window, and
`creatures.draw` ≤ 3 ms in `--report`.
