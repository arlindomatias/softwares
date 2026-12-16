// src/core/runner/fakeRunner.ts
// Deterministic fake process runner used by unit tests and by the UI when no
// Entrez Direct binary is installed. Never spawns real processes.

import type { ProcessRunOptions, ProcessRunResult, ProcessRunner, ProcessStageOutcome } from './types';

export interface FakeRunnerScenario {
  stdout?: string | Buffer;
  stderr?: string | Buffer;
  exitCode?: number;
  signal?: string | null;
  delayMs?: number;
  timedOut?: boolean;
  cancelled?: boolean;
  outputLimited?: boolean;
  stdoutTruncated?: boolean;
  stderrTruncated?: boolean;
  spawnErrorCode?: string;
}

const toBuffer = (value: string | Buffer | undefined): Buffer => {
  if (value === undefined) return Buffer.alloc(0);
  return Buffer.isBuffer(value) ? value : Buffer.from(value);
};

export class FakeProcessRunner implements ProcessRunner {
  constructor(private readonly scenario: FakeRunnerScenario) {}

  async run(options: ProcessRunOptions): Promise<ProcessRunResult> {
    if (this.scenario.delayMs && this.scenario.delayMs > 0) {
      // Allow abort to interrupt the delay.
      await new Promise<void>((resolve) => {
        const t = setTimeout(() => { cleanup(); resolve(); }, this.scenario.delayMs);
        const onAbort = () => { clearTimeout(t); cleanup(); resolve(); };
        const cleanup = () => { options.signal?.removeEventListener('abort', onAbort); };
        if (options.signal?.aborted) { clearTimeout(t); cleanup(); resolve(); return; }
        options.signal?.addEventListener('abort', onAbort, { once: true });
      });
    }
    const aborted = options.signal?.aborted === true;
    const timedOut = this.scenario.timedOut === true;
    const cancelled = this.scenario.cancelled === true || (aborted && !timedOut);
    const outputLimited = this.scenario.outputLimited === true;
    const killedBy: ProcessStageOutcome['killedBy'] = cancelled ? 'cancel' : timedOut ? 'timeout' : outputLimited ? 'output-limit' : 'none';
    const stageOutcomes: ProcessStageOutcome[] = options.stages.map((stage) => ({
      index: stage.index,
      exitCode: cancelled || timedOut || outputLimited ? null : (this.scenario.exitCode ?? 0),
      signal: this.scenario.signal ?? null,
      killedBy,
      ...(this.scenario.spawnErrorCode ? { spawnErrorCode: this.scenario.spawnErrorCode } : {}),
    }));
    const stdout = toBuffer(this.scenario.stdout);
    const stderr = toBuffer(this.scenario.stderr);
    return {
      stdout,
      stderr,
      stdoutTruncated: this.scenario.stdoutTruncated ?? outputLimited,
      stderrTruncated: this.scenario.stderrTruncated ?? false,
      stageOutcomes,
      timedOut,
      cancelled,
      outputLimited,
    };
  }
}

// Small helper used by tests: build a scenario from plain strings.
export function fakeScenario(
  stdout: string | Buffer = Buffer.alloc(0),
  stderr: string | Buffer = Buffer.alloc(0),
): FakeRunnerScenario {
  return { stdout, stderr };
}
