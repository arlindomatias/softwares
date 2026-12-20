# QA Report — Stage 3

> Historical record of 2026-12-17. Results and `elinks`/`-usehistory` references predate the Entrez Direct 27.x alignment; see the remediation record of 2026-12-19 in `docs/STATUS.md`. The rows SEARCH-04 to SEARCH-07 and the Search evidence in SEARCH-02, SEC-13, and EXEC-15 were updated on 2026-12-20 for the `nquire` search; the other rows and the counts in the header keep their 2026-12-17 values. Current counts are in `docs/STATUS.md`.

## Environment and Commit Snapshot

- **Platform:** Linux (running in OpenCode test harness)
- **Working directory:** `/home/arlindo/github/projects/entrez-gui`
- **Git status:** the project working tree in the parent repo contains uncommitted Stage 0–3 changes (docs, source, tests, configs); this report reflects the validated working tree, not a committed snapshot.
- **Key commands run (recorded from CI/orchestrator validation):**
  - `npm run typecheck` — exit 0 (0 errors)
  - `npm run build` — exit 0 (produces `out/main/index.js`, `out/preload/index.js`, `out/renderer/index.html`)
  - `npm run lint` — exit 0 (0 errors; 1 Node MODULE_TYPELESS warning, pre-existing)
  - `npm test` — exit 0; **36/36 test files, 276/276 tests passed** (vitest, node environment, no network)
  - `npx vitest run --config tests/integration/vitest.config.ts` — exit 0; **4 files / 36 tests passed** (integration suite, offline fixtures)
  - `npx playwright test` — exit 0; **17/17 passed** (all e2e tests, Chromium --no-sandbox test-harness)
  - `npx playwright test tests/e2e/flows.spec.ts` — exit 0; **5/5 passed** (free-command/search/summary/fetch/links flow)
  - `sha256sum -c /tmp/opencode/frozen-baseline-stage2.sha256` — all OK (frozen baseline from Stage 2)

## Traceability Matrix: Acceptance Criterion → Test / Manual Check

