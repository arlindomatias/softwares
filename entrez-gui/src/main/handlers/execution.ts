/**
 * Running a command plan and mapping its outcome: binary resolution, the spawn options,
 * output and failure mapping. Shared by every command handler.
 */
import * as fs from 'node:fs';
import * as path from 'node:path';
import type { CommandExecutionMeta, NormalizedError, RawOutput } from '../../shared/errors';
import type { AppSettings, BinaryCandidate, BinaryName, CommandPreview } from '../../shared/app';
import { detectUpstreamError } from '../../core/parser/xml';
import { discoverBinary, redactDisplayPath } from '../../core/discovery/binaryDiscovery';
import type { ProcessRunOptions, ProcessRunResult } from '../../core/runner/types';
import { nowIso, type HandlerContext } from './context';

export function stageOutcomesToSafe(run: ProcessRunResult): import('../../shared/errors').SafeValue {
  return run.stageOutcomes.map((s) => {
    const o: Record<string, import('../../shared/errors').SafeValue> = {
      index: s.index,
      exitCode: s.exitCode,
      signal: s.signal,
      killedBy: s.killedBy,
    };
    if (s.spawnErrorCode) o.spawnErrorCode = s.spawnErrorCode;
    return o;
  });
}

export function makeExecution(startedAt: number, run: Pick<ProcessRunResult, 'stageOutcomes'>, stdoutBytes: number, stderrBytes: number): CommandExecutionMeta {
  return {
    startedAt: new Date(startedAt).toISOString(),
    finishedAt: nowIso(),
    durationMs: Math.max(0, Date.now() - startedAt),
    stageOutcomes: run.stageOutcomes.map((s) => ({
      index: s.index,
      exitCode: s.exitCode,
      signal: s.signal,
      killedBy: s.killedBy,
    })),
    stdoutBytes,
    stderrBytes,
  };
}

export function rawFromRun(run: ProcessRunResult, maxStdout: number, maxStderr: number): RawOutput {
  return {
    stdout: run.stdout.toString('utf8'),
    stderr: run.stderr.toString('utf8'),
    stdoutTruncated: run.stdoutTruncated || run.outputLimited || run.stdout.length >= maxStdout,
    stderrTruncated: run.stderrTruncated || run.outputLimited || run.stderr.length >= maxStderr,
  };
}

export function displayForStages(stages: { argv: string[] }[]): string {
  return stages.map((s) => s.argv.join(' ')).join(' | ');
}

export function buildPreview(stages: { tool: BinaryName; argv: string[] }[], resolved: Map<string, BinaryCandidate | undefined>): CommandPreview {
  return {
    display: displayForStages(stages),
    stages: stages.map((s) => {
      const r = resolved.get(s.tool);
      return {
        tool: s.tool,
        argv: s.argv,
        ...(r ? { displayPath: redactDisplayPath(r.path, process.env.HOME ?? process.env.USERPROFILE ?? ''), source: r.source } : {}),
      };
    }),
    warnings: [],
  };
}

export interface DiscoveryFailure {
  error: NormalizedError;
}

export async function resolveTool(
  tool: BinaryName,
  settings: AppSettings,
  requestId: string,
): Promise<{ candidate: BinaryCandidate } | DiscoveryFailure> {
  const outcome = discoverBinary(tool, {
    settings: { binaryPath: settings.binaryPath, binaryDirectory: settings.binaryDirectory, allowWindowsScriptWrappers: settings.allowWindowsScriptWrappers },
    env: { platform: process.platform as 'win32' | 'darwin' | 'linux', edirectHome: process.env.EDIRECT_HOME, pathEntries: (process.env.PATH ?? '').split(path.delimiter).filter(Boolean) },
    fs: {
      existsSync: (p: string) => fs.existsSync(p),
      statSync: (p: string) => {
        try { return fs.statSync(p); } catch { return null; }
      },
    },
  });
  if (outcome.resolved) return { candidate: outcome.resolved };
  const err = outcome.error ?? { code: 'BINARY_NOT_FOUND', message: `No ${tool} binary found` };
  const checkedSources = outcome.candidates.map((c) => {
    const entry: Record<string, import('../../shared/errors').SafeValue> = {
      source: c.source,
      kind: c.kind,
      usable: c.usable,
      path: redactDisplayPath(c.path, process.env.HOME ?? process.env.USERPROFILE ?? ''),
    };
    if (c.reason !== undefined) entry.reason = c.reason;
    return entry;
  });
  const hint = 'Configure the Entrez Direct binary path or directory in Settings.';
  return {
    error: {
      code: err.code as NormalizedError['code'],
      message: err.message,
      stage: 'discovery',
      retryable: false,
      correlationId: requestId,
      details: { tool, checkedSources, hint },
    },
  };
}

