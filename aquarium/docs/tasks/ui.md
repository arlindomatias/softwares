# Task: ui (tools, toolbar, HUD, controls)

Package: `src/aquarium/ui/`. Budget: **1 ms** per frame. Read `AGENTS.md` and
`src/aquarium/core/` first. You are the only module that reads `world.input` (pygame events of the
frame, mouse position and buttons). You act on the tank **only by emitting events**
(`core/events.py`) and by writing `world.tool`, `world.speed`, `world.paused`, `world.volume`,
`world.muted`. Core already handles Esc (quit), F3 (debug overlay), F11 / Alt+Enter (full screen) and F12 (screenshot).

The UI must be discreet: the tank is the star. Translucent dark panels (alpha ~150), rounded
corners, small clean font (`pygame.font.SysFont("dejavusans,arial", 14)`), soft light text, no
bright colours except small status dots. Cache rendered text; re-render only when it changes.

## Tools (keys 1–7, and a toolbar)

Toolbar: horizontal row of 7 round buttons (~32 px) at the top-right corner, inside the band
above the water (y < 170; the water line is y = 180), each with a small procedural icon drawn with `pygame.draw` (no image files), a
tooltip with name + key on hover, and the active one highlighted.

| Key | Tool | Behaviour | Cursor |
|---|---|---|---|
| 1 | Look | Hover a fish (nearest within 30 px): small tag with species common name, scientific name in italics and a hunger bar. | normal arrow |
| 2 | Feed | Click anywhere: emit `FEED(pos=(mouse.x, water_top), amount=16)`; max one pinch per 0.4 s. | a pinch of flakes / food can |
| 3 | Scrub | Hold left button over the glass (water area): emit `SCRUB(pos, radius=40)` every 0.05 s while moving, and at least every 0.2 s while held still (audio keeps the scrub loop alive on these events). | magnetic algae scraper |
| 4 | Siphon | Hold over the water: emit `SIPHON(pos, radius=30)` every 0.1 s; draw the siphon tube from the top of the screen down to the cursor (translucent tube, slight bend). | the tube itself |
| 5 | Tap | Click on the glass: `TAP_GLASS(pos, strength)`; strength grows with fast repeated clicks. Small expanding ring at the point. | finger |
| 6 | Mist | Click/hold above the water: `MIST(pos)` max 2×/s; short spray cone animation from the cursor. | spray bottle |
| 7 | Water change | Click the button: animated progress (≈4 s) then emit `WATER_CHANGE(fraction=0.25)`; disabled while running. | — |

Hide the system cursor (`pygame.mouse.set_visible(False)`) for tools that draw their own cursor.
Right click always returns to Look.

## Other controls

- `L`: lights — cycles "schedule" → "on" → "off" → "schedule"; emit `LIGHTS(on=True/False/None)`.
- `Space`: pause. `+` / `-`: speed ×1, ×4, ×16, ×60 (`world.speed`).
- `M`: mute; `[` / `]`: volume.
- `Tab`: show/hide the info panel. `H` or `?`: help overlay with all controls. `U`: hide all UI.

## Info panel (top-left, small)

Clock (`world.day`, `world.hour` as "Day 2 · 14:35"), lights state, speed when ≠ ×1, then water:
temperature, pH, NH₃, NO₂, NO₃ (ppm), turbidity and algae (% from `glass_algae.mean()`), and
"fish fed" (mean hunger as a bar). Each value has a small status dot (green ok / amber / red);
thresholds: NH₃ & NO₂ > 0.25 red, NO₃ > 40 amber, > 80 red; algae > 30 % amber; turbidity > 0.3
amber.

Toasts: short messages bottom-centre that fade after 2.5 s ("Water change 25 % done", "Lights off",
"Speed ×16").

## Done when

`tools/check.sh` passes; in the window every tool works with mouse and keys, the toolbar, panel,
help and toasts look clean; ui ≤ 1 ms in `--report`. Also make `--actions "0:tool:siphon"` show
the corresponding cursor where possible (core sets `world.tool`; read it every frame instead of
keeping a private copy).

## Full screen (added 2026-12-17)

Core owns the switch: `F11` / `Alt+Enter` toggle, `Esc` leaves full screen before it quits, and
`world.fullscreen` tells the current state (read only for ui). Ui adds:

- A small full-screen button at the end of the toolbar (or next to it), drawn in the same style:
  "expand" icon (four outward corners) when windowed, "collapse" icon when `world.fullscreen` is
  true; tooltip "Full screen (F11)" / "Leave full screen (F11 / Esc)". A click emits
  `events.FULLSCREEN` with `on=None` (toggle). It must not change the active tool.
- A line in the help overlay: `F11` full screen (Esc leaves). A toast when the state changes
  is optional (short, not on start-up).
