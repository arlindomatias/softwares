import { test, expect } from 'playwright/test';
import * as fs from 'node:fs';
import * as path from 'node:path';
import {
  callApi,
  callApiOk,
  cleanupProfile,
  createProfile,
  installFakeTools,
  launchApp,
  navTo,
  readSettingsFile,
  view,
  writeSettings,
} from './helpers';

interface DiagnosticsBinary {
  tool: string;
  path: string;
  source: string;
  kind: string;
  usable: boolean;
}

interface DiagnosticsReport {
  platform: string;
  edirectHomeDisplay: string | null;
  pathDirectoryCount: number;
  binaries: DiagnosticsBinary[];
  issues: Array<{ code: string; message: string; hint: string }>;
}

test('EXEC-15: diagnostics lists all eight tools with source, kind, usability, redacted path, and no issues', async () => {
  const profile = createProfile();
  installFakeTools(profile);
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { page } = session;

    // API surface: all eight tools discovered through configuredDirectory with
    // redacted display paths and no raw environment dump.
    const report = await callApiOk<DiagnosticsReport>(page, 'diagnostics.run', {});
    expect(report.platform).toBe('linux');
    expect(report.edirectHomeDisplay).toBeNull();
    expect(report.issues).toEqual([]);
    expect(report.binaries).toHaveLength(8);
    expect(report.binaries.map((binary) => binary.tool).sort()).toEqual(
      ['efetch', 'einfo', 'elink', 'epost', 'esearch', 'esummary', 'nquire', 'xtract'].sort(),
    );
    for (const binary of report.binaries) {
      expect(binary.source).toBe('configuredDirectory');
      expect(binary.kind).toBe('script');
      expect(binary.usable).toBe(true);
      expect(binary.path.startsWith('~/')).toBe(true);
      expect(binary.path).not.toContain(profile.home);
      expect(binary.path).not.toContain('/home/');
    }
    const reportJson = JSON.stringify(report);
    expect(reportJson).not.toContain(profile.home);
    expect(reportJson).not.toContain('NCBI_API_KEY');
    expect(reportJson).not.toContain('process.env');

    // UI surface: Settings > Run diagnostics renders the eight-row table.
    await navTo(page, 'Settings');
    const settingsView = view(page, 'Settings view');
    const diagCard = settingsView.locator('section[aria-label="Diagnostics"]');
    await diagCard.getByRole('button', { name: 'Run diagnostics' }).click();
    await expect(diagCard.getByRole('table')).toBeVisible();

    const headers = await diagCard.locator('table thead th').allInnerTexts();
    expect(headers.map((h) => h.trim())).toEqual(['Tool', 'Path', 'Source', 'Kind', 'Usable', 'Version hint']);
    const rows = diagCard.locator('table tbody tr');
    await expect(rows).toHaveCount(8);
    for (let i = 0; i < 8; i += 1) {
      const cells = (await rows.nth(i).locator('td').allInnerTexts()).map((cell) => cell.trim());
      expect(cells).toHaveLength(6);
      expect(cells[1].startsWith('~/')).toBe(true);
      expect(cells[1]).not.toContain(profile.home);
      expect(cells[2]).toBe('configuredDirectory');
      expect(cells[3]).toBe('script');
      expect(cells[4]).toBe('yes');
      expect(cells[5]).toBe('—');
    }
    await expect(diagCard.getByText('No issues found.')).toBeVisible();
    const diagText = await diagCard.innerText();
    expect(diagText).not.toContain(profile.home);
    expect(diagText).not.toContain('/home/');
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('PLAT-04: clearing configured paths and PATH yields BINARY_NOT_FOUND with checked sources and a Settings hint', async () => {
  const profile = createProfile();
  const emptyPath = path.join(profile.root, 'empty-path');
  fs.mkdirSync(emptyPath, { recursive: true });
  // No settings file and no fake tools outside the empty PATH.
  const session = await launchApp(profile, { pathEnv: emptyPath });
  try {
    const { page } = session;

    // Diagnostics reports an actionable issue per missing tool.
    const report = await callApiOk<DiagnosticsReport>(page, 'diagnostics.run', {});
    expect(report.binaries).toEqual([]);
    expect(report.issues).toHaveLength(8);
    for (const issue of report.issues) {
      expect(issue.code).toBe('BINARY_NOT_FOUND');
      expect(issue.hint).toBe('Configure binary path or directory in Settings.');
      expect(issue.message).toMatch(/^[a-z]+: /);
    }

    // Command execution fails closed before spawn with checkedSources + hint.
    const failed = await callApi(page, 'search.run', { db: 'pubmed', term: 'cancer' });
    expect(failed.ok).toBe(false);
    if (!failed.ok) {
      expect(failed.error.code).toBe('BINARY_NOT_FOUND');
      expect(failed.error.stage).toBe('discovery');
      expect(failed.error.retryable).toBe(false);
      expect(failed.error.details?.tool).toBe('nquire');
      expect(Array.isArray(failed.error.details?.checkedSources)).toBe(true);
      expect(failed.error.details?.hint).toBe(
        'Configure the Entrez Direct binary path or directory in Settings.',
      );
    }

    // UI: diagnostics lists eight actionable issues with the Settings hint.
    await navTo(page, 'Settings');
    const settingsView = view(page, 'Settings view');
    const diagCard = settingsView.locator('section[aria-label="Diagnostics"]');
    await diagCard.getByRole('button', { name: 'Run diagnostics' }).click();
    await expect(diagCard.getByText('Issues (8)')).toBeVisible();
    await expect(diagCard.locator('.warning-list li')).toHaveCount(8);
    await expect(diagCard.getByText(/Configure binary path or directory in Settings\./).first()).toBeVisible();

    // UI: search surfaces the normalized BINARY_NOT_FOUND error, not a result.
    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    await searchView.locator('#search-term').fill('cancer');
    await searchView.getByRole('button', { name: 'Run search' }).click();
    const banner = searchView.locator('.banner-error');
    await expect(banner.locator('.banner-code')).toHaveText('BINARY_NOT_FOUND');
    await expect(searchView.locator('section[aria-label="Search result"]')).toHaveCount(0);
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('SETTINGS-01: defaults, update persistence/events, reset, export/import, secrets exclusion, and schema rejection', async () => {
  const profile = createProfile();
  const session = await launchApp(profile);
  try {
    const { page } = session;

    await page.evaluate(() => {
      const w = window as unknown as { __settingsEvents?: unknown[] };
      w.__settingsEvents = [];
      w.entrezGui.events.onSettingsChanged((settings) => {
        w.__settingsEvents?.push(settings);
      });
    });

    await navTo(page, 'Settings');
    const settingsView = view(page, 'Settings view');
    await expect(settingsView.locator('#settings-timeout')).toHaveValue('30000');
    await expect(settingsView.locator('#settings-stdout')).toHaveValue('8388608');
    await expect(settingsView.locator('#settings-stderr')).toHaveValue('1048576');
    await expect(settingsView.locator('#settings-max-rows')).toHaveValue('1000');
    await expect(settingsView.locator('#settings-fetch-format')).toHaveValue('xml');
    await expect(settingsView.locator('#settings-theme')).toHaveValue('system');
    await expect(settingsView.locator('#settings-binary-path')).toHaveValue('');
    await expect(settingsView.locator('#settings-binary-dir')).toHaveValue('');

    // Update through the UI; settings.json is written and settings:changed fires.
    await settingsView.locator('#settings-binary-dir').fill(profile.binDir);
    await settingsView.locator('#settings-timeout').fill('5000');
    await settingsView.locator('#settings-fetch-format').selectOption('fasta');
    await settingsView.locator('#settings-theme').selectOption('dark');
    await settingsView.getByRole('button', { name: 'Save settings' }).click();
    await expect(page.locator('.notice')).toContainText('Settings saved.');
    const persisted = readSettingsFile(profile);
    expect(persisted.schemaVersion).toBe(1);
    expect(persisted.settings.binaryDirectory).toBe(profile.binDir);
    expect(persisted.settings.timeoutMs).toBe(5000);
    expect(persisted.settings.defaultFetchFormat).toBe('fasta');
    expect(persisted.settings.theme).toBe('dark');
    // The event and the update reply have no guaranteed order, so wait for the event.
    await expect
      .poll(() =>
        page.evaluate(() =>
          ((window as unknown as { __settingsEvents?: Array<{ timeoutMs?: number }> }).__settingsEvents ?? []).map(
            (event) => event.timeoutMs,
          ),
        ),
      )
      .toContain(5000);
    await expect(settingsView.locator('#settings-timeout')).toHaveValue('5000');

    // Out-of-range update is rejected with VALIDATION_ERROR and does not write.
    const invalid = await callApi(page, 'settings.update', { timeoutMs: 5 });
    expect(invalid.ok).toBe(false);
    if (!invalid.ok) expect(invalid.error.code).toBe('VALIDATION_ERROR');
    expect(readSettingsFile(profile).settings.timeoutMs).toBe(5000);

    // Secrets are saved encrypted/session-only, never echoed, and excluded from exports.
    const sentinelKey = 'SENTINEL_SETTINGS_API_KEY_E2E';
    const sentinelEmail = 'sentinel-settings@example.invalid';
    await settingsView.locator('#settings-api-key').fill(sentinelKey);
    await settingsView.locator('#settings-email').fill(sentinelEmail);
    await settingsView.getByRole('button', { name: 'Save secrets' }).click();
    await expect(page.locator('.notice')).toContainText('Secrets saved.');
    await expect(settingsView.getByText('API key: saved')).toBeVisible();
    await expect(settingsView.getByText('Email: saved')).toBeVisible();
    await expect(settingsView.locator('#settings-api-key')).toHaveValue('');
    await expect(settingsView.locator('#settings-email')).toHaveValue('');
    const settingsJson = JSON.stringify(readSettingsFile(profile));
    expect(settingsJson).not.toContain(sentinelKey);
    expect(settingsJson).not.toContain(sentinelEmail);

    // Export dialog: JSON document, no secrets.
    await settingsView.getByRole('button', { name: 'Export…' }).click();
    const exportDialog = page.getByRole('dialog');
    await expect(exportDialog.getByRole('heading', { name: 'Export settings' })).toBeVisible();
    const exportText = await exportDialog.getByLabel('Export settings content').inputValue();
    expect(exportText).not.toContain(sentinelKey);
    expect(exportText).not.toContain(sentinelEmail);
    expect(exportText).not.toContain('apiKey');
    const exportedDoc = JSON.parse(exportText) as {
      kind: string;
      schemaVersion: number;
      settings: Record<string, unknown>;
    };
    expect(exportedDoc.kind).toBe('entrez-gui-settings');
    expect(exportedDoc.schemaVersion).toBe(1);
    expect(exportedDoc.settings.timeoutMs).toBe(5000);
    await exportDialog.getByRole('button', { name: 'Close' }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);

    // Import dialog: invalid JSON is rejected locally; valid document updates settings.
    await settingsView.getByRole('button', { name: 'Import…' }).click();
    const importDialog = page.getByRole('dialog');
    await expect(importDialog.getByRole('heading', { name: 'Import settings' })).toBeVisible();
    const importArea = importDialog.getByLabel('Import settings content');
    await importArea.fill('{ not json');
    await importDialog.getByRole('button', { name: 'Import settings' }).click();
    await expect(importDialog.getByText('The text is not valid JSON.')).toBeVisible();

    const updatedDoc = {
      ...exportedDoc,
      settings: { ...exportedDoc.settings, timeoutMs: 4321, theme: 'light', defaultFetchFormat: 'gb' },
    };
    await importArea.fill(JSON.stringify(updatedDoc));
    await importDialog.getByRole('button', { name: 'Import settings' }).click();
    await expect(page.locator('.notice')).toContainText('Settings imported.');
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(settingsView.locator('#settings-timeout')).toHaveValue('4321');
    await expect(settingsView.locator('#settings-theme')).toHaveValue('light');
    await expect(settingsView.locator('#settings-fetch-format')).toHaveValue('gb');
    expect(readSettingsFile(profile).settings.timeoutMs).toBe(4321);

    // Future schema versions are rejected by IPC validation (unit/integration
    // paths return SCHEMA_UNSUPPORTED from the import parser).
    const future = await callApi(page, 'settings.importDocument', {
      document: { ...exportedDoc, schemaVersion: 2 },
    });
    expect(future.ok).toBe(false);
    if (!future.ok) {
      expect(['VALIDATION_ERROR', 'SCHEMA_UNSUPPORTED']).toContain(future.error.code);
    }
    // Settings are unchanged after the rejected import.
    expect(readSettingsFile(profile).settings.timeoutMs).toBe(4321);

    // Reset requires confirmation, then restores defaults on disk and in the form.
    await settingsView.getByRole('button', { name: 'Reset to defaults…' }).click();
    const resetDialog = page.getByRole('dialog');
    await expect(resetDialog.getByRole('heading', { name: 'Reset settings' })).toBeVisible();
    await resetDialog.getByRole('button', { name: 'Cancel' }).click();
    await expect(settingsView.locator('#settings-timeout')).toHaveValue('4321');
    await settingsView.getByRole('button', { name: 'Reset to defaults…' }).click();
    const resetDialog2 = page.getByRole('dialog');
    await resetDialog2.getByRole('button', { name: 'Reset settings' }).click();
    await expect(page.locator('.notice')).toContainText('Settings reset to defaults.');
    await expect(settingsView.locator('#settings-timeout')).toHaveValue('30000');
    await expect(settingsView.locator('#settings-fetch-format')).toHaveValue('xml');
    await expect(settingsView.locator('#settings-theme')).toHaveValue('system');
    await expect(settingsView.locator('#settings-binary-dir')).toHaveValue('');
    const resetSettings = readSettingsFile(profile).settings;
    expect(resetSettings.timeoutMs).toBe(30000);
    expect(resetSettings.binaryDirectory).toBeNull();
    expect(resetSettings.defaultFetchFormat).toBe('xml');

    // Secrets survive reset (only clear with confirmation).
    await expect(settingsView.getByText('API key: saved')).toBeVisible();
    await settingsView.getByRole('button', { name: 'Clear secrets…' }).click();
    const clearDialog = page.getByRole('dialog');
    await expect(clearDialog.getByRole('heading', { name: 'Clear secrets' })).toBeVisible();
    await clearDialog.getByRole('button', { name: 'Clear secrets' }).click();
    await expect(page.locator('.notice')).toContainText('Secrets cleared.');
    await expect(settingsView.getByText('API key: not set')).toBeVisible();
    await expect(settingsView.getByText('Email: not set')).toBeVisible();
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});
