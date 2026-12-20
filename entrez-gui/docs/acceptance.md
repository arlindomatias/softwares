# entrez-gui — Acceptance Criteria and Stage Gates

Status: Stage 0 specification. This document is normative for Stage 0 through Stage 6 gate review and is frozen after the Stage 0 gate. Requirements trace to `docs/architecture.md` and `docs/contracts.md`.

## 1. How to use this document

Each criterion has a stable ID, a primary gate, a verification method, and an expected artifact. A criterion passes only when the observable behavior matches the stated criterion and the evidence is recorded in `docs/STATUS.md` with files inspected, commands run, and results.

Gate sequence follows `docs/PLAN.md`:

| Gate | Name | Owner(s) |
|---|---|---|
| G0 | Specification | `architect` |
| G1 | Foundation | `core-engineer` |
| G2 | Core + UI | `core-engineer`, `ui-engineer` |
| G3 | QA | `qa-engineer` |
| G4 | Docs + Packaging | `docs-engineer`, `core-engineer` |
| G5 | Review | `reviewer` |
| G6 | Final Validation | `orchestrator` |

A gate fails if any criterion assigned to that gate or an earlier gate is missing, skipped, or unverified. Failed gates are routed to the owning agent with the criterion ID, expected behavior, observed behavior, and reproducing command.

## 2. Verification methods and test doubles

| Method | Definition |
|---|---|
| `unit` | Vitest test of a pure module or React component. No real EDirect process, no network, no real userData directory. |
| `integration` | Test of main-process IPC handlers with a fake `ProcessRunner`, a temporary userData directory, and strict Zod schemas. No network. |
| `E2E` | Playwright driving an Electron build with fixture binaries and a temporary profile. No network. |
| `manual live smoke` | Human-executed checklist with a real Entrez Direct installation, enabled only by `ENTREZ_LIVE_TEST=1`. Never part of automated CI pass/fail. |
| `inspection` | Reviewer/orchestrator inspection of docs, configs, built assets, or static flags. Used only where runtime evidence is impractical. |

Automated-test rules:

1. `ENTREZ_LIVE_TEST` unset means all live checks skip, not fail.
2. Unit, integration, and E2E suites must pass with network access blocked at the test-runner level.
3. Fake runners return fixture bytes, delays, signals, and exit codes from scenario descriptors; they never call NCBI.
4. `src/core/**` tests inject `ProcessRunner`, `Clock`, `FileSystem`, `Logger`, `SecretStore`, and `DialogPort` doubles.
5. Integration tests use a fresh temporary `userData` directory per test and delete it afterward.
6. E2E tests configure `settings.binaryDirectory` to `tests/fixtures/qa/offline-binaries/**` so product code is exercised without altering host PATH.

## 3. Required fixture set

Fixtures must be small, deterministic, English-only, and contain no real personal data, API keys, or email addresses. Core-owned fixtures live under `tests/fixtures/core/**`; QA-owned fixtures live under `tests/fixtures/qa/**`.

