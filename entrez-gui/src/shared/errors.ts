// src/shared/errors.ts
// Normalized error/result contract from docs/contracts.md section 2.

import type { CommandPreview } from './app';

export type ErrorCode =
  | 'VALIDATION_ERROR'
  | 'IPC_REJECTED'
  | 'BINARY_NOT_FOUND'
  | 'BINARY_NOT_EXECUTABLE'
  | 'UNSUPPORTED_BINARY_TYPE'
  | 'FORBIDDEN_EXECUTABLE'
  | 'FORBIDDEN_OPTION'
  | 'INVALID_FREE_COMMAND'
  | 'COMMAND_FAILED'
  | 'COMMAND_TERMINATED'
  | 'TIMEOUT'
  | 'CANCELLED'
  | 'OUTPUT_LIMIT_EXCEEDED'
  | 'INVALID_XML'
  | 'PARSER_LIMIT_EXCEEDED'
  | 'UPSTREAM_ERROR'
  | 'RATE_LIMITED'
  | 'NETWORK_ERROR'
  | 'STORAGE_ERROR'
  | 'SCHEMA_UNSUPPORTED'
  | 'IMPORT_INVALID'
  | 'EXPORT_CANCELLED'
  | 'EXPORT_FAILED'
  | 'SECRET_STORE_UNAVAILABLE'
  | 'NOT_FOUND'
  | 'INTERNAL_ERROR';

export type ErrorStage =
  | 'validation'
  | 'discovery'
  | 'spawn'
  | 'pipeline'
  | 'parse'
  | 'storage'
  | 'export'
  | 'ipc'
  | 'unknown';

export type SafePrimitive = string | number | boolean | null;
export type SafeValue = SafePrimitive | SafeValue[] | { [key: string]: SafeValue };

export interface NormalizedError {
  code: ErrorCode;
  message: string; // <= 512 chars, no secrets, no stack
  stage: ErrorStage;
  retryable: boolean;
  correlationId: string; // PATTERNS.REQUEST_ID
  details?: SafeValue; // depth <= LIMITS.MAX_DETAILS_DEPTH
}

export type IpcResult<T> =
  | { ok: true; data: T }
  | { ok: false; error: NormalizedError };

export interface IpcRequest<P> {
  apiVersion: 1; // LIMITS.API_VERSION
  requestId: string; // PATTERNS.REQUEST_ID; unique per call
  payload: P;
}

export type EmptyPayload = Record<string, never>;

export interface CommandStageOutcome {
  index: number;
  exitCode: number | null;
  signal: string | null;
  killedBy: 'none' | 'timeout' | 'cancel' | 'output-limit' | 'pipeline-error';
}

export interface CommandExecutionMeta {
  startedAt: string; // PATTERNS.ISO_DATE_TIME
  finishedAt: string; // PATTERNS.ISO_DATE_TIME
  durationMs: number; // finite, >= 0
  stageOutcomes: CommandStageOutcome[];
  stdoutBytes: number;
  stderrBytes: number;
}

export interface RawOutput {
  stdout: string; // UTF-8 decoded, bounded
  stderr: string; // UTF-8 decoded, bounded
  stdoutTruncated: boolean;
  stderrTruncated: boolean;
}

export interface ResultBase {
  requestId: string;
  warnings: string[]; // <= 32 items, each <= 256 chars
}

export interface CommandResultBase extends ResultBase {
  execution: CommandExecutionMeta;
  raw: RawOutput;
  preview: CommandPreview;
}
