# entrez-gui — Type and Validation Contracts

Status: Stage 0 specification. Normative for `src/shared/**`; frozen after the Stage 0 gate. `src/shared` owns these declarations and their Zod schemas. Main, preload, renderer, and tests import from `src/shared`; no process redeclares a contract locally.

The declarations below are the contract, not implementation source. Runtime schemas must accept exactly these shapes and reject everything else.

## 1. Shared conventions

```ts
// src/shared/limits.ts
export const LIMITS = {
  API_VERSION: 1,
  SCHEMA_VERSION: 1,

  MAX_IPC_REQUEST_BYTES: 262_144,          // 256 KiB
  MAX_IPC_RESPONSE_BYTES: 41_943_040,      // 40 MiB

  DEFAULT_TIMEOUT_MS: 30_000,
  MIN_TIMEOUT_MS: 1_000,
  MAX_TIMEOUT_MS: 300_000,

  DEFAULT_STDOUT_LIMIT_BYTES: 8_388_608,   // 8 MiB
  MIN_STDOUT_LIMIT_BYTES: 1_024,
  MAX_STDOUT_LIMIT_BYTES: 33_554_432,      // 32 MiB

  DEFAULT_STDERR_LIMIT_BYTES: 1_048_576,   // 1 MiB
  MIN_STDERR_LIMIT_BYTES: 1_024,
  MAX_STDERR_LIMIT_BYTES: 4_194_304,       // 4 MiB

  DEFAULT_MAX_ROWS: 1_000,
  MIN_MAX_ROWS: 100,
  MAX_MAX_ROWS: 5_000,
  MAX_COLUMNS: 100,
  MAX_CELL_CHARS: 65_536,
  MAX_XML_NODES: 20_000,
  MAX_XML_DEPTH: 64,

  MAX_IDS: 10_000,
  MAX_ID_BYTES: 131_072,
  MAX_TERM_CHARS: 4_096,
  MAX_DB_CHARS: 32,

  MAX_FREE_COMMAND_CHARS: 4_096,
  MAX_FREE_STAGES: 8,
  MAX_FREE_TOKENS_PER_STAGE: 64,
  MAX_FREE_TOKEN_CHARS: 512,
  MAX_FREE_PREVIEW_CHARS: 8_192,

  MAX_HISTORY_ENTRIES: 500,
  MAX_HISTORY_INDEX_BYTES: 5_242_880,      // 5 MiB
  MAX_RAW_SNAPSHOT_BYTES: 2_097_152,       // 2 MiB
  HISTORY_RETENTION_DAYS: 180,

  MAX_SETTINGS_FILE_BYTES: 65_536,
  RESULT_CACHE_MAX_ENTRIES: 3,
  RESULT_CACHE_MAX_BYTES: 67_108_864,      // 64 MiB
  CANCEL_KILL_GRACE_MS: 2_000,
  MAX_DIAGNOSTIC_HINT_CHARS: 200,
  MAX_PREVIEW_TEXT_CHARS: 65_536,
  MAX_DETAILS_DEPTH: 4
} as const;

export const PATTERNS = {
  REQUEST_ID: '^[A-Za-z0-9_-]{8,64}$',
  DATABASE: '^[a-z][a-z0-9_.-]{1,31}$',
  UID: '^[A-Za-z0-9_.-]{1,64}$',
  ISO_DATE_TIME: '^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}(?:\\.\\d{1,3})?Z$',
  EDIRECT_DATE: '^\\d{4}(?:/\\d{2}(?:/\\d{2})?)?$',
  HISTORY_RAW_REF: '^[A-Za-z0-9_-]{1,64}\\.(?:txt|xml|json)$'
} as const;
```

## 2. Error and response shapes