| Path | Owner | Required content / purpose |
|---|---|---|
| `tests/fixtures/core/esearch.success.xml` | core-engineer | Valid `eSearchResult` with count, at least two UIDs, query translation, no history. |
| `tests/fixtures/core/esearch.history.xml` | core-engineer | Valid `eSearchResult` with WebEnv and query_key. |
| `tests/fixtures/core/esearch.upstream-error.txt` | core-engineer | Exit-0 body representing an Entrez error document. |
| `tests/fixtures/core/esummary.success.xml` | core-engineer | `DocumentSummarySet` with repeated fields and an unknown extra element. |
| `tests/fixtures/core/efetch.pubmed.xml` | core-engineer | `PubmedArticleSet` with article title, authors, PMID, and abstract. |
| `tests/fixtures/core/efetch.insdseq.xml` | core-engineer | INSDSeq/GBSet XML with accession and features. |
| `tests/fixtures/core/efetch.genbank.txt` | core-engineer | GenBank flatfile with two LOCUS records. |
| `tests/fixtures/core/efetch.fasta.txt` | core-engineer | FASTA with two records, one wrapped sequence. |
| `tests/fixtures/core/elink.success.xml` | core-engineer | `eLinkResult` with at least two LinkSetDb groups. |
| `tests/fixtures/core/einfo.success.xml` | core-engineer | `eInfoResult` with the available links of a database. |
| `tests/fixtures/core/elinks.success.xml` | core-engineer | Legacy `LinkInfo` document, kept for parser compatibility. |
| `tests/fixtures/core/epost.success.xml` | core-engineer | `ePostResult` with WebEnv, query_key, and count. |
| `tests/fixtures/core/xml.malformed.xml` | core-engineer | Mismatched tags and truncation. |
| `tests/fixtures/core/xml.entity-attack.xml` | core-engineer | DTD with an external/general entity declaration; must never be resolved. |
| `tests/fixtures/core/runner.nonzero.json` | core-engineer | Fake-runner scenario: staged stdout/stderr and exit code 3. |
| `tests/fixtures/core/runner.timeout.json` | core-engineer | Fake-runner scenario: delay longer than test timeout. |
| `tests/fixtures/core/runner.output-limit.json` | core-engineer | Fake-runner scenario: stdout exceeds the test limit. |
| `tests/fixtures/core/free-command.valid.txt` | core-engineer | Valid multi-stage pipeline including `xtract`. |
| `tests/fixtures/core/free-command.injection.txt` | core-engineer | Corpus of rejected vectors: pipes in quotes, `;`, `&&`, redirection, substitution, unknown executable, absolute path, newline, NUL, forbidden xtract file flag. |
| `tests/fixtures/core/help/*.help.txt` | core-engineer | Captured `-help` output for the seven Free Command tools and `nquire` from the pinned EDirect version. |
| `tests/fixtures/core/settings.v0.json` | core-engineer | Legacy settings record requiring migration. |
| `tests/fixtures/core/settings.v1.json` | core-engineer | Valid current settings record. |
| `tests/fixtures/core/settings.future.json` | core-engineer | `schemaVersion: 2` record that must be rejected. |
| `tests/fixtures/qa/offline-binaries/**` | qa-engineer | Deterministic fake tool scripts for Linux/macOS and `.cmd` wrappers for Windows. |
| `tests/fixtures/qa/scenarios/*.json` | qa-engineer | E2E scenario descriptors for success, failure, timeout, and cancellation. |
| `tests/fixtures/qa/export.expected.txt`, `.xml`, `.csv`, `.tsv`, `.json` | qa-engineer | Golden export outputs derived from core fixtures. |
| `tests/fixtures/qa/fake-userdata/**` | qa-engineer | Prebuilt settings/history records for migration and import tests. |

## 4. Acceptance criteria

### 4.1 Specification and cross-cutting test rules

| ID | Gate | Requirement | Testable criterion | Method | Evidence |
|---|---|---|---|---|---|
| SPEC-01 | G0 | Three specification docs exist and are English | `docs/architecture.md`, `docs/contracts.md`, `docs/acceptance.md` exist; all prose is English; no non-English identifiers in prose | inspection | orchestrator gate entry in `docs/STATUS.md` |
| SPEC-02 | G0 | Internal consistency | Every limit, channel name, error code, and binary alias used in architecture and acceptance matches `docs/contracts.md` | inspection | gate checklist in `docs/STATUS.md` |
| SPEC-03 | G0 | Trade-offs recorded | ADR files exist for Windows wrappers, pipeline runner, Free Command grammar, secrets, CSP/protocol, EDirect flags, and result cache | inspection | `docs/adr/**` |
| TEST-01 | G1, G3 | Automated tests are offline | With `ENTREZ_LIVE_TEST` unset and network blocked, all unit/integration/E2E suites pass | integration, E2E | test command output in `docs/STATUS.md`, `docs/qa-report.md` |
| TEST-02 | G3 | Traceability complete | Every criterion ID in this document appears in `docs/qa-report.md` with PASS, FAIL, or SKIP plus evidence | inspection | `docs/qa-report.md` |
| TEST-03 | G6 | Evidence recorded | Final `docs/STATUS.md` entry lists files inspected, commands run, and results for every gate | inspection | `docs/STATUS.md` |

