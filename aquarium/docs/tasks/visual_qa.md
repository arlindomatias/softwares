# Task: visual QA (realism review from screenshots)

You review screenshots and write a report; you never edit code. Read `AGENTS.md` and the task file of
each visual module (`docs/tasks/render.md`, `hardscape.md`, `plants.md`, `creatures.md`,
`ecosystem.md`, `ui.md`).

Input: the PNGs in `screenshots/` named in your request (made by `tools/shots.sh`: `day`,
`feeding`, `startle`, `dirty`, `cleaning`, `misted`, `sunset`, `night`). Open each image and look
at it carefully, also zooming into regions (crop with python/pygame and save
`screenshots/qa-crop-*.png` if you need a closer look).

Judge against real photographs of planted freshwater paludariums: would a viewer believe this is a
photo or a high-quality render of a real tank? For each image list the problems, worst first.

Write `docs/qa/round-<N>.md` with:

1. A score per area from 1 to 10 for realism: water & light (render), hardscape, plants, fish &
   shrimp (creatures), particles (food/waste/algae), UI (discreet, clean), overall composition.
2. A table of issues: `id | image | region (x,y,w,h) | owner module | what is wrong | what would make
   it realistic (concrete: colour values, sizes, alpha, positions)`. Owner module is one of render,
   hardscape, plants, creatures, behavior, ecosystem, ui.
3. The top 5 changes with the biggest realism gain.

Be concrete and visual; "looks fake" is not useful, "the caustics are uniform blobs of ~40 px,
real caustics are thin bright lines forming a net of 15–30 px cells" is.
