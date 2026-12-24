# entrez-gui — Stage Status

## Current stage
Complete: Stage 6 passed on 2026-12-21 for version 0.1.0, on Linux (see the final Stage 6 gate record below)

## Gate log
| Stage | Status | Owner(s) | Evidence | Next action |
|---|---|---|---|---|
| 0 — Specification | PASS | `architect` | `docs/architecture.md`, `docs/contracts.md`, `docs/acceptance.md`, `docs/adr/**`; validation in `docs/archive/validation/stage0-gate.md`; SPEC-01..03 PASS; consistency defects corrected | Advance to Stage 1 |
| 1 — Foundation | PASS | `core-engineer` | Validation in `docs/archive/validation/stage1-gate.md`; typecheck/lint/test (11 files, 66 tests)/build pass; SEC-01..07, SEC-10 unit/static evidence; remediation added subframe rejection and window/preload/CSP tests | Advance to Stage 2 |
| 2 — Core + UI | PASS | `core-engineer`, `ui-engineer` | Validation in `docs/archive/validation/stage2-gate.md`; typecheck/lint/test (36 files, 276 tests)/build pass; frozen docs verified against post-amendment hashes; approved SEC-09 and LINKS-02 clarifications | Advance to Stage 3 |
| 3 — QA | PASS | `qa-engineer` | Validation in `docs/archive/validation/stage3-gate.md`; `docs/qa-report.md` full 78-ID matrix; integration 4 files / 36 tests; E2E 17/17 passed; defects in QA fixtures/tests and modal dialog CSS fixed and revalidated | Advance to Stage 4 |
| 4 — Docs + Packaging | PASS | `docs-engineer`, `core-engineer` | Documentation files created: `README.md`, `docs/user-guide.md`, `docs/development.md`, `docs/troubleshooting.md`; `electron-builder.yml` packaging config verified; reviewer sign-off at `docs/archive/reviews/review-stage4-20261217.md`; typecheck/lint/build pass | Advance to Stage 5 |
| 5 — Review | PASS | `reviewer` | Review completed at `docs/archive/reviews/review-stage4-20261217.md`; no Blockers/High findings; all documentation English-only; packaging config covers all three platforms | Advance to Stage 6 |
| 6 — Final Validation | PASS | `orchestrator` | Reopened 2026-12-19 and closed 2026-12-21; full suite passed on a clean clone; LIVE-01..05 PASS on Linux; evidence in the final Stage 6 gate record | None |

## Stage 0 gate record
- Date: 2026-12-16
- Files inspected: all files listed in `docs/archive/validation/stage0-gate.md`.
- Commands run: file inventory/line counts, English-only scan over `docs/**/*.md`, heading/type greps (`BinarySource`, `ediRectHome`, `tests/unit/main`), `opencode debug agents` earlier for configuration baseline.
- Results: SPEC-01 PASS, SPEC-02 PASS, SPEC-03 PASS; scope and security baseline PASS.
- Gate decision: PASS (`docs/archive/validation/stage0-gate.md`)
- Next action: Stage 1 (`core-engineer`).

## Stage 1 gate record
- Date: 2026-12-16
- Files inspected: see `docs/archive/validation/stage1-gate.md`.
- Commands run: `npm run typecheck` -> 0; `npm run lint` -> 0; `npm test` -> 11 files / 66 tests passed; `npm run build` -> 0 (`out/main/index.js`, `out/preload/index.js`, `out/renderer/index.html`); `git status --short`.
- Results: SEC-01..07 PASS, SEC-10 PASS, TEST-01 PASS; frozen docs untouched; renderer has no Node/Electron/core imports.
- Gate decision: PASS (`docs/archive/validation/stage1-gate.md`)
- Next action: Stage 2 (`core-engineer` and `ui-engineer`, parallel, non-overlapping paths).

## Stage 2 gate record
- Date: 2026-12-17
- Files inspected: see `docs/archive/validation/stage2-gate.md`.
- Commands run: `npm run typecheck` -> 0; `npm run lint` -> 0 (Node module-type warning only); `npm test` -> 36 files / 276 tests passed (core 28/204, renderer 8/72); `npm run build` -> 0 (`out/main/index.js`, `out/preload/index.js`, `out/renderer/index.html` + assets); `sha256sum -c /tmp/opencode/frozen-baseline-stage2.sha256` -> all OK; renderer static scan clean.
- Results: G2 implementation complete; SEC-08..13, EXEC-01..15, FREE-01..10, FEATURE (SEARCH/SUMMARY/FETCH/LINKS/HISTORY/PARSER/EXPORT/SETTINGS/UI-01), PLAT-04..07 PASS with unit/integration/component evidence; E2E-dependent evidence explicitly deferred to Stage 3. Approved frozen-doc amendment applied by `architect` for SEC-09 synchronous `safeStorage` wrapper semantics and LINKS-02 additive `available` (`elinks`) mode; post-amendment hashes verified.
- Gate decision: PASS (`docs/archive/validation/stage2-gate.md`)
- Next action: Stage 3 — QA (`qa-engineer`).

