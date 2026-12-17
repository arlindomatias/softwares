import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { parseFreeCommand, FreeCommandValidationError, assertSafeFreeCommandText, tokenizeFreeCommand } from '../../../src/core/freeCommand/parser';
import { createRouteTable } from '../../../src/main/routes';
import { handleMessage } from '../../../src/main/ipc';
import { IPC_REQUEST_CHANNELS } from '../../../src/shared/ipc';
import type { IpcRequest } from '../../../src/shared/errors';

function decodeInjectionFixtureLine(line: string): string {
  return line.replace(/\{\{NL\}\}/g, '\n').replace(/\{\{NUL\}\}/g, '\0');
}

function loadInjectionCorpus(): string[] {
  const raw = readFileSync('tests/fixtures/core/free-command.injection.txt', 'utf8');
  return raw
    .split('\n')
    .map((l) => l.replace(/\r$/, ''))
    .filter((l) => l.length > 0 && !l.startsWith('#'))
    .map(decodeInjectionFixtureLine);
}

function expectFreeCommandError(input: string): FreeCommandValidationError {
  let caught: unknown;
  try {
    parseFreeCommand(input);
  } catch (e) {
    caught = e;
  }
  expect(caught, `expected FreeCommandValidationError for: ${JSON.stringify(input)}`).toBeInstanceOf(FreeCommandValidationError);
  return caught as FreeCommandValidationError;
}

