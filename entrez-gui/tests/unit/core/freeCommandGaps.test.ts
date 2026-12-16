import { describe, it, expect } from 'vitest';
import { parseFreeCommand, FreeCommandValidationError } from '../../../src/core/freeCommand/parser';

describe('Free Command gaps', () => {
  it('rejects executable allowlist attacks', () => {
    const bad = ['C:\\esearch -db pubmed -query a', '/usr/bin/esearch -db pubmed -query a', './esearch -db pubmed -query a', '"esearch" -db pubmed -query a', 'ESARCH -db pubmed -query a'];
    for (const cmd of bad) {
      expect(() => parseFreeCommand(cmd)).toThrow();
    }
  });

  it('rejects pipe grammar attacks', () => {
    for (const cmd of ['esearch -db pubmed -query a || efetch -format xml', 'esearch -db pubmed -query a && efetch -format xml', '| esearch -db pubmed -query a', 'esearch -db pubmed -query a |', 'esearch -db pubmed -query a | | efetch -format xml']) {
      expect(() => parseFreeCommand(cmd)).toThrow();
    }
  });

  it('rejects metacharacters with positional reason/code', () => {
    const bad = ['esearch -db pubmed -query a; echo hi', 'esearch -db pubmed -query a > out.txt', 'esearch -db pubmed -query $(whoami)', 'esearch -db pubmed -query `whoami`'];
    for (const cmd of bad) {
      try {
        parseFreeCommand(cmd);
        throw new Error('should have failed');
      } catch (e) {
        const err = e as FreeCommandValidationError;
        expect(err.reason).toBeTruthy();
        expect(typeof err.position).toBe('number');
        expect(typeof err.details.column).toBe('number');
      }
    }
  });

  it('accepts quoted star for xtract and rejects unquoted glob', () => {
    expect(() => parseFreeCommand('esearch -db pubmed -query cancer | xtract -pattern PubmedArticle -element "*"')).not.toThrow();
    expect(() => parseFreeCommand('esearch -db pubmed -query cancer | xtract -pattern PubmedArticle -element *')).toThrow();
  });

  it('enforces limits and missing option value', () => {
    expect(() => parseFreeCommand('esearch -db')).toThrow();
    const long = 'esearch -db pubmed -query ' + 'a'.repeat(5000);
    expect(() => parseFreeCommand(long)).toThrow();
  });

  it('returns positional error shape', () => {
    try {
      parseFreeCommand('esearch -db pubmed -query "unterminated');
      throw new Error('should fail');
    } catch (e) {
      const err = e as FreeCommandValidationError;
      expect(err.details.reason).toBe('UNBALANCED_QUOTE');
      expect(err.details.position).toBeGreaterThanOrEqual(0);
      expect(err.details.column).toBe(err.details.position + 1);
    }
  });

  it('warns on xtract raw text and no history stage', () => {
    const preview = parseFreeCommand('efetch -db pubmed -id 1 -format xml | xtract -pattern PubmedArticle -element PMID');
    expect(preview.warnings).toContain('xtract output will be treated as raw text');
    expect(preview.warnings).toContain('pipeline has no history stage');
  });
});