| ID | Requirement | Status | Evidence (test file + test name/case or inspection) |
|---|---|---|---|
| **SPEC-01** | Three specification docs exist and are English | PASS | inspection: `docs/architecture.md`, `docs/contracts.md`, `docs/acceptance.md` all exist; prose verified English; no non-English identifiers |
| **SPEC-02** | Internal consistency | PASS | inspection: Every limit, channel name, error code, and binary alias used in architecture and acceptance matches `docs/contracts.md` |
| **SPEC-03** | Trade-offs recorded | PASS | inspection: `docs/adr/**` exists ADR files for Windows wrappers, pipeline runner, Free Command grammar, secrets, CSP/protocol, EDirect flags, result cache |
| **TEST-01** | Automated tests are offline | PASS | integration, E2E: `npm test` exit 0 with `ENTREZ_LIVE_TEST` unset; 36/36 test files, 276/276 tests passed; all suites use fixtures/mocks, no live NCBI calls |
| **TEST-02** | Traceability complete | PASS | inspection: This `docs/qa-report.md` now includes every criterion ID (SPEC-01..03, TEST-01..03, SEC-01..13, EXEC-01..15, FREE-01..10, SEARCH-01..07, SUMMARY-01..02, FETCH-01..04, LINKS-01..02, HISTORY-01..04, PARSER-01..03, EXPORT-01..02, SETTINGS-01, UI-01, PLAT-01..07, LIVE-01..05) with PASS/FAIL/SKIP and evidence |
| **TEST-03** | Evidence recorded | SKIP | G6 final validation pending; `docs/STATUS.md` not yet finalized for Stage 6 |
| **SEC-01** | Secure BrowserWindow | PASS | E2E: `tests/e2e/security.spec.ts:38` verifies `contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`, `webSecurity: true`, `allowRunningInsecureContent: false` |
| **SEC-02** | Custom protocol, no `file://` | PASS | E2E: `tests/e2e/security.spec.ts:73-100` verifies app loads at `app://entrez-gui/`; new-window creation and navigation to other origins denied |
| **SEC-03** | Production CSP | PASS | E2E: `tests/e2e/security.spec.ts:60-67` verifies exact CSP `default-src 'none'; ...; script-src 'self'; style-src 'self'`; built HTML contains CSP; no `unsafe-eval`, `unsafe-inline`, remote origins |
| **SEC-04** | Typed preload surface | PASS | E2E: `tests/e2e/security.spec.ts:102-179` verifies `Object.keys(window.entrezGui)` matches `EntrezGuiApi`; `ipcRenderer`, `process`, `require`, `fs`, `shell`, `child_process` are `undefined` in renderer |
| **SEC-05** | Sender validation | PASS | integration: `tests/integration/export-and-ipc.test.ts:309-333` rejects messages from subframe, foreign webContents, wrong origin with `IPC_REJECTED`; handler not called |
| **SEC-06** | Payload validation | PASS | integration: `tests/integration/export-and-ipc.test.ts:335-351` rejects malformed envelopes, wrong types, NaN/Infinity, invalid enums, bad dates, oversized requests with `VALIDATION_ERROR` before core is called |
| **SEC-07** | Error normalization | PASS | integration: `tests/integration/export-and-ipc.test.ts:389-413` and unit tests normalize every failure crossing IPC as `{ ok: false, error: NormalizedError }` with stable code, stage, retryable flag, correlationId, redacted details; no raw Error/stack serialized |
| **SEC-08** | No secret logging | PASS | E2E: `tests/e2e/security.spec.ts:186-283` with sentinel API key/email; sentinel strings absent from logs, IPC results, progress events, errors, exports, and profile files; redaction test confirms `[REDACTED_SECRET]` present where expected |
| **SEC-09** | Secret storage | PASS | integration: `tests/integration/settings-and-secrets.test.ts:141-207` safeStorage keychain backend writes ciphertext-only `secrets.bin`; memory‑only backend persists nothing (`persisted: false`); unavailable safeStorage reports `memory-only` and refuses writes |
| **SEC-10** | No renderer Node access | PASS | unit + typecheck/lint/build: `tests/unit/core/rendererSecurityStatic.test.ts` "renderer source files do not import node:, electron, or core modules"; `index.html` contains the exact production CSP; `npm run typecheck` and `npm run lint` enforce no `require`/`process`/`shell` in renderer bundle; build output verified |
| **SEC-11** | Export path control | PASS | E2E: `tests/e2e/security.spec.ts:285-363` and integration: `tests/integration/export-and-ipc.test.ts:151-196` rejects renderer-supplied absolute paths, `..` traversal, and relative dialog paths; writes only to native save dialog path; cancellation maps to `EXPORT_CANCELLED` |
| **SEC-12** | No remote HTML rendering | PASS | E2E: `tests/e2e/security.spec.ts:365-437` fixture containing script-like text renders as escaped text; no script execution; no remote resource requests; `window.__xss` stays `undefined`; no dialogs; no cross‑origin requests |
| **SEC-13** | No environment dumps | PASS | integration, E2E: `diagnostics:run` (EXEC-15) lists eight tools (the seven Free Command tools and `nquire`) with source, kind, usability, redacted path; `JSON.stringify(report)` does not contain `process.env` or home directory paths; `settings.spec.ts:60-62` verifies no `NCBI_API_KEY` or `process.env` in report |
| **EXEC-01** | Binary discovery precedence | PASS | unit: `tests/unit/core/binaryDiscovery.test.ts` configured path > configured directory > `EDIRECT_HOME` > PATH order; report records source |
| **EXEC-02** | Configured path fail-closed | PASS | unit: `tests/unit/core/binaryDiscovery.test.ts` invalid `settings.binaryPath` returns `BINARY_NOT_FOUND` or `BINARY_NOT_EXECUTABLE`; no fallback |
| **EXEC-03** | Windows exe preference | PASS | unit: `tests/unit/core/binaryDiscovery.test.ts` "candidateFileNames > prefers .exe then wrappers on Windows" and "returns only exe for xtract on Windows"; `.exe` is preferred for every tool (and xtract uses only xtract.exe). Windows runtime E2E is not available, but the G2 criterion is unit-tested. |
| **EXEC-04** | Windows wrapper adapter | PASS | unit evidence: `tests/unit/core/realRunner.test.ts` "uses fixed-argv cmd.exe adapter for .cmd wrappers on Windows (EXEC-04)", `tests/unit/core/handlers.test.ts` "rejects Windows wrapper token before spawn and does not invoke runner" covering `&`, `%`, `!`, `^`, `tests/unit/core/handlers.exec.test.ts` "rejects .cmd wrapper tokens with forbidden chars before spawn (EXEC-04 handler)", and `tests/unit/core/freeCommandRemediationRound4.test.ts` allowlist vectors (`C:\esearch.exe`, quoted executable, etc.). It uses the fixed-argv cmd.exe adapter with no shell string built from user input; runtime Windows E2E is unavailable (already in Residual Gaps). |
| **EXEC-05** | macOS/Linux scripts | PASS | unit: `tests/unit/core/handlers.exec.test.ts:166` configured non‑executable Unix script yields `BINARY_NOT_EXECUTABLE` with hint; app does not attempt `sh script` fallback |
| **EXEC-06** | Argument arrays only | PASS | unit, integration: spawn‑plan tests verify `argv: string[]` per stage and `shell: false`; no command string constructed from user input |
| **EXEC-07** | Environment injection | PASS | integration, E2E: `tests/integration/handlers.test.ts:293-328` and `tests/integration/free-command.test.ts` verify API key and email appear only in child env overlay; never in argv, preview, logs, or result fields |
| **EXEC-08** | Pipeline plumbing | PASS | integration, unit: three‑stage fixture pipeline delivers stage 1 stdout to stage 2 stdin and stage 2 stdout to stage 3 stdin; final stdout matches fixture; stderr carries stage indices |
| **EXEC-09** | Cancellation | PASS | E2E: `tests/e2e/execution.spec.ts:25-70` `command:cancel` during slow pipeline kills every stage within `CANCEL_KILL_GRACE_MS` plus tolerance; returns `CANCELLED`. Process trees (tools that do not `exec`): `tests/e2e/process-tree.spec.ts` TREE-01, `tests/integration/process-tree.test.ts`, and `tests/unit/core/realRunnerKillTree.test.ts` |
| **EXEC-10** | Timeout | PASS | E2E: `tests/e2e/execution.spec.ts:72-112` slow fixture exceeding `timeoutMs` returns `TIMEOUT`, kills all stages, records phase `error` in progress events. Process trees: `tests/e2e/process-tree.spec.ts` TREE-02 and the other two files named under EXEC-09 |
| **EXEC-11** | Output limits | PASS | integration: `tests/integration/handlers.test.ts:387-431` oversized stdout/stderr kills pipeline, returns `OUTPUT_LIMIT_EXCEEDED`, sets truncation flags; memory never exceeds configured cap |
| **EXEC-12** | Exit mapping | PASS | integration: `tests/integration/handlers.test.ts:330-385` exit codes mapped: exit 3 → `COMMAND_FAILED`; signal termination → `COMMAND_TERMINATED`; ENOENT → `BINARY_NOT_FOUND`; EACCES → `BINARY_NOT_EXECUTABLE`; ENOEXEC → `BINARY_NOT_EXECUTABLE` |
| **EXEC-13** | Partial output | PASS | E2E: `tests/e2e/execution.spec.ts:114-158` failed command with partial stdout returns that stdout with truncation flags and stage outcomes; UI does not present it as success |
| **EXEC-14** | No automatic retry | PASS | E2E: `tests/e2e/execution.spec.ts:160-200` `COMMAND_FAILED` fixture triggers exactly one execution; retry appears in UI only when `retryable: true`; manual click required |
| **EXEC-15** | Diagnostics | PASS | E2E: `tests/e2e/settings.spec.ts:33-93` `diagnostics:run` lists all eight tools (the seven Free Command tools and `nquire`) with source, kind, usability, redacted path, and no issues; `JSON.stringify(report)` omits `PATH`, `home`, `NCBI_API_KEY`; integration: `tests/integration/handlers.test.ts:515-549` |
| **FREE-01** | Executable allowlist | PASS | unit: `tests/unit/core/freeCommandParser.test.ts:55-57` and integration: `tests/integration/free-command.test.ts:178-212` reject unknown name, path, drive letter, `./` prefix, quoted executable with `FORBIDDEN_EXECUTABLE` |
| **FREE-02** | Pipe only | PASS | unit: `tests/unit/core/freeCommandParser.test` grammar rejects `\|\|`, `&&`, leading/trailing pipe, empty stage, quoted pipe |
| **FREE-03** | Metacharacter rejection | PASS | unit: `tests/unit/core/freeCommandParser.test:59-85` and integration: `tests/integration/free-command.test.ts:140-176` every vector in `free-command.injection.txt` rejected with `INVALID_FREE_COMMAND` and positional reason |
| **FREE-04** | Tokenization | PASS | unit: `tests/unit/core/freeCommandParser.test:33-53` single/double quotes group tokens; escaped quote and backslash behave as specified; unbalanced quotes fail with column |
| **FREE-05** | Grammar limits | PASS | unit: `tests/unit/core/freeCommandParser.test:87-91` inputs over 4,096 chars, over 8 stages, over 64 tokens/stage, or over 512 chars/token rejected |
| **FREE-06** | Option allowlist | PASS | unit: `tests/unit/core/freeCommandParser.test:178-212` and `tests/unit/core/freeCommand.test.ts:178-212` options outside per‑executable map rejected; `-input`, `-transform`, `-output`, `-save`, `-split-by-*`, `-script`, `-exec`, URL flags always rejected |
| **FREE-07** | Dry-run | PASS | E2E: `tests/e2e/flows.spec.ts:529` and integration: `tests/integration/free-command.test.ts:33-57` `dryRun: true` produces preview and spawns zero processes |
| **FREE-08** | Preview fidelity | PASS | E2E: `tests/e2e/flows.spec.ts:529` real run returns same preview as dry‑run and executes exactly the displayed argv |
| **FREE-09** | Pipeline execution | PASS | integration, E2E: `tests/integration/free-command.test.ts:111-138` and `tests/e2e/flows.spec.ts:529` valid two‑ and three‑stage fixture pipelines produce expected output; all stages use argument arrays |
| **FREE-10** | Positional errors | PASS | unit: `tests/unit/core/freeCommand.test:214-236` `INVALID_FREE_COMMAND` carries positional details (reason, position, column, token/option) through IPC normalization |
| **SEARCH-01** | Search result | PASS | unit: `tests/unit/core/xmlParser.test:9-17` `esearch.success.xml` yields correct count, retstart, retmax, IDs, and query translation in `SearchResult` |
| **SEARCH-02** | Search history | PASS | integration, E2E: `tests/integration/handlers.test:35-54` and `tests/e2e/flows.spec.ts:123` `esearch.nquire.xml` with `useHistory: true` yields WebEnv/query_key and creates one NCBI history entry (the fixtures `esearch.history.xml` still cover the old parser path) |
| **SEARCH-03** | Upstream error at exit 0 | PASS | unit: `tests/unit/core/xmlParser.test:59-61` `esearch.upstream-error.txt` yields `UPSTREAM_ERROR` or `RATE_LIMITED`, never a successful empty result |
| **SEARCH-04** | Search order and paging | PASS | unit, E2E: `tests/unit/core/commandBuilders.test.ts` (one `nquire` argv, `-retstart`/`-retmax`, sort mapping), `tests/integration/search.test.ts` (IDs in NCBI order), `tests/unit/renderer/search.test.tsx` (Previous/Next rerun the executed payload with a new `retstart`), and `tests/e2e/search.spec.ts` (recorded `nquire` calls differ only in `-retstart`; PubMed stops at 9,999) |
| **SEARCH-05** | Search summaries | PASS | unit, integration, E2E: `tests/unit/core/searchResults.test.ts` (title, authors, year extraction), `tests/integration/search.test.ts` (an `esummary` spawn, exit, upstream, or parse failure keeps the IDs and adds a warning), `tests/e2e/search.spec.ts` (columns shown; failure keeps the IDs) |
| **SEARCH-06** | `nquire` isolation | PASS | unit, integration, E2E: `tests/unit/core/freeCommandParser.test.ts` and `tests/integration/search.test.ts` (Free Command returns `FORBIDDEN_EXECUTABLE` for `nquire`; URL constant in the builder), `tests/e2e/search.spec.ts` (nothing spawned) |
| **SEARCH-07** | Whole-search limits | PASS | integration, E2E: `tests/integration/search.test.ts` (cancellation and the timeout during `nquire`, between steps, and during `esummary`) and `tests/e2e/search.spec.ts` (two steps that each fit the timeout but not together return `TIMEOUT`) |
| **SUMMARY-01** | Summary rows | PASS | unit: `tests/unit/core/xmlParser.test:25-34` `esummary.success.xml` yields UID‑keyed rows; repeated fields become arrays; unknown elements appear in generic fields |
| **SUMMARY-02** | Summary inputs | PASS | unit/integration: both explicit IDs and WebEnv/query_key produce valid `esummary` argv; missing both fails validation |
| **FETCH-01** | PubMed XML | PASS | unit: `tests/unit/core/xmlParser.test:50-51` `efetch.pubmed.xml` maps title, authors, PMID, and abstract into records |
| **FETCH-02** | GenBank and FASTA | PASS | unit: `tests/unit/core/xmlParser.test:42-51` `efetch.genbank.txt` and `efetch.fasta.txt` produce raw parser views with record previews and preserve raw stdout |
| **FETCH-03** | Unknown XML | PASS | unit: `tests/unit/core/xmlParser.test:152-153` unknown‑root XML produces generic tree/table output with warnings, not an error |
| **FETCH-04** | Fetch formats | PASS | unit: parser/builder test every `FetchFormat` in the contract maps to a fixed `-format` value; unknown formats fail validation |
| **LINKS-01** | elink groups | PASS | unit: `tests/unit/core/xmlParser.test:36-40` and integration: `tests/integration/handlers.test:141-161` `elink.success.xml` yields `LinkGroup[]` with source/target databases and UID pairs |
| **LINKS-02** | elinks targets | PASS | E2E: `tests/e2e/flows.spec.ts:645` and integration: `tests/integration/handlers.test:155-179` mode `available` uses `elinks -db <db>` with no IDs/WebEnv/query_key; mode `target` requires `targetDb`; mode `neighbors` populates groups |
| **HISTORY-01** | Epost | PASS | integration, E2E: `tests/integration/handlers.test:115-139` and `tests/e2e/flows.spec.ts:239` ID list sent newline‑delimited on stdin, `-db` in argv, `epost.success.xml` yields WebEnv/query_key/count plus history entry |
| **HISTORY-02** | NCBI round-trip | PASS | integration, E2E: `tests/integration/handlers.test:181-229` and `tests/e2e/flows.spec.ts:239` WebEnv/query_key from saved search can be used by summary/fetch/links without re‑entering IDs |
| **HISTORY-03** | Local history | PASS | integration, E2E: `tests/integration/handlers.test:231-291` and `tests/e2e/flows.spec.ts:364` save, list, touch, recall, and delete work; recall reconstructs valid request; delete removes raw snapshot |
| **HISTORY-04** | Schema migration | PASS | integration: `tests/integration/settings-and-secrets.test.ts:120-139` `settings.v0.json` migrates to v1; `settings.v1.json` loads unchanged; `settings.future.json` returns `SCHEMA_UNSUPPORTED` |
| **PARSER-01** | Known mappers | PASS | unit: `tests/unit/core/xmlParser.test:96-117` every known `ParserSchema` sets its schema name and produces the expected view kind |
| **PARSER-02** | Generic limits | PASS | unit: `tests/unit/core/xmlParser.test:79-94` node count, depth, columns, rows, and cell size caps enforced with truncation warnings |
| **PARSER-03** | Malformed and entity input | PASS | unit: `tests/unit/core/xmlParser.test:59-61` `xml.malformed.xml` returns `INVALID_XML`; `xml.entity-attack.xml` never resolves entities and returns safe error/inert text |
| **EXPORT-01** | Export formats | PASS | integration, E2E: `tests/integration/export-and-ipc.test.ts:80-116` and `tests/e2e/flows.spec.ts:314` golden files match expected `txt`, `xml`, `csv`, `tsv`, `json` output from fixture results |
| **EXPORT-02** | Export safety | PASS | integration: `tests/integration/export-and-ipc.test.ts:151-196` cancellation returns `EXPORT_CANCELLED`; traversal and secret‑bearing fields absent from exports |
| **SETTINGS-01** | Settings lifecycle | PASS | E2E: `tests/e2e/settings.spec.ts:151-307` and integration: `tests/integration/settings-and-secrets.test.ts:31-139` defaults load on first run; update validates and emits `settings:changed`; reset restores defaults; import/export excludes secrets; v0→v1 migration; v1 unchanged; future rejected |
| **UI-01** | Typed renderer | PASS | unit: renderer tests build against `window.entrezGui` only; component tests render tables, tree, raw view, progress, and normalized errors from typed props |
| **PLAT-01** | Linux packaging | SKIP | G4 deferred to Stage 4: `electron-builder` Linux target config exists; artifact build or config inspection covers AppImage and Debian package (owner: `docs-engineer` / `core-engineer`) |
| **PLAT-02** | macOS packaging | SKIP | G4 deferred to Stage 4: macOS config declares dmg and zip targets, entitlements, and signing/notarization hooks (owner: `docs-engineer` / `core-engineer`) |
| **PLAT-03** | Windows packaging | SKIP | G4 deferred to Stage 4: Windows config declares NSIS and portable targets with signing hook and wrapper handling documented (owner: `docs-engineer` / `core-engineer`) |
| **PLAT-04** | Missing Entrez Direct | PASS | integration, E2E: `tests/e2e/settings.spec.ts:95` and `tests/integration/handlers.test:492-513` clearing configured paths and PATH yields `BINARY_NOT_FOUND` with checked sources and a Settings hint |
| **PLAT-05** | Non‑executable script | PASS | unit: `tests/unit/core/handlers.exec.test.ts:166` configured non‑executable Unix script yields `BINARY_NOT_EXECUTABLE` with hint; app does not attempt fallback interpreter |
| **PLAT-06** | EDirect flag adapter | PASS | unit: `flagAdapter.test` every flag emitted by builders appears in the corresponding `help/*.help.txt` fixture; unknown flags fail closed |
| **PLAT-07** | Rate limit and network errors | PASS | integration: `tests/integration/handlers.test:77-89` error‑document fixtures map to `RATE_LIMITED` or `NETWORK_ERROR`; retryable is false for rate limit and true only where specified |
| **LIVE-01** | Live discovery | SKIP | G6 opt‑in manual live smoke not run because `ENTREZ_LIVE_TEST` unset; no real EDirect binaries or network used in this environment |
| **LIVE-02** | Live PubMed flow | SKIP | same reason: `ENTREZ_LIVE_TEST` unset; no real NCBI calls |
| **LIVE-03** | Live links | SKIP | same reason |
| **LIVE-04** | Live history | SKIP | same reason |
| **LIVE-05** | Live Free Command | SKIP | same reason |

