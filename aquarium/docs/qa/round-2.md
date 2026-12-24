# Visual QA, round 2 (2026-12-17)

Images reviewed: `day`, `feeding`, `startle`, `dirty`, `cleaning`, `misted`, `sunset`, `night` (1280x720) plus
zoomed crops `screenshots/qa2-crop-*.png` (sand, sand2, school, waterline, twigs, diver, wreckedge, right, algae,
waste, night, mist, toolbar, corys, feed). Every issue below was checked on a crop. Round-1 items that are fixed are
not repeated in the issue table (see "Round-1 status"). Verdict: the tank now reads as a high-quality
illustration with a convincing light cue (caustics, meniscus, floating plants, night tint). What still separates it
from a photograph is: pale, stiff corydoras, a straight hard seam where the props meet the sand, very straight tall
blades, a left-heavy fish layout, and a dirty state that overshoots into an opaque green carpet.

## 1. Scores (1-10, realism; round 1 in brackets)

| Area | Score | One-line reason |
|---|---|---|
| Water and light (render) | 7.5 (6) | Caustic net on sand, meniscus band, wobbling bubble column, droplet mist and a readable blue night are in. Missing: warm sunset tone, refraction shift, a hard black seam line at the waterline at night/sunset. |
| Hardscape | 7.5 (6.5) | Twigs now have side branches and bark, wreck/diver/sand better, bush behind the bow is gone. Straight horizontal seam under the wreck, tube ending in mid-air at the right. |
| Plants | 7 (6) | Floating Salvinia mats, veined broad leaves, mixed-tone stem plants, foreground leaves occlude fish. Tall blades are still ruler-straight and aliased; background bushes look like tiny broccoli. |
| Fish and shrimp (creatures) | 6.5 (5) | Rasboras and neons are good (shaded bodies, translucent fins). Corys still pale grey-white with a stiff dark fin block; shrimp are saturated red and blurry. |
| Particles (food, waste, algae) | 7 (6) | Waste and algae are now clearly readable. Algae overshoots: day 4 is a uniform opaque green carpet with 4 px blocky noise. |
| UI | 8.5 (8) | Dark bordered pills, clear icons, tube clear of the toolbar. `cleaning.png` shows no tool feedback. |
| Overall composition | 7.5 (7) | Strong depth bands; but fish cluster on the left rock wall (dark, low contrast) while x 880-1270 is nearly empty. |

## 2. Issues

