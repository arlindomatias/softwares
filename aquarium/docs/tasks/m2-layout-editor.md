# M2 step 5a: layout editor (F9)

User decision D6: free placement in the water area; the land (with its caves) and the waterfall
stay fixed. Version 1 (2026-12-17): items move **along the sand** (anchor x; y follows the
substrate) and can be mirrored. The driftwood stays attached to the land. The shop will later
sell more plants/ornaments as new placements.

## Core (done by the orchestrator: `core/layout.py`, `tests/test_layout.py`)

- `world.layout`: `Placement(id, kind, x, default_x, half_width, flip, solid)`, `dx` = shift from
  the original. Items: `stone_big`, `stone_small` (solid), `diver` (solid), `wreck`, plant groups
  `val_a` (728), `val_b` (884), `rotala_a` (1076), `rotala_b` (1164), `rotala_c` (1268),
  `crypt_a` (662), `crypt_b` (852), `crypt_c` (1190), `crypt_d` (1240).
- `layout.limits(id)`, `layout.problem(id, x)` (solid items may not overlap), `layout.item_at(x, y,
  terrain)` (picking), `layout.move`, `layout.reset`; saved in the save file.
- Events: ui → `MOVE_ITEM(item_id, x, flip)` (on drop) and `LAYOUT_RESET`; core → after a
  successful change the terrain is **rebuilt in place** (`world.terrain` is the same object,
  ~90 ms) and `LAYOUT_CHANGED(item_id)` ("*" for a reset) is emitted; otherwise
  `LAYOUT_REFUSED(item_id, reason)`.
- Terrain fields to read **instead of the constants** (`terrain.ROCKS`, `DIVER`,
  `config.WRECK_BOX`, `config.DIVER_BASE`, `config.AIR_OUTLET`): `terrain.rocks`,
  `terrain.diver`, `terrain.diver_base`, `terrain.air_outlet`, `terrain.wreck_box`,
  `terrain.wreck_flip`. The constants remain only as the original layout.
- `world.edit_mode` (ui writes), `world.drag_preview` (ui writes: item id → (x, flip) while
  dragging; scenery draws the item there; nothing else changes until the drop).
- Scripted action `t:move:item_id,x[,flip]`.

## hardscape

Stones, diver and wreck become **movable sprites**: paint each once into its own cached surface
(position-independent, with its own soft contact shadow and a little sand heaped at its base that
blends with any sand), and blit them at `layout` positions (or `drag_preview`), mirrored when
`flip`; the static terrain (land, caves, back aquascape, sand) is painted without them. The wreck
keeps its PROPS split (its back part behind the fish / front part); moss/plants that hardscape
paints onto these items move with them. On `LAYOUT_CHANGED` nothing slow may happen (no repaint
of the big static canvases; at most re-blit). While `edit_mode`, an item under the cursor or being
dragged may be drawn by ui with an outline (ui's job) — hardscape just draws at the preview x.
Remove every use of the old constants in scenery.

## plants

The plant groups listed above become placeable: each group (vallisneria clumps, rotala stems,
crypt rosettes; anubias/moss on the stones must follow the stones) is built as its own set of
sprites relative to its anchor and drawn at `layout` x (or `drag_preview`), mirrored when flipped;
y follows the sand. Plants attached to the driftwood or the land do not move. Sway keeps working.

## ui

Edit mode: toolbar button (layout/hand-with-stone icon) and key `E`; Esc leaves it (set
`world.ui_modal` while active so Esc does not quit). In edit mode the tank tools are disabled;
hovering an item highlights it (soft outline or glow around its footprint, name tooltip
"Big stone · drag to move · F flip"); click-drag moves it horizontally (update
`world.drag_preview` every frame; the item follows the cursor x, clamped to `layout.limits`);
show a red tint/“can't place here” hint when `layout.problem` says so; on release emit
`MOVE_ITEM` (or cancel if there is a problem); `F` (or right click) flips the hovered/dragged
item; a "Reset layout" button with confirmation emits `LAYOUT_RESET`; toasts for
`LAYOUT_REFUSED`. A small banner "Editing layout — E or Esc to finish". Animals keep moving.

## behavior, render, ecosystem, audio (second wave)

Switch every use of the old constants to the terrain fields, re-read them on `LAYOUT_CHANGED`
(render: caustics/solid masks and diver bubble column at `terrain.air_outlet`; behavior: paths,
diver avoidance, ram territory, animals left inside a new solid pushed out; ecosystem: settled
particles under a moved stone re-settle; audio: diver bubbles panned at the new x).
