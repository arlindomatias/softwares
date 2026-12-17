import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import type { IpcRequest, NormalizedError } from '../../../src/shared/errors';

const sentMessages: Array<{ channel: string; payload: unknown }> = [];
const tmpDirs: string[] = [];

vi.mock('electron', () => {
  return {
    dialog: {
      showSaveDialog: vi.fn(async () => ({ canceled: true, filePath: undefined })),
    },
  };
});

import { registerHandlers } from '../../../src/main/handlers';
import { createRouteTable } from '../../../src/main/routes';
import { IPC_REQUEST_CHANNELS, IPC_EVENT_CHANNELS } from '../../../src/shared/ipc';
import { LocalHistoryStore } from '../../../src/core/history/localHistoryStore';
import { ResultCache } from '../../../src/core/cache/resultCache';
import type { SecretsBackend } from '../../../src/main/services/secretsService';
import type { ProcessRunner, ProcessRunOptions } from '../../../src/core/runner/types';
import type { AppSettings } from '../../../src/shared/app';
import type { SearchResult, SummaryResult, FetchResult, LinksResult, EpostResult } from '../../../src/shared/domain';
import type { FreeCommandRunResult } from '../../../src/shared/free-command';
import type { HistoryListResult, HistoryMutationResult, HistoryChangedEvent, HistoryEntry } from '../../../src/shared/history';
import type { ExportResult } from '../../../src/shared/export';
import type { CommandPreviewStage } from '../../../src/shared/app';
import { dialog } from 'electron';

type ThrownNormalized = Error & { normalized: NormalizedError & { details?: Record<string, unknown> } };
type SaveDialogMock = { mockResolvedValueOnce: (value: { canceled: boolean; filePath?: string }) => unknown };
const saveDialogMock = (): SaveDialogMock => dialog.showSaveDialog as unknown as SaveDialogMock;

function makeBinDir(): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'entrez-gui-bins-'));
  tmpDirs.push(dir);
  for (const name of ['esearch', 'efetch', 'esummary', 'elink', 'elinks', 'epost', 'xtract']) {
    const p = path.join(dir, name);
    fs.writeFileSync(p, '#!/bin/sh\nexit 0\n');
    fs.chmodSync(p, 0o755);
  }
  return dir;
}

function makeSettings(binDir: string): AppSettings {
  return {
    schemaVersion: 1,
    binaryPath: null,
    binaryDirectory: binDir,
    allowWindowsScriptWrappers: true,
    timeoutMs: 1000,
    stdoutLimitBytes: 1024 * 1024,
    stderrLimitBytes: 1024 * 1024,
    maxRows: 1000,
    defaultFetchFormat: 'xml',
    theme: 'system',
    locale: 'en',
  };
}

function makeSecrets(values: { apiKey?: string; email?: string }): SecretsBackend {
  let data = { ...values };
  return {
    kind: 'memory-only',
    persisted: false,
    async isEncryptionAvailable() { return false; },
    async getStatus() { return { apiKeyPresent: !!data.apiKey, emailPresent: !!data.email, backend: 'memory-only', persisted: false }; },
    async set(v) { data = { ...data, ...v }; return this.getStatus(); },
    async clear() { data = {}; return this.getStatus(); },
    async getSecretValues() { return { ...data }; },
  };
}

function makeWin() {
  return {
    isDestroyed: () => false,
    once: (_ev: string, _cb: () => void) => undefined,
    webContents: { send: (channel: string, payload: unknown) => { sentMessages.push({ channel, payload }); } },
  } as unknown as import('electron').BrowserWindow;
}

function makeDeps(runner: ProcessRunner, secrets?: SecretsBackend) {
  const binDir = makeBinDir();
  const settings = makeSettings(binDir);
  const mem: { index?: string; raw: Record<string, string> } = { raw: {} };
  const historyStore = new LocalHistoryStore({
    dir: '/tmp/history',
    fs: {
      readFile: async (p) => (p.endsWith('index.json') ? (mem.index ?? null) : (mem.raw[p] ?? null)),
      writeFile: async (p, d) => { if (p.endsWith('index.json')) mem.index = d; else mem.raw[p] = d; },
      deleteFile: async (p) => { delete mem.raw[p]; },
    },
  });
  return {
    getWindow: () => makeWin(),
    userDataDir: '/tmp/entrez-gui-test',
    settingsPath: '/tmp/entrez-gui-test/settings.json',
    getSettings: () => settings,
    setSettings: (s: AppSettings) => { Object.assign(settings, s); },
    secrets: secrets ?? makeSecrets({}),
    historyStore,
    resultCache: new ResultCache(),
    runner,
  };
}

const req = <T>(requestId: string, payload: T): IpcRequest<T> => ({ apiVersion: 1, requestId, payload });

