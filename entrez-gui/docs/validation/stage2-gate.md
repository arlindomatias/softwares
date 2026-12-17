# Stage 2 Gate Validation

- Date: 2026-12-17
- Gate: G2 — Core + UI
- Owners: `core-engineer`, `ui-engineer`
- Validator: `orchestrator`

## Files inspected
- `AGENTS.md`, `docs/PLAN.md`
- `docs/architecture.md`, `docs/contracts.md`, `docs/acceptance.md`
- `docs/adr/001-windows-script-wrappers.md`, `docs/adr/002-explicit-pipeline-runner.md`, `docs/adr/003-free-command-grammar.md`, `docs/adr/004-safe-storage-secrets.md`, `docs/adr/005-custom-protocol-csp.md`, `docs/adr/006-edirect-flag-adapter.md`, `docs/adr/007-result-cache-for-export.md`
- `src/shared/domain.ts`, `src/shared/schemas.ts`, `src/shared/app.ts`, `src/shared/errors.ts`, `src/shared/ipc.ts`, `src/shared/api.ts`, `src/shared/limits.ts`
- `src/core/commands/builders.ts`, `src/core/freeCommand/parser.ts`, `src/core/freeCommand/validate.ts`, `src/core/redaction.ts`, `src/core/discovery/binaryDiscovery.ts`, `src/core/runner/realRunner.ts`, `src/core/runner/types.ts`, `src/core/parser/xml.ts`, `src/core/cache/resultCache.ts`, `src/core/history/localHistoryStore.ts`, `src/core/export/formatExport.ts`, `src/core/ipc/validate.ts`
- `src/main/handlers.ts`, `src/main/routes.ts`, `src/main/ipc.ts`, `src/main/window.ts`, `src/main/services/secretsService.ts`, `src/main/services/settingsService.ts`, `src/main/adapters/fs.ts`
- `src/preload/index.ts`
- `src/renderer/views/SearchView.tsx`, `SummaryView.tsx`, `FetchView.tsx`, `LinksView.tsx`, `HistoryView.tsx`, `FreeCommandView.tsx`, `SettingsView.tsx`
- `src/renderer/components/**`, `src/renderer/hooks/**`, `src/renderer/stores/**`, `src/renderer/lib/**`
- `tests/unit/core/**` (28 test files), `tests/unit/renderer/**` (8 test files)
- `tests/fixtures/core/**` including `free-command.injection.txt`, `elinks.success.xml`, `elink.success.xml`, `esearch.history.xml`, `efetch.*`, `xml.*`, `runner.*`, `settings.*`, `help/*.help.txt`

## Approved frozen-document amendment (2026-12-17)
Frozen specification documents were changed only by `architect`, with explicit orchestrator approval, for two narrow contradictions found during G2 validation:
1. SEC-09: installed Electron exposes synchronous `safeStorage.encryptString` / `decryptString` (no `encryptStringAsync` / `decryptStringAsync`). `docs/adr/004-safe-storage-secrets.md`, `docs/architecture.md`, `docs/contracts.md`, and `docs/acceptance.md` now state that the main-process `SecretsBackend` keeps async `Promise`-based methods wrapping the synchronous Electron calls, with encrypted `secrets.bin` only and memory-only `persisted: false` fallback (no plaintext file).
2. LINKS-02: `LinkMode` now includes `available` (`docs/contracts.md`, `docs/architecture.md` section 7.4, `docs/acceptance.md`). Mode `available` runs `elinks -db <db>` without IDs/WebEnv/query_key, populates `availableTargets`, and leaves `groups` empty; elink modes keep requiring IDs or WebEnv+query_key and leave `availableTargets` empty; mode `target` still requires `targetDb` (`VALIDATION_ERROR` when missing).

`sha256sum -c` against the post-amendment frozen baseline passed for all frozen docs (`docs/architecture.md`, `docs/contracts.md`, `docs/acceptance.md`, `docs/PLAN.md`, `docs/adr/*.md`), confirming no unapproved frozen-doc edits.

