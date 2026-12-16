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
import type { ProcessRunner, ProcessRunOptions } from '../../../src/core/runner/types';
import type { AppSettings } from '../../../src/shared/app';
import type { IpcRequest } from '../../../src/shared/errors';
import type { FreeCommandRunResult } from '../../../src/shared/free-command';
import type { CommandProgress } from '../../../src/shared/app';
import type { BrowserWindow } from 'electron';

vi.mock('electron', () => ({ dialog: { showSaveDialog: vi.fn(async () => ({ canceled: true, filePath: undefined })) } }));

const sentMessages: Array<{ channel: string; payload: unknown }> = [];
const tmpDirs: string[] = [];
const req = <T>(requestId: string, payload: T): IpcRequest<T> => ({ apiVersion: 1, requestId, payload });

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

function makeWin(): BrowserWindow {
  return {
    isDestroyed: () => false,
    once: () => undefined,
    webContents: { send: (channel: string, payload: unknown) => { sentMessages.push({ channel, payload }); } },
  } as unknown as BrowserWindow;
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
  return {
    getWindow: () => makeWin(),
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

describe('handlers free pipeline', () => {
  beforeEach(() => { sentMessages.length = 0; });
  afterEach(() => { for (const d of tmpDirs.splice(0)) { try { fs.rmSync(d, { recursive: true, force: true }); } catch { /* ignore */ } } });

  it('runs a 3-stage allowlisted pipeline (esearch | efetch | xtract) and preview matches dry-run', async () => {
    let captured: ProcessRunOptions | undefined;
    const runner: ProcessRunner = {
      async run(options) {
        captured = options;
        return {
          stdout: Buffer.from('12345\n'),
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

    const text = 'esearch -db pubmed -query cancer | efetch -format xml | xtract -pattern PubmedArticle -element MedlineCitation/PMID';
    const free = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;

    const dry = await free({ text, dryRun: true }, req('req_free3dry1', { text, dryRun: true })) as FreeCommandRunResult;
    expect(dry.dryRun).toBe(true);
    expect(dry.preview.stages).toHaveLength(3);
    expect(dry.preview.stages.map((s) => s.tool)).toEqual(['esearch', 'efetch', 'xtract']);
    expect(captured).toBeUndefined();

    const real = await free({ text, dryRun: false }, req('req_free3run1', { text, dryRun: false })) as FreeCommandRunResult;
    expect(real.dryRun).toBe(false);
    expect(captured).toBeDefined();
    expect(captured!.stages).toHaveLength(3);

    // Captured argv equals preview stages argv (same validated command).
    const capturedArgv = captured!.stages.map((s) => (s.command.argv as string[]).slice(1));
    const previewArgv = real.preview.stages.map((s) => s.argv.slice(1));
    expect(capturedArgv).toEqual(previewArgv);

    // Preview equality with dry-run
    expect(real.preview.display).toBe(dry.preview.display);
    expect(real.preview.stages.map((s) => s.argv)).toEqual(dry.preview.stages.map((s) => s.argv));
    expect(real.preview.stages.map((s) => s.tool)).toEqual(dry.preview.stages.map((s) => s.tool));

    // Warnings include xtract raw-text warning and no-history-stage warning (parser/builder support)
    expect(real.preview.warnings).toContain('xtract output will be treated as raw text');
    expect(real.preview.warnings).toContain('pipeline has no history stage');
  });

  it('runs a 2-stage pipeline and preserves no-history-stage and xtract raw-text warnings', async () => {
    let captured: ProcessRunOptions | undefined;
    const runner: ProcessRunner = {
      async run(options) {
        captured = options;
        return {
          stdout: Buffer.from('PMID\t1\n'),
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

    const text = 'efetch -db pubmed -id 1 -format xml | xtract -pattern PubmedArticle -element MedlineCitation/PMID';
    const free = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!;
    const real = await free({ text, dryRun: false }, req('req_free2run1', { text, dryRun: false })) as FreeCommandRunResult;

    expect(real.dryRun).toBe(false);
    expect(captured).toBeDefined();
    expect(captured!.stages).toHaveLength(2);
    expect(real.preview.stages.map((s) => s.tool)).toEqual(['efetch', 'xtract']);
    expect(real.preview.warnings).toContain('xtract output will be treated as raw text');
    expect(real.preview.warnings).toContain('pipeline has no history stage');

    const phases = sentMessages
      .filter((m) => m.channel === IPC_EVENT_CHANNELS.COMMAND_PROGRESS)
      .map((m) => (m.payload as CommandProgress).phase);
    expect(phases).toContain('validating');
    expect(phases).toContain('done');
  });
});