```ts
// src/shared/errors.ts
export type ErrorCode =
  | 'VALIDATION_ERROR'
  | 'IPC_REJECTED'
  | 'BINARY_NOT_FOUND'
  | 'BINARY_NOT_EXECUTABLE'
  | 'UNSUPPORTED_BINARY_TYPE'
  | 'FORBIDDEN_EXECUTABLE'
  | 'FORBIDDEN_OPTION'
  | 'INVALID_FREE_COMMAND'
  | 'COMMAND_FAILED'
  | 'COMMAND_TERMINATED'
  | 'TIMEOUT'
  | 'CANCELLED'
  | 'OUTPUT_LIMIT_EXCEEDED'
  | 'INVALID_XML'
  | 'PARSER_LIMIT_EXCEEDED'
  | 'UPSTREAM_ERROR'
  | 'RATE_LIMITED'
  | 'NETWORK_ERROR'
  | 'STORAGE_ERROR'
  | 'SCHEMA_UNSUPPORTED'
  | 'IMPORT_INVALID'
  | 'EXPORT_CANCELLED'
  | 'EXPORT_FAILED'
  | 'SECRET_STORE_UNAVAILABLE'
  | 'NOT_FOUND'
  | 'INTERNAL_ERROR';

export type ErrorStage =
  | 'validation'
  | 'discovery'
  | 'spawn'
  | 'pipeline'
  | 'parse'
  | 'storage'
  | 'export'
  | 'ipc'
  | 'unknown';

export type SafePrimitive = string | number | boolean | null;
export type SafeValue = SafePrimitive | SafeValue[] | { [key: string]: SafeValue };

export interface NormalizedError {
  code: ErrorCode;
  message: string;                 // <= 512 chars, no secrets, no stack
  stage: ErrorStage;
  retryable: boolean;
  correlationId: string;           // PATTERNS.REQUEST_ID
  details?: SafeValue;             // depth <= LIMITS.MAX_DETAILS_DEPTH
}

export type IpcResult<T> =
  | { ok: true; data: T }
  | { ok: false; error: NormalizedError };

export interface IpcRequest<P> {
  apiVersion: 1;                   // LIMITS.API_VERSION
  requestId: string;               // PATTERNS.REQUEST_ID; unique per call
  payload: P;
}

export type EmptyPayload = Record<string, never>;

export interface CommandStageOutcome {
  index: number;
  exitCode: number | null;
  signal: string | null;
  killedBy: 'none' | 'timeout' | 'cancel' | 'output-limit' | 'pipeline-error';
}

export interface CommandExecutionMeta {
  startedAt: string;               // PATTERNS.ISO_DATE_TIME
  finishedAt: string;              // PATTERNS.ISO_DATE_TIME
  durationMs: number;              // finite, >= 0
  stageOutcomes: CommandStageOutcome[];
  stdoutBytes: number;
  stderrBytes: number;
}

export interface RawOutput {
  stdout: string;                  // UTF-8 decoded, bounded
  stderr: string;                  // UTF-8 decoded, bounded
  stdoutTruncated: boolean;
  stderrTruncated: boolean;
}

export interface ResultBase {
  requestId: string;
  warnings: string[];              // <= 32 items, each <= 256 chars
}

export interface CommandResultBase extends ResultBase {
  execution: CommandExecutionMeta;
  raw: RawOutput;
  preview: CommandPreview;
}
```

## 3. Platform, settings, secrets, and diagnostics

```ts
// src/shared/app.ts
export type Platform = 'win32' | 'darwin' | 'linux';
export type ThemeMode = 'system' | 'light' | 'dark';
export type FetchFormat =
  | 'abstract' | 'apa' | 'docsum' | 'fasta' | 'gb' | 'gbc'
  | 'medline' | 'native' | 'pubmed' | 'text' | 'xml';

export interface AppSettings {
  schemaVersion: 1;                // LIMITS.SCHEMA_VERSION
  binaryPath: string | null;       // absolute file path or null, <= 1024 chars
  binaryDirectory: string | null;  // absolute directory path or null, <= 1024 chars
  allowWindowsScriptWrappers: boolean; // default true; .exe is always preferred
  timeoutMs: number;               // default 30000
  stdoutLimitBytes: number;        // default 8388608
  stderrLimitBytes: number;        // default 1048576
  maxRows: number;                 // default 1000
  defaultFetchFormat: FetchFormat; // default 'xml'
  theme: ThemeMode;                // default 'system'
  locale: 'en';
}

export type SettingsUpdatePayload = Partial<Omit<AppSettings, 'schemaVersion' | 'locale'>>;

export type SecretStorageBackend =
  | 'keychain' | 'dpapi' | 'libsecret' | 'kwallet' | 'portal'
  | 'memory-only' | 'unknown';

export interface SecretStatus {
  apiKeyPresent: boolean;
  emailPresent: boolean;
  backend: SecretStorageBackend;
  persisted: boolean;              // false means memory-only
}

export interface SecretsSetPayload {
  apiKey?: string;                 // 1..256 chars, no control chars; undefined = unchanged
  email?: string;                  // 1..254 chars, no control chars; undefined = unchanged
}

export type BinaryName = 'esearch' | 'esummary' | 'efetch' | 'elink' | 'epost' | 'einfo' | 'xtract' | 'nquire';
export type BinarySource = 'configuredPath' | 'configuredDirectory' | 'edirectHome' | 'path';
export type BinaryKind = 'exe' | 'script' | 'cmd' | 'bat' | 'unknown';

export interface BinaryCandidate {
  tool: BinaryName;
  path: string;                    // redacted display path (home replaced with ~ or %USERPROFILE%)
  source: BinarySource;
  kind: BinaryKind;
  readable: boolean;
  executable: boolean | null;      // null on Windows for cmd/bat
  usable: boolean;
  reason?: string;                 // <= 256 chars, no secrets
  versionHint?: string;            // <= LIMITS.MAX_DIAGNOSTIC_HINT_CHARS
}

export interface DiagnosticIssue {
  code: ErrorCode;
  message: string;
  hint: string;
}

export interface DiagnosticsReport {
  platform: Platform;
  edirectHomeDisplay: string | null;
  pathDirectoryCount: number;
  secrets: SecretStatus;
  binaries: BinaryCandidate[];
  issues: DiagnosticIssue[];
}

export interface AppStatus {
  appVersion: string;
  apiVersion: 1;
  schemaVersion: 1;
  platform: Platform;
  resultCacheMaxEntries: number;
  resultCacheMaxBytes: number;
}

export interface CommandPreviewStage {
  tool: BinaryName;
  displayPath?: string;            // redacted; absent on dry-run parse failure
  source?: BinarySource;
  argv: string[];                  // exact validated argument array, no secrets
}

export interface CommandPreview {
  display: string;                 // <= LIMITS.MAX_FREE_PREVIEW_CHARS, never executed
  stages: CommandPreviewStage[];
  warnings: string[];
}

export interface CommandProgress {
  requestId: string;
  phase: 'validating' | 'discovering' | 'spawning' | 'running' | 'parsing' | 'done' | 'error';
  percent?: number;                // 0..100, omitted when indeterminate
  message: string;                 // <= 256 chars, no raw output
}

export interface CommandCancelPayload {
  targetRequestId: string;         // PATTERNS.REQUEST_ID
}
```