### 4.2 Security and IPC

| ID | Gate | Requirement | Testable criterion | Method | Evidence |
|---|---|---|---|---|---|
| SEC-01 | G1 | Secure BrowserWindow | Static and runtime inspection show `contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`, `webSecurity: true`, `allowRunningInsecureContent: false` | integration, E2E | `tests/integration/**`, `tests/e2e/**` |
| SEC-02 | G1 | Custom protocol, no `file://` | Packaged build loads `app://entrez-gui/`; navigation to any other origin and new-window creation are denied | E2E, inspection | E2E navigation attempt log, built config |
| SEC-03 | G1 | Production CSP | Packaged HTML contains the exact production CSP; no `unsafe-eval`, remote origin, or inline script/style allowed; dev-only exceptions absent | unit, E2E | CSP assertion test, built HTML inspection |
| SEC-04 | G1 | Typed preload surface | `Object.keys(window.entrezGui)` matches `EntrezGuiApi`; `ipcRenderer`, `process`, `require`, `fs`, `shell`, and `child_process` are undefined in renderer | E2E | preload surface test |
| SEC-05 | G1 | Sender validation | Messages from a subframe, foreign webContents, or wrong origin return `IPC_REJECTED` and perform no side effect | integration | IPC sender test |
| SEC-06 | G1 | Payload validation | Unknown keys, wrong types, NaN/Infinity, invalid enums, bad dates, and oversized requests are rejected before core is called | unit, integration | Zod schema tests |
| SEC-07 | G1, G2 | Error normalization | Every failure crossing IPC is `{ ok: false, error: NormalizedError }` with stable code, stage, retryable flag, correlationId, and redacted details; no raw Error or stack is serialized | unit, integration | error-normalization tests |
| SEC-08 | G2, G3 | No secret logging | With sentinel API key/email set and a fixture command run, sentinel strings are absent from logs, IPC results, progress events, errors, and exports | integration, E2E | redaction test, log-scan command |
| SEC-09 | G2 | Secret storage | With the installed Electron `safeStorage` synchronous API (`encryptString` / `decryptString`, no `encryptStringAsync` / `decryptStringAsync`), the main-process async `SecretsBackend` writes encrypted `secrets.bin` only; an unavailable backend or the Linux weak plaintext fallback yields a memory-only session with `persisted: false`; no plaintext file is written | unit, integration | secret-store tests |
| SEC-10 | G1 | No renderer Node access | Renderer import of `node:*`, `electron`, or `src/core/**` fails typecheck/lint/build | unit, inspection | typecheck/lint output |
| SEC-11 | G2, G3 | Export path control | Renderer-supplied absolute path or `..` is rejected; file is written only to the path returned by the native save dialog | integration, E2E | export path tests |
| SEC-12 | G2 | No remote HTML rendering | Fixture XML containing script-like text renders as escaped text; no script executes and no remote resource request is made | E2E | XSS fixture test |
| SEC-13 | G2 | No environment dumps | Diagnostics and logs contain no `process.env` dump; display paths redact home/user profile | unit, integration | diagnostics test |

### 4.3 Entrez Direct execution

