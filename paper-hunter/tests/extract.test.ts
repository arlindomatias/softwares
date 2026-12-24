import { readFileSync } from 'node:fs'
import { expect, test } from 'vitest'
import { extractArticles } from '../src/worker/extract.ts'

const articles = extractArticles(readFileSync(new URL('fixtures/articles.xml', import.meta.url), 'utf8'))

test('reads a complete record', () => {
  expect(articles[0]).toEqual({
    pmid: 101,
    doi: '10.1000/one',
    title: 'Effect of L. reuteri on ILβ when p < 0.05.',
    journal: 'Gut & health',
    authors: ['Silva A', 'Study Group'],
    published: '2026-12-04',
    added: '2026-12-05T04:07',
    abstract: [
      { label: 'BACKGROUND', text: 'First part.' },
      { label: 'RESULTS', text: 'Second part.' },
    ],
    types: ['Journal Article', 'Retracted Publication'],
    notices: [{ type: 'RetractionIn', pmid: 999 }],
  })
})

test('keeps missing fields empty and partial dates partial', () => {
  expect(articles[1]).toMatchObject({ pmid: 102, doi: null, authors: [], abstract: [], published: '2026-04', added: '2026-12-06T00:00' })
  expect(articles[2]!.published).toBe('2026 Nov-Dec')
})