## 4. Search, Summary, Fetch, Links, and Epost

```ts
// src/shared/domain.ts
export interface SearchPayload {
  db: string;                      // free-form but validated by PATTERNS.DATABASE
  term: string;                    // 1..4096 chars
  retmax?: number;                 // 1..10000, default 20
  retstart?: number;               // 0..999999, default 0
  sort?: 'relevance' | 'pub date' | 'Author' | 'Journal' | 'Title' | 'Volume' | 'default';
  datetype?: 'pdat' | 'edat' | 'mdat';
  mindate?: string;                // PATTERNS.EDIRECT_DATE
  maxdate?: string;                // PATTERNS.EDIRECT_DATE
  useHistory?: boolean;            // default false
  webEnv?: string;                 // 1..512 chars, no controls
  queryKey?: number;               // integer 1..999999
  timeoutMs?: number;
  stdoutLimitBytes?: number;
  stderrLimitBytes?: number;
}

export interface SearchRecord { uid: string; title?: string; authors?: string[]; year?: string; }

export interface SearchResult extends CommandResultBase {
  db: string;
  count: number;
  retstart: number;
  retmax: number;
  ids: string[];                   // <= MAX_IDS
  records?: SearchRecord[];        // same order as ids; absent when summaries are unavailable
  queryTranslation?: string;       // <= 4096 chars
  webEnv?: string;
  queryKey?: number;
}

export interface SummaryPayload {
  db: string;
  ids?: string[];                  // 1..MAX_IDS; required unless webEnv+queryKey present
  webEnv?: string;
  queryKey?: number;
  retmax?: number;                 // 1..10000, default 20
  retstart?: number;               // 0..999999, default 0
  timeoutMs?: number;
  stdoutLimitBytes?: number;
  stderrLimitBytes?: number;
}

export interface SummaryRow {
  uid: string;
  fields: Record<string, SafeValue>;
}

export interface SummaryResult extends CommandResultBase {
  db: string;
  rows: SummaryRow[];              // <= settings.maxRows
  totalRows: number;
}

export interface FetchPayload {
  db: string;
  ids?: string[];                  // required unless webEnv+queryKey present
  webEnv?: string;
  queryKey?: number;
  format: FetchFormat;
  retmax?: number;                 // 1..10000, default 20
  retstart?: number;               // 0..999999, default 0
  timeoutMs?: number;
  stdoutLimitBytes?: number;
  stderrLimitBytes?: number;
}

export interface FetchResult extends CommandResultBase {
  db: string;
  format: FetchFormat;
  parser: ParserOutput;
  records: Array<Record<string, SafeValue>>; // <= settings.maxRows
  totalRecords: number;
}

export type LinkMode = 'neighbors' | 'target' | 'cited' | 'cites' | 'available';

export interface LinksPayload {
  db: string;
  mode: LinkMode;
  ids?: string[];                  // required for elink modes unless webEnv+queryKey present; not required for mode='available'
  webEnv?: string;
  queryKey?: number;
  targetDb?: string;               // required when mode='target'; validated as DATABASE
  timeoutMs?: number;
  stdoutLimitBytes?: number;
  stderrLimitBytes?: number;
}

// Normative LinkMode semantics (backward-compatible: 'available' is additive):
// - mode='available' uses einfo -db <db>; ids, webEnv, and queryKey are not required and are ignored.
//   It populates availableTargets from the einfo output and leaves groups empty.
// - modes 'neighbors' | 'target' | 'cited' | 'cites' use elink and require ids or webEnv+queryKey;
//   they populate groups and leave availableTargets empty.
// - mode='target' additionally requires targetDb; a missing targetDb fails validation with VALIDATION_ERROR.

export interface LinkPair {
  sourceUid: string;
  targetUids: string[];
}

export interface LinkGroup {
  sourceDb: string;
  targetDb: string;
  links: LinkPair[];               // <= settings.maxRows total links per result
  truncated: boolean;
}

export interface LinksResult extends CommandResultBase {
  mode: LinkMode;
  groups: LinkGroup[];
  availableTargets: string[];      // populated for mode='available' (einfo), otherwise []
}

export interface EpostPayload {
  db: string;
  ids: string[];                   // 1..MAX_IDS, newline-delimited on stdin
  label?: string;                  // 1..120 chars
  timeoutMs?: number;
  stdoutLimitBytes?: number;
  stderrLimitBytes?: number;
}

export interface EpostResult extends CommandResultBase {
  db: string;
  webEnv: string;
  queryKey: number;
  count: number;
  historyEntryId: string;
}
```

