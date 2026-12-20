import { test, expect } from 'playwright/test';
import * as fs from 'node:fs';
import * as path from 'node:path';
import {
  callApi,
  callApiOk,
  callsFor,
  clearCalls,
  cleanupProfile,
  createProfile,
  fixturePath,
  getSaveDialogCalls,
  installFakeTools,
  launchApp,
  navTo,
  readCalls,
  readTextFile,
  stubSaveDialog,
  view,
  writeSettings,
  type NormalizedErrorShape,
  stdinFile,
} from './helpers';

interface HistoryEntrySummary {
  id: string;
  kind: 'ncbi' | 'local';
  label: string;
  db: string;
  webEnv?: string;
  queryKey?: number;
  count?: number;
  rawRef?: string;
  lastUsedAt: string;
  operation?: string;
  request?: {
    operation?: string;
    summary?: string;
    params?: Record<string, unknown>;
  };
  summary?: { count: number; idsPreview: string[]; truncated: boolean };
}

interface SearchApiResult {
  requestId: string;
  count: number;
  ids: string[];
  webEnv?: string;
  queryKey?: number;
  queryTranslation?: string;
}

interface EpostApiResult {
  requestId: string;
  webEnv: string;
  queryKey: number;
  count: number;
  historyEntryId: string;
}

interface FreePreviewShape {
  display: string;
  stages: Array<{ tool: string; argv: string[] }>;
}

interface FreeDryRunResult {
  requestId: string;
  dryRun: true;
  preview: FreePreviewShape;
}

function localEntryPayload(label: string, rawSnapshot?: string): Record<string, unknown> {
  const entry: Record<string, unknown> = {
    kind: 'local',
    operation: 'search',
    label,
    db: 'pubmed',
    request: {
      operation: 'search',
      db: 'pubmed',
      summary: 'cancer',
      params: { term: 'cancer' },
    },
    summary: { count: 2, idsPreview: ['12345', '67890'], truncated: false },
  };
  if (rawSnapshot !== undefined) entry.rawSnapshot = rawSnapshot;
  return entry;
}

function importedLocalEntry(label: string, id: string): Record<string, unknown> {
  return {
    id,
    label,
    db: 'pubmed',
    createdAt: '2026-01-10T00:00:00.000Z',
    lastUsedAt: '2026-01-10T00:00:00.000Z',
    kind: 'local',
    operation: 'search',
    request: {
      operation: 'search',
      db: 'pubmed',
      summary: 'cancer',
      params: { term: 'cancer' },
    },
    summary: { count: 2, idsPreview: ['12345', '67890'], truncated: false },
  };
}

function normalizeExportJson(value: Record<string, unknown>): Record<string, unknown> {
  const clone = JSON.parse(JSON.stringify(value)) as Record<string, unknown>;
  clone.requestId = 'normalized';
  const execution = clone.execution as Record<string, unknown>;
  execution.startedAt = 'normalized';
  execution.finishedAt = 'normalized';
  execution.durationMs = 0;
  const preview = clone.preview as { stages: Array<Record<string, unknown>> };
  for (const stage of preview.stages) {
    if ('displayPath' in stage) stage.displayPath = 'NORMALIZED';
  }
  return clone;
}

