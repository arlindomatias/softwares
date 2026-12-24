# entrez-gui

Electron + TypeScript GUI for NCBI Entrez Direct. Structure: none (a tool, not a data analysis).
Read `AGENTS.md` (rules, ownership, frozen docs) and `docs/STATUS.md` (full records) first.
Folder of `arlindomatias/softwares` since 2026-12-24, imported with its history from `arlindomatias/entrez-gui`. That repository was deleted on the same day, with its pull requests, the tag `v0.1.0` and the branch `ci-macos-windows`. Pull requests 6 to 14 are in `arlindomatias/projects`.

## How to run
- `npm ci`, then `npm run dev` (hot reload). Node.js 22.12 or later.
- Built app: `npm start` (builds, then opens it). No installers (ADR-009).
- Checks: `npm run typecheck`, `npm run lint`, `npm test`, `npm run test:integration`, `npm run build`, then `npm run test:e2e`.
- CI: `.github/workflows/entrez-gui.yml` at the root of `softwares`.

## Done (2026-12-19)
- Pull request 6: tests and docs aligned with Entrez Direct 27; CI added; output cap applied only to the final pipeline stage; `EMAIL` passed to the tools; uncaught pipe error fixed; history sessions and `xtract` fixed after a live NCBI test.
- Pull request 7: Electron 34 -> 45 and toolchain upgrade; production `npm audit` findings 2 -> 0; hidden window on Wayland fixed; `npm run dev` fixed; flaky settings E2E test fixed.

## Done (2026-12-20)
- Pull requests 8 to 14 of `projects`: search through `nquire`, process-tree kill, small view fixes, handlers split, database picker.
- Extraction to this repository, installers removed (ADR-009), README rewritten. Backup of `projects` from before the extraction: `~/github-backups/entrez-gui-20261220/`.
- Pull request 1 of this repository: titles in search results for seven more databases.
- Published as its own public repository, since deleted. The old folder left `projects` in its pull request 15.

## Done (2026-12-21)
- Titles in search results for 14 more databases. Only `snp`, `dbvar`, and `genome` have none (reasons in `docs/STATUS.md`).
- Version 0.1.0 tagged (`v0.1.0`, source only, Linux only); Stage 6 closed, LIVE-01..05 passed.
- Latest results: 446 unit, 87 integration, and 30 E2E tests pass.

## Decisions and pitfalls
- Search uses `nquire` (ESearch) plus `esummary` (ADR-008): `efetch -format uid` sorts IDs numerically, which breaks sort order. `nquire` is internal; Free Command rejects it.
- `epost` ignores date filters, so history sessions for PubMed results above 9,999 use `esearch | efetch -format uid | epost`; smaller ones come from the `nquire` request.
- `xtract` rejects the sockets Node uses for stdio; stages feeding it use an OS pipe (`src/core/runner/osPipe.ts`).
- IPC handlers live in `src/main/handlers/`, one file per group; shared state goes in the per-registration context (`context.ts`), never at module level.
- Stages run as process groups; end them through the runner, never with `child.kill` alone, or Entrez Direct's child processes survive (`src/core/runner/processGroups.ts`).
- On native Wayland a hidden window never fires `ready-to-show`; `did-finish-load` is the fallback.
- The dev server adds a CSP nonce; builds must keep the strict policy.
- `elink` results for several IDs come back as one combined list, with no source ID.

## Pending
None. Linux is the only supported system for now (owner's decision, 2026-12-21); the paused macOS and Windows work is described in `docs/STATUS.md`.