## 5. History

```ts
// src/shared/history.ts
export type HistoryOperation = 'search' | 'summary' | 'fetch' | 'links' | 'epost' | 'free';

export interface HistoryRequestSnapshot {
  operation: HistoryOperation;
  db: string;
  summary: string;                 // <= 512 chars, redacted display text
  params: Record<string, SafeValue>; // <= 32 keys, depth <= 4, no secrets
}

export interface HistorySummary {
  count: number;
  idsPreview: string[];            // <= 20
  format?: FetchFormat;
  truncated: boolean;
}

export interface HistoryEntryBase {
  id: string;                      // PATTERNS.REQUEST_ID
  label: string;                   // 1..120 chars
  db: string;
  createdAt: string;               // PATTERNS.ISO_DATE_TIME
  lastUsedAt: string;              // PATTERNS.ISO_DATE_TIME
}

export interface NcbiHistoryEntry extends HistoryEntryBase {
  kind: 'ncbi';
  webEnv: string;
  queryKey: number;
  count: number;
  query?: string;                  // <= 4096 chars
}

export interface LocalHistoryEntry extends HistoryEntryBase {
  kind: 'local';
  operation: HistoryOperation;
  request: HistoryRequestSnapshot;
  summary: HistorySummary;
  rawRef?: string;                 // PATTERNS.HISTORY_RAW_REF; relative to history/raw/
}

export type HistoryEntry = NcbiHistoryEntry | LocalHistoryEntry;

export type NewLocalHistoryEntry =
  Omit<LocalHistoryEntry, 'id' | 'createdAt' | 'lastUsedAt' | 'rawRef'> & {
    rawSnapshot?: string;          // <= LIMITS.MAX_RAW_SNAPSHOT_BYTES chars
  };

export interface HistorySavePayload {
  entry: NewLocalHistoryEntry;
}

export interface HistoryDeletePayload {
  historyId: string;
}

export interface HistoryTouchPayload {
  historyId: string;
}

export interface HistoryGetRawPayload {
  historyId: string;
}

export interface HistoryListResult extends ResultBase {
  entries: HistoryEntry[];         // <= LIMITS.MAX_HISTORY_ENTRIES
}

export interface HistoryMutationResult extends ResultBase {
  historyId: string;
  removed: boolean;
}

export interface HistoryGetRawResult extends ResultBase {
  raw: RawOutput;
}

export interface HistoryChangedEvent {
  reason: 'saved' | 'deleted' | 'cleared' | 'touched' | 'imported';
  historyId?: string;
}
```

## 6. Parser

