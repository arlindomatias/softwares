// Process-tree termination of the real runner (timeout, cancel, output limit).
//
// Entrez Direct tools are shell scripts that start other processes, so killing
// only the direct child is not enough. The real-process tests below use scripts
// that are NOT exec'ed (a shell that stays alive and starts grandchildren), write
// every PID they start to a file, and check that the processes are really gone.
// Windows and process-group behaviour that cannot run on this machine is covered
// with an injected platform and kill functions.

import { afterEach, describe, expect, it } from 'vitest';
import { EventEmitter } from 'node:events';
import { PassThrough } from 'node:stream';
import type { ChildProcess } from 'node:child_process';
import { spawnSync } from 'node:child_process';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { createRealRunner } from '../../../src/core/runner/realRunner';
import {
  createTaskkill,
  installExitCleanup,
  killTrackedGroupsSync,
  trackedGroupCount,
  type ExitHookProcess,
} from '../../../src/core/runner/processGroups';

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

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
    // A zombie (exited, not yet reaped) is not running any more.
    if (/^\d+ \(.*\) Z/.test(fs.readFileSync(`/proc/${pid}/stat`, 'utf8'))) return false;
  } catch {
    /* no /proc (not Linux): kill(pid, 0) alone decides */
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

describe.skipIf(process.platform === 'win32')('realRunner kills the whole process tree (real processes)', () => {
  const dirs: string[] = [];
  const allPids = new Set<number>();

  afterEach(() => {
    // Only processes whose PIDs the test scripts reported are killed, by exact PID.
    for (const pid of allPids) {
      if (isAlive(pid)) {
        try {
          process.kill(pid, 'SIGKILL');
        } catch {
          /* gone */
        }
      }
    }
    allPids.clear();
    for (const dir of dirs.splice(0)) fs.rmSync(dir, { recursive: true, force: true });
  });

  function makeDir(): string {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'entrez-gui-killtree-'));
    dirs.push(dir);
    return dir;
  }

  function script(dir: string, name: string, body: string): string {
    const file = path.join(dir, name);
    fs.writeFileSync(file, `#!/bin/sh\n${body}\n`, { mode: 0o755 });
    return file;
  }

  // A shell that stays alive (no exec), one background grandchild and one foreground grandchild.
  // Each reports its PID. $PIDS names the report file.
  const treeBody = (prefix = '', suffix = 'echo done') =>
    [
      prefix,
      'echo $$ >> "$PIDS"',
      `sh -c 'echo $$ >> "$PIDS"; exec sleep 30' &`,
      `sh -c 'echo $$ >> "$PIDS"; exec sleep 30'`,
      suffix,
    ].join('\n');

  // Starts the tree first, and only then writes `emit` (a shell command) from the leader.
  const emitAfterTree = (emit: string) =>
    [
      'echo $$ >> "$PIDS"',
      `sh -c 'echo $$ >> "$PIDS"; exec sleep 30' &`,
      `sh -c 'echo $$ >> "$PIDS"; exec sleep 30' &`,
      'while [ "$(wc -l < "$PIDS")" -lt 3 ]; do sleep 0.05; done',
      emit,
      'sleep 30',
    ].join('\n');

  const track = (file: string): number[] => {
    const pids = readPids(file);
    for (const pid of pids) allPids.add(pid);
    return pids;
  };

  async function waitForPids(file: string, count: number): Promise<number[]> {
    await waitFor(() => track(file).length >= count, `${count} pids in ${file}`);
    return track(file);
  }

  async function expectAllGone(pids: number[]): Promise<void> {
    await waitFor(() => pids.every((pid) => !isAlive(pid)), `pids ${pids.join(',')} to exit`, 5_000);
  }

  it('timeout: kills the shell and its grandchildren promptly (default grace)', async () => {
    const dir = makeDir();
    const pidsFile = path.join(dir, 'pids');
    const tool = script(dir, 'tool', treeBody());
    const started = Date.now();
    const result = await createRealRunner().run({
      stages: [{ index: 0, command: { argv: [tool], env: { PIDS: pidsFile } } }],
      timeoutMs: 1_000,
    });
    const elapsed = Date.now() - started;
    const pids = track(pidsFile);

    expect(pids).toHaveLength(3);
    expect(elapsed).toBeLessThan(6_000);
    expect(result.timedOut).toBe(true);
    expect(result.cancelled).toBe(false);
    expect(result.outputLimited).toBe(false);
    expect(result.stageOutcomes[0].killedBy).toBe('timeout');
    await expectAllGone(pids);
  }, 30_000);

  it('cancel: aborting kills the shell and its grandchildren promptly', async () => {
    const dir = makeDir();
    const pidsFile = path.join(dir, 'pids');
    const tool = script(dir, 'tool', treeBody());
    const ac = new AbortController();
    const run = createRealRunner().run({
      stages: [{ index: 0, command: { argv: [tool], env: { PIDS: pidsFile } } }],
      timeoutMs: 25_000,
      signal: ac.signal,
    });
    const pids = await waitForPids(pidsFile, 3);
    const started = Date.now();
    ac.abort();
    const result = await run;

    expect(Date.now() - started).toBeLessThan(6_000);
    expect(result.cancelled).toBe(true);
    expect(result.timedOut).toBe(false);
    expect(result.stageOutcomes[0].killedBy).toBe('cancel');
    await expectAllGone(pids);
  }, 30_000);

  it('output limit: kills the tree when the final stage exceeds the stdout cap', async () => {
    const dir = makeDir();
    const pidsFile = path.join(dir, 'pids');
    const tool = script(dir, 'tool', emitAfterTree('printf "%0100d" 0'));
    const started = Date.now();
    const result = await createRealRunner().run({
      stages: [{ index: 0, command: { argv: [tool], env: { PIDS: pidsFile } } }],
      timeoutMs: 25_000,
      maxStdoutBytes: 50,
    });
    const pids = track(pidsFile);

    expect(Date.now() - started).toBeLessThan(8_000);
    expect(pids).toHaveLength(3);
    expect(result.outputLimited).toBe(true);
    expect(result.timedOut).toBe(false);
    expect(result.stdoutTruncated).toBe(true);
    expect(result.stdout.length).toBe(50);
    expect(result.stageOutcomes[0].killedBy).toBe('output-limit');
    await expectAllGone(pids);
  }, 30_000);

  it('stderr limit: kills the tree when a stage exceeds the stderr cap', async () => {
    const dir = makeDir();
    const pidsFile = path.join(dir, 'pids');
    const tool = script(dir, 'tool', emitAfterTree('printf "%0100d" 0 >&2'));
    const result = await createRealRunner().run({
      stages: [{ index: 0, command: { argv: [tool], env: { PIDS: pidsFile } } }],
      timeoutMs: 25_000,
      maxStderrBytes: 50,
    });
    const pids = track(pidsFile);
    expect(pids).toHaveLength(3);
    expect(result.outputLimited).toBe(true);
    expect(result.stderrTruncated).toBe(true);
    await expectAllGone(pids);
  }, 30_000);

  it('SIGTERM-ignoring tree: SIGKILL follows after the grace period', async () => {
    const dir = makeDir();
    const pidsFile = path.join(dir, 'pids');
    const tool = script(dir, 'tool', treeBody("trap '' TERM"));
    const started = Date.now();
    const result = await createRealRunner().run({
      stages: [{ index: 0, command: { argv: [tool], env: { PIDS: pidsFile } } }],
      timeoutMs: 500,
      killGraceMs: 400,
    });
    const elapsed = Date.now() - started;
    const pids = track(pidsFile);

    expect(pids).toHaveLength(3);
    // The tree ignores SIGTERM, so it cannot end before the grace period expires.
    expect(elapsed).toBeGreaterThanOrEqual(850);
    expect(elapsed).toBeLessThan(6_000);
    expect(result.timedOut).toBe(true);
    expect(result.stageOutcomes[0]).toMatchObject({ killedBy: 'timeout', signal: 'SIGKILL' });
    await expectAllGone(pids);
  }, 30_000);

  it('multi-stage pipeline: every stage tree is killed, including a stage that never reads stdin', async () => {
    const dir = makeDir();
    const pids0 = path.join(dir, 'pids0');
    const pids1 = path.join(dir, 'pids1');
    const pids2 = path.join(dir, 'pids2');
    const tool = script(dir, 'tool', treeBody());
    const ac = new AbortController();
    const run = createRealRunner().run({
      stages: [
        { index: 0, command: { argv: [tool], env: { PIDS: pids0 } } },
        { index: 1, command: { argv: [tool], env: { PIDS: pids1 } } },
        { index: 2, command: { argv: [tool], env: { PIDS: pids2 } } },
      ],
      timeoutMs: 25_000,
      signal: ac.signal,
    });
    const all = [...(await waitForPids(pids0, 3)), ...(await waitForPids(pids1, 3)), ...(await waitForPids(pids2, 3))];
    const started = Date.now();
    ac.abort();
    const result = await run;

    expect(Date.now() - started).toBeLessThan(6_000);
    expect(result.cancelled).toBe(true);
    expect(result.stageOutcomes.map((s) => s.killedBy)).toEqual(['cancel', 'cancel', 'cancel']);
    await expectAllGone(all);
  }, 30_000);

  it('a leader that already exited but whose descendant still holds the pipes: the group is still killed', async () => {
    const dir = makeDir();
    const pidsFile = path.join(dir, 'pids');
    const tool = script(dir, 'tool', `sh -c 'echo $$ >> "$PIDS"; exec sleep 30' &\nexit 0`);
    const started = Date.now();
    const result = await createRealRunner().run({
      stages: [{ index: 0, command: { argv: [tool], env: { PIDS: pidsFile } } }],
      timeoutMs: 800,
    });
    const pids = track(pidsFile);

    expect(pids).toHaveLength(1);
    expect(Date.now() - started).toBeLessThan(6_000);
    expect(result.timedOut).toBe(true);
    await expectAllGone(pids);
  }, 30_000);

  it('a descendant that escaped the group (setsid): the run still settles within grace plus a small tolerance', async () => {
    const hasSetsid = spawnSync('setsid', ['--version'], { stdio: 'ignore' }).status === 0;
    if (!hasSetsid) return; // setsid not installed: nothing to check
    const dir = makeDir();
    const pidsFile = path.join(dir, 'pids');
    const tool = script(
      dir,
      'tool',
      `setsid sh -c 'echo $$ >> "$PIDS"; exec sleep 30' &\necho $$ >> "$PIDS"\nsleep 30`,
    );
    const started = Date.now();
    const result = await createRealRunner().run({
      stages: [{ index: 0, command: { argv: [tool], env: { PIDS: pidsFile } } }],
      timeoutMs: 500,
      killGraceMs: 300,
    });
    const elapsed = Date.now() - started;
    const pids = track(pidsFile);

    // 500 ms timeout + 300 ms grace + 500 ms safety net, plus tolerance; the escapee holds the pipes for 30 s.
    expect(elapsed).toBeLessThan(5_000);
    expect(result.timedOut).toBe(true);
    expect(result.stageOutcomes[0].killedBy).toBe('timeout');
    // The leader's group was killed; only the escapee (not in the group) is left, and afterEach cleans it up.
    expect(pids).toHaveLength(2);
    expect(pids.filter((pid) => isAlive(pid))).toHaveLength(1);
  }, 30_000);

  it('killTrackedGroupsSync (app exit) kills running stage groups without waiting for the grace period', async () => {
    const dir = makeDir();
    const pidsFile = path.join(dir, 'pids');
    const tool = script(dir, 'tool', treeBody("trap '' TERM"));
    const run = createRealRunner().run({
      stages: [{ index: 0, command: { argv: [tool], env: { PIDS: pidsFile } } }],
      timeoutMs: 25_000,
    });
    const pids = await waitForPids(pidsFile, 3);
    expect(trackedGroupCount()).toBeGreaterThanOrEqual(1);
    killTrackedGroupsSync();
    await expectAllGone(pids);
    const result = await run;
    expect(result.stageOutcomes[0].exitCode).not.toBe(0);
    expect(trackedGroupCount()).toBe(0);
  }, 30_000);

  it('a normal run leaves no tracked group and no timers behind', async () => {
    const before = process.getActiveResourcesInfo().filter((r) => r === 'Timeout').length;
    const result = await createRealRunner().run({
      stages: [{ index: 0, command: { argv: ['/bin/sh', '-c', 'echo hi'] } }],
      timeoutMs: 5_000,
      killGraceMs: 5_000,
    });
    expect(result.stdout.toString()).toBe('hi\n');
    expect(trackedGroupCount()).toBe(0);
    expect(process.getActiveResourcesInfo().filter((r) => r === 'Timeout').length).toBeLessThanOrEqual(before);
  });
});