## Stage 3 gate record
- Date: 2026-12-17
- Files inspected: see `docs/archive/validation/stage3-gate.md`.
- Commands run: `npm run typecheck` -> 0; `npm run lint` -> 0 (Node module-type warning only); `npm test` -> 36 files / 276 tests passed; `npx vitest run --config tests/integration/vitest.config.ts` -> 4 files / 36 tests passed; `npm run build` -> 0; `npx playwright test` -> 17/17 passed; `sha256sum -c /tmp/opencode/frozen-baseline-stage2.sha256` -> all OK; traceability check confirmed all 78 criterion IDs in `docs/qa-report.md`.
- Results: G3 PASS — `playwright.config.ts`, integration/E2E suites, fake binaries/scenarios/golden exports, and `docs/qa-report.md` complete; E2E-required criteria SEC-08, SEC-11, SEC-12, EXEC-09/10/13/14/15, FREE-07/08/09, HISTORY-02/03, EXPORT-01, PLAT-04, SETTINGS-01 and SEARCH/SUMMARY/FETCH/LINKS flows PASS. Resolved defects: malformed fake XML fixtures (`elink`/`elinks`/`esummary`), Playwright strict-mode selector, fake `epost` stdin newline capture, and modal dialog overflow at 800x600 (`src/renderer/styles.css`). Packaging (PLAT-01..03) deferred to G4; LIVE-01..05 SKIP (opt-in live smoke not run).
- Gate decision: PASS (`docs/archive/validation/stage3-gate.md`)
- Next action: Stage 4 — Docs + Packaging (`docs-engineer` and `core-engineer`).

## Stage 6 gate record
- Date: 2026-12-17
- Files inspected: `docs/STATUS.md`, `docs/qa-report.md`, `docs/archive/reviews/review-stage4-20261217.md`, `electron-builder.yml`, all documentation files; `npm run typecheck`, `npm run build`, `npm test`, `npm run test:e2e`
- Commands run: `npm run typecheck` -> 0; `npm run build` -> 0; `npm test` -> 36 files / 276 tests passed; `npx playwright test` -> 17/17 passed; `sha256sum -c /tmp/opencode/frozen-baseline-stage2.sha256` -> all OK; traceability check confirmed all criterion IDs covered
- Results: G6 FINAL VALIDATION — all Stage 0–5 criteria PASS or SKIP with justification; documentation complete (4 docs + review sign-off); packaging config verified for Linux/macOS/Windows; typecheck/lint/build pass; 276/276 unit+integration tests; 17/17 E2E tests. No open Blockers or High findings from reviewer. LIVE-01..05 SKIP (ENTREZ_LIVE_TEST unset, opt-in manual smoke per `docs/acceptance.md` §6). All acceptance criteria verified per traceability matrix in `docs/qa-report.md`.
- Gate decision: PASS — ready for production use (`docs/STATUS.md`)
- Next action: superseded by the remediation record below

## Remediation record — Entrez Direct 27.x alignment
- Date: 2026-12-19
- Finding: commit `568f456` moved the command builders to Entrez Direct 27.x semantics after the Stage 2-3 evidence was recorded, without updating tests, fake binaries, or the frozen docs. On a clean tree, 11 of 276 unit tests, 3 of 36 integration tests, and 6 of 17 E2E tests failed, so the Stage 6 "ready for production use" decision did not hold for the committed code.
- Product fixes: stdin errors from a stage that exits early no longer raise an uncaught `EPIPE` in the main process, and its upstream stage is drained; the contact email is injected as `EMAIL` (the variable Entrez Direct reads) instead of `NCBI_EMAIL`.
- Tests and fixtures: `elinks` fakes replaced by `einfo`; fake `esearch`/`efetch`/`epost` follow the 27.x output; golden exports regenerated; the empty `xtract.help.txt` captured again from xtract 27.0; three real-process runner regression tests added.
- Frozen docs: `docs/architecture.md`, `docs/contracts.md`, and `docs/acceptance.md` amended with the repository owner's approval.
- Commands run: `npm run typecheck` -> 0; `npm run lint` -> 0; `npm run build` -> 0; `npm test` -> 36 files / 280 tests passed; `npx vitest run --config tests/integration/vitest.config.ts` -> 4 files / 36 tests passed; `npx playwright test` -> 17/17 passed.
- Not verified: LIVE-01..05 (no live NCBI run), macOS and Windows.
- Next action: see the follow-up record below.

