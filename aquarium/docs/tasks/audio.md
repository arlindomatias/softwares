# Task: audio (procedural sound)

Package: `src/aquarium/audio/`. Budget: **0.5 ms** per frame. Read `AGENTS.md` and
`src/aquarium/core/` first. You never read input and never draw; you listen to events and world
state. No sound files: synthesise every sound with numpy at `build()` and turn it into
`pygame.sndarray.make_sound` (16-bit stereo, match `pygame.mixer.get_init()`).

If `pygame.mixer.get_init()` is None (headless or no audio device), `build()` must return an empty
`Module()` and never crash. Respect `world.muted` and `world.volume` every frame.

## Sounds

Loops (seamless; cross-fade the loop ends):
- **Filter / room tone**: low hum + soft brown noise, very quiet (~0.08).
- **Waterfall trickle**: band-passed noise with slow random amplitude modulation and tiny droplet
  clicks, panned left (the waterfall is at x ≈ 410 of 1280), ~0.15.
- **Bubbles**: the filter outlet stream on the right: random soft "blip" sweeps (short sine chirps
  rising in pitch), sparse.

One-shots (pan by event `pos.x`; volume by strength; vary pitch per play by ±8 % using a few
pre-generated variants):
- `FEED`: a light sprinkle rustle + tiny plops on the water.
- `TAP_GLASS`: dull glass knock (damped low sine ~180 Hz + click).
- `SCRUB`: squeaky scraping friction while events keep coming (start/stop with a short fade).
- `SIPHON`: gurgling suction while active.
- `WATER_CHANGE`: pouring water for ~4 s.
- `MIST`: spray bottle "pssht" (high-passed noise burst, 0.25 s).
- `LIGHTS`: small switch click.
- `SURFACE_GULP`, `SPLASH`, `FOOD_EATEN`: tiny plops (FOOD_EATEN very quiet, max 4 per second).

Night (`world.light` < 0.2): loops 30 % quieter. Total level must stay calm and pleasant, like a
quiet room with a tank in it.

## Done when

`tools/check.sh` passes (headless: no audio, no crash); in the window the sounds play, nothing
clips or crackles, audio ≤ 0.5 ms in `--report`.