| ID | Gate | Requirement | Testable criterion | Method | Evidence |
|---|---|---|---|---|---|
| EXEC-01 | G2 | Binary discovery precedence | Fake filesystem yields configured path, then configured directory, then `EDIRECT_HOME`, then PATH in that order; report records source | unit | discovery tests |
| EXEC-02 | G2 | Configured path fail-closed | Invalid `settings.binaryPath` returns `BINARY_NOT_FOUND` or `BINARY_NOT_EXECUTABLE` and does not fall back | unit | discovery test |
| EXEC-03 | G2 | Windows exe preference | With `.exe`, `.cmd`, and `.bat` candidates present, `.exe` is selected for every tool | unit | Windows discovery test |
| EXEC-04 | G2 | Windows wrapper adapter | `.cmd`/`.bat` executes through the fixed-argv adapter with `shell: false`; a token containing `&`, `%`, `!`, or `^` is rejected before spawn | unit, integration | ADR-001 tests |
| EXEC-05 | G2 | macOS/Linux scripts | Executable script with shebang is spawned directly; missing execute bit yields `BINARY_NOT_EXECUTABLE`; no silent `sh script` fallback | unit | Unix script tests |
| EXEC-06 | G2 | Argument arrays only | Spy on spawn shows `argv: string[]` per stage and `shell: false`; no command string is constructed from user input | unit, integration | spawn-plan tests |
| EXEC-07 | G2 | Environment injection | API key and email appear only in the child env overlay (`NCBI_API_KEY`, `EMAIL`); never in argv, preview, logs, or result fields | unit, integration | env-injection test |
| EXEC-08 | G2 | Pipeline plumbing | A three-stage fixture pipeline delivers stage 1 stdout to stage 2 stdin and stage 2 stdout to stage 3 stdin; final stdout matches fixture; stderr carries stage indices | unit, integration | pipeline runner test |
| EXEC-09 | G2, G3 | Cancellation | `command:cancel` during a slow pipeline kills every stage within `CANCEL_KILL_GRACE_MS` plus tolerance and returns `CANCELLED` | integration, E2E | cancellation test |
| EXEC-10 | G2, G3 | Timeout | Slow fixture exceeding `timeoutMs` returns `TIMEOUT`, kills all stages, and records phase `error` in progress events | integration, E2E | timeout test |
| EXEC-11 | G2 | Output limits | Oversized final-stage stdout, or stderr from any stage, kills the pipeline, returns `OUTPUT_LIMIT_EXCEEDED`, and sets truncation flags; memory never exceeds configured cap | unit, integration | output-limit test |
| EXEC-12 | G2 | Exit mapping | Exit 3, signal termination, `ENOENT`, `EACCES`, and `ENOEXEC` map to the exact error codes in `docs/contracts.md` | unit | exit-mapping tests |
| EXEC-13 | G2 | Partial output | Failed command with partial stdout returns that stdout with truncation flags and stage outcomes; UI does not present it as success | integration, E2E | partial-output test |
| EXEC-14 | G2 | No automatic retry | A `COMMAND_FAILED` fixture triggers exactly one execution; retry appears in UI only when `retryable: true` | unit, E2E | retry test |
| EXEC-15 | G2, G3 | Diagnostics | `diagnostics:run` lists all eight tools (the seven Free Command tools and `nquire`) with source, kind, usability, redacted path, and actionable issues | integration, E2E | diagnostics test |

### 4.4 Free Command

| ID | Gate | Requirement | Testable criterion | Method | Evidence |
|---|---|---|---|---|---|
| FREE-01 | G2 | Executable allowlist | Only the seven allowlisted executables are accepted; unknown name, path, drive letter, `./` prefix, or quoted executable returns `FORBIDDEN_EXECUTABLE` | unit | allowlist tests |
| FREE-02 | G2 | Pipe only | Single unquoted `\|` separates stages; `\|\|`, `&&`, leading/trailing pipe, empty stage, and quoted pipe are rejected | unit | grammar tests |
| FREE-03 | G2 | Metacharacter rejection | Every vector in `free-command.injection.txt` is rejected with `INVALID_FREE_COMMAND` and a positional reason | unit | injection corpus test |
| FREE-04 | G2 | Tokenization | Single/double quotes group tokens; escaped quote and backslash behave as specified; unbalanced quotes fail with column | unit | lexer tests |
| FREE-05 | G2 | Grammar limits | Inputs over 4,096 chars, over 8 stages, over 64 tokens/stage, or over 512 chars/token are rejected | unit | limit tests |
| FREE-06 | G2 | Option allowlist | Options outside the per-executable map are rejected; `-input`, `-transform`, `-output`, `-save`, `-split-by-*`, `-script`, `-exec`, and URL flags are always rejected | unit | option tests |
| FREE-07 | G2 | Dry-run | `dryRun: true` produces a preview and spawns zero processes | unit, integration | dry-run test |
| FREE-08 | G2 | Preview fidelity | Real run returns the same preview as dry-run and executes exactly the displayed argv | integration, E2E | preview diff test |
| FREE-09 | G2, G3 | Pipeline execution | Valid two- and three-stage fixture pipelines produce expected output; all stages use argument arrays | integration, E2E | pipeline E2E |
| FREE-10 | G2 | Positional errors | Invalid input reports zero-based position, one-based column, reason, and optional token/option | unit | lexer error test |

