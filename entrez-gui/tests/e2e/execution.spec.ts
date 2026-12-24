import { test, expect } from 'playwright/test';
import * as fs from 'node:fs';
import * as path from 'node:path';
import {
  callApi,
  callsFor,
  cleanupProfile,
  createProfile,
  installFakeTools,
  launchApp,
  navTo,
  readProgressEvents,
  startProgressCapture,
  view,
  writeSettings,
  type NormalizedErrorShape,
} from './helpers';

interface ProgressEvent {
  requestId: string;
  phase: string;
  message: string;
}

test('EXEC-09: cancelling a slow search kills the run quickly, returns CANCELLED, and leaves the app usable', async () => {
  const profile = createProfile();
  installFakeTools(profile, { nquire: 'exec sleep 10' });
  writeSettings(profile, { binaryDirectory: profile.binDir, timeoutMs: 30_000 });
  const session = await launchApp(profile);
  try {
    const { page } = session;
    await startProgressCapture(page);
    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    await searchView.locator('#search-term').fill('cancer');
    await searchView.getByRole('button', { name: 'Run search' }).click();

    // Wait until the fake nquire process actually started (the handler records
    // the in-flight abort controller before spawning).
    await expect.poll(() => callsFor(profile, 'nquire').length).toBe(1);
    const cancelButton = searchView.getByRole('button', { name: 'Cancel' });
    await expect(cancelButton).toBeEnabled();

    const started = Date.now();
    await cancelButton.click();
    const banner = searchView.locator('.banner-info');
    await expect(banner.locator('.banner-code')).toHaveText('CANCELLED');
    const elapsed = Date.now() - started;
    expect(elapsed).toBeLessThan(6_000);
    await expect(searchView.locator('.loading-block')).toHaveCount(0);
    await expect(searchView.locator('section[aria-label="Search result"]')).toHaveCount(0);

    // Progress events and the command reply have no guaranteed order, so wait for the events.
    await expect
      .poll(async () => (await readProgressEvents<ProgressEvent>(page)).map((event) => event.phase))
      .toEqual(expect.arrayContaining(['running', 'error']));

    // App remains usable: replace the slow tool with the normal fixture and run again.
    installFakeTools(profile);
    await searchView.getByRole('button', { name: 'Run search' }).click();
    await expect(searchView.locator('section[aria-label="Search result"]')).toBeVisible();
    await expect(searchView.getByText('2 results matched')).toBeVisible();
    // One cancelled call, then the single ESearch call of the new search, plus its summaries.
    expect(callsFor(profile, 'nquire')).toHaveLength(2);
    expect(callsFor(profile, 'esummary')).toHaveLength(1);
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('EXEC-10: slow command exceeding timeout returns TIMEOUT, shows Retry, clears progress, and records phase error', async () => {
  const profile = createProfile();
  installFakeTools(profile, { nquire: 'exec sleep 10' });
  writeSettings(profile, { binaryDirectory: profile.binDir, timeoutMs: 1_500 });
  const session = await launchApp(profile);
  try {
    const { page } = session;
    await startProgressCapture(page);
    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    await searchView.locator('#search-term').fill('cancer');
    const started = Date.now();
    await searchView.getByRole('button', { name: 'Run search' }).click();

    const banner = searchView.locator('.banner-error');
    await expect(banner.locator('.banner-code')).toHaveText('TIMEOUT');
    const elapsed = Date.now() - started;
    expect(elapsed).toBeGreaterThanOrEqual(1_000);
    expect(elapsed).toBeLessThan(8_000);
    await expect(banner.getByRole('button', { name: 'Retry' })).toBeVisible();
    await expect(searchView.locator('.loading-block')).toHaveCount(0);
    await expect(searchView.locator('section[aria-label="Search result"]')).toHaveCount(0);

    // Progress events and the command reply have no guaranteed order, so wait for the final 'error' phase.
    await expect
      .poll(async () => {
        const phases = (await readProgressEvents<ProgressEvent>(page)).map((event) => event.phase);
        return phases[phases.length - 1];
      })
      .toBe('error');
    const events = await readProgressEvents<ProgressEvent>(page);
    const phases = events.map((event) => event.phase);
    expect(phases).toContain('validating');
    expect(phases).toContain('running');
    expect(phases[phases.length - 1]).toBe('error');
    expect(JSON.stringify(events)).not.toContain('partial');
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('EXEC-13: failed command with partial stdout returns COMMAND_FAILED with partial output and the UI never presents success', async () => {
  const profile = createProfile();
  installFakeTools(profile, {
    nquire: ['printf \'partial stdout before failure\\n\'', 'printf \'fatal stderr detail\\n\' >&2', 'exit 3'].join(
      '\n',
    ),
  });
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { page } = session;

    // API surface: normalized error details carry partial stdout/stderr and stage outcomes.
    const apiRun = await callApi(page, 'search.run', { db: 'pubmed', term: 'cancer' });
    expect(apiRun.ok).toBe(false);
    if (!apiRun.ok) {
      const error = apiRun.error as NormalizedErrorShape;
      expect(error.code).toBe('COMMAND_FAILED');
      expect(error.retryable).toBe(true);
      expect(error.stage).toBe('spawn');
      expect(String(error.details?.partialStdout)).toContain('partial stdout before failure');
      expect(String(error.details?.partialStderr)).toContain('fatal stderr detail');
      expect(error.details?.stdoutTruncated).toBe(false);
      expect(error.details?.stderrTruncated).toBe(false);
      const outcomes = error.details?.stageOutcomes as Array<Record<string, unknown>> | undefined;
      expect(Array.isArray(outcomes)).toBe(true);
      expect(outcomes?.[0]?.exitCode).toBe(3);
    }

    // UI surface: error alert only, no result card or success status.
    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    await searchView.locator('#search-term').fill('cancer');
    await searchView.getByRole('button', { name: 'Run search' }).click();
    const banner = searchView.locator('.banner-error');
    await expect(banner.locator('.banner-code')).toHaveText('COMMAND_FAILED');
    await expect(searchView.locator('section[aria-label="Search result"]')).toHaveCount(0);
    await expect(searchView.locator('.result-card')).toHaveCount(0);
    await expect(searchView.getByText('results matched')).toHaveCount(0);
    expect(callsFor(profile, 'nquire')).toHaveLength(2);
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('EXEC-14: a failing fixture runs exactly once, offers Retry only because retryable is true, and retries only on manual click', async () => {
  const profile = createProfile();
  const counterPath = path.join(profile.root, 'run-counter.txt');
  const safeCounter = counterPath.replace(/'/g, `'\\''`);
  installFakeTools(profile, {
    nquire: [
      `c=0`,
      `if [ -f '${safeCounter}' ]; then c=$(cat '${safeCounter}'); fi`,
      `c=$((c+1))`,
      `printf '%s' "$c" > '${safeCounter}'`,
      `printf 'counter failure run %s\\n' "$c" >&2`,
      `exit 1`,
    ].join('\n'),
  });
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { page } = session;
    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    await searchView.locator('#search-term').fill('cancer');
    await searchView.getByRole('button', { name: 'Run search' }).click();
    const banner = searchView.locator('.banner-error');
    await expect(banner.locator('.banner-code')).toHaveText('COMMAND_FAILED');
    await expect.poll(() => fs.readFileSync(counterPath, 'utf8')).toBe('1');
    await page.waitForTimeout(500);
    expect(fs.readFileSync(counterPath, 'utf8')).toBe('1');

    const retry = banner.getByRole('button', { name: 'Retry' });
    await expect(retry).toBeVisible();
    await retry.click();
    await expect.poll(() => fs.readFileSync(counterPath, 'utf8')).toBe('2');
    await expect(banner.locator('.banner-code')).toHaveText('COMMAND_FAILED');
    await page.waitForTimeout(500);
    expect(fs.readFileSync(counterPath, 'utf8')).toBe('2');
    expect(callsFor(profile, 'nquire')).toHaveLength(2);
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});