test('SEARCH-02/SUMMARY/HISTORY-02: search with history, selection follow-ups, local save, and NCBI session into Summary/Fetch', async () => {
  const profile = createProfile();
  installFakeTools(profile);
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { page } = session;

    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    await searchView.locator('#search-term').fill('cancer');
    await searchView.getByRole('checkbox').check();
    await searchView.getByRole('button', { name: 'Run search' }).click();

    const searchResult = searchView.locator('section[aria-label="Search result"]');
    await expect(searchResult).toBeVisible();
    await expect(searchResult.getByText('2 results matched')).toBeVisible();
    await expect(searchResult.getByText('NCBI history session created (query key 1).')).toBeVisible();

    // One direct ESearch request carries the count, the page, and the session;
    // one esummary supplies the titles. No esearch, efetch, or epost runs.
    expect(callsFor(profile, 'nquire').map((call) => call.args)).toEqual([
      [
        '-url', 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/', 'esearch.fcgi',
        '-db', 'pubmed', '-term', 'cancer', '-retstart', '0', '-retmax', '20', '-usehistory', 'y',
      ],
    ]);
    expect(callsFor(profile, 'esummary').map((call) => call.args)).toEqual([['-db', 'pubmed', '-id', '12345,67890']]);
    for (const tool of ['esearch', 'efetch', 'epost'] as const) expect(callsFor(profile, tool)).toHaveLength(0);
    await expect(searchResult.getByRole('columnheader', { name: 'Title' })).toBeVisible();
    await expect(searchResult.getByRole('cell', { name: 'Example cancer study' })).toBeVisible();
    await expect(searchResult.getByRole('cell', { name: 'Smith J, Doe A' })).toBeVisible();
    await expect(searchResult.getByRole('cell', { name: '2024' })).toBeVisible();
    await expect(searchResult.getByText('Showing 1-2 of 2')).toBeVisible();

    const afterSearch = await callApiOk<{ entries: HistoryEntrySummary[] }>(page, 'history.list', {});
    const ncbiEntry = afterSearch.entries.find((entry) => entry.kind === 'ncbi' && entry.label === 'cancer');
    expect(ncbiEntry).toBeDefined();
    expect(ncbiEntry?.webEnv).toBe('MCID_nquire_123');
    expect(ncbiEntry?.queryKey).toBe(1);
    expect(ncbiEntry?.count).toBe(2);

    // Save the query to local history from the Search UI (no raw snapshot attached).
    await searchResult.getByRole('button', { name: 'Save query to history' }).click();
    await expect(page.locator('.notice')).toContainText('Search saved to local history.');
    const afterSave = await callApiOk<{ entries: HistoryEntrySummary[] }>(page, 'history.list', {});
    const localSaved = afterSave.entries.find(
      (entry) => entry.kind === 'local' && entry.label === 'Search pubmed: cancer',
    );
    expect(localSaved).toBeDefined();
    expect(localSaved?.operation).toBe('search');
    expect(localSaved?.request?.params).toMatchObject({ term: 'cancer' });
    expect(localSaved?.rawRef).toBeUndefined();

    // Selecting a returned ID enables the three follow-up actions.
    await searchResult.getByRole('checkbox', { name: 'Select row 12345' }).check();
    await expect(searchResult.getByRole('button', { name: 'Summarize selected (1)' })).toBeEnabled();
    await expect(searchResult.getByRole('button', { name: 'Fetch selected (1)' })).toBeEnabled();
    await expect(searchResult.getByRole('button', { name: 'Link selected (1)' })).toBeEnabled();
    await searchResult.getByRole('button', { name: 'Summarize selected (1)' }).click();

    const summaryView = view(page, 'Summary view');
    await expect(summaryView).toBeVisible();
    await expect(summaryView.locator('#summary-ids')).toHaveValue('12345');
    await summaryView.getByRole('button', { name: 'Run summary' }).click();
    const summaryResult = summaryView.locator('section[aria-label="Summary result"]');
    await expect(summaryResult).toBeVisible();
    await expect(summaryResult.getByText('Example cancer study').first()).toBeVisible();
    expect(callsFor(profile, 'esummary')).toHaveLength(2);
    expect(callsFor(profile, 'esummary').at(-1)?.args).toEqual([
      '-db',
      'pubmed',
      '-id',
      '12345',
    ]);

    // Switch Summary to the saved NCBI history session (no IDs re-entered).
    await summaryView
      .locator('label.radio-field', { hasText: 'NCBI history session' })
      .locator('input')
      .check();
    const sessionSelect = summaryView.locator('#summary-session');
    await expect(sessionSelect.locator('option')).toHaveCount(2);
    await sessionSelect.selectOption({ index: 1 });
    await expect(sessionSelect.locator('option:checked')).toContainText('cancer');
    await summaryView.getByRole('button', { name: 'Run summary' }).click();
    await expect.poll(() => callsFor(profile, 'esummary').length).toBe(3);
    // The session goes to efetch on stdin; esummary receives the selected UIDs.
    expect(callsFor(profile, 'esummary').at(-1)?.args).toEqual(['-db', 'pubmed']);
    await expect
      .poll(() => readTextFile(stdinFile(profile, 'efetch')))
      .toContain('<WebEnv>MCID_nquire_123</WebEnv>');
    await expect.poll(() => readTextFile(stdinFile(profile, 'esummary'))).toBe('12345\n67890\n');
    await expect(summaryResult.getByText('Example cancer study').first()).toBeVisible();

    // Summary row selection carries the UID into Fetch as a draft.
    await summaryResult.getByRole('checkbox', { name: 'Select row 12345' }).check();
    await summaryResult.getByRole('button', { name: 'Fetch selected (1)' }).click();
    const fetchView = view(page, 'Fetch view');
    await expect(fetchView).toBeVisible();
    await expect(fetchView.locator('#fetch-ids')).toHaveValue('12345');
    await fetchView.getByRole('button', { name: 'Run fetch' }).click();
    const fetchResult = fetchView.locator('section[aria-label="Fetch result"]');
    await expect(fetchResult).toBeVisible();
    await expect(fetchResult.getByText(/1 of 1 records · format xml · schema efetch-pubmed/)).toBeVisible();
    const outputPanel = fetchResult.locator('section[aria-label="Command output"]');
    await expect(outputPanel.getByRole('button', { name: 'Table' })).toHaveAttribute('aria-pressed', 'true');
    await expect(outputPanel.getByText('Example cancer study').first()).toBeVisible();
    await outputPanel.getByRole('button', { name: 'Raw' }).click();
    await expect(outputPanel.locator('[data-testid="raw-output"]')).toContainText('<PubmedArticleSet>');
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('HISTORY-01/HISTORY-02/EXPORT-01: epost stdin, NCBI session into Summary/Fetch, golden exports, and Fetch export UI', async () => {
  const profile = createProfile();
  const idsFile = path.join(profile.root, 'epost-stdin.txt');
  const safeIds = idsFile.replace(/'/g, `'\\''`);
  installFakeTools(profile, {
    epost: [
      `cat > '${safeIds}'`,
      `printf '%s\\n' '<?xml version="1.0" encoding="UTF-8"?>' '<ePostResult>' '  <QueryKey>1</QueryKey>' '  <WebEnv>MCID_epost_123</WebEnv>' '</ePostResult>'`,
    ].join('\n'),
  });
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { app, page } = session;

    const epost = await callApiOk<EpostApiResult>(page, 'epost.run', {
      db: 'pubmed',
      ids: ['12345', '67890'],
      label: 'Batch upload',
    });
    expect(epost.webEnv).toBe('MCID_epost_123');
    expect(epost.queryKey).toBe(1);
    expect(epost.count).toBe(2);
    expect(epost.historyEntryId).toBeTruthy();
    expect(fs.readFileSync(idsFile, 'utf8')).toBe('12345\n67890\n');
    const epostCalls = callsFor(profile, 'epost');
    expect(epostCalls).toHaveLength(1);
    expect(epostCalls[0].args).toEqual(['-db', 'pubmed']);

    const listed = await callApiOk<{ entries: HistoryEntrySummary[] }>(page, 'history.list', {});
    const epostEntry = listed.entries.find((entry) => entry.kind === 'ncbi' && entry.label === 'Batch upload');
    expect(epostEntry).toBeDefined();
    expect(epostEntry?.id).toBe(epost.historyEntryId);
    expect(epostEntry?.webEnv).toBe('MCID_epost_123');
    expect(epostEntry?.queryKey).toBe(1);

    // Use the epost NCBI session in Summary without re-entering IDs.
    await navTo(page, 'History');
    const historyView = view(page, 'History view');
    await historyView.getByRole('button', { name: 'Refresh' }).click();
    const entryArticle = historyView.locator('article[aria-label="History entry: Batch upload"]');
    await expect(entryArticle).toBeVisible();
    await entryArticle.getByRole('button', { name: 'Use in Summary' }).click();
    const summaryView = view(page, 'Summary view');
    await expect(summaryView).toBeVisible();
    await expect(summaryView.locator('#summary-session')).toHaveValue('__incoming__');
    await summaryView.getByRole('button', { name: 'Run summary' }).click();
    await expect(summaryView.locator('section[aria-label="Summary result"]')).toBeVisible();
    expect(callsFor(profile, 'esummary').at(-1)?.args).toEqual(['-db', 'pubmed']);
    expect(readTextFile(stdinFile(profile, 'efetch'))).toContain('<WebEnv>MCID_epost_123</WebEnv>');

    // Use the same NCBI session in Fetch without re-entering IDs.
    await navTo(page, 'History');
    await expect(entryArticle).toBeVisible();
    await entryArticle.getByRole('button', { name: 'Use in Fetch' }).click();
    const fetchView = view(page, 'Fetch view');
    await expect(fetchView).toBeVisible();
    await expect(fetchView.locator('#fetch-session')).toHaveValue('__incoming__');
    await fetchView.getByRole('button', { name: 'Run fetch' }).click();
    const fetchResult = fetchView.locator('section[aria-label="Fetch result"]');
    await expect(fetchResult).toBeVisible();
    await expect(fetchResult.getByText('Example cancer study').first()).toBeVisible();
    const fetchCall = callsFor(profile, 'efetch').at(-1);
    expect(fetchCall?.args).toEqual(expect.arrayContaining(['-format', 'xml']));
    expect(readTextFile(stdinFile(profile, 'efetch'))).toContain('<QueryKey>1</QueryKey>');
    expect(fetchCall?.args).not.toContain('-id');

    // EXPORT-01: golden txt/xml/csv/tsv/json exports from a history-enabled search.
    const search = await callApiOk<SearchApiResult>(page, 'search.run', {
      db: 'pubmed',
      term: 'cancer',
      useHistory: true,
    });
    const outDir = path.join(profile.root, 'exports');
    fs.mkdirSync(outDir, { recursive: true });
    for (const format of ['txt', 'xml', 'csv', 'tsv', 'json'] as const) {
      const target = path.join(outDir, `golden.${format}`);
      await stubSaveDialog(app, { canceled: false, filePath: target });
      const exported = await callApiOk<{ path: string; bytesWritten: number; cancelled: boolean }>(
        page,
        'export.save',
        {
          source: { kind: 'result', resultId: search.requestId },
          format,
          defaultFilename: 'search',
        },
      );
      expect(exported.path).toBe(target);
      expect(exported.cancelled).toBe(false);
      const actual = fs.readFileSync(target, 'utf8');
      const expected = readTextFile(fixturePath(`export.expected.${format}`));
      if (format === 'json') {
        expect(normalizeExportJson(JSON.parse(actual) as Record<string, unknown>)).toEqual(
          normalizeExportJson(JSON.parse(expected) as Record<string, unknown>),
        );
      } else {
        expect(actual).toBe(expected);
      }
      expect(exported.bytesWritten).toBe(Buffer.byteLength(actual, 'utf8'));
    }

    // Fetch ExportControls UI: save to the dialog path, then cancellation.
    const uiTarget = path.join(outDir, 'fetch-ui.txt');
    await stubSaveDialog(app, { canceled: false, filePath: uiTarget });
    await fetchResult.getByRole('button', { name: 'Save export…' }).click();
    const successNote = fetchResult.locator('.success-note');
    await expect(successNote).toContainText('Saved ');
    await expect(successNote).toContainText(uiTarget);
    const savedFetch = fs.readFileSync(uiTarget, 'utf8');
    expect(savedFetch).toContain('<PubmedArticleSet>');
    expect(savedFetch).toContain('Example cancer study');
    const dialogCalls = await getSaveDialogCalls(app);
    expect(dialogCalls).toHaveLength(1);
    expect(dialogCalls[0].defaultPath).toBe('entrez-fetch-pubmed.txt');

    await stubSaveDialog(app, { canceled: true });
    await fetchResult.getByRole('button', { name: 'Save export…' }).click();
    await expect(fetchResult.getByText('Export cancelled.')).toBeVisible();
    await expect(successNote).toHaveCount(0);
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('HISTORY-03: local raw snapshot, recall touch, delete removes raw, export excludes NCBI/raw bytes, import merge/replace, and clear local', async () => {
  const profile = createProfile();
  installFakeTools(profile);
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { page } = session;

    await callApiOk<SearchApiResult>(page, 'search.run', {
      db: 'pubmed',
      term: 'cancer',
      useHistory: true,
    });
    const rawSentinel = 'RAW_SNAPSHOT_SENTINEL_CONTENT';
    const savedA = await callApiOk<{ historyId: string }>(page, 'history.save', {
      entry: localEntryPayload('Local snapshot A', rawSentinel),
    });
    const savedB = await callApiOk<{ historyId: string }>(page, 'history.save', {
      entry: localEntryPayload('Local plain B'),
    });

    const initial = await callApiOk<{ entries: HistoryEntrySummary[] }>(page, 'history.list', {});
    const entryA = initial.entries.find((entry) => entry.id === savedA.historyId);
    expect(entryA?.rawRef).toBeTruthy();
    const rawPath = path.join(profile.userData, 'history', 'raw', String(entryA?.rawRef));
    expect(fs.existsSync(rawPath)).toBe(true);
    expect(fs.readFileSync(rawPath, 'utf8')).toBe(rawSentinel);

    await navTo(page, 'History');
    const historyView = view(page, 'History view');
    await historyView.getByRole('button', { name: 'Refresh' }).click();
    const articleA = historyView.locator('article[aria-label="History entry: Local snapshot A"]');
    const articleB = historyView.locator('article[aria-label="History entry: Local plain B"]');
    await expect(articleA).toBeVisible();
    await expect(articleB).toBeVisible();
    await expect(articleB.getByRole('button', { name: 'View raw' })).toHaveCount(0);

    // View raw snapshot from local history.
    await articleA.getByRole('button', { name: 'View raw' }).click();
    const rawSection = historyView.locator('section[aria-label="Raw snapshot"]');
    await expect(rawSection).toBeVisible();
    await expect(rawSection.getByText('Raw snapshot — Local snapshot A')).toBeVisible();
    await expect(rawSection.locator('[data-testid="raw-stdout"]')).toHaveText(rawSentinel);
    await rawSection.getByRole('button', { name: 'Close' }).click();
    await expect(rawSection).toHaveCount(0);

    // Recall reconstructs the Search request and touches lastUsedAt.
    const beforeTouch = entryA?.lastUsedAt ?? '';
    await page.waitForTimeout(50);
    await articleA.getByRole('button', { name: 'Recall' }).click();
    const searchView = view(page, 'Search view');
    await expect(searchView).toBeVisible();
    await expect(searchView.locator('#search-term')).toHaveValue('cancer');
    await expect
      .poll(async () => {
        const entries = await callApiOk<{ entries: HistoryEntrySummary[] }>(page, 'history.list', {});
        return entries.entries.find((entry) => entry.id === savedA.historyId)?.lastUsedAt ?? '';
      })
      .not.toBe(beforeTouch);

    // Export history from the UI: local entries only, no NCBI sessions, no raw bytes.
    await navTo(page, 'History');
    await historyView.getByRole('button', { name: 'Export…' }).click();
    let dialog = page.getByRole('dialog');
    await expect(dialog.getByRole('heading', { name: 'Export history' })).toBeVisible();
    const exportText = await dialog.getByLabel('Export history content').inputValue();
    expect(exportText).not.toContain(rawSentinel);
    const exportedDoc = JSON.parse(exportText) as {
      kind: string;
      schemaVersion: number;
      entries: Array<{ label: string; kind: string }>;
    };
    expect(exportedDoc.kind).toBe('entrez-gui-history');
    expect(exportedDoc.schemaVersion).toBe(1);
    expect(exportedDoc.entries.every((entry) => entry.kind === 'local')).toBe(true);
    expect(exportedDoc.entries.map((entry) => entry.label).sort()).toEqual(
      ['Local plain B', 'Local snapshot A'].sort(),
    );
    expect(exportedDoc.entries.some((entry) => entry.label === 'cancer')).toBe(false);
    await dialog.getByRole('button', { name: 'Close' }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);

    // Delete with confirmation; cancel keeps the entry, confirm removes entry and raw file.
    await articleA.getByRole('button', { name: 'Delete' }).click();
    let confirm = page.getByRole('dialog');
    await expect(confirm.getByRole('heading', { name: 'Delete history entry' })).toBeVisible();
    await expect(confirm.getByText(/raw snapshot is removed/)).toBeVisible();
    await confirm.getByRole('button', { name: 'Cancel' }).click();
    await expect(articleA).toBeVisible();

    await articleA.getByRole('button', { name: 'Delete' }).click();
    confirm = page.getByRole('dialog');
    await confirm.getByRole('button', { name: 'Delete entry' }).click();
    await expect(page.locator('.notice')).toContainText('Deleted history entry "Local snapshot A".');
    await expect(articleA).toHaveCount(0);
    await expect.poll(() => fs.existsSync(rawPath)).toBe(false);
    const missingRaw = await callApi(page, 'history.getRaw', { historyId: savedA.historyId });
    expect(missingRaw.ok).toBe(false);
    if (!missingRaw.ok) {
      expect(missingRaw.error.code).toBe('NOT_FOUND');
      expect(missingRaw.error.stage).toBe('storage');
    }

    // Import history: local JSON validation, merge, then replace.
    await historyView.getByRole('button', { name: 'Import…' }).click();
    dialog = page.getByRole('dialog');
    await expect(dialog.getByRole('heading', { name: 'Import history' })).toBeVisible();
    const importArea = dialog.getByLabel('Import history content');
    await importArea.fill('{oops');
    await dialog.getByRole('button', { name: 'Import (merge)' }).click();
    await expect(dialog.getByText('The text is not valid JSON.')).toBeVisible();

    const exportedAt = new Date().toISOString();
    const mergeDoc = {
      kind: 'entrez-gui-history',
      schemaVersion: 1,
      exportedAt,
      entries: [importedLocalEntry('Imported entry from doc', 'req_import0001')],
    };
    await importArea.fill(JSON.stringify(mergeDoc));
    await dialog.getByRole('button', { name: 'Import (merge)' }).click();
    await expect(page.locator('.notice')).toContainText('History imported.');
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(historyView.locator('article[aria-label="History entry: Imported entry from doc"]')).toBeVisible();
    await expect(articleB).toBeVisible();

    await historyView.getByRole('button', { name: 'Import…' }).click();
    dialog = page.getByRole('dialog');
    await dialog.locator('#history-import-mode').selectOption('replace');
    const replaceDoc = {
      kind: 'entrez-gui-history',
      schemaVersion: 1,
      exportedAt,
      entries: [importedLocalEntry('Replacement entry only', 'req_import0002')],
    };
    await dialog.getByLabel('Import history content').fill(JSON.stringify(replaceDoc));
    await dialog.getByRole('button', { name: 'Import (replace)' }).click();
    await expect(page.locator('.notice')).toContainText('History imported.');
    await expect(historyView.locator('article[aria-label="History entry: Replacement entry only"]')).toBeVisible();
    await expect(articleB).toHaveCount(0);
    await expect(historyView.locator('article[aria-label="History entry: Imported entry from doc"]')).toHaveCount(0);
    await expect(historyView.locator('article[aria-label="History entry: cancer"]')).toBeVisible();

    // Clear local history with confirmation; NCBI sessions are preserved.
    await historyView.getByRole('button', { name: 'Clear local history' }).click();
    const clearDialog = page.getByRole('dialog');
    await expect(clearDialog.getByRole('heading', { name: 'Clear local history' })).toBeVisible();
    await clearDialog.getByRole('button', { name: 'Cancel' }).click();
    await expect(historyView.locator('article[aria-label="History entry: Replacement entry only"]')).toBeVisible();
    await historyView.getByRole('button', { name: 'Clear local history' }).click();
    const clearDialog2 = page.getByRole('dialog');
    await clearDialog2.getByRole('button', { name: 'Clear local history' }).click();
    await expect(page.locator('.notice')).toContainText('Cleared 1 local history entries.');
    await expect(historyView.locator('article[aria-label="History entry: Replacement entry only"]')).toHaveCount(0);
    await expect(historyView.locator('article[aria-label="History entry: cancer"]')).toBeVisible();
    const finalList = await callApiOk<{ entries: HistoryEntrySummary[] }>(page, 'history.list', {});
    expect(finalList.entries.filter((entry) => entry.kind === 'local')).toEqual([]);
    expect(finalList.entries.some((entry) => entry.kind === 'ncbi' && entry.label === 'cancer')).toBe(true);
    expect(savedB.historyId).toBeTruthy();
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('FREE-07/FREE-08/FREE-09: dry-run spawns nothing, preview matches executed argv, two/three-stage pipelines, positional UI error', async () => {
  const profile = createProfile();
  installFakeTools(profile);
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { page } = session;

    await navTo(page, 'Free Command');
    const freeView = view(page, 'Free Command view');
    const textarea = freeView.locator('#free-text');
    const twoStage = 'esearch -db pubmed -query cancer | esummary -db pubmed';
    await textarea.fill(twoStage);
    clearCalls(profile);

    // API dry-run returns the preview and spawns zero processes.
    const dry = await callApiOk<FreeDryRunResult>(page, 'free.run', { text: twoStage, dryRun: true });
    expect(dry.dryRun).toBe(true);
    expect(dry.preview.display).toBe(twoStage);
    expect(dry.preview.stages.map((stage) => stage.tool)).toEqual(['esearch', 'esummary']);
    expect(dry.preview.stages[0].argv).toEqual(['esearch', '-db', 'pubmed', '-query', 'cancer']);
    expect(dry.preview.stages[1].argv).toEqual(['esummary', '-db', 'pubmed']);
    expect(readCalls(profile)).toEqual([]);

    // UI Preview (dry run) renders the exact preview without spawning.
    await freeView.getByRole('button', { name: 'Preview (dry run)' }).click();
    const previewSection = freeView.locator('section[aria-label="Command preview"]');
    await expect(previewSection).toBeVisible();
    await expect(previewSection.locator('.stage-list li')).toHaveCount(2);
    await expect(previewSection.locator('.preview-display pre')).toHaveText(twoStage);
    expect(readCalls(profile)).toEqual([]);

    const apiPreview = await callApiOk<FreePreviewShape>(page, 'free.preview', { text: twoStage });
    expect(apiPreview.display).toBe(dry.preview.display);
    expect(apiPreview.stages.map((stage) => stage.argv)).toEqual(
      dry.preview.stages.map((stage) => stage.argv),
    );

    // Real two-stage run returns the same preview and executes the displayed argv.
    await freeView.getByRole('button', { name: 'Run pipeline' }).click();
    const resultSection = freeView.locator('section[aria-label="Pipeline result"]');
    await expect(resultSection).toBeVisible();
    const resultPreview = resultSection.locator('section[aria-label="Command preview"]');
    await expect(resultPreview.locator('.preview-display pre')).toHaveText(dry.preview.display);
    const displayedArgvs = await resultPreview.locator('.stage-argv').allInnerTexts();
    expect(displayedArgvs).toEqual(dry.preview.stages.map((stage) => stage.argv.join(' ')));

    const twoStageCalls = readCalls(profile);
    expect(twoStageCalls.map((call) => call.tool)).toEqual(['esearch', 'esummary']);
    expect(twoStageCalls[0].args).toEqual(dry.preview.stages[0].argv.slice(1));
    expect(twoStageCalls[1].args).toEqual(dry.preview.stages[1].argv.slice(1));

    const outputPanel = resultSection.locator('section[aria-label="Command output"]');
    await expect(outputPanel.getByRole('button', { name: 'Table' })).toHaveAttribute('aria-pressed', 'true');
    await expect(outputPanel.getByText('Example cancer study').first()).toBeVisible();
    await outputPanel.getByRole('button', { name: 'Raw' }).click();
    await expect(outputPanel.locator('[data-testid="raw-output"]')).toContainText('<DocumentSummary');

    // Save the pipeline to local history.
    await resultSection.getByRole('button', { name: 'Save command to history' }).click();
    await expect(page.locator('.notice')).toContainText('Pipeline saved to local history.');
    const listed = await callApiOk<{ entries: HistoryEntrySummary[] }>(page, 'history.list', {});
    const freeEntry = listed.entries.find((entry) => entry.kind === 'local' && entry.operation === 'free');
    expect(freeEntry).toBeDefined();
    expect(freeEntry?.label).toBe('Pipeline: esearch…');
    expect(freeEntry?.request?.params?.text).toBe(twoStage);

    // Three-stage pipeline including xtract.
    const threeStage =
      'esearch -db pubmed -query cancer | esummary -db pubmed | xtract -pattern DocumentSummary -element Title';
    await textarea.fill(threeStage);
    const preview3 = await callApiOk<FreePreviewShape>(page, 'free.preview', { text: threeStage });
    expect(preview3.stages.map((stage) => stage.tool)).toEqual(['esearch', 'esummary', 'xtract']);
    clearCalls(profile);
    await freeView.getByRole('button', { name: 'Run pipeline' }).click();
    await expect(resultPreview.locator('.preview-display pre')).toHaveText(threeStage);
    const displayed3 = await resultPreview.locator('.stage-argv').allInnerTexts();
    expect(displayed3).toEqual(preview3.stages.map((stage) => stage.argv.join(' ')));
    const threeCalls = readCalls(profile);
    expect(threeCalls.map((call) => call.tool)).toEqual(['esearch', 'esummary', 'xtract']);
    for (let index = 0; index < 3; index += 1) {
      expect(threeCalls[index].args).toEqual(preview3.stages[index].argv.slice(1));
    }
    const outputPanel3 = resultSection.locator('section[aria-label="Command output"]');
    await expect(outputPanel3.getByRole('button', { name: 'Raw' })).toHaveAttribute('aria-pressed', 'true');
    await expect(outputPanel3.locator('[data-testid="raw-output"]')).toContainText('Example cancer study');

    // Invalid input renders a positional error; unknown executable is FORBIDDEN_EXECUTABLE.
    await textarea.fill('esearch -db pubmed -query "unterminated');
    await freeView.getByRole('button', { name: 'Run pipeline' }).click();
    const banner = freeView.locator('.banner-error');
    await expect(banner.locator('.banner-code')).toHaveText('INVALID_FREE_COMMAND');
    await expect(banner.locator('.banner-details')).toContainText('unbalanced quote');
    await expect(banner.locator('.banner-details')).toContainText('position');
    await expect(banner.locator('.banner-details')).toContainText('column');
    await expect(freeView.locator('section[aria-label="Pipeline result"]')).toHaveCount(0);

    const unknown = await callApi(page, 'free.run', { text: 'curl https://example.com', dryRun: false });
    expect(unknown.ok).toBe(false);
    if (!unknown.ok) {
      const error = unknown.error as NormalizedErrorShape;
      expect(error.code).toBe('FORBIDDEN_EXECUTABLE');
      expect(error.stage).toBe('validation');
      expect(error.retryable).toBe(false);
      const details = error.details as Record<string, unknown>;
      expect(details.reason).toBe('UNKNOWN_EXECUTABLE');
      expect(typeof details.position).toBe('number');
      expect(details.column).toBe((details.position as number) + 1);
      expect(details.token).toBe('curl');
    }
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('LINKS-02: available targets, target validation, elink groups, and target follow-up into Summary', async () => {
  const profile = createProfile();
  installFakeTools(profile);
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { page } = session;

    await navTo(page, 'Links');
    const linksView = view(page, 'Links view');

    // API available mode uses einfo and requires no IDs or history session.
    const apiAvailable = await callApiOk<{
      mode: string;
      groups: unknown[];
      availableTargets: string[];
    }>(page, 'links.run', { db: 'pubmed', mode: 'available' });
    expect(apiAvailable.mode).toBe('available');
    expect(apiAvailable.availableTargets).toEqual(['pmc', 'protein']);
    expect(apiAvailable.groups).toEqual([]);

    // UI available mode hides IDs and renders available target chips.
    await linksView.locator('#links-mode').selectOption('available');
    await expect(linksView.locator('#links-ids')).toHaveCount(0);
    await linksView.getByRole('button', { name: 'Run links' }).click();
    const result = linksView.locator('section[aria-label="Links result"]');
    await expect(result).toBeVisible();
    await expect(result.getByText('2 available targets · mode available')).toBeVisible();
    const chips = await result.locator('.chip').allInnerTexts();
    expect(chips.map((chip) => chip.trim())).toEqual(['pmc', 'protein']);
    await expect(result.locator('.link-group')).toHaveCount(0);
    const einfoCalls = callsFor(profile, 'einfo');
    expect(einfoCalls).toHaveLength(2);
    expect(einfoCalls[1].args).toEqual(['-db', 'pubmed']);

    // Missing targetDb fails validation with VALIDATION_ERROR.
    const missingTarget = await callApi(page, 'links.run', {
      db: 'pubmed',
      mode: 'target',
      ids: ['12345'],
    });
    expect(missingTarget.ok).toBe(false);
    if (!missingTarget.ok) {
      expect(missingTarget.error.code).toBe('VALIDATION_ERROR');
      expect(missingTarget.error.stage).toBe('validation');
    }

    // Target mode requires and uses dbto; blank target disables the form.
    await linksView.locator('#links-mode').selectOption('target');
    await expect(linksView.locator('#links-target')).toBeVisible();
    await linksView.locator('#links-ids').fill('12345');
    await linksView.locator('#links-target').focus();
    await linksView.locator('#links-target').blur();
    await expect(linksView.getByText('Database is required.')).toBeVisible();
    await expect(linksView.getByRole('button', { name: 'Run links' })).toBeDisabled();

    await linksView.locator('#links-target').fill('pmc');
    await expect(linksView.getByRole('button', { name: 'Run links' })).toBeEnabled();
    await linksView.getByRole('button', { name: 'Run links' }).click();
    await expect.poll(() => callsFor(profile, 'elink').length).toBe(1);
    expect(callsFor(profile, 'elink')[0].args).toEqual([
      '-db',
      'pubmed',
      '-id',
      '12345',
      '-target',
      'pmc',
    ]);
    await expect(result.getByText(/link groups · mode target/)).toBeVisible();

    // Neighbors mode fills groups and supports target follow-up into Summary.
    await linksView.locator('#links-mode').selectOption('neighbors');
    await linksView.getByRole('button', { name: 'Run links' }).click();
    await expect.poll(() => callsFor(profile, 'elink').length).toBe(2);
    expect(callsFor(profile, 'elink')[1].args).toEqual(['-db', 'pubmed', '-id', '12345', '-related']);
    await expect(result.getByText('2 link groups · mode neighbors')).toBeVisible();
    await expect(result.getByText('pubmed → pubmed')).toBeVisible();
    await expect(result.getByText('pubmed → pmc')).toBeVisible();

    await result.getByRole('checkbox', { name: 'Select row 0:0' }).check();
    const follow = result.getByRole('button', { name: 'Summarize selected targets (2)' });
    await expect(follow).toBeEnabled();
    await follow.click();
    const summaryView = view(page, 'Summary view');
    await expect(summaryView).toBeVisible();
    await expect(summaryView.locator('#summary-ids')).toHaveValue('99999\n88888');
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});
