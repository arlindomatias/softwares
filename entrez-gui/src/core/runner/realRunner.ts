// src/core/runner/realRunner.ts
// Cross-platform process runner: spawns each stage with an argument array
// and shell: false, connects stage stdout to the next stage stdin via Node
// stream piping, enforces timeouts/cancellation and output caps.

import { spawn as nodeSpawn } from 'node:child_process';
import type { ChildProcess } from 'node:child_process';
import { closeFd, createOsPipe } from './osPipe';
import { createTaskkill, isSignalablePid, trackGroup, untrackGroup } from './processGroups';
import type { KillFn, TaskkillFn } from './processGroups';
import type { ProcessCommandInput, ProcessRunOptions, ProcessRunResult, ProcessRunner, ProcessStageOutcome } from './types';

export interface SpawnLike {
  (command: string, args: string[], options: Record<string, unknown>): ChildProcess;
}

export interface RealRunnerDeps {
  spawn?: SpawnLike;
  /** Platform used for the termination strategy; defaults to process.platform at run time. */
  platform?: NodeJS.Platform;
  /** Replacement for process.kill, used to signal process groups on POSIX. */
  kill?: KillFn;
  /** Replacement for the Windows `taskkill /pid <pid> /T /F` tree kill. */
  taskkill?: TaskkillFn;
  /** Time to wait after the forced kill before giving up on a stage that has not closed. Default 500 ms. */
  forceSettleMs?: number;
}

class CapCollect {
  public bytes = 0;
  public truncated = false;
  private readonly chunks: Buffer[] = [];

  constructor(public readonly limit: number) {}

  push(chunk: Buffer | string): void {
    if (this.truncated) return;
    const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    const remaining = this.limit - this.bytes;
    if (remaining <= 0) {
      this.truncated = true;
      return;
    }
    if (buf.length > remaining) {
      this.chunks.push(buf.subarray(0, remaining));
      this.bytes += remaining;
      this.truncated = true;
      return;
    }
    this.chunks.push(buf);
    this.bytes += buf.length;
  }

  get buffer(): Buffer {
    return Buffer.concat(this.chunks);
  }
}

// xtract only reads stdin from a real pipe or a file, never from a socket.
const needsOsPipe = (command: ProcessCommandInput | undefined): boolean =>
  process.platform !== 'win32' && /(^|\/)xtract(\.pl|\.sh)?$/.test(command?.argv[0] ?? '');

const isWindowsWrapper = (command: string): boolean => /\.(cmd|bat)$/i.test(command);

