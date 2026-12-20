# entrez-gui — Agent Instructions

## Project
Cross-platform Electron + TypeScript desktop GUI for NCBI Entrez Direct command-line tools. Broad scope: search (`esearch`), summary (`esummary`), fetch (`efetch`), links (`elink`/`elinks`), history (`epost` + WebEnv/query_key + local history), XML parsing, and a safe Free Command pipeline mode.

## Non-negotiable rules
- Everything in this repository is written in English: code, comments, identifiers, docs, tests, fixtures, commit messages, and agent reports.
- Use only free OpenCode models listed in the agent definitions. Do not switch to paid providers/models.
- The `orchestrator` is the only primary agent. It delegates to specialist subagents and validates every stage gate before advancing.
- Do not skip stage gates. Evidence required: files inspected, commands run, results recorded in `docs/STATUS.md`.
- Never use `shell: true` or string-interpolated commands for Entrez Direct execution. Use argument arrays and an allowlist.
- Electron security baseline: `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`; typed preload bridge only; validate every IPC payload in the main process.
- Automated tests must not require live NCBI network access. Use fixtures/mocks; live smoke tests are opt-in via environment variables.
- Never commit secrets, API keys, or personal data. Do not log environment dumps.

## Ownership
- `orchestrator`: `docs/archive/PLAN.md`, `docs/STATUS.md`, `docs/archive/validation/**`.
- `architect`: `docs/architecture.md`, `docs/contracts.md`, `docs/acceptance.md`, `docs/adr/**`.
- `core-engineer`: `package.json`, build/TS config, `src/main/**`, `src/preload/**`, `src/shared/**`, `src/core/**`, `tests/unit/core/**`, `tests/fixtures/core/**`.
- `ui-engineer`: `src/renderer/**`, `tests/unit/renderer/**`.
- `qa-engineer`: `tests/e2e/**`, `tests/integration/**`, `tests/fixtures/qa/**`, `playwright.config.ts`, `docs/qa-report.md`.
- `docs-engineer`: `README.md`, `docs/user-guide.md`, `docs/development.md`, `docs/troubleshooting.md`.
- `reviewer`: read-only on product code; may write `docs/archive/reviews/**`.
- `docs/architecture.md`, `docs/contracts.md`, and `docs/acceptance.md` are frozen after the spec gate; changes require orchestrator approval and `architect` ownership.
