import { describe, it, expect } from 'vitest';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { loadSettingsFile, parseSettingsImport, exportSettingsDocument, defaultSettings } from '../../../src/main/services/settingsService';

const fx = (name: string) => fs.readFileSync(path.resolve(__dirname, '../../fixtures/core', name), 'utf8');

describe('settings migration/import/export', () => {
  it('migrates settings.v0.json to v1', () => {
    const loaded = loadSettingsFile(fx('settings.v0.json'));
    expect(loaded.schemaVersion).toBe(1);
    expect(loaded.settings.schemaVersion).toBe(1);
    expect(loaded.settings.locale).toBe('en');
    expect(loaded.settings.timeoutMs).toBe(30000);
  });

  it('loads settings.v1.json unchanged', () => {
    const loaded = loadSettingsFile(fx('settings.v1.json'));
    expect(loaded.schemaVersion).toBe(1);
    expect(loaded.settings.binaryDirectory).toBeNull();
    expect(loaded.settings.defaultFetchFormat).toBe('xml');
  });

  it('rejects settings.future.json with SCHEMA_UNSUPPORTED', () => {
    expect(() => loadSettingsFile(fx('settings.future.json'))).toThrow('SCHEMA_UNSUPPORTED');
  });

  it('import rejects future schema', () => {
    const future = JSON.parse(fx('settings.future.json'));
    expect(() => parseSettingsImport({ document: future })).toThrow('SCHEMA_UNSUPPORTED');
  });

  it('export excludes secrets', async () => {
    const doc = await exportSettingsDocument(defaultSettings());
    expect(JSON.stringify(doc)).not.toContain('apiKey');
    expect(JSON.stringify(doc)).not.toContain('email');
    expect(doc.kind).toBe('entrez-gui-settings');
    expect(doc.schemaVersion).toBe(1);
  });
});
