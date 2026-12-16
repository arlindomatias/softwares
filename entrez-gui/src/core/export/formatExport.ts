/**
 * Pure export formatting (EXPORT-01/02). No Node/Electron imports.
 */
import type { ExportFormat } from '../../shared/export';

export interface ExportFormatInput {
  stdout: string;
  stderr: string;
  structured?: unknown;
  format: ExportFormat;
  includeStderr: boolean;
}

function withStderr(body: string, stderr: string, includeStderr: boolean): string {
  if (!includeStderr || !stderr) return body;
  return `${body}\n\n# stderr\n${stderr}`;
}

function extractRows(structured: unknown): Array<Record<string, unknown>> | null {
  if (!structured || typeof structured !== 'object') return null;
  const s = structured as Record<string, unknown>;
  if (Array.isArray(s.rows)) return s.rows as Array<Record<string, unknown>>;
  if (Array.isArray(s.records)) return s.records as Array<Record<string, unknown>>;
  if (s.parser && typeof s.parser === 'object') {
    const p = s.parser as Record<string, unknown>;
    const view = p.view as Record<string, unknown> | undefined;
    if (view && view.kind === 'table') {
      const table = view.table as Record<string, unknown> | undefined;
      if (table && Array.isArray(table.rows)) return table.rows as Array<Record<string, unknown>>;
    }
  }
  return null;
}

function escapeCsv(value: unknown): string {
  const s = value === null || value === undefined ? '' : typeof value === 'string' ? value : JSON.stringify(value);
  if (/[",\n\r]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
  return s;
}

function escapeTsv(value: unknown): string {
  const s = value === null || value === undefined ? '' : typeof value === 'string' ? value : JSON.stringify(value);
  return s.replace(/[\t\n\r]/g, ' ');
}

export function formatExportContent(input: ExportFormatInput): string {
  const { stdout, stderr, structured, format, includeStderr } = input;

  if (format === 'json') {
    const obj = structured && typeof structured === 'object' ? structured : { stdout };
    return withStderr(JSON.stringify(obj, null, 2), stderr, includeStderr);
  }

  if (format === 'txt' || format === 'xml') {
    return withStderr(stdout, stderr, includeStderr);
  }

  const rows = extractRows(structured);
  if (!rows || rows.length === 0) {
    return withStderr(stdout, stderr, includeStderr);
  }

  const sep = format === 'csv' ? ',' : '\t';
  const cols: string[] = [];
  const seen = new Set<string>();
  for (const row of rows) {
    for (const key of Object.keys(row)) {
      if (!seen.has(key)) {
        seen.add(key);
        cols.push(key);
      }
    }
  }
  const esc = format === 'csv' ? escapeCsv : escapeTsv;
  const lines = [cols.join(sep), ...rows.map((row) => cols.map((col) => esc((row as Record<string, unknown>)[col])).join(sep))];
  return withStderr(lines.join('\n'), stderr, includeStderr);
}

export function sanitizeExportFilename(name: string, fallback = 'export'): string {
  const base = name.replace(/[\\/]+/g, '/').split('/').pop() ?? name;
  const cleaned = base.replace(/[^A-Za-z0-9._-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 120);
  return cleaned || fallback;
}