export function rejectWrapperTokens(argv: string[]): string | null {
  for (const token of argv) {
    if (/[&%!^]/.test(token)) return token;
  }
  return null;
}

export function mapRunFailure(run: ProcessRunResult, correlationId: string, raw?: RawOutput): NormalizedError {
  const detailsBase: Record<string, import('../../shared/errors').SafeValue> = {
    stageOutcomes: stageOutcomesToSafe(run),
    ...(raw ? { stdoutTruncated: raw.stdoutTruncated, stderrTruncated: raw.stderrTruncated } : {}),
    ...(raw && raw.stdout ? { partialStdout: raw.stdout.slice(0, 8192) } : {}),
    ...(raw && raw.stderr ? { partialStderr: raw.stderr.slice(0, 4096) } : {}),
  };
  if (run.cancelled) return { code: 'CANCELLED', message: 'Command cancelled', stage: 'spawn', retryable: false, correlationId, details: detailsBase };
  if (run.timedOut) return { code: 'TIMEOUT', message: 'Command timed out', stage: 'spawn', retryable: true, correlationId, details: detailsBase };
  if (run.outputLimited) return { code: 'OUTPUT_LIMIT_EXCEEDED', message: 'Output limit exceeded', stage: 'spawn', retryable: false, correlationId, details: detailsBase };
  // A stage killed by SIGPIPE is a symptom of a later stage failing: report the cause.
  const failures = run.stageOutcomes.filter((s) => s.exitCode !== 0 || s.killedBy === 'pipeline-error');
  const failed = failures.find((s) => s.signal !== 'SIGPIPE' && s.exitCode !== 141) ?? failures[0];
  if (failed) {
    const spawnCode = (failed as { spawnErrorCode?: string }).spawnErrorCode;
    const stderr = run.stderr.toString('utf8');
    const stdout = run.stdout.toString('utf8');
    const combined = `${stderr}\n${stdout}`;
    const codeFromStderr = spawnCode ?? (/\bENOENT\b/.test(stderr) ? 'ENOENT' : /\bEACCES\b|\bENOEXEC\b/.test(stderr) ? (/\bENOEXEC\b/.test(stderr) ? 'ENOEXEC' : 'EACCES') : undefined);
    if (codeFromStderr === 'ENOENT') return { code: 'BINARY_NOT_FOUND', message: 'Binary not found', stage: 'spawn', retryable: false, correlationId, details: { ...detailsBase, stageIndex: failed.index } };
    if (codeFromStderr === 'EACCES' || codeFromStderr === 'ENOEXEC') return { code: 'BINARY_NOT_EXECUTABLE', message: 'Binary not executable', stage: 'spawn', retryable: false, correlationId, details: { ...detailsBase, stageIndex: failed.index, spawnErrorCode: codeFromStderr } };
    if (/\b(ECONNREFUSED|ENOTFOUND|ECONNRESET|ETIMEDOUT|EHOSTUNREACH|ENETUNREACH)\b/i.test(combined)
      || /could not resolve host|network is unreachable|unable to connect|connection refused|connection timed out|failed to connect|name or service not known|temporary failure in name resolution/i.test(combined)) {
      return { code: 'NETWORK_ERROR', message: 'Network error while contacting NCBI', stage: 'spawn', retryable: true, correlationId, details: { ...detailsBase, stageIndex: failed.index } };
    }
    if (failed.signal) return { code: 'COMMAND_TERMINATED', message: `Command terminated by signal ${failed.signal}`, stage: 'spawn', retryable: true, correlationId, details: { ...detailsBase, stageIndex: failed.index } };
    return { code: 'COMMAND_FAILED', message: `Command failed with exit code ${failed.exitCode ?? 'unknown'}`, stage: 'spawn', retryable: true, correlationId, details: { ...detailsBase, stageIndex: failed.index, exitCode: failed.exitCode } };
  }
  return { code: 'COMMAND_FAILED', message: 'Command failed', stage: 'spawn', retryable: true, correlationId, details: detailsBase };
}

