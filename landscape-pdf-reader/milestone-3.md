# Milestone 3: study tools

Measured on 2026-12-23 with `Methods.pdf` from `bench/make_fixture.py`.
Windows ran on private displays with real pointer and key input.

## Exit test

Reopen a read-only PDF, verify aligned notes in two views, and confirm selection causes no network traffic.

| Check | Result |
|---|---|
| Reopen a PDF without write permission | Passed. The marks came back in place |
| Two viewers, 100% upright and zoomed out with 90 degrees of rotation | Passed. Both marks stay on their lines |
| Mark in one viewer | Passed. The other viewer shows it |
| SHA-256 of the PDF before and after | Unchanged |
| Select and copy on 4 pages in 2 subtabs, traced with `bench/network_check.py` | Passed. No internet socket and no DNS lookup |

## Selection time

From mouse release to the panel frame with the new text. 30 samples for each run.

| Display | Median | p95 | Target: p95 at most 100 ms |
|---|---|---|---|
| Private KWin, Wayland | 25.5 ms | 27.0 ms | Met |
| Private Xwayland, X11 | 134.6 ms | 146.5 ms | Missed |

The private X11 display needs about 46 ms for each frame, also in milestone 2.
X11 on a real display is not measured.

## Translation

The user chose DeepL. The text is sent only by the button "Send to DeepL".
The panel shows the text, its length and what DeepL may do with it first.

| Check | Result |
|---|---|
| Request, errors, cancel and redirects against a local stub | Passed |
| Key saved, read and removed in a private GNOME Keyring | Passed |
| Real DeepL address with a wrong key and the word "Hello" | Refused, as expected |
| Real translation | Not tested. It needs a key |

## Review

An independent reviewer checked the code and repeated the exit test.
It found no privacy leak. It found nine defects, all fixed.

| Defect | Now |
|---|---|
| A note was stored only when its field was left | Stored 1.5 seconds after typing. A forced end kept the text |
| A reader with old notes overwrote newer text | Both texts are kept |
| Notes could vanish when a known file replaced another | They are offered for review. Attaching copies them |
| Notes could belong to a file that replaced the shown one | The load is refused, and the reader asks to open it again |
| A mark made during a failed decision left the screen | Editing waits for the decision |
| The pane kept the annotation of another viewer | Each viewer shows its own selection |
| A file with the same size and time kept old notes | The change time is compared too |
| Ctrl+Q did not quit while a note was typed | It quits and stores the note |
| A locked password store was not asked again | Translate asks again |

Each fix has a test. The forced end and Ctrl+Q were also checked with the real program.

## Known limits

- Point notes are added with the pointer only.
- If the last save fails while the reader closes, the user may not see the error.
- "Quit Anyway" waits for the store.
- Two readers with the same file open do not see each other's new notes until it is opened again.
- If both change the same note, its text holds both versions.
- A note deleted in one reader returns if the other one edits it.
- Underline and strike out assume horizontal lines of text.
- KWallet and a locked password store are not tested.
