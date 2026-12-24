/**
 * Free Command lexer/parser/validator (ADR-003, contracts section 7).
 * Pure: no Node/Electron/process imports.
 */
import { LIMITS } from '../../shared/limits';
import { FREE_COMMAND_TOOLS } from '../discovery/binaryDiscovery';
import type { BinaryName } from '../../shared/app';
import type {
  FreeCommandErrorDetails,
  FreeCommandErrorReason,
  FreeCommandExecutable,
  FreeCommandPreview,
  FreeCommandStage,
} from '../../shared/free-command';

export class FreeCommandValidationError extends Error {
  readonly details: FreeCommandErrorDetails;
  readonly reason: FreeCommandErrorReason;
  readonly position: number;
  constructor(details: FreeCommandErrorDetails) {
    super(details.reason);
    this.name = 'FreeCommandValidationError';
    this.details = details;
    this.reason = details.reason;
    this.position = details.position;
  }
}

const ALLOWED_UNQUOTED = /^[A-Za-z0-9_.,:/=+\-@#[\]]+$/;

export const FREE_COMMAND_OPTION_ALLOWLIST: Record<FreeCommandExecutable, readonly string[]> = {
  esearch: ['-db', '-query', '-spell', '-translate', '-component', '-sort', '-days', '-mindate', '-maxdate', '-datetype', '-released', '-pub', '-journal', '-organism', '-source', '-molecule', '-feature', '-country', '-location', '-keyword', '-purpose', '-division', '-status', '-type', '-class'],
  esummary: ['-db', '-id', '-mode', '-raw'],
  efetch: ['-db', '-id', '-format', '-mode', '-style', '-seq_start', '-seq_stop', '-strand', '-forward', '-revcomp', '-chr_start', '-chr_stop', '-complexity', '-extend', '-extrafeat', '-showgaps', '-start', '-stop', '-raw', '-express', '-immediate'],
  elink: ['-db', '-id', '-target', '-related', '-cited', '-cites', '-cmd', '-name', '-complete'],
  epost: ['-db', '-id', '-format'],
  einfo: ['-db', '-dbs', '-fields', '-links'],
  xtract: ['-pattern', '-record', '-element', '-first', '-last', '-sep', '-tab', '-def', '-block', '-group', '-subset', '-if', '-unless', '-and', '-or', '-select', '-wrp', '-pkg', '-set', '-rec', '-outline', '-synopsis', '-contour', '-sort-fwd', '-sort-rev', '-num', '-len', '-upper', '-lower', '-title', '-year', '-month', '-date', '-author', '-initials', '-doi', '-trim', '-fasta', '-revcomp'],
};

const ALWAYS_FORBIDDEN_OPTIONS = new Set(['-input', '-transform', '-output', '-save', '-script', '-exec']);

function isAlwaysForbiddenOption(opt: string): boolean {
  if (ALWAYS_FORBIDDEN_OPTIONS.has(opt)) return true;
  if (opt.startsWith('-split-by-')) return true;
  if (/^-url\b/i.test(opt) || /^-https?\b/i.test(opt)) return true;
  return false;
}

interface Token {
  value: string;
  start: number; // zero-based
  quoted: boolean;
}

function fail(reason: FreeCommandErrorReason, position: number, extra?: Partial<FreeCommandErrorDetails>): never {
  throw new FreeCommandValidationError({
    reason,
    position,
    column: position + 1,
    ...extra,
  });
}

export function tokenizeFreeCommand(text: string): Token[] {
  if (text.length === 0) fail('EMPTY_STAGE', 0);
  if (text.length > LIMITS.MAX_FREE_COMMAND_CHARS) fail('MAX_LENGTH_EXCEEDED', LIMITS.MAX_FREE_COMMAND_CHARS);
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    const code = text.charCodeAt(i);
    if (ch === '\n' || ch === '\r' || code === 0) {
      fail('NEWLINE_NOT_ALLOWED', i, { token: ch === '\n' ? '\\n' : ch === '\r' ? '\\r' : '\\0' });
    }
  }

  const tokens: Token[] = [];
  let i = 0;
  while (i < text.length) {
    const ch = text[i];
    if (ch === ' ' || ch === '\t') {
      i += 1;
      continue;
    }
    if (ch === '|') {
      tokens.push({ value: '|', start: i, quoted: false });
      i += 1;
      continue;
    }
    if (ch === "'" || ch === '"') {
      const quote = ch;
      const start = i;
      i += 1;
      let value = '';
      let closed = false;
      while (i < text.length) {
        const c = text[i];
        if (c === quote) {
          closed = true;
          i += 1;
          break;
        }
        if (quote === '"' && c === '\\') {
          const next = text[i + 1];
          if (next === '"' || next === '\\') {
            value += next;
            i += 2;
            continue;
          }
          fail('SHELL_METACHARACTER', i, { token: '\\' });
        }
        if (c === '\\' || /[&%$!^`;<>(){}?|]/.test(c) || c === '\n' || c === '\r' || c === '\0') {
          fail('SHELL_METACHARACTER', i, { token: c });
        }
        value += c;
        i += 1;
      }
      if (!closed) fail('UNBALANCED_QUOTE', start, { token: quote });
      if (value.length > LIMITS.MAX_FREE_TOKEN_CHARS) fail('TOKEN_TOO_LONG', start, { token: value.slice(0, 64) });
      tokens.push({ value, start, quoted: true });
      continue;
    }

    // bare token
    const start = i;
    let value = '';
    while (i < text.length) {
      const c = text[i];
      if (c === ' ' || c === '\t' || c === '|') break;
      if (c === '\\') {
        if (/^[A-Za-z]:$/.test(value)) {
          const token = text.slice(start).split(/[\s|]/)[0].slice(0, LIMITS.MAX_FREE_TOKEN_CHARS);
          fail('UNKNOWN_EXECUTABLE', start, { token });
        }
        fail('SHELL_METACHARACTER', i, { token: c });
      }
      if (/[&%$!^`;<>(){}?*]/.test(c)) {
        fail('SHELL_METACHARACTER', i, { token: c });
      }
      if (!ALLOWED_UNQUOTED.test(c)) {
        fail('SHELL_METACHARACTER', i, { token: c });
      }
      value += c;
      i += 1;
    }
    if (value.length === 0) {
      fail('SHELL_METACHARACTER', start);
    }
    if (value.length > LIMITS.MAX_FREE_TOKEN_CHARS) fail('TOKEN_TOO_LONG', start, { token: value.slice(0, 64) });
    tokens.push({ value, start, quoted: false });
  }

  return tokens;
}

function splitStages(tokens: Token[]): Token[][] {
  const stages: Token[][] = [];
  let current: Token[] = [];
  for (let idx = 0; idx < tokens.length; idx += 1) {
    const tok = tokens[idx];
    if (!tok.quoted && tok.value === '|') {
      if (current.length === 0) {
        const prev = tokens[idx - 1];
        if (prev && !prev.quoted && prev.value === '|') {
          fail('SHELL_METACHARACTER', tok.start, { token: '||' });
        }
        fail('EMPTY_STAGE', tok.start, { token: '|' });
      }
      stages.push(current);
      current = [];
      const next = tokens[idx + 1];
      if (next && !next.quoted && next.value === '|') {
        fail('SHELL_METACHARACTER', next.start, { token: '||' });
      }
      continue;
    }
    current.push(tok);
  }
  if (current.length === 0) {
    const last = tokens[tokens.length - 1];
    if (last && !last.quoted && last.value === '|') {
      fail('EMPTY_STAGE', last.start, { token: '|' });
    }
    fail('EMPTY_STAGE', 0);
  }
  stages.push(current);
  return stages;
}

function validateExecutable(token: Token): FreeCommandExecutable {
  const name = token.value;
  if (token.quoted) {
    fail('UNKNOWN_EXECUTABLE', token.start, { token: name });
  }
  if (name.includes('/') || name.includes('\\') || name.startsWith('.') || /^[A-Za-z]:/.test(name)) {
    fail('UNKNOWN_EXECUTABLE', token.start, { token: name });
  }
  // nquire is a discovered binary but internal to Search: it is not in this list.
  if (!(FREE_COMMAND_TOOLS as readonly string[]).includes(name)) {
    fail('UNKNOWN_EXECUTABLE', token.start, { token: name });
  }
  return name as FreeCommandExecutable;
}

function validateOptions(executable: FreeCommandExecutable, tokens: Token[]): void {
  const allow = new Set(FREE_COMMAND_OPTION_ALLOWLIST[executable]);
  for (let i = 0; i < tokens.length; i += 1) {
    const tok = tokens[i];
    const v = tok.value;
    if (!v.startsWith('-')) continue;
    const optName = v.includes('=') ? v.slice(0, v.indexOf('=')) : v;
    if (isAlwaysForbiddenOption(optName) || isAlwaysForbiddenOption(v)) {
      fail('FORBIDDEN_OPTION', tok.start, { token: v, executable, option: optName });
    }
    if (!allow.has(optName) && !allow.has(v)) {
      fail('FORBIDDEN_OPTION', tok.start, { token: v, executable, option: optName });
    }
    const noValue = new Set([
      '-spell', '-translate', '-component', '-dbs', '-fields', '-links',
      '-raw', '-forward', '-revcomp', '-extend', '-showgaps', '-express', '-immediate',
      '-related', '-cited', '-cites', '-complete',
      '-tab', '-fasta', '-revcomp', '-outline', '-synopsis', '-contour', '-num', '-len',
      '-upper', '-lower', '-title', '-year', '-month', '-date', '-author', '-initials',
      '-doi', '-trim',
    ]);
    if (!v.includes('=') && !noValue.has(optName)) {
      const next = tokens[i + 1];
      if (!next || next.value.startsWith('-')) {
        fail('MISSING_OPTION_VALUE', tok.start, { token: v, executable, option: optName });
      }
      i += 1; // consume value
    }
  }
}

export interface ParseFreeCommandOptions {
  resolveDisplayPath?: (tool: BinaryName) => { displayPath?: string; source?: 'configuredPath' | 'configuredDirectory' | 'edirectHome' | 'path' } | undefined;
}

export function parseFreeCommand(text: string, options: ParseFreeCommandOptions = {}): FreeCommandPreview {
  if (text.trim().length === 0) fail('EMPTY_STAGE', 0);

  const tokens = tokenizeFreeCommand(text);
  const stageTokens = splitStages(tokens);
  if (stageTokens.length > LIMITS.MAX_FREE_STAGES) {
    fail('TOO_MANY_STAGES', tokens[tokens.length - 1]?.start ?? 0);
  }

  const stages: FreeCommandStage[] = stageTokens.map((toks) => {
    if (toks.length > LIMITS.MAX_FREE_TOKENS_PER_STAGE) {
      fail('TOO_MANY_TOKENS', toks[LIMITS.MAX_FREE_TOKENS_PER_STAGE]?.start ?? toks[toks.length - 1].start);
    }
    const exeTok = toks[0];
    const tool = validateExecutable(exeTok);
    const argTokens = toks.slice(1);
    validateOptions(tool, argTokens);
    const argv = toks.map((t) => t.value);
    const resolved = options.resolveDisplayPath?.(tool);
    const stage: FreeCommandStage = {
      tool,
      argv,
      ...(resolved?.displayPath ? { displayPath: resolved.displayPath } : {}),
      ...(resolved?.source ? { source: resolved.source } : {}),
    };
    return stage;
  });

  const display = stages.map((s) => s.argv.map(quoteForDisplay).join(' ')).join(' | ');
  if (display.length > LIMITS.MAX_FREE_PREVIEW_CHARS) {
    fail('MAX_LENGTH_EXCEEDED', 0);
  }

  const warnings: string[] = [];
  if (stages.some((s) => s.tool === 'xtract')) {
    warnings.push('xtract output will be treated as raw text');
  }
  const hasHistoryStage = stages.some((s) => {
    if (s.tool === 'epost') return true;
    return false;
  });
  if (!hasHistoryStage) {
    warnings.push('pipeline has no history stage');
  }

  return { stages, display, warnings };
}

function quoteForDisplay(arg: string): string {
  if (arg.length === 0) return "''";
  if (/^[A-Za-z0-9_.,:/=+\-@#[\]*]+$/.test(arg)) return arg;
  return `"${arg.replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"`;
}

export function assertSafeFreeCommandText(text: string): void {
  parseFreeCommand(text);
}