### 4.5 Feature data flows

| ID | Gate | Requirement | Testable criterion | Method | Evidence |
|---|---|---|---|---|---|
| SEARCH-01 | G2 | Search result | `esearch.success.xml` yields correct count, retstart, retmax, IDs, and query translation in `SearchResult` | unit | parser test |
| SEARCH-02 | G2 | Search history | `esearch.history.xml` with `useHistory: true` yields WebEnv/query_key and creates one NCBI history entry | unit, integration | history test |
| SEARCH-03 | G2 | Upstream error at exit 0 | `esearch.upstream-error.txt` yields `UPSTREAM_ERROR` or `RATE_LIMITED`, never a successful empty result | unit | upstream error test |
| SEARCH-04 | G2 | Search order and paging | One `nquire` call returns the page in NCBI order; Previous/Next change only `retstart` | unit, E2E | paging test |
| SEARCH-05 | G2 | Search summaries | Title, authors, and year are shown when available; an `esummary` failure keeps the IDs and adds a warning | unit, integration | summary test |
| SEARCH-06 | G2 | `nquire` isolation | The URL is constant and Free Command returns `FORBIDDEN_EXECUTABLE` for `nquire` | unit | allowlist test |
| SEARCH-07 | G2 | Whole-search limits | Cancellation and the timeout cover every step of a search | integration | cancellation test |
| SUMMARY-01 | G2 | Summary rows | `esummary.success.xml` yields UID-keyed rows; repeated fields become arrays; unknown elements appear in generic fields | unit | mapper test |
| SUMMARY-02 | G2 | Summary inputs | Explicit IDs produce valid `esummary` argv and WebEnv/query_key produce a valid `efetch \| esummary` plan; missing both fails validation | unit | builder test |
| FETCH-01 | G2 | PubMed XML | `efetch.pubmed.xml` maps title, authors, PMID, and abstract into records | unit | mapper test |
| FETCH-02 | G2 | GenBank and FASTA | `efetch.genbank.txt` and `efetch.fasta.txt` produce raw parser views with record previews and preserve raw stdout | unit | raw format tests |
| FETCH-03 | G2 | Unknown XML | Unknown-root XML produces generic tree/table output with warnings, not an error | unit | generic parser test |
| FETCH-04 | G2 | Fetch formats | Every `FetchFormat` in the contract maps to a fixed `-format` value; unknown formats fail validation | unit | builder test |
| LINKS-01 | G2 | elink groups | `elink.success.xml` yields `LinkGroup[]` with source/target databases and UID pairs | unit | mapper test |
| LINKS-02 | G2 | Available targets | Mode `available` uses `einfo -db <db>` with no IDs/WebEnv/query_key required; `einfo.success.xml` populates `availableTargets` and leaves `groups` empty; `elink` modes require IDs or WebEnv/query_key; mode `target` with missing `targetDb` fails validation with `VALIDATION_ERROR` | unit | links tests |
| HISTORY-01 | G2 | Epost | ID list is sent newline-delimited on stdin, `-db` is in argv, and `epost.success.xml` yields WebEnv/query_key/count plus history entry | unit, integration | epost test |
| HISTORY-02 | G2, G3 | NCBI round-trip | WebEnv/query_key from a saved search can be used by summary/fetch/links without re-entering IDs | integration, E2E | history round-trip test |
| HISTORY-03 | G2, G3 | Local history | Save, list, touch, recall, and delete work; recall reconstructs a valid request; delete removes raw snapshot | integration, E2E | local history test |
| HISTORY-04 | G2 | Schema migration | `settings.v0.json` migrates to v1; `settings.v1.json` loads unchanged; `settings.future.json` returns `SCHEMA_UNSUPPORTED` | unit, integration | migration tests |
| PARSER-01 | G2 | Known mappers | Each known `ParserSchema` sets its schema name and produces the expected view kind | unit | parser registry test |
| PARSER-02 | G2 | Generic limits | Node count, depth, columns, rows, and cell size caps are enforced with truncation warnings | unit | parser limit test |
| PARSER-03 | G2 | Malformed and entity input | `xml.malformed.xml` returns `INVALID_XML`; `xml.entity-attack.xml` never resolves entities and returns a safe error or inert text | unit | parser security test |
| EXPORT-01 | G2, G3 | Export formats | Golden files match expected `txt`, `xml`, `csv`, `tsv`, and `json` output from fixture results | integration, E2E | golden export tests |
| EXPORT-02 | G2 | Export safety | Cancellation returns `EXPORT_CANCELLED`; traversal and secret-bearing fields are absent from exports | integration | export safety test |
| SETTINGS-01 | G2 | Settings lifecycle | Defaults load on first run; update validates and emits `settings:changed`; reset restores defaults; import/export excludes secrets | integration, E2E | settings tests |
| UI-01 | G2 | Typed renderer | Renderer builds against `window.entrezGui` only; component tests render tables, tree, raw view, progress, and normalized errors from typed props | unit | renderer tests |

