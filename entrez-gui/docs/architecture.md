# entrez-gui — Architecture Specification

Status: Stage 0 specification. This document, `docs/contracts.md`, and `docs/acceptance.md` are frozen after the Stage 0 gate. Later changes require orchestrator approval and `architect` ownership.

## 0. Scope and source of truth

`entrez-gui` is a cross-platform desktop application that provides a graphical interface to locally installed NCBI Entrez Direct (EDirect) command-line tools. Supported capabilities are:

- Search (`nquire` plus `esummary`), Summary (`esummary`), Fetch (`efetch`), Links (`elink`, `einfo`), and History (`epost` plus NCBI WebEnv/query_key and local history).
- XML parsing with known Entrez mappers plus generic tree/table and raw views.
- An allowlisted, pipe-only Free Command mode.
- Settings, binary diagnostics, export, and packaging for Linux, macOS, and Windows.

Normative types, channel names, limits, and validation rules live in `docs/contracts.md`. Testable criteria and stage gates live in `docs/acceptance.md`. Non-obvious trade-offs are recorded in `docs/adr/`.

External references consulted for this specification:

- Electron security checklist: <https://www.electronjs.org/docs/latest/tutorial/security>
- Electron context isolation: <https://www.electronjs.org/docs/latest/tutorial/context-isolation>
- Electron `safeStorage`: <https://www.electronjs.org/docs/latest/api/safe-storage>
- Node.js `child_process`, especially Windows `.bat`/`.cmd` behavior: <https://nodejs.org/api/child_process.html>
- NCBI EDirect README: <https://ftp.ncbi.nlm.nih.gov/entrez/entrezdirect/README>

## 1. Architecture principles

1. **The main process is the only privileged process.** It owns child processes, the filesystem, settings, secrets, native dialogs, and logging.
2. **The renderer is disposable and untrusted.** It renders React components and calls a small typed preload API. It never imports Electron, Node, filesystem, or process modules.
3. **Domain logic is pure and injectable.** `src/core/**` contains command building, parsing, history transformation, and validation. It receives ports for process execution, time, filesystem, and logging; it does not import Electron APIs.
4. **Shared code is the only cross-process vocabulary.** `src/shared/**` owns types, runtime schemas, channel names, error codes, and limits. Main, preload, and renderer import from it. Renderer code must not redeclare contracts locally.
5. **Fail closed.** Unknown IPC senders, unknown channel payloads, unknown binaries, unknown Free Command executables, malformed XML, and unsupported persistence versions are rejected with normalized errors.
6. **No shell interpretation of user input.** Entrez Direct execution uses argument arrays. Shell pipelines are implemented as explicit Node stream connections between child processes, never as a shell command string.
7. **Secrets never leave the main process.** API key and email are encrypted at rest, decrypted only to inject child-process environment variables, and never returned to the renderer, logs, exports, or error details.
8. **Automated tests are offline.** Fixtures and fake runners provide all deterministic behavior. Live NCBI access is opt-in only through `ENTREZ_LIVE_TEST=1`.

## 2. Recommended stack and rationale

