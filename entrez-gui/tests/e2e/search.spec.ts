import { test, expect } from 'playwright/test';
import {
  callApiOk,
  callsFor,
  cleanupProfile,
  createProfile,
  FIXTURE_LINUX_BIN,
  installFakeTools,
  launchApp,
  navTo,
  view,
  writeSettings,
} from './helpers';

// Fake nquire with 45 results in a fixed, non-numeric order (9000, 8999, ...),
// paged by -retstart/-retmax like NCBI. It never uses the network.
const PAGED_NQUIRE = [
  'retstart=0; retmax=20; usehistory=n',
  'while [ $# -gt 0 ]; do',
  '  case "$1" in',
  '    -retstart) retstart="$2"; shift ;;',
  '    -retmax) retmax="$2"; shift ;;',
  '    -usehistory) usehistory="$2"; shift ;;',
  '  esac',
  '  shift',
  'done',
  'i=$retstart; shown=0; ids=""',
  'while [ "$i" -lt 45 ] && [ "$shown" -lt "$retmax" ]; do',
  '  ids="$ids<Id>$((9000 - i))</Id>"',
  '  i=$((i + 1)); shown=$((shown + 1))',
  'done',
  'session=""',
  'if [ "$usehistory" = "y" ]; then session="<QueryKey>1</QueryKey><WebEnv>MCID_paged_1</WebEnv>"; fi',
  `printf '<?xml version="1.0" encoding="UTF-8" ?>\\n<eSearchResult><Count>45</Count><RetMax>%s</RetMax><RetStart>%s</RetStart>%s<IdList>%s</IdList><QueryTranslation>cancer[All Fields]</QueryTranslation></eSearchResult>\\n' "$shown" "$retstart" "$session" "$ids"`,
].join('\n');

interface HistoryList {
  entries: Array<{ kind: string; label: string; webEnv?: string }>;
}