```ts
// src/shared/parser.ts
export type ParserSchema =
  | 'esearch' | 'esummary' | 'efetch-pubmed' | 'efetch-docsum'
  | 'efetch-insdseq' | 'efetch-taxonomy' | 'elink' | 'elinks' | 'einfo'
  | 'epost' | 'generic-xml' | 'fasta' | 'genbank' | 'text';

export interface XmlNode {
  name: string;                    // <= 256 chars
  attributes: Record<string, string>;
  text: string;                    // <= 65536 chars
  children: XmlNode[];             // total nodes <= MAX_XML_NODES, depth <= MAX_XML_DEPTH
}

export interface ParserTable {
  columns: string[];               // <= MAX_COLUMNS
  rows: Array<Record<string, SafeValue>>; // <= settings.maxRows
  truncated: boolean;
}

export type RawTextFormat = 'text' | 'fasta' | 'genbank' | 'unknown';

export type ParserView =
  | { kind: 'tree'; root: XmlNode }
  | { kind: 'table'; table: ParserTable }
  | { kind: 'raw'; format: RawTextFormat; preview: string }; // preview <= MAX_PREVIEW_TEXT_CHARS

export interface ParserOutput {
  schema: ParserSchema;
  view: ParserView;
  recordCount: number;
  warnings: string[];              // <= 32 items, each <= 256 chars
}

export interface ParsePayload {
  text: string;                    // <= MAX_IPC_REQUEST_BYTES
  hint?: ParserSchema;
  maxRows?: number;                // 100..5000, default from settings
}

export interface ParseResult extends ResultBase {
  output: ParserOutput;
}
```

## 7. Free Command

```ts
// src/shared/free-command.ts
export type FreeCommandExecutable = Exclude<BinaryName, 'nquire'>;

export type FreeCommandErrorReason =
  | 'UNKNOWN_EXECUTABLE'
  | 'SHELL_METACHARACTER'
  | 'UNBALANCED_QUOTE'
  | 'EMPTY_STAGE'
  | 'TOO_MANY_STAGES'
  | 'TOO_MANY_TOKENS'
  | 'TOKEN_TOO_LONG'
  | 'MAX_LENGTH_EXCEEDED'
  | 'FORBIDDEN_OPTION'
  | 'MISSING_OPTION_VALUE'
  | 'NEWLINE_NOT_ALLOWED';

export interface FreeCommandErrorDetails {
  reason: FreeCommandErrorReason;
  position: number;                // zero-based character offset in the input text
  column: number;                  // one-based display column
  token?: string;                  // <= 512 chars, redacted
  executable?: FreeCommandExecutable;
  option?: string;                 // <= 64 chars
}

export interface FreeCommandStage extends CommandPreviewStage {
  tool: FreeCommandExecutable;
}

export interface FreeCommandPreview {
  stages: FreeCommandStage[];      // 1..8
  display: string;                 // <= MAX_FREE_PREVIEW_CHARS
  warnings: string[];
}

export interface FreeCommandPreviewPayload {
  text: string;                    // <= MAX_FREE_COMMAND_CHARS
}

export interface FreeCommandRunPayload extends FreeCommandPreviewPayload {
  dryRun?: boolean;                // default false
  timeoutMs?: number;
  stdoutLimitBytes?: number;
  stderrLimitBytes?: number;
}

export interface FreeCommandDryRunResult extends ResultBase {
  dryRun: true;
  preview: FreeCommandPreview;
}

export interface FreeCommandExecutedResult extends CommandResultBase {
  dryRun: false;
  preview: FreeCommandPreview;
  parser: ParserOutput;
}

export type FreeCommandRunResult = FreeCommandDryRunResult | FreeCommandExecutedResult;
```

The per-executable option allowlist is part of the shared contract and must be exposed as a frozen map with these minimum contents:

| Executable | Allowed option prefixes |
|---|---|
| `esearch` | `-db`, `-query`, `-spell`, `-translate`, `-component`, `-sort`, `-days`, `-mindate`, `-maxdate`, `-datetype`, `-released`, `-pub`, `-journal`, `-organism`, `-source`, `-molecule`, `-feature`, `-country`, `-location`, `-keyword`, `-purpose`, `-division`, `-status`, `-type`, `-class` |
| `esummary` | `-db`, `-id`, `-mode`, `-raw` |
| `efetch` | `-db`, `-id`, `-format`, `-mode`, `-style`, `-seq_start`, `-seq_stop`, `-strand`, `-forward`, `-revcomp`, `-chr_start`, `-chr_stop`, `-complexity`, `-extend`, `-extrafeat`, `-showgaps`, `-start`, `-stop`, `-raw`, `-express`, `-immediate` |
| `elink` | `-db`, `-id`, `-target`, `-related`, `-cited`, `-cites`, `-cmd`, `-name`, `-complete` |
| `epost` | `-db`, `-id`, `-format` |
| `einfo` | `-db`, `-dbs`, `-fields`, `-links` |
| `xtract` | `-pattern`, `-record`, `-element`, `-first`, `-last`, `-sep`, `-tab`, `-def`, `-block`, `-group`, `-subset`, `-if`, `-unless`, `-and`, `-or`, `-select`, `-wrp`, `-pkg`, `-set`, `-rec`, `-outline`, `-synopsis`, `-contour`, `-sort-fwd`, `-sort-rev`, `-num`, `-len`, `-upper`, `-lower`, `-title`, `-year`, `-month`, `-date`, `-author`, `-initials`, `-doi`, `-trim`, `-fasta`, `-revcomp` |