| Area | Choice | Rationale | Rejected alternative |
|---|---|---|---|
| Desktop shell | Electron, current stable release | Cross-platform windowing, native dialogs, `safeStorage`, and sandboxing; matches product requirement. | Browser-only app cannot run local EDirect binaries; Tauri would require a different Rust toolchain and IPC model. |
| Language | TypeScript in strict mode, no `any` in shared contracts | Prevents contract drift between main, preload, and renderer; makes the preload bridge auditable. | Plain JavaScript; loose types that allow ad hoc IPC payloads. |
| Build/dev server | Vite via `electron-vite` with separate main, preload, and renderer entries | Fast renderer HMR, explicit multi-entry builds, source maps for diagnostics, straightforward production output layout. | Single Vite config that bundles main and renderer together; hand-rolled `tsc` watch scripts. |
| UI | React + React DOM with Zustand for small UI state | Declarative views for tables/trees/raw output; minimal state boilerplate; no server dependency. | Heavyweight state container or remote-component framework. |
| Runtime validation | Zod schemas colocated with types in `src/shared` | One source of truth for compile-time types and main-process payload validation; strict unknown-key rejection. | Manual `typeof` checks scattered across IPC handlers. |
| XML parsing | `fast-xml-parser` in core with DTD/entity expansion disabled, plus small hand-written Entrez mappers | Predictable node limits and no external entity resolution; generic tree/table fallback remains available for unknown schemas. | Parsing XML in the renderer with browser DOM APIs; permissive parsers that resolve entities. |
| Packaging | `electron-builder` | Mature Linux/macOS/Windows targets, code-signing hooks, and artifacts without adding paid services. | Electron Forge (viable but not the selected contract); unsigned auto-update services. |
| Unit/component tests | Vitest + Testing Library + jsdom | Fast, offline, TypeScript-native; suitable for core and React component tests. | Jest with extra TypeScript transform configuration. |
| Integration/E2E | Playwright driving Electron with fixture binaries and a temporary `userData` directory | Tests real IPC and window behavior without network; same traceability tooling across stages. | Ad hoc shell scripts or live NCBI calls in CI. |
| Logging | Small structured main-process logger with key-based and value-based redaction | Avoids secret leakage; no external or paid log service. | Dumping `process.env`, raw stderr, or stack traces to the renderer. |

No paid services, paid models, or external telemetry are part of the stack.

## 3. Process and module boundaries

```text
src/
  main/       Electron lifecycle, BrowserWindow, IPC routing, storage, secrets,
              native dialogs, logger adapters, process runner adapter
  preload/    contextBridge API only; one method per channel; no business logic
  shared/     types, Zod schemas, channel constants, limits, error codes
  core/       command builders, binary discovery, pipeline planner, XML mappers,
              generic parser, history model, export model, error normalization
  renderer/   React views, components, Zustand stores, typed API client
tests/
  unit/core/           Vitest for pure core modules
  unit/renderer/       Testing Library component tests
  integration/         IPC + fake runner + temp userData
  e2e/                 Playwright Electron scenarios with fixture binaries
  fixtures/core/       core-engineer-owned fixtures
  fixtures/qa/         qa-engineer-owned fixtures
resources/        icons, entitlements, production HTML/CSP shell
```

Dependency direction is one-way:

```text
renderer -> window.entrezGui (preload API) -> IPC -> main handlers -> core -> ports
shared  <- imported by all processes; imports nothing from main/preload/renderer
core    <- imports shared only; receives ProcessRunner, Clock, FileSystem, Logger,
           SecretStore, and DialogPort as injected interfaces
```

Boundary rules:

- `src/preload/**` must not import `src/core/**`, `src/main/**`, or any database/parser module. Its only job is safe method forwarding and event subscription wrappers that strip the Electron `IpcRendererEvent` object.
- `src/main/**` must not contain EDirect flag knowledge, XML mapping, or Free Command grammar; those belong in `src/core/**`.
- `src/renderer/**` must not import `node:*`, `electron`, `fs`, `child_process`, or raw IPC constants other than through the typed preload API.
- `src/shared/**` must not import Electron or Node modules at runtime except type-only imports that are erased at build time.
- Tests may import core modules directly. Product code must not import test fixtures.

Ownership follows `AGENTS.md`; this specification does not reassign files.

## 4. IPC contract and security model

### 4.1 Window configuration

Every `BrowserWindow` is created with explicit values, never relying on defaults:

- `contextIsolation: true`
- `sandbox: true`
- `nodeIntegration: false`
- `nodeIntegrationInWorker: false`
- `nodeIntegrationInSubFrames: false`
- `webSecurity: true`
- `allowRunningInsecureContent: false`
- `experimentalFeatures: false`
- `enableBlinkFeatures` unset
- `webviewTag: false`
- `javascript: true` but only for the bundled local renderer
- absolute `preload` path to the built preload bundle
- `show: false` until `ready-to-show`
- `devTools: false` in packaged builds; enabled only in development
- `setWindowOpenHandler` denies all new windows; `will-navigate` denies all navigation away from the application origin

