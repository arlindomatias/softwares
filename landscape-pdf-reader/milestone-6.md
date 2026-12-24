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

## Known limits

- Window positions are not restored. Only sizes are.
- Back and forward history, searches and selections are not restored.
- A search that ran during a crash stops. It must be started again.
- A path that is not valid Unicode is not restored.
- Not checked on Wayland or on Windows.