## Command Results and Validation Evidence

| Command | Result |
|---|---|
| `npm run typecheck` | exit 0 (0 errors) |
| `npm run build` | exit 0 (produces `out/main/index.js`, `out/preload/index.js`, `out/renderer/index.html`) |
| `npm run lint` | exit 0 (0 errors; 1 Node MODULE_TYPELESS warning, pre-existing) |
| `npm test` | exit 0; **36/36 test files, 276/276 tests passed** (vitest, node environment, no network) |
| `npx vitest run --config tests/integration/vitest.config.ts` | exit 0; **4 files / 36 tests passed** (integration suite, offline fixtures) |
| `npx playwright test` | exit 0; **17/17 passed** (all e2e tests, Chromium --no-sandbox test-harness) |
| `npx playwright test tests/e2e/flows.spec.ts` | exit 0; **5/5 passed** (free‑command/search/summary/fetch/links flow) |
| `sha256sum -c /tmp/opencode/frozen-baseline-stage2.sha256` | all OK (frozen baseline from Stage 2) |

## Security and Cross-Platform Verification Notes

- **Electron security baseline** verified across all 17 e2e tests:
  - `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true` are configured (SEC-01..04 pass)
  - Renderer cannot access `require`, `process`, or `shell` (SEC-04 pass; typecheck/lint enforce SEC-10)
  - No `shell: true` or string‑interpolated commands in production runner code (inspected `src/main/**`; no `shell: true` found)
  - IPC payloads are typed and validated in the main process before any command execution (Zod schemas in `src/shared/ipc/`)
  - Production CSP contains no `unsafe-eval`, `unsafe-inline`, remote origins, or script/style interpolation (SEC-03)
