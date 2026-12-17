# entrez-gui — Stage Status

## Current stage
Stage 3 — QA (PASS); ready for Stage 4 — Docs + Packaging

## Gate log
| Stage | Status | Owner(s) | Evidence | Next action |
|---|---|---|---|---|
| 0 — Specification | PASS | `architect` | `docs/architecture.md`, `docs/contracts.md`, `docs/acceptance.md`, `docs/adr/**`; validation in `docs/validation/stage0-gate.md`; SPEC-01..03 PASS; consistency defects corrected | Advance to Stage 1 |
| 1 — Foundation | PASS | `core-engineer` | Validation in `docs/validation/stage1-gate.md`; typecheck/lint/test (11 files, 66 tests)/build pass; SEC-01..07, SEC-10 unit/static evidence; remediation added subframe rejection and window/preload/CSP tests | Advance to Stage 2 |
| 2 — Core + UI | PASS | `core-engineer`, `ui-engineer` | Validation in `docs/validation/stage2-gate.md`; typecheck/lint/test (36 files, 276 tests)/build pass; frozen docs verified against post-amendment hashes; approved SEC-09 and LINKS-02 clarifications | Advance to Stage 3 |
| 3 — QA | PASS | `qa-engineer` | Validation in `docs/validation/stage3-gate.md`; `docs/qa-report.md` full 78-ID matrix; integration 4 files / 36 tests; E2E 17/17 passed; defects in QA fixtures/tests and modal dialog CSS fixed and revalidated | Advance to Stage 4 |
| 4 — Docs + Packaging | PENDING | `docs-engineer`, `core-engineer` | — | After Stage 3 PASS |
| 5 — Review | PENDING | `reviewer` | — | After Stage 4 PASS |
| 6 — Final Validation | PENDING | `orchestrator` | — | After Stage 5 PASS |

## Stage 0 gate record
- Date: 2026-12-16
- Files inspected: all files listed in `docs/validation/stage0-gate.md`.
- Commands run: file inventory/line counts, English-only scan over `docs/**/*.md`, heading/type greps (`BinarySource`, `ediRectHome`, `tests/unit/main`), `opencode debug agents` earlier for configuration baseline.
- Results: SPEC-01 PASS, SPEC-02 PASS, SPEC-03 PASS; scope and security baseline PASS.
- Gate decision: PASS (`docs/validation/stage0-gate.md`)
- Next action: Stage 1 (`core-engineer`).

## Stage 1 gate record
- Date: 2026-12-16
- Files inspected: see `docs/validation/stage1-gate.md`.
- Commands run: `npm run typecheck` -> 0; `npm run lint` -> 0; `npm test` -> 11 files / 66 tests passed; `npm run build` -> 0 (`out/main/index.js`, `out/preload/index.js`, `out/renderer/index.html`); `git status --short`.
- Results: SEC-01..07 PASS, SEC-10 PASS, TEST-01 PASS; frozen docs untouched; renderer has no Node/Electron/core imports.
- Gate decision: PASS (`docs/validation/stage1-gate.md`)
- Next action: Stage 2 (`core-engineer` and `ui-engineer`, parallel, non-overlapping paths).

## Stage 2 gate record
- Date: 2026-12-17
- Files inspected: see `docs/validation/stage2-gate.md`.
- Commands run: `npm run typecheck` -> 0; `npm run lint` -> 0 (Node module-type warning only); `npm test` -> 36 files / 276 tests passed (core 28/204, renderer 8/72); `npm run build` -> 0 (`out/main/index.js`, `out/preload/index.js`, `out/renderer/index.html` + assets); `sha256sum -c /tmp/opencode/frozen-baseline-stage2.sha256` -> all OK; renderer static scan clean.
- Results: G2 implementation complete; SEC-08..13, EXEC-01..15, FREE-01..10, FEATURE (SEARCH/SUMMARY/FETCH/LINKS/HISTORY/PARSER/EXPORT/SETTINGS/UI-01), PLAT-04..07 PASS with unit/integration/component evidence; E2E-dependent evidence explicitly deferred to Stage 3. Approved frozen-doc amendment applied by `architect` for SEC-09 synchronous `safeStorage` wrapper semantics and LINKS-02 additive `available` (`elinks`) mode; post-amendment hashes verified.
- Gate decision: PASS (`docs/validation/stage2-gate.md`)
- Next action: Stage 3 — QA (`qa-engineer`).

## Stage 3 gate record
- Date: 2026-12-17
- Files inspected: see `docs/validation/stage3-gate.md`.
- Commands run: `npm run typecheck` -> 0; `npm run lint` -> 0 (Node module-type warning only); `npm test` -> 36 files / 276 tests passed; `npx vitest run --config tests/integration/vitest.config.ts` -> 4 files / 36 tests passed; `npm run build` -> 0; `npx playwright test` -> 17/17 passed; `sha256sum -c /tmp/opencode/frozen-baseline-stage2.sha256` -> all OK; traceability check confirmed all 78 criterion IDs in `docs/qa-report.md`.
- Results: G3 PASS — `playwright.config.ts`, integration/E2E suites, fake binaries/scenarios/golden exports, and `docs/qa-report.md` complete; E2E-required criteria SEC-08, SEC-11, SEC-12, EXEC-09/10/13/14/15, FREE-07/08/09, HISTORY-02/03, EXPORT-01, PLAT-04, SETTINGS-01 and SEARCH/SUMMARY/FETCH/LINKS flows PASS. Resolved defects: malformed fake XML fixtures (`elink`/`elinks`/`esummary`), Playwright strict-mode selector, fake `epost` stdin newline capture, and modal dialog overflow at 800x600 (`src/renderer/styles.css`). Packaging (PLAT-01..03) deferred to G4; LIVE-01..05 SKIP (opt-in live smoke not run).
- Gate decision: PASS (`docs/validation/stage3-gate.md`)
- Next action: Stage 4 — Docs + Packaging (`docs-engineer` and `core-engineer`).

## Configuration baseline
- OpenCode V2 (v2.4.4), project config `opencode.json`.
- Default agent: `orchestrator` (`opencode/deepseek-v4.1-flash-free#high`).
- Seven project agents discovered: `orchestrator`, `architect`, `core-engineer`, `ui-engineer`, `qa-engineer`, `docs-engineer`, `reviewer`.
- All configured models are free OpenCode models; tools restricted via V2 `permissions`.
- Permission fix: `core-engineer` can edit `resources/**` to match ownership in `AGENTS.md`.
