// src/core/runner/processGroups.ts
// Process-tree termination helpers for the real runner.
//
// Entrez Direct tools are shell scripts that start other processes (curl,
// ecollect, xtract, sleep). Signalling only the direct child leaves those
// descendants alive, still holding the stage pipes. On POSIX each stage is
// therefore spawned as the leader of its own process group and the whole group
// is signalled. On Windows the tree is killed with taskkill /T /F.

import { spawn as nodeSpawn } from 'node:child_process';
import * as path from 'node:path';

/** True for a pid that is safe to turn into a process-group target (-pid). */
export const isSignalablePid = (pid: unknown): pid is number =>
  typeof pid === 'number' && Number.isInteger(pid) && pid > 1;

/** Sends a signal to a pid (or to a process group when pid is negative). Same shape as process.kill. */
export type KillFn = (pid: number, signal: NodeJS.Signals) => void;

/** Kills a process tree on Windows. Resolves true when taskkill reported success. */
export type TaskkillFn = (pid: number) => Promise<boolean>;

interface TaskkillChild {
  once(event: 'error', listener: (err: Error) => void): unknown;
  once(event: 'close', listener: (code: number | null) => void): unknown;
}

export type TaskkillSpawn = (command: string, args: string[], options: Record<string, unknown>) => TaskkillChild;

/**
 * Builds the Windows tree-kill function: `taskkill /pid <pid> /T /F`, spawned
 * from an absolute path under SystemRoot with an argument array, no shell and
 * no console window. It never rejects; failures resolve to false so the caller
 * can fall back to child.kill().
 */
export function createTaskkill(
  spawnFn: TaskkillSpawn = (command, args, options) => nodeSpawn(command, args, options as never),
  env: NodeJS.ProcessEnv = process.env,
): TaskkillFn {
  return (pid) =>
    new Promise<boolean>((resolve) => {
      if (!isSignalablePid(pid)) {
        resolve(false);
        return;
      }
      const systemRoot = env.SystemRoot || env.SYSTEMROOT || env.windir || 'C:\\Windows';
      const exe = path.win32.join(systemRoot, 'System32', 'taskkill.exe');
      try {
        const child = spawnFn(exe, ['/pid', String(pid), '/T', '/F'], {
          shell: false,
          windowsHide: true,
          stdio: 'ignore',
        });
        child.once('error', () => resolve(false));
        child.once('close', (code) => resolve(code === 0));
      } catch {
        resolve(false);
      }
    });
}

// Leaders of live POSIX stage groups (spawned and not yet fully closed).
const liveGroups = new Set<number>();

export const trackGroup = (pid: number): void => {
  if (isSignalablePid(pid)) liveGroups.add(pid);
};

export const untrackGroup = (pid: number | undefined): void => {
  if (pid !== undefined) liveGroups.delete(pid);
};

export const trackedGroupCount = (): number => liveGroups.size;

/**
 * Synchronously SIGKILLs every tracked stage group. Used when the app exits:
 * detached groups no longer receive terminal signals and the exit may come
 * before the SIGTERM-to-SIGKILL grace period of a run ends.
 */
export function killTrackedGroupsSync(kill: KillFn = (pid, signal) => process.kill(pid, signal)): void {
  const pids = [...liveGroups];
  liveGroups.clear();
  for (const pid of pids) {
    if (!isSignalablePid(pid)) continue;
    try {
      kill(-pid, 'SIGKILL');
    } catch {
      /* ESRCH (already gone) or EPERM: nothing more to do at exit */
    }
  }
}

export interface ExitHookProcess {
  on(event: string, listener: (...args: never[]) => void): unknown;
  removeListener(event: string, listener: (...args: never[]) => void): unknown;
  kill(pid: number, signal: NodeJS.Signals): unknown;
  pid: number;
}

/**
 * Registers process-level cleanup: kill the tracked groups on 'exit', and on
 * SIGINT/SIGTERM/SIGHUP (for example Ctrl-C in the terminal that started the
 * app) kill them, drop our handler and re-raise the signal so the default
 * behaviour of the process is unchanged. Returns a function that removes the hooks.
 */
export function installExitCleanup(
  proc: ExitHookProcess = process as unknown as ExitHookProcess,
  kill: KillFn = (pid, signal) => process.kill(pid, signal),
): () => void {
  const onExit = (): void => killTrackedGroupsSync(kill);
  proc.on('exit', onExit);
  const signals: NodeJS.Signals[] = ['SIGINT', 'SIGTERM', 'SIGHUP'];
  const handlers = new Map<NodeJS.Signals, () => void>();
  for (const signal of signals) {
    const handler = (): void => {
      killTrackedGroupsSync(kill);
      for (const [name, h] of handlers) proc.removeListener(name, h);
      try {
        proc.kill(proc.pid, signal);
      } catch {
        /* nothing else to do */
      }
    };
    handlers.set(signal, handler);
    proc.on(signal, handler);
  }
  return () => {
    proc.removeListener('exit', onExit);
    for (const [name, h] of handlers) proc.removeListener(name, h);
  };
}