The renderer is loaded from a custom scheme `app://entrez-gui/` mapped to the packaged renderer directory. `file://` is not used in production. In development only, `http://localhost:<vite-port>` is accepted as the renderer origin. See ADR-005.

### 4.2 Content security policy

Packaged builds ship this production CSP, delivered through the HTML shell and verified in tests:

```text
default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none';
object-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:;
font-src 'self'; connect-src 'self'; worker-src 'none'; manifest-src 'self'
```

Consequences:

- No remote scripts, styles, fonts, images from remote hosts, inline scripts, inline styles, `eval`, or web workers.
- UI styling uses CSS classes, not inline `style` attributes or `<style>` blocks.
- Development may add `ws://127.0.0.1:*` and `ws://localhost:*` to `connect-src` and `'unsafe-eval'` to `script-src`; these exceptions must be absent from packaged output.
- No NCBI content is rendered as HTML. All received XML/text is parsed into data and rendered as escaped React text.

### 4.3 Preload bridge

`contextBridge.exposeInMainWorld('entrezGui', api)` exposes exactly the surface declared in `docs/contracts.md`.

Rules:

- One named method per IPC channel; no generic `send`, `invoke`, `on`, or raw `ipcRenderer` object.
- Event subscriptions strip the Electron event object and pass only the normalized event payload to callbacks.
- Each subscription returns an unsubscribe function that removes exactly its listener.
- The API includes an `apiVersion`; main rejects requests with an incompatible version.
- TypeScript augments `Window` with `entrezGui: EntrezGuiApi`; renderer code that accesses `window` another way fails review.

### 4.4 Main-process validation pipeline

Every `ipcMain.handle` route executes the same ordered pipeline:

1. **Sender check.** Accept only the main frame of the owned `BrowserWindow`. In production the frame origin must be `app://entrez-gui`; in development it must be the configured `http://localhost:<port>` origin. Reject null frames, subframes, and any other webContents with `IPC_REJECTED`.
2. **Envelope validation.** Parse `IpcRequest<P>` strictly: `apiVersion`, `requestId`, and `payload`. Unknown top-level keys are rejected.
3. **Payload validation.** Parse the route-specific Zod schema strictly. Unknown payload keys, wrong types, NaN/Infinity, invalid enums, bad dates, and disallowed characters are rejected before any domain call.
4. **Domain call.** Call a core service with injected ports. The raw IPC event is never passed into core.
5. **Normalization.** Success becomes `{ ok: true, data }`; every failure becomes `{ ok: false, error: NormalizedError }` with a stable code, redacted details, and a correlation ID.
6. **Response bound.** Request payloads are capped at 256 KiB. Response payloads are bounded by configured stdout/stderr limits plus metadata; large exports are written by main and returned as a path, never as a renderer-supplied byte buffer.

### 4.5 Error normalization and logging

- `NormalizedError` is the only error shape crossing IPC. Raw `Error` objects, stacks, and native error messages are not sent to the renderer.
- Details may contain bounded strings, numbers, booleans, arrays, and nested objects only. They never contain API keys, email addresses, full environment values, absolute home paths, or raw stdout/stderr.
- Error codes are stable and enumerated in `docs/contracts.md`. Retryability is explicit; the UI shows a retry action only when `retryable: true`.
- Logs are structured and redacted by key (`apiKey`, `email`, `authorization`, `token`, `secret`, `password`) and by value (the currently configured secret values). Environment dumps are forbidden.
- Child stdout/stderr are not logged by default. Debug logging may record bounded, redacted previews only when an explicit development flag is set; raw output remains available only in the result view and export.
- A correlation ID links a UI request, IPC handler, child process, and log line without exposing user data.

## 5. Entrez Direct execution model

### 5.1 Binary discovery

Discovery is deterministic and diagnostics report every candidate. Precedence, highest first:

