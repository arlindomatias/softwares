# Task: diver ornament air stone (hardscape + render + audio)

User request 2026-12-13: the aerator's bubbles came out near the surface (filter outlet) and were
hard to see. Move them to the bottom: a classic aquarium **diver ornament** (old-style hard-hat
diving suit) standing on the sand, with the bubble stream coming out of the top of the helmet.

## Core (done by the orchestrator)

- `config.DIVER_BASE = (760, 662)` (centre of the feet on the sand), `config.DIVER_HEIGHT = 112`,
  `config.AIR_OUTLET = (760, 552)` (top of the helmet).
- Collision capsule `terrain.DIVER = ((760, 650), (760, 572), 22)` (fish swim around it; shrimp may
  climb on it: `floor_y(760)` is now the top of the helmet).

## Hardscape: draw the diver (layer `TERRAIN`, after the rocks; static, pre-rendered)

- About 112 px tall, 60 px wide, standing on a small rocky base half buried in the sand.
- Copper/brass round helmet with a front porthole (dark glass with a highlight, metal ring and
  little bolts) and two small side ports, breastplate (corselet) with bolts, grey-beige canvas suit
  with folds, heavy boots, a weight belt, an air hose curling from the back of the helmet down to the
  base. Slightly worn: a little green algae/patina on the copper, moss tufts on the base.
- Ornament look (painted resin), lit from the top lamp, soft contact shadow on the sand. Must stay
  inside the collision capsule ± a few px.

## Render: bubbles

- The main visible bubble stream now rises from `config.AIR_OUTLET`: a lively column of bubbles of
  mixed sizes (2–9 px), wobbling and spreading a bit as they rise, drifting slightly with
  `world.current`, popping at the surface with small ripples where the column arrives.
  Bubbles from the helmet come in short bursts (like a real air stone through an ornament):
  steady stream plus a larger "glug" every 2–4 s.
- The filter outlet keeps only surface agitation (ripples, a few tiny bubbles just under the
  surface), no main stream.

## Audio

- The bubble loop/blips now come from the diver: pan by `config.AIR_OUTLET[0]` (left of centre),
  slightly louder and more "bubbly" (soft air-stone gurgle), with an extra deeper glug every 2–4 s
  (it does not need to be synchronised with render).