test('SEARCH-04: Previous and Next change only retstart, keep NCBI order, and create no extra history session', async () => {
  const profile = createProfile();
  installFakeTools(profile, { nquire: PAGED_NQUIRE });
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { page } = session;
    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    const result = searchView.locator('section[aria-label="Search result"]');
    await searchView.locator('#search-term').fill('cancer');
    await searchView.locator('#search-page-size').selectOption('10');
    await searchView.getByRole('checkbox').check();
    await searchView.getByRole('button', { name: 'Run search' }).click();

    await expect(result.getByText('Showing 1-10 of 45')).toBeVisible();
    await expect(result.getByText('NCBI history session created (query key 1).')).toBeVisible();
    const uidCells = () => result.locator('tbody td:nth-child(2)').allInnerTexts();
    expect(await uidCells()).toEqual(Array.from({ length: 10 }, (_, i) => String(9000 - i)));
    await expect(result.getByRole('button', { name: 'Previous' })).toBeDisabled();

    // Unsaved form edits must not change a page change.
    await searchView.locator('#search-term').fill('edited after the run');
    await searchView.locator('#search-page-size').selectOption('100');

    await result.getByRole('button', { name: 'Next' }).click();
    await expect(result.getByText('Showing 11-20 of 45')).toBeVisible();
    expect(await uidCells()).toEqual(Array.from({ length: 10 }, (_, i) => String(8990 - i)));
    await expect(result.getByText('NCBI history session created (query key 1).')).toBeVisible();

    await result.getByRole('button', { name: 'Previous' }).click();
    await expect(result.getByText('Showing 1-10 of 45')).toBeVisible();
    for (let page = 0; page < 4; page += 1) await result.getByRole('button', { name: 'Next' }).click();
    await expect(result.getByText('Showing 41-45 of 45')).toBeVisible();
    await expect(result.getByRole('button', { name: 'Next' })).toBeDisabled();

    const searches = callsFor(profile, 'nquire').map((call) => call.args);
    const value = (args: string[], flag: string): string => args[args.indexOf(flag) + 1];
    expect(searches.map((args) => value(args, '-retstart'))).toEqual(['0', '10', '0', '10', '20', '30', '40']);
    expect(searches.every((args) => value(args, '-retmax') === '10' && value(args, '-term') === 'cancer')).toBe(true);
    // Only the first request asked for a session.
    expect(searches.map((args) => args.includes('-usehistory'))).toEqual([true, false, false, false, false, false, false]);
    // One esummary per page, for exactly the IDs of that page.
    const summaries = callsFor(profile, 'esummary').map((call) => value(call.args, '-id'));
    expect(summaries).toHaveLength(7);
    expect(summaries[1]).toBe(Array.from({ length: 10 }, (_, i) => String(8990 - i)).join(','));

    const list = await callApiOk<HistoryList>(page, 'history.list', {});
    expect(list.entries.filter((entry) => entry.kind === 'ncbi')).toHaveLength(1);
    expect(callsFor(profile, 'esearch')).toHaveLength(0);
    expect(callsFor(profile, 'efetch')).toHaveLength(0);
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('SEARCH-04: PubMed Next stops at 9,999 records and the UI says so', async () => {
  const profile = createProfile();
  installFakeTools(profile, {
    nquire: [
      'retstart=0',
      'while [ $# -gt 0 ]; do case "$1" in -retstart) retstart="$2"; shift ;; esac; shift; done',
      'n=$((9999 - retstart)); [ "$n" -gt 20 ] && n=20',
      'ids=""; i=0; while [ "$i" -lt "$n" ]; do ids="$ids<Id>$((100 + i))</Id>"; i=$((i + 1)); done',
      `printf '<eSearchResult><Count>248047</Count><RetMax>%s</RetMax><RetStart>%s</RetStart><IdList>%s</IdList></eSearchResult>\\n' "$n" "$retstart" "$ids"`,
    ].join('\n'),
  });
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { page } = session;
    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    const result = searchView.locator('section[aria-label="Search result"]');
    await searchView.locator('#search-term').fill('asthma');
    await searchView.getByRole('button', { name: 'Run search' }).click();
    await expect(result.getByText('Showing 1-20 of 248,047')).toBeVisible();
    await expect(result.getByText(/PubMed returns only the first 9,999 records/)).toBeVisible();
    await expect(result.getByRole('button', { name: 'Next' })).toBeEnabled();
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('SEARCH-05: titles, authors, and year are shown; an esummary failure keeps the IDs with a warning', async () => {
  const profile = createProfile();
  installFakeTools(profile, { esummary: 'echo "esummary: boom" >&2\nexit 2' });
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { page } = session;
    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    const result = searchView.locator('section[aria-label="Search result"]');
    await searchView.locator('#search-term').fill('cancer');
    await searchView.getByRole('button', { name: 'Run search' }).click();
    await expect(result.getByText('Showing 1-2 of 2')).toBeVisible();
    await expect(result.getByRole('cell', { name: '12345', exact: true })).toBeVisible();
    await expect(result.getByRole('columnheader', { name: 'Title' })).toHaveCount(0);
    await expect(result.getByText(/Titles, authors, and years are unavailable: esummary failed \(Command failed with exit code 2\)/)).toBeVisible();

    // The IDs still work for follow-ups.
    await result.getByRole('checkbox', { name: 'Select row 12345' }).check();
    await expect(result.getByRole('button', { name: 'Summarize selected (1)' })).toBeEnabled();

    // Healthy summaries: all three columns.
    installFakeTools(profile);
    await searchView.getByRole('button', { name: 'Run search' }).click();
    await expect(result.getByRole('columnheader', { name: 'Title' })).toBeVisible();
    await expect(result.getByRole('columnheader', { name: 'Authors' })).toBeVisible();
    await expect(result.getByRole('columnheader', { name: 'Year' })).toBeVisible();
    await expect(result.getByRole('cell', { name: 'Example title 67890' })).toBeVisible();
    await expect(result.getByRole('cell', { name: '2023' })).toBeVisible();
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('SEARCH-06: Free Command rejects nquire and runs nothing', async () => {
  const profile = createProfile();
  installFakeTools(profile);
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { page } = session;
    await navTo(page, 'Free Command');
    const freeView = view(page, 'Free Command view');
    await freeView.locator('textarea').fill('nquire -url https://example.com esearch.fcgi -db pubmed -term cancer');
    await freeView.getByRole('button', { name: 'Run pipeline' }).click();
    await expect(freeView.locator('.banner-code')).toHaveText('FORBIDDEN_EXECUTABLE');
    expect(callsFor(profile, 'nquire')).toHaveLength(0);
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('SEARCH-04: replaying a saved search restores its term, offset, and page size', async () => {
  const profile = createProfile();
  installFakeTools(profile, { nquire: PAGED_NQUIRE });
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { page } = session;
    await callApiOk(page, 'history.save', {
      entry: {
        kind: 'local',
        operation: 'search',
        label: 'Saved page three',
        db: 'pubmed',
        request: {
          operation: 'search',
          db: 'pubmed',
          summary: 'cancer',
          params: { term: 'cancer', retmax: 7, retstart: 14, sort: 'Title' },
        },
        summary: { count: 45, idsPreview: [], truncated: true },
      },
    });
    await navTo(page, 'History');
    const historyView = view(page, 'History view');
    await historyView.getByRole('button', { name: 'Refresh' }).click();
    await historyView.locator('article[aria-label="History entry: Saved page three"]').getByRole('button', { name: 'Recall' }).click();

    const searchView = view(page, 'Search view');
    await expect(searchView.locator('#search-term')).toHaveValue('cancer');
    await expect(searchView.locator('#search-page-size')).toHaveValue('7');
    await expect(searchView.locator('#search-sort')).toHaveValue('Title');
    await searchView.getByRole('button', { name: 'Run search' }).click();
    const result = searchView.locator('section[aria-label="Search result"]');
    await expect(result.getByText('Showing 15-21 of 45')).toBeVisible();
    const args = callsFor(profile, 'nquire')[0].args;
    expect(args.slice(args.indexOf('-retstart'), args.indexOf('-retstart') + 4)).toEqual(['-retstart', '14', '-retmax', '7']);
    // NCBI's own "ignored" message is what tells the user about the retired sort.
    expect(args[args.indexOf('-sort') + 1]).toBe('Title');
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('SEARCH-07: one timeout covers the whole search', async () => {
  const profile = createProfile();
  // Each step is shorter than the timeout; together they are not.
  installFakeTools(profile, {
    nquire: `sleep 1.2\nexec '${FIXTURE_LINUX_BIN}/nquire' "$@"`,
    esummary: 'sleep 1.2\necho "<DocumentSummarySet/>"',
  });
  writeSettings(profile, { binaryDirectory: profile.binDir, timeoutMs: 2_000 });
  const session = await launchApp(profile);
  try {
    const { page } = session;
    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    await searchView.locator('#search-term').fill('cancer');
    const started = Date.now();
    await searchView.getByRole('button', { name: 'Run search' }).click();
    await expect(searchView.locator('.banner-error .banner-code')).toHaveText('TIMEOUT');
    expect(Date.now() - started).toBeLessThan(6_000);
    expect(callsFor(profile, 'nquire')).toHaveLength(1);
    expect(callsFor(profile, 'esummary')).toHaveLength(1);
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});
