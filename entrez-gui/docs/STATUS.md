# entrez-gui — Stage Status

## Current stage
Stage 2 — Core + UI (in progress)

## Gate log
| Stage | Status | Owner(s) | Evidence | Next action |
|---|---|---|---|---|
| 0 — Specification | PASS | `architect` | `docs/architecture.md`, `docs/contracts.md`, `docs/acceptance.md`, `docs/adr/**`; validation in `docs/validation/stage0-gate.md`; SPEC-01..03 PASS; consistency defects corrected | Advance to Stage 1 |
| 1 — Foundation | PASS | `core-engineer` | Validation in `docs/validation/stage1-gate.md`; typecheck/lint/test (11 files, 66 tests)/build pass; SEC-01..07, SEC-10 unit/static evidence; remediation added subframe rejection and window/preload/CSP tests | Advance to Stage 2 |
| 2 — Core + UI | RUNNING | `core-engineer`, `ui-engineer` | Parallel non-overlapping Stage 2 implementation and renderer views/tests | Validate G2 gate |
| 3 — QA | PENDING | `qa-engineer` | — | After Stage 2 PASS |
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

## Configuration baseline
- OpenCode V2 (v2.4.4), project config `opencode.json`.
- Default agent: `orchestrator` (`opencode/deepseek-v4.1-flash-free#high`).
- Seven project agents discovered: `orchestrator`, `architect`, `core-engineer`, `ui-engineer`, `qa-engineer`, `docs-engineer`, `reviewer`.
- All configured models are free OpenCode models; tools restricted via V2 `permissions`.
- Permission fix: `core-engineer` can edit `resources/**` to match ownership in `AGENTS.md`.