export function successRun(run: ProcessRunResult): boolean {
  return !run.cancelled && !run.timedOut && !run.outputLimited && run.stageOutcomes.every((s) => s.exitCode === 0 && s.killedBy === 'none');
}

/** One controller and one deadline that cover every step of a multi-step operation. */
export interface SearchSession {
  ac: AbortController;
  deadlineAt: number;
}

export function sessionError(code: 'CANCELLED' | 'TIMEOUT', correlationId: string): NormalizedError {
  return code === 'CANCELLED'
    ? { code, message: 'Command cancelled', stage: 'spawn', retryable: false, correlationId }
    : { code, message: 'Command timed out', stage: 'spawn', retryable: true, correlationId };
}

export function clampWarnings(warnings: string[]): string[] {
  return Array.from(new Set(warnings)).slice(0, 32).map((w) => w.slice(0, 256));
}

export async function runPlan(
  ctx: HandlerContext,
  requestId: string,
  plan: { stages: { tool: BinaryName; argv: string[]; stdin?: string }[]; display: string },
  timeoutMs: number,
  stdoutLimitBytes: number,
  stderrLimitBytes: number,
  session?: SearchSession,
): Promise<{ run: ProcessRunResult; preview: CommandPreview; resolved: Map<string, BinaryCandidate | undefined> } | { error: NormalizedError; preview?: CommandPreview }> {
  const { deps, runner, inFlight, emitProgress } = ctx;
  const settings = deps.getSettings();
  const resolved = new Map<string, BinaryCandidate | undefined>();
  emitProgress(requestId, 'discovering', 'Resolving binaries');

  for (const stage of plan.stages) {
    const r = await resolveTool(stage.tool, settings, requestId);
    if ('error' in r) {
      emitProgress(requestId, 'error', 'Binary resolution failed');
      return { error: r.error, preview: buildPreview(plan.stages, resolved) };
    }
    resolved.set(stage.tool, r.candidate);

    // Windows wrapper token safety (ADR-001)
    if (process.platform === 'win32' && /\.(cmd|bat)$/i.test(r.candidate.path)) {
      const bad = rejectWrapperTokens(stage.argv.slice(1));
      if (bad) {
        emitProgress(requestId, 'error', 'Validation failed');
        return {
          error: { code: 'VALIDATION_ERROR', message: 'Wrapper argument contains forbidden token', stage: 'validation', retryable: false, correlationId: requestId, details: { token: bad } },
          preview: buildPreview(plan.stages, resolved),
        };
      }
    }
  }

  const preview = buildPreview(plan.stages, resolved);

  // Env overlay: only NCBI_API_KEY and EMAIL when present (main-only, never argv/preview).
  // EMAIL is the variable Entrez Direct reads for the contact address.
  const envOverlay: Record<string, string> = {};
  try {
    const secretValues = await deps.secrets.getSecretValues();
    if (secretValues.apiKey) envOverlay.NCBI_API_KEY = secretValues.apiKey;
    if (secretValues.email) envOverlay.EMAIL = secretValues.email;
  } catch {
    // no secrets available
  }

  // A multi-step operation (Search) shares one AbortController and one deadline
  // across its steps; every other operation owns a controller per run.
  let stepTimeoutMs = timeoutMs;
  if (session) {
    if (session.ac.signal.aborted) {
      emitProgress(requestId, 'error', 'Command cancelled');
      return { error: sessionError('CANCELLED', requestId), preview };
    }
    stepTimeoutMs = session.deadlineAt - Date.now();
    if (stepTimeoutMs <= 0) {
      emitProgress(requestId, 'error', 'Command timed out');
      return { error: sessionError('TIMEOUT', requestId), preview };
    }
  }
  const ac = session ? session.ac : new AbortController();
  if (!session) inFlight.set(requestId, ac);
  emitProgress(requestId, 'spawning', 'Starting command');

  const options: ProcessRunOptions = {
    stages: plan.stages.map((s, index) => {
      const cand = resolved.get(s.tool)!;
      return {
        index,
        command: {
          argv: [cand.path, ...s.argv.slice(1)],
          stdin: 'pipe',
          windowsHide: true,
          env: envOverlay,
        },
      };
    }),
    input: plan.stages[0]?.stdin,
    timeoutMs: stepTimeoutMs,
    maxStdoutBytes: stdoutLimitBytes,
    maxStderrBytes: stderrLimitBytes,
    signal: ac.signal,
  };

  try {
    emitProgress(requestId, 'running', 'Running command');
    const run = await runner.run(options);
    return { run, preview, resolved };
  } finally {
    if (!session) inFlight.delete(requestId);
  }
}