// ---------------------------------------------------------------------------
// Mocked children: signalling rules, safety net, Windows
// ---------------------------------------------------------------------------

class MockChild extends EventEmitter {
  stdout = new PassThrough();
  stderr = new PassThrough();
  stdin = new PassThrough();
  killed: Array<string | undefined> = [];
  constructor(public pid: number | undefined) {
    super();
  }
  kill(signal?: NodeJS.Signals): boolean {
    this.killed.push(signal);
    return true;
  }
  closeNow(code: number | null, signal: NodeJS.Signals | null): void {
    this.stdout.end();
    this.stderr.end();
    this.emit('close', code, signal);
  }
}

interface KillCall {
  pid: number;
  signal: string;
}

function setup(pids: Array<number | undefined>, options: { platform?: NodeJS.Platform; onKill?: (call: KillCall, children: MockChild[]) => void } = {}) {
  const children: MockChild[] = [];
  const spawnOptions: Array<Record<string, unknown>> = [];
  const kills: KillCall[] = [];
  const taskkills: number[] = [];
  const runner = createRealRunner({
    platform: options.platform ?? 'linux',
    forceSettleMs: 60,
    spawn: (_command, _args, spawnOpts) => {
      const child = new MockChild(pids[children.length]);
      children.push(child);
      spawnOptions.push(spawnOpts);
      return child as unknown as ChildProcess;
    },
    kill: (pid, signal) => {
      const call = { pid, signal };
      kills.push(call);
      options.onKill?.(call, children);
    },
    taskkill: async (pid) => {
      taskkills.push(pid);
      return true;
    },
  });
  const stages = pids.map((_, index) => ({ index, command: { argv: [`tool${index}`] } }));
  return { runner, stages, children, spawnOptions, kills, taskkills };
}

