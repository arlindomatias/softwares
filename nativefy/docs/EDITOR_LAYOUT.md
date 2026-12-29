# Editor layout

[Plan](../PLANNING.md) · [UI](UI_UX.md) · [Tasks](DEVELOPMENT_PLAN.md) · NAT-003 and NAT-011, 2026-12-28, Iced 0.14.0.

The stock `text_editor` can stay. It needs a wrapper widget for underlines. It cannot give screen-reader support.

## Shipped design (NAT-011)

The code is `crates/nativefy-gui/src/editor/annotate.rs`. The NAT-003 prototype was removed. Its tests moved to `src/editor/tests/review.rs`.

- A widget wraps the stock editor, which fills the space left.
- The editor scrolls to the caret by itself.
- A mirror is a second `iced_graphics` editor.
- It receives the same actions, size, font and wrapping.
- So its layout and its hidden scroll offset match.
- Only changed and visible lines are shaped again.
- Underlines and clicks come from the mirror's visible lines.
- The popup is an overlay below or above the finding.
- Partly visible lines spill out of the stock tiny-skia editor.
- The widget clips the text and draws the frame itself.

Alternatives considered:

| Option | Why not |
|---|---|
| Second paragraph of the whole text | 181 ms per edit at 54,000 words |
| Fork Iced for range rectangles | The mirror works without a fork |
| Own editor widget | Rebuilds input, selection and input methods |
| Wrapping renderer to capture the editor | More code and tied to renderer internals |

The mirror costs a second copy of the text and its layout. It depends on both editors behaving alike. A test compares their layout and scroll. Keep it when upgrading Iced.

The sections below record the NAT-003 prototype.

## What the stock editor cannot do

Read from the Iced 0.14.0 sources.

| Need | Stock support |
|---|---|
| Underlines | None. A highlighter sets only color and font. |
| Position to offset | Indirect. `Content::perform(Action::Click)` moves the caret, then `cursor()` reads it. It truncates to whole logical pixels. |
| Offset to position | None. `Content` hides the buffer, the selection rectangles and the scroll offset. |
| Popup | None. A `stack` with `pin` and `opaque` is enough. |
| Finding keys | None. The wrapper handles them. |

## Prototype widget work

`annotated.rs` wrapped the stock editor. It was about 360 lines.

- It shapes a second paragraph with the same text, font, size, wrapping and width.
- It reads glyph positions from that paragraph to draw underlines and test clicks.
- A range inside a grapheme or ligature covers the whole cluster.
- It handles F8, Shift+F8 and Escape, focused or not.

The second paragraph matched the editor's own hit test. The test clicks a grid over all the text at seven widths.

This design has costs:

- The editor must be `Shrink` high inside a scrollable. Its own scroll offset is private.
- Typing does not scroll to the caret. NAT-011 must add this. Keyboard navigation already scrolls to the finding.
- The whole document is shaped twice. Every edit rebuilds the second paragraph.
- The match depends on Iced internals. Keep the grid test when upgrading.
- The popup can cover text. It is clamped horizontally only.
- Ranges with right-to-left text were not tried.

Second paragraph build time, release build, Ryzen 5 3400G, 11 runs:

| Words | Median | Range |
|---|---:|---:|
| 1,000 | 3.6 ms | 3.3 to 39.0 |
| 10,800 | 36.8 ms | 34.7 to 43.5 |
| 54,000 | 181 ms | 176 to 213 |

Memory for large documents was not measured.

The alternative is to patch Iced so `Content` returns range rectangles. That removes the second paragraph and the scroll limits. It means a fork until upstream accepts it.

## Line endings and offsets

- `Content` keeps LF, CRLF, CR and LFCR per line. `text()` returned the source unchanged for every tested input.
- A column is a byte index within a line. A source offset adds the earlier lines and endings.
- LF followed by CRLF reads as LFCR then LF. Bytes and line count stay the same.
- **Editing can mix endings.** In a CRLF text, Enter at the end of `ab` gave `ab\n\r\ncd\r\n`.
- Pasted endings are kept as they are.

NAT-006 and NAT-009 must own ending normalization. The prototype drops all findings after any edit.

## Verification

Headless tests with `iced_test` 0.14.0 cover:

- Click and keyboard reach the same finding at widths 320 to 1280.
- The editor's caret lands inside that range.
- Wrapped ranges, emoji with ZWJ, a flag, combining accents and mixed endings.
- Popup button, popup click blocking, Escape and key cycling.
- Offsets and line endings.
- An input method commit event.

The simulator has no scale factor. Scaling was tested in real compositors instead.

Isolated headless compositors with their own session bus and XDG directories received synthetic input. KWin 6.6.7 used `org_kde_kwin_fake_input`. GNOME Shell 50.1 used Mutter's remote desktop interface. The scripts were temporary and are not in the repository. These are not full desktop sessions.