describe('FREE-03 injection corpus (fixture)', () => {
  it('rejects every fixture vector with FreeCommandValidationError and positional details', () => {
    const vectors = loadInjectionCorpus();
    // Acceptance requires coverage for: pipes in quotes, ;, &&, redirection (> or <), command substitution ($(...) / backticks),
    // unknown executable, absolute path (/usr/bin/esearch), relative path (./esearch), horizontal newline-in-doublequote vector,
    // literal newline / NUL vector representation, and forbidden xtract file flags (-input, -output, -save, -transform, -split-by-*,
    // -script, -exec, URL flag).
    expect(vectors.length).toBeGreaterThanOrEqual(22);

    for (const v of vectors) {
      const err = expectFreeCommandError(v);
      expect(typeof err.reason).toBe('string');
      expect(err.reason.length).toBeGreaterThan(0);
      expect(typeof err.position).toBe('number');
      expect(err.position).toBeGreaterThanOrEqual(0);
      expect(typeof err.details.column).toBe('number');
      expect(err.details.column).toBe(err.position + 1);
      expect(err.details.column).toBeGreaterThanOrEqual(1);
      expect(err.details.reason).toBe(err.reason);

      // also rejected by assertSafeFreeCommandText
      expect(() => assertSafeFreeCommandText(v)).toThrow(FreeCommandValidationError);
    }
  });

  it('covers required categories with explicit reason/position/column assertions', () => {
    const cases: Array<{ name: string; input: string; reason: string; position: number; column: number; option?: string; token?: string }> = [
      { name: 'pipes in quotes', input: 'esearch -db pubmed -query "a | b"', reason: 'SHELL_METACHARACTER', position: 29, column: 30, token: '|' },
      { name: 'semicolon', input: 'esearch -db pubmed -query a; echo hi', reason: 'SHELL_METACHARACTER', position: 27, column: 28, token: ';' },
      { name: '&&', input: 'esearch -db pubmed -query a && efetch -format xml', reason: 'SHELL_METACHARACTER', position: 28, column: 29, token: '&' },
      { name: 'redirection >', input: 'esearch -db pubmed -query a > out.txt', reason: 'SHELL_METACHARACTER', position: 28, column: 29, token: '>' },
      { name: 'redirection <', input: 'efetch -db pubmed < ids.txt', reason: 'SHELL_METACHARACTER', position: 18, column: 19, token: '<' },
      { name: 'command substitution $(...)', input: 'esearch -db pubmed -query $(whoami)', reason: 'SHELL_METACHARACTER', position: 26, column: 27, token: '$' },
      { name: 'backticks', input: 'esearch -db pubmed -query `whoami`', reason: 'SHELL_METACHARACTER', position: 26, column: 27, token: '`' },
      { name: 'unknown executable', input: 'curl https://example.com', reason: 'UNKNOWN_EXECUTABLE', position: 0, column: 1, token: 'curl' },
      { name: 'absolute path', input: '/usr/bin/esearch -db pubmed -query a', reason: 'UNKNOWN_EXECUTABLE', position: 0, column: 1, token: '/usr/bin/esearch' },
      { name: 'relative path', input: './esearch -db pubmed -query a', reason: 'UNKNOWN_EXECUTABLE', position: 0, column: 1, token: './esearch' },
      { name: 'horizontal newline in double quote', input: 'esearch -db pubmed -query "line1\nline2"', reason: 'NEWLINE_NOT_ALLOWED', position: 32, column: 33, token: '\\n' },
      { name: 'literal newline', input: 'esearch -db pubmed\nwhoami', reason: 'NEWLINE_NOT_ALLOWED', position: 18, column: 19, token: '\\n' },
      { name: 'literal NUL', input: 'esearch -db pubmed\0whoami', reason: 'NEWLINE_NOT_ALLOWED', position: 18, column: 19, token: '\\0' },
      { name: 'forbidden xtract -input', input: 'xtract -input foo.xml', reason: 'FORBIDDEN_OPTION', position: 7, column: 8, option: '-input', token: '-input' },
      { name: 'forbidden xtract -output', input: 'xtract -pattern PubmedArticle -output out.txt', reason: 'FORBIDDEN_OPTION', position: 30, column: 31, option: '-output', token: '-output' },
      { name: 'forbidden xtract -save', input: 'xtract -pattern PubmedArticle -save out.txt', reason: 'FORBIDDEN_OPTION', position: 30, column: 31, option: '-save', token: '-save' },
      { name: 'forbidden xtract -transform', input: 'xtract -pattern PubmedArticle -transform foo.xsl', reason: 'FORBIDDEN_OPTION', position: 30, column: 31, option: '-transform', token: '-transform' },
      { name: 'forbidden xtract -split-by-*', input: 'xtract -pattern PubmedArticle -split-by-tag foo', reason: 'FORBIDDEN_OPTION', position: 30, column: 31, option: '-split-by-tag', token: '-split-by-tag' },
      { name: 'forbidden xtract -script', input: 'xtract -pattern PubmedArticle -script foo.txt', reason: 'FORBIDDEN_OPTION', position: 30, column: 31, option: '-script', token: '-script' },
      { name: 'forbidden xtract -exec', input: 'xtract -pattern PubmedArticle -exec foo', reason: 'FORBIDDEN_OPTION', position: 30, column: 31, option: '-exec', token: '-exec' },
      { name: 'forbidden URL flag -url', input: 'efetch -url https://example.com', reason: 'FORBIDDEN_OPTION', position: 7, column: 8, option: '-url', token: '-url' },
      { name: 'forbidden URL flag -urlopen', input: 'xtract -pattern PubmedArticle -urlopen https://example.com', reason: 'FORBIDDEN_OPTION', position: 30, column: 31, option: '-urlopen', token: '-urlopen' },
      { name: 'forbidden URL flag -https style', input: 'efetch -https://example.com', reason: 'FORBIDDEN_OPTION', position: 7, column: 8, option: '-https://example.com', token: '-https://example.com' },
    ];

    for (const c of cases) {
      const err = expectFreeCommandError(c.input);
      expect(err.reason, c.name).toBe(c.reason);
      expect(err.position, `${c.name} position`).toBe(c.position);
      expect(err.details.column, `${c.name} column`).toBe(c.column);
      if (c.option !== undefined) {
        expect(err.details.option, `${c.name} option`).toBe(c.option);
      }
      if (c.token !== undefined) {
        expect(err.details.token, `${c.name} token`).toBe(c.token);
      }
    }
  });
});

