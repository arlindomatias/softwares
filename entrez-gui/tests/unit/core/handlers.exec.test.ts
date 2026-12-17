import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { registerHandlers } from '../../../src/main/handlers';
import { createRouteTable } from '../../../src/main/routes';
import { IPC_REQUEST_CHANNELS, IPC_EVENT_CHANNELS } from '../../../src/shared/ipc';
import { LocalHistoryStore } from '../../../src/core/history/localHistoryStore';
import { ResultCache } from '../../../src/core/cache/resultCache';
import type { SecretsBackend } from '../../../src/main/services/secretsService';
import type { ProcessRunner } from '../../../src/core/runner/types';
import type { AppSettings } from '../../../src/shared/app';
import type { IpcRequest, NormalizedError } from '../../../src/shared/errors';
import type { CommandProgress } from '../../../src/shared/app';
import type { BrowserWindow } from 'electron';

vi.mock('electron', () => ({ dialog: { showSaveDialog: vi.fn(async () => ({ canceled: true, filePath: undefined })) } }));

const sentMessages: Array<{ channel: string; payload: unknown }> = [];
const tmpDirs: string[] = [];
const req = <T>(requestId: string, payload: T): IpcRequest<T> => ({ apiVersion: 1, requestId, payload });
type ThrownNormalized = Error & { normalized: NormalizedError & { details?: Record<string, unknown> } };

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
    schemaVersion: 1, binaryPath: null, binaryDirectory: binDir, allowWindowsScriptWrappers: true,
    timeoutMs: 1000, stdoutLimitBytes: 1024 * 1024, stderrLimitBytes: 1024 * 1024, maxRows: 1000,
    defaultFetchFormat: 'xml', theme: 'system', locale: 'en',
  };
}

function makeSecrets(): SecretsBackend {
  return {
    kind: 'memory-only', persisted: false,
    async isEncryptionAvailable() { return false; },
    async getStatus() { return { apiKeyPresent: false, emailPresent: false, backend: 'memory-only', persisted: false }; },
    async set() { return this.getStatus(); },
    async clear() { return this.getStatus(); },
    async getSecretValues() { return {}; },
  };
}

function makeDeps(runner: ProcessRunner) {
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
  const win = { isDestroyed: () => false, once: () => undefined, webContents: { send: (channel: string, payload: unknown) => { sentMessages.push({ channel, payload }); } } } as unknown as BrowserWindow;
  return {
    getWindow: () => win,
    userDataDir: '/tmp/entrez-gui-test',
    settingsPath: '/tmp/entrez-gui-test/settings.json',
    getSettings: () => settings,
    setSettings: (s: AppSettings) => { Object.assign(settings, s); },
    secrets: makeSecrets(),
    historyStore,
    resultCache: new ResultCache(),
    runner,
  };
}