## Ownership and overlap check
- Core-owned changes: `src/shared/**`, `src/core/**`, `src/main/**`, `tests/unit/core/**`, `tests/fixtures/core/**`.
- UI-owned changes: `src/renderer/**`, `tests/unit/renderer/**`.
- No overlapping edits between `core-engineer` and `ui-engineer`; renderer static scan shows only `window.entrezGui` bridge usage and no `node:*`, `electron`, `src/core`, inline styles, `<style>`, `dangerouslySetInnerHTML`, `innerHTML`, or `eval` (the only grep match is an explanatory comment in `XmlTreeView.tsx`).
- Unrelated parent-repo `../count_atoms.py` deletion was not touched.

## Commands run (independent orchestrator validation)
- `npm run typecheck` -> exit 0 (`tsc --noEmit -p tsconfig.node.json && tsc --noEmit -p tsconfig.web.json`)
- `npm run lint` -> exit 0 (`eslint .`; only pre-existing Node `MODULE_TYPELESS_PACKAGE_JSON` warning for `eslint.config.js`)
- `npm test` -> exit 0
  - `Test Files  36 passed (36)`
  - `Tests  276 passed (276)` (core: 28 files / 204 tests; renderer: 8 files / 72 tests)
- `npm run build` -> exit 0
  - `out/main/index.js` 135.02 kB, `out/preload/index.js` 4.24 kB, `out/renderer/index.html` + assets (493.56 kB JS, 15.69 kB CSS)
- `sha256sum -c /tmp/opencode/frozen-baseline-stage2.sha256` -> all OK
- Renderer static scan (`grep` for inline styles/Node/Electron/core/innerHTML/eval) -> clean

## Results

### Cross-cutting
- G2 implementation scope: PASS — domain modules, command builders, runner, XML mappers, Free Command parser, history, settings, secrets, export, IPC handlers, and all seven React views implemented.
- Automated tests offline: PASS at G2 for unit/integration (`ENTREZ_LIVE_TEST` unset, no network); E2E offline suite owned by Stage 3.

### Security
- SEC-08: PASS — sentinel API key/email redaction test in `handlers.test.ts`, progress-error redaction in `handlers.exec.test.ts`; E2E log-scan deferred to G3.
- SEC-09: PASS — `secrets.test.ts` covers encrypted `secrets.bin` via `safeStorage` test double, no plaintext content, memory-only `persisted: false` when backend unavailable, main-only `getSecretValues()`, per amended criterion.
- SEC-11: PASS — export handler writes only the dialog-returned path, sanitizes traversal `defaultFilename` to base name, rejects cancel with `EXPORT_CANCELLED`.
- SEC-12: PASS at component/unit level — `fetch.test.tsx` and `search.test.tsx` render script-like XML/query translations as inert text with no `<script>` element and no `window.__pwned`; full packaged E2E XSS fixture deferred to G3.
- SEC-13: PASS — `handlers.diagnostics.test.ts` asserts redacted home paths, no PATH/env dump, and no full environment serialization.