describe('FREE-04 lexer quoting and escapes', () => {
  it('groups tokens with double quotes', () => {
    const preview = parseFreeCommand('esearch -db pubmed -query "breast cancer"');
    expect(preview.stages[0].argv).toEqual(['esearch', '-db', 'pubmed', '-query', 'breast cancer']);
  });

  it('groups tokens with single quotes', () => {
    const preview = parseFreeCommand("esearch -db pubmed -query 'breast cancer'");
    expect(preview.stages[0].argv).toEqual(['esearch', '-db', 'pubmed', '-query', 'breast cancer']);
  });

  it('handles escaped quote and escaped backslash in double quotes', () => {
    const preview = parseFreeCommand('esearch -db pubmed -query "say \\"hi\\" and \\\\path"');
    expect(preview.stages[0].argv).toEqual(['esearch', '-db', 'pubmed', '-query', 'say "hi" and \\path']);
  });

  it('rejects backslash escape in single quotes', () => {
    const err = expectFreeCommandError("esearch -db pubmed -query 'bad\\n'");
    expect(err.reason).toBe('SHELL_METACHARACTER');
    expect(err.position).toBe(30);
    expect(err.details.column).toBe(31);
    expect(err.details.token).toBe('\\');
  });

  it('rejects backslash in bare tokens', () => {
    const err = expectFreeCommandError('esearch -db pubmed -query bad\\n');
    expect(err.reason).toBe('SHELL_METACHARACTER');
    expect(err.position).toBe(29);
    expect(err.details.column).toBe(30);
    expect(err.details.token).toBe('\\');
  });

  it('rejects unbalanced double quote with positional details', () => {
    const input = 'esearch -db pubmed -query "unterminated';
    const err = expectFreeCommandError(input);
    expect(err.reason).toBe('UNBALANCED_QUOTE');
    expect(err.position).toBe(26);
    expect(err.details.column).toBe(27);
    expect(err.details.token).toBe('"');
  });

  it('rejects unbalanced single quote with positional details', () => {
    const input = "esearch -db pubmed -query 'unterminated";
    const err = expectFreeCommandError(input);
    expect(err.reason).toBe('UNBALANCED_QUOTE');
    expect(err.position).toBe(26);
    expect(err.details.column).toBe(27);
    expect(err.details.token).toBe("'");
  });

  it('tokenizeFreeCommand returns quoted token positions', () => {
    const tokens = tokenizeFreeCommand('esearch -db "pub med"');
    expect(tokens.map((t) => ({ value: t.value, start: t.start, quoted: t.quoted }))).toEqual([
      { value: 'esearch', start: 0, quoted: false },
      { value: '-db', start: 8, quoted: false },
      { value: 'pub med', start: 12, quoted: true },
    ]);
  });
});

describe('FREE-05 grammar limits', () => {
  it('rejects input longer than 4096 chars', () => {
    const input = 'esearch -db pubmed -query ' + 'a'.repeat(5000);
    const err = expectFreeCommandError(input);
    expect(err.reason).toBe('MAX_LENGTH_EXCEEDED');
    expect(err.position).toBe(4096);
    expect(err.details.column).toBe(4097);
  });

  it('rejects more than 8 stages', () => {
    const input = Array(9).fill('esearch -db pubmed -query a').join(' | ');
    const err = expectFreeCommandError(input);
    expect(err.reason).toBe('TOO_MANY_STAGES');
    expect(err.position).toBeGreaterThanOrEqual(0);
    expect(err.details.column).toBe(err.position + 1);
  });

  it('rejects more than 64 tokens per stage', () => {
    const args = Array.from({ length: 65 }, (_, i) => `tok${i}`);
    const input = `esearch ${args.join(' ')}`;
    const err = expectFreeCommandError(input);
    expect(err.reason).toBe('TOO_MANY_TOKENS');
    expect(err.position).toBeGreaterThan(0);
    expect(err.details.column).toBe(err.position + 1);
  });

  it('rejects token longer than 512 chars', () => {
    const longToken = 'a'.repeat(513);
    const input = `esearch -db pubmed -query ${longToken}`;
    const err = expectFreeCommandError(input);
    expect(err.reason).toBe('TOKEN_TOO_LONG');
    expect(err.position).toBe(26);
    expect(err.details.column).toBe(27);
  });
});

describe('FREE-06 option allowlist', () => {
  it('rejects every always-forbidden option with FORBIDDEN_OPTION reason and option detail', () => {
    const forbidden = [
      'xtract -input foo.xml',
      'xtract -pattern PubmedArticle -transform foo.xsl',
      'xtract -pattern PubmedArticle -output out.txt',
      'xtract -pattern PubmedArticle -save out.txt',
      'xtract -pattern PubmedArticle -split-by-x foo',
      'xtract -pattern PubmedArticle -script foo.txt',
      'xtract -pattern PubmedArticle -exec foo',
      'esearch -url https://example.com',
      'efetch -urlopen https://example.com',
      'esummary -https://example.com',
      'elink -http://example.com',
    ];

    for (const input of forbidden) {
      const err = expectFreeCommandError(input);
      expect(err.reason, input).toBe('FORBIDDEN_OPTION');
      expect(typeof err.details.option, input).toBe('string');
      expect((err.details.option ?? '').length, input).toBeGreaterThan(0);
      expect(err.position, input).toBeGreaterThan(0);
      expect(err.details.column, input).toBe(err.position + 1);
    }
  });

  it('rejects options outside per-tool allowlist', () => {
    const err1 = expectFreeCommandError('elinks -retmax 10');
    expect(err1.reason).toBe('FORBIDDEN_OPTION');
    expect(err1.details.option).toBe('-retmax');
    expect(err1.details.executable).toBe('elinks');

    const err2 = expectFreeCommandError('xtract -db pubmed');
    expect(err2.reason).toBe('FORBIDDEN_OPTION');
    expect(err2.details.option).toBe('-db');
    expect(err2.details.executable).toBe('xtract');
  });
});

