# Visual QA, round 1 (2026-12-17)

Images reviewed: `day`, `feeding`, `startle`, `dirty`, `cleaning`, `misted`, `sunset`, `night` (1280x720) plus
crops `screenshots/qa-crop-*.png` (wreck, diver, prop-edge, waterline, twigs, sand, dirty-sand, fish, cory).
Reference: photos of planted freshwater paludariums. Verdict: the composition is already convincing as a
stylised high-quality illustration, but not yet as a photograph. The biggest gaps are flat/pixel-stepped
creature sprites, the missing light on the sand, and a static, "pasted" look of plants and props.

## 1. Scores (1-10, realism)

| Area | Score | One-line reason |
|---|---|---|
| Water and light (render) | 6 | Good teal gradient, waterline with meniscus, god-rays and bubbles; caustics invisible, no surface ripple distortion of the scene, near-uniform tint. |
| Hardscape | 6.5 | Wreck is the best asset (rigging, moss, planks); rock wall and roots good; driftwood twigs read as antlers; sand too uniform. |
| Plants | 6 | Many species and good density, but leaves are crisp pixel sprites with hard outlines, motion not reactive, no floating plants. |
| Fish and shrimp (creatures) | 5 | Colours and species are right, shapes are stiff, cories are washed-out and clump into one overlapping blob, rasbora fins are hard-edged. |
| Particles (food, waste, algae) | 6 | Waste on sand is readable and day-4 glass haze is subtle; food and bubbles look fine; algae film is too even. |
| UI | 8 | Discreet pill clock and one toolbar; full-screen button fits. Toolbar top-right sits over the bright jungle backdrop and competes with the right vertical tube. |
| Overall composition | 7 | Clear depth bands (backdrop, wall, wreck, midground plants, foreground), warm accents (bromeliads, rasboras) against teal. Right third is emptier than the left. |

## 2. Backlog items confirmed or dismissed

- **Driftwood twigs look like spikes: CONFIRMED (mild).** In `qa-crop-twigs.png` the two upward forks at about
  (1010-1130, 200-330) end in blunt tapered tips with identical diameter and no bark texture variation; they
  look like antlers. Real mopani/spider wood ends in thin forked twigs and broken stubs.
- **Plants do not react to fish: CONFIRMED.** Across `day`, `startle` and `feeding` the plants are identical
  frame to frame; fish pass through the foreground leaves (x 600-700, y 500-600) with no leaf nudge.
- **Salvinia (floating plant) missing: CONFIRMED.** Under the waterline there are only roots hanging at about
  x 850-1110, y 185-230 and a thin green line at y 178-185 (x 840-1180). There are no floating leaves seen
  from the front; the roots hang from nothing.
- **Caustics hard to see on the sand: CONFIRMED.** `qa-crop-sand.png` shows mottled grey-green sand with
  pebbles and no bright net at all; light shafts exist (wide soft bands) but nothing lands on the floor.
- **`dirty.png` night or day: DAY.** Clock reads "Day 4 12:05", fully lit. Waste is visible on the sand at
  about (700-900, 690-705) and left of the wreck, and the glass haze is a mild green veil. Same for `cleaning.png`.
- **PROPS layer 50 px right of WRECK_BOX (x 560-610):** something IS visible, at about (545-610, 430-600), right
  of the hull: a soft, blurry dark-green cloud (out-of-focus foliage, probably the background plants /
  wreck moss shadow) that reads as an out-of-focus bush behind the bow rail. It is not a bug-looking
  artifact, but it is a smudge with no sharp content and it hides the hull edge. See `qa-crop-prop-edge.png`.

## 3. Issues

