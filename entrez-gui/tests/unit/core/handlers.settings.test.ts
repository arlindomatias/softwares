import { describe, it, expect, vi } from 'vitest';
import { registerHandlers } from '../../../src/main/handlers';
import { createRouteTable } from '../../../src/main/routes';
import { IPC_REQUEST_CHANNELS, IPC_EVENT_CHANNELS } from '../../../src/shared/ipc';
import { LocalHistoryStore } from '../../../src/core/history/localHistoryStore';
import { ResultCache } from '../../../src/core/cache/resultCache';
import type { SecretsBackend } from '../../../src/main/services/secretsService';
import type { ProcessRunner } from '../../../src/core/runner/types';
import type { AppSettings } from '../../../src/shared/app';
import type { IpcRequest, NormalizedError } from '../../../src/shared/errors';
import type { BrowserWindow } from 'electron';

vi.mock('electron', () => ({ dialog: { showSaveDialog: vi.fn(async () => ({ canceled: true, filePath: undefined })) } }));

const req = <T>(requestId: string, payload: T): IpcRequest<T> => ({ apiVersion: 1, requestId, payload });

type NormalizedThrown = Error & { normalized?: NormalizedError; code?: string };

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

describe('handlers settings', () => {
  it('defaults, update emits event, invalid update returns VALIDATION_ERROR, reset restores defaults, export excludes secrets', async () => {
    const sent: Array<{ channel: string; payload: unknown }> = [];
    const win = { isDestroyed: () => false, once: () => undefined, webContents: { send: (c: string, p: unknown) => sent.push({ channel: c, payload: p }) } } as unknown as BrowserWindow;
    const settings: AppSettings = { schemaVersion: 1, binaryPath: null, binaryDirectory: null, allowWindowsScriptWrappers: true, timeoutMs: 1000, stdoutLimitBytes: 1, stderrLimitBytes: 1, maxRows: 100, defaultFetchFormat: 'xml', theme: 'system', locale: 'en' };
    const historyStore = new LocalHistoryStore({ dir: '/tmp/h', fs: { readFile: async () => null, writeFile: async () => undefined } });
    const routes = createRouteTable();
    registerHandlers(routes, {
      getWindow: () => win,
      userDataDir: '/tmp/entrez-gui-test',
      settingsPath: '/tmp/entrez-gui-test/settings.json',
      getSettings: () => settings,
      setSettings: (s) => Object.assign(settings, s),
      secrets: makeSecrets(),
      historyStore,
      resultCache: new ResultCache(),
      runner: { async run() { throw new Error('no'); } } as ProcessRunner,
    });

    const got = await routes.get(IPC_REQUEST_CHANNELS.SETTINGS_GET)!.handler!({}, req('req_sget00001', {})) as AppSettings;
    expect(got.schemaVersion).toBe(1);
    expect(got.timeoutMs).toBe(1000);

    const updated = await routes.get(IPC_REQUEST_CHANNELS.SETTINGS_UPDATE)!.handler!({ timeoutMs: 5000 }, req('req_supd00001', { timeoutMs: 5000 })) as AppSettings;
    expect(updated.timeoutMs).toBe(5000);
    expect(sent.some((m) => m.channel === IPC_EVENT_CHANNELS.SETTINGS_CHANGED)).toBe(true);

    const bad = await routes.get(IPC_REQUEST_CHANNELS.SETTINGS_UPDATE)!.handler!({ timeoutMs: -1 }, req('req_sbad00001', { timeoutMs: -1 })).catch((e: unknown) => e) as NormalizedThrown;
    expect(bad.normalized?.code ?? bad.code).toBe('VALIDATION_ERROR');

    const exported = await routes.get(IPC_REQUEST_CHANNELS.SETTINGS_EXPORT_DOCUMENT)!.handler!({}, req('req_sexp00001', {})) as unknown;
    expect(JSON.stringify(exported)).not.toContain('apiKey');
    expect(JSON.stringify(exported)).not.toContain('email');

    const reset = await routes.get(IPC_REQUEST_CHANNELS.SETTINGS_RESET)!.handler!({}, req('req_srst00001', {})) as AppSettings;
    expect(reset.timeoutMs).not.toBe(5000);

    const future = await routes.get(IPC_REQUEST_CHANNELS.SETTINGS_IMPORT_DOCUMENT)!.handler!({ document: { kind: 'entrez-gui-settings', schemaVersion: 999, exportedAt: '2026-01-01T00:00:00Z', settings: {} } }, req('req_simp00001', {})).catch((e: unknown) => e) as NormalizedThrown;
    expect(future.normalized?.code ?? future.code).toBe('SCHEMA_UNSUPPORTED');
  });
});
