# Agent task division

Source: `landscape-pdf-reader-plan.md`. Rules: `CLAUDE.md`.

## Roles

| Role | Owns | Never edits |
|---|---|---|
| Lead | Root `Cargo.toml`, `Cargo.lock`, `crates/reader-core/`, integration | Another role's crate during parallel work |
| PDF | `crates/reader-pdf/` | `reader-core`, `reader-desktop` |
| Desktop | `crates/reader-desktop/` | `reader-core`, `reader-pdf` |
| Bench | `bench/` | All crates |
| Services | `crates/reader-store/`, `crates/reader-services/`, `crates/reader-inference/` | `reader-core`, `reader-pdf`, `reader-desktop` |
| Reviewer | Nothing. Reports findings only | Everything |

The main session is the Lead. It starts the other agents.

## Coordination

- Run at most 3 agents in parallel.
- Give each writing agent its own git worktree and branch.
- Each agent edits only the paths it owns.
- Contract changes go through the Lead.
- Dependency requests go to the Lead with a verified version.
- The Lead merges one branch at a time and runs all tests.
- The Reviewer did not write the code under review.
- A failed step stops the task. The agent reports the cause.

## Milestone 1: rendering prototype

| ID | Role | Task | Depends on | Done when |
|---|---|---|---|---|
| M1.0 | Lead | Install Rust and system libraries. Pin PDFium and `pdfium-render`. Collect test PDFs outside git. | User approval for installs | Versions and PDFium checksum are recorded |
| M1.1 | Lead | Create the workspace. Define IDs, commands, state and worker messages. Choose the worker transport. | M1.0 | `reader-core` tests pass and contracts are committed |
| M1.2 | PDF | Build the worker process. Open read-only, report page sizes, render regions, discard superseded requests. | M1.1 | Tests render a known page. The file hash is unchanged |
| M1.3 | Desktop | Build the panel and viewer windows. Add navigation, zoom, tile cache, hide and restore. Use a fake renderer. | M1.1 | Both windows work with fake pages on Wayland and X11 |
| M1.4 | Bench | Build the harness. Record environment, cold and warm runs, and percentiles. Define the Evince method. | M1.1 | It times a stub program for 30 trials |
| M1.5 | Lead | Connect the desktop to the real worker. Merge all branches. | M1.2, M1.3, M1.4 | A real PDF opens, scrolls and zooms |
| M1.6 | Reviewer | Check the code against `CLAUDE.md`. Run the exit test. | M1.5 | Every exit test has a recorded result |

Order: M1.0, M1.1, then M1.2 with M1.3 and M1.4 in parallel, then M1.5, M1.6.

## Milestone 2: reading workspace

Work happens on the branch `milestone-2`. It merges to `main` after M2.6.

| ID | Role | Task | Depends on | Done when |
|---|---|---|---|---|
| M2.1 | Lead | Extend the contracts: subtabs, viewer rules, page modes, rotation, history, night mode, outline, links, search. | Milestone 1 | `reader-core` tests pass, including the primary reading workflow |
| M2.2 | PDF | Serve outline, page labels, links with text and streamed search. Render rotated and night tiles. Keep renders first. | M2.1 | Tests cover each message through the real worker |
| M2.3 | Desktop | Build tabs, subtabs, viewer actions, chapters, thumbnails, search results, page modes, fits, tools and night mode. | M2.1 | Every action in plan section 2 works with fake pages |
| M2.4 | Bench | Generate the fixture `Methods.pdf`. Time subtab switches and scrolling. Send real input off screen. | M2.1 | Each tool passes its own tests with stubs |
| M2.5 | Lead | Merge the branches. Run the primary workflow with the real worker. | M2.2, M2.3, M2.4 | Page 12 and Figure 4 stay independent on one and two screens |
| M2.6 | Reviewer | Check the code and the exit test. | M2.5 | Every exit test has a recorded result |

Milestone 2 ended without text selection. It came later, with copying, before the rest of milestone 3. The logic is in `crates/reader-core/src/selection.rs`. The selection pane, underlines, highlights and notes are still milestone 3 work.

## Milestone 3: study tools

Work happens on the branch `milestone-3`. It merges to `main` after M3.6. M3.8 comes before M3.5.

