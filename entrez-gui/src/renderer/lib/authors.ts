// src/renderer/lib/authors.ts
// Display-only formatting of the Authors field of an esummary row. The parsed
// data, exports, and raw output are never changed.

import type { SafeValue } from '../../shared/errors';
import { safeValueToString } from './validation';

function isRecord(value: SafeValue): value is { [key: string]: SafeValue } {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function authorName(value: SafeValue): string | null {
  if (!isRecord(value)) return null;
  const name = value.Name;
  return typeof name === 'string' && name.trim() !== '' ? name.trim() : null;
}

/**
 * Readable text for an esummary Authors value such as
 * {"Author":[{"Name":"Yao J","AuthType":"Author"}]}. Author may be one object
 * or an array. Returns null for any other shape so that the caller can use its
 * default rendering.
 */
export function formatAuthors(value: SafeValue): string | null {
  if (!isRecord(value)) return null;
  const author = value.Author;
  if (author === undefined || author === null) return null;
  const items = Array.isArray(author) ? author : [author];
  if (items.length === 0) return null;
  const names: string[] = [];
  for (const item of items) {
    const name = authorName(item);
    if (name === null) return null;
    names.push(name);
  }
  return names.join(', ');
}

/** Cell text for a column: readable authors for the Authors column, else the default. */
export function authorsCellText(value: SafeValue): string {
  return formatAuthors(value) ?? safeValueToString(value);
}