| id | image | region (x,y,w,h) | owner | what is wrong | what would make it realistic |
|---|---|---|---|---|---|
| V1 | day, feeding, dirty | 440-680, 600-660 | behavior | The 3 panda corydoras overlap in one spot (heads stacked, one cory drawn through another) and sit on the wreck base; looks like a smear. | Min separation 28 px between bottom dwellers while foraging; spread them along x 100-1200; one resting on sand at a time with head down 15 deg. |
| V2 | day (crop cory) | 430-670, 590-660 | creatures | Cory body is pale grey-white with almost no shading; shape is a flat wedge, eye has a dark ring that looks like a goggle. | Base colour (205,190,165) top fading to (235,225,205) belly, darker back stripe, 1 px lighter lateral line, barbels, make mask smaller (eye ring 60 % size), add soft shadow on sand (ellipse alpha 60). |
| V3 | day (crop fish) | 60-330, 190-310 | creatures | Rasbora sprites: hard-edged flat tail and fins with a single orange tone, black wedge has a hard straight edge, pixel steps visible at 1x on rotation. | Render sprites at 2x and downscale, fins semi-transparent (alpha 140) with 2 tones (200,110,60)/(235,160,100), curve the wedge's lower edge, add 1 px specular on the back, per-frame tail wag of +-8 deg. |
| V4 | day | 60-300, 190-310 | behavior | 6 rasboras form a rigid stair of evenly spaced fish all facing the same way at identical size; no depth variation, a school should be tighter and mix directions. | Cluster to 40-80 px nearest-neighbour distance, +-15 deg heading jitter, scale 0.85-1.0 by depth, dim and blur the far ones (alpha 200, tint towards (60,95,95)). |
| V5 | day, dirty | 540-610, 430-600 | hardscape | Blurry dark-green cloud right of the wreck bow (the PROPS layer overhang) hides the hull edge and looks like a smudge. | Clip PROPS to WRECK_BOX or draw sharp plants only; if intentionally out-of-focus, make it a distinct blurred plant with leaf shapes visible, alpha 120. |
| V6 | day | 0-1280, 650-715 | render | No caustics on the sand: sand is a flat mottled texture with a vertical lightness falloff only. | Multiply-blend a caustic net: thin (1-2 px) bright lines (235,255,245) alpha 70-110 forming 15-30 px cells, animated by two scrolling Voronoi/noise layers at 0.15 px/frame, modulated by the waterline wave; reduce intensity with depth (max at sand, 60 % on wall) and fade with `light` at dusk. |
| V7 | day | 0-1280, 178-182 | render | Waterline is a clean thin cyan stroke; backdrop above is crisp and unchanged, no refraction offset between above and below, no surface ripple. | Shift the image below the line by 2-3 px with a slow sinusoid (period 90 px, amplitude 1.5 px); add a 3-4 px white-green meniscus highlight under the glass and a subtle brightness band (alpha 40) 6 px thick. |
| V8 | day | 840-1180, 170-235 | plants | Salvinia/floating plant missing; only dangling roots (850-1110) hang from the waterline with no leaves. Looks like roots of nothing. | Add 25-40 Salvinia/frogbit leaf pairs, 10-16 px, colour (95,150,60)/(130,185,80) with a 1 px darker outline, bobbing +-1 px, clustered in 3 mats between x 840 and 1200; roots (alpha 160, 12-30 px long) attached below each leaf; leave gaps for the light. |
| V9 | day, startle | 1010-1130, 200-330 | hardscape | Driftwood fork tips are blunt tapering tubes of constant brown; look like antlers/spikes. | End twigs with 2-3 thinner subforks (width 3 px to 1 px), broken/splintered stubs (flat cut ends lighter (150,110,70)), bark bumps and darker cracks along the long axis, moss/algae tufts at the nodes. |
| V10 | all | whole tank | plants | Plants never move in response to fish, taps or startle. | On fish passing within 24 px add a short sway impulse (2-4 deg, 0.6 s damped); on tap add a global wave; on feeding frenzy shake nearby stems. |
| V11 | day | 580-880, 200-620 | plants | Tall vallisneria/stem blades are uniform green with hard edges and no gradient; they look flat. | Gradient base (60,120,50) to tip (150,205,95), 1 px lighter midrib, alpha 235 so background shows through, slow independent sway per blade (phase offset, 3-5 px amplitude at tip). |
| V12 | day | 1130-1270, 330-640 | plants | The red/pink stem plants (rotala-like) on the right form an overly regular, symmetric tower: leaf pairs spaced identically with the same orange-pink tone. | Randomise leaf spacing +-20 %, taper top leaves (size 60 %), vary tone (210,90,100) to (230,150,90), make 2 stems lean 5-10 deg. |
| V13 | day, dirty | 0-1280, 650-715 | hardscape | Sand is evenly mottled with the same pebbles repeated; no ripples, no slope, no shaded bands under plants/wreck. | Add 2-3 gentle dunes (+-3 px height) with lighter ridge lines, darker ambient-occlusion bands 8-12 px under wreck, rock and diver base (alpha 90), a few leaf-litter specks. |
| V14 | day (crop diver) | 700-820, 540-660 | hardscape | Diver is a stiff pixel sprite lit with the same gamma as the scene but with a hard outline; air hose ends in mid-air and the tube floats beside the leg. Fine as a quirky prop, but looks pasted. | Soften the outline (alpha 180), add a 10 px dark contact shadow on the sand, tint 10 % towards water colour (60,110,110), make the hose arc down to a visible cylinder (the air stone) and fade the lower body with the tank haze. |
| V15 | day | 740-800, 235-540 | render | Diver bubble column is a straight vertical stream of equal-sized rings with identical spacing. | Wobble x by +-2 px sinusoid, radius 1.5 to 4 px growing with height, spacing jitter 30 %, occasional burst of 3-5 bubbles, thin highlight arc. |
| V16 | dirty, cleaning | 0-1280, 175-300 | ecosystem | Algae film on the glass is a barely visible green veil; at day 4 it reads as a low-contrast haze, not as algae. | Draw speckles/patches: 1-3 px dots alpha 90 clustered near the light-facing side and corners, colour (110,150,60); patches (10-30 px) with soft edges; the veil alpha rising with `algae` from 0 to 90. |
| V17 | dirty | 700-900, 685-710 | ecosystem | Waste (brown specks) is only 1-2 px and low contrast; hard to see but this is a gameplay signal. | 2-3 px brown (90,60,40) with a darker 1 px shadow, alpha 220; clump into 3-6 px piles under fish clusters. |
| V18 | night | 0-1280, 0-720 | render | Night is very dark and flat blue; the plants/wreck vanish (only silhouettes), nothing lit. | Add a faint moon/room glow: raise ambient min to 0.25 for plants/wreck, rim-light branches with (70,110,160) alpha 60, blue-shift but keep contrast; keep the diver air stone/bubbles faintly lit. |
| V19 | night | 600-900, 320-480 | creatures | Rasboras at night keep daytime colours (orange fins glowing) while the scene is nearly black; they look self-lit. | Multiply sprite colours by the same ambient factor (about 0.35) plus a 15 % blue tint; fade pigment contrast. |
| V20 | misted | 480-1280, 10-120 | render | Mist is a localised soft white haze over the top-right backdrop; it ends abruptly at y about 120 and makes the bromeliad look low-opacity rather than wet. | Drop-shaped spray particles (1-2 px, alpha 140) falling from y 20 to 175, haze alpha 60 with a vertical gradient to 0 at y 175, and temporary specular dots on leaves (+30 brightness, 20 px). |
| V21 | day | 940-1270, 10-60 | ui | Toolbar pill sits on the busiest backdrop; its icons (white thin lines) read OK but the pill is semi-transparent and the right-hand vertical tube touches it. | Increase pill background alpha to 170 (20,30,30), 1 px lighter border, move the tube (siphon/filter) start to y >= 75 or shorten it, keep 12 px gap. |
| V22 | day | 0-640, 180-640 | hardscape | The underwater rock wall is the same texture as the wall above the waterline (tank continues behind), but its depth tint (blue-green, darker) is the same at all heights; no vertical light falloff. | Multiply a vertical gradient from (1.0) at the waterline to (0.65) at the sand, with blue-green shift (-10 R, +5 B); add 3-4 darker crevices. |
| V23 | day | 470-560, 280-330 | creatures | Gourami pair overlaps the plant and the wall seam; fish are drawn flat over foliage (no occlusion by leaves in front). | Draw 2-3 foreground leaf sprites after the fish layer along x 480-620, y 250-560 so fish pass behind some leaves. |
| V24 | feeding | 710-840, 190-250 | behavior | During feeding the rasboras and gouramis cluster at the surface in an overlapping pile (6+ sprites stacked); no stagger. | Spread targets within +-40 px with min separation 14 px, upward tilt 20-30 deg when taking food, brief mouth-open frame. |
| V25 | day | 20-200, 620-660 | behavior | Cherry shrimp are tiny red smears at the left of the wreck base and on the sand; legs and antennae not visible at 1x. | 1.3x larger, lighter (235,70,70) body with a translucent segment tail, 3-4 px legs with a walk cycle, antennae twitch. |

## 4. Top 5 changes with the biggest realism gain

1. **Caustics on sand and wreck (V6)**: a thin bright net animated across the floor and lower wall is the single
   missing cue that says "light through water"; also add contact shadows under props (V13, V14).
2. **Refine creature sprites (V2, V3, V25)**: render at 2x and downscale, semi-transparent fins, shaded bodies,
   tail wag; fix the washed cory and tiny shrimp. Fish are the focal point of the viewer's eye.
3. **Fix fish layout (V1, V4, V23, V24)**: separation for corys, a looser mixed-direction school with depth
   scaling, and some foreground leaves that occlude fish.
4. **Plants that move and mix (V8, V10, V11)**: reactive sway to fish/taps, blade gradients and independent
   phases, and the missing Salvinia mats so the dangling roots have a source.
5. **Surface and atmosphere (V7, V16, V18, V20)**: refraction shift and meniscus at the waterline, speckled
   glass algae, a readable night with faint rim light, and a drop-based mist.