### 4.6 Cross-platform and failure modes

| ID | Gate | Requirement | Testable criterion | Method | Evidence |
|---|---|---|---|---|---|
| PLAT-01 | G4 | Linux packaging | `electron-builder` Linux target config exists; artifact build or config inspection covers AppImage and Debian package | inspection, E2E | build config, artifact log |
| PLAT-02 | G4 | macOS packaging | macOS config declares dmg and zip targets, entitlements, and signing/notarization hooks | inspection | build config |
| PLAT-03 | G4 | Windows packaging | Windows config declares NSIS and portable targets with signing hook and wrapper handling documented | inspection | build config |
| PLAT-04 | G2, G3 | Missing Entrez Direct | Clearing configured paths and PATH fixture yields `BINARY_NOT_FOUND` with checked sources and a Settings action | integration, E2E | missing-binary test |
| PLAT-05 | G2 | Non-executable script | Unix fixture without execute bit yields `BINARY_NOT_EXECUTABLE` and a hint; app does not attempt a fallback interpreter | unit | script failure test |
| PLAT-06 | G2 | EDirect flag adapter | Every flag emitted by builders appears in the corresponding `help/*.help.txt` fixture; unknown flags fail closed | unit, inspection | flag adapter test |
| PLAT-07 | G2 | Rate limit and network errors | Error-document fixtures map to `RATE_LIMITED` or `NETWORK_ERROR`; retryable is false for rate limit and true only where specified | unit | failure-mode tests |
| LIVE-01 | G6, opt-in | Live discovery | With `ENTREZ_LIVE_TEST=1`, diagnostics finds real EDirect binaries on the host OS | manual live smoke | `docs/STATUS.md` live entry |
| LIVE-02 | G6, opt-in | Live PubMed flow | Small Search to `esummary` to `efetch` flow returns readable records | manual live smoke | `docs/STATUS.md` live entry |
| LIVE-03 | G6, opt-in | Live links | `elink` and `einfo` return groups/targets for a small PubMed ID set | manual live smoke | `docs/STATUS.md` live entry |
| LIVE-04 | G6, opt-in | Live history | `epost` to WebEnv/query_key to `efetch` works and history entry is visible | manual live smoke | `docs/STATUS.md` live entry |
| LIVE-05 | G6, opt-in | Live Free Command | Preview and run of a two-stage allowlisted pipeline match and produce output | manual live smoke | `docs/STATUS.md` live entry |

