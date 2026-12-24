# Visual QA, round 4 (2026-12-22)

Closes the items left open in round 3. Checked on new screenshots, crops of the same regions, and the full test suite.

| id | Owner | Status | Note |
|---|---|---|---|
| W1 | hardscape | fixed | Sand is banked against the wreck, stones and diver, with a soft contact shadow. It moves with each item. |
| W5 | behavior | improved | Fish take turns at the flakes (`behavior/rush.py`). Overlapping pairs per frame fell from 5.0 to 1.6. |
| W10 | plants | fixed | Salvinia has separate oval leaves, an uneven outline and thin curved roots. |
| W11 | plants | fixed | The steps came from 30 px slices moved by whole pixels. Thin blades now use 10 px slices and half-pixel sway. |
| W12 | plants, render | fixed | Fern fronds replace the round blobs. The caustics on the steep rock flank are about half as strong. |
| W13 | render | fixed | Clear glass pipes behind the plants, with suction cups and a slotted strainer. |

Frame time in the `check.sh` scenario: mean 11.4 to 11.7 ms. Scenery draws in 3.44 to 3.47 ms of its 3.5 ms budget.

Still open: the round moss clumps low on the rock flank, near (550-600, 520-560), hardscape.
W7 still needs a real window. The feeding motion was judged from stills and numbers only.
