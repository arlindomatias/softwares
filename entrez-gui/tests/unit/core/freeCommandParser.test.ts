import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { parseFreeCommand, FreeCommandValidationError, assertSafeFreeCommandText, FREE_COMMAND_OPTION_ALLOWLIST } from '../../../src/core/freeCommand/parser';
import { isBinaryName, isFreeCommandExecutable } from '../../../src/core/freeCommand/validate';
import { FREE_COMMAND_OPTIONS } from '../../../src/shared/free-command';

export function decodeInjectionFixtureLine(line: string): string {
  return line.replace(/\{\{NL\}\}/g, '\n').replace(/\{\{NUL\}\}/g, '\0');
}

export function loadInjectionCorpus(): string[] {
  const raw = readFileSync('tests/fixtures/core/free-command.injection.txt', 'utf8');
  return raw
    .split('\n')
    .map((l) => l.replace(/\r$/, ''))
    .filter((l) => l.length > 0 && !l.startsWith('#'))
    .map(decodeInjectionFixtureLine);
}

describe('parseFreeCommand', () => {
  it('parses a valid multi-stage pipeline', () => {
    const preview = parseFreeCommand('esearch -db pubmed -query cancer | efetch -format xml');
    expect(preview.stages).toHaveLength(2);
    expect(preview.stages[0].tool).toBe('esearch');
    expect(preview.stages[0].argv[0]).toBe('esearch');
    expect(preview.stages[1].tool).toBe('efetch');
    expect(preview.display).toContain('|');
  });

  it('supports quoted tokens and allows quoted * for xtract', () => {
    const preview = parseFreeCommand('efetch -db pubmed -id 1 -format xml | xtract -pattern PubmedArticle -element "*"');
    expect(preview.stages[1].argv).toContain('*');
  });

  it('rejects unknown executable', () => {
    expect(() => parseFreeCommand('curl https://example.com')).toThrow(FreeCommandValidationError);
    try {
      parseFreeCommand('curl https://example.com');
    } catch (e) {
      const err = e as FreeCommandValidationError;
      expect(err.details.reason).toBe('UNKNOWN_EXECUTABLE');
      expect(err.details.column).toBe(1);
    }
  });

  it('rejects nquire as an executable in any stage (internal to Search)', () => {
    for (const text of ['nquire -url https://example.com esearch.fcgi', 'esearch -db pubmed -query a | nquire -url https://example.com', 'NQUIRE', 'nquire']) {
      try {
        parseFreeCommand(text);
        expect.unreachable(text);
      } catch (e) {
        if (!(e instanceof FreeCommandValidationError)) throw e;
        expect(e.details.reason, text).toBe('UNKNOWN_EXECUTABLE');
      }
    }
    expect(Object.keys(FREE_COMMAND_OPTION_ALLOWLIST)).not.toContain('nquire');
    expect(Object.keys(FREE_COMMAND_OPTIONS)).not.toContain('nquire');
    expect(isFreeCommandExecutable('nquire')).toBe(false);
    expect(isFreeCommandExecutable('esearch')).toBe(true);
    expect(isBinaryName('nquire')).toBe(true);
  });

  it('rejects forbidden options', () => {
    expect(() => parseFreeCommand('xtract -input foo.xml')).toThrow(FreeCommandValidationError);
    try {
      parseFreeCommand('xtract -input foo.xml');
    } catch (e) {
      const err = e as FreeCommandValidationError;
      expect(err.details.reason).toBe('FORBIDDEN_OPTION');
      expect(err.details.option).toBe('-input');
    }
  });

  it('rejects path/drive executable', () => {
    expect(() => parseFreeCommand('./esearch -db pubmed')).toThrow(FreeCommandValidationError);
  });

  it('rejects every injection corpus vector with positional details', () => {
    const vectors = loadInjectionCorpus();
    expect(vectors.length).toBeGreaterThanOrEqual(20);
    for (const v of vectors) {
      let caught: unknown;
      try {
        parseFreeCommand(v);
      } catch (e) {
        caught = e;
      }
      expect(caught, `should reject: ${JSON.stringify(v)}`).toBeInstanceOf(FreeCommandValidationError);
      const err = caught as FreeCommandValidationError;
      expect(typeof err.reason).toBe('string');
      expect(typeof err.position).toBe('number');
      expect(err.position).toBeGreaterThanOrEqual(0);
      expect(err.details.column).toBe(err.position + 1);
      expect(err.details.column).toBeGreaterThanOrEqual(1);

      let caught2: unknown;
      try {
        assertSafeFreeCommandText(v);
      } catch (e) {
        caught2 = e;
      }
      expect(caught2, `assertSafeFreeCommandText should reject: ${JSON.stringify(v)}`).toBeInstanceOf(FreeCommandValidationError);
    }
  });

  it('rejects too many stages', () => {
    const cmd = Array(9).fill('esearch -db pubmed -query a').join(' | ');
    expect(() => parseFreeCommand(cmd)).toThrow(FreeCommandValidationError);
  });
});
