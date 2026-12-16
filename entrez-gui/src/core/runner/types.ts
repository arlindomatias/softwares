// src/core/runner/types.ts
// Process runner port and result types. Core receives this port; it never
// imports child_process directly.

export interface ProcessCommandInput {
  argv: string[];
  stdin?: 'pipe' | 'ignore';
  cwd?: string;
  env?: Record<string, string>;
  windowsHide?: boolean;
}

export interface ProcessStageInput {
  index: number;
  command: ProcessCommandInput;
}

export interface ProcessRunOptions {
  stages: ProcessStageInput[];
  input?: Buffer | string;
  timeoutMs?: number;
  killGraceMs?: number;
  maxStdoutBytes?: number;
  maxStderrBytes?: number;
  signal?: AbortSignal;
}

export interface ProcessStageOutcome {
  index: number;
  exitCode: number | null;
  signal: string | null;
  killedBy: 'none' | 'timeout' | 'cancel' | 'output-limit' | 'pipeline-error';
  /** Internal: spawn error code (e.g. ENOENT/EACCES/ENOEXEC) when a stage fails to start. */
  spawnErrorCode?: string;
}

export interface ProcessRunResult {
  stdout: Buffer;
  stderr: Buffer;
  /** True when stdout was truncated at the configured cap. */
  stdoutTruncated: boolean;
  /** True when stderr was truncated at the configured cap. */
  stderrTruncated: boolean;
  stageOutcomes: ProcessStageOutcome[];
  timedOut: boolean;
  cancelled: boolean;
  outputLimited: boolean;
}

export interface ProcessRunner {
  run(options: ProcessRunOptions): Promise<ProcessRunResult>;
}
