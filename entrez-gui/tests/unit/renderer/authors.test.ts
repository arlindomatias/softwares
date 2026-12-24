import { describe, it, expect } from 'vitest';
import { authorsCellText, formatAuthors } from '../../../src/renderer/lib/authors';

describe('formatAuthors', () => {
  it('joins an array of authors', () => {
    expect(
      formatAuthors({
        Author: [
          { Name: 'Yao J', AuthType: 'Author', ClusterID: '' },
          { Name: 'Eyamie J', AuthType: 'Author', ClusterID: '' },
          { Name: 'Henderson SB', AuthType: 'Author', ClusterID: '' },
        ],
      }),
    ).toBe('Yao J, Eyamie J, Henderson SB');
  });

  it('accepts a single Author object', () => {
    expect(formatAuthors({ Author: { Name: 'Yao J', AuthType: 'Author' } })).toBe('Yao J');
  });

  it('returns null for unexpected shapes', () => {
    expect(formatAuthors('Yao J')).toBeNull();
    expect(formatAuthors(null)).toBeNull();
    expect(formatAuthors(['Yao J'])).toBeNull();
    expect(formatAuthors({})).toBeNull();
    expect(formatAuthors({ Author: [] })).toBeNull();
    expect(formatAuthors({ Author: [{ Name: 'A' }, { AuthType: 'Author' }] })).toBeNull();
    expect(formatAuthors({ Author: { Name: 7 } })).toBeNull();
    expect(formatAuthors({ Other: { Name: 'A' } })).toBeNull();
  });
});

describe('authorsCellText', () => {
  it('falls back to the default rendering', () => {
    expect(authorsCellText({ Other: 'x' })).toBe('{"Other":"x"}');
    expect(authorsCellText('Yao J')).toBe('Yao J');
    expect(authorsCellText(['A', 'B'])).toBe('A, B');
  });
});
