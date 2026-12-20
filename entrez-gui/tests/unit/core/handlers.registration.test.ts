import { describe, it, expect, vi, afterEach } from 'vitest';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import type { IpcRequest } from '../../../src/shared/errors';

vi.mock('electron', () => ({
  dialog: { showSaveDialog: vi.fn(async () => ({ canceled: true, filePath: undefined })) },
}));

import { registerHandlers, type HandlerDeps } from '../../../src/main/handlers';
import { createRouteTable } from '../../../src/main/routes';
import { IPC_REQUEST_CHANNELS } from '../../../src/shared/ipc';
import { LocalHistoryStore } from '../../../src/core/history/localHistoryStore';
import { ResultCache } from '../../../src/core/cache/resultCache';
import type { SecretsBackend } from '../../../src/main/services/secretsService';
import type { ProcessRunner, ProcessRunOptions, ProcessRunResult } from '../../../src/core/runner/types';
import type { AppSettings } from '../../../src/shared/app';

const tmpDirs: string[] = [];

function makeBinDir(): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'entrez-gui-reg-'));
  tmpDirs.push(dir);
  for (const name of ['esearch', 'efetch', 'esummary', 'elink', 'einfo', 'epost', 'xtract', 'nquire']) {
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
    timeoutMs: 10000,
    stdoutLimitBytes: 1024 * 1024,
    stderrLimitBytes: 1024 * 1024,
    maxRows: 1000,
    defaultFetchFormat: 'xml',
    theme: 'system',
    locale: 'en',
  };
}

function makeSecrets(): SecretsBackend {
  return {
    kind: 'memory-only',
    persisted: false,
    async isEncryptionAvailable() { return false; },
    async getStatus() { return { apiKeyPresent: false, emailPresent: false, backend: 'memory-only', persisted: false }; },
    async set() { return this.getStatus(); },
    async clear() { return this.getStatus(); },
    async getSecretValues() { return {}; },
  };
}

function makeDeps(runner: ProcessRunner): HandlerDeps {
  const settings = makeSettings(makeBinDir());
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
    getWindow: () => null,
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

const idleRunner: ProcessRunner = {
  async run(options: ProcessRunOptions): Promise<ProcessRunResult> {
    return { stdout: Buffer.alloc(0), stderr: Buffer.alloc(0), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 0, signal: null, killedBy: 'none' as const })), timedOut: false, cancelled: false, outputLimited: false };
  },
};

/** A runner that stays running until its signal aborts, then reports a cancelled run. */
function makeBlockingRunner(): { runner: ProcessRunner; started: Promise<void> } {
  let markStarted: () => void = () => undefined;
  const started = new Promise<void>((resolve) => { markStarted = resolve; });
  const runner: ProcessRunner = {
    run(options: ProcessRunOptions): Promise<ProcessRunResult> {
      markStarted();
      return new Promise((resolve) => {
        options.signal?.addEventListener('abort', () => {
          resolve({ stdout: Buffer.alloc(0), stderr: Buffer.alloc(0), stdoutTruncated: false, stderrTruncated: false, stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: null, signal: 'SIGTERM', killedBy: 'cancel' as const })), timedOut: false, cancelled: true, outputLimited: false });
        });
      });
    },
  };
  return { runner, started };
}

const req = <T>(requestId: string, payload: T): IpcRequest<T> => ({ apiVersion: 1, requestId, payload });

describe('registerHandlers registration', () => {
  afterEach(() => { for (const d of tmpDirs.splice(0)) { try { fs.rmSync(d, { recursive: true, force: true }); } catch { /* ignore */ } } });

  it('gives every request channel a real handler and keeps its schema', () => {
    const before = createRouteTable();
    for (const channel of Object.values(IPC_REQUEST_CHANNELS)) {
      expect(before.get(channel)?.handler, `${channel} starts as a placeholder`).toBeUndefined();
    }

    const routes = createRouteTable();
    registerHandlers(routes, makeDeps(idleRunner));
    for (const channel of Object.values(IPC_REQUEST_CHANNELS)) {
      const route = routes.get(channel);
      expect(route, `${channel} is registered`).toBeDefined();
      expect(typeof route!.handler, `${channel} has a handler`).toBe('function');
      expect(route!.channel).toBe(channel);
      expect(route!.schema, `${channel} keeps its schema`).toBe(before.get(channel)!.schema);
    }
    expect(routes.size).toBe(Object.values(IPC_REQUEST_CHANNELS).length);
  });

  it('keeps in-flight commands separate between registrations', async () => {
    const a = makeBlockingRunner();
    const routesA = createRouteTable();
    const routesB = createRouteTable();
    registerHandlers(routesA, makeDeps(a.runner));
    registerHandlers(routesB, makeDeps(idleRunner));

    const payload = { text: 'esearch -db pubmed -query cancer', dryRun: false };
    const running = routesA.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!(payload, req('req_isolate01', payload)).catch((e: unknown) => e) as Promise<{ normalized?: { code: string } }>;
    await a.started;

    const cancelFrom = (routes: ReturnType<typeof createRouteTable>) => {
      const body = { targetRequestId: 'req_isolate01' };
      return routes.get(IPC_REQUEST_CHANNELS.COMMAND_CANCEL)!.handler!(body, req('req_cancel_01', body));
    };

    // The other registration does not know this command: it cannot cancel it.
    expect(await cancelFrom(routesB)).toEqual({ cancelled: false });
    const stillRunning = await Promise.race([running.then(() => 'settled'), new Promise((resolve) => setTimeout(() => resolve('pending'), 50))]);
    expect(stillRunning).toBe('pending');

    // The owning registration cancels it.
    expect(await cancelFrom(routesA)).toEqual({ cancelled: true });
    const outcome = await running;
    expect(outcome.normalized?.code).toBe('CANCELLED');
    expect(await cancelFrom(routesA)).toEqual({ cancelled: false });
  });
});
