# Nativefy 0.2.0

An offline English proofreader for TXT and Markdown files.

## What it does

- Checks American and British English while you type.
- Underlines each finding and offers corrections. You accept one at a time.
- Undo restores the exact text. Each changed save keeps a backup.
- Quick Review checks text from other programs. Ctrl+Alt+A opens it, once turned on.
- Works without a network, an account or a key.

## New since 0.1.0

- Fix all, for four proven rules and your own substitutions. It shows a preview first.
- Rigor levels, rule switches, ignoring in a whole document and optional autocorrect.
- Find and replace, zoom, fonts, focus mode, full screen and your own keys.
- Closing the window keeps Nativefy in the tray. Ctrl+Q quits. Settings can change this.
- Ctrl+Alt+A opens a menu for the text selected in another program.
- Replace original, Ctrl+Shift+E, writes the corrected text back. It works in GNOME Text Editor, Kate and KWrite.
- Password fields and known password managers are never read. You can exclude more programs.
- Power saving. The checker leaves memory after five idle minutes.
- A fix for `zbus`. Another program of your session could use up the memory of Nativefy (RUSTSEC-2026-0740).

## Before you upgrade

- Save your work and close 0.1.0. It keeps running until you do.
- Your settings and dictionary stay.
- 0.1.0 refuses settings that use the new choices. Going back then needs a new settings file.

## Offline demo

1. Open `/usr/share/doc/nativefy/examples/demo.md`.
2. Press F8 to go to the first finding.
3. Press Ctrl+1 to accept the first correction.
4. Repeat, then save a copy with Ctrl+Shift+S.

The demo keeps one missed error: `The patient have`. The word in code stays unchanged.

## Measured results

| Measure | Result |
|---|---|
| Test sentences, errors found | 64 of 99 |
| Test sentences, right alerts | 64 of 67 |
| Real typos found | 98.8% |
| Alerts per 1,000 words of published abstracts | 12.2 |
| Alerts per 1,000 words of published news | 8.5 |
| Memory with 1,000 words, window open | 145 MB |
| Memory in the tray | 15 to 21 MB |

The test sentences are synthetic and few. Most alerts on published text are false alarms. The first three rows are for American English.

It often misses these errors:

- Real words in the wrong place, such as `their` for `there`.
- Fragments, double negatives and redundancy.
- Some verb forms and agreement.

It often flags scientific terms, such as `plasmid`. Add them to your dictionary.

## Known gaps

- No screen-reader support. Iced 0.14 has none.
- UTF-8 TXT and Markdown only, up to 1 MiB. No Word, LibreOffice or LaTeX files.
- No autosave. Unsaved text is lost if the program or session ends, also from the tray. A logout does not ask.
- On an rclone folder, old backups are not removed.
- Kate and KWrite need accessibility turned on for Replace original. Undo there takes two steps.
- Other editors have only copy and paste. LibreOffice, VS Code and browsers were not tested.
- GNOME shows the tray icon only with an extension. Ubuntu ships one.
- After refusing Ctrl+Alt+A once, Plasma does not ask again. Set the key in its shortcut settings.
- A program that never answers can block the window while its selection is read.
- Not available: AI, PDF reports, specialist dictionaries and Windows.

## Tested builds

- Ubuntu 26.04.1 x86_64 only. Older releases cannot install the package.
- The new functions ran only in isolated GNOME and Plasma sessions. Version 0.1.0 was used in a real Plasma session.
- Version 0.1.0 also ran in isolated sessions, at display scales from 100% to 200%.
- Version 0.1.0 ran on X11 through XWayland. No native X11 session was tried.
- Install, upgrade and removal on a minimal Ubuntu 26.04.1.

## Licenses

Nativefy is MIT. The program also contains parts under other licenses. See `/usr/share/doc/nativefy/copyright`. The English word list is inferred to derive from SCOWL. The sources of some later words are unknown.
