// src/shared/app.ts
// Platform, settings, secrets, binary candidates, diagnostics, preview and progress contracts.

import type { ErrorCode } from './errors';

export type Platform = 'win32' | 'darwin' | 'linux';
export type ThemeMode = 'system' | 'light' | 'dark';
export type FetchFormat =
  | 'abstract'
  | 'apa'
  | 'docsum'
  | 'fasta'
  | 'gb'
  | 'gbc'
  | 'medline'
  | 'native'
  | 'pubmed'
  | 'text'
  | 'xml';

export interface AppSettings {
  schemaVersion: 1; // LIMITS.SCHEMA_VERSION
  binaryPath: string | null; // absolute file path or null, <= 1024 chars
  binaryDirectory: string | null; // absolute directory path or null, <= 1024 chars
  allowWindowsScriptWrappers: boolean; // default true; .exe is always preferred
  timeoutMs: number; // default 30000
  stdoutLimitBytes: number; // default 8388608
  stderrLimitBytes: number; // default 1048576
  maxRows: number; // default 1000
  defaultFetchFormat: FetchFormat; // default 'xml'
  theme: ThemeMode; // default 'system'
  locale: 'en';
}

export type SettingsUpdatePayload = Partial<Omit<AppSettings, 'schemaVersion' | 'locale'>>;

export type SecretStorageBackend =
  | 'keychain'
  | 'dpapi'
  | 'libsecret'
  | 'kwallet'
  | 'portal'
  | 'memory-only'
  | 'unknown';

export interface SecretStatus {
  apiKeyPresent: boolean;
  emailPresent: boolean;
  backend: SecretStorageBackend;
  persisted: boolean; // false means memory-only
}

export interface SecretsSetPayload {
  apiKey?: string; // 1..256 chars, no control chars; undefined = unchanged
  email?: string; // 1..254 chars, no control chars; undefined = unchanged
}

export type BinaryName = 'esearch' | 'esummary' | 'efetch' | 'elink' | 'epost' | 'einfo' | 'xtract' | 'nquire';
export type BinarySource = 'configuredPath' | 'configuredDirectory' | 'edirectHome' | 'path';
export type BinaryKind = 'exe' | 'script' | 'cmd' | 'bat' | 'unknown';

export interface BinaryCandidate {
  tool: BinaryName;
  path: string; // redacted display path (home replaced with ~ or %USERPROFILE%)
  source: BinarySource;
  kind: BinaryKind;
  readable: boolean;
  executable: boolean | null; // null on Windows for cmd/bat
  usable: boolean;
  reason?: string; // <= 256 chars, no secrets
  versionHint?: string; // <= LIMITS.MAX_DIAGNOSTIC_HINT_CHARS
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
  displayPath?: string; // redacted; absent on dry-run parse failure
  source?: BinarySource;
  argv: string[]; // exact validated argument array, no secrets
}

export interface CommandPreview {
  display: string; // <= LIMITS.MAX_FREE_PREVIEW_CHARS, never executed
  stages: CommandPreviewStage[];
  warnings: string[];
}

export interface CommandProgress {
  requestId: string;
  phase:
    | 'validating'
    | 'discovering'
    | 'spawning'
    | 'running'
    | 'parsing'
    | 'done'
    | 'error';
  percent?: number; // 0..100, omitted when indeterminate
  message: string; // <= 256 chars, no raw output
}

export interface CommandCancelPayload {
  targetRequestId: string; // PATTERNS.REQUEST_ID
}
