# Milestone 1: rendering prototype

Tested on 2026-12-23. Ubuntu 26.04.1, KDE Plasma on Wayland, RTX 3060, release build.

## Exit tests

| Test | Result |
|---|---|
| First page time measured alongside Evince | Pass |
| Hide and restore the panel while scrolling | Pass on X11. Pass with a limitation on Wayland |
| PDF unchanged | Pass. All SHA-256 values match `versions.md` |

An independent review confirmed the results. Its medium defects were then fixed.

## First page time

Our reader on the real desktop, 30 trials per case, no failures. Measured before the review fixes.

| PDF | Warm p95 (ms) | Cold p95 (ms) |
|---|---|---|
| Two-column paper | 452 | 501 |
| Long book | 435 | 481 |
| Graphics manual, 9.5 MB | 496 | 530 |
| Large scan | 539 | 597 |

The plan's target is 1000 ms. A cold run evicts the PDF and our binaries. It is not a cold boot.

Both readers off screen, warm cache, 30 trials, no failures. Measured after the fixes.

| PDF | Ours median / p95 (ms) | Evince median / p95 (ms) |
|---|---|---|
| Two-column paper | 568 / 588 | 410 / 439 |
| Long book | 550 / 567 | 558 / 593 |
| Graphics manual | 586 / 646 | 1796 / 1852 |
| Large scan | 670 / 704 | 918 / 976 |

- Evince is faster on the short paper. We are faster on the manual and the scan.
- The long book is a tie.
- This is not a like-for-like ranking. Evince used a smaller window and a lower zoom.
- The off-screen display is composed in software. Our reader itself still used the GPU there.
- Evince drew in software, because it needed `GSK_RENDERER=cairo`.
- The plan's reference laptop and Ubuntu 24.04 were not tested.

## Known limits

- Wayland cannot hide a window through winit. The hidden panel is transparent and click-through.
- It stays in the task switcher. Choosing it there restores it.
- It can also return when another application closes and the compositor focuses it.
- A PDF changed in place while open can render blank pages without an error.
- The worker is a separate process, but it has no sandbox and no render timeout.
- After a worker crash the reader must be restarted. Milestone 6 removed this limit.
- Documents stay open until the application quits.

## Not tested

- GNOME, fractional scaling and several monitors.
- Real touchpad, pinch and mouse input.
- Password-protected files in the interface.
- Memory compared with Evince.
