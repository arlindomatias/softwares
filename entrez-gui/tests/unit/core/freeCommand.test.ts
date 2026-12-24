import { describe, it, expect } from 'vitest';
import { assertSafeFreeCommandText, FreeCommandValidationError } from '../../../src/core/freeCommand/validate';

describe('assertSafeFreeCommandText', () => {
  it('accepts a simple allowlisted command', () => {
    expect(() => assertSafeFreeCommandText('esearch -db pubmed -query cancer')).not.toThrow();
  });

  it('rejects shell metacharacters', () => {
    expect(() => assertSafeFreeCommandText('esearch -db pubmed; rm -rf /')).toThrow(FreeCommandValidationError);
    expect(() => assertSafeFreeCommandText('esearch -db pubmed && whoami')).toThrow(FreeCommandValidationError);
    expect(() => assertSafeFreeCommandText('esearch -db pubmed | cat $(whoami)')).toThrow(FreeCommandValidationError);
  });

  it('rejects newlines and NUL', () => {
    expect(() => assertSafeFreeCommandText('esearch -db pubmed\nwhoami')).toThrow(FreeCommandValidationError);
    expect(() => assertSafeFreeCommandText('esearch -db pubmed\0whoami')).toThrow(FreeCommandValidationError);
  });

  it('rejects unknown executable', () => {
    expect(() => assertSafeFreeCommandText('bash -lc whoami')).toThrow(FreeCommandValidationError);
  });
});
