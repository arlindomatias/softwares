// The handlers with the REAL runner and fake Entrez Direct tools that do not exec:
// a shell script that stays alive and starts `sleep` children, as the real tools do.
// Cancel and timeout must return promptly and leave no descendants behind.

import { afterEach, describe, expect, it, vi } from 'vitest';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { registerHandlers } from '../../src/main/handlers';
import { createRouteTable } from '../../src/main/routes';
import { handleMessage } from '../../src/main/ipc';
import { IPC_REQUEST_CHANNELS } from '../../src/shared/ipc';
import { createRealRunner } from '../../src/core/runner/realRunner';
import type { FreeCommandRunResult } from '../../src/shared/free-command';
import type { IpcResult } from '../../src/shared/errors';
import { cleanupTmpDirs, makeContext, makeTmpDir, req } from './helpers';

vi.mock('electron', () => ({
  dialog: { showSaveDialog: vi.fn(async () => ({ canceled: true, filePath: undefined })) },
}));

const sleepMs = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

async function waitFor(condition: () => boolean, what: string, timeoutMs = 8_000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (!condition()) {
    if (Date.now() > deadline) throw new Error(`Timed out waiting for ${what}`);
    await sleepMs(20);
  }
}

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

const readPids = (file: string): number[] =>
  fs.existsSync(file)
    ? fs
        .readFileSync(file, 'utf8')
        .split('\n')
        .map((line) => Number(line.trim()))
        .filter((n) => Number.isInteger(n) && n > 1)
    : [];

describe.skipIf(process.platform === 'win32')('handlers with the real runner and non-exec fake tools', () => {
  const seen = new Set<number>();

  afterEach(() => {
    for (const pid of seen) {
      if (isAlive(pid)) {
        try {
          process.kill(pid, 'SIGKILL');
        } catch {
          /* gone */
        }
      }
    }
    seen.clear();
    cleanupTmpDirs();
  });

  function setup(timeoutMs: number) {
    const dir = makeTmpDir('entrez-gui-it-tree-');
    const pidsFile = path.join(dir, 'pids');
    // Not exec'ed: the shell stays alive with a background and a foreground `sleep` child.
    const body = [
      '#!/bin/sh',
      `echo $$ >> '${pidsFile}'`,
      `sh -c 'echo $$ >> "${pidsFile}"; exec sleep 30' &`,
      `sh -c 'echo $$ >> "${pidsFile}"; exec sleep 30'`,
      'echo done',
      '',
    ].join('\n');
    for (const tool of ['esearch', 'efetch', 'esummary', 'elink', 'einfo', 'epost', 'xtract', 'nquire']) {
      fs.writeFileSync(path.join(dir, tool), tool === 'esearch' ? body : '#!/bin/sh\nexit 0\n', { mode: 0o755 });
    }
    const ctx = makeContext(createRealRunner(), { binDir: dir, settings: { timeoutMs } });
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const track = (): number[] => {
      const pids = readPids(pidsFile);
      for (const pid of pids) seen.add(pid);
      return pids;
    };
    return { routes, track };
  }

  const freeRun = (routes: ReturnType<typeof createRouteTable>, requestId: string) =>
    handleMessage(
      IPC_REQUEST_CHANNELS.FREE_RUN,
      req(requestId, { text: 'esearch -db pubmed -query cancer', dryRun: false }),
      routes,
    ) as Promise<IpcResult<FreeCommandRunResult>>;

  it('command:cancel returns CANCELLED promptly and leaves no descendant processes', async () => {
    const { routes, track } = setup(25_000);
    const run = freeRun(routes, 'req_tree_cancel');
    await waitFor(() => track().length >= 3, 'the fake tool to start its children');
    const started = Date.now();
    const cancel = await handleMessage(
      IPC_REQUEST_CHANNELS.COMMAND_CANCEL,
      req('req_tree_cancel_c', { targetRequestId: 'req_tree_cancel' }),
      routes,
    );
    expect(cancel).toMatchObject({ ok: true, data: { cancelled: true } });
    const result = await run;
    expect(Date.now() - started).toBeLessThan(6_000);
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.error.code).toBe('CANCELLED');
    await waitFor(() => track().every((pid) => !isAlive(pid)), 'descendants to exit', 5_000);
  }, 30_000);

  it('a timeout returns TIMEOUT promptly and leaves no descendant processes', async () => {
    const { routes, track } = setup(1_000);
    const started = Date.now();
    const result = await freeRun(routes, 'req_tree_timeout');
    expect(Date.now() - started).toBeLessThan(6_000);
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.error.code).toBe('TIMEOUT');
    expect(track()).toHaveLength(3);
    await waitFor(() => track().every((pid) => !isAlive(pid)), 'descendants to exit', 5_000);
  }, 30_000);
});
