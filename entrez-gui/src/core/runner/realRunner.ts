// src/core/runner/realRunner.ts
// Cross-platform process runner: spawns each stage with an argument array
// and shell: false, connects stage stdout to the next stage stdin via Node
// stream piping, enforces timeouts/cancellation and output caps.

import { spawn as nodeSpawn } from 'node:child_process';
import type { ChildProcess } from 'node:child_process';
import { closeFd, createOsPipe } from './osPipe';
import type { ProcessCommandInput, ProcessRunOptions, ProcessRunResult, ProcessRunner, ProcessStageOutcome } from './types';

export interface SpawnLike {
  (command: string, args: string[], options: Record<string, unknown>): ChildProcess;
}

export interface RealRunnerDeps {
  spawn?: SpawnLike;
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

      const handles: Array<{
        index: number;
        child: ChildProcess;
        stdoutCap: CapCollect;
        stderrCap: CapCollect;
        done: Promise<void>;
        finished: boolean;
      }> = [];

      let timedOut = false;
      let cancelled = false;
      let outputLimited = false;
      let settled = false;

      const killAll = (signal: NodeJS.Signals): void => {
        for (const h of handles) {
          try {
            h.child.kill(signal);
          } catch {
            /* already gone */
          }
        }
      };

      const markUnfinished = (reason: 'timeout' | 'cancel' | 'output-limit'): void => {
        for (const outcome of stageOutcomes) {
          if (outcome.exitCode === 0 && outcome.killedBy === 'none') continue;
          if (outcome.killedBy === 'none' || outcome.killedBy === 'pipeline-error') {
            outcome.killedBy = reason;
          }
        }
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
            env: { ...(process.env as Record<string, string>), ...(stage.command.env ?? {}) },
            cwd: stage.command.cwd,
          });
        } catch (err) {
          closeFd(nextStdinFd);
          throw err;
        } finally {
          // The children own their copies; keeping ours open would hide EOF.
          closeFd(stdinFd);
          closeFd(osPipe?.writeFd);
        }
        const stdoutCap = new CapCollect(maxStdout);
        const stderrCap = new CapCollect(maxStderr);

        const handle = { index: stage.index, child, stdoutCap, stderrCap, done: Promise.resolve(), finished: false };

        const triggerLimitKill = (): void => {
          if (settled || outputLimited) return;
          outputLimited = true;
          markUnfinished('output-limit');
          killAll('SIGTERM');
          setTimeout(() => {
            if (!settled) killAll('SIGKILL');
          }, options.killGraceMs ?? 2_000);
        };

        // A child may exit before reading all of its input (or fail to spawn).
        // The resulting EPIPE/ECONNRESET on stdin is expected: the stage outcome
        // is reported by the 'close'/'error' events, so it must not surface as
        // an uncaught exception in the main process.
        child.stdin?.on('error', () => undefined);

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

        handle.done = new Promise<void>((resolve) => {
          child.on('error', (err) => {
            const outcome = stageOutcomes[stage.index];
            outcome.exitCode = null;
            outcome.signal = null;
            outcome.killedBy = 'pipeline-error';
            const code = (err as NodeJS.ErrnoException).code;
            if (typeof code === 'string') outcome.spawnErrorCode = code;
            // Prefix with stage index for aggregation.
            stderrCap.push(Buffer.from(`[stage ${stage.index}] ${String(code ?? err.message)}`));
            handle.finished = true;
            resolve();
          });
          child.on('close', (code, signal) => {
            const outcome = stageOutcomes[stage.index];
            outcome.exitCode = code;
            outcome.signal = signal;
            if (signal) {
              // Keep timeout/cancel/output-limit if already marked by controller.
              if (outcome.killedBy === 'none') outcome.killedBy = 'pipeline-error';
            } else if (code !== 0 && outcome.killedBy === 'none') {
              outcome.killedBy = 'pipeline-error';
            }
            handle.finished = true;
            resolve();
          });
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
          markUnfinished('cancel');
          killAll('SIGTERM');
          setTimeout(() => {
            if (!settled) killAll('SIGKILL');
          }, options.killGraceMs ?? 2_000);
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
        markUnfinished('timeout');
        killAll('SIGTERM');
        setTimeout(() => {
          if (!settled) killAll('SIGKILL');
        }, options.killGraceMs ?? 2_000);
      }, timeoutMs);

      // Enforce output limit by killing (backup poll; primary trigger is in data handlers).
      const limitWatch = setInterval(() => {
        if (settled) return;
        if (outputLimited) {
          markUnfinished('output-limit');
          killAll('SIGTERM');
          setTimeout(() => {
            if (!settled) killAll('SIGKILL');
          }, options.killGraceMs ?? 2_000);
        }
      }, 25);

      await Promise.all(handles.map((h) => h.done));
      settled = true;
      clearTimeout(timeout);
      clearInterval(limitWatch);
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
