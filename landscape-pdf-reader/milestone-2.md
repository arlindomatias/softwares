# Milestone 2: reading workspace

Measured on 2026-12-23 with `Methods.pdf` from `bench/make_fixture.py` and the corpus in `versions.md`.
All windows ran on private displays, drawn in software. No run used the real desktop.

## Exit test

Open Figure 4 beside page 12. Verify independent zoom, position and history.

| Check | Two screens | One screen |
|---|---|---|
| Open Figure 4 from its link in a new subtab | Passed | Passed |
| Move it to a new viewer and zoom | Page 12 is pixel-identical | Not applicable |
| Switch subtabs and return | Not applicable | Page 12 is pixel-identical |
| Open and close reference 17 | Page 12 and the figure are unchanged | Not run |
| Back and Forward in one viewer | The other viewer is unchanged | Not run |

These runs used simulated clicks and keys on X11.
On Wayland, `live_check` passed with the real worker. It moves, hides and closes windows without input.

## Timings

Release build. Lower is better.

| Measure | X11 | Wayland | Target |
|---|---|---|---|
| Subtab switch, median | 43.7 ms | 19.2 ms | None |
| Subtab switch, p95 | 49.6 ms | 24.2 ms | 100 ms, met |
| Frames within 16.7 ms | 0% | 53.6% | 95%, missed |
| Frames above 25 ms | 330 of 330 | 0 of 330 | None |

- The frame target is not met here, and it is still untested on a real display.
- A perfect 60 Hz display averages 16.67 ms. Small jitter alone can miss the 16.7 ms limit.
- The count above 25 ms shows lost frames. On Wayland there were none.

First page on X11, warm cache, 10 trials, no failures:

| PDF | Median | p95 |
|---|---|---|
| Two-column paper | 616 ms | 627 ms |
| Long book | 633 ms | 721 ms |
| Graphics manual | 614 ms | 628 ms |
| Large scan | 706 ms | 728 ms |

The target is a p95 of 1000 ms. The milestone 1 build took 592 to 618 ms on the paper in the same setup.

## Review

An independent review found 11 defects. All have a fix.
Seven have a test that fails on the old code: shortcuts from another viewer, keys to a closed panel, key releases, zoom limits, link menus, label size, and long link jobs.
State tests cover the document tab and empty page entries. Links beside a damaged page were checked on screen.
Raising a covered viewer on X11 has no window test, because the test display refuses focus requests.

## Known limits

- Wayland offers no way to raise a window or move the focus. Keys pass between the windows inside the application.
- Only one search runs at a time. A new one stops the search in another document.
- Night mode also inverts photos. "Night, original pages" keeps the page colors.
- A link over several lines has one rectangle.
- Accents drawn as separate marks are not found by search.
- A PDF that claims a million pages can take seconds to open. Other documents wait.
- Open takes a typed path. There is no file chooser.
- The first character missing from the built-in fonts causes one search of the system fonts. It took about 0.2 s.
- The milestone 1 limits still hold, except that closing a document now frees it.

## Not tested

- Scrolling on a real display, touchpad or mouse.
- Input on Wayland.
- Real monitors with different scaling, and GNOME.
- A screen reader. Tests only check control names and Tab order.
- Encrypted PDFs in the interface.
- Three or more viewers, and memory in a long session.