Any option not in the row for the stage executable is rejected with `FORBIDDEN_OPTION`. `xtract` flags that read or write files, execute programs, or fetch URLs are never included.

## 8. Export

```ts
// src/shared/export.ts
export type ExportFormat = 'txt' | 'xml' | 'csv' | 'tsv' | 'json';

export type ExportSource =
  | { kind: 'result'; resultId: string }
  | { kind: 'history'; historyId: string };

export interface ExportPayload {
  source: ExportSource;
  format: ExportFormat;
  defaultFilename: string;         // base name only, <= 120 chars, sanitized in main
  includeStderr?: boolean;         // default false
}

export interface ExportResult extends ResultBase {
  path: string;                    // absolute path chosen through native dialog
  bytesWritten: number;            // >= 0
  cancelled: false;
}

export interface SettingsExportDocumentV1 {
  kind: 'entrez-gui-settings';
  schemaVersion: 1;
  exportedAt: string;
  settings: AppSettings;           // secrets excluded
}

export interface HistoryExportDocumentV1 {
  kind: 'entrez-gui-history';
  schemaVersion: 1;
  exportedAt: string;
  entries: LocalHistoryEntry[];    // remote NCBI history and raw snapshots excluded
}

export interface SettingsImportPayload {
  document: SettingsExportDocumentV1;
}

export interface HistoryImportPayload {
  document: HistoryExportDocumentV1;
  mode: 'merge' | 'replace';
}
```

## 9. IPC channels and preload API