### Execution
- EXEC-01: PASS — `binaryDiscovery.test.ts` verifies precedence `configuredPath` -> `configuredDirectory` -> `edirectHome` -> `path` with usable candidates in all sources and records `source`.
- EXEC-02: PASS — invalid `binaryPath` fails closed with `BINARY_NOT_FOUND`/`BINARY_NOT_EXECUTABLE` and no fallback.
- EXEC-03: PASS — Windows candidate order `.exe`, `.cmd`, `.bat`; `xtract` is `.exe` only.
- EXEC-04: PASS — `realRunner.test.ts` verifies fixed ComSpec argv adapter for `.cmd` with `shell: false`; handler tests reject `& % ! ^` tokens before spawn.
- EXEC-05: PASS — `binaryDiscovery.test.ts` resolves executable script with shebang directly and reports missing execute bit; `handlers.exec.test.ts` verifies configured non-executable Unix script yields `BINARY_NOT_EXECUTABLE` with Settings hint and runner is never invoked.
- EXEC-06: PASS — `runner.test.ts` / `realRunner.test.ts` spy on spawn shows `argv: string[]` and `shell: false`.
- EXEC-07: PASS — `handlers.test.ts` verifies `NCBI_API_KEY`/`NCBI_EMAIL` only in child env overlay and redacted from stdout/stderr.
- EXEC-08: PASS — `realRunner.test.ts` 3-stage pipe delivers stage stdout to next stdin with final stdout matching and stage indices in stderr.
- EXEC-09: PASS at G2 level — handler maps cancellation to `CANCELLED` with progress error; renderer cancel test targets the running request ID; E2E kill-timing evidence deferred to G3.
- EXEC-10: PASS at G2 level — handler maps timeout to `TIMEOUT` with progress error; `runner.test.ts` verifies timeout marks and kills the process; E2E deferred to G3.
- EXEC-11: PASS — `realRunner.test.ts` output cap kills pipeline and marks truncation; handler maps `OUTPUT_LIMIT_EXCEEDED` with truncation flags.
- EXEC-12: PASS — handler tests map exit 3 -> `COMMAND_FAILED`, signal -> `COMMAND_TERMINATED`, `ENOENT` -> `BINARY_NOT_FOUND`, `EACCES`/`ENOEXEC` -> `BINARY_NOT_EXECUTABLE`.
- EXEC-13: PASS at G2 level — partial stdout preserved with truncation flags and stage outcomes on failure; renderer shows error banner, not success; E2E deferred to G3.
- EXEC-14: PASS — `COMMAND_FAILED` fixture executes once (no automatic retry); `ErrorBanner` only offers Retry when `retryable: true`.
- EXEC-15: PASS — `handlers.diagnostics.test.ts` lists all seven tools with `source`, `kind`, usability, redacted path, and Settings-hinted issues when binaries are missing.

### Free Command
- FREE-01: PASS — executable allowlist rejects unknown name, absolute/relative path, drive letter, quoted executable, and env-ref vectors with `UNKNOWN_EXECUTABLE` mapped to `FORBIDDEN_EXECUTABLE`.
- FREE-02: PASS — single unquoted pipe only; `||`, `&&`, leading/trailing/empty pipes, and quoted pipes rejected.
- FREE-03: PASS — `free-command.injection.txt` expanded and every fixture vector rejected with `FreeCommandValidationError` and positional details; handler normalization to `INVALID_FREE_COMMAND` asserted.
- FREE-04: PASS — lexer tests cover single/double quote grouping, escaped quote/backslash in double quotes, backslash rejection in single quotes/bare tokens, and unbalanced quotes with position/column.
- FREE-05: PASS — tests cover >4096 chars, >8 stages, >64 tokens/stage, and >512 chars/token with positional errors.
- FREE-06: PASS — per-tool option allowlist and all always-forbidden options (`-input`, `-transform`, `-output`, `-save`, `-split-by-*`, `-script`, `-exec`, URL flags) rejected with `FORBIDDEN_OPTION`.
- FREE-07: PASS — `handlers.free.test.ts` dry-run preview spawns zero processes.
- FREE-08: PASS — real run returns the same preview and executes the displayed argv.
- FREE-09: PASS at G2 level — handler 2- and 3-stage fixture pipelines plus `realRunner` 3-stage plumbing; E2E deferred to G3.
- FREE-10: PASS — invalid inputs report zero-based position, one-based column, reason, and optional token/option.