1. `settings.binaryPath` — an exact configured file path. If set and unusable, discovery fails rather than silently falling back.
2. `settings.binaryDirectory` — configured directory, checked with platform-specific candidate names.
3. `process.env.EDIRECT_HOME` — treated as a directory.
4. `PATH` — searched using Node's executable lookup rules.

Candidate names:

| Platform | Preferred | Acceptable fallbacks | Notes |
|---|---|---|---|
| Windows | `<tool>.exe` | `<tool>.cmd`, `<tool>.bat` | `.exe` always wins. Wrappers use the narrow adapter in ADR-001 and require `allowWindowsScriptWrappers` (default true). Official Windows archives may provide either form; diagnostics states which was found. |
| macOS | `<tool>` | `<tool>.pl`, `<tool>.sh` | Executable script with a valid shebang; direct spawn only. Quarantine or missing execute bit is reported, never repaired silently. |
| Linux | `<tool>` | `<tool>.pl`, `<tool>.sh` | Same as macOS; missing execute bit and missing interpreter are distinct diagnostics. |

A discovered candidate records tool alias, absolute path, discovery source, kind, readability, executability, and a redacted display path. Discovery never executes a tool to test it; an optional diagnostics check may run `<tool> -help` with the same limits and capture only the first bounded line as a version hint.

### 5.2 Spawn plans and argument arrays

Core emits a `CommandPlan`: one or more stages, each with a resolved absolute command, `argv: string[]`, stdin mode, environment overlay, working directory, and resource limits.

Rules:

- Every invocation uses `child_process.spawn` with `shell: false` and an argument array. `exec`, `execFile` with a command string, template-string command construction, and `shell: true` are forbidden.
- Domain builders translate typed request fields into flags from a fixed per-tool allowlist (see ADR-006). Values are separate argv elements. A search term such as `insulin [PROT] AND rodents [ORGN]` is one argument, not a string fragment.
- NCBI API key and email are injected as environment variables (`NCBI_API_KEY` and `EMAIL`, the names Entrez Direct reads) in main only, never as argv elements and never into preview text. Other inherited environment variables are allowlisted; `process.env` is never dumped or passed wholesale.
- `cwd` is a fixed application-controlled temporary directory or the userData directory; user request data never controls `cwd`.
- `windowsHide: true` on Windows.

Flag mapping at a high level:

| Operation | Tool | Input form | Key flags |
|---|---|---|---|
| Search | `nquire` | argv | fixed NCBI `esearch.fcgi` URL, `-db`, `-term`, `-retstart`, `-retmax`, optional sort/date flags and `-usehistory y` |
| Search summaries | `esummary` | argv | `-db`, `-id` with the IDs of the current page (at most 100) |
| Search history (PubMed, more than 9,999 results) | `esearch` \| `efetch` \| `epost` | argv, message on stdin | `-db`; used because the NCBI session stops at 9,999 records |
| Summary (IDs) | `esummary` | argv | `-db`, `-id` with the requested page of IDs |
| Summary (history) | `efetch` \| `esummary` | session message on stdin | `efetch -format uid` with `-start`/`-stop` |
| Fetch | `efetch` | argv, or session message on stdin | `-db`, optional `-id`, `-format`, `-start`, `-stop` |
| Links | `elink` | argv, or session message on stdin | `-db`, optional `-id`, relationship/target flags |
| Available links | `einfo` | argv | `-db` |
| Post IDs | `epost` | newline-delimited IDs on stdin | `-db`; stdin form is used for all sizes to avoid long command lines |
| Extraction | `xtract` | stdin from previous stage | extraction/formatting flags from the Free Command allowlist |

Entrez Direct 27.x scripts do not accept `-WebEnv`, `-query_key`, `-usehistory`, `-retmax`, or `-retstart`. NCBI history sessions are passed to the first stage as an `ENTREZ_DIRECT` XML message on stdin.

`nquire` is the exception: it sends these parameters directly to ESearch. It is internal to Search, its URL is a constant that no request can change, and Free Command rejects it. A leading `-` in the term is escaped and accents are removed. `nquire` does not read `NCBI_API_KEY` for ESearch, so searches run at the rate without a key.