For each of 8 findings, F8 selected it and a click on its underline returned the same range. Shift+F8 and Escape worked.

| Compositor | Logical size and scale | Result |
|---|---|---|
| KWin | 1280×1000 at 1, 640×700 at 1.25, 560×700 at 1.5, 480×600 at 2 | 32 of 32 clicks |
| GNOME | 1280×900 at 1, 640×700 at 1.25, 560×700 at 1.5, 480×600 at 1.67, 640×600 at 2 | No failures |

GNOME compositor captures showed text, underlines and popup aligned. Dark theme was followed there.

`iced::window::screenshot` sometimes returned the editor without its text. The renderer holds a weak reference to the editor. A new layout before capture likely drops it. Do not use it as visual evidence.

## Renderer comparison

Shipped `nativefy` binary with an empty editor. Built with and without `--features iced/wgpu`.

| Binary size | tiny-skia | with wgpu |
|---|---:|---:|
| Release | 14,556,720 | 22,398,800 |
| Stripped | 10,088,880 | 15,773,736 |

Machine: Ryzen 5 3400G, 16 GB, RTX 3060, NVIDIA 595.112.07, Ubuntu 26.04, kernel 7.0.

PSS and RSS are in decimal MB, read from `/proc/PID/smaps_rollup`. Time to window runs from spawn to the first buffer attach in `WAYLAND_DEBUG` output. Disk caches were warm, except perhaps the first run.

Plasma Wayland session, 3 runs each, alternating. Settled 6 s, then CPU over 5 s. Values are median and range.

| Measure | tiny-skia | wgpu build |
|---|---|---|
| PSS | 11.5 (11.5 to 11.6) | 181 (181 to 225) |
| RSS | 17.4 (17.4 to 17.5) | 199 (199 to 244) |
| Time to window | 0.14 s (0.14 to 0.19) | 1.63 s (1.56 to 3.07) |
| Idle CPU | 0.0% | 0.2% (0.2 to 0.6) |

Isolated KWin, 5 runs each. Settled 10 s, then CPU over 30 s. The NVIDIA driver was not loaded there.

| Measure | tiny-skia | wgpu build |
|---|---|---|
| PSS | 12.6 (12.4 to 12.8) | 133 (114 to 134) |
| Time to window | 0.11 s (0.04 to 0.95) | 1.31 s (0.86 to 2.80) |
| Idle CPU | 0.03% (0.00 to 0.07) | 0.00% |

**Recommendation: keep tiny-skia only.** The wgpu build alone exceeds the 80 MB empty editor budget on this machine. Scrolling and typing speed on large documents were not compared. Integrated graphics were not tested.

## Input methods and accessibility

Input methods, from the sources of `iced_widget`, `iced_winit` and winit 0.30.13:

- A focused editor enables the input method and reports the caret area.
- Preedit text is drawn in an overlay at the caret, not inline.
- A commit is inserted as a paste.
- The editor sends no surrounding text to the input method.
- No real input method was run. Dead keys, IBus and Fcitx are untested.

Accessibility:

- **Iced 0.14 has no screen-reader support.** There is no accessibility tree and no AccessKit in `Cargo.lock`. Orca cannot read the text, findings or popup. T15 fails on this point.
- **Decision, 2026-12-28.** The maintainer keeps Iced for the MVP. Missing screen-reader support is a declared limitation. NAT-013 must state it in the release notes. Every review action must work by keyboard. Recheck on each Iced upgrade.
- Buttons cannot take keyboard focus. Only the text editor and text input can. Every popup action needs its own key.
- Tab does nothing in the editor. Iced moves focus on Tab only if the application asks.
- NAT-011 built category patterns, labels and keys.

## Theme changes and the two screen buffers

- On Wayland, Iced's CPU renderer alternates two buffers.
- `iced_tiny_skia` 0.14.1 fully repaints only the first after a theme change.
- The other kept the old background, so the window flickered.
- The maintainer saw it on Plasma Wayland on 2026-12-29.
- The page now paints its own background, which repaints both buffers.
- Both buffers were read in isolated KWin, before and after the fix.
- The maintainer confirmed the fix in the real Plasma session that day.

## Leftover pixels

- Iced repaints a text by its measured size. The soft edge of the last letter can lie outside.
- `iced_tiny_skia` 0.14.1 then leaves one column of gray pixels behind.
- The page border now changes with the notice, status, counts and selection. It has no width.
- A changed border repaints the whole window.
- Typing 300 letters cost the same processor time before and after.

## Open checks

- T15 with a screen reader.
- Full GNOME and Plasma sessions.
- X11.
- Large document memory, scrolling and typing latency on the reference hardware.