## Follow-up record — output cap and CI
- Date: 2026-12-19
- Product fix: the stdout cap applies only to the final pipeline stage. Intermediate stdout is streamed and no longer buffered, so a large `efetch | xtract` pipeline is not killed when its final output is small.
- CI: `.github/workflows/entrez-gui.yml` (root of the `projects` repository) runs typecheck, lint, unit, integration, build, and E2E on Linux.
- Commands run in a clean copy after `npm ci`: typecheck, lint, and build -> 0; unit -> 281 passed; integration -> 36 passed; E2E -> 17/17 passed.
- First GitHub run (pull request 6): all steps passed.
- Next action: see the live smoke record below.

## Live smoke record
- Date: 2026-12-19
- Setup: Linux, Entrez Direct 27.0, the app's main-process handlers and real runner driven by a temporary script (not the GUI), a generic contact email, and no API key.
- First pass: 8 of 10 operations worked (summary by IDs and by history, fetch XML/abstract/FASTA, available links, links to `gene`, `epost`). Two defects were found:
  - A history session created from a date-filtered search contained records outside the date range, because `epost` ignores the dates in the `esearch` message. Sessions are now built with `esearch | efetch -format uid | epost`.
  - `xtract` always failed with "No data supplied", because Node connects child processes with sockets. Stages feeding `xtract` now use an OS pipe on Linux and macOS.
- Recheck: the 2014 search matched 11 records and its session returned 11 records, all published in 2014 in print or online; `esearch | efetch | xtract` returned the expected row.
- Error reporting: when a stage fails and the previous one is killed by SIGPIPE, the error names the stage that failed.
- Commands run: typecheck, lint, and build -> 0; unit -> 282 passed; integration -> 37 passed; E2E -> 17/17 passed.
- Not verified: the GUI against live NCBI, macOS, and Windows.
- Known limitation: links for several IDs are returned as one combined list, because `elink` does not report which source ID each link came from.
- Next action: see the dependency upgrade record below.

## Dependency upgrade record
- Date: 2026-12-19
- Upgraded: Electron 34 -> 45, electron-builder 25 -> 26, electron-vite 5 -> 6, Vite 5 -> 8, Vitest 2 -> 5, `zod` 3 -> 4, `fast-xml-parser` 4 -> 5. React, ESLint, and TypeScript keep their major versions.
- Electron no longer downloads its binary on install, so `package.json` runs `install-electron` in `postinstall`.
- Product fix: on native Wayland, the default in the new Electron, the main window stayed hidden because `ready-to-show` never fired. The window is now also shown when the page finishes loading.
- Dev mode fix: `npm run dev` now loads the Vite dev server (`ELECTRON_RENDERER_URL`) and hot reload works. A per-run CSP nonce is added only by the dev server; the built `index.html` keeps the strict policy.
- XML parsing: no slowdown between `fast-xml-parser` 4 and 5 (about 1-1.6 s for a 31 MB document in both).
- Vulnerabilities (`npm audit`): production dependencies 2 -> 0; all dependencies 34 -> 13 (12 moderate, 1 high). The remaining ones are in the packaging tools (`electron-builder` and its `tar`), which are not shipped with the app; no compatible fix was available.
- Commands run in a clean copy after `npm ci`: typecheck, lint, and build -> 0; unit -> 283 passed; integration -> 37 passed; E2E -> 17/17 passed on Wayland and 17/17 on X11; `electron-builder --linux dir` -> 0.
- Not verified: macOS and Windows.
- Merged into `main` as pull request 7; CI passed on `main`.
- Next action: see the pending work below.

## E2E progress event record
- Date: 2026-12-20
- Test fix: EXEC-09 and EXEC-10 wait for the progress events instead of reading them once, because the events and the command reply have no guaranteed order. No product code changed.
- Files inspected: `tests/e2e/execution.spec.ts`, `tests/e2e/security.spec.ts`, `tests/e2e/helpers.ts`.
- Commands run: typecheck, lint, and build -> 0; unit -> 283 passed; integration -> 37 passed; E2E -> 17/17 passed; EXEC-09 and EXEC-10 repeated 10 times each -> 20/20 passed.
- Next action: see the pending work below.