| ID | Role | Task | Depends on | Done when |
|---|---|---|---|---|
| M3.1 | Lead | Define annotations, their history and the store messages. | Milestone 2 | `reader-core` tests pass |
| M3.2 | Services | Build `reader-store`: SQLite annotations, content fingerprints, review of replaced files, retry of failed saves. | M3.1 | Tests cover restart, moved and replaced files, and a full or locked store |
| M3.3 | Desktop | Build the selection pane, Google search, overlays, point notes, editing, undo, notes list and save errors. | M3.1 | Every local action in plan sections 3 and 4 works with the fake store |
| M3.4 | Bench | Time the release of a selection. Prove that selection opens no network connection. | M3.1 | Each tool passes its own tests with stubs |
| M3.5 | Lead | Merge the branches. Run the exit test with the real worker and store. | M3.2, M3.3, M3.4 | Notes stay aligned in two viewers after a restart |
| M3.6 | Reviewer | Check the code and the exit test. | M3.5 | Every exit test has a recorded result |
| M3.7 | Lead | Build `reader-services` for DeepL, chosen by the user. | M3.1 | Tests pass with a stub, a private password store and a wrong key |
| M3.8 | Desktop | Add Translate and the key settings to the panel. | M3.3, M3.7 | Text leaves only after the user saw it and confirmed |

Session restore is not in the milestone 3 deliverable. It is task M6.1.

### Milestone 3 rules

- The database is `$XDG_DATA_HOME/landscape-pdf-reader/notes.sqlite`. The fallback is `~/.local/share`.
- Tests use their own folder. They never open the real database.
- The Google button shows an editable query. The browser opens only after a second click.
- A test must never start a real browser. Put a stub `xdg-open` first in `PATH`.
- Excerpts, notes and queries never go to a log.
- A test never sends document text to DeepL and never opens the real password store.
- `scripts/test-vault.sh` tests the key storage with a private password store.

### Interaction benchmark contract

With `READER_BENCH=interaction`, `reader-desktop <file.pdf>` runs a fixed script and then exits with code 0.
It prints one JSON object per line on stdout:

| Line | Meaning |
|---|---|
| `{"event":"subtab_switch","ms":12.3}` | Command issued to complete cached frame. 30 lines |
| `{"event":"frame","ms":16.1}` | Interval between frames while scrolling cached pages. At least 300 lines |
| `{"event":"selection","ms":8.2}` | From mouse release to the panel frame with the new excerpt. 30 lines. Added in milestone 3 |
| `{"event":"done"}` | Last line |

## Milestone 4: document chat

One agent did this milestone on the branch `milestone-4`.

| ID | Task | Done when |
|---|---|---|
| M4.1 | Define services, keys by account, passages, prompts and citations in `reader-core`. | Its tests pass |
| M4.2 | Add a client for the chat format of OpenAI. | Tests pass with a stub and a wrong key |
| M4.3 | Add the Chat section, its settings and Ask AI. | Text leaves only after the user saw it and confirmed |
| M4.4 | Run the exit test off screen. | `milestone-4.md` has the results |
| M4.5 | Ask a real service. | The user confirms an answer |

### Milestone 4 rules

- A test never sends document text to an AI service.
- `Send` sends the prepared request that the panel shows, and nothing else.
- A chat key goes only to the server it was entered for.
- The text of a PDF is untrusted. An answer can only add text and page links.

## Milestone 6: release validation

One session does these tasks in order. Milestone 5 is on hold.

| ID | Work | Done when |
|---|---|---|
| M6.1 | Restore the session. Recover from a PDF worker crash. | Done on 2026-12-24. See `milestone-6.md` |
| M6.2 | Open a file from the file manager as a tab in the running reader. | Done on 2026-12-24. See `milestone-6.md` |
| M6.3 | Open PDFs that need a password. | Done on 2026-12-24. See `milestone-6.md` |
| M6.4 | Build the `.deb` package. | Done on 2026-12-24. See `milestone-6.md` |
| M6.5 | Run the release checks of the plan. | Done on 2026-12-24. Results are in `milestone-6.md` |

## Backlog

Requested by the user. B1 to B15 were done on 2026-12-25.

