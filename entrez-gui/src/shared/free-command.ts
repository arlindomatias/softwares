// src/shared/free-command.ts
// Free Command grammar/allowlist contracts (docs/contracts.md section 7).

import type { CommandResultBase, ResultBase } from './errors';
import type { CommandPreviewStage } from './app';

// nquire is internal to Search and is never a Free Command executable.
export type FreeCommandExecutable = Exclude<import('./app').BinaryName, 'nquire'>;

export type FreeCommandErrorReason =
  | 'UNKNOWN_EXECUTABLE'
  | 'SHELL_METACHARACTER'
  | 'UNBALANCED_QUOTE'
  | 'EMPTY_STAGE'
  | 'TOO_MANY_STAGES'
  | 'TOO_MANY_TOKENS'
  | 'TOKEN_TOO_LONG'
  | 'MAX_LENGTH_EXCEEDED'
  | 'FORBIDDEN_OPTION'
  | 'MISSING_OPTION_VALUE'
  | 'NEWLINE_NOT_ALLOWED';

export interface FreeCommandErrorDetails {
  reason: FreeCommandErrorReason;
  position: number; // zero-based character offset in the input text
  column: number; // one-based display column
  token?: string; // <= 512 chars, redacted
  executable?: FreeCommandExecutable;
  option?: string; // <= 64 chars
}

export interface FreeCommandStage extends CommandPreviewStage {
  tool: FreeCommandExecutable;
}

export interface FreeCommandPreview {
  stages: FreeCommandStage[]; // 1..8
  display: string; // <= MAX_FREE_PREVIEW_CHARS
  warnings: string[];
}

export interface FreeCommandPreviewPayload {
  text: string; // <= MAX_FREE_COMMAND_CHARS
}

export interface FreeCommandRunPayload extends FreeCommandPreviewPayload {
  dryRun?: boolean; // default false
  timeoutMs?: number;
  stdoutLimitBytes?: number;
  stderrLimitBytes?: number;
}

export interface FreeCommandDryRunResult extends ResultBase {
  dryRun: true;
  preview: FreeCommandPreview;
}

export interface FreeCommandExecutedResult extends CommandResultBase {
  dryRun: false;
  preview: FreeCommandPreview;
  parser: import('./parser').ParserOutput;
}

export type FreeCommandRunResult = FreeCommandDryRunResult | FreeCommandExecutedResult;

// Frozen per-executable option allowlist (minimum contents from the contract).
export const FREE_COMMAND_OPTIONS: Record<FreeCommandExecutable, readonly string[]> = {
  esearch: [
    '-db', '-query', '-spell', '-translate', '-component', '-sort', '-days',
    '-mindate', '-maxdate', '-datetype', '-released', '-pub',
    '-journal', '-organism', '-source', '-molecule',
    '-feature', '-country', '-location', '-keyword', '-purpose', '-division',
    '-status', '-type', '-class',
  ],
  esummary: ['-db', '-id', '-mode', '-raw'],
  efetch: [
    '-db', '-id', '-format', '-mode', '-style', '-seq_start', '-seq_stop',
    '-strand', '-forward', '-revcomp', '-chr_start', '-chr_stop', '-complexity',
    '-extend', '-extrafeat', '-showgaps', '-start', '-stop', '-raw', '-express',
    '-immediate',
  ],
  elink: ['-db', '-id', '-target', '-related', '-cited', '-cites', '-cmd', '-name', '-complete'],
  epost: ['-db', '-id', '-format'],
  einfo: ['-db', '-dbs', '-fields', '-links'],
  xtract: [
    '-pattern', '-record', '-element', '-first', '-last', '-sep', '-tab', '-def',
    '-block', '-group', '-subset', '-if', '-unless', '-and', '-or', '-select',
    '-wrp', '-pkg', '-set', '-rec', '-outline', '-synopsis', '-contour',
    '-sort-fwd', '-sort-rev', '-num', '-len', '-upper', '-lower', '-title',
    '-year', '-month', '-date', '-author', '-initials', '-doi', '-trim',
    '-fasta', '-revcomp',
  ],
};

export const FREE_COMMAND_OPTIONS_SET: ReadonlySet<string> = new Set(
  (Object.keys(FREE_COMMAND_OPTIONS) as FreeCommandExecutable[]).flatMap((k) => FREE_COMMAND_OPTIONS[k]),
);
