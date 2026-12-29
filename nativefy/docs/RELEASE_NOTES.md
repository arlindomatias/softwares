# Nativefy 0.1.0

An offline English proofreader for TXT and Markdown files.

## What it does

- Checks American and British English while you type.
- Underlines each finding and offers corrections. You accept one at a time.
- Undo restores the exact text. Each changed save keeps a backup.
- Quick Review checks text from other programs. Ctrl+Alt+A opens it, once turned on.
- Works without a network, an account or a key.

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
| Memory with 1,000 words | 141 MB |

The test sentences are synthetic and few. Most alerts on published text are false alarms. The first three rows are for American English.

It often misses these errors:

- Real words in the wrong place, such as `their` for `there`.
- Fragments, double negatives and redundancy.
- Some verb forms and agreement.

It often flags scientific terms, such as `plasmid`. Add them to your dictionary.

## Known gaps

- No screen-reader support. Iced 0.14 has none.
- UTF-8 TXT and Markdown only, up to 1 MiB. No Word, LibreOffice or LaTeX files.
- No autosave. Unsaved text is lost if the program or session ends.
- On an rclone folder, old backups are not removed.
- Not available: AI, PDF reports, specialist dictionaries, Fix all, a tray icon and Windows.

## Tested builds

- Ubuntu 26.04.1 x86_64 only. Older releases cannot install the package.
- Daily use on KDE Plasma with Wayland.
- GNOME and Plasma in isolated sessions, at display scales from 100% to 200%.
- The review cycle on X11, through XWayland. No native X11 session was tried.
- Install, upgrade and removal on a minimal Ubuntu 26.04.1.

## Licenses

Nativefy is MIT. The program also contains parts under other licenses. See `/usr/share/doc/nativefy/copyright`. The English word list is inferred to derive from SCOWL. The sources of some later words are unknown.
