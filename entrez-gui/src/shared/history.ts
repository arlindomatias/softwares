// src/shared/history.ts
// Local and NCBI history contracts (docs/contracts.md section 5).

import type { SafeValue, ResultBase, RawOutput } from './errors';

export type HistoryOperation = 'search' | 'summary' | 'fetch' | 'links' | 'epost' | 'free';

export interface HistoryRequestSnapshot {
  operation: HistoryOperation;
  db: string;
  summary: string; // <= 512 chars, redacted display text
  params: Record<string, SafeValue>; // <= 32 keys, depth <= 4, no secrets
}

export interface HistorySummary {
  count: number;
  idsPreview: string[]; // <= 20
  format?: import('./app').FetchFormat;
  truncated: boolean;
}

export interface HistoryEntryBase {
  id: string; // PATTERNS.REQUEST_ID
  label: string; // 1..120 chars
  db: string;
  createdAt: string; // PATTERNS.ISO_DATE_TIME
  lastUsedAt: string; // PATTERNS.ISO_DATE_TIME
}

export interface NcbiHistoryEntry extends HistoryEntryBase {
  kind: 'ncbi';
  webEnv: string;
  queryKey: number;
  count: number;
  query?: string; // <= 4096 chars
}

export interface LocalHistoryEntry extends HistoryEntryBase {
  kind: 'local';
  operation: HistoryOperation;
  request: HistoryRequestSnapshot;
  summary: HistorySummary;
  rawRef?: string; // PATTERNS.HISTORY_RAW_REF; relative to history/raw/
}

export type HistoryEntry = NcbiHistoryEntry | LocalHistoryEntry;

export type NewLocalHistoryEntry =
  Omit<LocalHistoryEntry, 'id' | 'createdAt' | 'lastUsedAt' | 'rawRef'> & {
    rawSnapshot?: string; // <= LIMITS.MAX_RAW_SNAPSHOT_BYTES chars
  };

export interface HistorySavePayload {
  entry: NewLocalHistoryEntry;
}

export interface HistoryDeletePayload {
  historyId: string;
}

export interface HistoryTouchPayload {
  historyId: string;
}

export interface HistoryGetRawPayload {
  historyId: string;
}

export interface HistoryListResult extends ResultBase {
  entries: HistoryEntry[]; // <= LIMITS.MAX_HISTORY_ENTRIES
}

export interface HistoryMutationResult extends ResultBase {
  historyId: string;
  removed: boolean;
}

export interface HistoryGetRawResult extends ResultBase {
  raw: RawOutput;
}

export interface HistoryChangedEvent {
  reason: 'saved' | 'deleted' | 'cleared' | 'touched' | 'imported';
  historyId?: string;
}