The exact flag strings are centralized in one adapter module and verified against pinned `-help` fixtures; see ADR-006.

### 5.3 Pipeline execution for Free Command

The pipeline runner implements shell `|` semantics itself:

1. Parse the Free Command text into ordered stages.
2. Resolve each stage executable through binary discovery and build a spawn plan.
3. Spawn all stages concurrently with piped stdio.
4. Connect `stage[i].stdout` to `stage[i+1].stdin` with Node stream piping so backpressure is respected. On Linux and macOS, a stage that feeds `xtract` is connected through an OS pipe (FIFO), because `xtract` rejects the sockets Node uses for stdio. If a stage closes its stdin early, the upstream stage is drained and the stage exit codes determine the result.
5. Feed any request stdin (for example, `epost` ID lists) only to the first stage.
6. Capture the final stage stdout and aggregate all stage stderr with stage indices.
7. Wait for all stages to close; fail if any stage exits non-zero or is terminated by a signal.

No shell creates the pipe, expands globs, performs substitution, or interprets metacharacters. On Windows, a `.cmd`/`.bat` stage still uses the narrow fixed-argv adapter, and stream piping remains handled by Node. See ADR-002 and ADR-001.

### 5.4 Timeouts, cancellation, and output limits

- Each request carries `timeoutMs` (default 30,000 ms; maximum 300,000 ms). The deadline covers the whole pipeline, including parsing.
- Cancellation is requested by `command:cancel` with the target `requestId`. An `AbortController` in main terminates every stage in the pipeline: `SIGTERM` or Windows `taskkill` equivalent, followed by forced kill after a 2,000 ms grace period.
- Closing the main window aborts all in-flight commands before teardown.
- The final stage's stdout and every stage's stderr are accumulated as Buffers with hard caps (defaults 8 MiB and 1 MiB; maxima 32 MiB and 4 MiB). On exceed, the runner kills the pipeline and returns `OUTPUT_LIMIT_EXCEEDED` with `truncated: true`; it never allocates beyond the cap.
- Intermediate stage stdout is streamed to the next stage with backpressure. It is never buffered by the app and does not count toward the stdout cap; the request deadline still bounds it.
- Partial output on failure is preserved in the normalized result when available, with `execution.stageOutcomes` identifying the failing stage. Partial output is never presented as success.
- Deadline, cancellation, and output-limit events all emit `command:progress` with phase `error` or `done`; progress events never carry raw output.

### 5.5 Exit status mapping

| Child outcome | Normalized result |
|---|---|
| All stages exit 0 | Success; parsing proceeds |
| Any stage exits non-zero | `COMMAND_FAILED` with stage index, bounded stderr preview, and `retryable` based on code class |
| Killed by deadline | `TIMEOUT` |
| Killed by user/app shutdown | `CANCELLED` |
| Killed by output cap | `OUTPUT_LIMIT_EXCEEDED` |
| `ENOENT` during spawn | `BINARY_NOT_FOUND` with tool alias |
| `EACCES` or `ENOEXEC` | `BINARY_NOT_EXECUTABLE` |
| Unknown wrapper or unsupported candidate | `UNSUPPORTED_BINARY_TYPE` |
| Exit 0 but body contains an Entrez error document | `UPSTREAM_ERROR` or `RATE_LIMITED` detected during parsing |

NCBI EDirect may retry transient failures internally. The GUI does not add automatic retries; retry is user-initiated and only offered when the normalized error is marked retryable.

## 6. Free Command grammar and allowlist

### 6.1 Allowlist

Allowed first tokens (executables) are exactly:

`esearch`, `esummary`, `efetch`, `elink`, `epost`, `einfo`, `xtract`.

Any other executable, absolute path, drive letter, `./` prefix, environment variable reference, or quoted executable name is rejected with `FORBIDDEN_EXECUTABLE`.

Options are checked against a per-executable allowlist in `docs/contracts.md`. `xtract` options that read files, write files, execute programs, or fetch URLs are explicitly denied. Structured domain requests may use richer query syntax, but Free Command is intentionally narrower (ADR-003).

