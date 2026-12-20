# entrez-gui — Execution Plan

## Objective
Deliver a cross-platform Electron + TypeScript desktop GUI for NCBI Entrez Direct tools covering search, summary, fetch, links, history (NCBI WebEnv/query_key and local), XML parsing, and an allowlisted Free Command pipeline mode.

## Stage plan and gates
| Stage | Owner(s) | Deliverables | Gate criteria |
|---|---|---|---|
| 0 — Specification | `architect` | `docs/architecture.md`, `docs/contracts.md`, `docs/acceptance.md` | Complete scope, explicit IPC/security model, testable acceptance criteria and typed contracts for all features |
| 1 — Foundation | `core-engineer` | Electron/TS/Vite/React scaffold, secure main/preload/IPC skeleton, shared types, build/test tooling | Typecheck/lint/unit/build pass; `contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`; no renderer Node access |
| 2 — Core + UI | `core-engineer` + `ui-engineer` (parallel, non-overlapping paths) | Domain backend, command runner, XML/Free Command parsers, history, renderer views and component tests | Fixture/mock unit tests pass; injection vectors rejected; renderer builds against typed preload API |
| 3 — QA | `qa-engineer` | Integration/E2E tests, QA fixtures, `playwright.config.ts`, `docs/qa-report.md` | Traceability matrix complete; suite passes or defects routed to owners and revalidated |
| 4 — Docs + Packaging | `docs-engineer` (+ `core-engineer` for packaging fixes) | `README.md`, user/dev/troubleshooting docs, Linux/macOS/Windows packaging config | Docs match actual scripts/behavior; English-only; packaging config covers all three platforms |
| 5 — Review | `reviewer` | `docs/reviews/review-<stage>-<yyyymmdd>.md` | No open Blocker/High findings; required fixes revalidated by QA and reviewer |
| 6 — Final Validation | `orchestrator` | Final `docs/STATUS.md` entry and validation evidence | Every acceptance criterion verified; full available checks run; `git diff` reviewed |

## Ownership
See `AGENTS.md`. Specification docs are frozen after Stage 0; changes require orchestrator approval and `architect` ownership.

## Failure handling
- Failed gates send a precise defect list (file paths, commands, expected behavior) to the owning agent and re-run validation after fixes.
- If a gate fails twice, the orchestrator records the blocker and reports options to the user.
- QA never modifies product source; reviewer is read-only on source.
