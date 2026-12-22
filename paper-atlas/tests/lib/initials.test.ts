import { expect, test } from 'vitest'
import { formatCitations } from '../../src/lib/citations.ts'
import type { ArticleData } from '../../src/lib/types.ts'

const by = (first: string, last: string): ArticleData => ({
  type: 'article', title: 'T', authors: [{ first, last }], journal: 'J', year: 2020, volume: '', issue: '',
  pages: '', publisher: '', doi: null, url: '', abstract: '', keywords: [],
})

test('the initial E is not the particle "e"', () => {
  expect(formatCitations([by('David E.', 'Gordon')], 'apa')).toContain('Gordon, D. E. (2020)')
  expect(formatCitations([by('David E.', 'Gordon')], 'vancouver')).toContain('Gordon DE.')
})

test('particles give no initial', () => {
  expect(formatCitations([by('Rita de Cássia e', 'Barata')], 'apa')).toContain('Barata, R. C. (2020)')
})