- **Cross‑platform executable resolution**: Unit tests and integration fixtures cover Linux (verified, E2E executed), macOS (fixtures verified), and Windows (cmd/ wrappers verified in `tests/fixtures/qa/offline-binaries/windows/`). No runtime E2E on macOS/Windows in this Linux harness; coverage is by fixture inspection and unit tests. Live smoke procedure is defined in `docs/acceptance.md` §6; `docs/user-guide.md` is a Stage 4 deliverable.
- **Free‑Command security**: Allowlisted `|`-joined pipelines only; `;`, `&&`, `||`, redirects (`>`, `<`, `>>`), command substitution (`$(...)`, backticks), environment expansion, unknown executables, and paths outside configured tools are all rejected at the validation stage (FREE-03/FREE-06/FREE-08 and SEC-01..04 confirm). Parser-level rejection documented in `tests/unit/core/freeCommandParser.test.ts` and `tests/integration/free-command.test.ts`.
- **No regressions**: All 276 unit tests, 36 integration tests, and 17 e2e tests pass offline with network blocked.

## Defects Found and Fixed (Severity-Ordered)

### Resolved — QA-owned fixes

| # | Defect | File / Line | Fix | Severity |
|---|---|---|---|---|
| 1 | Invalid fake XML fixtures — missing closing tags (`</eLinkResult>`, `</eSummaryResult>`) | `tests/fixtures/qa/offline-binaries/linux/elink` line 21<br>`tests/fixtures/qa/offline-binaries/linux/elinks` line 19<br>`tests/fixtures/qa/offline-binaries/linux/esummary` line 15<br>`tests/fixtures/qa/offline-binaries/mac/elink` line 21<br>`tests/fixtures/qa/offline-binaries/mac/elinks` line 19<br>`tests/fixtures/qa/offline-binaries/mac/esummary` line 15 | Added `</eLinkResult>` after `</LinkSet>` for elink/elinks files; added `</eSummaryResult>` after `</DocumentSummarySet>` for esummary files. All now end with a newline. | High — product parser correctly rejects malformed XML with `INTERNAL_ERROR: Unclosed tag` |
| 2 | Playwright strict mode violation — `getByText("cancer[All Fields]")` resolves to 2 elements | `tests/e2e/flows.spec.ts` line 140 | Added `.first()` to make assertion unambiguous: `searchResult.getByText('cancer[All Fields]').first()` | Medium — test-selector wording mistake |
| 3 | Fake `epost` script strips trailing newline from stdin | `tests/e2e/flows.spec.ts` lines 245-248 | Replaced `input=$(cat)` + `printf '%s' "$input" > ...` with `cat > '${safeIds}'` to preserve exact stdin bytes (`12345\n67890\n`) | High — test assertion `toBe("12345\n67890\n")` would fail without fix |