describe('realRunner signalling rules (mocked children)', () => {
  it('POSIX: spawns each stage detached with shell: false and signals -pid: one SIGTERM, one SIGKILL, nothing repeated', async () => {
    const { runner, stages, children, spawnOptions, kills } = setup([4101]);
    const run = runner.run({ stages, timeoutMs: 20, killGraceMs: 80, maxStdoutBytes: 5 });
    await sleepMs(0);
    children[0].stdout.write('0123456789'); // exceeds the cap while the timeout is also about to fire
    await sleepMs(300); // well past timeout, grace and safety net: any repeated signal would show up here
    const result = await run;

    expect(spawnOptions[0]).toMatchObject({ shell: false, detached: true });
    expect(kills).toEqual([
      { pid: -4101, signal: 'SIGTERM' },
      { pid: -4101, signal: 'SIGKILL' },
    ]);
    expect(children[0].killed).toEqual([]);
    expect(result.outputLimited).toBe(true);
    expect(result.timedOut).toBe(true);
    // The first cause wins.
    expect(result.stageOutcomes[0].killedBy).toBe('output-limit');
  });

  it('never signals a stage that closed before the grace period ended, nor after the run settled', async () => {
    const ac = new AbortController();
    const { runner, stages, children, kills } = setup([5001, 5002], {
      onKill: (call, kids) => {
        if (call.signal === 'SIGTERM' && call.pid === -5001) kids[0].closeNow(null, 'SIGTERM');
      },
    });
    const run = runner.run({ stages, timeoutMs: 10_000, killGraceMs: 60, signal: ac.signal });
    await sleepMs(0);
    ac.abort();
    ac.abort();
    await sleepMs(150);
    await run;
    expect(kills).toEqual([
      { pid: -5001, signal: 'SIGTERM' },
      { pid: -5002, signal: 'SIGTERM' },
      { pid: -5002, signal: 'SIGKILL' },
    ]);
    const countAfterRun = kills.length;
    ac.abort();
    await sleepMs(100);
    expect(kills).toHaveLength(countAfterRun);
    expect(children[1].killed).toEqual([]);
  });

  it.each([
    ['undefined', undefined],
    ['0', 0],
    ['-0', -0],
    ['1 (would target every process as -1)', 1],
    ['-1', -1],
    ['NaN', Number.NaN],
    ['a fractional pid', 12.5],
  ])('never passes pid %s to process.kill; falls back to child.kill', async (_label, pid) => {
    const ac = new AbortController();
    const { runner, stages, children, kills } = setup([pid as number | undefined], {
      onKill: () => undefined,
    });
    const run = runner.run({ stages, timeoutMs: 10_000, killGraceMs: 40, signal: ac.signal });
    await sleepMs(0);
    ac.abort();
    await sleepMs(0);
    children[0].closeNow(null, 'SIGTERM');
    await run;
    expect(kills).toEqual([]);
    expect(children[0].killed).toEqual(['SIGTERM']);
  });

  it('treats ESRCH as "already gone" and any other kill error as a reason to signal the leader alone', async () => {
    const run1 = (code: string) => {
      const ac = new AbortController();
      const children: MockChild[] = [];
      const runner = createRealRunner({
        platform: 'linux',
        spawn: () => {
          const c = new MockChild(7001);
          children.push(c);
          return c as unknown as ChildProcess;
        },
        kill: () => {
          throw Object.assign(new Error(code), { code });
        },
      });
      const run = runner.run({ stages: [{ index: 0, command: { argv: ['t'] } }], timeoutMs: 10_000, killGraceMs: 1_000, signal: ac.signal });
      return { children, ac, run };
    };
    const gone = run1('ESRCH');
    await sleepMs(0);
    gone.ac.abort();
    await sleepMs(0);
    expect(gone.children[0].killed).toEqual([]);
    gone.children[0].closeNow(null, 'SIGTERM');
    await gone.run;

    const denied = run1('EPERM');
    await sleepMs(0);
    denied.ac.abort();
    await sleepMs(0);
    expect(denied.children[0].killed).toEqual(['SIGTERM']);
    denied.children[0].closeNow(null, 'SIGTERM');
    await denied.run;
  });

  it('tracks the group leader while the stage runs and forgets it when the stage closes', async () => {
    const { runner, stages, children } = setup([8001]);
    const before = trackedGroupCount();
    const run = runner.run({ stages, timeoutMs: 10_000 });
    await sleepMs(0);
    expect(trackedGroupCount()).toBe(before + 1);
    children[0].closeNow(0, null);
    await run;
    expect(trackedGroupCount()).toBe(before);
  });

  it('safety net: a stage that never closes is given up on shortly after the forced kill, with the outcome kept', async () => {
    const timersBefore = process.getActiveResourcesInfo().filter((r) => r === 'Timeout').length;
    const { runner, stages, children, kills } = setup([9001]);
    const started = Date.now();
    const result = await runner.run({ stages, timeoutMs: 30, killGraceMs: 60 });
    const elapsed = Date.now() - started;

    expect(elapsed).toBeLessThan(1_000);
    expect(kills.map((k) => k.signal)).toEqual(['SIGTERM', 'SIGKILL']);
    expect(result.timedOut).toBe(true);
    expect(result.stageOutcomes[0]).toMatchObject({ killedBy: 'timeout', exitCode: null, signal: 'SIGKILL' });
    expect(children[0].stdout.destroyed).toBe(true);
    expect(children[0].stderr.destroyed).toBe(true);
    expect(children[0].stdin.destroyed).toBe(true);
    expect(trackedGroupCount()).toBe(0);
    // A late close event and late stream errors are ignored.
    children[0].emit('close', 0, null);
    children[0].stdout.emit('error', new Error('late'));
    expect(result.stageOutcomes[0].exitCode).toBeNull();
    expect(process.getActiveResourcesInfo().filter((r) => r === 'Timeout').length).toBeLessThanOrEqual(timersBefore);
  });
});