### 6.2 Grammar

The grammar is line-free and pipe-only:

```text
command      := stage ( whitespace "|" whitespace stage )*
stage        := token ( whitespace token )*
token        := bare | singleQuoted | doubleQuoted
bare         := one or more of [A-Za-z0-9_.,:/=+\-@#\[\]] 
singleQuoted := "'" literal* "'"
doubleQuoted := "\"" ( literal | "\\\"" | "\\\\" )* "\""
literal      := allowed quoted characters, excluding forbidden set
whitespace   := one or more space or tab characters
```

Pipe rules:

- `|` is only a separator when it appears unquoted between stages.
- `||`, `&&`, leading/trailing pipes, empty stages, and pipes inside quotes are rejected.
- Newline and carriage return are never valid command separators.

Forbidden characters anywhere in unquoted tokens, and also inside quoted tokens except where explicitly allowed above:

`&`, `%`, `$`, `!`, `^`, backtick, `;`, `<`, `>`, `(`, `)`, `{`, `}`, `?`, `\`, NUL, newline, carriage return. Unquoted glob characters such as `*` are also rejected.

A quoted `*` is allowed only as an `xtract` value such as `"*"`, preserving common extraction use without unquoted glob semantics. Quotes are delimiters, not part of the token value. Unbalanced quotes are rejected.

Limits: 4,096 characters total, at most 8 stages, at most 64 tokens per stage, at most 512 characters per token. Display preview is capped at 8,192 characters.

### 6.3 Tokenization and preview

Tokenization is performed by a pure lexer in `src/core/**` that returns either stages with resolved argument arrays or a positional validation error (line, column, reason). No shell tokenizer is used.

`free:preview` and `free:run` return a `FreeCommandPreview`:

- stage list with allowlisted executable name, resolved binary source, redacted display path, and exact argv;
- a human-readable display string built from argv with safe quoting;
- warnings such as "pipeline has no history stage" or "xtract output will be treated as raw text".

Dry-run (`dryRun: true`) performs parse, resolution, and preview only. It must not spawn any process. The same preview is produced before a real run and included in the run result, so the user sees exactly what was executed.

## 7. Functional data flows

All flows start with a validated `IpcRequest`, produce a result through core services, emit progress events, and cache the final result in main for export. Renderer stores contain only the result needed for current views.

### 7.1 Search

1. Renderer sends `search:run` with database, term, retmax/retstart, and optional history parameters.
2. Main validates, resolves the binaries, and runs one `nquire` ESearch request for the count, the ordered page of IDs, and the optional history session. It then runs `esummary` for a page of up to 100 IDs. Cancellation and the timeout cover the whole search.
3. Core parses the `eSearchResult` XML into count, IDs, query translation, WebEnv, query_key, and NCBI warnings, and the summaries into title, authors, and year. If the summaries fail, the search still succeeds with the IDs and a warning. PubMed returns only the first 9,999 records; the UI says so when a search has more.
4. If `useHistory` is true, main stores an `NcbiHistoryEntry` in local history with a user-visible label.
5. Result includes IDs, typed fields, parser warnings, raw output, and execution metadata.

### 7.2 Summary

1. `summary:run` accepts either explicit IDs or WebEnv/query_key.
2. Main runs `esummary -id` for explicit IDs, or `efetch -format uid | esummary` for a history session.
3. Core parses `DocumentSummarySet` into rows keyed by UID; repeated fields become arrays.
4. Unknown XML roots fall back to generic tree/table rather than failing.
5. Rows are capped by `maxRows`; the UI virtualizes long tables.

### 7.3 Fetch

1. `fetch:run` accepts database, IDs or history, and a constrained `FetchFormat`.
2. Main builds `efetch` argv with the chosen format.
3. XML formats go through known mappers (`PubmedArticleSet`, INSDSeq/GBSet, TaxonSet, `DocumentSummarySet`) or generic XML fallback.
4. GenBank flatfile and FASTA are treated as raw text with lightweight record splitting for preview; they are not forced into XML.
5. Result carries `ParserOutput`, bounded `records`, and raw text for export.

### 7.4 Links

1. `links:run` selects the executable from `LinkMode`: mode `available` uses `einfo -db <db>` for available-target discovery and does not require IDs, WebEnv, or query_key; the other modes (`neighbors`, `target`, `cited`, `cites`) use `elink` and require either IDs or WebEnv plus query_key. Mode `target` additionally requires `targetDb` and fails validation with `VALIDATION_ERROR` when it is missing.
2. Core parses `eLinkResult` / `LinkSetDb` groups into source UID to target UID lists for the `elink` modes.
3. For mode `available`, `einfo` output populates `availableTargets` and `groups` is empty; for the `elink` modes, `availableTargets` is empty and `groups` is populated.
4. Large link groups are truncated by row/limit rules and marked `truncated`, never silently dropped.

### 7.5 History

Two history kinds are first-class and displayed together:

- **NCBI history:** WebEnv and query_key returned by the `nquire` ESearch request or `epost`. Stored with database, label, query summary, count, creation/last-used time, and no secret material. NCBI may expire these sessions; the UI marks them remote and revalidation happens on use.
- **Local history:** sanitized request snapshot, result summary, bounded ID preview, and an optional raw snapshot written under `userData/history/raw/`. It supports save, list, touch, recall, delete, and clear-local.

`epost:run` reads IDs from stdin, parses `ePostResult`, and creates an NCBI history entry. Import never restores secret values or raw NCBI credentials.

### 7.6 XML parsing

Parsing occurs in main/core, never in the renderer.

- Known mappers produce typed Search/Summary/Fetch/Links/Epost results and record the schema name in `ParserOutput`.
- Generic XML produces `XmlNode` trees with attributes, text, and children.
- Generic table inference detects repeated sibling elements under a record root, caps columns and rows, and marks truncation.
- Raw view preserves stdout text for text formats, FASTA, GenBank, and unknown output.
- DTD processing and external entity resolution are disabled. Entity/DTD input, excessive depth (>64), excessive nodes (>20,000), or malformed XML produce `INVALID_XML` or `PARSER_LIMIT_EXCEEDED`, never a renderer crash.
- Exit code 0 with an Entrez error document is detected and normalized as `UPSTREAM_ERROR` or `RATE_LIMITED`.

### 7.7 Raw output and export

- Every command result includes bounded stdout, stderr, truncation flags, command preview, and stage outcomes.
- Export is initiated from the renderer but performed by main: `export:save` opens a native `dialog.showSaveDialog`, validates the chosen path, writes from the main-side result cache, and returns a path.
- Supported formats: `txt`, `xml`, `csv`, `tsv`, `json`. Structured exports derive from typed rows; raw exports derive from captured stdout. Provider stderr is included only when `includeStderr` is true.
- Renderer-supplied filenames are sanitized to a base name; directory traversal and absolute paths from the renderer are rejected.
- Secrets are excluded from all exports. Settings and history document export/import use dedicated channels and validated versioned records.

### 7.8 Main-side result cache

Responses may contain several MiB of raw output, but request payloads are capped at 256 KiB. Main keeps a bounded in-memory cache of the most recent results (3 entries / 64 MiB total) keyed by `requestId`. Export and history-save reference these IDs instead of sending raw bytes back through IPC. See ADR-007.

## 8. Persistence

All persistent files live under Electron `app.getPath('userData')`:

```text
<userData>/
  settings.json
  secrets.bin
  history/
    index.json
    raw/<history-id>.txt
  logs/                 optional, redacted only
```

Rules:

- Every JSON document has `schemaVersion: 1`. Migration runs sequentially at startup. Unknown future versions fail closed with `SCHEMA_UNSUPPORTED`; the UI offers export of the unmodified file before reset.
- Writes are atomic: write to a temp file in the same directory, flush, then rename. Corrupt files are quarantined with a `.corrupt` suffix and replaced by validated defaults after a warning.
- Settings contain no secrets. Secret values are encrypted with Electron `safeStorage` and stored only in `secrets.bin`; the renderer receives only `SecretStatus` booleans and backend label. The installed Electron exposes synchronous `encryptString` / `decryptString` (not `encryptStringAsync` / `decryptStringAsync`), so the main-process `SecretsBackend` keeps async `Promise`-based methods that wrap those calls; this contract does not depend on the Electron API version. If a secure backend is unavailable or Linux reports the weak plaintext fallback, secrets live in memory for the session only, `persisted: false` is reported, and they are never written in plaintext (ADR-004).
- Settings export/import excludes secrets. History export includes local entries only; remote NCBI history is regenerable and excluded. Import validates version, shape, sizes, and path references before merging.
- Raw history snapshots are capped at 2 MiB. History index is capped at 5 MiB and 500 entries; pruning is oldest-first with a 180-day retention target.
- File permissions use the platform default for userData, with owner-only mode applied where the OS supports it. No personal data or secrets are committed to the repository.

## 9. Cross-platform concerns and failure modes

| Area | Concern | Required behavior |
|---|---|---|
| Windows | `.exe` vs `.cmd`/`.bat`; case-insensitive PATH; spaces in paths | Prefer `.exe`; narrow fixed-argv adapter for wrappers; quote paths through one tested function; never use `shell: true`. |
| Windows | Package signing and SmartScreen | `electron-builder` NSIS/portable artifacts with signing hooks; unsigned dev builds documented as local-only. |
| macOS | Gatekeeper quarantine, Keychain prompts, code signing/notarization | Document expected first-run flow; `safeStorage` requires consistent signing identity. |
| macOS/Linux | Scripts without execute bit or missing shebang/interpreter | Diagnostics reports `BINARY_NOT_EXECUTABLE` or missing interpreter; no silent `sh script` fallback. |
| Linux | No secret service; Wayland; AppImage sandbox | `safeStorage` fallback detected and memory-only; window sizing behavior documented; diagnostics distinguishes environment limits from app bugs. |
| All | Missing Entrez Direct | `BINARY_NOT_FOUND` listing tool alias and discovery sources checked; Settings opens binary configuration. |
| All | Invalid or oversized XML | `INVALID_XML` or `PARSER_LIMIT_EXCEEDED`; raw text still available in raw view; no renderer parse. |
| All | Non-zero exit or signal | `COMMAND_FAILED` / `COMMAND_TERMINATED` with stage index and bounded stderr preview; partial output marked incomplete. |
| All | Partial output on success-like exit | Parser warnings indicate truncated or unexpected structure; result includes truncation flags. |
| All | Network/rate-limit failures from NCBI | EDirect internal retries are left intact; app recognizes error documents as `RATE_LIMITED` or `UPSTREAM_ERROR` and offers manual retry only when appropriate. |
| All | Large results | Backpressure-aware stream piping, byte caps, row caps, virtualized tables, and export by reference. |
| All | Encoding | Child output is decoded as UTF-8 with replacement characters; raw view preserves captured bytes; parser normalizes CRLF to LF. |

## 10. Verification linkage

Every requirement in this document has a testable identifier in `docs/acceptance.md`. Stage gates require evidence in `docs/STATUS.md`: files inspected, commands run, and results. Automated verification is offline; `ENTREZ_LIVE_TEST=1` enables only the documented manual live smoke path.

## 11. Assumptions to verify during implementation

1. Installed EDirect versions differ in flag spelling and stdin conventions. The adapter module must be verified against pinned `-help` fixtures before Stage 2 completion; flags are not duplicated outside that module (ADR-006).
2. NCBI WebEnv lifetime is controlled by NCBI and is not guaranteed by this application; UI must treat remote history as possibly expired.
3. `safeStorage` backend availability varies on Linux; the memory-only fallback is a deliberate security decision, not a deferred bug.
4. Windows `.cmd`/`.bat` support is limited to the narrow token policy in ADR-003; advanced `xtract` variable syntax that requires `&` is not exposed by Free Command, and no other UI path exposes arbitrary `xtract` flags.
