// src/renderer/lib/validation.ts
// Client-side validation helpers for renderer forms. They mirror the strict
// Zod schemas in src/shared/schemas.ts so invalid requests are disabled or
// flagged before they ever cross IPC; the shared schemas remain the single
// source of truth and are re-run as a final gate before every request.

import type { SafeValue } from '../../shared/errors';
import { LIMITS, PATTERNS } from '../../shared/limits';

const DB_RE = new RegExp(PATTERNS.DATABASE);
const UID_RE = new RegExp(PATTERNS.UID);
const EDIRECT_DATE_RE = new RegExp(PATTERNS.EDIRECT_DATE);
const NEWLINE_OR_TAB_RE = /[\r\n\t]+/g;

/** Mirrors the shared noControl check without control chars in a regex. */
function hasControlChars(value: string): boolean {
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index);
    if (code <= 0x1f || code === 0x7f) return true;
  }
  return false;
}

export interface Check {
  ok: boolean;
  message?: string;
}

/** Lowercases and trims a database name the way main normalizes it. */
export function normalizeDb(value: string): string {
  return value.trim().toLowerCase();
}

/**
 * Normalizes a search term for the contract: C0 control characters are not
 * allowed, so newlines and tabs from a multi-line textarea become spaces.
 * Single spaces inside the term are preserved.
 */
export function normalizeTerm(value: string): string {
  return value.replace(NEWLINE_OR_TAB_RE, ' ').trim();
}

export function checkDb(value: string): Check {
  const normalized = normalizeDb(value);
  if (!normalized) return { ok: false, message: 'Database is required.' };
  if (normalized.length > LIMITS.MAX_DB_CHARS) {
    return { ok: false, message: `Database must be at most ${LIMITS.MAX_DB_CHARS} characters.` };
  }
  if (!DB_RE.test(normalized)) {
    return {
      ok: false,
      message: 'Use a lowercase database name such as pubmed, protein, or nuccore.',
    };
  }
  return { ok: true };
}

export function checkTerm(value: string): Check {
  const normalized = normalizeTerm(value);
  if (!normalized) return { ok: false, message: 'Enter a search term.' };
  if (normalized.length > LIMITS.MAX_TERM_CHARS) {
    return { ok: false, message: `Search term must be at most ${LIMITS.MAX_TERM_CHARS} characters.` };
  }
  if (hasControlChars(normalized)) {
    return { ok: false, message: 'Search term must not contain control characters.' };
  }
  return { ok: true };
}

/** Validates an optional integer field; an empty value means "not provided". */
export function checkInt(raw: string, min: number, max: number, label: string, required = false): Check {
  const value = raw.trim();
  if (!value) {
    return required ? { ok: false, message: `${label} is required.` } : { ok: true };
  }
  if (!/^-?\d+$/.test(value)) {
    return { ok: false, message: `${label} must be a whole number.` };
  }
  const parsed = Number(value);
  if (parsed < min || parsed > max) {
    return { ok: false, message: `${label} must be between ${min} and ${max}.` };
  }
  return { ok: true };
}

/** Converts a validated integer field to a payload value, or undefined. */
export function toInt(raw: string): number | undefined {
  const value = raw.trim();
  if (!value) return undefined;
  return Number(value);
}

export function checkEdirectDate(raw: string, label: string): Check {
  const value = raw.trim();
  if (!value) return { ok: true };
  if (!EDIRECT_DATE_RE.test(value)) {
    return { ok: false, message: `${label} must look like 2024, 2024/05, or 2024/05/17.` };
  }
  return { ok: true };
}

export function checkPath(raw: string, label: string): Check {
  const value = raw.trim();
  if (value.length > 1024) {
    return { ok: false, message: `${label} must be at most 1024 characters.` };
  }
  return { ok: true };
}

export interface IdsParseResult {
  ids: string[];
  invalid: string[];
  bytes: number;
}

/** Splits free-form ID input on commas/whitespace, deduplicating in order. */
export function parseIds(raw: string): IdsParseResult {
  const tokens = raw.split(/[\s,;]+/).filter((token) => token.length > 0);
  const ids: string[] = [];
  const invalid: string[] = [];
  const seen = new Set<string>();
  let bytes = 0;
  for (const token of tokens) {
    if (ids.length >= LIMITS.MAX_IDS) break;
    if (bytes + token.length > LIMITS.MAX_ID_BYTES) break;
    if (!UID_RE.test(token)) {
      if (invalid.length < 20) invalid.push(token);
      continue;
    }
    if (seen.has(token)) continue;
    seen.add(token);
    ids.push(token);
    bytes += token.length;
  }
  return { ids, invalid, bytes };
}

export function checkIdsText(raw: string): Check {
  const parsed = parseIds(raw);
  if (parsed.invalid.length > 0) {
    return { ok: false, message: `Invalid ID token: ${parsed.invalid[0]}` };
  }
  if (parsed.ids.length === 0) {
    return { ok: false, message: 'Enter at least one ID.' };
  }
  return { ok: true };
}

export interface ZodIssueLike {
  path: PropertyKey[];
  message: string;
}

/** Maps the first Zod issue for a field to a form-level message. */
export function firstSchemaIssue(error: { issues: ZodIssueLike[] }): string | null {
  if (error.issues.length === 0) return 'The request failed validation.';
  return error.issues[0].message;
}

/** Renders any SafeValue as plain display text (never HTML). */
export function safeValueToString(value: SafeValue): string {
  if (value === null) return '';
  if (Array.isArray(value)) return value.map(safeValueToString).join(', ');
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}