| ID | Role | Task | Done when |
|---|---|---|---|
| B1 | Desktop | `Shift` with the up or down arrow scrolls about 5 times faster than the arrow alone. | A test covers both speeds, and the shortcut table in `README.md` lists it |
| B2 | Desktop | Add **Settings** to the panel **Menu**. It holds the options of B5, B6 and B7. | Settings opens from the menu, and its values survive a restart |
| B3 | Desktop | Move the day and night choice from the main panel to **View**. Keep **Night, original pages** there. Needs B9. | The main panel no longer shows the choice, and View changes it |
| B4 | Desktop | `Ctrl+I` switches between day and night. | A test covers both directions, and the shortcut table in `README.md` lists it |
| B5 | Desktop | Add a setting for how many times faster `Shift` with an arrow scrolls. The default is 5. Needs B1 and B2. | A test covers the default and a changed value |
| B6 | Desktop | Add a setting to show or hide the scroll bar of the reading window. It is hidden by default, as now. Needs B2. | A test covers both states |
| B7 | Desktop | Add a setting for the scroll speed of the mouse wheel. The default is the current speed. Needs B2. | A test covers the default and a changed value |
| B8 | Desktop | Replace **Hand** and **Select Text** with one button that switches the mode. Its icon shows the current mode: a hand, or a text cursor. | A test covers both modes, and the accessible name states the current mode |
| B9 | Desktop | Add a **View** button to the right of **Menu**. Move the page mode, **Fit page**, **Fit width** and **Rotate** into it. | The main panel no longer shows them, and View changes each one |
| B10 | Desktop | While `Ctrl` is held, the hand or text cursor becomes an arrow, and a click follows the link below it. No drag pans or selects then. A plain click on an internal link works as now. | A test covers both modes and the release of `Ctrl`, and `README.md` mentions it |
| B11 | PDF, Desktop | Report web links too. Today the worker drops them, so no click works. `Ctrl` with a click opens them in the browser. Only `http` and `https` count, and the address shows on hover. Needs B10. | A test opens a web link, and another refuses other schemes |
| B12 | Desktop | Move every subtab and viewer entry of **Menu** into one submenu, **Navigation**: new, close, next, previous, rename, open or move to a new viewer, and **Go to Viewer**. | A test reaches each entry through the submenu, and **Menu** no longer shows them directly |
| B13 | Desktop | Add **Shortcuts** to **Menu**. It lists every shortcut of the reader, also the page keys, `Space` and the mouse. The list comes from the table in `input.rs`, so it cannot get old. | A test finds every entry of that table in the list |
| B14 | PDF, Desktop | Add **Document Properties** to **Menu**. It shows the file: name, folder, size, dates. It shows the content: title, author, subject, keywords, creator, producer, dates, PDF version, pages, page size. Empty fields are left out. It is disabled without a document. | A test reads the metadata of a sample PDF, and another shows it in the panel |
| B15 | Desktop | `Ctrl+H` hides the Control Panel and shows it again, from both windows. It does nothing while a text field has the focus, or when no viewer is open. It replaces `Ctrl+Shift+P`, which is removed. **Hide Control Panel** in the menu and **Show Control Panel** in the viewer show the new keys. | A test covers both directions, both windows, a text field and no viewer. `Ctrl+Shift+P` does nothing, and the shortcut table in `README.md` lists only `Ctrl+H` |

## Later milestones

Split these into tasks when the previous exit test passes. The Lead updates the contracts first in every milestone.

| Milestone | PDF | Desktop | Services | Bench |
|---|---|---|---|---|
| 3. Study tools | Character bounds, selection geometry | Text selection, selection pane, overlays, notes list | SQLite notes, translation | Selection timing |
| 4. Document chat | Page text extraction | Chat, settings, approval, citations | Provider client, credentials, text index, retrieval | None |
| 5. Local models | None | Import, task and model screens | Model download, checks, inference worker | Subtab timing during a summary |
| 6. Release validation | PDFium packaging, regression suite | Accessibility, crash recovery | Runtime checks, failure cases | Full performance suite |

In milestone 6 the Lead builds the `.deb` package. The Reviewer closes every milestone.
Run no more than 3 of these roles at once.

## Agent brief template

```text
Task: <ID and goal>
Read: CLAUDE.md, agent-tasks.md, plan section <N>
Edit only: <owned paths>
Contract: <reader-core files and commit>
Done when: <condition from the table>
Return: files changed, commands run, test results, open problems
```
