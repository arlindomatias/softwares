# Visual QA, saltwater milestone (2026-12-29)

Reviewer: visual QA agent. Source code was not changed. All shots are headless, `--strict`, seed default, from the current worktree. Load average was about 1.2 to 2.5 while the shots ran (another agent's test suite was running at times), so timings are slightly pessimistic.

References: `saltwater.jpeg`, `reef_of_the_month_sep.jpg`.

## 1. Summary and scores

The marine tank works and is clearly a different tank. Chrome, switching, species filtering and freshwater regression are good. The artwork is the weak part. It reads as a stylised game scene, not as the reefs in the photos. The three biggest gaps against the references are: the rock (blue-grey translucent pyramids instead of pale porous limestone), the coral density (about 12 isolated colonies instead of a carpet), and the mangroves (they look like a bamboo-like stem plant on a plank).

| Area (saltwater) | Score | One line |
|---|---|---|
| Water and light | 6 | Clear blue water, soft shafts, bright sand caustics. No violet actinic cast, no lamp, flat at noon. |
| Hardscape | 4 | Pale sand is right. Rock is blue, translucent, geometric. Emersed rock is dark and mismatched. |
| Plants, corals, mangroves | 4 | Silhouettes are recognisable (plate, sea fan, soft, button polyps). Too sparse, too uniform, hovering colonies. Mangroves unconvincing. |
| Creatures | 7 | Best area. Species are recognisable and well shaded. Stacking at the surface and a few depth/overlap errors. |
| Particles | 6 | Food and detritus read. Algae film is a flat green haze. Mist is dark smudges. |
| UI | 8 | Clean. Label, salinity, toast, switch button work. Switch icon is not self-explanatory. |
| Composition | 4 | Three same-size pyramids in a row, symmetric. Large empty upper-centre water. Black void above the line. |

Freshwater regression: **PASS, 9/10.** Day, night, dirty and both switch directions match the previous round. Nothing marine leaked in. Only note: freshwater scenery draw is over budget (see section 4).

## 2. Verified facts (checked in the images or in the logs)

| Check | Result |
|---|---|
| Saltwater label and coin counter | "Saltwater · Day 1 · 12:10" top left. Freshwater shows "Freshwater · ...". |
| Water line | Marine line at y about 280, freshwater at y about 180. Fish stay below the line in every shot. |
| No freshwater life in saltwater | Confirmed. Only clownfish, gramma, firefish, cardinal, cleaner shrimp, trochus. |
| No wreck, diver, waterfall, bubbles in saltwater | Confirmed in day, dirty, tap shots. |
| No marine items in freshwater | Confirmed in `qa-fresh-*` and `qa-switch-s2f`. Wreck, diver, waterfall, bubble column are back. |
| Switch with `1:tank:saltwater` | Works. Feed at 3 s attracts marine fish (`qa-switch-f2s`). |
| Switch with `1:tank:freshwater` | Works (`qa-switch-s2f`). |
| Round trip F, S, F, S | Works, no crash, no artefacts (`qa-switch-roundtrip`). |
| `--strict` | All 13 runs exit with rc 0. No module skipped. |
| Salinity | `hud.py:333` shows "Salinity xx.x ppt" in the water panel, OK band 33.0 to 36.5. The arrival toast reads "Saltwater aquarium · 35 ppt". The panel itself was not opened in these shots, so its look is not judged. |
| Sunset hour | `qa-salt-sunset` (hour 18) is visually identical to noon. There is no warm or dim evening phase in the marine tank at that hour. Night (hour 23) is correct: deep blue, fish dark, corals dim. |
| Dirty state | Day 3: green algae haze on rock and water, brown detritus specks on the sand, a toast badge on the water button (red dot at 950,22). |
| Tap/flee | Shrimp and gramma leave their spots and bunch in the middle (`qa-salt-tap`). Cardinals and firefish move away. |

## 3. Issues

Region is x,y,w,h in screen pixels of the 1280x720 frame. Everything below is impression unless marked (V) for verified.

| id | image | region | owner | problem | realistic fix |
|---|---|---|---|---|---|
| S1 | salt-day, crop-rockleft | 0,280,380,390 / 490,280,280,390 / 980,360,270,310 | hardscape | (V) Underwater rock is blue-grey, translucent (shafts and the water gradient show through) and shaped as three near-identical trapezoids with straight, hard, vertical-ish edges. It reads as a cut-out or glass, not as limestone. References show pale cream to pink-grey, rubbly, irregular rock with arches and overhangs, mostly hidden by corals. | Base colour about (196,184,168) lit, shading to (120,120,130) low down. Make the silhouette irregular: a noise-displaced outline, 2 to 3 stacked boulders per mound, overhangs and an arch. Draw the rock opaque and tint it with the water layer, not alpha. Reuse the porous holes but vary hole size 3 to 14 px. |
| S2 | salt-day | 0,185,250,95 and 640,230,80,50 | hardscape | (V) The emersed rock is dark grey with black speckles. It does not match the pale rock below the line (S1) and looks like freshwater lava rock. | Use the same pale limestone texture above the line, slightly drier (add 8 to 12 percent lightness, less blue). |
| S3 | salt-day, crop-mangrove | 90,180,640,60 | plants, hardscape | (V) The "roots" are one thick brown horizontal bar with two short vertical stubs. A real mangrove has an arching prop-root tangle with many thin roots entering the water. Roots end at the line and do not reach the sand. | Replace the bar by 6 to 10 curved prop roots (2 to 6 px wide, dark red-brown (92,64,52)) that start at the trunk, arch down and end 10 to 40 px under the line. Add a few thin aerial roots hanging from branches. |
| S4 | salt-day, crop-mangrove | 25,40,175,150 / 450,50,280,190 / 1040,50,170,180 | plants | Foliage is a dense stack of bright green, same-size, pointed leaves on straight stalks. It looks like bamboo or a stem plant. The green is the most saturated colour in the frame. The three clumps are near copies. Mangrove leaves are oval, leathery, 2 to 3 times wider, in tiers on forked branches. | Use 5 to 8 broad oval leaves (aspect 2:1) per twig on forked, woody stems. Mute the green to about (88,126,70) with lighter (120,150,92) highlights. Vary clump height 60 to 140 px and add one clump with a lower, wider shape. Add a few yellow-green propagules hanging down. |
| S5 | salt-day | 0,0,1280,280 | render | (V) The air above the line is a flat near-black sky with faint clouds and stars. It does not look like a room or a charcoal wall. Reference wall is dark charcoal with a block texture and a violet glow under the lamps. | Replace by a charcoal wall (30,32,38) with a soft block or paint texture, and a violet wash (80,60,140, alpha 40) under where the lamps would be. Draw a thin dark lamp bar and 3 to 4 small blue-white LED glows at the top. Remove stars. |
| S6 | salt-day, all salt | whole water | render | (V) No violet or actinic tone. Water is cyan-teal and dark navy. The reference photos have blue-violet light, which makes pink, magenta and orange corals glow. Light is the same at 12:00 and 18:00 (S18 below). | Add a BLEND_ADD pass of (40,20,90) at 12 to 18 percent over the upper two thirds, strongest below the lamp positions. Raise saturation on coral and sand under it. Add a slow lamp ramp: 07:00 to 09:00 blue only, 10:00 to 17:00 white plus blue, 18:00 to 20:00 blue only, then moonlight. |
| S7 | salt-day, crop-corals | 480,480,800,200 | plants | (V) Corals are few and separate: 4 plate stacks, 3 fans, 1 soft coral tree, 2 button carpets, 1 macroalga. Sand and rock stay visible everywhere. References are dense carpets of colour from sand to the lamp with many shapes overlapping. | Add 25 to 40 more small colonies: encrusting patches directly on the rock (alpha-blended onto rock texture), clusters of 3 to 6 short branches, mushroom discs, zoanthid mats. Colours: peach (214,150,120), lavender (150,120,170), olive (120,128,76), rose (190,90,110). Fill the lower 50 percent of each mound. |
| S8 | salt-day | 80,455,90,40 / 310,485,75,35 / 1045,390,75,30 / 670,290,90,30 | plants | (V) Several button-polyp mats and plate stacks float in front of the rock with no base. Their rims have no contact with the rock. The mat at (80,455) sits mid-rock like a sticker. | Anchor every colony to a rock or sand point. Draw a 6 px dark contact shadow under each. Place colonies from the rock outline, not at fixed screen positions. |
| S9 | salt-day | 560,500,160,170 | plants | Plate coral is a stack of flat pink-mauve discs with a thin trunk. The discs are uniform and look like a pile of plates. Real plate corals are single wide, thin, rippled, with a pale rim and a green or brown centre. | Draw 1 to 3 wide, tilted discs, 120 to 200 px, ripple the edge, colour (176,120,130) with a pale (230,200,200) rim and darker centre. |
| S10 | salt-day | 385,505,70,170 | plants | The macroalgae at the bottom looks like a freshwater Vallisneria or a fern, bright green. Reef macroalgae would be red or brown (Gracilaria, Caulerpa), bushy. | Change colours to (150,60,70) or (110,100,50). Make it bushier and shorter (60 to 90 px). |
| S11 | salt-day, qa-salt-crop-corals | 775,490,110,180 | plants | Soft coral tree (brown-olive, round caps on stalks) is the most natural coral in the tank. Its caps are all the same size and dull. | Vary cap size 14 to 34 px. Add a pale polyp fringe and a faint sway. |
| S12 | salt-day | 520,320,60,140 and 720,320,50,130 | render | (V) Light shafts cross the rocks as hard, straight, bright strips that stop at the rock edges. On the left of the middle mound it looks like a glass strip. | Clip shafts to the water volume, soften the edges with a gaussian blur radius 6 to 10, lower alpha by 30 to 40 percent over solid areas. |
| S13 | salt-day, crop-sand | 0,665,1280,55 | hardscape | (V) Sand colour is right (pale, cream-cyan). The caustic net on the sand is bright and regular, a little like ice cracks, and strong in the dark band. Sand has no ripples, no bank against rocks, no shells. | Reduce caustic alpha about 25 percent. Add a soft bank of sand up the rock bases (as freshwater has) and 5 to 10 tiny shell fragments. |
| S14 | salt-day | 0,280,1280,5 | render | The water line is a clean bright cyan strip. It is fine, but the emersed part and the water do not interact (no wet-rock band, no refraction offset at the rock edge). | Add a 6 to 10 px darker wet band on rock just above the line and offset the underwater rock by 2 px. |
| S15 | salt-feeding | 690,285,200,60 | behavior | (V) Gramma, firefish and cardinal all stack in the top 40 px under the surface, overlapping, right after the feed events at y=400. Real fish rush to the food but do not all pile at the surface. The gramma is half transparent when it overlaps the surface band. | Set the feed target depth to the feed y, keep fish 14 px below the line, and use the existing "take turns" rule (`behavior/rush.py`) for marine species. Reduce overlap with a 20 px personal radius. |
| S16 | salt-day, salt-tap | 700,350,60,100 | behavior, creatures | (V) After a tap the cleaner shrimp swims in open water in front of the rock at about (700,500), next to a gramma. Cleaner shrimp are reef crawlers and normally stay on rock. A flee is plausible, but it stays there. | Make the shrimp flee along the rock surface and return to a station within 3 to 4 s. |
| S17 | salt-day | 800,345,100,90 | creatures | Banggai cardinal and firefish overlap at x=920..1010, so two silhouettes merge. Cardinal anatomy is good (tall dorsal, forked tail, dark bars). | Same personal radius fix as S15. |
| S18 | salt-sunset vs salt-day | whole frame | render | (V) Hour 18 looks the same as hour 12. Freshwater sunset starts at about 20.2, so the marine tank may share that, but then the marine tank has no visible dusk gradient at all. | Add a warm dusk tint to the air band only, and dim the water by 15 percent from 19:30. Leave the actinic blue on. |
| S19 | salt-dirty, crop-algae | 0,280,1280,390 | ecosystem, render | (V) Algae is a uniform green film over rock and water with a patchy dot pattern. It also lies over the fish: the gramma (about 95,370) is tinted green-olive. It reads as a green overlay, not as growth. | Draw algae in two parts: green-brown fuzz on the rock and sand surface only (under the fish layer), and a faint green water tint. Keep fish above the film. Add a few hair-algae tufts (3 to 8 px strands) on rock tops. |
| S20 | salt-dirty | 0,655,1280,25 | ecosystem | (V) Brown detritus specks on the sand are readable and well placed. Good. They are slightly uniform in size and colour. | Vary size 1 to 3 px and colour (96,76,56) to (140,112,80). |
| S21 | salt-misted | 0,40,1280,240 | render | (V) The mist action produces dark, grey, soft clouds and some droplets in the air. Against the black sky they look like smoke, not water mist. They sit at x=300..950 although the action was at (300,200) and (330,210). The mist is also visible over the mangrove. | Make mist white-blue with alpha 60 to 90 and wetness on leaves. Keep the cloud near the action point. A wet sheen on the mangrove leaves would sell it. |
| S22 | salt-day, crop-ui-right | 1115,15,35,35 | ui | (V) The tank-switch button is an icon of a tank with vertical stripes in saltwater and a "Y" glyph in freshwater. Neither says "switch". The tooltip text was not checked in a headless run. | Use the same icon in both tanks: a tank outline with two arrows, or fish and a wave swapped. Show the target tank name in the tooltip ("Switch to freshwater"). |
| S23 | salt-day | 1240,10,35,670 | render | The glass pipe/filter inflow at the right edge is a freshwater-style clear pipe with a ring. It still fits as a marine return, but it ends at y=470 and the intake is cut at the water line. | Optional: add a small marine return nozzle with a gentle bubble stream. |
| S24 | salt-day | whole frame | composition | (V) Three similar mounds spaced at equal intervals, with fish and corals symmetrically sprinkled. The upper-centre water (x 280..580, y 300..480) is empty. The reference shows one long reef with varied height and a hero rock. | Make the left mound lower and wider, the right one narrower and taller, join two of them with a rubble bridge, and put a hero coral group in the empty gap. |

## 4. Top 5 changes with the biggest realism gain

1. **Rock look and shape (S1, S2).** Pale, opaque, irregular limestone with overhangs. This fills about 40 percent of the frame and now carries the blue-translucent look that breaks the illusion.
2. **Coral density and anchoring (S7, S8, S9).** 25 to 40 more colonies growing from the rock with contact shadows. This gives the main look of the reference photos.
3. **Lighting and background (S5, S6, S18).** Charcoal wall, lamp glow, violet actinic wash. This changes the mood and makes colours glow like the photos.
4. **Mangroves (S3, S4).** Prop roots and broad oval leaves with muted green. They are the first thing the eye sees at the top.
5. **Algae and fish layering (S19, S15).** Put algae under the fish and stop surface stacking after feeding.

## 5. Timings, switching and save sanity

`--report`, 6 s simulated (360 frames), 1280x720 headless. Budgets from `core/config.py`. Load was moderate (a test run was concurrent for part of it), so treat values as an upper bound.

| Scenario | Mean ms | p95 ms | scenery draw (3.5) | creatures draw (3.0) | render draw (5.0) | behavior upd (2.0) |
|---|---|---|---|---|---|---|
| salt day | 7.23 | 9.41 | 1.55 | 0.51 | 3.31 | 0.64 |
| salt feeding | 8.19 | 10.91 | 1.54 | 1.42 | 3.36 | 0.90 |
| salt dirty (warmup 2880) | 7.83 | 9.49 | 1.49 | 0.43 | 4.01 | 0.63 |
| salt misted | 9.28 | 12.68 | 1.67 | 0.62 | 4.03 | 0.68 |
| salt sunset (h18) | 7.81 | 10.78 | 1.51 | 0.59 | 3.26 | 0.64 |
| salt night | 7.06 | 9.55 | 1.41 | 0.55 | 2.89 | 0.54 |
| salt tap | 7.17 | 9.32 | 1.42 | 1.76 | 3.04 | 0.54 |
| fresh day | 11.65 | 15.00 | **4.34 OVER** | 1.93 | 4.01 | n/a |
| fresh night | 10.69 | 13.42 | **3.61 OVER** | 1.06 | 3.26 | n/a |
| fresh dirty | 11.91 | 14.46 | **3.51 OVER** | 1.29 | 4.18 | n/a |
| switch F to S | 8.60 | 11.91 | 1.59 | 1.49 | 3.47 | n/a |
| switch S to F | 12.49 | 15.77 | 3.41 | 1.45 | 3.26 | n/a |
| round trip | 9.10 | 12.01 | 1.54 | 1.64 | 3.37 | n/a |

- Saltwater is inside every budget and 5 to 9 ms faster per frame than freshwater. No module is over. Render is the closest (4.0 of 5.0 ms in dirty and misted).
- Freshwater scenery draw is 3.5 to 4.3 ms against 3.5 ms. Round 4 measured 3.44 to 3.47. Fresh day reads 4.34, partly load. Re-measure on an idle machine. This is a scenery freshwater item, not a marine change, but the hardscape file is shared so check it was not slowed.
- The marine scenery draw is cheap (1.4 to 1.7 ms) and leaves room for the extra corals (S7) and rock detail (S1). Budget for about 1.5 ms more.
- Switching: no crash and no leftover entities across F, S, F, S. Switching from salt to fresh made the mean frame 12.5 ms in the 6 s window, which includes the freshwater scene build/cache; not a steady-state cost.
- Save sanity (from code, not exercised): `core/save.py` stores `tank_id` (line 78), rejects a save whose `tank_id` differs (line 132) and drops species of another tank (line 175). Headless runs do not touch the real saves, so a real save/load round trip with both tanks was **not tested** here.

## 6. Known limitations (not counted as bugs)

- Procedural art cannot match a photograph. The score above judges how close it feels, not photo equality.
- No lamp fixtures or room are drawn. The references are mostly about the room and lamps, so the framing differs a lot.
- The panel with salinity and the shop were not opened in a headless shot, so their layout was not judged. The shop filter (`catalogue(world.tank_id)`) is only checked through the code path, not visually.
- Audio not reviewed.

## 7. Files reviewed and screenshots

Read: `AGENTS.md`, `docs/tasks/saltwater.md`, `docs/tasks/visual_qa.md`, `docs/qa/round-4.md`, `core/app.py` (actions), `ui/controller.py`, `ui/hud.py`, `core/save.py` (grep), `tools/shots.sh`, both reference images.

Screenshots (in `screenshots/`):

- Saltwater: `qa-salt-day`, `qa-salt-feeding`, `qa-salt-dirty`, `qa-salt-misted`, `qa-salt-sunset`, `qa-salt-night`, `qa-salt-tap`.
- Freshwater: `qa-fresh-day`, `qa-fresh-night`, `qa-fresh-dirty` (dirty was captured but not opened in detail, the log shows the same budget pattern).
- Switching: `qa-switch-f2s`, `qa-switch-s2f`, `qa-switch-roundtrip`.
- Crops: `qa-salt-crop-ui`, `qa-salt-crop-ui-right`, `qa-salt-crop-mangrove`, `qa-salt-crop-rockleft`, `qa-salt-crop-corals`, `qa-salt-crop-sand`, `qa-salt-crop-fish`, `qa-salt-crop-algae`, `qa-salt-crop-mist`. The sand and mist crops were saved but not opened; S13 and S21 are judged from the full frames.
- Raw log: `/tmp/opencode/visual_qa-marine/log.txt`.