describe('handlers (integration-style)', () => {
  beforeEach(() => { sentMessages.length = 0; });
  afterEach(() => { for (const d of tmpDirs.splice(0)) { try { fs.rmSync(d, { recursive: true, force: true }); } catch { /* ignore */ } } });

  it('injects NCBI_API_KEY/NCBI_EMAIL only in env overlay and redacts sentinels from outputs', async () => {
    const sentinelKey = 'SENTINEL_API_KEY_DO_NOT_LEAK';
    const sentinelEmail = 'SENTINEL_EMAIL_DO_NOT_LEAK@example.com';
    let captured: ProcessRunOptions | undefined;
    const runner: ProcessRunner = {
      async run(options) {
        captured = options;
        return { stdout: Buffer.from(`ok ${sentinelKey} ${sentinelEmail}`), stderr: Buffer.from(`err ${sentinelKey}`), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 0, signal: null, killedBy: 'none' as const })), timedOut: false, cancelled: false, outputLimited: false };
      },
    };

    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner, makeSecrets({ apiKey: sentinelKey, email: sentinelEmail })));

    const handler = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;
    const res = await handler({ text: 'esearch -db pubmed -query cancer', dryRun: false }, req('req_12345678', { text: 'esearch -db pubmed -query cancer', dryRun: false })) as { preview: { stages: Array<{ argv: string[] }> }; raw: { stdout: string; stderr: string } };

    expect(captured).toBeDefined();
    const env = captured!.stages[0].command.env as Record<string, string>;
    expect(env.NCBI_API_KEY).toBe(sentinelKey);
    expect(env.NCBI_EMAIL).toBe(sentinelEmail);

    const argv = (captured!.stages[0].command.argv as string[]).join(' ');
    expect(argv).not.toContain(sentinelKey);
    expect(argv).not.toContain(sentinelEmail);

    expect(JSON.stringify(res.preview)).not.toContain(sentinelKey);
    expect(JSON.stringify(res.preview)).not.toContain(sentinelEmail);
    expect(res.raw.stdout).not.toContain(sentinelKey);
    expect(res.raw.stdout).not.toContain(sentinelEmail);
    expect(res.raw.stderr).not.toContain(sentinelKey);

    for (const m of sentMessages.filter((m) => m.channel === IPC_EVENT_CHANNELS.COMMAND_PROGRESS)) {
      expect(JSON.stringify(m.payload)).not.toContain(sentinelKey);
      expect(JSON.stringify(m.payload)).not.toContain(sentinelEmail);
    }
  });

  it('maps timeout to TIMEOUT and emits progress error before failure', async () => {
    const runner: ProcessRunner = {
      async run(options) {
        return { stdout: Buffer.from('partial'), stderr: Buffer.from(''), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: null, signal: 'SIGTERM', killedBy: 'timeout' as const })), timedOut: true, cancelled: false, outputLimited: false };
      },
    };
    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));
    const handler = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;
    await expect(handler({ text: 'esearch -db pubmed -query cancer', dryRun: false }, req('req_timeout01', { text: 'esearch -db pubmed -query cancer', dryRun: false }))).rejects.toMatchObject({ normalized: { code: 'TIMEOUT' } });
    const progress = sentMessages.filter((m) => m.channel === IPC_EVENT_CHANNELS.COMMAND_PROGRESS).map((m) => (m.payload as { phase: string }).phase);
    expect(progress).toContain('error');
  });

  it('maps cancellation to CANCELLED and emits progress error', async () => {
    const runner: ProcessRunner = {
      async run(options) {
        return { stdout: Buffer.alloc(0), stderr: Buffer.alloc(0), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: null, signal: 'SIGTERM', killedBy: 'cancel' as const })), timedOut: false, cancelled: true, outputLimited: false };
      },
    };
    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));
    const handler = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;
    await expect(handler({ text: 'esearch -db pubmed -query cancer', dryRun: false }, req('req_cancel001', { text: 'esearch -db pubmed -query cancer', dryRun: false }))).rejects.toMatchObject({ normalized: { code: 'CANCELLED' } });
    const phases = sentMessages.filter((m) => m.channel === IPC_EVENT_CHANNELS.COMMAND_PROGRESS).map((m) => (m.payload as { phase: string }).phase);
    expect(phases).toContain('error');
  });

  it('maps output limit to OUTPUT_LIMIT_EXCEEDED with truncation flags', async () => {
    const runner: ProcessRunner = {
      async run(options) {
        return { stdout: Buffer.from('0123456789'), stderr: Buffer.alloc(0), stdoutTruncated: true, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: null, signal: 'SIGTERM', killedBy: 'output-limit' as const })), timedOut: false, cancelled: false, outputLimited: true };
      },
    };
    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));
    const handler = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;
    const err = await handler({ text: 'esearch -db pubmed -query cancer', dryRun: false }, req('req_outlim01', { text: 'esearch -db pubmed -query cancer', dryRun: false })).catch((e: unknown) => e) as { normalized: { code: string; details: { stdoutTruncated: boolean; stageOutcomes: unknown } } };
    expect(err.normalized.code).toBe('OUTPUT_LIMIT_EXCEEDED');
    expect(err.normalized.details.stdoutTruncated).toBe(true);
    expect(err.normalized.details.stageOutcomes).toBeDefined();
  });

  it('preserves partial output on failure and does not retry automatically', async () => {
    let calls = 0;
    const runner: ProcessRunner = {
      async run(options) {
        calls += 1;
        return { stdout: Buffer.from('partial-out'), stderr: Buffer.from('some-err'), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 3, signal: null, killedBy: 'pipeline-error' as const })), timedOut: false, cancelled: false, outputLimited: false };
      },
    };
    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));
    const handler = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;
    const err = await handler({ text: 'esearch -db pubmed -query cancer', dryRun: false }, req('req_fail0001', { text: 'esearch -db pubmed -query cancer', dryRun: false })).catch((e: unknown) => e) as { normalized: { code: string; details: { partialStdout: string; stageOutcomes: Array<{ index: number; exitCode: number | null }> } } };
    expect(err.normalized.code).toBe('COMMAND_FAILED');
    expect(err.normalized.details.partialStdout).toContain('partial-out');
    expect(err.normalized.details.stageOutcomes[0].index).toBe(0);
    expect(err.normalized.details.stageOutcomes[0].exitCode).toBe(3);
    expect(calls).toBe(1);
  });

  it('maps signal termination to COMMAND_TERMINATED', async () => {
    const runner: ProcessRunner = {
      async run(options) {
        return { stdout: Buffer.alloc(0), stderr: Buffer.alloc(0), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: null, signal: 'SIGSEGV', killedBy: 'pipeline-error' as const })), timedOut: false, cancelled: false, outputLimited: false };
      },
    };
    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));
    const handler = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;
    const err = await handler({ text: 'esearch -db pubmed -query cancer', dryRun: false }, req('req_sigterm01', { text: 'esearch -db pubmed -query cancer', dryRun: false })).catch((e: unknown) => e) as { normalized: { code: string; details: { stageOutcomes: Array<{ signal: string | null }> } } };
    expect(err.normalized.code).toBe('COMMAND_TERMINATED');
    expect(err.normalized.details.stageOutcomes[0].signal).toBe('SIGSEGV');
  });

  it('maps spawn EACCES/ENOEXEC to BINARY_NOT_EXECUTABLE and ENOENT to BINARY_NOT_FOUND', async () => {
    const makeRunner = (code: string): ProcessRunner => ({
      async run(options) {
        return { stdout: Buffer.alloc(0), stderr: Buffer.from(code), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: null, signal: null, killedBy: 'pipeline-error' as const, spawnErrorCode: code })), timedOut: false, cancelled: false, outputLimited: false };
      },
    });
    for (const code of ['EACCES', 'ENOEXEC']) {
      const routes = createRouteTable();
      registerHandlers(routes, makeDeps(makeRunner(code)));
      const handler = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;
      const err = await handler({ text: 'esearch -db pubmed -query cancer', dryRun: false }, req(`req_spawn_${code}`, { text: 'esearch -db pubmed -query cancer', dryRun: false })).catch((e: unknown) => e) as { normalized: { code: string } };
      expect(err.normalized.code).toBe('BINARY_NOT_EXECUTABLE');
    }
    {
      const routes = createRouteTable();
      registerHandlers(routes, makeDeps(makeRunner('ENOENT')));
      const handler = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;
      const err = await handler({ text: 'esearch -db pubmed -query cancer', dryRun: false }, req('req_spawn_ENOENT', { text: 'esearch -db pubmed -query cancer', dryRun: false })).catch((e: unknown) => e) as { normalized: { code: string } };
      expect(err.normalized.code).toBe('BINARY_NOT_FOUND');
    }
  });

  it('returns BINARY_NOT_FOUND with tool/checkedSources/hint when binary is missing', async () => {
    const runner: ProcessRunner = { async run() { throw new Error('should not spawn'); } };
    const deps = makeDeps(runner);
    deps.getSettings = () => ({ ...makeSettings('/definitely/missing/dir'), binaryDirectory: '/definitely/missing/dir' });
    const routes = createRouteTable();
    registerHandlers(routes, deps);
    const handler = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;
    const err = await handler({ text: 'esearch -db pubmed -query cancer', dryRun: false }, req('req_missingbin1', { text: 'esearch -db pubmed -query cancer', dryRun: false })).catch((e: unknown) => e) as { normalized: { code: string; details: { tool: string; checkedSources: unknown[]; hint: string } } };
    expect(err.normalized.code).toBe('BINARY_NOT_FOUND');
    expect(err.normalized.details.tool).toBe('esearch');
    expect(Array.isArray(err.normalized.details.checkedSources)).toBe(true);
    expect(String(err.normalized.details.hint)).toMatch(/Settings/i);
  });

  it('rejects Windows wrapper token before spawn and does not invoke runner', async () => {
    const original = process.platform;
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'entrez-gui-cmd-'));
    tmpDirs.push(tmp);
    const cmdPath = path.join(tmp, 'esearch.cmd');
    fs.writeFileSync(cmdPath, '@echo off\r\n');
    let calls = 0;
    const runner: ProcessRunner = { async run() { calls += 1; throw new Error('should not spawn'); } };
    try {
      Object.defineProperty(process, 'platform', { value: 'win32', configurable: true });
      const deps = makeDeps(runner);
      deps.getSettings = () => ({ ...makeSettings(tmp), binaryPath: cmdPath, binaryDirectory: null });
      const routes = createRouteTable();
      registerHandlers(routes, deps);
      const handler = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;
      for (const token of ['&', '%', '!', '^']) {
        calls = 0;
        const err = await handler({ text: `esearch -db pubmed -query cancer${token}whoami`, dryRun: false }, req(`req_wrap_${token.charCodeAt(0)}`, { text: `esearch -db pubmed -query cancer${token}whoami`, dryRun: false })).catch((e: unknown) => e) as ThrownNormalized & { reason?: string };
        const code = err.normalized?.code ?? err.reason ?? err.code;
        expect(['VALIDATION_ERROR', 'INVALID_FREE_COMMAND', 'SHELL_METACHARACTER']).toContain(code);
        expect(calls).toBe(0);
      }
    } finally {
      Object.defineProperty(process, 'platform', { value: original, configurable: true });
    }
  });

  it('SEARCH-01/02: returns esearch fixture fields and creates NCBI history entry when useHistory is true', async () => {
    const fx = fs.readFileSync(path.resolve(__dirname, '../../fixtures/core/esearch.history.xml'), 'utf8');
    const runner: ProcessRunner = { async run(options) { return { stdout: Buffer.from(fx), stderr: Buffer.alloc(0), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 0, signal: null, killedBy: 'none' as const })), timedOut: false, cancelled: false, outputLimited: false }; } };
    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));
    const handler = routes.get(IPC_REQUEST_CHANNELS.SEARCH_RUN)!.handler!;
    const res = await handler({ db: 'pubmed', term: 'cancer', useHistory: true }, req('req_search001', { db: 'pubmed', term: 'cancer', useHistory: true })) as SearchResult;
    expect(res.count).toBe(2);
    expect(res.retstart).toBe(0);
    expect(res.retmax).toBe(2);
    expect(res.ids).toEqual(['12345', '67890']);
    expect(res.queryTranslation).toContain('cancer');
    expect(res.webEnv).toBe('MCID_abc123');
    expect(res.queryKey).toBe(1);
    const historyEvents = sentMessages.filter((m) => m.channel === IPC_EVENT_CHANNELS.HISTORY_CHANGED);
    expect(historyEvents.length).toBe(1);
    expect((historyEvents[0].payload as HistoryChangedEvent).reason).toBe('saved');
    const list = await routes.get(IPC_REQUEST_CHANNELS.HISTORY_LIST)!.handler!({}, req('req_hlist0001', {})) as HistoryListResult;
    const ncbi = list.entries.filter((e: HistoryEntry) => e.kind === 'ncbi');
    expect(ncbi).toHaveLength(1);
    const firstNcbi = ncbi[0];
    expect(firstNcbi && firstNcbi.kind === 'ncbi' ? firstNcbi.webEnv : undefined).toBe('MCID_abc123');
    expect(firstNcbi && firstNcbi.kind === 'ncbi' ? firstNcbi.queryKey : undefined).toBe(1);
    expect(firstNcbi && firstNcbi.kind === 'ncbi' ? firstNcbi.count : undefined).toBe(2);
  });

  it('SEARCH-03: upstream esearch error at exit 0 yields UPSTREAM_ERROR and never success', async () => {
    const fx = fs.readFileSync(path.resolve(__dirname, '../../fixtures/core/esearch.upstream-error.txt'), 'utf8');
    const runner: ProcessRunner = { async run(options) { return { stdout: Buffer.from(fx), stderr: Buffer.alloc(0), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 0, signal: null, killedBy: 'none' as const })), timedOut: false, cancelled: false, outputLimited: false }; } };
    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));
    const handler = routes.get(IPC_REQUEST_CHANNELS.SEARCH_RUN)!.handler!;
    const err = await handler({ db: 'pubmed', term: 'bad[' }, req('req_searcherr1', { db: 'pubmed', term: 'bad[' })).catch((e: unknown) => e) as ThrownNormalized;
    expect(err.normalized.code).toBe('UPSTREAM_ERROR');
  });

  it('PLAT-07: maps upstream rate-limit stdout to RATE_LIMITED (parse, not retryable) and emits progress error', async () => {
    const runner: ProcessRunner = {
      async run(options) {
        return {
          stdout: Buffer.from('API rate limit exceeded'),
          stderr: Buffer.alloc(0),
          stdoutTruncated: false,
          stderrTruncated: false,
          stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 0, signal: null, killedBy: 'none' as const })),
          timedOut: false,
          cancelled: false,
          outputLimited: false,
        };
      },
    };
    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));
    const handler = routes.get(IPC_REQUEST_CHANNELS.SEARCH_RUN)!.handler!;
    const err = await handler({ db: 'pubmed', term: 'cancer' }, req('req_ratelim01', { db: 'pubmed', term: 'cancer' })).catch((e: unknown) => e) as ThrownNormalized;
    expect(err.normalized.code).toBe('RATE_LIMITED');
    expect(err.normalized.stage).toBe('parse');
    expect(err.normalized.retryable).toBe(false);
    const phases = sentMessages.filter((m) => m.channel === IPC_EVENT_CHANNELS.COMMAND_PROGRESS).map((m) => (m.payload as { phase: string }).phase);
    expect(phases).toContain('error');
    expect(phases).not.toContain('done');
  });

  it('PLAT-07: maps upstream network-resolution stdout to NETWORK_ERROR (parse, retryable) and emits progress error', async () => {
    const runner: ProcessRunner = {
      async run(options) {
        return {
          stdout: Buffer.from('curl: (6) Could not resolve host: eutils.ncbi.nlm.nih.gov'),
          stderr: Buffer.alloc(0),
          stdoutTruncated: false,
          stderrTruncated: false,
          stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 0, signal: null, killedBy: 'none' as const })),
          timedOut: false,
          cancelled: false,
          outputLimited: false,
        };
      },
    };
    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));
    const handler = routes.get(IPC_REQUEST_CHANNELS.SEARCH_RUN)!.handler!;
    const err = await handler({ db: 'pubmed', term: 'cancer' }, req('req_neterr001', { db: 'pubmed', term: 'cancer' })).catch((e: unknown) => e) as ThrownNormalized;
    expect(err.normalized.code).toBe('NETWORK_ERROR');
    expect(err.normalized.stage).toBe('parse');
    expect(err.normalized.retryable).toBe(true);
    const phases = sentMessages.filter((m) => m.channel === IPC_EVENT_CHANNELS.COMMAND_PROGRESS).map((m) => (m.payload as { phase: string }).phase);
    expect(phases).toContain('error');
    expect(phases).not.toContain('done');
  });

  it('FETCH: preserves raw stdout and maps pubmed fixture to flattened rows', async () => {
    const fx = fs.readFileSync(path.resolve(__dirname, '../../fixtures/core/efetch.pubmed.xml'), 'utf8');
    const runner: ProcessRunner = { async run(options) { return { stdout: Buffer.from(fx), stderr: Buffer.alloc(0), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 0, signal: null, killedBy: 'none' as const })), timedOut: false, cancelled: false, outputLimited: false }; } };
    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));
    const handler = routes.get(IPC_REQUEST_CHANNELS.FETCH_RUN)!.handler!;
    const res = await handler({ db: 'pubmed', ids: ['12345'], format: 'xml' }, req('req_fetchpub01', { db: 'pubmed', ids: ['12345'], format: 'xml' })) as FetchResult;
    expect(res.raw.stdout).toContain('<PubmedArticleSet>');
    const first = res.records[0] as Record<string, unknown>;
    expect(first.pmid).toBe('12345');
    expect(String(first.title)).toContain('Example cancer study');
    expect(JSON.stringify(first.authors)).toContain('Smith');
    expect(String(first.abstract)).toContain('short abstract');
  });

  it('EPOST: sends stdin IDs and creates one NCBI history entry', async () => {
    const fx = fs.readFileSync(path.resolve(__dirname, '../../fixtures/core/epost.success.xml'), 'utf8');
    let captured: ProcessRunOptions | undefined;
    const runner: ProcessRunner = { async run(options) { captured = options; return { stdout: Buffer.from(fx), stderr: Buffer.alloc(0), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 0, signal: null, killedBy: 'none' as const })), timedOut: false, cancelled: false, outputLimited: false }; } };
    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));
    const handler = routes.get(IPC_REQUEST_CHANNELS.EPOST_RUN)!.handler!;
    const res = await handler({ db: 'pubmed', ids: ['12345', '67890'] }, req('req_epost0001', { db: 'pubmed', ids: ['12345', '67890'] })) as EpostResult;
    expect(captured?.input).toBe('12345\n67890\n');
    expect(captured?.stages[0].command.argv.join(' ')).toContain('-db');
    expect(res.webEnv).toBe('MCID_epost_123');
    expect(res.queryKey).toBe(1);
    const list = await routes.get(IPC_REQUEST_CHANNELS.HISTORY_LIST)!.handler!({}, req('req_hlist0002', {})) as HistoryListResult;
    const ncbi = list.entries.filter((e: HistoryEntry) => e.kind === 'ncbi');
    expect(ncbi).toHaveLength(1);
    const firstNcbi = ncbi[0];
    expect(firstNcbi && firstNcbi.kind === 'ncbi' ? firstNcbi.webEnv : undefined).toBe('MCID_epost_123');
  });

  it('HISTORY/EXPORT: export returns EXPORT_CANCELLED on dialog cancel and NOT_FOUND for missing cache', async () => {
    saveDialogMock().mockResolvedValueOnce({ canceled: true, filePath: undefined });
    const runner: ProcessRunner = { async run(options) { return { stdout: Buffer.from('ok'), stderr: Buffer.alloc(0), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 0, signal: null, killedBy: 'none' as const })), timedOut: false, cancelled: false, outputLimited: false }; } };
    const deps = makeDeps(runner);
    const routes = createRouteTable();
    registerHandlers(routes, deps);
    // seed cache
    deps.resultCache.set({ resultId: 'r1', createdAt: Date.now(), bytes: 2, stdout: 'ok', stderr: '', structured: { rows: [{ a: 1 }] } });
    const exportHandler = routes.get(IPC_REQUEST_CHANNELS.EXPORT_SAVE)!.handler!;
    const err = await exportHandler({ source: { kind: 'result', resultId: 'r1' }, format: 'txt', defaultFilename: '../a/b' }, req('req_export001', { source: { kind: 'result', resultId: 'r1' }, format: 'txt', defaultFilename: '../a/b' })).catch((e: unknown) => e) as ThrownNormalized;
    expect(err.normalized.code).toBe('EXPORT_CANCELLED');
    const missing = await exportHandler({ source: { kind: 'result', resultId: 'missing' }, format: 'txt', defaultFilename: 'x' }, req('req_export002', { source: { kind: 'result', resultId: 'missing' }, format: 'txt', defaultFilename: 'x' })).catch((e: unknown) => e) as ThrownNormalized;
    expect(missing.normalized.code).toBe('NOT_FOUND');
  });

  it('FREE: dryRun returns preview and does not call runner; real run returns same preview', async () => {
    let calls = 0;
    const runner: ProcessRunner = { async run(options) { calls += 1; return { stdout: Buffer.from('ok'), stderr: Buffer.alloc(0), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 0, signal: null, killedBy: 'none' as const })), timedOut: false, cancelled: false, outputLimited: false }; } };
    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));
    const free = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;
    const dry = await free({ text: 'esearch -db pubmed -query cancer', dryRun: true }, req('req_dry000001', { text: 'esearch -db pubmed -query cancer', dryRun: true })) as FreeCommandRunResult;
    expect(dry.dryRun).toBe(true);
    expect(calls).toBe(0);
    const real = await free({ text: 'esearch -db pubmed -query cancer', dryRun: false }, req('req_real00001', { text: 'esearch -db pubmed -query cancer', dryRun: false })) as FreeCommandRunResult;
    expect(calls).toBe(1);
    expect(real.preview.display).toBe(dry.preview.display);
    expect(real.preview.stages.map((s: CommandPreviewStage) => s.argv)).toEqual(dry.preview.stages.map((s: CommandPreviewStage) => s.argv));
  });

  it('LINKS-02: mode=available uses elinks fixture and populates availableTargets only', async () => {
    const elinksFx = fs.readFileSync(path.resolve(__dirname, '../../fixtures/core/elinks.success.xml'), 'utf8');
    let captured: ProcessRunOptions | undefined;
    const runner: ProcessRunner = {
      async run(options) {
        captured = options;
        return { stdout: Buffer.from(elinksFx), stderr: Buffer.alloc(0), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 0, signal: null, killedBy: 'none' as const })), timedOut: false, cancelled: false, outputLimited: false };
      },
    };
    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));
    // IPC route schema accepts mode=available with db only.
    const linksRoute = routes.get(IPC_REQUEST_CHANNELS.LINKS_RUN)!;
    expect(linksRoute.schema.safeParse({ db: 'pubmed', mode: 'available' }).success).toBe(true);

    const res = await linksRoute.handler!({ db: 'pubmed', mode: 'available' }, req('req_linksavail', { db: 'pubmed', mode: 'available' })) as LinksResult;
    expect(captured?.stages[0].command.argv.slice(-2)).toEqual(['-db', 'pubmed']);
    expect(captured?.stages[0].command.argv[0]).toContain('elinks');
    expect(res.mode).toBe('available');
    expect(res.availableTargets).toEqual(['pmc', 'protein']);
    expect(res.groups).toEqual([]);
  });

  it('LINKS-02: elink modes populate groups and keep availableTargets empty', async () => {
    const elinkFx = fs.readFileSync(path.resolve(__dirname, '../../fixtures/core/elink.success.xml'), 'utf8');
    const runner: ProcessRunner = { async run(options) { return { stdout: Buffer.from(elinkFx), stderr: Buffer.alloc(0), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 0, signal: null, killedBy: 'none' as const })), timedOut: false, cancelled: false, outputLimited: false }; } };
    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));
    const links = routes.get(IPC_REQUEST_CHANNELS.LINKS_RUN)!.handler!;

    const targetRes = await links({ db: 'pubmed', ids: ['12345'], mode: 'target', targetDb: 'pmc' }, req('req_linkstgt01', { db: 'pubmed', ids: ['12345'], mode: 'target', targetDb: 'pmc' })) as LinksResult;
    expect(targetRes.groups).toHaveLength(2);
    expect(targetRes.groups[0].targetDb).toBe('pubmed');
    expect(targetRes.groups[0].links[0].targetUids).toEqual(['99999', '88888']);
    expect(targetRes.groups[1].targetDb).toBe('pmc');
    expect(targetRes.groups[1].links[0].targetUids).toEqual(['77777']);
    expect(targetRes.availableTargets).toEqual([]);

    const neighborRes = await links({ db: 'pubmed', ids: ['12345'], mode: 'neighbors' }, req('req_linksnei01', { db: 'pubmed', ids: ['12345'], mode: 'neighbors' })) as LinksResult;
    expect(neighborRes.groups.length).toBeGreaterThan(0);
    expect(neighborRes.availableTargets).toEqual([]);
  });

  it('HISTORY: delete removes raw snapshot file via fs port', async () => {
    const deleted: string[] = [];
    const runner: ProcessRunner = { async run() { throw new Error('no'); } };
    const deps = makeDeps(runner);
    const orig = deps.historyStore;
    // replace with store that records deleteFile
    const mem: { index?: string; raw: Record<string, string> } = { raw: {} };
    deps.historyStore = new LocalHistoryStore({
      dir: '/tmp/hist-del',
      fs: {
        readFile: async (p) => (p.endsWith('index.json') ? (mem.index ?? null) : (mem.raw[p] ?? null)),
        writeFile: async (p, d) => { if (p.endsWith('index.json')) mem.index = d; else mem.raw[p] = d; },
        deleteFile: async (p) => { deleted.push(p); delete mem.raw[p]; },
      },
    });
    const routes = createRouteTable();
    registerHandlers(routes, deps);
    const save = routes.get(IPC_REQUEST_CHANNELS.HISTORY_SAVE)!.handler!;
    const saved = await save({ entry: { kind: 'local', operation: 'search', label: 'l', db: 'pubmed', request: { db: 'pubmed', term: 'c' }, summary: 's', rawSnapshot: 'RAW' } }, req('req_hsave0001', {})) as HistoryMutationResult;
    const del = routes.get(IPC_REQUEST_CHANNELS.HISTORY_DELETE)!.handler!;
    await del({ historyId: saved.historyId }, req('req_hdel00001', { historyId: saved.historyId }));
    expect(deleted.some((p) => p.includes('.txt'))).toBe(true);
    void orig;
  });

  it('EXPORT: writes sanitized filename content and redacts secrets', async () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'entrez-gui-exp-'));
    tmpDirs.push(tmp);
    const target = path.join(tmp, 'out.json');
    saveDialogMock().mockResolvedValueOnce({ canceled: false, filePath: target });
    const sentinel = 'SECRET_EXPORT_123';
    const runner: ProcessRunner = { async run() { throw new Error('no'); } };
    const deps = makeDeps(runner, makeSecrets({ apiKey: sentinel }));
    deps.resultCache.set({ resultId: 'rsec', createdAt: Date.now(), bytes: 10, stdout: `hello ${sentinel}`, stderr: '', structured: { rows: [{ a: sentinel }] } });
    const routes = createRouteTable();
    registerHandlers(routes, deps);
    const exportHandler = routes.get(IPC_REQUEST_CHANNELS.EXPORT_SAVE)!.handler!;
    const res = await exportHandler({ source: { kind: 'result', resultId: 'rsec' }, format: 'json', defaultFilename: '../a/b' }, req('req_exportok1', { source: { kind: 'result', resultId: 'rsec' }, format: 'json', defaultFilename: '../a/b' })) as ExportResult;
    expect(res.path).toBe(target);
    const written = fs.readFileSync(target, 'utf8');
    expect(written).not.toContain(sentinel);
    expect(written).toContain('[REDACTED_SECRET]');
  });

  it('HISTORY-02: NCBI history round-trip at handler integration level (search -> summary/fetch/links using WebEnv/query_key)', async () => {
    const calls: ProcessRunOptions[] = [];
    const fixtures: Record<string, string> = {
      esearch: fs.readFileSync(path.resolve(__dirname, '../../fixtures/core/esearch.history.xml'), 'utf8'),
      esummary: fs.readFileSync(path.resolve(__dirname, '../../fixtures/core/esummary.success.xml'), 'utf8'),
      efetch: fs.readFileSync(path.resolve(__dirname, '../../fixtures/core/efetch.pubmed.xml'), 'utf8'),
      elink: fs.readFileSync(path.resolve(__dirname, '../../fixtures/core/elink.success.xml'), 'utf8'),
    };
    const runner: ProcessRunner = {
      async run(options) {
        calls.push(options);
        const argv0 = String(options.stages[0].command.argv[0]);
        const tool = path.basename(argv0);
        const stdout = fixtures[tool];
        if (!stdout) throw new Error(`unexpected tool in test runner: ${argv0}`);
        return {
          stdout: Buffer.from(stdout),
          stderr: Buffer.alloc(0),
          stdoutTruncated: false,
          stderrTruncated: false,
          stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 0, signal: null, killedBy: 'none' as const })),
          timedOut: false,
          cancelled: false,
          outputLimited: false,
        };
      },
    };

    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));

    const searchHandler = routes.get(IPC_REQUEST_CHANNELS.SEARCH_RUN)!.handler!;
    const searchRes = await searchHandler(
      { db: 'pubmed', term: 'cancer', useHistory: true },
      req('req_hist2_srch', { db: 'pubmed', term: 'cancer', useHistory: true }),
    ) as SearchResult;

    // Fixture esearch.history.xml values.
    expect(searchRes.webEnv).toBe('MCID_abc123');
    expect(searchRes.queryKey).toBe(1);
    expect(searchRes.count).toBe(2);

    const listRes = await routes.get(IPC_REQUEST_CHANNELS.HISTORY_LIST)!.handler!({}, req('req_hist2_list', {})) as HistoryListResult;
    const ncbiEntries = listRes.entries.filter((e: HistoryEntry) => e.kind === 'ncbi');
    expect(ncbiEntries).toHaveLength(1);
    const ncbi = ncbiEntries[0];
    expect(ncbi?.kind).toBe('ncbi');
    if (ncbi?.kind === 'ncbi') {
      expect(ncbi.webEnv).toBe('MCID_abc123');
      expect(ncbi.queryKey).toBe(1);
    }

    const webEnv = searchRes.webEnv as string;
    const queryKey = searchRes.queryKey as number;

    const summaryHandler = routes.get(IPC_REQUEST_CHANNELS.SUMMARY_RUN)!.handler!;
    const summaryRes = await summaryHandler(
      { db: 'pubmed', webEnv, queryKey },
      req('req_hist2_sum1', { db: 'pubmed', webEnv, queryKey }),
    ) as SummaryResult;
    expect(summaryRes).toBeDefined();
    expect(summaryRes.db).toBe('pubmed');

    const fetchHandler = routes.get(IPC_REQUEST_CHANNELS.FETCH_RUN)!.handler!;
    const fetchRes = await fetchHandler(
      { db: 'pubmed', webEnv, queryKey, format: 'xml' },
      req('req_hist2_fet1', { db: 'pubmed', webEnv, queryKey, format: 'xml' }),
    ) as FetchResult;
    expect(fetchRes).toBeDefined();
    expect(fetchRes.format).toBe('xml');

    const linksHandler = routes.get(IPC_REQUEST_CHANNELS.LINKS_RUN)!.handler!;
    const linksRes = await linksHandler(
      { db: 'pubmed', mode: 'neighbors', webEnv, queryKey },
      req('req_hist2_lnk1', { db: 'pubmed', mode: 'neighbors', webEnv, queryKey }),
    ) as LinksResult;
    expect(linksRes).toBeDefined();
    expect(linksRes.mode).toBe('neighbors');

    // 4 calls total: esearch, esummary, efetch, elink (in order).
    expect(calls).toHaveLength(4);
    expect(path.basename(String(calls[0].stages[0].command.argv[0]))).toBe('esearch');
    expect(path.basename(String(calls[1].stages[0].command.argv[0]))).toBe('esummary');
    expect(path.basename(String(calls[2].stages[0].command.argv[0]))).toBe('efetch');
    expect(path.basename(String(calls[3].stages[0].command.argv[0]))).toBe('elink');

    const assertHistoryRoundTripArgv = (argv: string[], expectedTool: 'esummary' | 'efetch' | 'elink') => {
      expect(path.basename(String(argv[0]))).toBe(expectedTool);
      expect(argv).not.toContain('-id');
      const webEnvIdx = argv.indexOf('-WebEnv');
      expect(webEnvIdx).toBeGreaterThan(-1);
      expect(argv[webEnvIdx + 1]).toBe(webEnv);
      const queryKeyIdx = argv.indexOf('-query_key');
      expect(queryKeyIdx).toBeGreaterThan(-1);
      expect(argv[queryKeyIdx + 1]).toBe(String(queryKey));
    };

    assertHistoryRoundTripArgv(calls[1].stages[0].command.argv as string[], 'esummary');
    assertHistoryRoundTripArgv(calls[2].stages[0].command.argv as string[], 'efetch');
    assertHistoryRoundTripArgv(calls[3].stages[0].command.argv as string[], 'elink');
  });
});