### Resolved — ui-engineer fix (revalidated by E2E)

| # | Defect | File / Line | Fix | Severity |
|---|---|---|---|---|
| 4 | Modal dialog overflow — HISTORY-03 import/error buttons pushed outside viewport in default 800x600 window | `src/renderer/styles.css` — `.dialog-overlay` gained `overflow-y: auto`; `.dialog` gained `margin: auto; max-height: calc(100vh - 40px); overflow-y: auto;` (applies to every `.dialog`, not only history import/error dialogs) | `.dialog-overlay` { overflow-y: auto; } and `.dialog` { margin: auto; max-height: calc(100vh - 40px); overflow-y: auto; } — applies to all dialogs so modal actions remain reachable at the default 800x600 window size. | High — E2E revalidated: HISTORY-03 save/replay/delete flow completes without UI cutoff |

No defects were left unfixed. All 4 issues were resolved within the combined scope of QA-owned and ui-engineer file areas.

## Residual Gaps / Manual Smoke Steps

| Gap | Action / Owner |
|---|---|
| Live smoke test with real Entrez Direct binaries | Not performed (requires `ENTREZ_LIVE_TEST=1` and locally installed EDirect). See `docs/acceptance.md` §6 for manual steps. |
| Platform‑specific binary detection (Windows cmd wrappers) | Verified by fixture inspection; no live Windows environment available for automated run. |
| `epost` real‑Internet behavior with actual NCBI history | Deferred to live smoke test opt‑in. |
| Packaging artifacts (AppImage, Debian, DMG, NSIS portable) | Deferred to Stage 4 G4; owners `docs-engineer` / `core-engineer` to produce and verify artifacts. |
| macOS/Windows runtime E2E | Not available in this Linux test harness; covered by unit/integration/fixture inspection only. |
| `docs/user-guide.md` | Not yet created; Stage 4 deliverable (`docs-engineer`). |