```ts
// src/shared/ipc.ts
export const IPC_REQUEST_CHANNELS = {
  APP_STATUS: 'app:status',
  SETTINGS_GET: 'settings:get',
  SETTINGS_UPDATE: 'settings:update',
  SETTINGS_RESET: 'settings:reset',
  SETTINGS_EXPORT_DOCUMENT: 'settings:exportDocument',
  SETTINGS_IMPORT_DOCUMENT: 'settings:importDocument',
  SECRETS_STATUS: 'secrets:status',
  SECRETS_SET: 'secrets:set',
  SECRETS_CLEAR: 'secrets:clear',
  DIAGNOSTICS_RUN: 'diagnostics:run',
  SEARCH_RUN: 'search:run',
  SUMMARY_RUN: 'summary:run',
  FETCH_RUN: 'fetch:run',
  LINKS_RUN: 'links:run',
  EPOST_RUN: 'epost:run',
  FREE_PREVIEW: 'free:preview',
  FREE_RUN: 'free:run',
  COMMAND_CANCEL: 'command:cancel',
  PARSER_PARSE: 'parser:parse',
  HISTORY_LIST: 'history:list',
  HISTORY_SAVE: 'history:save',
  HISTORY_DELETE: 'history:delete',
  HISTORY_CLEAR_LOCAL: 'history:clearLocal',
  HISTORY_TOUCH: 'history:touch',
  HISTORY_GET_RAW: 'history:getRaw',
  HISTORY_EXPORT_DOCUMENT: 'history:exportDocument',
  HISTORY_IMPORT_DOCUMENT: 'history:importDocument',
  EXPORT_SAVE: 'export:save'
} as const;

export const IPC_EVENT_CHANNELS = {
  COMMAND_PROGRESS: 'event:command-progress',
  SETTINGS_CHANGED: 'event:settings-changed',
  HISTORY_CHANGED: 'event:history-changed'
} as const;

export type IpcRequestChannel =
  (typeof IPC_REQUEST_CHANNELS)[keyof typeof IPC_REQUEST_CHANNELS];
export type IpcEventChannel =
  (typeof IPC_EVENT_CHANNELS)[keyof typeof IPC_EVENT_CHANNELS];

export interface IpcEvent<T> {
  channel: IpcEventChannel;
  payload: T;
}

export type Unsubscribe = () => void;

export interface EntrezGuiApi {
  readonly apiVersion: 1;

  app: {
    status(req: IpcRequest<EmptyPayload>): Promise<IpcResult<AppStatus>>;
  };

  settings: {
    get(req: IpcRequest<EmptyPayload>): Promise<IpcResult<AppSettings>>;
    update(req: IpcRequest<SettingsUpdatePayload>): Promise<IpcResult<AppSettings>>;
    reset(req: IpcRequest<EmptyPayload>): Promise<IpcResult<AppSettings>>;
    exportDocument(req: IpcRequest<EmptyPayload>): Promise<IpcResult<SettingsExportDocumentV1>>;
    importDocument(req: IpcRequest<SettingsImportPayload>): Promise<IpcResult<AppSettings>>;
  };

  secrets: {
    status(req: IpcRequest<EmptyPayload>): Promise<IpcResult<SecretStatus>>;
    set(req: IpcRequest<SecretsSetPayload>): Promise<IpcResult<SecretStatus>>;
    clear(req: IpcRequest<EmptyPayload>): Promise<IpcResult<SecretStatus>>;
  };

  diagnostics: {
    run(req: IpcRequest<EmptyPayload>): Promise<IpcResult<DiagnosticsReport>>;
  };

  search: { run(req: IpcRequest<SearchPayload>): Promise<IpcResult<SearchResult>> };
  summary: { run(req: IpcRequest<SummaryPayload>): Promise<IpcResult<SummaryResult>> };
  fetch: { run(req: IpcRequest<FetchPayload>): Promise<IpcResult<FetchResult>> };
  links: { run(req: IpcRequest<LinksPayload>): Promise<IpcResult<LinksResult>> };
  epost: { run(req: IpcRequest<EpostPayload>): Promise<IpcResult<EpostResult>> };

  free: {
    preview(req: IpcRequest<FreeCommandPreviewPayload>): Promise<IpcResult<FreeCommandPreview>>;
    run(req: IpcRequest<FreeCommandRunPayload>): Promise<IpcResult<FreeCommandRunResult>>;
  };

  commands: {
    cancel(req: IpcRequest<CommandCancelPayload>): Promise<IpcResult<{ cancelled: boolean }>>;
  };

  parser: {
    parse(req: IpcRequest<ParsePayload>): Promise<IpcResult<ParseResult>>;
  };

  history: {
    list(req: IpcRequest<EmptyPayload>): Promise<IpcResult<HistoryListResult>>;
    save(req: IpcRequest<HistorySavePayload>): Promise<IpcResult<HistoryMutationResult>>;
    delete(req: IpcRequest<HistoryDeletePayload>): Promise<IpcResult<HistoryMutationResult>>;
    clearLocal(req: IpcRequest<EmptyPayload>): Promise<IpcResult<{ removed: number }>>;
    touch(req: IpcRequest<HistoryTouchPayload>): Promise<IpcResult<HistoryMutationResult>>;
    getRaw(req: IpcRequest<HistoryGetRawPayload>): Promise<IpcResult<HistoryGetRawResult>>;
    exportDocument(req: IpcRequest<EmptyPayload>): Promise<IpcResult<HistoryExportDocumentV1>>;
    importDocument(req: IpcRequest<HistoryImportPayload>): Promise<IpcResult<HistoryListResult>>;
  };

  export: {
    save(req: IpcRequest<ExportPayload>): Promise<IpcResult<ExportResult>>;
  };

  events: {
    onProgress(callback: (event: CommandProgress) => void): Unsubscribe;
    onSettingsChanged(callback: (settings: AppSettings) => void): Unsubscribe;
    onHistoryChanged(callback: (event: HistoryChangedEvent) => void): Unsubscribe;
  };
}

declare global {
  interface Window {
    entrezGui: EntrezGuiApi;
  }
}
```

Preload must not expose `ipcRenderer`, `process`, `require`, `shell`, `fs`, `child_process`, or any channel string to the renderer. The renderer sees only `window.entrezGui`.

## 10. Persistence records

```ts
// src/shared/persistence.ts
export interface SettingsFileV1 {
  schemaVersion: 1;
  settings: AppSettings;
  updatedAt: string;
}

export interface SecretPlaintextV1 {
  schemaVersion: 1;
  apiKey?: string;
  email?: string;
}

export interface SecretsFileV1 {
  schemaVersion: 1;
  encryption: 'electron-safeStorage-v1';
  ciphertextBase64: string;        // base64 of Electron safeStorage.encryptString(SecretPlaintextV1); the installed API is synchronous (no encryptStringAsync) and is wrapped by the async main-process SecretsBackend
  updatedAt: string;
}

export interface HistoryIndexV1 {
  schemaVersion: 1;
  entries: HistoryEntry[];
  updatedAt: string;
}
```

Physical layout under `app.getPath('userData')`:

| File | Record | Notes |
|---|---|---|
| `settings.json` | `SettingsFileV1` | No secrets; atomic write; max 65,536 bytes. |
| `secrets.bin` | `SecretsFileV1` | Encrypted `SecretPlaintextV1`; owner-only where supported; no plaintext fallback. |
| `history/index.json` | `HistoryIndexV1` | Max 500 entries and 5 MiB. |
| `history/raw/<id>.txt` | raw snapshot bytes | Referenced only by `LocalHistoryEntry.rawRef`; max 2 MiB each. |
| `logs/*.log` | redacted structured lines | No environment dumps, secrets, or raw stdout/stderr. |

