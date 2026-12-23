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

## Later milestones

Split these into tasks when the previous exit test passes. The Lead updates the contracts first in every milestone.

| Milestone | PDF | Desktop | Services | Bench |
|---|---|---|---|---|
| 2. Reading workspace | Outline, links, page labels, text for search | Tabs, subtabs, targeting, layouts, night mode | None | Subtab switch and scroll timing |
| 3. Study tools | Character bounds, selection geometry | Selection pane, overlays, notes list | SQLite notes, translation | Selection timing |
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