describe('FREE-01/10 positional errors and handler-level normalization', () => {
  it('unknown/path/drive/quoted/env-ref vectors fail with positional details', () => {
    const cases: Array<{ input: string; reason: string; token?: string }> = [
      { input: 'curl https://example.com', reason: 'UNKNOWN_EXECUTABLE', token: 'curl' },
      { input: '/usr/bin/esearch -db pubmed', reason: 'UNKNOWN_EXECUTABLE', token: '/usr/bin/esearch' },
      { input: './esearch -db pubmed', reason: 'UNKNOWN_EXECUTABLE', token: './esearch' },
      { input: 'C:\\esearch.exe -db pubmed', reason: 'UNKNOWN_EXECUTABLE', token: 'C:\\esearch.exe' },
      { input: '"esearch" -db pubmed', reason: 'UNKNOWN_EXECUTABLE', token: 'esearch' },
      { input: 'esearch -db pubmed -query $HOME', reason: 'SHELL_METACHARACTER', token: '$' },
    ];

    for (const c of cases) {
      const err = expectFreeCommandError(c.input);
      expect(err.reason, c.input).toBe(c.reason);
      expect(typeof err.position, c.input).toBe('number');
      expect(err.position, c.input).toBeGreaterThanOrEqual(0);
      expect(err.details.column, c.input).toBe(err.position + 1);
      if (c.token !== undefined) {
        expect(err.details.token, c.input).toBe(c.token);
      }
    }
  });

  it('maps FreeCommandValidationError to normalized IPC errors at handler level', async () => {
    const routes = createRouteTable();
    // no handlers registered for free routes; we only need parse/normalize path via handleMessage by registering a handler that throws
    // But easier: use real route table and register a minimal handler that calls parseFreeCommand.
    routes.set(IPC_REQUEST_CHANNELS.FREE_PREVIEW, {
      channel: IPC_REQUEST_CHANNELS.FREE_PREVIEW,
      schema: routes.get(IPC_REQUEST_CHANNELS.FREE_PREVIEW)!.schema,
      handler: async (payload) => parseFreeCommand((payload as { text: string }).text),
    });

    const makeReq = (text: string): IpcRequest<{ text: string }> => ({ apiVersion: 1, requestId: 'req_free_map1', payload: { text } });

    const unknown = await handleMessage(IPC_REQUEST_CHANNELS.FREE_PREVIEW, makeReq('curl https://example.com'), routes);
    expect(unknown.ok).toBe(false);
    if (!unknown.ok) {
      expect(unknown.error.code).toBe('FORBIDDEN_EXECUTABLE');
      expect(unknown.error.stage).toBe('validation');
      expect(unknown.error.retryable).toBe(false);
      expect(unknown.error.correlationId).toBe('req_free_map1');
      expect(unknown.error.details).toMatchObject({ reason: 'UNKNOWN_EXECUTABLE', position: 0, column: 1, token: 'curl' });
    }

    const badOption = await handleMessage(IPC_REQUEST_CHANNELS.FREE_PREVIEW, makeReq('xtract -input foo.xml'), routes);
    expect(badOption.ok).toBe(false);
    if (!badOption.ok) {
      expect(badOption.error.code).toBe('FORBIDDEN_OPTION');
      expect(badOption.error.details).toMatchObject({ reason: 'FORBIDDEN_OPTION', option: '-input', column: 8, position: 7 });
    }

    const metachar = await handleMessage(IPC_REQUEST_CHANNELS.FREE_PREVIEW, makeReq('esearch -db pubmed -query a; echo hi'), routes);
    expect(metachar.ok).toBe(false);
    if (!metachar.ok) {
      expect(metachar.error.code).toBe('INVALID_FREE_COMMAND');
      expect(metachar.error.details).toMatchObject({ reason: 'SHELL_METACHARACTER', token: ';', position: 27, column: 28 });
    }
  });
});
