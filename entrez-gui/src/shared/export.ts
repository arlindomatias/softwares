// src/shared/export.ts
// Export contracts (docs/contracts.md section 8).

import type { AppSettings } from './app';
import type { ResultBase } from './errors';

export type ExportFormat = 'txt' | 'xml' | 'csv' | 'tsv' | 'json';

export type ExportSource =
  | { kind: 'result'; resultId: string }
  | { kind: 'history'; historyId: string };

export interface ExportPayload {
  source: ExportSource;
  format: ExportFormat;
  defaultFilename: string; // base name only, <= 120 chars, sanitized in main
  includeStderr?: boolean; // default false
}

export interface ExportResult extends ResultBase {
  path: string; // absolute path chosen through native dialog
  bytesWritten: number; // >= 0
  cancelled: false;
}

export interface SettingsExportDocumentV1 {
  kind: 'entrez-gui-settings';
  schemaVersion: 1;
  exportedAt: string;
  settings: AppSettings; // secrets excluded
}

export interface HistoryExportDocumentV1 {
  kind: 'entrez-gui-history';
  schemaVersion: 1;
  exportedAt: string;
  entries: import('./history').LocalHistoryEntry[]; // remote NCBI history and raw snapshots excluded
}

export interface SettingsImportPayload {
  document: SettingsExportDocumentV1;
}

export interface HistoryImportPayload {
  document: HistoryExportDocumentV1;
  mode: 'merge' | 'replace';
}