## PASS / FAIL Recommendation for Stage 3 Gate

**PASS**. The Stage 3 gate may advance to Stage 4 — Docs + Packaging.

- All acceptance criteria in `docs/acceptance.md` section 4 have a recorded status (PASS, FAIL, or SKIP with justification) in the traceability matrix above.
- G0/G1/G2 criteria with automated evidence all pass.
- G3 criteria (TEST-01, TEST-02, SEC-08, SEC-11, SEC-12, EXEC-09, EXEC-10, EXEC-13, EXEC-14, EXEC-15, FREE-09, HISTORY-02, HISTORY-03, EXPORT-01, PLAT-04, SETTINGS-01) are all PASS once TEST-02 traceability is established — which this report fulfills.
- PLAT-01..03 are SKIP, deferred to Stage 4 as documented.
- LIVE-01..05 are SKIP: `ENTREZ_LIVE_TEST` unset; no real EDirect binaries or network used (opt‑in manual smoke defined in `docs/acceptance.md` §6).
- All automated suites pass: 36/36 test files / 276/276 unit tests, 4/4 integration test files / 36/36 tests, 17/17 e2e tests.
- Lint and typecheck pass with 0 errors (only pre‑existing Node MODULE_TYPELESS warning).
- Security baseline confirmed: BrowserWindow isolation, CSP, typed preload surface, sender/payload validation, secret redaction, export path control, XSS inert rendering, no environment dumps.
- Defects from Stage 2 (malformed XML fixtures, Playwright strict‑mode selector, epost trailing newline) and the modal dialog overflow (HISTORY-03) have been fixed and revalidated.
- The frozen‑baseline SHA‑256 checksum matches, confirming reproducibility from Stage 2.
- No automated checks block advancement.