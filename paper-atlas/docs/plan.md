# Plan

## Decisions (2026-12-22)

| Topic | Choice |
|---|---|
| Form | Local web app, UI in English by default, Brazilian Portuguese optional |
| Server | Node 24 runs the TypeScript directly. Hono, bound to 127.0.0.1:4317 |
| Database | `node:sqlite`, one file, rollback journal so no `-wal` file reaches the cloud folder |
| PDFs | Stored as BLOBs in the database, in their own table |
| Library location | `~/.config/paper-atlas/config.json`, `PAPER_ATLAS_DB` overrides it |
| Client | React and Vite, plain CSS, no router or state library |
| Portable version | Node single executable, built by `scripts/package.mjs`. Not in git |
| In git | Only `data/example.sqlite`, with open access articles |
| Agents | Sonnet, medium effort, at most 3 in parallel |

## Stages

| Stage | Owner | Roadmap items |
|---|---|---|
| 1. Contracts, schema, setup | orchestrator | 0, 1 |
| 2a. Pure functions | lib agent | 3, 7, 8 |
| 2b. Server | server agent | 1, 3, 4, 5, 6, 8 |
| 2c. Interface | client agent | 2 to 8 |
| 3. Integration, example library, visual QA | orchestrator | all |