### Feature data flows
- SEARCH-01: PASS — `handlers.test.ts` and parser tests verify count, retstart/retmax, IDs, and query translation from `esearch.success.xml`.
- SEARCH-02: PASS — `handlers.test.ts` verifies WebEnv/query_key and one NCBI history entry from `esearch.history.xml`.
- SEARCH-03: PASS — exit-0 upstream error fixture yields `UPSTREAM_ERROR` and never a successful empty result.
- SUMMARY-01: PASS — `esummary.success.xml` yields UID-keyed rows, repeated Author fields as arrays, unknown element preserved.
- SUMMARY-02: PASS — builder tests cover IDs and WebEnv/query_key argv; schema rejects missing both.
- FETCH-01: PASS — PubMed XML maps title, authors, PMID, and abstract into records.
- FETCH-02: PASS — GenBank/FASTA fixtures produce raw parser views with record counts and preserve raw stdout.
- FETCH-03: PASS — unknown-root XML returns generic tree output with warnings.
- FETCH-04: PASS — all 11 exact contract `FetchFormat` literals map to adjacent `-format <value>` argv; schema accepts all valid values and rejects unknown format.
- LINKS-01: PASS — `elink.success.xml` produces `LinkGroup[]` with source/target databases and UID pairs.
- LINKS-02: PASS — mode `available` uses `elinks -db <db>` with db-only payload, populates `availableTargets` (`pmc`, `protein`) and empty `groups`; elink modes populate groups and empty `availableTargets`; target mode missing `targetDb` fails schema validation (`VALIDATION_ERROR` mapping covered by IPC validation tests).
- HISTORY-01: PASS — `epost` sends newline-delimited IDs on stdin, `-db` in argv, yields WebEnv/query_key/count plus history entry.
- HISTORY-02: PASS — handler integration test reuses search WebEnv/query_key in summary/fetch/links without IDs, asserting `-WebEnv`/`-query_key` argv and no `-id`.
- HISTORY-03: PASS at G2 level — history store tests cover save/list/touch/getRaw/delete/clear; handler tests cover save/list/delete with raw snapshot removal; renderer tests cover recall/reuse/delete/export/import; E2E deferred to G3.
- HISTORY-04: PASS — `settings.v0.json` migration, `settings.v1.json` unchanged, `settings.future.json` -> `SCHEMA_UNSUPPORTED`, import rejection and export exclusion tested.
- PARSER-01: PASS — every `ParserSchema` hint yields matching schema name.
- PARSER-02: PASS — node/depth/column/row/cell caps enforced with truncation warnings.
- PARSER-03: PASS — malformed XML returns `INVALID_XML`; entity-attack document never resolves entities and fails safely.
- EXPORT-01: PASS at G2 level — handler golden-style txt/xml/csv/tsv/json content verified; QA-owned golden fixture files and E2E export verification scheduled in G3.
- EXPORT-02: PASS — cancellation returns `EXPORT_CANCELLED`; traversal filename sanitized; secrets and request internals absent from exports.
- SETTINGS-01: PASS — defaults load, update validates and emits `settings:changed`, reset restores defaults, invalid update -> `VALIDATION_ERROR`, export excludes secrets.
- UI-01: PASS — renderer tests render tables, tree, raw view, progress events (`LoadingBlock` message/percent and `<progress value=42>`), normalized errors, and available-mode targets from typed bridge props.

### Cross-platform and failure modes
- PLAT-04: PASS at G2 level — missing-binary handler returns `BINARY_NOT_FOUND` with tool, checked sources, and Settings hint; E2E Settings action deferred to G3.
- PLAT-05: PASS — non-executable Unix script fails as `BINARY_NOT_EXECUTABLE` with hint; no interpreter fallback.
- PLAT-06: PASS — `flagAdapter.test.ts` verifies every builder flag and allowlisted Free Command option appears in the matching pinned `help/*.help.txt`; unknown/forbidden options fail closed.
- PLAT-07: PASS — handler maps upstream rate-limit stdout to `RATE_LIMITED` (`parse`, `retryable: false`) and network-resolution stdout to `NETWORK_ERROR` (`parse`, `retryable: true`), emitting progress error and no success.

## Gate decision
PASS

## Next action
Advance to Stage 3 — QA (`qa-engineer`): `playwright.config.ts`, offline fake binaries/scenarios/golden exports, `tests/integration/**`, `tests/e2e/**`, traceability matrix, `docs/qa-report.md`, and E2E evidence for deferred items (SEC-08/SEC-12, EXEC-09/10/13, FREE-09, HISTORY-02/03, EXPORT-01, PLAT-04, available-mode `elinks` flow).
