import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import type { BrowserWindow } from 'electron';
import type { HandlerDeps } from '../../src/main/handlers';
import { LocalHistoryStore } from '../../src/core/history/localHistoryStore';
import { ResultCache } from '../../src/core/cache/resultCache';
import type { SecretsBackend } from '../../src/main/services/secretsService';
import type { ProcessRunner, ProcessRunOptions, ProcessRunResult } from '../../src/core/runner/types';
import type { AppSettings } from '../../src/shared/app';
import type { IpcRequest } from '../../src/shared/errors';

export const BIN_TOOLS = ['esearch', 'efetch', 'esummary', 'elink', 'einfo', 'epost', 'xtract', 'nquire'] as const;

const tmpDirs: string[] = [];

export function makeTmpDir(prefix = 'entrez-gui-it-'): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), prefix));
  tmpDirs.push(dir);
  return dir;
}

export function cleanupTmpDirs(): void {
  for (const dir of tmpDirs.splice(0)) {
    try {
      fs.rmSync(dir, { recursive: true, force: true });
    } catch {
      /* ignore cleanup errors */
    }
  }
}

export function makeBinDir(): string {
  const dir = makeTmpDir('entrez-gui-it-bins-');
  for (const tool of BIN_TOOLS) {
    const file = path.join(dir, tool);
    fs.writeFileSync(file, '#!/bin/sh\nexit 0\n');
    fs.chmodSync(file, 0o755);
  }
  return dir;
}

export function loadCoreFixture(name: string): string {
  return fs.readFileSync(path.resolve(__dirname, '../fixtures/core', name), 'utf8');
}

export function loadQaFixture(name: string): string {
  return fs.readFileSync(path.resolve(__dirname, '../fixtures/qa', name), 'utf8');
}

export function makeSettings(binDir: string | null, overrides: Partial<AppSettings> = {}): AppSettings {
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
    ...overrides,
  };
}

export function makeSecrets(values: { apiKey?: string; email?: string } = {}): SecretsBackend {
  let data = { ...values };
  const status = () => ({
    apiKeyPresent: Boolean(data.apiKey),
    emailPresent: Boolean(data.email),
    backend: 'memory-only' as const,
    persisted: false,
  });
  return {
    kind: 'memory-only',
    persisted: false,
    async isEncryptionAvailable() {
      return false;
    },
    async getStatus() {
      return status();
    },
    async set(next) {
      data = {
        ...data,
        ...(next.apiKey !== undefined ? { apiKey: next.apiKey } : {}),
        ...(next.email !== undefined ? { email: next.email } : {}),
      };
      return status();
    },
    async clear() {
      data = {};
      return status();
    },
    async getSecretValues() {
      return { ...data };
    },
  };
}

export interface SentMessage {
  channel: string;
  payload: unknown;
}

export function makeWindow(messages: SentMessage[]): BrowserWindow {
  return {
    isDestroyed: () => false,
    once: () => undefined,
    webContents: {
      send: (channel: string, payload: unknown) => {
        messages.push({ channel, payload });
      },
    },
  } as unknown as BrowserWindow;
}

export interface TestContext {
  deps: HandlerDeps;
  settings: AppSettings;
  sentMessages: SentMessage[];
  userDataDir: string;
  binDir: string;
}

export function makeContext(
  runner: ProcessRunner,
  options: { settings?: Partial<AppSettings>; secrets?: SecretsBackend; binDir?: string | null } = {},
): TestContext {
  const userDataDir = makeTmpDir('entrez-gui-it-userdata-');
  const binDir = options.binDir === undefined ? makeBinDir() : (options.binDir ?? '');
  const settings = makeSettings(binDir === '' ? null : binDir, options.settings);
  const sentMessages: SentMessage[] = [];
  const win = makeWindow(sentMessages);

  const historyStore = new LocalHistoryStore({
    dir: path.join(userDataDir, 'history'),
    fs: {
      readFile: async (filePath) => {
        try {
          return await fs.promises.readFile(filePath, 'utf8');
        } catch {
          return null;
        }
      },
      writeFile: async (filePath, data) => {
        await fs.promises.mkdir(path.dirname(filePath), { recursive: true });
        await fs.promises.writeFile(filePath, data, 'utf8');
      },
      deleteFile: async (filePath) => {
        try {
          await fs.promises.unlink(filePath);
        } catch {
          /* ignore */
        }
      },
    },
  });

  const deps: HandlerDeps = {
    getWindow: () => win,
    userDataDir,
    settingsPath: path.join(userDataDir, 'settings.json'),
    getSettings: () => settings,
    setSettings: (next) => Object.assign(settings, next),
    secrets: options.secrets ?? makeSecrets(),
    historyStore,
    resultCache: new ResultCache(),
    runner,
  };

  return { deps, settings, sentMessages, userDataDir, binDir: binDir ?? '' };
}

export function req<T>(requestId: string, payload: T): IpcRequest<T> {
  return { apiVersion: 1, requestId, payload };
}

export function makeRun(options: ProcessRunOptions, overrides: Partial<ProcessRunResult> = {}): ProcessRunResult {
  return {
    stdout: Buffer.alloc(0),
    stderr: Buffer.alloc(0),
    stdoutTruncated: false,
    stderrTruncated: false,
    stageOutcomes: options.stages.map((stage) => ({
      index: stage.index,
      exitCode: 0,
      signal: null,
      killedBy: 'none',
    })),
    timedOut: false,
    cancelled: false,
    outputLimited: false,
    ...overrides,
  };
}

export function makeStaticRunner(stdout: string, stderr = ''): ProcessRunner {
  return {
    async run(options) {
      return makeRun(options, { stdout: Buffer.from(stdout), stderr: Buffer.from(stderr) });
    },
  };
}

export async function listHistory(handler: (payload: unknown, request: IpcRequest<unknown>) => Promise<unknown>, requestId: string): Promise<unknown> {
  return handler({}, req(requestId, {}));
}