| id | image | region (x,y,w,h) | owner | what is wrong | what would make it realistic |
|---|---|---|---|---|---|
| W1 | day, dirty, feeding | 70-720, 640-660 | hardscape | Where the dark debris/rock strip under the wreck meets the sand there is a perfectly straight horizontal edge about 600 px long (crop `qa2-crop-sand.png`); the wreck, rock and diver sit on it with no contact shadow and no sand piled against them. | Add 8-12 px ambient-occlusion band (alpha 90, colour (20,30,25)) under the wreck, rock and diver base; jitter the sand/strip boundary with a +-4 px noise line and 2-3 gentle dunes; push a few sand grains/pebbles over the strip. |
| W2 | day, feeding, dirty | 540-760, 540-650 | creatures | Panda corys are still washed-out grey-white (about (215,215,205)) with a flat belly; the dorsal and tail marks are hard vertical dark rectangles that look like cut-outs (`qa2-crop-corys.png`). | Warm the body to (205,185,160) with a darker back (150,135,115), soften dorsal/tail marks into 2-3 px feathered edges, shorten the dorsal block by 30 %, add 1 px light lateral line, an alpha-70 shadow ellipse on the sand. |
| W3 | day, dirty | 720-760, 545-585 | behavior | A cory rests its snout on the diver's helmet (day) and another is drawn through the diver's body (dirty, 700-740, 570-600): bottom dwellers should not climb the diver. | Add the diver capsule (`terrain.DIVER`) to the cory avoidance/repel set with 12 px margin, so they path around it. |
| W4 | day | 880-1270, 200-560 | behavior | Fish distribution is lopsided: all rasboras and neons stay on the left rock wall, the right 40 % of the water column holds one gourami and a lone pencil fish. The dark wall gives the school poor contrast. | Give the school a drifting centre that wanders over the full x range (e.g. 150-1150) with a slow 60-90 s random target, keep the neons as a second group with a different centre; make 3-4 individuals leave the group at times. |
| W5 | feeding | 640-800, 180-240 | behavior | Fish still pile up at the surface during feeding: 4-5 rasboras and the gourami overlap at (640-780, 185-230) so their heads and tails merge (`qa2-crop-feed.png`). | Hard minimum separation of 18 px between feeding fish (not only a soft push), spread food targets over +-60 px, make large fish (gourami) take the closest flake first and let smaller ones queue 40 px behind. |
| W6 | dirty, cleaning | 0-1280, 180-640 | ecosystem | Day-4 algae overshoots: the left half and the wall are a uniform opaque green carpet with visible 4 px blocky noise (`qa2-crop-algae.png`); it reads as moss growing on the rock, hides the wall and the fish are low contrast. | Cap the veil alpha near 110 at day 4, add a low-frequency patch mask so 30-40 % of the glass stays clear, use a smooth (bilinear upscaled) noise instead of 4 px cells, keep speckles and dense corners. |
| W7 | cleaning | 0-1280, 0-720 | ui | `cleaning.png` is identical to `dirty.png`: no scrubber/siphon cursor, no cleaned stripe, no feedback that cleaning is happening. | Show the tool icon at the cursor, a 40-60 px wide stripe of cleared glass behind the scrub path fading back over 3 s, and a few bubbles/sparkle where it wipes. |
| W8 | sunset | 0-1280, 180-720 | render | Sunset (20:18) only looks like a darker teal; there is no warm shift, so it is not distinguishable from "dim afternoon". | Blend a (255,150,80) alpha 25-35 tint on the backdrop and top 40 % of the water, rim the plants with warm highlights, drop to the night blue gradually from 20:30. |
| W9 | night, sunset | 6-1274, 178-182 | render | A pure black 1 px line runs along the whole waterline at night and sunset (cyan stroke goes dark), so it looks like a seam between two images. | Multiply the meniscus colour by `light` instead of letting it hit black: min (40,70,80), keep a 1 px blue highlight, alpha 90. |
| W10 | day | 830-1230, 170-235 | plants | Salvinia mats are good but the lower edge of each mat has a stair-stepped alias and a hard black outline line along the waterline; roots are uniform straight strands of similar length (`qa2-crop-waterline.png`). | Draw leaves as individual 8-14 px ovals with a 1 px lighter edge, remove the black stroke, vary root length 10-45 px with a slight curve and alpha 120-170. |
| W11 | day | 650-920, 190-650 | plants | The 5-6 tall vallisneria blades at x 700-910 are perfectly straight, constant-width, aliased (stair-steps visible in `qa2-crop-diver.png`) and do not bend; they look like green rods. | Draw blades as 2-3 px wide curved polylines with antialiasing, taper to a tip, gradient (60,120,50) to (150,205,95), 4-8 px lateral bend at mid-height and slow sway with a per-blade phase. |
| W12 | day | 530-620, 430-560 | plants | The shrub behind the wreck bow (crop `qa2-crop-wreckedge.png`) is made of identical small round leaf blobs that read as tiny broccoli trees; a soft pale haze sits behind it at (550-580, 465-485). | Use 2-3 leaf shapes (lanceolate, fern frond) rotated randomly, 12-24 px, darker (30,70,45) for depth; remove or cut the pale haze alpha by half. |
| W13 | day | 1238-1256, 15-575 | hardscape | The vertical right-hand tube ends in mid-water at y about 575 with a ribbed cap, passes in front of the stem plants and looks like a glass rod hanging in the tank. | End the pipe at the substrate with a visible mounting (slight dark base) or fade it out gradually with the stem plants occluding it; reduce alpha to 90. |
| W14 | day, startle | 130-230, 630-660 | creatures | Cherry shrimp are drawn as saturated (220,40,40), slightly blurred red bars; two of them lie end to end at (140-200, 640) and read as one red centipede. | Colour (200,60,55) body with lighter (230,110,100) belly, sharp 1 px legs, 12 % smaller, separate shrimp by at least 20 px, add a tiny dark shadow on the sand. |
| W15 | day, sunset | 440-620, 85-160 | render | The waterline refraction offset (V7) is still absent: the backdrop foliage above and the rock below continue seamlessly at x 400-500 where the waterfall hits, so the water surface reads as a thin overlay. | Shift the underwater 2 px at the waterline with a slow sinusoid (period 90 px) and add 4 px of horizontal blur just under y 180 that fades over 12 px. |

