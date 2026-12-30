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

## Saltwater aquarium

Press `F2` to switch aquariums during play.
The toolbar also provides a tank-switch button.
Each tank keeps independent animals, water, coins, and layouts.
Inactive tanks catch up when revisited.
Frozen tanks keep their parameters unchanged.
Switching stops an active live stream.

The marine paludarium follows the supplied reference photographs.
It combines pale sand, limestone, corals, and emersed mangroves.
Marine animals include clownfish, grammas, firefish, cardinalfish, a blue tang, and a starfish.
Cleaner shrimp and trochus snails complete the stock.
The shop lists species suitable for the active tank.
Saltwater changes use matched seawater at 35 ppt.
Existing feeding, cleaning, lighting, camera, and pruning controls apply.
Coral pruning represents fragging.
Cardinalfish can reproduce under suitable conditions.
Other marine species require specialized breeding conditions.

Freshwater saves remain at `save/tank.json`.
Marine saves use `save/tank-saltwater.json`.
Start directly with the marine aquarium:

```bash
conda run -n aquarium python run.py --tank saltwater
```

## Run

```bash
conda env create -f envs/aquarium.yaml       # once
conda run -n aquarium python run.py          # play
conda run -n aquarium python run.py --help   # headless runs, screenshots, scripted actions
```

Keys: `1`–`8` tools (look, feed, scrub, siphon, tap, mist, water change, prune), `L` lights (schedule /
on / off), `Space` freeze, `R` rest mode (hides every control; `R` or `Esc` brings them back),
`Tab` info panel, `P` photo mode, `0` or `Home` whole view, `H` help, `M` mute, `[` `]` volume, `F11` or `Alt+Enter` full screen,
`F3` performance overlay, `F12` screenshot, `Esc` quit.

**Real time.** The tank runs on the PC's date and time and is saved (`save/tank.json`; in the
executable `%LOCALAPPDATA%\Aquarium\save`) every 2 minutes and on quit. Time keeps passing while
the game is closed: on start the tank catches up (fish get hungry, algae grow, waste builds up).
**Freeze** (`Space` or the snowflake button) keeps every tank value as it is (hunger, water, algae,
temperature) while real time goes on and the animals keep swimming: use it before a trip.
**Heater**: `T` or the thermometer button switches it on/off, `+`/`−` set the thermostat (18–32 °C);
without it the water drifts to the room temperature.
**Layout editor** (`E` or its toolbar button): drag the stones, the diver, the
shipwreck and the plant groups along the sand; `F` or right click flips an item; "Reset layout" restores
the original. Stones and the diver may not overlap or block the cave by the sand. The layout is saved
with the tank. The land, the waterfall and the driftwood are fixed.

**Camera**: the mouse wheel zooms at the mouse (up to 4x), dragging with the middle or right button
moves the view. **Photo mode** (`P` or the camera button) hides the controls to frame a picture; click or
`Enter` saves it in `screenshots/` without the interface.
**Plants** on the sand grow slowly in real time (about two weeks for a hard-pruned rotala to come back)
depending on light, nitrate and temperature. Cut them with the pruning tool (`8`): the dashed line shows
the height of the cut; siphon the loose leaves before they rot.

**Life.** Animals age as in reality: one day in the tank is one day of life, so a cherry shrimp lives
about a year and a half and a neon tetra about five. Dirty water, the wrong temperature and long hunger
make them sick (pale, thin, slow); good conditions heal them. A weekend without food is harmless, about
three weeks kill. A healthy, well-fed pair breeds: cherry shrimp every one to three months, most fish a few
times a year, up to a limit per species. The young are born tiny and take months to grow up; the shop buys
them once grown. A dead animal stays in the tank and pollutes the water until you siphon it. Amano
shrimp, nerites, the betta (a single male), Java loaches and glass catfish do not breed here.

**Live stream** (`V` or the broadcast button; needs `ffmpeg`): shows the tank live on YouTube, Twitch or any
RTMP(S) server, 720p at 30 fps, without the controls. Set it up once with `python run.py --stream-setup`, which
asks for the platform and the stream key (from YouTube Studio > Go live, or the Twitch dashboard). The key is
stored in `~/.config/aquarium/stream.json`, readable only by you, never in the project. The game always asks
before going live and shows a red LIVE mark while it is. Only the game's own sound is sent (Linux with
PipeWire; elsewhere the stream is silent). While you are live, `ffmpeg` carries the key in its command line,
which other programs of the same user can read.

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
  `Aquarium-Setup.exe` installs that same file for the current user, without an administrator:
  Start menu and desktop shortcuts, uninstaller, English or Portuguese. Removing it keeps the tanks.
- `Aquarium-linux`: `Aquarium-linux.tar.gz` with a single `Aquarium` binary (built on Ubuntu
  22.04, runs on most current distributions): `tar -xzf Aquarium-linux.tar.gz && ./Aquarium`.
  Cache, saves and screenshots go to `~/.local/share/Aquarium`.
  `aquarium_<version>_amd64.deb` installs that same file on Ubuntu 22.04 and newer, with a menu entry:
  `sudo apt install ./aquarium_<version>_amd64.deb`. Removing it keeps the tanks.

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
| `tools/icon.py`, `tools/build-deb.sh`, `packaging/` | Program icon, Ubuntu package and Windows installer, used by the build |
| `envs/` | Conda environment and its lock |
| `docs/` | Plan, agent task specifications, visual QA reports |
