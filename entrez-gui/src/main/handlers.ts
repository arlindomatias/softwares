/**
 * Main-process domain handlers (Stage 2). Owns wiring of core services.
 * No shell:true. No secret leakage.
 */
import * as fs from 'node:fs';
import * as path from 'node:path';
import { dialog, type BrowserWindow } from 'electron';
import type { RouteTable } from './ipc';
import { IPC_REQUEST_CHANNELS, IPC_EVENT_CHANNELS } from '../shared/ipc';
import { LIMITS } from '../shared/limits';
import type { NormalizedError, CommandExecutionMeta, RawOutput } from '../shared/errors';
import type { AppSettings, AppStatus, CommandPreview, CommandProgress, DiagnosticsReport, SettingsUpdatePayload, BinaryCandidate, BinaryName } from '../shared/app';
import { defaultSettings, applySettingsUpdate, parseSettingsImport, exportSettingsDocument, saveSettings } from './services/settingsService';
import type { SecretsBackend } from './services/secretsService';
import { discoverBinary, BINARY_TOOLS, redactDisplayPath } from '../core/discovery/binaryDiscovery';
import { buildSearchNquirePlan, buildSearchSummaryPlan, buildSearchHistoryPlan, buildSummaryPlan, buildFetchPlan, buildLinksPlan, buildEpostPlan, prepareNquireTerm, SearchTermError, PUBMED_MAX_RECORDS, SEARCH_SUMMARY_MAX_IDS } from '../core/commands/builders';
import { parseESearchResult, extractSearchRecords } from '../core/parser/searchResults';
import { parseFreeCommand } from '../core/freeCommand/parser';
import { parseEntrezText, detectUpstreamError, parseXmlSafe } from '../core/parser/xml';
import { isRecordlessFetchOutput, missingRequestedIds, missingIdsWarning, NO_RECORDS_WARNING } from '../core/parser/fetchOutput';
import type { ParserOutput } from '../shared/parser';
import { createRealRunner } from '../core/runner/realRunner';
import type { ProcessRunner, ProcessRunOptions, ProcessRunResult } from '../core/runner/types';
import { ResultCache } from '../core/cache/resultCache';
import type { LocalHistoryStore } from '../core/history/localHistoryStore';
import type { SearchPayload, SearchRecord, SearchResult, SummaryPayload, SummaryResult, FetchPayload, FetchResult, LinksPayload, LinksResult, EpostPayload, EpostResult } from '../shared/domain';
import type { FreeCommandRunPayload, FreeCommandPreviewPayload, FreeCommandRunResult } from '../shared/free-command';
import type { ParsePayload, ParseResult } from '../shared/parser';
import type { HistoryListResult, HistoryMutationResult, HistorySavePayload, HistoryDeletePayload, HistoryTouchPayload, HistoryGetRawPayload, LocalHistoryEntry, NcbiHistoryEntry, HistoryChangedEvent } from '../shared/history';
import type { ExportPayload, ExportResult, HistoryExportDocumentV1, HistoryImportPayload } from '../shared/export';
import { redactSecretValues, redactSecretValuesDeep } from '../core/redaction';
import { formatExportContent, sanitizeExportFilename } from '../core/export/formatExport';

export interface HandlerDeps {
  getWindow: () => BrowserWindow | null;
  userDataDir: string;
  settingsPath: string;
  getSettings: () => AppSettings;
  setSettings: (s: AppSettings) => void;
  secrets: SecretsBackend;
  historyStore: LocalHistoryStore;
  resultCache: ResultCache;
  runner?: ProcessRunner;
}

function nowIso(): string {
  return new Date().toISOString();
}

function stageOutcomesToSafe(run: ProcessRunResult): import('../shared/errors').SafeValue {
  return run.stageOutcomes.map((s) => {
    const o: Record<string, import('../shared/errors').SafeValue> = {
      index: s.index,
      exitCode: s.exitCode,
      signal: s.signal,
      killedBy: s.killedBy,
    };
    if (s.spawnErrorCode) o.spawnErrorCode = s.spawnErrorCode;
    return o;
  });
}

function makeExecution(startedAt: number, run: Pick<ProcessRunResult, 'stageOutcomes'>, stdoutBytes: number, stderrBytes: number): CommandExecutionMeta {
  return {
    startedAt: new Date(startedAt).toISOString(),
    finishedAt: nowIso(),
    durationMs: Math.max(0, Date.now() - startedAt),
    stageOutcomes: run.stageOutcomes.map((s) => ({
      index: s.index,
      exitCode: s.exitCode,
      signal: s.signal,
      killedBy: s.killedBy,
    })),
    stdoutBytes,
    stderrBytes,
  };
}

function rawFromRun(run: ProcessRunResult, maxStdout: number, maxStderr: number): RawOutput {
  return {
    stdout: run.stdout.toString('utf8'),
    stderr: run.stderr.toString('utf8'),
    stdoutTruncated: run.stdoutTruncated || run.outputLimited || run.stdout.length >= maxStdout,
    stderrTruncated: run.stderrTruncated || run.outputLimited || run.stderr.length >= maxStderr,
  };
}

function displayForStages(stages: { argv: string[] }[]): string {
  return stages.map((s) => s.argv.join(' ')).join(' | ');
}

function buildPreview(stages: { tool: BinaryName; argv: string[] }[], resolved: Map<string, BinaryCandidate | undefined>): CommandPreview {
  return {
    display: displayForStages(stages),
    stages: stages.map((s) => {
      const r = resolved.get(s.tool);
      return {
        tool: s.tool,
        argv: s.argv,
        ...(r ? { displayPath: redactDisplayPath(r.path, process.env.HOME ?? process.env.USERPROFILE ?? ''), source: r.source } : {}),
      };
    }),
    warnings: [],
  };
}

function emitEvent(win: BrowserWindow | null, channel: string, payload: unknown): void {
  if (!win || win.isDestroyed()) return;
  win.webContents.send(channel, payload);
}

function makeProgress(requestId: string, phase: CommandProgress['phase'], message: string): CommandProgress {
  return { requestId, phase, message };
}

interface DiscoveryFailure {
  error: NormalizedError;
}

async function resolveTool(
  tool: BinaryName,
  settings: AppSettings,
  requestId: string,
): Promise<{ candidate: BinaryCandidate } | DiscoveryFailure> {
  const outcome = discoverBinary(tool, {
    settings: { binaryPath: settings.binaryPath, binaryDirectory: settings.binaryDirectory, allowWindowsScriptWrappers: settings.allowWindowsScriptWrappers },
    env: { platform: process.platform as 'win32' | 'darwin' | 'linux', edirectHome: process.env.EDIRECT_HOME, pathEntries: (process.env.PATH ?? '').split(path.delimiter).filter(Boolean) },
    fs: {
      existsSync: (p: string) => fs.existsSync(p),
      statSync: (p: string) => {
        try { return fs.statSync(p); } catch { return null; }
      },
    },
  });
  if (outcome.resolved) return { candidate: outcome.resolved };
  const err = outcome.error ?? { code: 'BINARY_NOT_FOUND', message: `No ${tool} binary found` };
  const checkedSources = outcome.candidates.map((c) => {
    const entry: Record<string, import('../shared/errors').SafeValue> = {
      source: c.source,
      kind: c.kind,
      usable: c.usable,
      path: redactDisplayPath(c.path, process.env.HOME ?? process.env.USERPROFILE ?? ''),
    };
    if (c.reason !== undefined) entry.reason = c.reason;
    return entry;
  });
  const hint = 'Configure the Entrez Direct binary path or directory in Settings.';
  return {
    error: {
      code: err.code as NormalizedError['code'],
      message: err.message,
      stage: 'discovery',
      retryable: false,
      correlationId: requestId,
      details: { tool, checkedSources, hint },
    },
  };
}

function rejectWrapperTokens(argv: string[]): string | null {
  for (const token of argv) {
    if (/[&%!^]/.test(token)) return token;
  }
  return null;
}