## 3. Round-1 status

- V1 (cory overlap): fixed, corys are spread along the floor (a separate cory/diver clash remains, see W3).
- V2 (cory shading): improved, smaller mask, still pale and stiff (W2).
- V3 (rasbora sprites): improved, translucent two-tone fins and shaded body; the black wedge edge is still a straight line.
- V4 (rasbora stair): improved, looser school with mixed headings; still all on the left (W4).
- V5 (blur cloud at the bow): fixed, replaced by sharp foliage (small residual haze, W12).
- V6 (caustics): fixed, a clear net of bright lines on the sand.
- V7 (waterline refraction): improved, meniscus band present, no image shift (W15).
- V8 (Salvinia): fixed, three mats with roots; leaf-level detail still weak (W10).
- V9 (driftwood twigs): improved, side branches, bark and moss tufts; tips are still smooth tapers.
- V10 (plants react): not verifiable from stills, `day` and `startle` plants look identical; check in motion.
- V11 (blade gradient): improved for broad leaves (midribs, tone variation), not fixed for the tall blades (W11).
- V12 (rotala tower): improved, green-to-red tone variation and leaning stems; still dense.
- V13 (sand): improved, pebbles and caustics; still no contact shadows or dunes (W1).
- V14 (diver): improved, hose reaches the floor beside the leg; still crisp sprite, no contact shadow.
- V15 (bubble column): fixed, size and spacing vary and the column wobbles.
- V16 (glass algae): fixed, visible speckles and patches (now overshoots, W6).
- V17 (waste): fixed, 2-4 px dark brown specks readable on the sand.
- V18 (night too dark): improved, plants and wreck are readable in blue.
- V19 (self-lit fish at night): fixed, fish are tinted and dimmed with the scene.
- V20 (mist): fixed, droplets and a soft haze that fades gradually.
- V21 (toolbar): fixed, darker bordered pill, tube clear of the toolbar.
- V22 (wall light falloff): improved, darker towards the sand; crevices still sparse.
- V23 (fish in front of foliage): improved, foreground leaves now cover cory tails and some neon.
- V24 (feeding pile-up): improved, still overlaps at the surface (W5).
- V25 (shrimp): improved, legs and size better, colour and clumping still off (W14).

## 4. Top 5 changes with the biggest realism gain

1. **Contact shadows and a soft seam under the wreck, rock and diver (W1)**: removes the straight 600 px line and
   anchors every prop to the sand; the cheapest remaining step towards "photo".
2. **Rework the panda cory sprite and shrimp (W2, W14)**: they are the largest fish near the floor and the most
   stiff; warm body tone, feathered marks, shadows.
3. **Rebalance the fish layout (W4, W5, W3)**: school wandering over the whole width, hard separation while feeding,
   cories avoiding the diver; fixes the empty right side and the stacked pile.
4. **Curved, antialiased tall blades and finer background foliage (W11, W12, W10)**: the vertical rods in the centre
   of the frame are the most "game-like" element left in the plants.
5. **Tame the dirty state and add atmosphere to the day cycle (W6, W7, W8, W9)**: cap and patch the algae veil, show
   cleaning feedback, add the warm sunset tint and remove the black waterline seam at dusk and night.
