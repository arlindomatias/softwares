# Milestone 6: release validation

In progress. Tasks are in `agent-tasks.md`.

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

## Known limits

- On Wayland with a hidden panel, the viewer only asks for attention in the task bar.
- Starting the reader without a file still opens a second, empty one.

- Window positions are not restored. Only sizes are.
- Back and forward history, searches and selections are not restored.
- A search that ran during a crash stops. It must be started again.
- A path that is not valid Unicode is not restored.
- Session and recovery were not checked on Wayland.
- On Windows only the automatic tests ran. They passed for session and handover, not yet for passwords.