function mapRunFailure(run: ProcessRunResult, correlationId: string, raw?: RawOutput): NormalizedError {
  const detailsBase: Record<string, import('../shared/errors').SafeValue> = {
    stageOutcomes: stageOutcomesToSafe(run),
    ...(raw ? { stdoutTruncated: raw.stdoutTruncated, stderrTruncated: raw.stderrTruncated } : {}),
    ...(raw && raw.stdout ? { partialStdout: raw.stdout.slice(0, 8192) } : {}),
    ...(raw && raw.stderr ? { partialStderr: raw.stderr.slice(0, 4096) } : {}),
  };
  if (run.cancelled) return { code: 'CANCELLED', message: 'Command cancelled', stage: 'spawn', retryable: false, correlationId, details: detailsBase };
  if (run.timedOut) return { code: 'TIMEOUT', message: 'Command timed out', stage: 'spawn', retryable: true, correlationId, details: detailsBase };
  if (run.outputLimited) return { code: 'OUTPUT_LIMIT_EXCEEDED', message: 'Output limit exceeded', stage: 'spawn', retryable: false, correlationId, details: detailsBase };
  // A stage killed by SIGPIPE is a symptom of a later stage failing: report the cause.
  const failures = run.stageOutcomes.filter((s) => s.exitCode !== 0 || s.killedBy === 'pipeline-error');
  const failed = failures.find((s) => s.signal !== 'SIGPIPE' && s.exitCode !== 141) ?? failures[0];
  if (failed) {
    const spawnCode = (failed as { spawnErrorCode?: string }).spawnErrorCode;
    const stderr = run.stderr.toString('utf8');
    const stdout = run.stdout.toString('utf8');
    const combined = `${stderr}\n${stdout}`;
    const codeFromStderr = spawnCode ?? (/\bENOENT\b/.test(stderr) ? 'ENOENT' : /\bEACCES\b|\bENOEXEC\b/.test(stderr) ? (/\bENOEXEC\b/.test(stderr) ? 'ENOEXEC' : 'EACCES') : undefined);
    if (codeFromStderr === 'ENOENT') return { code: 'BINARY_NOT_FOUND', message: 'Binary not found', stage: 'spawn', retryable: false, correlationId, details: { ...detailsBase, stageIndex: failed.index } };
    if (codeFromStderr === 'EACCES' || codeFromStderr === 'ENOEXEC') return { code: 'BINARY_NOT_EXECUTABLE', message: 'Binary not executable', stage: 'spawn', retryable: false, correlationId, details: { ...detailsBase, stageIndex: failed.index, spawnErrorCode: codeFromStderr } };
    if (/\b(ECONNREFUSED|ENOTFOUND|ECONNRESET|ETIMEDOUT|EHOSTUNREACH|ENETUNREACH)\b/i.test(combined)
      || /could not resolve host|network is unreachable|unable to connect|connection refused|connection timed out|failed to connect|name or service not known|temporary failure in name resolution/i.test(combined)) {
      return { code: 'NETWORK_ERROR', message: 'Network error while contacting NCBI', stage: 'spawn', retryable: true, correlationId, details: { ...detailsBase, stageIndex: failed.index } };
    }
    if (failed.signal) return { code: 'COMMAND_TERMINATED', message: `Command terminated by signal ${failed.signal}`, stage: 'spawn', retryable: true, correlationId, details: { ...detailsBase, stageIndex: failed.index } };
    return { code: 'COMMAND_FAILED', message: `Command failed with exit code ${failed.exitCode ?? 'unknown'}`, stage: 'spawn', retryable: true, correlationId, details: { ...detailsBase, stageIndex: failed.index, exitCode: failed.exitCode } };
  }
  return { code: 'COMMAND_FAILED', message: 'Command failed', stage: 'spawn', retryable: true, correlationId, details: detailsBase };
}

function successRun(run: ProcessRunResult): boolean {
  return !run.cancelled && !run.timedOut && !run.outputLimited && run.stageOutcomes.every((s) => s.exitCode === 0 && s.killedBy === 'none');
}

/** One controller and one deadline that cover every step of a multi-step operation. */
interface SearchSession {
  ac: AbortController;
  deadlineAt: number;
}

function sessionError(code: 'CANCELLED' | 'TIMEOUT', correlationId: string): NormalizedError {
  return code === 'CANCELLED'
    ? { code, message: 'Command cancelled', stage: 'spawn', retryable: false, correlationId }
    : { code, message: 'Command timed out', stage: 'spawn', retryable: true, correlationId };
}

function clampWarnings(warnings: string[]): string[] {
  return Array.from(new Set(warnings)).slice(0, 32).map((w) => w.slice(0, 256));
}