const quoteCmdArg = (arg: string): string => {
  // Narrow quoting for cmd.exe /c. Arguments are already validated upstream.
  if (arg.length === 0) return '""';
  if (!/[\s"&()<>^|]/.test(arg)) return arg;
  return `"${arg.replace(/"/g, '""')}"`;
};

const resolveSpawnCommand = (
  command: ProcessCommandInput,
): { file: string; args: string[] } => {
  const [file, ...rest] = command.argv;
  if (!file) return { file: '', args: [] };
  if (process.platform === 'win32' && isWindowsWrapper(file)) {
    const comspec = process.env.ComSpec || 'cmd.exe';
    const cmdLine = [file, ...rest].map(quoteCmdArg).join(' ');
    return { file: comspec, args: ['/d', '/s', '/c', cmdLine] };
  }
  return { file, args: rest };
};

export function createRealRunner(deps: RealRunnerDeps = {}): ProcessRunner {
  const spawnFn: SpawnLike = deps.spawn ?? ((command, args, options) => nodeSpawn(command, args, options as never));
  const killFn: KillFn = deps.kill ?? ((pid, signal) => process.kill(pid, signal));
  const taskkillFn: TaskkillFn = deps.taskkill ?? createTaskkill();
  const forceSettleMs = deps.forceSettleMs ?? 500;

  return {
    async run(options: ProcessRunOptions): Promise<ProcessRunResult> {
      const maxStdout = options.maxStdoutBytes ?? 8 * 1024 * 1024;
      const maxStderr = options.maxStderrBytes ?? 1024 * 1024;
      const stages = options.stages;

      const stageOutcomes: ProcessStageOutcome[] = stages.map((_, index) => ({
        index,
        exitCode: null,
        signal: null,
        killedBy: 'none',
      }));

      const isWindows = (deps.platform ?? process.platform) === 'win32';

      interface Handle {
        index: number;
        child: ChildProcess;
        /** Process-group leader pid on POSIX; undefined when the spawn failed or the pid is unusable. */
        pid: number | undefined;
        stdoutCap: CapCollect;
        stderrCap: CapCollect;
        done: Promise<void>;
        /** True once the stage has fully closed (or been given up on); its group is never signalled again. */
        finished: boolean;
        finish: () => void;
      }

      const handles: Handle[] = [];

      let timedOut = false;
      let cancelled = false;
      let outputLimited = false;
      let settled = false;

      // Signals one stage. POSIX: the whole process group (the stage is its leader),
      // so shell-script descendants die too, even when the leader already exited but
      // they still hold its pipes. Windows: taskkill /T /F. Without a usable pid (spawn
      // failure, test doubles) it falls back to child.kill().
      const signalStage = (h: Handle, signal: NodeJS.Signals): void => {
        if (h.finished) return;
        const fallback = (): void => {
          try {
            h.child.kill(signal);
          } catch {
            /* already gone */
          }
        };
        if (!isSignalablePid(h.pid)) {
          fallback();
          return;
        }
        if (isWindows) {
          void taskkillFn(h.pid).then(
            (ok) => {
              if (!ok && !h.finished) fallback();
            },
            () => {
              if (!h.finished) fallback();
            },
          );
          return;
        }
        try {
          killFn(-h.pid, signal);
        } catch (err) {
          // ESRCH: the group is already gone. Anything else (EPERM): try the leader alone.
          if ((err as NodeJS.ErrnoException).code !== 'ESRCH') fallback();
        }
      };

      const signalAll = (signal: NodeJS.Signals): void => {
        for (const h of handles) signalStage(h, signal);
      };

      const markUnfinished = (reason: 'timeout' | 'cancel' | 'output-limit'): void => {
        for (const outcome of stageOutcomes) {
          if (outcome.exitCode === 0 && outcome.killedBy === 'none') continue;
          if (outcome.killedBy === 'none' || outcome.killedBy === 'pipeline-error') {
            outcome.killedBy = reason;
          }
        }
      };

      let killTimer: NodeJS.Timeout | undefined;
      let forceTimer: NodeJS.Timeout | undefined;
      let terminating = false;

      // Gives up on stages that still have not closed after the forced kill (a
      // descendant left the group, for example through setsid, and keeps the pipes
      // open): destroy our ends of their stdio so the run settles with the outcome
      // that was already marked.
      const forceSettle = (): void => {
        for (const h of handles) {
          if (h.finished) continue;
          const outcome = stageOutcomes[h.index];
          if (outcome.signal === null) outcome.signal = 'SIGKILL';
          for (const stream of [h.child.stdin, h.child.stdout, h.child.stderr]) {
            try {
              stream?.destroy();
            } catch {
              /* ignore */
            }
          }
          h.finish();
        }
      };

      // The single termination path for timeout, cancel and output limit: idempotent,
      // SIGTERM now, SIGKILL after the grace period, give up shortly afterwards.
      const terminate = (reason: 'timeout' | 'cancel' | 'output-limit'): void => {
        if (settled) return;
        markUnfinished(reason);
        if (terminating) return;
        terminating = true;
        signalAll('SIGTERM');
        killTimer = setTimeout(() => {
          killTimer = undefined;
          if (settled) return;
          signalAll('SIGKILL');
          forceTimer = setTimeout(() => {
            forceTimer = undefined;
            if (!settled) forceSettle();
          }, forceSettleMs);
        }, options.killGraceMs ?? 2_000);
      };

      // Only the final stage's stdout is the pipeline result. Intermediate stdout
      // is streamed to the next stage with backpressure and never buffered here,
      // so the stdout cap does not apply to it.
      const finalStage = stages.filter((s) => s.command.argv.length > 0).at(-1);

      let nextStdinFd: number | undefined;

      for (const [position, stage] of stages.entries()) {
        if (stage.command.argv.length === 0) {
          stageOutcomes[stage.index].killedBy = 'pipeline-error';
          continue;
        }
        const { file, args } = resolveSpawnCommand(stage.command);
        const stdinFd = nextStdinFd;
        const osPipe = needsOsPipe(stages[position + 1]?.command) ? createOsPipe() : null;
        nextStdinFd = osPipe?.readFd;
        let child: ChildProcess;
        try {
          child = spawnFn(file, args, {
            shell: false,
            stdio: [stdinFd ?? 'pipe', osPipe?.writeFd ?? 'pipe', 'pipe'],
            windowsHide: true,
            // POSIX: each stage leads its own process group so that the whole tree can
            // be signalled. Never unref'd; Windows uses taskkill /T instead.
            detached: !isWindows,
            env: { ...(process.env as Record<string, string>), ...(stage.command.env ?? {}) },
            cwd: stage.command.cwd,
          });
        } catch (err) {
          closeFd(nextStdinFd);
          // Do not leave the stages that did start running unattended.
          for (const started of handles) {
            signalStage(started, 'SIGKILL');
            started.finish();
          }
          throw err;
        } finally {
          // The children own their copies; keeping ours open would hide EOF.
          closeFd(stdinFd);
          closeFd(osPipe?.writeFd);
        }
        const stdoutCap = new CapCollect(maxStdout);
        const stderrCap = new CapCollect(maxStderr);

        const pid = isSignalablePid(child.pid) ? child.pid : undefined;
        if (!isWindows && pid !== undefined) trackGroup(pid);
        let resolveDone: () => void = () => undefined;
        const handle: Handle = {
          index: stage.index,
          child,
          pid,
          stdoutCap,
          stderrCap,
          done: new Promise<void>((resolve) => {
            resolveDone = resolve;
          }),
          finished: false,
          finish: () => {
            if (handle.finished) return;
            handle.finished = true;
            untrackGroup(pid);
            resolveDone();
          },
        };

        const triggerLimitKill = (): void => {
          if (settled || outputLimited) return;
          outputLimited = true;
          terminate('output-limit');
        };

        // A child may exit before reading all of its input (or fail to spawn).
        // The resulting EPIPE/ECONNRESET on stdin is expected: the stage outcome
        // is reported by the 'close'/'error' events, so it must not surface as
        // an uncaught exception in the main process.
        child.stdin?.on('error', () => undefined);
        // Late errors on our ends of the pipes (for example after a forced destroy) are not failures.
        child.stdout?.on('error', () => undefined);
        child.stderr?.on('error', () => undefined);

        if (stage === finalStage) {
          child.stdout?.on('data', (chunk: Buffer | string) => {
            const before = stdoutCap.truncated;
            stdoutCap.push(chunk);
            if (!before && stdoutCap.truncated) triggerLimitKill();
          });
        }
        child.stderr?.on('data', (chunk: Buffer | string) => {
          const before = stderrCap.truncated;
          stderrCap.push(chunk);
          if (!before && stderrCap.truncated) triggerLimitKill();
        });

        child.on('error', (err) => {
          if (handle.finished) return;
          const outcome = stageOutcomes[stage.index];
          outcome.exitCode = null;
          outcome.signal = null;
          outcome.killedBy = 'pipeline-error';
          const code = (err as NodeJS.ErrnoException).code;
          if (typeof code === 'string') outcome.spawnErrorCode = code;
          // Prefix with stage index for aggregation.
          stderrCap.push(Buffer.from(`[stage ${stage.index}] ${String(code ?? err.message)}`));
          handle.finish();
        });
        child.on('close', (code, signal) => {
          if (handle.finished) return;
          const outcome = stageOutcomes[stage.index];
          outcome.exitCode = code;
          outcome.signal = signal;
          if (signal) {
            // Keep timeout/cancel/output-limit if already marked by controller.
            if (outcome.killedBy === 'none') outcome.killedBy = 'pipeline-error';
          } else if (code !== 0 && outcome.killedBy === 'none') {
            outcome.killedBy = 'pipeline-error';
          }
          handle.finish();
        });

        handles.push(handle);
      }

      // Connect stage[i].stdout to stage[i+1].stdin.
      for (let i = 0; i < handles.length - 1; i += 1) {
        const src = handles[i].child.stdout;
        const dst = handles[i + 1].child.stdin;
        if (src && dst) {
          // When the downstream stage closes early, Node unpipes and pauses the
          // source. Resume it so the upstream stage can drain and exit instead
          // of blocking until the timeout.
          dst.on('unpipe', () => src.resume());
          src.pipe(dst);
          src.on('error', () => {
            try {
              dst.destroy();
            } catch {
              /* ignore */
            }
          });
        }
      }

      // Feed request input to the first stage stdin only.
      const first = handles[0];
      if (first?.child.stdin) {
        if (typeof options.input === 'string') {
          first.child.stdin.end(options.input);
        } else if (options.input) {
          first.child.stdin.end(options.input);
        } else {
          first.child.stdin.end();
        }
      }

      let abortHandler: (() => void) | undefined;
      if (options.signal) {
        abortHandler = () => {
          if (settled) return;
          cancelled = true;
          terminate('cancel');
        };
        if (options.signal.aborted) {
          abortHandler();
        } else {
          options.signal.addEventListener('abort', abortHandler, { once: true });
        }
      }

      const timeoutMs = options.timeoutMs ?? 30_000;
      const timeout = setTimeout(() => {
        if (settled) return;
        timedOut = true;
        terminate('timeout');
      }, timeoutMs);

      await Promise.all(handles.map((h) => h.done));
      settled = true;
      clearTimeout(timeout);
      if (killTimer) clearTimeout(killTimer);
      if (forceTimer) clearTimeout(forceTimer);
      if (abortHandler && options.signal) {
        options.signal.removeEventListener('abort', abortHandler);
      }

      if (timedOut) markUnfinished('timeout');
      if (cancelled) markUnfinished('cancel');
      if (outputLimited) markUnfinished('output-limit');

      const last = handles[handles.length - 1];
      const stderrParts: Buffer[] = [];
      for (const h of handles) {
        const b = h.stderrCap.buffer;
        if (b.length === 0) continue;
        // Prefix each stage's stderr block with a stage index marker when multiple stages.
        if (handles.length > 1) {
          const prefix = Buffer.from(`[stage ${h.index} stderr]\n`);
          stderrParts.push(prefix, b);
          if (b[b.length - 1] !== 0x0a) stderrParts.push(Buffer.from('\n'));
        } else {
          stderrParts.push(b);
        }
      }

      return {
        stdout: last ? last.stdoutCap.buffer : Buffer.alloc(0),
        stderr: Buffer.concat(stderrParts.length > 0 ? stderrParts : [Buffer.alloc(0)]),
        stdoutTruncated: last ? last.stdoutCap.truncated : false,
        stderrTruncated: handles.some((h) => h.stderrCap.truncated),
        stageOutcomes,
        timedOut,
        cancelled,
        outputLimited,
      };
    },
  };
}