describe('realRunner on Windows (mocked platform and taskkill)', () => {
  it('does not detach and kills the tree with taskkill instead of signalling a group', async () => {
    const ac = new AbortController();
    const { runner, stages, children, spawnOptions, kills, taskkills } = setup([6101, 6102], { platform: 'win32' });
    const run = runner.run({ stages, timeoutMs: 10_000, killGraceMs: 60, signal: ac.signal });
    await sleepMs(0);
    expect(spawnOptions[0]).toMatchObject({ shell: false, windowsHide: true, detached: false });
    expect(trackedGroupCount()).toBe(0);
    ac.abort();
    await sleepMs(0);
    expect(taskkills).toEqual([6101, 6102]);
    children[0].closeNow(1, null);
    children[1].closeNow(1, null);
    const result = await run;
    expect(kills).toEqual([]);
    expect(result.cancelled).toBe(true);
    expect(result.stageOutcomes.map((s) => s.killedBy)).toEqual(['cancel', 'cancel']);
  });

  it('falls back to child.kill when taskkill fails or rejects, and only for stages still open', async () => {
    for (const mode of ['false', 'reject'] as const) {
      const children: MockChild[] = [];
      const runner = createRealRunner({
        platform: 'win32',
        spawn: () => {
          const c = new MockChild(6200 + children.length);
          children.push(c);
          return c as unknown as ChildProcess;
        },
        taskkill: async () => {
          if (mode === 'reject') throw new Error('boom');
          return false;
        },
      });
      const ac = new AbortController();
      const run = runner.run({
        stages: [{ index: 0, command: { argv: ['a'] } }, { index: 1, command: { argv: ['b'] } }],
        timeoutMs: 10_000,
        killGraceMs: 1_000,
        signal: ac.signal,
      });
      await sleepMs(0);
      children[1].closeNow(0, null); // already closed: must not be touched
      ac.abort();
      await sleepMs(20);
      expect(children[0].killed).toEqual(['SIGTERM']);
      expect(children[1].killed).toEqual([]);
      children[0].closeNow(1, null);
      await run;
    }
  });

  it('uses child.kill when the pid is missing', async () => {
    const ac = new AbortController();
    const { runner, stages, children, taskkills } = setup([undefined], { platform: 'win32' });
    const run = runner.run({ stages, timeoutMs: 10_000, killGraceMs: 1_000, signal: ac.signal });
    await sleepMs(0);
    ac.abort();
    await sleepMs(0);
    expect(taskkills).toEqual([]);
    expect(children[0].killed).toEqual(['SIGTERM']);
    children[0].closeNow(null, 'SIGTERM');
    await run;
  });

  it('createTaskkill spawns SystemRoot\\System32\\taskkill.exe with an argument array, no shell, hidden window', async () => {
    const calls: Array<{ command: string; args: string[]; options: Record<string, unknown> }> = [];
    const taskkill = createTaskkill(
      (command, args, options) => {
        calls.push({ command, args, options });
        const child = new EventEmitter();
        queueMicrotask(() => child.emit('close', 0));
        return child as never;
      },
      { SystemRoot: 'C:\\Windows' },
    );
    await expect(taskkill(4321)).resolves.toBe(true);
    expect(calls).toEqual([
      {
        command: 'C:\\Windows\\System32\\taskkill.exe',
        args: ['/pid', '4321', '/T', '/F'],
        options: { shell: false, windowsHide: true, stdio: 'ignore' },
      },
    ]);
  });

  it('createTaskkill reports failure for a non-zero exit, a spawn error, a throwing spawn and an unusable pid', async () => {
    const make = (behaviour: 'exit1' | 'error' | 'throw') =>
      createTaskkill(
        () => {
          if (behaviour === 'throw') throw new Error('spawn failed');
          const child = new EventEmitter();
          queueMicrotask(() => (behaviour === 'error' ? child.emit('error', new Error('ENOENT')) : child.emit('close', 128)));
          return child as never;
        },
        {},
      );
    await expect(make('exit1')(10)).resolves.toBe(false);
    await expect(make('error')(10)).resolves.toBe(false);
    await expect(make('throw')(10)).resolves.toBe(false);
    let spawned = 0;
    const guarded = createTaskkill(() => {
      spawned += 1;
      return new EventEmitter() as never;
    }, {});
    for (const pid of [0, -1, 1, Number.NaN, undefined as unknown as number]) await expect(guarded(pid)).resolves.toBe(false);
    expect(spawned).toBe(0);
  });
});

