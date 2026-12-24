// src/shared/domain.ts
// Search, summary, fetch, links, and epost contracts (docs/contracts.md section 4).

import type { SafeValue } from './errors';
import type { CommandResultBase } from './errors';

export interface SearchPayload {
  db: string; // free-form but validated by PATTERNS.DATABASE
  term: string; // 1..4096 chars
  retmax?: number; // 1..10000, default 20
  retstart?: number; // 0..999999, default 0
  sort?:
    | 'relevance'
    | 'pub date'
    | 'Author'
    | 'Journal'
    | 'Title'
    | 'Volume'
    | 'default';
  datetype?: 'pdat' | 'edat' | 'mdat';
  mindate?: string; // PATTERNS.EDIRECT_DATE
  maxdate?: string; // PATTERNS.EDIRECT_DATE
  useHistory?: boolean; // default false
  webEnv?: string; // 1..512 chars, no controls
  queryKey?: number; // integer 1..999999
  timeoutMs?: number;
  stdoutLimitBytes?: number;
  stderrLimitBytes?: number;
}

export interface SearchRecord {
  uid: string;
  title?: string;
  authors?: string[];
  year?: string;
}

export interface SearchResult extends CommandResultBase {
  db: string;
  count: number;
  retstart: number;
  retmax: number;
  ids: string[]; // <= MAX_IDS
  records?: SearchRecord[]; // same order as ids; absent when summaries are unavailable
  queryTranslation?: string; // <= 4096 chars
  webEnv?: string;
  queryKey?: number;
}

export interface SummaryPayload {
  db: string;
  ids?: string[]; // 1..MAX_IDS; required unless webEnv+queryKey present
  webEnv?: string;
  queryKey?: number;
  retmax?: number; // 1..10000, default 20
  retstart?: number; // 0..999999, default 0
  timeoutMs?: number;
  stdoutLimitBytes?: number;
  stderrLimitBytes?: number;
}

export interface SummaryRow {
  uid: string;
  fields: Record<string, SafeValue>;
}

export interface SummaryResult extends CommandResultBase {
  db: string;
  rows: SummaryRow[]; // <= settings.maxRows
  totalRows: number;
}

export interface FetchPayload {
  db: string;
  ids?: string[]; // required unless webEnv+queryKey present
  webEnv?: string;
  queryKey?: number;
  format: import('./app').FetchFormat;
  retmax?: number; // 1..10000, default 20
  retstart?: number; // 0..999999, default 0
  timeoutMs?: number;
  stdoutLimitBytes?: number;
  stderrLimitBytes?: number;
}

export interface FetchResult extends CommandResultBase {
  db: string;
  format: import('./app').FetchFormat;
  parser: import('./parser').ParserOutput;
  records: Array<Record<string, SafeValue>>; // <= settings.maxRows
  totalRecords: number;
}

export type LinkMode = 'neighbors' | 'target' | 'cited' | 'cites' | 'available';

export interface LinksPayload {
  db: string;
  mode: LinkMode;
  ids?: string[]; // required for elink modes unless webEnv+queryKey present; not required for mode='available'
  webEnv?: string;
  queryKey?: number;
  targetDb?: string; // required when mode='target'; validated as DATABASE
  timeoutMs?: number;
  stdoutLimitBytes?: number;
  stderrLimitBytes?: number;
}

// Normative LinkMode semantics (backward-compatible: 'available' is additive):
// - mode='available' uses einfo -db <db>; ids, webEnv, and queryKey are not required and are ignored.
//   It populates availableTargets from the einfo output and leaves groups empty.
// - modes 'neighbors' | 'target' | 'cited' | 'cites' use elink and require ids or webEnv+queryKey;
//   they populate groups and leave availableTargets empty.
// - mode='target' additionally requires targetDb; a missing targetDb fails validation with VALIDATION_ERROR.

export interface LinkPair {
  sourceUid: string;
  targetUids: string[];
}

export interface LinkGroup {
  sourceDb: string;
  targetDb: string;
  links: LinkPair[]; // <= settings.maxRows total links per result
  truncated: boolean;
}

export interface LinksResult extends CommandResultBase {
  mode: LinkMode;
  groups: LinkGroup[];
  availableTargets: string[]; // populated for mode='available' (einfo), otherwise []
}

export interface EpostPayload {
  db: string;
  ids: string[]; // 1..MAX_IDS, newline-delimited on stdin
  label?: string; // 1..120 chars
  timeoutMs?: number;
  stdoutLimitBytes?: number;
  stderrLimitBytes?: number;
}

export interface EpostResult extends CommandResultBase {
  db: string;
  webEnv: string;
  queryKey: number;
  count: number;
  historyEntryId: string;
}
