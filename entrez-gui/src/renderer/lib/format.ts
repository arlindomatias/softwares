// src/renderer/lib/format.ts
// Locale-independent display formatting for renderer components.

/** Formats a byte count as B/KiB/MiB/GiB. */
export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return '—';
  if (bytes < 1024) return `${bytes} B`;
  const units = ['KiB', 'MiB', 'GiB'];
  let value = bytes / 1024;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  const digits = value >= 10 ? 0 : 1;
  return `${value.toFixed(digits)} ${units[index]}`;
}

/** Formats a duration in milliseconds as ms or seconds. */
export function formatDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) return '—';
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

/** Formats a contract ISO 8601 UTC timestamp without locale dependence. */
export function formatTimestamp(iso: string): string {
  if (iso.length < 19) return iso;
  return `${iso.slice(0, 19).replace('T', ' ')} UTC`;
}

/** Truncates text for compact previews, appending an ellipsis. */
export function truncate(value: string, max: number): string {
  if (value.length <= max) return value;
  return `${value.slice(0, Math.max(0, max - 1))}…`;
}

/** Truncation notices derived from a RawOutput's flags. */
export function truncationWarnings(raw: {
  stdoutTruncated: boolean;
  stderrTruncated: boolean;
}): string[] {
  const warnings: string[] = [];
  if (raw.stdoutTruncated) warnings.push('stdout output was truncated by the configured output limit.');
  if (raw.stderrTruncated) warnings.push('stderr output was truncated by the configured output limit.');
  return warnings;
}

/**
 * Count text for a fetch result. Table and tree formats show "N of M records";
 * FASTA and GenBank output counts its records; other plain text formats
 * (abstract, medline, apa, text) give no count because the app cannot know it.
 */
export function fetchCountText(result: {
  parser: { schema: string; view: { kind: string } };
  records: unknown[];
  totalRecords: number;
}): string | null {
  if (result.parser.view.kind !== 'raw') return `${result.records.length} of ${result.totalRecords} records`;
  const { schema } = result.parser;
  if (schema === 'fasta' || schema === 'genbank') {
    return `${result.totalRecords} ${result.totalRecords === 1 ? 'record' : 'records'}`;
  }
  return null;
}
