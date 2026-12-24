# Milestone 6: release validation

Done on 2026-12-24. All tasks in `agent-tasks.md` are done.

## Session and recovery

Checked on 2026-12-24 with the release build on a private X11 display.

| Check | Result |
|---|---|
| Kill the PDF worker while reading page 8 | Passed. A new one started and the page stayed |
| Kill the reader, then start it again | Passed. Both documents, positions and window sizes came back |
| Start a second reader beside the first | Passed. It started empty and left the session alone |
| Quit with the keyboard | Passed. The session stayed the same |
| SHA-256 of both PDFs before and after | Unchanged |
| A document that always stops the worker | Passed with the fake worker in a window test |

## How it works

- The session is in `$XDG_DATA_HOME/landscape-pdf-reader/session.json`. On Windows it is in `%LOCALAPPDATA%`.
- It is written every 2 seconds if it changed, and at the end.
- It holds paths, names of subtabs, positions, views and window sizes. It holds no text of a document.
- On Linux only the user can read it.
- A document that stops the worker twice in 60 seconds is not loaded again. The others go on.
- Opening that document again is a new attempt.
- If the worker stops twice without a known document, the reader must be restarted.

## Files from the file manager

Checked on 2026-12-24 with the release build on private displays with KWin.

| Check | Result |
|---|---|
| Open a second PDF while the reader runs | Passed. It opened as a tab and the new process ended |
| Open the same PDF again | Passed. No second tab |
| Open a file that does not exist | Passed. The running reader shows the error |
| Open two PDFs at once with no reader running | Passed. One reader has both |
| Start after a crash that left the socket behind | Passed |
| Windows come forward on X11 | Passed. The viewer has the keyboard |
| Windows come forward on Wayland, from a GTK window | Passed. The panel and the viewer came forward |
| Open a file while the first reader closes | Passed in a unit test |

- The first reader listens on `session.sock` beside `session.json`. Windows uses a named pipe.
- A new reader sends the full path and an activation token, then ends.
- If there is no answer in 5 seconds, it opens the file by itself.
- The installed menu entry offers the reader for PDFs. The default program stays the same.

## PDFs with a password

Checked on 2026-12-24 with the release build on a private X11 display.

| Check | Result |
|---|---|
| Wrong password, then the right one | Passed. The panel says that the first one is wrong |
| Files encrypted with RC4 40, RC4 128, AES 128 and AES 256 | Passed. AES 256 in a worker test |
| A password with an accent | Passed in a worker test |
| Kill the PDF worker with the file open | Passed. The page came back without a question |
| Start the reader again | Passed. It asked for the password and showed the same page |
| Search all files of the reader for the password and for page text | Passed. Nothing found |
| SHA-256 of the PDF before and after | Unchanged |

- The password stays in memory until the document closes. It goes to the PDF worker through its input.
- Marks in such a file are stored without the marked text. Your own notes are stored.
- Names of its subtabs are not stored, because they can come from the text.
- A file that opens without a question is treated like any other, even if it is encrypted.

## Ubuntu package

Checked on 2026-12-24 in the Ubuntu 24.04.5 base image, without root and without a desktop.

| Check | Result |
|---|---|
| Build in 24.04 with `scripts/build-deb.sh` | Passed. The package has 14 MB |
| Install in a second, clean image without development tools | Passed. Only required packages were installed |
| Open two PDFs with the installed program on X11 | Passed. Both are tabs in one reader, and the page is drawn |
| Open a PDF with the installed program on Wayland | Passed. The program ran and opened it |
| `application/pdf` in the list of programs | Passed |
| Remove the package | Passed. Notes and session stay |
| SHA-256 of both PDFs before and after | Unchanged |

- The program is in `/usr/lib/landscape-pdf-reader`. The command is `landscape-pdf-reader`.
- The licenses of PDFium and of 384 Rust crates are in `/usr/share/doc`.
- `chown` was disabled in the clean image, because it fails without root.
- `lintian` reports that PDFium holds other libraries and is not stripped. It ships as its project built it.
- Not checked on a full Ubuntu desktop or with a real graphics card.

## Release checks

Run on 2026-12-24 with the release build on Ubuntu 26.04.1 and an RTX 3060. All windows were on private displays.

### Time

First page on X11, 30 trials for each case, no failures. The target is a p95 of 1000 ms, and it is met.

| PDF | Warm median / p95 (ms) | Cold median / p95 (ms) |
|---|---|---|
| Two-column paper | 607 / 643 | 645 / 668 |
| Long book | 611 / 634 | 648 / 661 |
| Graphics manual | 620 / 635 | 645 / 670 |
| Large scan | 670 / 713 | 718 / 773 |

| Measure | X11 | Wayland | Target |
|---|---|---|---|
| Subtab switch, p95 | 52.8 ms | 22.6 ms | 100 ms, met |
| Selection, p95 | 151.4 ms | 26.7 ms | 100 ms, missed on X11 |
| Frames within 16.7 ms | 0% | 54.5% | 95%, missed |
| Frames above 25 ms | 330 of 330 | 0 of 330 | None |

These values are like those of milestones 2 and 3. The private X11 display is slow itself. `milestone-2.md` has the frames of a real display.

### Memory

Shared memory is divided between its users. One run each.

| State | Reader and PDF worker |
|---|---|
| Graphics manual, 30 screens scrolled | 185 MB |
| Two more viewers with the long book and the scan | 281 MB |
| Those two documents closed, windows still open | 258 MB |
| Evince with the graphics manual, 30 screens scrolled | 235 MB |

### Failures and privacy

| Check | Result |
|---|---|
| Cut, empty and wrong files, a locked PDF and a scan | Passed. The first tab came back in 0.23 s |
| Read, select and copy, traced with `bench/network_check.py` | Passed. No network use |
| Wrong API key against a local stub | Passed. The panel says that the key was refused |
| Service that never answers | Passed. A mark made meanwhile was stored, and the page stayed. The 180 s limit was not waited for |
| No password store | Passed. The key stays in memory. No file of the reader holds it |
| Keys in a private GNOME Keyring | Passed with `scripts/test-vault.sh` |
| Marks over a turned and a cropped page, from a read-only folder | Passed at 100% and 150%. They stay in place after a rotation and a restart |
| Marks in both night modes | Passed. They stay on the words and the text is readable |
| Remove the screen with both windows, X11 | Passed. They moved to the other screen, and back later |
| Remove a screen and change the scale from 100% to 150%, Wayland | Passed. The reader went on and drew at the new scale |
| SHA-256 of the PDFs before and after | Unchanged |

### Checks by hand

The user ran these on a real desktop with Ubuntu 26.04 on 2026-12-24.

| Check | Result |
|---|---|
| A PDF opened from the file manager | Passed |
| Windows moved between two monitors with different scales | Passed |

The package was not tried on a full Ubuntu 24.04 desktop. It was installed and started in a minimal copy of that system. The user accepted this.

## Known limits

- On Wayland with a hidden panel, the viewer only asks for attention in the task bar.
- Starting the reader without a file still opens a second, empty one.

- Text that lies sideways on a turned page is copied from the last line to the first.
- Window positions are not restored. Only sizes are.
- Back and forward history, searches and selections are not restored.
- A search that ran during a crash stops. It must be started again.
- A path that is not valid Unicode is not restored.
- Session and recovery were not checked on Wayland.
- On Windows only the automatic tests ran. They passed for session, handover and passwords.
