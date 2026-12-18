# Paludarium

A realistic freshwater paludarium in **pygame-ce**: a planted tank with a mossy land section, a small
waterfall and mist above the water, stocked with neon tetras, harlequin rasboras, panda corydoras,
otocinclus, honey gouramis and cherry shrimp. Visual realism first, plus interaction: feed the
fish, scrub algae off the glass, siphon the substrate, change water, tap the glass, mist the land
and switch the lights. The water slowly gets dirty (algae, waste, nitrate) if you do not take care
of it.

Built by a team of AI agents (OpenCode) coordinated by an orchestrator; rules, ownership and
contracts are in [`AGENTS.md`](AGENTS.md), per-agent specifications in [`docs/tasks/`](docs/tasks/),
progress in [`docs/plan.md`](docs/plan.md).

## Run

```bash
conda env create -f envs/aquarium.yaml       # once
conda run -n aquarium python run.py          # play
conda run -n aquarium python run.py --help   # headless runs, screenshots, scripted actions
```

Keys: `1`–`7` tools (look, feed, scrub, siphon, tap, mist, water change), `L` lights (schedule /
on / off), `Space` freeze, `R` rest mode (hides every control; `R` or `Esc` brings them back),
`Tab` info panel, `H` help, `M` mute, `[` `]` volume, `F11` or `Alt+Enter` full screen,
`F3` performance overlay, `F12` screenshot, `Esc` quit.

**Real time.** The tank runs on the PC's date and time and is saved (`save/tank.json`; in the
executable `%LOCALAPPDATA%\Aquarium\save`) every 2 minutes and on quit. Time keeps passing while
the game is closed: on start the tank catches up (fish get hungry, algae grow, waste builds up).
**Freeze** (`Space` or the snowflake button) keeps every tank value as it is (hunger, water, algae,
temperature) while real time goes on and the animals keep swimming: use it before a trip.
**Heater**: `T` or the thermometer button switches it on/off, `+`/`−` set the thermostat (18–32 °C);
without it the water drifts to the room temperature.
**Layout editor** (`E` or the last toolbar button before full screen): drag the stones, the diver, the
shipwreck and the plant groups along the sand; `F` or right click flips an item; "Reset layout" restores
the original. Stones and the diver may not overlap or block the cave by the sand. The layout is saved
with the tank. The land, the waterfall and the driftwood are fixed.

**Shop** (`B` or the bag button): buy animals with coins, or sell them back at half price (Sell
tab, then click an animal). A new tank starts with 60 coins; you earn more by caring for it:
feeding hungry fish, cleaning real dirt, water changes (capped per day) and a daily bonus at 20:00
for clean water and healthy animals. Besides the starting six species the shop sells a zebra
nerite snail, a male betta, ram cichlids, golden pencilfish, and for the land a red devil crab and
a yellow-banded dart frog; also Amano shrimp, Java loaches, glass catfish and goldstripe rasboras. Each species shows its preferred temperature: set the heater to suit
your stock. Limits keep the tank realistic (one male betta, one ram pair, 90 animals). `--new` starts a new tank (the old save is kept as `tank.json.old`);
`--hour H` runs a fast demo clock instead, without saving.

## Executables (Windows and Linux)

In GitHub, run **Actions → Build Aquarium → Run workflow**. It builds and smoke-tests:

- `Aquarium-windows`: a single `Aquarium.exe` that needs no Python. Cache, saves and `F12`
  screenshots go to `%LOCALAPPDATA%\Aquarium`.
- `Aquarium-linux`: `Aquarium-linux.tar.gz` with a single `Aquarium` binary (built on Ubuntu
  22.04, runs on most current distributions): `tar -xzf Aquarium-linux.tar.gz && ./Aquarium`.
  Cache, saves and screenshots go to `~/.local/share/Aquarium`.

## Layout

| Path | Contents |
|---|---|
| `run.py` | Entry point |
| `src/aquarium/core/` | Contracts and main loop: config, terrain geometry, world state, species, events, draw layers |
| `src/aquarium/render/` | Water volume, caustics, light rays, bubbles, waterfall, surface, mist, lighting, glass |
| `src/aquarium/scenery/` | Hardscape (backdrop, land, moss, sand, rocks, driftwood) and plants |
| `src/aquarium/creatures/` | Procedural fish and shrimp sprites |
| `src/aquarium/behavior/` | Swimming, schooling, feeding, fleeing, resting |
| `src/aquarium/ecosystem/` | Food, waste, algae, water chemistry |
| `src/aquarium/ui/` | Tools, toolbar, info panel, help |
| `src/aquarium/audio/` | Procedural sound |
| `tests/` | pytest suite |
| `tools/check.sh` | Every check (syntax, tests, strict headless run with frame-time report) |
| `tools/shots.sh` | Standard screenshot set in `screenshots/` (git-ignored) |
| `envs/` | Conda environment and its lock |
| `docs/` | Plan, agent task specifications, visual QA reports |
