# Assets

The only image file allowed in the project (see `AGENTS.md`):

- `backdrop.png` (1280×720, optional): generated photo-like back wall of the paludarium, used by
  `scenery/hardscape.py` as the `BACKDROP` layer. If it is missing, hardscape draws a procedural
  backdrop. **Not generated yet** (2026-12-13): the default image model needs OpenCode balance;
  free image models (Seedream 5.5, Grok Imagine 2.0) need the user's go-ahead.

Prompt to (re)generate it (style reference: the user's photo of a lush paludarium):

> Photorealistic straight-on view of ONLY the back wall of a planted freshwater paludarium, 16:9
> landscape, 1280x720, as photographed through clean glass with a macro aquarium photography look.
> No water line, no fish, no glass frame, no tank edges, no room, no text. Composition by height:
> the TOP QUARTER (upper 25%) is the emersed, humid, above-water part of the back wall: lush and
> detailed, dense maidenhair and boston ferns, a few pink-red and green bromeliads, fine spider-wood
> roots and branches, cushion moss, small pothos and marcgravia leaves, dark lava rock; dim humid
> light from a lamp above, slight mist. The LOWER THREE QUARTERS is the submerged part of the same
> back wall, receding and out of focus: dark lava rock and cork covered with java moss and
> fissidens, a few slender aquatic stem plants and fine roots, much darker, lower contrast, soft,
> desaturated blue-green tint as seen through deep water, getting darker toward the bottom; no sand
> at the bottom edge, just dark wall fading to near-black green. The LEFT THIRD of the whole image
> is darker and plainer (dark rock with sparse moss), because a foreground rock slope will be drawn
> over it later. Keep the center and right of the lower part calm and uncluttered so small fish
> stand out in front of it. Natural low-saturation colors, soft lighting, shallow depth of field.