describe('exit cleanup hooks', () => {
  class FakeProcess extends EventEmitter {
    pid = 777;
    raised: string[] = [];
    kill(_pid: number, signal: string): boolean {
      this.raised.push(signal);
      return true;
    }
  }

  it('on exit and on SIGINT/SIGTERM/SIGHUP kills the tracked groups, then re-raises the signal once with the hooks removed', async () => {
    const { runner, stages, children } = setup([3301]);
    const run = runner.run({ stages, timeoutMs: 10_000 });
    await sleepMs(0);

    const killed: KillCall[] = [];
    const fake = new FakeProcess();
    const remove = installExitCleanup(fake as unknown as ExitHookProcess, (pid, signal) => killed.push({ pid, signal }));
    expect(fake.listenerCount('SIGINT')).toBe(1);
    expect(fake.listenerCount('exit')).toBe(1);

    fake.emit('SIGINT');
    expect(killed).toEqual([{ pid: -3301, signal: 'SIGKILL' }]);
    expect(fake.raised).toEqual(['SIGINT']);
    for (const name of ['SIGINT', 'SIGTERM', 'SIGHUP', 'exit']) expect(fake.listenerCount(name)).toBe(name === 'exit' ? 1 : 0);
    remove();
    expect(fake.listenerCount('exit')).toBe(0);

    children[0].closeNow(null, 'SIGKILL');
    await run;
  });
});
