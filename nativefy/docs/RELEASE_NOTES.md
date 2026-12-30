# Nativefy 0.3.0

An offline English proofreader for TXT, Markdown and Word files.

## What it does

- Checks American and British English while you type.
- Underlines each finding and offers corrections. You accept one at a time.
- Undo restores the exact text. Each changed save keeps a backup.
- Quick Review checks text from other programs. Ctrl+Alt+A opens it, once turned on.
- Works without a network, an account or a key.

## New since 0.2.0

- Open corrects the words of a `.docx` file in place. Formatting, images, citations, comments and tracked changes stay.
- Import, Ctrl+U, shows the text of a Word, OpenDocument, LaTeX, Markdown or TXT file as a copy. The original is never changed.
- A logout with unsaved text now warns on GNOME and Plasma.
- The settings have a Packs page for signed language packs. No pack is published yet.
- Nativefy can now use the internet, only when you press the button on that page. Strict Offline Mode blocks it and is on by default.

## Word files

- Words inside a paragraph can change. Paragraphs cannot be added, joined or removed.
- Citations, other fields, formulas, text boxes and tracked changes are shown but cannot be edited.
- Images, comments, headers and footers are not shown. They stay in the file.
- Corrections are not recorded as tracked changes.
- Signed files, files with restricted editing and files over 64 MB open as a copy of their text.
- Old `.doc` files and files with a password are refused.

## Before you upgrade

- Save your work and quit 0.2.0 with Ctrl+Q. Closing the window can leave it in the tray.
- Your settings and dictionary stay.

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
- Text up to 1 MiB, and UTF-8 only for text files. OpenDocument and LaTeX files can only be imported.
- No autosave. Unsaved text is lost if the program or session ends, also from the tray. After a logout warning without an answer, GNOME goes on after 60 seconds. Plasma does so after about two minutes.
- On an rclone folder, old backups are not removed.
- Kate and KWrite need accessibility turned on for Replace original. Undo there takes two steps.
- Other editors have only copy and paste. LibreOffice, VS Code and browsers were not tested.
- GNOME shows the tray icon only with an extension. Ubuntu ships one.
- After refusing Ctrl+Alt+A once, Plasma does not ask again. Set the key in its shortcut settings.
- A program that never answers can block the window while its selection is read.
- Not available: AI, PDF reports, specialist dictionaries and Windows.

## Tested builds

- Ubuntu 26.04.1 x86_64 only. Older releases cannot install the package.
- The new functions ran in isolated GNOME and Plasma sessions.
- The maintainer corrected a Word file and checked it in Microsoft Word, with a bibliography refresh. Edited files were also opened in LibreOffice and ONLYOFFICE.
- The logout warning was tried only in isolated sessions.
- Version 0.1.0 also ran in isolated sessions, at display scales from 100% to 200%.
- Version 0.1.0 ran on X11 through XWayland. No native X11 session was tried.
- Install, upgrade and removal on a minimal Ubuntu 26.04.1.

## Licenses

Nativefy is MIT. The program also contains parts under other licenses. See `/usr/share/doc/nativefy/copyright`. The English word list is inferred to derive from SCOWL. The sources of some later words are unknown.
