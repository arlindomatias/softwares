// A fake Entrez Direct tool that does NOT exec: a shell that stays alive and starts
// `sleep` children, like the real tools (which start curl, ecollect, xtract, sleep).
// Cancel, timeout and closing the app must end the whole process tree, promptly.
// POSIX only: the fake tools are shell scripts and the checks use PIDs.

import { test, expect } from 'playwright/test';
import * as fs from 'node:fs';
import * as path from 'node:path';
import {
  callsFor,
  cleanupProfile,
  createProfile,
  installFakeTools,
  launchApp,
  navTo,
  view,
  writeSettings,
  type E2EProfile,
} from './helpers';

test.skip(process.platform === 'win32', 'The fake tools are POSIX shell scripts.');

const pidsFile = (profile: E2EProfile): string => path.join(profile.root, 'tree-pids');

const readPids = (profile: E2EProfile): number[] =>
  fs.existsSync(pidsFile(profile))
    ? fs
        .readFileSync(pidsFile(profile), 'utf8')
        .split('\n')
        .map((line) => Number(line.trim()))
        .filter((n) => Number.isInteger(n) && n > 1)
    : [];

function isAlive(pid: number): boolean {
  try {
    process.kill(pid, 0);
  } catch (err) {
    return (err as NodeJS.ErrnoException).code === 'EPERM';
  }
  try {
    if (/^\d+ \(.*\) Z/.test(fs.readFileSync(`/proc/${pid}/stat`, 'utf8'))) return false;
  } catch {
    /* no /proc */
  }
  return true;
}

// Not exec'ed. `prefix` is shell code run first (for example `trap '' TERM`).
const treeTool = (profile: E2EProfile, prefix = ''): string =>
  [
    prefix,
    `echo $$ >> '${pidsFile(profile)}'`,
    `sh -c 'echo $$ >> "${pidsFile(profile)}"; exec sleep 120' &`,
    `sh -c 'echo $$ >> "${pidsFile(profile)}"; exec sleep 120'`,
  ].join('\n');

// Only the PIDs the fake tool reported are ever signalled, by exact PID.
function killLeftovers(profile: E2EProfile): void {
  for (const pid of readPids(profile)) {
    if (isAlive(pid)) {
      try {
        process.kill(pid, 'SIGKILL');
      } catch {
        /* gone */
      }
    }
  }
}

test('TREE-01: cancelling a search whose tool does not exec ends the whole process tree promptly', async () => {
  const profile = createProfile();
  installFakeTools(profile, { nquire: treeTool(profile) });
  writeSettings(profile, { binaryDirectory: profile.binDir, timeoutMs: 30_000 });
  const session = await launchApp(profile);
  try {
    const { page } = session;
    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    await searchView.locator('#search-term').fill('cancer');
    await searchView.getByRole('button', { name: 'Run search' }).click();
    await expect.poll(() => readPids(profile).length).toBe(3);
    const cancelButton = searchView.getByRole('button', { name: 'Cancel' });
    await expect(cancelButton).toBeEnabled();

    const started = Date.now();
    await cancelButton.click();
    await expect(searchView.locator('.banner-info .banner-code')).toHaveText('CANCELLED');
    expect(Date.now() - started).toBeLessThan(6_000);
    await expect.poll(() => readPids(profile).filter(isAlive).length, { timeout: 5_000 }).toBe(0);
  } finally {
    await session.close();
    killLeftovers(profile);
    cleanupProfile(profile);
  }
});

test('TREE-02: a timeout with a tool that does not exec returns TIMEOUT promptly and leaves no processes', async () => {
  const profile = createProfile();
  installFakeTools(profile, { nquire: treeTool(profile) });
  writeSettings(profile, { binaryDirectory: profile.binDir, timeoutMs: 1_500 });
  const session = await launchApp(profile);
  try {
    const { page } = session;
    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    await searchView.locator('#search-term').fill('cancer');
    const started = Date.now();
    await searchView.getByRole('button', { name: 'Run search' }).click();
    await expect(searchView.locator('.banner-error .banner-code')).toHaveText('TIMEOUT');
    expect(Date.now() - started).toBeLessThan(8_000);
    expect(readPids(profile)).toHaveLength(3);
    await expect.poll(() => readPids(profile).filter(isAlive).length, { timeout: 5_000 }).toBe(0);
  } finally {
    await session.close();
    killLeftovers(profile);
    cleanupProfile(profile);
  }
});

test('TREE-03: closing the window while a command runs leaves no descendants, even when they ignore SIGTERM', async () => {
  const profile = createProfile();
  // `trap '' TERM` is inherited by the children: only the SIGKILL at exit can end them in time.
  installFakeTools(profile, { nquire: treeTool(profile, "trap '' TERM") });
  writeSettings(profile, { binaryDirectory: profile.binDir, timeoutMs: 30_000 });
  const session = await launchApp(profile);
  try {
    const { app, page } = session;
    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    await searchView.locator('#search-term').fill('cancer');
    await searchView.getByRole('button', { name: 'Run search' }).click();
    await expect.poll(() => callsFor(profile, 'nquire').length).toBe(1);
    await expect.poll(() => readPids(profile).length).toBe(3);

    const closed = app.waitForEvent('close');
    await app
      .evaluate(({ BrowserWindow }) => {
        for (const win of BrowserWindow.getAllWindows()) win.close();
      })
      .catch(() => undefined);
    await closed;
    await expect.poll(() => readPids(profile).filter(isAlive).length, { timeout: 6_000 }).toBe(0);
  } finally {
    await session.close();
    killLeftovers(profile);
    cleanupProfile(profile);
  }
});

test('TREE-04: quitting the app while a command runs leaves no descendants', async () => {
  const profile = createProfile();
  installFakeTools(profile, { nquire: treeTool(profile, "trap '' TERM") });
  writeSettings(profile, { binaryDirectory: profile.binDir, timeoutMs: 30_000 });
  const session = await launchApp(profile);
  try {
    const { page } = session;
    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    await searchView.locator('#search-term').fill('cancer');
    await searchView.getByRole('button', { name: 'Run search' }).click();
    await expect.poll(() => readPids(profile).length).toBe(3);
    // Without cleanup at exit the surviving children keep the app's stdio open and close() would wait for them.
    const started = Date.now();
    await session.close();
    expect(Date.now() - started).toBeLessThan(15_000);
    await expect.poll(() => readPids(profile).filter(isAlive).length, { timeout: 6_000 }).toBe(0);
  } finally {
    await session.close();
    killLeftovers(profile);
    cleanupProfile(profile);
  }
});

test('TREE-05: SIGINT to the app (Ctrl-C in the starting terminal) leaves no descendants and ends the app', async () => {
  const profile = createProfile();
  installFakeTools(profile, { nquire: treeTool(profile, "trap '' TERM") });
  writeSettings(profile, { binaryDirectory: profile.binDir, timeoutMs: 30_000 });
  const session = await launchApp(profile);
  try {
    const { app, page } = session;
    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    await searchView.locator('#search-term').fill('cancer');
    await searchView.getByRole('button', { name: 'Run search' }).click();
    await expect.poll(() => readPids(profile).length).toBe(3);
    const appPid = app.process().pid;
    expect(appPid).toBeGreaterThan(1);
    const closed = app.waitForEvent('close');
    process.kill(appPid as number, 'SIGINT');
    await closed;
    await expect.poll(() => readPids(profile).filter(isAlive).length, { timeout: 6_000 }).toBe(0);
  } finally {
    await session.close();
    killLeftovers(profile);
    cleanupProfile(profile);
  }
});
