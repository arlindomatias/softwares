// src/shared/parser.ts
// XML/parser contracts (docs/contracts.md section 6).

import type { SafeValue } from './errors';
import type { ResultBase } from './errors';

export type ParserSchema =
  | 'esearch'
  | 'esummary'
  | 'efetch-pubmed'
  | 'efetch-docsum'
  | 'efetch-insdseq'
  | 'efetch-taxonomy'
  | 'elink'
  | 'elinks'
  | 'einfo'
  | 'epost'
  | 'generic-xml'
  | 'fasta'
  | 'genbank'
  | 'text';

export interface XmlNode {
  name: string; // <= 256 chars
  attributes: Record<string, string>;
  text: string; // <= 65536 chars
  children: XmlNode[]; // total nodes <= MAX_XML_NODES, depth <= MAX_XML_DEPTH
}

export interface ParserTable {
  columns: string[]; // <= MAX_COLUMNS
  rows: Array<Record<string, SafeValue>>; // <= settings.maxRows
  truncated: boolean;
}

export type RawTextFormat = 'text' | 'fasta' | 'genbank' | 'unknown';

export type ParserView =
  | { kind: 'tree'; root: XmlNode }
  | { kind: 'table'; table: ParserTable }
  | { kind: 'raw'; format: RawTextFormat; preview: string }; // preview <= MAX_PREVIEW_TEXT_CHARS

export interface ParserOutput {
  schema: ParserSchema;
  view: ParserView;
  recordCount: number;
  warnings: string[]; // <= 32 items, each <= 256 chars
}

export interface ParsePayload {
  text: string; // <= MAX_IPC_REQUEST_BYTES
  hint?: ParserSchema;
  maxRows?: number; // 100..5000, default from settings
}

export interface ParseResult extends ResultBase {
  output: ParserOutput;
}
