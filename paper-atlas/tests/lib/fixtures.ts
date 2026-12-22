import type { ArticleData, ArticleType } from '../../src/lib/types.ts'

export const TYPES: ArticleType[] = ['article', 'book', 'chapter', 'conference', 'thesis', 'preprint', 'other']

export function article(overrides: Partial<ArticleData> = {}): ArticleData {
  return {
    type: 'article',
    title: 'Um título',
    authors: [{ first: 'João A.', last: 'Silva' }, { first: 'Maria', last: 'Souza' }],
    journal: 'Revista',
    year: 2021,
    volume: '1',
    issue: '2',
    pages: '3-4',
    publisher: 'Editora',
    doi: '10.1000/xyz_1',
    url: 'https://example.org/a_b?x=1&y=%20',
    abstract: 'First paragraph.',
    keywords: ['câncer', 'RNA-seq'],
    ...overrides,
  }
}

export const empty = article({
  authors: [], journal: '', year: null, volume: '', issue: '', pages: '', publisher: '',
  doi: null, url: '', abstract: '', keywords: [],
})
