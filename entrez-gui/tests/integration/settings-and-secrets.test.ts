import { describe, it, expect, vi, afterEach } from 'vitest';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { registerHandlers } from '../../src/main/handlers';
import { createRouteTable } from '../../src/main/routes';
import { handleMessage } from '../../src/main/ipc';
import { IPC_REQUEST_CHANNELS, IPC_EVENT_CHANNELS } from '../../src/shared/ipc';
import { defaultSettings, loadSettingsFile, parseSettingsImport } from '../../src/main/services/settingsService';
import { createMemorySecretsBackend, createSafeStorageBackend, getSecretStatus } from '../../src/main/services/secretsService';
import type { ProcessRunner } from '../../src/core/runner/types';
import type { AppSettings } from '../../src/shared/app';
import type { IpcResult } from '../../src/shared/errors';
import type { SettingsExportDocumentV1 } from '../../src/shared/export';
import { cleanupTmpDirs, loadCoreFixture, makeContext, makeRun, makeTmpDir, req } from './helpers';

vi.mock('electron', () => ({
  dialog: { showSaveDialog: vi.fn(async () => ({ canceled: true, filePath: undefined })) },
}));

const idleRunner: ProcessRunner = {
  async run(options) {
    return makeRun(options);
  },
};

describe('settings and secrets integration', () => {
  afterEach(() => {
    cleanupTmpDirs();
  });

  it('SETTINGS-01: defaults on first run, update persists and emits settings:changed, reset restores defaults', async () => {
    const ctx = makeContext(idleRunner);
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);

    const initial = (await handleMessage(
      IPC_REQUEST_CHANNELS.SETTINGS_GET,
      req('req_set_get01', {}),
      routes,
    )) as IpcResult<AppSettings>;
    expect(initial.ok).toBe(true);
    if (initial.ok) {
      expect(initial.data.schemaVersion).toBe(1);
      expect(initial.data.timeoutMs).toBe(ctx.settings.timeoutMs);
    }

    const updated = (await handleMessage(
      IPC_REQUEST_CHANNELS.SETTINGS_UPDATE,
      req('req_set_upd01', { timeoutMs: 5000 }),
      routes,
    )) as IpcResult<AppSettings>;
    expect(updated.ok).toBe(true);
    if (updated.ok) expect(updated.data.timeoutMs).toBe(5000);
    const event = ctx.sentMessages.find((m) => m.channel === IPC_EVENT_CHANNELS.SETTINGS_CHANGED);
    expect(event).toBeDefined();
    expect((event?.payload as AppSettings).timeoutMs).toBe(5000);
    const onDisk = JSON.parse(fs.readFileSync(ctx.deps.settingsPath, 'utf8')) as { schemaVersion: number; settings: AppSettings };
    expect(onDisk.schemaVersion).toBe(1);
    expect(onDisk.settings.timeoutMs).toBe(5000);

    const invalid = (await handleMessage(
      IPC_REQUEST_CHANNELS.SETTINGS_UPDATE,
      req('req_set_bad01', { timeoutMs: -1 }),
      routes,
    )) as IpcResult<AppSettings>;
    expect(invalid.ok).toBe(false);
    if (!invalid.ok) {
      expect(invalid.error.code).toBe('VALIDATION_ERROR');
      expect(invalid.error.stage).toBe('validation');
    }

    const reset = (await handleMessage(
      IPC_REQUEST_CHANNELS.SETTINGS_RESET,
      req('req_set_rst01', {}),
      routes,
    )) as IpcResult<AppSettings>;
    expect(reset.ok).toBe(true);
    if (reset.ok) {
      expect(reset.data.timeoutMs).toBe(defaultSettings().timeoutMs);
      expect(reset.data.binaryDirectory).toBeNull();
    }
  });

  it('SETTINGS-01: export excludes secrets and import validates and applies settings', async () => {
    const ctx = makeContext(idleRunner);
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);

    const exported = (await handleMessage(
      IPC_REQUEST_CHANNELS.SETTINGS_EXPORT_DOCUMENT,
      req('req_set_exp01', {}),
      routes,
    )) as IpcResult<SettingsExportDocumentV1>;
    expect(exported.ok).toBe(true);
    if (!exported.ok) throw new Error('export failed');
    expect(exported.data.kind).toBe('entrez-gui-settings');
    expect(exported.data.schemaVersion).toBe(1);
    expect(JSON.stringify(exported.data)).not.toContain('apiKey');
    expect(JSON.stringify(exported.data)).not.toContain('email');

    const doc = exported.data;
    const updated = { ...doc, settings: { ...doc.settings, timeoutMs: 4000 } };
    const imported = (await handleMessage(
      IPC_REQUEST_CHANNELS.SETTINGS_IMPORT_DOCUMENT,
      req('req_set_imp01', { document: updated }),
      routes,
    )) as IpcResult<AppSettings>;
    expect(imported.ok).toBe(true);
    if (imported.ok) expect(imported.data.timeoutMs).toBe(4000);

    const bad = (await handleMessage(
      IPC_REQUEST_CHANNELS.SETTINGS_IMPORT_DOCUMENT,
      req('req_set_imp02', { document: { ...doc, schemaVersion: 99 } }),
      routes,
    )) as IpcResult<AppSettings>;
    expect(bad.ok).toBe(false);
    if (!bad.ok) expect(bad.error.code).toBe('VALIDATION_ERROR');
  });

  it('HISTORY-04: settings.v0 migrates to v1, v1 loads unchanged, future returns SCHEMA_UNSUPPORTED', () => {
    const v0 = loadSettingsFile(loadCoreFixture('settings.v0.json'));
    expect(v0.schemaVersion).toBe(1);
    expect(v0.settings.schemaVersion).toBe(1);
    expect(v0.settings.timeoutMs).toBe(30000);
    expect(v0.settings.locale).toBe('en');
    expect(v0.settings.binaryDirectory).toBeNull();

    const v1Raw = loadCoreFixture('settings.v1.json');
    const v1 = loadSettingsFile(v1Raw);
    expect(v1.schemaVersion).toBe(1);
    expect(v1.settings).toEqual(JSON.parse(v1Raw).settings);

    const future = loadCoreFixture('settings.future.json');
    expect(() => loadSettingsFile(future)).toThrow('SCHEMA_UNSUPPORTED');

    expect(() =>
      parseSettingsImport({ document: JSON.parse(future) }),
    ).toThrow('SCHEMA_UNSUPPORTED');
  });

  it('SEC-09: safeStorage backend writes ciphertext only and round-trips secrets; memory backend persists nothing', async () => {
    const dir = makeTmpDir('entrez-gui-secrets-');
    const filePath = path.join(dir, 'secrets.bin');
    const sentinelKey = 'SENTINEL_API_KEY_DO_NOT_LEAK';
    const sentinelEmail = 'SENTINEL_EMAIL_DO_NOT_LEAK@example.com';
    const safeStorage = {
      isEncryptionAvailable: () => true,
      encryptString: (plainText: string) => Buffer.from(`ENC:${Buffer.from(plainText, 'utf8').toString('base64')}`, 'utf8'),
      decryptString: (encrypted: Buffer) => {
        const value = encrypted.toString('utf8');
        if (!value.startsWith('ENC:')) throw new Error('bad ciphertext');
        return Buffer.from(value.slice(4), 'base64').toString('utf8');
      },
    };
    const backend = createSafeStorageBackend({ filePath, safeStorage, backendKind: 'keychain' });
    expect(await getSecretStatus(backend)).toEqual({
      apiKeyPresent: false,
      emailPresent: false,
      backend: 'keychain',
      persisted: true,
    });
    const status = await backend.set({ apiKey: sentinelKey, email: sentinelEmail });
    expect(status).toEqual({
      apiKeyPresent: true,
      emailPresent: true,
      backend: 'keychain',
      persisted: true,
    });
    expect(fs.existsSync(filePath)).toBe(true);
    const rawFile = fs.readFileSync(filePath, 'utf8');
    expect(rawFile).not.toContain(sentinelKey);
    expect(rawFile).not.toContain(sentinelEmail);
    expect(fs.readdirSync(dir).filter((name) => name.includes('.tmp'))).toEqual([]);
    const values = await backend.getSecretValues();
    expect(values.apiKey).toBe(sentinelKey);
    expect(values.email).toBe(sentinelEmail);
    expect(JSON.stringify(await backend.getStatus())).not.toContain(sentinelKey);

    const cleared = await backend.clear();
    expect(cleared.apiKeyPresent).toBe(false);
    expect(fs.existsSync(filePath)).toBe(false);

    const memory = createMemorySecretsBackend();
    const memoryStatus = await memory.set({ apiKey: 'memory-key' });
    expect(memoryStatus.persisted).toBe(false);
    expect(memoryStatus.backend).toBe('memory-only');
    expect(memoryStatus.apiKeyPresent).toBe(true);
    expect(fs.readdirSync(dir)).toEqual([]);
  });

  it('SEC-09: unavailable safeStorage reports memory-only and refuses writes', async () => {
    const dir = makeTmpDir('entrez-gui-secrets-unavailable-');
    const filePath = path.join(dir, 'secrets.bin');
    const safeStorage = {
      isEncryptionAvailable: () => false,
      encryptString: () => Buffer.alloc(0),
      decryptString: () => '',
    };
    const backend = createSafeStorageBackend({ filePath, safeStorage, backendKind: 'libsecret' });
    const status = await backend.getStatus();
    expect(status.backend).toBe('memory-only');
    expect(status.persisted).toBe(false);
    expect(await backend.getSecretValues()).toEqual({});
    await expect(backend.set({ apiKey: 'x' })).rejects.toThrow('SECRET_STORE_UNAVAILABLE');
    expect(fs.existsSync(filePath)).toBe(false);
  });
});