## 5. Definition of done per stage

Each stage requires a `docs/STATUS.md` entry with: owner, date, files inspected, commands run, results, and PASS/FAIL. The orchestrator validates before advancing.

| Gate | Definition of done | Required evidence |
|---|---|---|
| G0 Specification | `docs/architecture.md`, `docs/contracts.md`, `docs/acceptance.md`, and `docs/adr/**` exist; English-only; SPEC-01..03 pass; orchestrator confirms no contradictions with `docs/PLAN.md` and `AGENTS.md` | File list, consistency checklist, STATUS entry |
| G1 Foundation | Scaffold builds; typecheck and lint pass; secure BrowserWindow flags asserted; preload surface exact; sender validation and strict envelope/payload validation implemented; unit tests pass; no renderer Node access | Commands and outputs for typecheck, lint, unit, build; SEC-01..07, SEC-10, TEST-01 |
| G2 Core + UI | Domain modules, command builders, pipeline runner, XML mappers, Free Command parser, history, settings, secrets, export, and React views implemented; all core/renderer unit and integration tests pass; injection vectors rejected; no overlapping-path edits between core and UI engineers | Test outputs; coverage of EXEC/FREE/FEATURE/SEC-08..13 criteria; file list |
| G3 QA | `playwright.config.ts`, E2E scenarios, traceability matrix, and `docs/qa-report.md` complete; full offline suite passes; defects routed to owners and revalidated | `docs/qa-report.md`; E2E command output; TEST-01..03, SEC-08, EXEC-09..10, FREE-09, HISTORY-02..03, EXPORT-01 |
| G4 Docs + Packaging | `README.md`, `docs/user-guide.md`, `docs/development.md`, `docs/troubleshooting.md` match behavior; English-only; Linux/macOS/Windows packaging configs complete; build artifacts or config inspection recorded | Docs file list; build logs; PLAT-01..03 |
| G5 Review | `docs/reviews/review-<stage>-<yyyymmdd>.md` exists per reviewed stage; no open Blocker or High findings; required fixes revalidated by QA and reviewer | Review docs; revalidation log; STATUS entry |
| G6 Final Validation | Every criterion is PASS or explicitly documented as SKIP with justification; all available checks run; `git diff` reviewed; live smoke recorded as PASS or SKIP based on `ENTREZ_LIVE_TEST=1` | Final STATUS entry; validation evidence; orchestrator report |

## 6. Opt-in live smoke procedure

Live smoke is never required for automated pass. To run it:

1. Set `ENTREZ_LIVE_TEST=1` in the shell that launches the test harness or the packaged app.
2. Use a real, locally installed Entrez Direct version and record its version/help hint.
3. Use small, read-only queries only; no bulk downloads and no personal identifiers.
4. Do not configure real API keys or email in fixtures, logs, screenshots, or reports. If the user chooses to use them interactively, the report must record only presence, never values.
5. Record each LIVE criterion as PASS or FAIL with command, timestamp, and observed count. Network failures are recorded as environment findings, not product defects unless reproducible offline with fixtures.
6. Unset `ENTREZ_LIVE_TEST` before running the default suite again.

## 7. Evidence entry template for `docs/STATUS.md`

```text
Stage: <gate>
Owner: <agent>
Date: <YYYY-MM-DD>
Files inspected:
  - <path>
Commands run:
  - <command> -> <exit code>
Results:
  - <criterion ID>: PASS | FAIL | SKIP (<reason>)
  - <criterion ID>: evidence <path or artifact>
Gate decision: PASS | FAIL
Next action: <owner action or "advance to next stage">
```

The orchestrator owns `docs/STATUS.md`; agents must not edit it directly.
