// src/core/redaction.ts
// Redaction helpers: secret values/keys never appear in logs, error details,
// diagnostics, or renderer-facing payloads.

import type { NormalizedError, SafeValue } from '../shared/errors';
import { FreeCommandValidationError } from './freeCommand/parser';

const SECRET_KEYS = new Set(['apiKey', 'email', 'authorization', 'token', 'secret', 'password']);

export function redactSecrets(text: string): string {
  let out = text;
  for (const key of SECRET_KEYS) {
    out = out.split(key).join('[redacted]');
  }
  return out;
}

/**
 * Redact configured secret values from any text. Main-only usage.
 * Values shorter than 4 chars are ignored to avoid over-redaction.
 */
export function redactSecretValues(text: string, values: readonly (string | undefined)[]): string {
  let out = text;
  for (const v of values) {
    if (typeof v !== 'string' || v.length < 4) continue;
    out = out.split(v).join('[REDACTED_SECRET]');
  }
  return out;
}

export function redactSecretValuesDeep<T>(value: T, values: readonly (string | undefined)[]): T {
  if (typeof value === 'string') return redactSecretValues(value, values) as unknown as T;
  if (Array.isArray(value)) return value.map((v) => redactSecretValuesDeep(v, values)) as unknown as T;
  if (value && typeof value === 'object') {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
      out[k] = redactSecretValuesDeep(v, values);
    }
    return out as unknown as T;
  }
  return value;
}

const redactValue = (value: unknown): SafeValue => {
  if (value === null || typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
    return value;
  }
  if (Array.isArray(value)) {
    if (value.length > 64) return ['<redacted>'];
    return value.map(redactValue);
  }
  if (typeof value === 'object' && value !== null) {
    const out: Record<string, SafeValue> = {};
    const keys = Object.keys(value as Record<string, unknown>);
    if (keys.length > 64) return { redacted: true };
    for (const key of keys) {
      if (SECRET_KEYS.has(key)) continue;
      out[key] = redactValue((value as Record<string, unknown>)[key]);
    }
    return out;
  }
  return null;
};

export function sanitizeDetails(value: unknown): SafeValue | undefined {
  if (value === undefined) return undefined;
  return redactValue(value);
}

export interface NormalizeOptions {
  stage: NormalizedError['stage'];
  correlationId: string;
  code?: NormalizedError['code'];
  message?: string;
  retryable?: boolean;
  details?: unknown;
}

export function normalizeError(
  error: unknown,
  options: NormalizeOptions,
): NormalizedError {
  // Allow handlers to throw pre-normalized errors.
  if (error && typeof error === 'object' && 'normalized' in (error as Record<string, unknown>)) {
    const n = (error as { normalized?: unknown }).normalized;
    if (n && typeof n === 'object' && typeof (n as { code?: unknown }).code === 'string') {
      return n as NormalizedError;
    }
  }
  if (error instanceof FreeCommandValidationError) {
    const reason = error.details.reason;
    const code: NormalizedError['code'] =
      reason === 'UNKNOWN_EXECUTABLE'
        ? 'FORBIDDEN_EXECUTABLE'
        : reason === 'FORBIDDEN_OPTION'
          ? 'FORBIDDEN_OPTION'
          : 'INVALID_FREE_COMMAND';
    const details: Record<string, SafeValue> = {
      reason,
      position: error.details.position,
      column: error.details.column,
    };
    if (error.details.token !== undefined) details.token = error.details.token;
    if (error.details.executable !== undefined) details.executable = error.details.executable;
    if (error.details.option !== undefined) details.option = error.details.option;
    return {
      code,
      message: reason,
      stage: 'validation',
      retryable: false,
      correlationId: options.correlationId,
      details,
    };
  }
  const rawMessage = error instanceof Error ? error.message : String(error ?? 'unknown error');
  // Map known typed error messages to stable codes.
  if (rawMessage === 'SCHEMA_UNSUPPORTED') {
    return { code: 'SCHEMA_UNSUPPORTED', message: 'Unsupported schema version', stage: options.stage === 'unknown' ? 'storage' : options.stage, retryable: false, correlationId: options.correlationId };
  }
  if (rawMessage === 'IMPORT_INVALID') {
    return { code: 'IMPORT_INVALID', message: 'Import document is invalid', stage: options.stage === 'unknown' ? 'storage' : options.stage, retryable: false, correlationId: options.correlationId };
  }
  if (rawMessage === 'SECRET_STORE_UNAVAILABLE') {
    return { code: 'SECRET_STORE_UNAVAILABLE', message: 'Secret store is unavailable', stage: options.stage === 'unknown' ? 'storage' : options.stage, retryable: false, correlationId: options.correlationId };
  }
  const code = options.code ?? 'INTERNAL_ERROR';
  let message = options.message ?? 'unknown error';
  if (message === 'unknown error' && error !== undefined) {
    message = rawMessage;
  }
  return {
    code,
    message: redactSecrets(message.slice(0, 512)),
    stage: options.stage,
    retryable: options.retryable ?? false,
    correlationId: options.correlationId,
    details: sanitizeDetails(options.details),
  };
}
