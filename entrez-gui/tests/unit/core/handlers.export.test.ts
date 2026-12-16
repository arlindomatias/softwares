import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { registerHandlers } from '../../../src/main/handlers';
import { createRouteTable } from '../../../src/main/routes';
import { IPC_REQUEST_CHANNELS } from '../../../src/shared/ipc';
import { LocalHistoryStore } from '../../../src/core/history/localHistoryStore';
import { ResultCache } from '../../../src/core/cache/resultCache';
import type { SecretsBackend } from '../../../src/main/services/secretsService';
import type { ProcessRunner } from '../../../src/core/runner/types';
import type { AppSettings } from '../../../src/shared/app';
import type { IpcRequest, NormalizedError } from '../../../src/shared/errors';
import type { ExportResult } from '../../../src/shared/export';
import type { BrowserWindow } from 'electron';
import { dialog } from 'electron';

vi.mock('electron', () => ({
  dialog: {
    showSaveDialog: vi.fn(async () => ({ canceled: true, filePath: undefined })),
  },
}));

const tmpDirs: string[] = [];
const req = <T>(requestId: string, payload: T): IpcRequest<T> => ({ apiVersion: 1, requestId, payload });
type ThrownNormalized = Error & { normalized: NormalizedError };
type SaveDialogMock = { mockResolvedValueOnce: (value: { canceled: boolean; filePath?: string }) => unknown };
const saveDialogMock = (): SaveDialogMock => dialog.showSaveDialog as unknown as SaveDialogMock;

function makeSecrets(values: { apiKey?: string; email?: string } = {}): SecretsBackend {
  let data = { ...values };
  return {
    kind: 'memory-only', persisted: false,
    async isEncryptionAvailable() { return false; },
    async getStatus() { return { apiKeyPresent: !!data.apiKey, emailPresent: !!data.email, backend: 'memory-only', persisted: false }; },
    async set(v) { data = { ...data, ...v }; return this.getStatus(); },
    async clear() { data = {}; return this.getStatus(); },
    async getSecretValues() { return { ...data }; },
  };
}

function makeSettings(): AppSettings {
  return {
    schemaVersion: 1, binaryPath: null, binaryDirectory: null, allowWindowsScriptWrappers: true,
    timeoutMs: 1000, stdoutLimitBytes: 1024 * 1024, stderrLimitBytes: 1024 * 1024, maxRows: 1000,
    defaultFetchFormat: 'xml', theme: 'system', locale: 'en',
  };
}

function makeWin(): BrowserWindow {
  return { isDestroyed: () => false, once: () => undefined, webContents: { send: () => undefined } } as unknown as BrowserWindow;
}

function makeDeps(secrets?: SecretsBackend) {
  const settings = makeSettings();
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
    secrets: secrets ?? makeSecrets(),
    historyStore,
    resultCache: new ResultCache(),
    runner: { async run() { throw new Error('no'); } } as ProcessRunner,
  };
}

describe('export handler golden files', () => {
  beforeEach(() => { /* no-op */ });
  afterEach(() => { for (const d of tmpDirs.splice(0)) { try { fs.rmSync(d, { recursive: true, force: true }); } catch { /* ignore */ } } });

  it('writes exact golden content for txt/xml/csv/tsv/json and JSON contains no secret/request internals', async () => {
    const sentinel = 'SECRET_EXPORT_SENTINEL';
    const deps = makeDeps(makeSecrets({ apiKey: sentinel, email: 'secret-email@example.com' }));
    const structured = { rows: [{ id: '1', name: 'alpha' }, { id: '2', name: 'beta' }] };
    deps.resultCache.set({ resultId: 'r-golden', createdAt: Date.now(), bytes: 10, stdout: '<r/>', stderr: 'err-text', structured });

    const routes = createRouteTable();
    registerHandlers(routes, deps);
    const exportHandler = routes.get(IPC_REQUEST_CHANNELS.EXPORT_SAVE)!.handler!;

    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'entrez-gui-export-golden-'));
    tmpDirs.push(tmp);

    const cases: Array<{ format: 'txt' | 'xml' | 'csv' | 'tsv' | 'json'; expected: string }> = [
      { format: 'txt', expected: '<r/>' },
      { format: 'xml', expected: '<r/>' },
      { format: 'csv', expected: 'id,name\n1,alpha\n2,beta' },
      { format: 'tsv', expected: 'id\tname\n1\talpha\n2\tbeta' },
      { format: 'json', expected: JSON.stringify(structured, null, 2) },
    ];

    for (const c of cases) {
      const target = path.join(tmp, `out.${c.format}`);
      saveDialogMock().mockResolvedValueOnce({ canceled: false, filePath: target });
      const res = await exportHandler(
        { source: { kind: 'result', resultId: 'r-golden' }, format: c.format, defaultFilename: `../evil/${c.format}` },
        req(`req_exp_${c.format}_1`, { source: { kind: 'result', resultId: 'r-golden' }, format: c.format, defaultFilename: `../evil/${c.format}` }),
      ) as ExportResult;
      expect(res.path).toBe(target);
      expect(res.cancelled).toBe(false);
      const written = fs.readFileSync(target, 'utf8');
      expect(written).toBe(c.expected);
      expect(written).not.toContain(sentinel);
      expect(written).not.toContain('secret-email@example.com');
      // No request internals / env secrets in JSON export
      expect(written).not.toContain('NCBI_API_KEY');
      expect(written).not.toContain('NCBI_EMAIL');
      expect(written).not.toContain('apiKey');
      expect(written).not.toContain('requestId');
    }
  });

  it('returns EXPORT_CANCELLED on dialog cancel and NOT_FOUND for missing cache', async () => {
    const deps = makeDeps();
    deps.resultCache.set({ resultId: 'r1', createdAt: Date.now(), bytes: 2, stdout: 'ok', stderr: '', structured: { rows: [{ a: 1 }] } });
    const routes = createRouteTable();
    registerHandlers(routes, deps);
    const exportHandler = routes.get(IPC_REQUEST_CHANNELS.EXPORT_SAVE)!.handler!;

    saveDialogMock().mockResolvedValueOnce({ canceled: true, filePath: undefined });
    const cancelled = await exportHandler(
      { source: { kind: 'result', resultId: 'r1' }, format: 'txt', defaultFilename: 'x' },
      req('req_expcan001', { source: { kind: 'result', resultId: 'r1' }, format: 'txt', defaultFilename: 'x' }),
    ).catch((e: unknown) => e) as ThrownNormalized;
    expect(cancelled.normalized.code).toBe('EXPORT_CANCELLED');

    const missing = await exportHandler(
      { source: { kind: 'result', resultId: 'missing' }, format: 'txt', defaultFilename: 'x' },
      req('req_expmiss01', { source: { kind: 'result', resultId: 'missing' }, format: 'txt', defaultFilename: 'x' }),
    ).catch((e: unknown) => e) as ThrownNormalized;
    expect(missing.normalized.code).toBe('NOT_FOUND');
  });
});