## 11. Validation rules and limits

All schemas are strict: unknown keys are rejected. All strings are valid UTF-8, contain no NUL, and are trimmed before validation. Numbers are finite integers unless stated otherwise.

| Input | Required rules |
|---|---|
| `IpcRequest<P>` | `apiVersion` exactly 1; `requestId` matches `PATTERNS.REQUEST_ID`; payload matches its route schema; serialized request <= 256 KiB. |
| All result responses | Serialized response <= 40 MiB; `warnings` <= 32 items; each warning <= 256 chars; no secret values. |
| `db` | Free-form validated by `PATTERNS.DATABASE`, normalized to lowercase. Known database hints are offered in the UI but are not a hard allowlist, so new NCBI databases work. |
| `term` | 1..4096 chars; no C0 control characters; allows brackets, quotes, `AND`, `OR`, and parentheses because it is passed as a single argv element. |
| IDs | Each matches `PATTERNS.UID`; 1..10,000 IDs per request; total UTF-8 bytes <= 131,072; duplicates removed deterministically in order. |
| `retmax` / `retstart` | `retmax` 1..10,000 default 20; `retstart` 0..999,999 default 0. |
| Date fields | `mindate`/`maxdate` match `PATTERNS.EDIRECT_DATE`; `datetype` is one of the three literals. |
| History references | `webEnv` 1..512 chars with no controls; `queryKey` integer 1..999,999; ids or history must be present as required per operation. |
| Timeouts and limits | `timeoutMs` 1,000..300,000 default 30,000; stdout 1,024..33,554,432 default 8,388,608; stderr 1,024..4,194,304 default 1,048,576; `maxRows` 100..5,000 default 1,000. |
| Settings | Paths absolute or null, <= 1,024 chars, no traversal segments in generated raw refs; enums fixed; `schemaVersion` not client-writable. |
| Secrets | `apiKey` 1..256 printable chars; `email` 1..254 printable chars; values never returned by `secrets.status`, `settings.get`, errors, exports, or logs. |
| Free Command text | 1..4,096 chars; no newline/CR/NUL; at most 8 stages and 64 tokens per stage; token <= 512 chars; display preview <= 8,192 chars. |
| Free Command tokens | First token of each stage must be an allowlisted executable. Unquoted tokens may contain only letters, digits, `_ . , : / = + - @ # [ ]`. Quoted tokens may additionally contain spaces and `"*"`, but never ampersand, percent, dollar, exclamation, caret, semicolon, angle brackets, parentheses, braces, question mark, backslash, or backtick. `\|` is a separator only outside quotes. |
| Free Command options | Must be in the per-executable allowlist above; value-taking options must have a following token; `-input`, `-transform`, `-output`, `-save`, `-split-by-*`, `-script`, `-exec`, and URL flags are always rejected. |
| Parser | Max 20,000 nodes, depth 64, 100 columns, 5,000 rows, 65,536 chars per cell; DTD/entity processing disabled; unknown roots use generic views. |
| History | Label 1..120 chars; `rawRef` matches `PATTERNS.HISTORY_RAW_REF` and stays inside `history/raw/`; index <= 500 entries / 5 MiB; raw snapshot <= 2 MiB. |
| Imports | `schemaVersion` must be 1; `kind` must match the document type; unknown future versions produce `SCHEMA_UNSUPPORTED`, shape errors produce `IMPORT_INVALID`. |
| Export | `format` in `txt/xml/csv/tsv/json`; `defaultFilename` base name only, <= 120 chars; main performs the native save dialog and writes; cancel yields `EXPORT_CANCELLED`. |
| Diagnostics | Display paths redact home/user profile; no full `process.env`, no secret values, no raw stderr in `DiagnosticIssue` messages. |

## 12. Implementation invariants for gate review

1. `src/shared/**` is the only place channel strings, limit numbers, error codes, and regexes are declared.
2. Every `ipcMain.handle` route validates sender, envelope, and payload before touching core, filesystem, or processes.
3. No code path returns secret values to the renderer or writes them to settings, history, exports, or logs.
4. No code path builds an EDirect command string; all commands are `argv: string[]` with `shell: false`.
5. Free Command dry-run never spawns; real runs return the same preview that was validated.
6. Every failed result has a `NormalizedError` with a stable code and a correlation ID.
7. Every persisted document carries `schemaVersion`, and migration is sequential and fail-closed.
8. Response payloads remain under 40 MiB; larger exports are written by main and returned as a path.
