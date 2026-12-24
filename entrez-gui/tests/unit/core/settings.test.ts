import { describe, it, expect } from 'vitest';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import {
  defaultSettings,
  applySettingsUpdate,
  saveSettings,
  readSettingsFile,
} from '../../../src/main/services/settingsService';
import settingsV1 from '../../fixtures/core/settings.v1.json';

describe('defaultSettings', () => {
  it('returns contract defaults', () => {
    const s = defaultSettings();
    expect(s.schemaVersion).toBe(1);
    expect(s.binaryPath).toBeNull();
    expect(s.binaryDirectory).toBeNull();
    expect(s.allowWindowsScriptWrappers).toBe(true);
    expect(s.timeoutMs).toBe(30000);
    expect(s.stdoutLimitBytes).toBe(8388608);
    expect(s.stderrLimitBytes).toBe(1048576);
    expect(s.maxRows).toBe(1000);
    expect(s.defaultFetchFormat).toBe('xml');
    expect(s.theme).toBe('system');
    expect(s.locale).toBe('en');
  });
});

describe('applySettingsUpdate', () => {
  it('merges partial updates', async () => {
    const current = defaultSettings();
    const next = await applySettingsUpdate(current, { maxRows: 500, theme: 'dark' });
    expect(next.maxRows).toBe(500);
    expect(next.theme).toBe('dark');
    expect(next.timeoutMs).toBe(30000);
  });
});

describe('settings persistence', () => {
  it('round-trips a v1 settings file', async () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'entrez-settings-'));
    const filePath = path.join(dir, 'settings.json');
    const saved = await saveSettings(filePath, defaultSettings());
    expect(saved.schemaVersion).toBe(1);
    const loaded = await readSettingsFile(filePath);
    expect(loaded?.settings).toEqual(defaultSettings());
  });

  it('loads the v1 fixture', async () => {
    const raw = fs.readFileSync(
      path.join(__dirname, '..', '..', 'fixtures', 'core', 'settings.v1.json'),
      'utf8',
    );
    const parsed = JSON.parse(raw) as typeof settingsV1;
    expect(parsed.settings.maxRows).toBe(1000);
  });
});