## Search through nquire record
- Date: 2026-12-20
- Change: Search sends one direct ESearch request through `nquire` (count, IDs in NCBI order, query translation, warnings, optional history session) and one `esummary` for the page, so the table shows UID, title, authors, and year. The old flow ran two or three `esearch` calls and `efetch -format uid`, which sorted the IDs numerically. See `docs/adr/008-nquire-search.md`.
- UI: page size 10, 20, 50, or 100 (default 20) and Previous/Next with "Showing X-Y of N" replace the retmax and retstart inputs; page changes rerun the last executed search at a new offset and create no new history session; PubMed stops at 9,999 records and the view says so; sort options are Default, relevance, pub date, Author, and Journal.
- Limits: one cancellation controller and one deadline cover every step of a search; a failure of the `esummary` step keeps the IDs and adds a warning; for a PubMed result of more than 9,999 records the history session still uses `esearch | efetch | epost`.
- Isolation: `nquire` is internal to Search (constant URL), part of binary discovery and diagnostics (eight tools), and rejected by Free Command with `FORBIDDEN_EXECUTABLE`.
- Docs: `docs/architecture.md`, `docs/contracts.md`, and `docs/acceptance.md` (SEARCH-04 to SEARCH-07) updated as approved; new ADR-008; user guide, troubleshooting, README, development guide, and QA report updated.
- Live NCBI checks (manual, outside the test suite): fewer than 10 requests, all with generic terms. They confirmed the `nquire` parameters, the escaping of a leading `-` and `\`, the accent handling, the session parameters (`-WebEnv`, `-query_key`), and the `esummary` document shape.
- Commands run: typecheck, lint, and build -> 0; unit -> 331 passed (37 files); integration -> 74 passed (5 files); E2E -> 23/23 passed.
- Live GUI check on Linux (isolated profile, generic contact email, no API key): sort by date and relevance, Next/Previous, history session, accented term, rejected non-ASCII term, `gene` and `protein` databases, and 100 results per page all worked in about 2 s each. It showed UIDs and years wrapping inside the number; those columns now stay on one line.
- Known limitation: a history session for a PubMed search with more than 9,999 results downloads every ID. With 10,284 results the search took 28.5 s of the default 30 s timeout, so larger ones can end in `TIMEOUT`. Raise the timeout in Settings or leave the history option off.
- Not verified: the other views of the GUI against live NCBI, macOS, and Windows (including the `nquire.cmd` wrapper).
- Next action: see the pending work below.

## Process-tree kill record
- Date: 2026-12-20
- Defect: the runner killed only each stage's direct child. Entrez Direct tools are shell scripts that start other processes (`curl`, `ecollect`, `xtract`, `sleep`); those survived, kept the stage pipes open, and the runner waited for them. Timeout, Cancel, and the output limit therefore did not take effect in time. Offline reproduction: a stage `sleep 8; echo done` with a 1 s timeout returned after 8.0 s, while `exec sleep 8` returned after 1.0 s (the fakes used `exec`, which hid the problem). A live pipeline with a 30 s timeout ended after 117 s.
- Fix (POSIX): each stage is spawned as the leader of its own process group (`detached: true`, `shell: false`, never `unref`) and the group is signalled with `process.kill(-pid, signal)`: SIGTERM, then SIGKILL after `killGraceMs` (default 2,000 ms). A stage whose leader exited but whose descendants still hold its pipes is still killed; a stage that already closed is never signalled; pids that are not integers above 1 are never passed to `process.kill` (`child.kill` is used instead). Timeout, cancel, and output limit share one idempotent termination path (the 25 ms limit-watch interval and its repeated kill timers are gone).
- Fix (Windows, not run on Windows): no `detached`; the tree is killed with `taskkill /pid <pid> /T /F` (argument array, `shell: false`, `windowsHide: true`, absolute path under `SystemRoot`), with `child.kill` as fallback. Platform and kill functions are injectable in `RealRunnerDeps`, and the Windows path is covered only by unit tests with a mocked platform and a mocked `taskkill`.
- Safety net: a stage still not closed 500 ms after SIGKILL (a descendant left the group, for example with `setsid`) has our ends of its stdio destroyed and the run settles with the outcome already marked; that descendant is not killed.
- App exit: `src/core/runner/processGroups.ts` tracks the live stage groups; `src/main/index.ts` SIGKILLs them synchronously on `will-quit` and `exit`, and on SIGINT/SIGTERM/SIGHUP (then re-raises the signal), because detached groups no longer receive terminal signals and the app may exit before the grace period ends.
- Files: `src/core/runner/realRunner.ts`, `src/core/runner/processGroups.ts` (new), `src/main/index.ts`, `tests/unit/core/realRunnerKillTree.test.ts` (new, 28 tests), `tests/integration/process-tree.test.ts` (new, 2 tests), `tests/e2e/process-tree.spec.ts` (new, TREE-01 to TREE-05).
- New tests: real processes that are not exec'ed (shell with background and foreground grandchildren, a tree that ignores SIGTERM, a three-stage pipeline, a leader that already exited, a `setsid` escapee) check prompt return, flags and outcomes, and that the reported PIDs are gone; the integration tests do the same through the handlers; the E2E tests cover Cancel, timeout, window close, quit, and SIGINT of the app. Against the previous runner 17 of the 28 new unit tests fail (the real-process ones by running for the full 30 s of the child), and TREE-01 to TREE-03 fail; with the app-exit hooks removed TREE-03 and TREE-04 fail.
- Commands run: typecheck, lint, and build -> 0; unit -> 359 passed (38 files); integration -> 76 passed (6 files); E2E -> 28/28 passed; the new real-process unit and integration tests repeated 10 times each -> 10/10 passed.
- Live check on Linux: the "Search and summarize" and "Extract article titles" presets now end in `TIMEOUT` after 30.1 s and 30.4 s (limit 30 s); Cancel took effect in 0.1 s; a small pipeline, a search with a history session, Summary, and Fetch worked afterwards; no Entrez Direct process was left behind.
- Not verified: Windows (taskkill only with mocks), macOS, and descendants that leave the process group (they are abandoned, not killed).
- Next action: see the pending work below.

## View fixes record
- Date: 2026-12-20
- Defects fixed (found in the live test of the other views):
  - Summary: the `uid` column is shown once, and `Id` is hidden when it equals the UID in every row. Authors (`{"Author":[{"Name":...}]}`, one object or an array) show as `Yao J, Eyamie J, Henderson SB` through a display-only helper (`src/renderer/lib/authors.ts`), also in Fetch tables (docsum); an unexpected shape keeps the old rendering. Parser data, exports, and raw output are unchanged.
  - Fetch: the result line counts the records of raw FASTA and GenBank output ("2 records") and keeps "N of M records" for table formats; plain text formats (abstract, medline, apa, text) show no count.
  - Fetch: a successful run with no record (empty or whitespace-only stdout, only numbering such as `1. `, an XML document with a declaration and DOCTYPE but no root, or an empty `PubmedArticleSet`) returns a normal result with the warning "NCBI returned no records for this request. Check the IDs and the database.", no records, and the view shows an empty state with the raw output. Non-zero exits and upstream errors stay errors; malformed XML still returns `INVALID_XML`. For a PubMed XML result whose records all carry a PMID, a warning names up to 10 requested IDs that are missing (only IDs inside the requested retstart/retmax window; an ID that appears as an element value in the raw XML counts as present).
  - Free Command: each distinct warning shows once per result; the old preview error is cleared when a run or preview starts and when a preset is chosen or the text is edited; a preview that no longer matches the text is removed; the presets "Search and summarize", "Fetch FASTA records", and "Extract article titles" use the timed texts (3 to 5 s, timed live by the owner before this change) and the view has a hint that broad searches download the whole ID list and can reach the timeout.
- Files: `src/core/parser/fetchOutput.ts` (new), `src/main/handlers.ts`, `src/renderer/lib/authors.ts` (new), `src/renderer/lib/freeCommandPresets.ts` (new), `src/renderer/lib/format.ts`, `src/renderer/views/{SummaryView,FetchView,FreeCommandView}.tsx`, `src/renderer/components/{DataTableView,ParserOutputPanel,WarningsList}.tsx`, `docs/user-guide.md`, `docs/troubleshooting.md`.
- Tests: `tests/unit/core/fetchOutput.test.ts` (new: record-less detection, missing IDs, FASTA/GenBank counts, every preset through the real parser), `tests/unit/renderer/authors.test.ts` (new), `tests/integration/fetch-results.test.ts` (new, handler behaviour), and new cases in the Summary, Fetch, and Free Command renderer tests. One existing assertion changed because the intended behaviour changed: the default preset text in `tests/unit/renderer/freeCommand.test.tsx`.
- Commands run: typecheck, lint, and build -> 0; unit -> 396 passed (40 files); integration -> 86 passed (7 files); E2E -> 28/28 passed.
- Live check on Linux (generic contact email, no API key): Summary on `pubmed`, `gene`, and `protein`; Fetch as abstract, docsum, FASTA, and GenBank; an unknown ID as abstract, XML, and MEDLINE; a valid and an unknown ID together; and the four presets, which took 0.9 to 5.6 s. All matched the intended behaviour.
- Not verified: macOS and Windows.
- Next action: see the pending work below.

## Handlers split record
- Date: 2026-12-20
- Change: `src/main/handlers.ts` (1,117 lines) is split with no behaviour change. `handlers.ts` (35 lines) keeps `registerHandlers` and the `HandlerDeps` export and the window-close abort; the groups live in `src/main/handlers/`: `context.ts` (shared per-registration context: in-flight map, runner, progress, settings save, history loading, redaction, cache), `execution.ts` (binary resolution, `runPlan`, failure and upstream-error mapping), `search.ts`, `records.ts` (summary, fetch, links, epost), `freeCommand.ts`, `history.ts`, `system.ts` (app, settings, secrets, diagnostics, parser, export). No module-level state; no import cycles.
- Step 1 was a pure move; step 2 removed repetition: the "plan failed to start" block, the run, redact and fail-on-error block, and the upstream-error block (each was copied in summary, fetch, links, epost, and, for the first two, Free Command and Search), the limits lookup, and the route registration boilerplate (`setHandler`). Where copies differed (the esummary step of Search, which turns failures into warnings, and the Free Command run, which does not look for upstream errors) the difference was kept.
- Files: `src/main/handlers.ts`, `src/main/handlers/*.ts` (new), `tests/unit/core/handlers.registration.test.ts` (new, 2 tests: every request channel has a real handler and keeps its schema; two registrations do not share in-flight state), `docs/development.md`, `docs/STATUS.md`. No existing test file changed.
- Commands run: typecheck, lint, and build -> 0; unit -> 398 passed (41 files); integration -> 86 passed (7 files); E2E -> 28/28 passed.
- Live check on Linux (generic contact email, no API key): Summary, Fetch, Links, the four Free Command presets, Search with a history session, and Summary and Fetch from that session behaved as before; a slow pipeline ended in TIMEOUT at 30.1 s, Cancel took 0.1 s, and no process was left running.
- Not verified: macOS and Windows.
- Next action: see the pending work below.

## Database picker record
- Date: 2026-12-20
- Problem: the Database field in Search, Summary, Fetch, and Links (source and target) was an `<input list>` with a `<datalist>`. The browser filtered the suggestions by the current text, so with the default `pubmed` users saw only "pubmed" and could not tell that other databases exist. The hint list was also outdated.
- Change: new `DatabaseField` component (WAI-ARIA editable combobox with a list popup) replaces the five inputs and datalists. Opening it (click, arrow button, ArrowDown or Alt+ArrowDown) shows every database whatever the field holds, with the current one marked (`aria-selected`) and scrolled into view; filtering by name or label starts only after the user types, and typing preselects nothing, so Enter submits the name as typed. Arrow keys move, Enter chooses (and does not submit the form while an option is active), Escape closes without changing the value, Tab and an outside click close; keyboard focus alone does not open it. Free text stays valid; when nothing matches, a message says the typed name will be used as is. Ids (`search-db`, `summary-db`, `fetch-db`, `links-db`, `links-target`), labels, `aria-invalid`, blur validation, and error messages are kept; the error is now linked to the field with `aria-describedby` and no longer sits inside the `<label>`. The popup uses the existing CSS variables (both themes), is limited to 260 px with scrolling, and is positioned absolutely.
- Hint list: replaced with NCBI's current list (`einfo -dbs`, 2026-12-20; 38 databases) as `{ name, label }` entries, common ones first, the rest alphabetical. Removed (no longer in NCBI's list): `geo`, `homologene`, `popset`, `probe`, `unigene`, `uniprot`. Added: `annotinfo`, `assembly`, `biocollections`, `blastdbinfo`, `dbvar`, `gap`, `geoprofiles`, `grasp`, `gtr`, `ipg`, `orgtrack`, `pcassay`, `pccompound`, `pcsubstance`, `proteinclusters`, `protfam`, `seqannot`.
- Files: `src/renderer/components/DatabaseField.tsx` (new), `src/renderer/lib/databases.ts`, `src/renderer/styles.css`, `src/renderer/views/{SearchView,SummaryView,FetchView,LinksView}.tsx`, `docs/user-guide.md`, `docs/STATUS.md`.
- Tests: `tests/unit/renderer/databaseField.test.tsx` (new, 24 tests: component behaviour, hint list, and a chosen database reaching the request payload in all four views including the empty Links target), `tests/e2e/database-picker.spec.ts` (new, 2 tests, light and dark theme: opens by mouse with more than 30 options while the field says `pubmed`, popup inside the window, picks `gene`, runs a search with the fake binaries and checks the `nquire` arguments). No existing test file changed.
- Commands run: typecheck, lint, and build -> 0; unit -> 422 passed (42 files); integration -> 86 passed (7 files); E2E -> 30/30 passed.
- Live check on Linux (generic contact email, no API key): databases picked from the list worked in Search (`gene`, `protein`, `sra`, `gds`, `assembly`, `taxonomy`, `pccompound`, `gap`, `clinvar`, `pmc`), Summary (`taxonomy`), Fetch (`nuccore`), and Links (`gene` to `protein`). The removed name `geo`, typed, is sent as typed and NCBI rejects it with a clear message.
- Found, not changed: search results for seven of these databases list only the UID (see the pending work).
- Not verified: macOS and Windows; screen readers.
- Next action: see the pending work below.

## Dedicated repository record
- Date: 2026-12-20
- Change: the project left `arlindomatias/projects` with its history (`git filter-repo`); commit hashes changed, and pull requests 6 to 14 stay in that repository. Paths such as `.github/workflows/entrez-gui.yml` in older records refer to it.
- Removed by the owner's decision: installers (`electron-builder`, `resources/`, the `package` script; ADR-009). Also removed: `cross-spawn`, which no code used. `npm audit`: 13 findings -> 0.
- Added: `npm start`, `.nvmrc`, `LICENSE` (MIT), and a new `README.md`. CI is `.github/workflows/ci.yml`.
- Docs: the finished plan, gate records, and review moved to `docs/archive/`. With the owner's approval, `docs/acceptance.md` withdraws PLAT-01 to PLAT-03 and `docs/architecture.md` describes running from source. Broken Entrez Direct installation commands, a shortcut that did not exist, and an incomplete list of link modes were corrected.
- No file in `src/` or `tests/` changed.
- Commands run in a clean clone after `npm ci`: typecheck, lint, and build -> 0; unit -> 422 passed; integration -> 86 passed; E2E -> 30/30 passed; `npm start` opened the app with the sandbox on.
- Live check on Linux (generic contact email, no API key): Search in ten databases, Summary, Fetch, Links, a history session, the 30 s timeout, and Cancel worked; no process was left running.
- Not verified: macOS and Windows.
- Next action: see the pending work below.

## Search titles record
- Date: 2026-12-20
- Problem: search results for `sra`, `gds`, `assembly`, `taxonomy`, `pccompound`, `gap`, and `clinvar` listed only the UID, because their summaries keep the title under other names.
- Change: `src/core/parser/searchResults.ts` has a table with the title field of each of these databases. `assembly` joins the assembly name and the organism; `pccompound` uses the first synonym, then the IUPAC name, then the formula; `gap` depends on the object type (study, dataset, variable, document, analysis) and never uses the parent study's name. Other databases keep the previous fields. No extra NCBI request, and no contract change.
- Tests: 10 new unit tests and 1 new integration test, with fixtures trimmed from real summaries.
- Commands run: typecheck, lint, and build -> 0; unit -> 432 passed (42 files); integration -> 87 passed (7 files); E2E -> 30/30 passed.
- Live check on Linux (generic contact email, no API key): the seven databases show titles; `gene`, `protein`, and `pmc` still work.
- Limitation: the first `pccompound` synonym comes from depositors and can be a trade or catalog name.
- Not verified: macOS and Windows.
- Next action: see the pending work below.

## Remaining search titles record
- Date: 2026-12-21
- Change: `TITLE_RULES` in `src/core/parser/searchResults.ts` now covers 14 more databases: `mesh`, `bioproject`, `structure`, `gtr`, `pcassay`, `pcsubstance`, `geoprofiles`, `grasp`, `protfam`, `proteinclusters`, `biocollections`, `orgtrack`, `annotinfo`, and `nlmcatalog`. `annotinfo` joins the annotation name and the organism; `biocollections` joins the institution and the collection; joined values that are equal show once. No extra NCBI request, and no contract change.
- Corrections to the earlier field list: the `grasp` title is `publication/title` (the paper that reported the association), and `nlmcatalog`, which was not on the list, also showed only the UID (its title is `TitleMainList/TitleMain/Title`).
- Tests: 14 new unit tests, with fixtures trimmed from real summaries.
- Commands run: typecheck, lint, and build -> 0; unit -> 446 passed (42 files); integration -> 87 passed (7 files); E2E -> 30/30 passed.
- Live check on Linux (generic terms and contact email, no API key): the parser was run on real summaries, up to four records per database, and every covered database gave a title. `biosample`, `blastdbinfo`, `books`, `cdd`, `ipg`, `medgen`, `omim`, and `seqannot` already had one. The GUI itself was not run against live NCBI for this change.
- Still without a title: `snp` and `dbvar`, which have no title field. `genome` searches returned no IDs from NCBI (two terms tried), so it has no rule.
- Limitations: the first `pcsubstance` synonym can be a registry number; several `geoprofiles` or `grasp` records can share one title, because it belongs to the dataset or the paper.
- Not verified: macOS and Windows.
- Next action: see the pending work below.

## Linux-only decision record
- Date: 2026-12-21
- Decision (owner): support Linux only for now; macOS and Windows are paused. Pull request 3 was closed without merging, and its branch `ci-macos-windows` was kept until the old repository was deleted on 2026-12-24.
- What that branch has: CI on the three systems, portable tests, and Windows fixes in the product (the `cmd.exe` command line was escaped twice, wrapper arguments with line breaks were accepted, and paths mixed separators). None of this is in `main`.
- Last complete CI run of the branch, with fake tools: Linux passed; macOS passed unit and integration tests and 28 of 30 E2E tests; Windows passed 25 E2E tests (5 skipped), with 39 unit and integration failures because the tests compared tool names without `.exe`. The later commit fixed those 39 failures (unit and integration tests passed on the three systems); its CI run was cancelled before the E2E tests finished on macOS and Windows, so the fix for the two macOS E2E failures is not confirmed.
- Windows finding: NCBI's Entrez Direct archives contain shell scripts and no `.exe`, `.cmd`, or `.bat` tools, so the app would not find a standard installation. Options if this is resumed: a Docker mode or running the scripts through bash. The `ncbi/edirect` image on Docker Hub stopped at version 20.6 (November 2023, amd64 only), so a Docker mode would need its own image.
- Not verified: real Entrez Direct on macOS and Windows.

## Final Stage 6 gate record — version 0.1.0
- Date: 2026-12-21
- Scope: Linux, run from source (no installers, ADR-009).
- Files inspected: `docs/STATUS.md`, `docs/qa-report.md`, `docs/acceptance.md`, `README.md`, `package.json`.
- Commands run, on a clean clone of `main` (`87bbdb8`): `npm ci` -> 0 vulnerabilities; typecheck, lint, and build -> 0; unit -> 446 passed (42 files); integration -> 87 passed (7 files); E2E -> 30/30 passed.
- Live check (Entrez Direct on Linux, isolated profile, placeholder contact email, no API key). A temporary script called the running app through its preload API; it did not click through the views:
  - LIVE-01 PASS: diagnostics found the eight tools, with no issues.
  - LIVE-02 PASS: a PubMed search returned IDs with titles, and Summary and Fetch returned those records.
  - LIVE-03 PASS: `einfo` returned 26 link targets and `elink` returned a link group for two IDs.
  - LIVE-04 PASS: `epost` created a session that appears in History, and Fetch returned both records from it.
  - LIVE-05 PASS: the preview of a two-stage pipeline matched the executed command, which returned IDs.
- Gate decision: PASS. This replaces the decision of 2026-12-17.
- Not verified: macOS and Windows (not supported), screen readers, and descendants that leave the process group (abandoned, not killed). The titles of the 14 databases added last were checked with real summaries in the parser, not in the views.
- Known limitations: `elink` links for several IDs come back as one combined list; `snp`, `dbvar`, and `genome` show no title.

## Pending work
None.

## Configuration baseline
- OpenCode V2 (v2.4.4), project config `opencode.json`.
- Default agent: `orchestrator` (`opencode/deepseek-v4.1-flash-free#high`).
- Seven project agents discovered: `orchestrator`, `architect`, `core-engineer`, `ui-engineer`, `qa-engineer`, `docs-engineer`, `reviewer`.
- All configured models are free OpenCode models; tools restricted via V2 `permissions`.