describe('handlers exec invariants', () => {
  beforeEach(() => { sentMessages.length = 0; });
  afterEach(() => { for (const d of tmpDirs.splice(0)) { try { fs.rmSync(d, { recursive: true, force: true }); } catch { /* ignore */ } } });

  it('progress error phase contains no raw stdout/stderr content', async () => {
    const sentinelOut = 'RAW_STDOUT_SHOULD_NOT_LEAK_IN_PROGRESS';
    const sentinelErr = 'RAW_STDERR_SHOULD_NOT_LEAK_IN_PROGRESS';
    const runner: ProcessRunner = {
      async run(options) {
        return {
          stdout: Buffer.from(sentinelOut),
          stderr: Buffer.from(sentinelErr),
          stdoutTruncated: false,
          stderrTruncated: false,
          stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 2, signal: null, killedBy: 'pipeline-error' as const })),
          timedOut: false,
          cancelled: false,
          outputLimited: false,
        };
      },
    };
    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(runner));
    const handler = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;
    await expect(handler({ text: 'esearch -db pubmed -query cancer', dryRun: false }, req('req_execprog1', { text: 'esearch -db pubmed -query cancer', dryRun: false }))).rejects.toBeTruthy();

    const progress = sentMessages.filter((m) => m.channel === IPC_EVENT_CHANNELS.COMMAND_PROGRESS).map((m) => m.payload as CommandProgress);
    const errorEvents = progress.filter((p) => p.phase === 'error');
    expect(errorEvents.length).toBeGreaterThanOrEqual(1);
    for (const p of progress) {
      const serialized = JSON.stringify(p);
      expect(serialized).not.toContain(sentinelOut);
      expect(serialized).not.toContain(sentinelErr);
      expect(p.message.length).toBeLessThanOrEqual(256);
    }
  });

  it('bounds and redacts partial output in error details and does not retry', async () => {
    let calls = 0;
    const secret = 'SECRET_IN_PARTIAL_OUTPUT';
    const longOut = `prefix-${secret}-` + 'O'.repeat(20000);
    const longErr = `prefix-${secret}-` + 'E'.repeat(10000);
    const runner: ProcessRunner = {
      async run(options) {
        calls += 1;
        return {
          stdout: Buffer.from(longOut),
          stderr: Buffer.from(longErr),
          stdoutTruncated: false,
          stderrTruncated: false,
          stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 1, signal: null, killedBy: 'pipeline-error' as const })),
          timedOut: false,
          cancelled: false,
          outputLimited: false,
        };
      },
    };
    const routes = createRouteTable();
    const deps = makeDeps(runner);
    // use a secrets backend that knows the secret so redaction applies
    const memSecrets: SecretsBackend = {
      kind: 'memory-only', persisted: false,
      async isEncryptionAvailable() { return false; },
      async getStatus() { return { apiKeyPresent: true, emailPresent: false, backend: 'memory-only', persisted: false }; },
      async set() { return this.getStatus(); },
      async clear() { return this.getStatus(); },
      async getSecretValues() { return { apiKey: secret }; },
    };
    deps.secrets = memSecrets;
    registerHandlers(routes, deps);

    const handler = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;
    const err = await handler({ text: 'esearch -db pubmed -query cancer', dryRun: false }, req('req_execbnd01', { text: 'esearch -db pubmed -query cancer', dryRun: false })).catch((e: unknown) => e) as ThrownNormalized;
    expect(err.normalized.code).toBe('COMMAND_FAILED');
    expect(calls).toBe(1);

    const details = err.normalized.details as Record<string, unknown>;
    const partialStdout = String(details.partialStdout ?? '');
    const partialStderr = String(details.partialStderr ?? '');
    expect(partialStdout.length).toBeLessThanOrEqual(8192);
    expect(partialStderr.length).toBeLessThanOrEqual(4096);
    expect(partialStdout).not.toContain(secret);
    expect(partialStderr).not.toContain(secret);
    expect(partialStdout).toContain('[REDACTED_SECRET]');
  });

  it('configured non-executable Unix script yields BINARY_NOT_EXECUTABLE with hint and never invokes runner (EXEC-05/PLAT-05)', async () => {
    if (process.platform === 'win32') return;
    let calls = 0;
    const runner: ProcessRunner = {
      async run() {
        calls += 1;
        throw new Error('runner must not be invoked');
      },
    };
    const routes = createRouteTable();
    const deps = makeDeps(runner);

    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'entrez-gui-noexec-'));
    tmpDirs.push(dir);
    const scriptPath = path.join(dir, 'esearch');
    fs.writeFileSync(scriptPath, '#!/bin/sh\necho hi\n', 'utf8');
    fs.chmodSync(scriptPath, 0o644); // readable but not executable

    const settings = makeSettings(dir);
    settings.binaryPath = scriptPath;
    deps.getSettings = () => settings;
    registerHandlers(routes, deps);

    const handler = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;
    const err = await handler({ text: 'esearch -db pubmed -query cancer', dryRun: false }, req('req_execnoex1', { text: 'esearch -db pubmed -query cancer', dryRun: false })).catch((e: unknown) => e) as ThrownNormalized;

    expect(err.normalized.code).toBe('BINARY_NOT_EXECUTABLE');
    expect(err.normalized.stage).toBe('discovery');
    expect(err.normalized.retryable).toBe(false);
    expect(String((err.normalized.details as Record<string, unknown>).hint ?? '')).toContain('Settings');
    expect(calls).toBe(0);
  });

  it('rejects .cmd wrapper tokens with forbidden chars before spawn (EXEC-04 handler)', async () => {
    const originalPlatform = process.platform;
    const originalComSpec = process.env.ComSpec;
    let calls = 0;
    try {
      Object.defineProperty(process, 'platform', { value: 'win32', configurable: true });
      process.env.ComSpec = 'C:\\Windows\\System32\\cmd.exe';

      const runner: ProcessRunner = {
        async run() {
          calls += 1;
          throw new Error('runner must not be invoked');
        },
      };
      const routes = createRouteTable();
      const deps = makeDeps(runner);

      const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'entrez-gui-cmdwrap-'));
      tmpDirs.push(dir);
      const cmdPath = path.join(dir, 'esearch.cmd');
      fs.writeFileSync(cmdPath, '@echo off\r\nexit /b 0\r\n', 'utf8');

      const settings = makeSettings(dir);
      settings.binaryPath = cmdPath;
      deps.getSettings = () => settings;
      registerHandlers(routes, deps);

      // Use the search route (not free-command parser) so the handler wrapper-token guard is exercised.
      const handler = routes.get(IPC_REQUEST_CHANNELS.SEARCH_RUN)!.handler!;
      const err = await handler(
        { db: 'pubmed', term: 'cancer&whoami' },
        req('req_execwrap1', { db: 'pubmed', term: 'cancer&whoami' }),
      ).catch((e: unknown) => e) as ThrownNormalized;

      expect(calls).toBe(0);
      expect(err.normalized.code).toBe('VALIDATION_ERROR');
      expect(err.normalized.stage).toBe('validation');
      expect((err.normalized.details as Record<string, unknown>).token).toBe('cancer&whoami');
    } finally {
      Object.defineProperty(process, 'platform', { value: originalPlatform, configurable: true });
      if (originalComSpec === undefined) delete process.env.ComSpec;
      else process.env.ComSpec = originalComSpec;
    }
  });
});