export async function failFromRun(ctx: HandlerContext, requestId: string, run: ProcessRunResult, stdoutLimitBytes: number, stderrLimitBytes: number): Promise<never> {
  const { redactText, redactDeep, emitProgress } = ctx;
  const raw = rawFromRun(run, stdoutLimitBytes, stderrLimitBytes);
  const redactedRaw: RawOutput = {
    stdout: await redactText(raw.stdout),
    stderr: await redactText(raw.stderr),
    stdoutTruncated: raw.stdoutTruncated,
    stderrTruncated: raw.stderrTruncated,
  };
  const err = await redactDeep(mapRunFailure(run, requestId, redactedRaw));
  emitProgress(requestId, 'error', 'Command failed');
  throw Object.assign(new Error(err.message), { normalized: err });
}

/** The timeout and output limits of a command: the request wins over the settings. */
export interface PlanLimits {
  timeoutMs: number;
  stdoutLimitBytes: number;
  stderrLimitBytes: number;
}

export function limitsFor(
  p: { timeoutMs?: number; stdoutLimitBytes?: number; stderrLimitBytes?: number },
  settings: AppSettings,
): PlanLimits {
  return {
    timeoutMs: p.timeoutMs ?? settings.timeoutMs,
    stdoutLimitBytes: p.stdoutLimitBytes ?? settings.stdoutLimitBytes,
    stderrLimitBytes: p.stderrLimitBytes ?? settings.stderrLimitBytes,
  };
}

/** Ends a request whose plan could not start (binary resolution, validation, cancel, deadline). */
export async function throwRunError(ctx: HandlerContext, requestId: string, error: NormalizedError): Promise<never> {
  ctx.emitProgress(requestId, 'error', 'Command failed');
  throw Object.assign(new Error(error.message), { normalized: await ctx.redactDeep(error) });
}

/**
 * Runs a plan whose failure ends the request: a start error, a cancel, a timeout, an output limit
 * or a failed stage all throw. The raw output it returns is already redacted.
 */
export async function runChecked(
  ctx: HandlerContext,
  requestId: string,
  plan: Parameters<typeof runPlan>[2],
  limits: PlanLimits,
  session?: SearchSession,
): Promise<{ run: ProcessRunResult; preview: CommandPreview; raw: RawOutput }> {
  const out = await runPlan(ctx, requestId, plan, limits.timeoutMs, limits.stdoutLimitBytes, limits.stderrLimitBytes, session);
  if ('error' in out) return throwRunError(ctx, requestId, out.error);
  const raw = rawFromRun(out.run, limits.stdoutLimitBytes, limits.stderrLimitBytes);
  const redactedRaw: RawOutput = { ...raw, stdout: await ctx.redactText(raw.stdout), stderr: await ctx.redactText(raw.stderr) };
  if (!successRun(out.run)) await failFromRun(ctx, requestId, out.run, limits.stdoutLimitBytes, limits.stderrLimitBytes);
  return { run: out.run, preview: out.preview, raw: redactedRaw };
}

/** Ends a request whose output is an upstream error document (rate limit, network, API error). */
export function throwUpstream(
  ctx: HandlerContext,
  requestId: string,
  upstream: NonNullable<ReturnType<typeof detectUpstreamError>>,
  run: ProcessRunResult,
  redacted: RawOutput,
): never {
  const err: NormalizedError = {
    code: upstream.code,
    message: upstream.message,
    stage: 'parse',
    retryable: upstream.code === 'NETWORK_ERROR',
    correlationId: requestId,
    details: { stageOutcomes: stageOutcomesToSafe(run), stdoutTruncated: redacted.stdoutTruncated, stderrTruncated: redacted.stderrTruncated, partialStdout: redacted.stdout.slice(0, 8192) },
  };
  ctx.emitProgress(requestId, 'error', 'Upstream error');
  throw Object.assign(new Error(err.message), { normalized: err });
}

/** Throws when the redacted stdout of a successful run is an upstream error document. */
export function failOnUpstreamError(ctx: HandlerContext, requestId: string, run: ProcessRunResult, redacted: RawOutput): void {
  const upstream = detectUpstreamError(redacted.stdout);
  if (upstream) throwUpstream(ctx, requestId, upstream, run, redacted);
}