export function registerHandlers(routes: RouteTable, deps: HandlerDeps): void {
  const runner = deps.runner ?? createRealRunner();
  const inFlight = new Map<string, AbortController>();

  const getWin = () => deps.getWindow();
  const emitProgress = (requestId: string, phase: CommandProgress['phase'], message: string) => {
    emitEvent(getWin(), IPC_EVENT_CHANNELS.COMMAND_PROGRESS, makeProgress(requestId, phase, message));
  };

  const saveSettingsAndEmit = async (next: AppSettings): Promise<AppSettings> => {
    await saveSettings(deps.settingsPath, next);
    deps.setSettings(next);
    emitEvent(getWin(), IPC_EVENT_CHANNELS.SETTINGS_CHANGED, next);
    return next;
  };

  const ensureHistoryLoaded = async () => {
    const anyDeps = deps as unknown as { _historyLoaded?: boolean };
    if (!anyDeps._historyLoaded) {
      await deps.historyStore.load();
      anyDeps._historyLoaded = true;
    }
  };

  const getSecretValuesSafe = async (): Promise<string[]> => {
    try {
      const v = await deps.secrets.getSecretValues();
      return [v.apiKey, v.email].filter((x): x is string => typeof x === 'string' && x.length > 0);
    } catch {
      return [];
    }
  };

  const redactText = async (text: string): Promise<string> => redactSecretValues(text, await getSecretValuesSafe());
  const redactDeep = async <T>(value: T): Promise<T> => redactSecretValuesDeep(value, await getSecretValuesSafe());

  async function runPlan(
    requestId: string,
    plan: { stages: { tool: BinaryName; argv: string[]; stdin?: string }[]; display: string },
    timeoutMs: number,
    stdoutLimitBytes: number,
    stderrLimitBytes: number,
    session?: SearchSession,
  ): Promise<{ run: ProcessRunResult; preview: CommandPreview; resolved: Map<string, BinaryCandidate | undefined> } | { error: NormalizedError; preview?: CommandPreview }> {
    const settings = deps.getSettings();
    const resolved = new Map<string, BinaryCandidate | undefined>();
    emitProgress(requestId, 'discovering', 'Resolving binaries');

    for (const stage of plan.stages) {
      const r = await resolveTool(stage.tool, settings, requestId);
      if ('error' in r) {
        emitProgress(requestId, 'error', 'Binary resolution failed');
        return { error: r.error, preview: buildPreview(plan.stages, resolved) };
      }
      resolved.set(stage.tool, r.candidate);

      // Windows wrapper token safety (ADR-001)
      if (process.platform === 'win32' && /\.(cmd|bat)$/i.test(r.candidate.path)) {
        const bad = rejectWrapperTokens(stage.argv.slice(1));
        if (bad) {
          emitProgress(requestId, 'error', 'Validation failed');
          return {
            error: { code: 'VALIDATION_ERROR', message: 'Wrapper argument contains forbidden token', stage: 'validation', retryable: false, correlationId: requestId, details: { token: bad } },
            preview: buildPreview(plan.stages, resolved),
          };
        }
      }
    }

    const preview = buildPreview(plan.stages, resolved);

    // Env overlay: only NCBI_API_KEY and EMAIL when present (main-only, never argv/preview).
    // EMAIL is the variable Entrez Direct reads for the contact address.
    const envOverlay: Record<string, string> = {};
    try {
      const secretValues = await deps.secrets.getSecretValues();
      if (secretValues.apiKey) envOverlay.NCBI_API_KEY = secretValues.apiKey;
      if (secretValues.email) envOverlay.EMAIL = secretValues.email;
    } catch {
      // no secrets available
    }

    // A multi-step operation (Search) shares one AbortController and one deadline
    // across its steps; every other operation owns a controller per run.
    let stepTimeoutMs = timeoutMs;
    if (session) {
      if (session.ac.signal.aborted) {
        emitProgress(requestId, 'error', 'Command cancelled');
        return { error: sessionError('CANCELLED', requestId), preview };
      }
      stepTimeoutMs = session.deadlineAt - Date.now();
      if (stepTimeoutMs <= 0) {
        emitProgress(requestId, 'error', 'Command timed out');
        return { error: sessionError('TIMEOUT', requestId), preview };
      }
    }
    const ac = session ? session.ac : new AbortController();
    if (!session) inFlight.set(requestId, ac);
    emitProgress(requestId, 'spawning', 'Starting command');

    const options: ProcessRunOptions = {
      stages: plan.stages.map((s, index) => {
        const cand = resolved.get(s.tool)!;
        return {
          index,
          command: {
            argv: [cand.path, ...s.argv.slice(1)],
            stdin: 'pipe',
            windowsHide: true,
            env: envOverlay,
          },
        };
      }),
      input: plan.stages[0]?.stdin,
      timeoutMs: stepTimeoutMs,
      maxStdoutBytes: stdoutLimitBytes,
      maxStderrBytes: stderrLimitBytes,
      signal: ac.signal,
    };

    try {
      emitProgress(requestId, 'running', 'Running command');
      const run = await runner.run(options);
      return { run, preview, resolved };
    } finally {
      if (!session) inFlight.delete(requestId);
    }
  }

  function cacheResult(requestId: string, raw: RawOutput, structured?: unknown, formatHint?: string): void {
    const stdout = raw.stdout;
    const stderr = raw.stderr;
    deps.resultCache.set({
      resultId: requestId,
      createdAt: Date.now(),
      bytes: Buffer.byteLength(stdout, 'utf8') + Buffer.byteLength(stderr, 'utf8'),
      stdout,
      stderr,
      structured,
      formatHint,
    });
  }

  async function failFromRun(requestId: string, run: ProcessRunResult, stdoutLimitBytes: number, stderrLimitBytes: number): Promise<never> {
    const raw = rawFromRun(run, stdoutLimitBytes, stderrLimitBytes);
    const redactedRaw: RawOutput = {
      stdout: await redactText(raw.stdout),
      stderr: await redactText(raw.stderr),
      stdoutTruncated: raw.stdoutTruncated,
      stderrTruncated: raw.stderrTruncated,
    };
    const err = await redactDeep(mapRunFailure(run, requestId, redactedRaw));
    emitProgress(requestId, 'error', 'Command failed');
    throw Object.assign(new Error(err.message), { normalized: err });
  }

  // Cancel all in-flight commands on window close/dispose.
  const win = getWin();
  if (win && !win.isDestroyed()) {
    win.once('close', () => {
      for (const [, ac] of inFlight) {
        try { ac.abort(); } catch { /* ignore */ }
      }
      inFlight.clear();
    });
  }

  // --- app ---
  routes.set(IPC_REQUEST_CHANNELS.APP_STATUS, {
    channel: IPC_REQUEST_CHANNELS.APP_STATUS,
    schema: routes.get(IPC_REQUEST_CHANNELS.APP_STATUS)!.schema,
    handler: async () => {
      const status: AppStatus = {
        appVersion: '0.1.0',
        apiVersion: 1,
        schemaVersion: 1,
        platform: process.platform as AppStatus['platform'],
        resultCacheMaxEntries: LIMITS.RESULT_CACHE_MAX_ENTRIES,
        resultCacheMaxBytes: LIMITS.RESULT_CACHE_MAX_BYTES,
      };
      return status;
    },
  });

  // --- settings ---
  routes.set(IPC_REQUEST_CHANNELS.SETTINGS_GET, { channel: IPC_REQUEST_CHANNELS.SETTINGS_GET, schema: routes.get(IPC_REQUEST_CHANNELS.SETTINGS_GET)!.schema, handler: async () => deps.getSettings() });
  routes.set(IPC_REQUEST_CHANNELS.SETTINGS_UPDATE, { channel: IPC_REQUEST_CHANNELS.SETTINGS_UPDATE, schema: routes.get(IPC_REQUEST_CHANNELS.SETTINGS_UPDATE)!.schema, handler: async (payload, request) => { try { return await saveSettingsAndEmit(applySettingsUpdate(deps.getSettings(), payload as SettingsUpdatePayload)); } catch (e) { const msg = e instanceof Error ? e.message : 'Invalid settings'; throw Object.assign(new Error(msg), { normalized: { code: 'VALIDATION_ERROR', message: msg, stage: 'validation', retryable: false, correlationId: request.requestId } satisfies NormalizedError }); } } });
  routes.set(IPC_REQUEST_CHANNELS.SETTINGS_RESET, { channel: IPC_REQUEST_CHANNELS.SETTINGS_RESET, schema: routes.get(IPC_REQUEST_CHANNELS.SETTINGS_RESET)!.schema, handler: async () => saveSettingsAndEmit(defaultSettings()) });
  routes.set(IPC_REQUEST_CHANNELS.SETTINGS_EXPORT_DOCUMENT, { channel: IPC_REQUEST_CHANNELS.SETTINGS_EXPORT_DOCUMENT, schema: routes.get(IPC_REQUEST_CHANNELS.SETTINGS_EXPORT_DOCUMENT)!.schema, handler: async () => exportSettingsDocument(deps.getSettings()) });
  routes.set(IPC_REQUEST_CHANNELS.SETTINGS_IMPORT_DOCUMENT, { channel: IPC_REQUEST_CHANNELS.SETTINGS_IMPORT_DOCUMENT, schema: routes.get(IPC_REQUEST_CHANNELS.SETTINGS_IMPORT_DOCUMENT)!.schema, handler: async (payload, request) => { try { return await saveSettingsAndEmit(parseSettingsImport(payload)); } catch (e) { const msg = e instanceof Error ? e.message : 'Import failed'; const code = msg === 'SCHEMA_UNSUPPORTED' ? 'SCHEMA_UNSUPPORTED' : msg === 'IMPORT_INVALID' ? 'IMPORT_INVALID' : 'STORAGE_ERROR'; const stage = code === 'SCHEMA_UNSUPPORTED' || code === 'IMPORT_INVALID' ? 'validation' : 'storage'; throw Object.assign(new Error(msg), { normalized: { code, message: msg, stage, retryable: false, correlationId: request.requestId } satisfies NormalizedError }); } } });

  // --- secrets ---
  routes.set(IPC_REQUEST_CHANNELS.SECRETS_STATUS, { channel: IPC_REQUEST_CHANNELS.SECRETS_STATUS, schema: routes.get(IPC_REQUEST_CHANNELS.SECRETS_STATUS)!.schema, handler: async () => deps.secrets.getStatus() });
  routes.set(IPC_REQUEST_CHANNELS.SECRETS_SET, { channel: IPC_REQUEST_CHANNELS.SECRETS_SET, schema: routes.get(IPC_REQUEST_CHANNELS.SECRETS_SET)!.schema, handler: async (payload) => deps.secrets.set(payload as { apiKey?: string; email?: string }) });
  routes.set(IPC_REQUEST_CHANNELS.SECRETS_CLEAR, { channel: IPC_REQUEST_CHANNELS.SECRETS_CLEAR, schema: routes.get(IPC_REQUEST_CHANNELS.SECRETS_CLEAR)!.schema, handler: async () => deps.secrets.clear() });

  // --- diagnostics ---
  routes.set(IPC_REQUEST_CHANNELS.DIAGNOSTICS_RUN, {
    channel: IPC_REQUEST_CHANNELS.DIAGNOSTICS_RUN,
    schema: routes.get(IPC_REQUEST_CHANNELS.DIAGNOSTICS_RUN)!.schema,
    handler: async () => {
      const settings = deps.getSettings();
      const binaries: BinaryCandidate[] = [];
      const issues: DiagnosticsReport['issues'] = [];
      const home = process.env.HOME ?? process.env.USERPROFILE ?? '';
      for (const tool of BINARY_TOOLS) {
        const outcome = discoverBinary(tool, {
          settings: { binaryPath: settings.binaryPath, binaryDirectory: settings.binaryDirectory, allowWindowsScriptWrappers: settings.allowWindowsScriptWrappers },
          env: { platform: process.platform as 'win32' | 'darwin' | 'linux', edirectHome: process.env.EDIRECT_HOME, pathEntries: (process.env.PATH ?? '').split(path.delimiter).filter(Boolean) },
          fs: { existsSync: (p: string) => fs.existsSync(p), statSync: (p: string) => { try { return fs.statSync(p); } catch { return null; } } },
        });
        if (outcome.resolved) {
          binaries.push({ ...outcome.resolved, path: redactDisplayPath(outcome.resolved.path, home) });
        } else {
          for (const c of outcome.candidates) binaries.push({ ...c, path: redactDisplayPath(c.path, home) });
          if (outcome.error) {
            issues.push({ code: (outcome.error.code as NormalizedError['code']), message: `${tool}: ${outcome.error.message}`, hint: 'Configure binary path or directory in Settings.' });
          }
        }
      }
      const report: DiagnosticsReport = {
        platform: process.platform as DiagnosticsReport['platform'],
        edirectHomeDisplay: process.env.EDIRECT_HOME ? redactDisplayPath(process.env.EDIRECT_HOME, home) : null,
        pathDirectoryCount: (process.env.PATH ?? '').split(path.delimiter).filter(Boolean).length,
        secrets: await deps.secrets.getStatus(),
        binaries,
        issues,
      };
      return report;
    },
  });

  // --- parser ---
  routes.set(IPC_REQUEST_CHANNELS.PARSER_PARSE, {
    channel: IPC_REQUEST_CHANNELS.PARSER_PARSE,
    schema: routes.get(IPC_REQUEST_CHANNELS.PARSER_PARSE)!.schema,
    handler: async (payload, request) => {
      const p = payload as ParsePayload;
      const settings = deps.getSettings();
      const output = parseEntrezText(p.text, p.hint, p.maxRows ?? settings.maxRows);
      const result: ParseResult = { requestId: request.requestId, warnings: output.warnings, output };
      return result;
    },
  });

  // --- search ---
  // One direct ESearch request (nquire), one esummary for the page, and, when a
  // NCBI session cannot come from the request, an esearch | efetch | epost
  // pipeline. One AbortController and one deadline cover every step (ADR-008).
  routes.set(IPC_REQUEST_CHANNELS.SEARCH_RUN, {
    channel: IPC_REQUEST_CHANNELS.SEARCH_RUN,
    schema: routes.get(IPC_REQUEST_CHANNELS.SEARCH_RUN)!.schema,
    handler: async (payload, request) => {
      const p = payload as SearchPayload;
      const settings = deps.getSettings();
      const started = Date.now();
      emitProgress(request.requestId, 'validating', 'Validating request');
      const timeoutMs = p.timeoutMs ?? settings.timeoutMs;
      const stdoutLimit = p.stdoutLimitBytes ?? settings.stdoutLimitBytes;
      const stderrLimit = p.stderrLimitBytes ?? settings.stderrLimitBytes;
      const db = p.db.trim().toLowerCase();

      let nquirePlan: ReturnType<typeof buildSearchNquirePlan>;
      try {
        prepareNquireTerm(p.term);
        nquirePlan = buildSearchNquirePlan(p, { useHistory: p.useHistory === true });
      } catch (e) {
        if (!(e instanceof SearchTermError)) throw e;
        emitProgress(request.requestId, 'error', 'Validation failed');
        throw Object.assign(new Error(e.message), {
          normalized: { code: 'VALIDATION_ERROR', message: e.message, stage: 'validation', retryable: false, correlationId: request.requestId } satisfies NormalizedError,
        });
      }

      const session: SearchSession = { ac: new AbortController(), deadlineAt: started + timeoutMs };
      inFlight.set(request.requestId, session.ac);
      try {
        const runs: ProcessRunResult[] = [];
        const previews: CommandPreview[] = [];

        const throwUpstream = (upstream: NonNullable<ReturnType<typeof detectUpstreamError>>, run: ProcessRunResult, redacted: RawOutput): never => {
          const err: NormalizedError = {
            code: upstream.code,
            message: upstream.message,
            stage: 'parse',
            retryable: upstream.code === 'NETWORK_ERROR',
            correlationId: request.requestId,
            details: { stageOutcomes: stageOutcomesToSafe(run), stdoutTruncated: redacted.stdoutTruncated, stderrTruncated: redacted.stderrTruncated, partialStdout: redacted.stdout.slice(0, 8192) },
          };
          emitProgress(request.requestId, 'error', 'Upstream error');
          throw Object.assign(new Error(err.message), { normalized: err });
        };

        // A step that must succeed: any failure ends the search.
        const mustRun = async (plan: ReturnType<typeof buildSearchNquirePlan>): Promise<{ run: ProcessRunResult; raw: RawOutput }> => {
          const out = await runPlan(request.requestId, plan, timeoutMs, stdoutLimit, stderrLimit, session);
          if ('error' in out) {
            emitProgress(request.requestId, 'error', 'Command failed');
            throw Object.assign(new Error(out.error.message), { normalized: await redactDeep(out.error) });
          }
          runs.push(out.run);
          previews.push(out.preview);
          const raw = rawFromRun(out.run, stdoutLimit, stderrLimit);
          const redacted: RawOutput = { ...raw, stdout: await redactText(raw.stdout), stderr: await redactText(raw.stderr) };
          if (!successRun(out.run)) await failFromRun(request.requestId, out.run, stdoutLimit, stderrLimit);
          return { run: out.run, raw: redacted };
        };

        // 1) ESearch through nquire: count, ordered IDs, translation, warnings, session.
        const first = await mustRun(nquirePlan);
        emitProgress(request.requestId, 'parsing', 'Parsing output');
        let parsed: ReturnType<typeof parseESearchResult>;
        try {
          parsed = parseESearchResult(first.raw.stdout);
        } catch (e) {
          const upstream = detectUpstreamError(first.raw.stdout);
          if (upstream) throwUpstream(upstream, first.run, first.raw);
          const err: NormalizedError = {
            code: 'INVALID_XML',
            message: `ESearch output is not valid eSearchResult XML: ${e instanceof Error ? e.message : 'parse error'}`.slice(0, 512),
            stage: 'parse',
            retryable: false,
            correlationId: request.requestId,
            details: { stageOutcomes: stageOutcomesToSafe(first.run), partialStdout: first.raw.stdout.slice(0, 8192) },
          };
          emitProgress(request.requestId, 'error', 'Parse failed');
          throw Object.assign(new Error(err.message), { normalized: err });
        }
        if (parsed.upstreamError) {
          const code = /rate limit/i.test(parsed.upstreamError) ? 'RATE_LIMITED' : 'UPSTREAM_ERROR';
          throwUpstream({ code, message: parsed.upstreamError.slice(0, 256) }, first.run, first.raw);
        }

        const count = parsed.count;
        const ids = parsed.ids;
        const retstart = parsed.retstart ?? p.retstart ?? 0;
        const retmax = parsed.retmax !== undefined && parsed.retmax > 0 ? parsed.retmax : (p.retmax ?? 20);
        let webEnv = parsed.webEnv;
        let queryKey = parsed.queryKey;
        const warnings: string[] = [...parsed.warnings];
        // The NCBI session of a PubMed search stops at 9,999 records: for larger
        // results it is replaced by a session that holds every record.
        if (p.useHistory && db === 'pubmed' && count > PUBMED_MAX_RECORDS) {
          webEnv = undefined;
          queryKey = undefined;
        }

        // 2) Summaries for the page. A failure here keeps the IDs; cancellation
        // and the overall timeout still end the search.
        let records: SearchRecord[] | undefined;
        if (ids.length > SEARCH_SUMMARY_MAX_IDS) {
          warnings.push(`Titles, authors, and years are not loaded for more than ${SEARCH_SUMMARY_MAX_IDS} results per page; only IDs are shown.`);
        } else if (ids.length > 0) {
          const summaryWarning = (reason: string): void => { warnings.push(`Titles, authors, and years are unavailable: ${reason}`); };
          const out = await runPlan(request.requestId, buildSearchSummaryPlan(db, ids), timeoutMs, stdoutLimit, stderrLimit, session);
          if ('error' in out) {
            if (out.error.code === 'CANCELLED' || out.error.code === 'TIMEOUT') {
              emitProgress(request.requestId, 'error', 'Command failed');
              throw Object.assign(new Error(out.error.message), { normalized: await redactDeep(out.error) });
            }
            summaryWarning(`esummary could not start (${out.error.message}).`);
          } else {
            runs.push(out.run);
            previews.push(out.preview);
            if (out.run.cancelled || out.run.timedOut) await failFromRun(request.requestId, out.run, stdoutLimit, stderrLimit);
            const raw = rawFromRun(out.run, stdoutLimit, stderrLimit);
            const stdout = await redactText(raw.stdout);
            if (!successRun(out.run)) {
              summaryWarning(`esummary failed (${mapRunFailure(out.run, request.requestId).message}).`);
            } else if (raw.stdoutTruncated) {
              summaryWarning('esummary output exceeded the output limit.');
            } else {
              const upstream = detectUpstreamError(stdout);
              if (upstream) {
                summaryWarning(`esummary reported an error (${upstream.message}).`);
              } else {
                const outcome = extractSearchRecords(stdout, ids);
                if (outcome.ok) records = outcome.records;
                else summaryWarning(`${outcome.reason}.`);
              }
            }
          }
        }

        // 3) NCBI history session when the request did not return a usable one.
        if (p.useHistory && count > 0 && !(webEnv && queryKey !== undefined)) {
          const hist = await mustRun(buildSearchHistoryPlan(p));
          try {
            const { root } = parseXmlSafe(hist.raw.stdout);
            const w = root.children.find((c) => c.name === 'WebEnv')?.text;
            const qk = root.children.find((c) => c.name === 'QueryKey')?.text;
            if (w) webEnv = w;
            if (qk && Number.isFinite(Number(qk))) queryKey = Number(qk);
          } catch { /* history remains unavailable */ }
          if (!(webEnv && queryKey !== undefined)) warnings.push('The NCBI history session could not be created.');
        }

        const preview: CommandPreview = {
          display: previews.map((pv) => pv.display).join('\n'),
          stages: previews.flatMap((pv) => pv.stages),
          warnings: [],
        };
        let outcomeIndex = 0;
        const combined = { stageOutcomes: runs.flatMap((r) => r.stageOutcomes).map((o) => ({ ...o, index: outcomeIndex++ })) };
        const stderrBytes = runs.reduce((n, r) => n + r.stderr.length, 0);
        const result: SearchResult = {
          requestId: request.requestId,
          warnings: clampWarnings(warnings),
          execution: makeExecution(started, combined, first.raw.stdout.length, stderrBytes),
          raw: first.raw,
          preview,
          db: p.db,
          count,
          retstart,
          retmax,
          ids,
          ...(records ? { records } : {}),
          ...(parsed.queryTranslation ? { queryTranslation: parsed.queryTranslation } : {}),
          ...(webEnv ? { webEnv } : {}),
          ...(queryKey !== undefined && !Number.isNaN(queryKey) ? { queryKey } : {}),
        };
        cacheResult(request.requestId, first.raw, result, 'xml');

        if (p.useHistory && webEnv && queryKey !== undefined && !Number.isNaN(queryKey)) {
          await ensureHistoryLoaded();
          const entry: NcbiHistoryEntry = { id: request.requestId, label: p.term.slice(0, 120) || 'Search history', db: p.db, createdAt: nowIso(), lastUsedAt: nowIso(), kind: 'ncbi', webEnv, queryKey, count, query: p.term.slice(0, LIMITS.MAX_TERM_CHARS) };
          await deps.historyStore.saveNcbi(entry);
          emitEvent(getWin(), IPC_EVENT_CHANNELS.HISTORY_CHANGED, { reason: 'saved', historyId: entry.id } satisfies HistoryChangedEvent);
        }

        emitProgress(request.requestId, 'done', 'Done');
        return result;
      } finally {
        inFlight.delete(request.requestId);
      }
    },
  });

  // --- summary ---
  routes.set(IPC_REQUEST_CHANNELS.SUMMARY_RUN, {
    channel: IPC_REQUEST_CHANNELS.SUMMARY_RUN,
    schema: routes.get(IPC_REQUEST_CHANNELS.SUMMARY_RUN)!.schema,
    handler: async (payload, request) => {
      const p = payload as SummaryPayload;
      const settings = deps.getSettings();
      const plan = buildSummaryPlan(p);
      const started = Date.now();
      emitProgress(request.requestId, 'validating', 'Validating request');
      const out = await runPlan(request.requestId, plan, p.timeoutMs ?? settings.timeoutMs, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      if ('error' in out) { emitProgress(request.requestId, 'error', 'Command failed'); throw Object.assign(new Error(out.error.message), { normalized: await redactDeep(out.error) }); }
      const { run, preview } = out;
      const raw = rawFromRun(run, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      const redactedRaw = { ...raw, stdout: await redactText(raw.stdout), stderr: await redactText(raw.stderr) };
      if (!successRun(run)) await failFromRun(request.requestId, run, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      emitProgress(request.requestId, 'parsing', 'Parsing output');
      const upstream = detectUpstreamError(redactedRaw.stdout);
      if (upstream) { const err: NormalizedError = { code: upstream.code, message: upstream.message, stage: 'parse', retryable: upstream.code === 'NETWORK_ERROR', correlationId: request.requestId, details: { stageOutcomes: stageOutcomesToSafe(run), stdoutTruncated: redactedRaw.stdoutTruncated, stderrTruncated: redactedRaw.stderrTruncated, partialStdout: redactedRaw.stdout.slice(0, 8192) } }; emitProgress(request.requestId, 'error', 'Upstream error'); throw Object.assign(new Error(err.message), { normalized: err }); }
      const parser = parseEntrezText(redactedRaw.stdout, 'esummary', settings.maxRows);
      const rows = parser.view.kind === 'table' ? parser.view.table.rows : [];
      const result: SummaryResult = {
        requestId: request.requestId,
        warnings: parser.warnings,
        execution: makeExecution(started, run, redactedRaw.stdout.length, redactedRaw.stderr.length),
        raw: redactedRaw,
        preview,
        db: p.db,
        rows: rows.map((r) => {
          const rec = r as Record<string, unknown>;
          const uid = String(rec.uid ?? rec.Id ?? rec.UID ?? '');
          return { uid, fields: rec as unknown as Record<string, import('../shared/errors').SafeValue> };
        }),
        totalRows: rows.length,
      };
      cacheResult(request.requestId, redactedRaw, result, 'xml');
      emitProgress(request.requestId, 'done', 'Done');
      return result;
    },
  });

  // --- fetch ---
  routes.set(IPC_REQUEST_CHANNELS.FETCH_RUN, {
    channel: IPC_REQUEST_CHANNELS.FETCH_RUN,
    schema: routes.get(IPC_REQUEST_CHANNELS.FETCH_RUN)!.schema,
    handler: async (payload, request) => {
      const p = payload as FetchPayload;
      const settings = deps.getSettings();
      const plan = buildFetchPlan(p);
      const started = Date.now();
      emitProgress(request.requestId, 'validating', 'Validating request');
      const out = await runPlan(request.requestId, plan, p.timeoutMs ?? settings.timeoutMs, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      if ('error' in out) { emitProgress(request.requestId, 'error', 'Command failed'); throw Object.assign(new Error(out.error.message), { normalized: await redactDeep(out.error) }); }
      const { run, preview } = out;
      const raw = rawFromRun(run, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      const redactedRaw = { ...raw, stdout: await redactText(raw.stdout), stderr: await redactText(raw.stderr) };
      if (!successRun(run)) await failFromRun(request.requestId, run, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      emitProgress(request.requestId, 'parsing', 'Parsing output');
      const upstream = detectUpstreamError(redactedRaw.stdout);
      if (upstream) { const err: NormalizedError = { code: upstream.code, message: upstream.message, stage: 'parse', retryable: upstream.code === 'NETWORK_ERROR', correlationId: request.requestId, details: { stageOutcomes: stageOutcomesToSafe(run), stdoutTruncated: redactedRaw.stdoutTruncated, stderrTruncated: redactedRaw.stderrTruncated, partialStdout: redactedRaw.stdout.slice(0, 8192) } }; emitProgress(request.requestId, 'error', 'Upstream error'); throw Object.assign(new Error(err.message), { normalized: err }); }
      if (isRecordlessFetchOutput(redactedRaw.stdout)) {
        // A successful run that holds no record (unknown ID, empty set): a normal result with a warning.
        const emptyParser: ParserOutput = { schema: 'text', view: { kind: 'raw', format: 'text', preview: redactedRaw.stdout.slice(0, LIMITS.MAX_PREVIEW_TEXT_CHARS) }, recordCount: 0, warnings: [] };
        const emptyResult: FetchResult = {
          requestId: request.requestId,
          warnings: [NO_RECORDS_WARNING],
          execution: makeExecution(started, run, redactedRaw.stdout.length, redactedRaw.stderr.length),
          raw: redactedRaw,
          preview,
          db: p.db,
          format: p.format,
          parser: emptyParser,
          records: [],
          totalRecords: 0,
        };
        cacheResult(request.requestId, redactedRaw, emptyResult, p.format);
        emitProgress(request.requestId, 'done', 'Done');
        return emptyResult;
      }
      const parser = parseEntrezText(redactedRaw.stdout, undefined, settings.maxRows);
      const fetchWarnings = [...parser.warnings];
      if (p.format === 'xml' && p.db.trim().toLowerCase() === 'pubmed' && p.ids && p.ids.length > 0 && parser.schema === 'efetch-pubmed' && parser.view.kind === 'table' && !parser.view.table.truncated && !redactedRaw.stdoutTruncated) {
        const pmids = parser.view.table.rows.map((r) => (typeof r.pmid === 'string' ? r.pmid.trim() : ''));
        if (pmids.length > 0 && pmids.every((id) => id !== '')) {
          const window = p.ids.slice(Math.max(0, p.retstart ?? 0), Math.max(0, p.retstart ?? 0) + Math.max(1, p.retmax ?? 20));
          const missing = missingRequestedIds(window, new Set(pmids), redactedRaw.stdout);
          if (missing.length > 0) fetchWarnings.push(missingIdsWarning(missing));
        }
      }
      const records: Array<Record<string, unknown>> = parser.view.kind === 'table'
        ? (parser.view.table.rows as Array<Record<string, unknown>>)
        : parser.view.kind === 'raw'
          ? [{ raw: parser.view.preview }]
          : [{ root: (parser.view.kind === 'tree' ? parser.view.root.name : 'xml') }];
      const result: FetchResult = {
        requestId: request.requestId,
        warnings: clampWarnings(fetchWarnings),
        execution: makeExecution(started, run, redactedRaw.stdout.length, redactedRaw.stderr.length),
        raw: redactedRaw,
        preview,
        db: p.db,
        format: p.format,
        parser,
        records: records as unknown as FetchResult['records'],
        totalRecords: parser.recordCount,
      };
      cacheResult(request.requestId, redactedRaw, result, p.format);
      emitProgress(request.requestId, 'done', 'Done');
      return result;
    },
  });

  // --- links ---
  routes.set(IPC_REQUEST_CHANNELS.LINKS_RUN, {
    channel: IPC_REQUEST_CHANNELS.LINKS_RUN,
    schema: routes.get(IPC_REQUEST_CHANNELS.LINKS_RUN)!.schema,
    handler: async (payload, request) => {
      const p = payload as LinksPayload;
      const settings = deps.getSettings();
      const plan = buildLinksPlan(p);
      const started = Date.now();
      emitProgress(request.requestId, 'validating', 'Validating request');
      const out = await runPlan(request.requestId, plan, p.timeoutMs ?? settings.timeoutMs, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      if ('error' in out) { emitProgress(request.requestId, 'error', 'Command failed'); throw Object.assign(new Error(out.error.message), { normalized: await redactDeep(out.error) }); }
      const { run, preview } = out;
      const raw = rawFromRun(run, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      const redactedRaw = { ...raw, stdout: await redactText(raw.stdout), stderr: await redactText(raw.stderr) };
      if (!successRun(run)) await failFromRun(request.requestId, run, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      emitProgress(request.requestId, 'parsing', 'Parsing output');
      const upstream = detectUpstreamError(redactedRaw.stdout);
      if (upstream) { const err: NormalizedError = { code: upstream.code, message: upstream.message, stage: 'parse', retryable: upstream.code === 'NETWORK_ERROR', correlationId: request.requestId, details: { stageOutcomes: stageOutcomesToSafe(run), stdoutTruncated: redactedRaw.stdoutTruncated, stderrTruncated: redactedRaw.stderrTruncated, partialStdout: redactedRaw.stdout.slice(0, 8192) } }; emitProgress(request.requestId, 'error', 'Upstream error'); throw Object.assign(new Error(err.message), { normalized: err }); }
      const parser = parseEntrezText(redactedRaw.stdout, p.mode === 'available' ? 'einfo' : 'elink', settings.maxRows);
      const groups: Array<{ sourceDb: string; targetDb: string; links: Array<{ sourceUid: string; targetUids: string[] }>; truncated: boolean }> = [];
      const availableTargets: string[] = [];
      try {
        const { root } = parseXmlSafe(redactedRaw.stdout);
        if (p.mode === 'available' && root.name === 'eInfoResult') {
          // Current EDirect einfo: DbInfo > LinkList > Link > DbTo.
          const dbInfo = root.children.find((c) => c.name === 'DbInfo');
          const linkList = (dbInfo ? dbInfo.children.find((c) => c.name === 'LinkList') : root.children.find((c) => c.name === 'LinkList'));
          if (linkList) {
            for (const link of linkList.children.filter((c) => c.name === 'Link')) {
              const dbTo = link.children.find((c) => c.name === 'DbTo')?.text;
              if (dbTo) availableTargets.push(dbTo);
            }
          }
        }
        if (p.mode !== 'available' && root.name === 'ENTREZ_DIRECT') {
          // EDirect elink prints the target database and a flattened list of
          // linked UIDs as an ENTREZ_DIRECT message.
          const targetDb = root.children.find((c) => c.name === 'Db')?.text ?? p.targetDb ?? p.db;
          const targetUids = root.children.filter((c) => c.name === 'Id').map((c) => c.text).filter(Boolean);
          const sourceIds = p.ids ?? [];
          const sourceUid = sourceIds.length === 1 ? sourceIds[0] : sourceIds.join(',');
          if (targetUids.length > 0) {
            groups.push({ sourceDb: p.db, targetDb, links: [{ sourceUid, targetUids }], truncated: false });
          }
        }
        const linkSets = root.children.filter((c) => c.name === 'LinkSet');
        for (const ls of linkSets) {
          const dbFrom = ls.children.find((c) => c.name === 'DbFrom')?.text ?? p.db;
          if (p.mode === 'available') {
            // Legacy LinkInfo output (kept for compatibility).
            for (const info of ls.children.filter((c) => c.name === 'LinkInfo')) {
              const dbTo = info.children.find((c) => c.name === 'DbTo')?.text;
              if (dbTo) availableTargets.push(dbTo);
            }
            if (ls.children.some((c) => c.name === 'DbTo') && !ls.children.some((c) => c.name === 'LinkInfo')) {
              for (const n of ls.children.filter((c) => c.name === 'DbTo')) { if (n.text) availableTargets.push(n.text); }
            }
          } else {
            // elink modes: populate groups only; availableTargets remain empty.
            const idList = ls.children.find((c) => c.name === 'IdList');
            const sourceIds = idList ? idList.children.filter((c) => c.name === 'Id').map((c) => c.text).filter(Boolean) : (p.ids ?? []);
            for (const ldb of ls.children.filter((c) => c.name === 'LinkSetDb')) {
              const dbTo = ldb.children.find((c) => c.name === 'DbTo')?.text ?? (p.targetDb ?? '');
              const targetUids = ldb.children.filter((c) => c.name === 'Link').map((l) => l.children.find((c) => c.name === 'Id')?.text ?? l.text).filter(Boolean);
              const links = sourceIds.length > 0
                ? [{ sourceUid: sourceIds[0] ?? '', targetUids }, ...sourceIds.slice(1).map((sid) => ({ sourceUid: sid, targetUids: [] as string[] }))]
                : [{ sourceUid: '', targetUids }];
              groups.push({ sourceDb: dbFrom, targetDb: dbTo, links, truncated: false });
            }
          }
        }
      } catch { /* leave groups/availableTargets empty */ }
      const result: LinksResult = {
        requestId: request.requestId,
        warnings: parser.warnings,
        execution: makeExecution(started, run, redactedRaw.stdout.length, redactedRaw.stderr.length),
        raw: redactedRaw,
        preview,
        mode: p.mode,
        groups,
        availableTargets: p.mode === 'available' ? Array.from(new Set(availableTargets)) : [],
      };
      cacheResult(request.requestId, redactedRaw, result, 'xml');
      emitProgress(request.requestId, 'done', 'Done');
      return result;
    },
  });

  // --- epost ---
  routes.set(IPC_REQUEST_CHANNELS.EPOST_RUN, {
    channel: IPC_REQUEST_CHANNELS.EPOST_RUN,
    schema: routes.get(IPC_REQUEST_CHANNELS.EPOST_RUN)!.schema,
    handler: async (payload, request) => {
      const p = payload as EpostPayload;
      const settings = deps.getSettings();
      const plan = buildEpostPlan(p);
      const started = Date.now();
      emitProgress(request.requestId, 'validating', 'Validating request');
      const out = await runPlan(request.requestId, plan, p.timeoutMs ?? settings.timeoutMs, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      if ('error' in out) { emitProgress(request.requestId, 'error', 'Command failed'); throw Object.assign(new Error(out.error.message), { normalized: await redactDeep(out.error) }); }
      const { run, preview } = out;
      const raw = rawFromRun(run, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      const redactedRaw = { ...raw, stdout: await redactText(raw.stdout), stderr: await redactText(raw.stderr) };
      if (!successRun(run)) await failFromRun(request.requestId, run, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      emitProgress(request.requestId, 'parsing', 'Parsing output');
      const upstream = detectUpstreamError(redactedRaw.stdout);
      if (upstream) { const err: NormalizedError = { code: upstream.code, message: upstream.message, stage: 'parse', retryable: upstream.code === 'NETWORK_ERROR', correlationId: request.requestId, details: { stageOutcomes: stageOutcomesToSafe(run), stdoutTruncated: redactedRaw.stdoutTruncated, stderrTruncated: redactedRaw.stderrTruncated, partialStdout: redactedRaw.stdout.slice(0, 8192) } }; emitProgress(request.requestId, 'error', 'Upstream error'); throw Object.assign(new Error(err.message), { normalized: err }); }
      const { root } = parseXmlSafe(redactedRaw.stdout);
      const webEnv = root.children.find((c) => c.name === 'WebEnv')?.text ?? '';
      const qk = root.children.find((c) => c.name === 'QueryKey')?.text ?? '0';
      const queryKey = Number(qk);
      const countNode = root.children.find((c) => c.name === 'Count')?.text;
      const count = countNode ? Number(countNode) : p.ids.length;
      const historyEntryId = request.requestId;
      await ensureHistoryLoaded();
      const entry: NcbiHistoryEntry = { id: historyEntryId, label: p.label ?? `epost ${p.db}`, db: p.db, createdAt: nowIso(), lastUsedAt: nowIso(), kind: 'ncbi', webEnv, queryKey, count: Number.isFinite(count) ? count : p.ids.length };
      await deps.historyStore.saveNcbi(entry);
      emitEvent(getWin(), IPC_EVENT_CHANNELS.HISTORY_CHANGED, { reason: 'saved', historyId: historyEntryId } satisfies HistoryChangedEvent);
      const result: EpostResult = {
        requestId: request.requestId, warnings: [], execution: makeExecution(started, run, redactedRaw.stdout.length, redactedRaw.stderr.length), raw: redactedRaw, preview,
        db: p.db, webEnv, queryKey, count: Number.isFinite(count) ? count : p.ids.length, historyEntryId,
      };
      cacheResult(request.requestId, redactedRaw, result, 'xml');
      emitProgress(request.requestId, 'done', 'Done');
      return result;
    },
  });

  // --- free preview/run ---
  routes.set(IPC_REQUEST_CHANNELS.FREE_PREVIEW, {
    channel: IPC_REQUEST_CHANNELS.FREE_PREVIEW,
    schema: routes.get(IPC_REQUEST_CHANNELS.FREE_PREVIEW)!.schema,
    handler: async (payload) => {
      const p = payload as FreeCommandPreviewPayload;
      return parseFreeCommand(p.text);
    },
  });

  routes.set(IPC_REQUEST_CHANNELS.FREE_RUN, {
    channel: IPC_REQUEST_CHANNELS.FREE_RUN,
    schema: routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.schema,
    handler: async (payload, request) => {
      const p = payload as FreeCommandRunPayload;
      const settings = deps.getSettings();
      const preview = parseFreeCommand(p.text);
      if (p.dryRun) {
        const result: FreeCommandRunResult = { requestId: request.requestId, warnings: preview.warnings, dryRun: true, preview };
        return result;
      }
      const plan = { stages: preview.stages.map((s) => ({ tool: s.tool as BinaryName, argv: s.argv })), display: preview.display };
      const started = Date.now();
      emitProgress(request.requestId, 'validating', 'Validating request');
      const out = await runPlan(request.requestId, plan, p.timeoutMs ?? settings.timeoutMs, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      if ('error' in out) { emitProgress(request.requestId, 'error', 'Command failed'); throw Object.assign(new Error(out.error.message), { normalized: await redactDeep(out.error) }); }
      const { run } = out;
      const raw = rawFromRun(run, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      const redactedRaw = { ...raw, stdout: await redactText(raw.stdout), stderr: await redactText(raw.stderr) };
      if (!successRun(run)) await failFromRun(request.requestId, run, p.stdoutLimitBytes ?? settings.stdoutLimitBytes, p.stderrLimitBytes ?? settings.stderrLimitBytes);
      emitProgress(request.requestId, 'parsing', 'Parsing output');
      const parser = parseEntrezText(redactedRaw.stdout, undefined, settings.maxRows);
      const result: FreeCommandRunResult = {
        requestId: request.requestId,
        warnings: [...preview.warnings, ...parser.warnings].slice(0, 32),
        execution: makeExecution(started, run, redactedRaw.stdout.length, redactedRaw.stderr.length),
        raw: redactedRaw,
        preview, // same validated preview as dry-run
        dryRun: false,
        parser,
      };
      cacheResult(request.requestId, redactedRaw, result, 'text');
      emitProgress(request.requestId, 'done', 'Done');
      return result;
    },
  });

  // --- command cancel ---
  routes.set(IPC_REQUEST_CHANNELS.COMMAND_CANCEL, {
    channel: IPC_REQUEST_CHANNELS.COMMAND_CANCEL,
    schema: routes.get(IPC_REQUEST_CHANNELS.COMMAND_CANCEL)!.schema,
    handler: async (payload) => {
      const p = payload as { targetRequestId: string };
      const ac = inFlight.get(p.targetRequestId);
      if (!ac) return { cancelled: false };
      ac.abort();
      return { cancelled: true };
    },
  });

  // --- history ---
  routes.set(IPC_REQUEST_CHANNELS.HISTORY_LIST, {
    channel: IPC_REQUEST_CHANNELS.HISTORY_LIST,
    schema: routes.get(IPC_REQUEST_CHANNELS.HISTORY_LIST)!.schema,
    handler: async (_payload, request) => {
      await ensureHistoryLoaded();
      const entries = await deps.historyStore.list();
      return { requestId: request.requestId, warnings: [], entries } satisfies HistoryListResult;
    },
  });

  routes.set(IPC_REQUEST_CHANNELS.HISTORY_SAVE, {
    channel: IPC_REQUEST_CHANNELS.HISTORY_SAVE,
    schema: routes.get(IPC_REQUEST_CHANNELS.HISTORY_SAVE)!.schema,
    handler: async (payload, request) => {
      await ensureHistoryLoaded();
      const p = payload as HistorySavePayload;
      const saved = await deps.historyStore.save(p.entry);
      emitEvent(getWin(), IPC_EVENT_CHANNELS.HISTORY_CHANGED, { reason: 'saved', historyId: saved.id } satisfies HistoryChangedEvent);
      return { requestId: request.requestId, warnings: [], historyId: saved.id, removed: false } satisfies HistoryMutationResult;
    },
  });

  routes.set(IPC_REQUEST_CHANNELS.HISTORY_DELETE, {
    channel: IPC_REQUEST_CHANNELS.HISTORY_DELETE,
    schema: routes.get(IPC_REQUEST_CHANNELS.HISTORY_DELETE)!.schema,
    handler: async (payload, request) => {
      await ensureHistoryLoaded();
      const p = payload as HistoryDeletePayload;
      const removed = await deps.historyStore.delete(p.historyId);
      emitEvent(getWin(), IPC_EVENT_CHANNELS.HISTORY_CHANGED, { reason: 'deleted', historyId: p.historyId } satisfies HistoryChangedEvent);
      return { requestId: request.requestId, warnings: [], historyId: p.historyId, removed } satisfies HistoryMutationResult;
    },
  });

  routes.set(IPC_REQUEST_CHANNELS.HISTORY_CLEAR_LOCAL, {
    channel: IPC_REQUEST_CHANNELS.HISTORY_CLEAR_LOCAL,
    schema: routes.get(IPC_REQUEST_CHANNELS.HISTORY_CLEAR_LOCAL)!.schema,
    handler: async (_payload, request) => {
      await ensureHistoryLoaded();
      const removed = await deps.historyStore.clearLocal();
      emitEvent(getWin(), IPC_EVENT_CHANNELS.HISTORY_CHANGED, { reason: 'cleared' } satisfies HistoryChangedEvent);
      return { requestId: request.requestId, warnings: [], removed };
    },
  });

  routes.set(IPC_REQUEST_CHANNELS.HISTORY_TOUCH, {
    channel: IPC_REQUEST_CHANNELS.HISTORY_TOUCH,
    schema: routes.get(IPC_REQUEST_CHANNELS.HISTORY_TOUCH)!.schema,
    handler: async (payload, request) => {
      await ensureHistoryLoaded();
      const p = payload as HistoryTouchPayload;
      await deps.historyStore.touch(p.historyId);
      emitEvent(getWin(), IPC_EVENT_CHANNELS.HISTORY_CHANGED, { reason: 'touched', historyId: p.historyId } satisfies HistoryChangedEvent);
      return { requestId: request.requestId, warnings: [], historyId: p.historyId, removed: false } satisfies HistoryMutationResult;
    },
  });

  routes.set(IPC_REQUEST_CHANNELS.HISTORY_GET_RAW, {
    channel: IPC_REQUEST_CHANNELS.HISTORY_GET_RAW,
    schema: routes.get(IPC_REQUEST_CHANNELS.HISTORY_GET_RAW)!.schema,
    handler: async (payload, request) => {
      await ensureHistoryLoaded();
      const p = payload as HistoryGetRawPayload;
      const raw = await deps.historyStore.getRaw(p.historyId);
      if (!raw) throw Object.assign(new Error('History raw not found'), { normalized: { code: 'NOT_FOUND', message: 'History raw snapshot not found', stage: 'storage', retryable: false, correlationId: request.requestId } satisfies NormalizedError });
      return raw;
    },
  });

  routes.set(IPC_REQUEST_CHANNELS.HISTORY_EXPORT_DOCUMENT, {
    channel: IPC_REQUEST_CHANNELS.HISTORY_EXPORT_DOCUMENT,
    schema: routes.get(IPC_REQUEST_CHANNELS.HISTORY_EXPORT_DOCUMENT)!.schema,
    handler: async () => {
      await ensureHistoryLoaded();
      const entries = (await deps.historyStore.list()).filter((e): e is LocalHistoryEntry => e.kind === 'local');
      const doc: HistoryExportDocumentV1 = { kind: 'entrez-gui-history', schemaVersion: 1, exportedAt: nowIso(), entries };
      return doc;
    },
  });

  routes.set(IPC_REQUEST_CHANNELS.HISTORY_IMPORT_DOCUMENT, {
    channel: IPC_REQUEST_CHANNELS.HISTORY_IMPORT_DOCUMENT,
    schema: routes.get(IPC_REQUEST_CHANNELS.HISTORY_IMPORT_DOCUMENT)!.schema,
    handler: async (payload, request) => {
      await ensureHistoryLoaded();
      const p = payload as HistoryImportPayload;
      if (p.mode === 'replace') {
        await deps.historyStore.clearLocal();
      }
      for (const entry of p.document.entries) {
        await deps.historyStore.save({
          kind: 'local',
          operation: entry.operation,
          label: entry.label,
          db: entry.db,
          request: entry.request,
          summary: entry.summary,
        });
      }
      emitEvent(getWin(), IPC_EVENT_CHANNELS.HISTORY_CHANGED, { reason: 'imported' } satisfies HistoryChangedEvent);
      const entries = await deps.historyStore.list();
      return { requestId: request.requestId, warnings: [], entries } satisfies HistoryListResult;
    },
  });

  // --- export ---
  routes.set(IPC_REQUEST_CHANNELS.EXPORT_SAVE, {
    channel: IPC_REQUEST_CHANNELS.EXPORT_SAVE,
    schema: routes.get(IPC_REQUEST_CHANNELS.EXPORT_SAVE)!.schema,
    handler: async (payload, request) => {
      const p = payload as ExportPayload;
      let content = '';
      if (p.source.kind === 'result') {
        const cached = deps.resultCache.get(p.source.resultId);
        if (!cached) {
          throw Object.assign(new Error('Result not found'), { normalized: { code: 'NOT_FOUND', message: 'Result not found in cache', stage: 'export', retryable: false, correlationId: request.requestId } satisfies NormalizedError });
        }
        const secretValues = await getSecretValuesSafe();
        content = formatExportContent({
          stdout: redactSecretValues(cached.stdout, secretValues),
          stderr: redactSecretValues(cached.stderr, secretValues),
          structured: redactSecretValuesDeep(cached.structured, secretValues),
          format: p.format,
          includeStderr: p.includeStderr === true,
        });
      } else {
        await ensureHistoryLoaded();
        const raw = await deps.historyStore.getRaw(p.source.historyId);
        if (!raw) {
          throw Object.assign(new Error('History raw not found'), { normalized: { code: 'NOT_FOUND', message: 'History raw snapshot not found', stage: 'export', retryable: false, correlationId: request.requestId } satisfies NormalizedError });
        }
        const secretValues = await getSecretValuesSafe();
        content = formatExportContent({
          stdout: redactSecretValues(raw.raw.stdout, secretValues),
          stderr: redactSecretValues(raw.raw.stderr, secretValues),
          structured: undefined,
          format: p.format,
          includeStderr: p.includeStderr === true,
        });
      }

      const base = sanitizeExportFilename(p.defaultFilename);
      const defaultPath = `${base}.${p.format}`;
      const win2 = getWin();
      const res = win2
        ? await dialog.showSaveDialog(win2, { defaultPath, filters: [{ name: p.format.toUpperCase(), extensions: [p.format] }] })
        : await dialog.showSaveDialog({ defaultPath, filters: [{ name: p.format.toUpperCase(), extensions: [p.format] }] });
      if (res.canceled || !res.filePath) {
        throw Object.assign(new Error('Export cancelled'), { normalized: { code: 'EXPORT_CANCELLED', message: 'Export cancelled', stage: 'export', retryable: false, correlationId: request.requestId } satisfies NormalizedError });
      }
      const target = res.filePath;
      if (!path.isAbsolute(target)) {
        throw Object.assign(new Error('Invalid export path'), { normalized: { code: 'VALIDATION_ERROR', message: 'Export path must be absolute', stage: 'export', retryable: false, correlationId: request.requestId } satisfies NormalizedError });
      }
      await fs.promises.writeFile(target, content, 'utf8');
      const bytesWritten = Buffer.byteLength(content, 'utf8');
      return { requestId: request.requestId, warnings: [], path: target, bytesWritten, cancelled: false } satisfies ExportResult;
    },
  });
}
