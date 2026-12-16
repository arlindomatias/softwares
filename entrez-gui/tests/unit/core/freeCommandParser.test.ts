import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { parseFreeCommand, FreeCommandValidationError } from '../../../src/core/freeCommand/parser';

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

  it('rejects every injection corpus vector', () => {
    // The file contains a literal newline case split across lines; handle it.
    const vectors: string[] = [];
    const rawLines = readFileSync('tests/fixtures/core/free-command.injection.txt', 'utf8').split('\n');
    let i = 0;
    while (i < rawLines.length) {
      const line = rawLines[i];
      if (line === '') { i++; continue; }
      if (line.includes('"line1') && !line.includes('"line1"') && rawLines[i + 1] === 'line2"') {
        vectors.push(line + '\n' + rawLines[i + 1]);
        i += 2;
        continue;
      }
      vectors.push(line);
      i++;
    }
    expect(vectors.length).toBeGreaterThanOrEqual(9);
    for (const v of vectors) {
      expect(() => parseFreeCommand(v), `should reject: ${JSON.stringify(v)}`).toThrow(FreeCommandValidationError);
    }
  });

  it('rejects too many stages', () => {
    const cmd = Array(9).fill('esearch -db pubmed -query a').join(' | ');
    expect(() => parseFreeCommand(cmd)).toThrow(FreeCommandValidationError);
  });
});
