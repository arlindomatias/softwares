import { describe, expect, it } from 'vitest'
import { crossrefToArticle, jatsToText } from '../../src/lib/crossref.ts'

describe('jatsToText', () => {
  it('keeps paragraphs and decodes entities', () => {
    const xml = `<jats:title>Abstract</jats:title>
      <jats:p>H<jats:sub>2</jats:sub>O at p &lt; 0.05 &amp; <jats:italic>in vivo</jats:italic> &#x3B1;.</jats:p>
      <jats:sec><jats:title>Methods</jats:title><jats:p>Two
      lines.</jats:p></jats:sec>`
    expect(jatsToText(xml)).toBe('H2O at p < 0.05 & in vivo α.\n\nMethods\n\nTwo lines.')
  })
})

describe('crossrefToArticle', () => {
  it('maps a work', () => {
    expect(
      crossrefToArticle({
        type: 'journal-article',
        title: ['The <i>BRCA1</i> gene &amp; risk'],
        author: [{ given: 'Ana', family: 'Silva' }, { name: 'The Consortium' }],
        'container-title': ['Nature'],
        published: { 'date-parts': [[2020, 3]] },
        volume: '5',
        'journal-issue': { issue: '7' },
        'article-number': 'e123',
        publisher: 'Springer',
        DOI: '10.1000/ABC',
        URL: 'https://doi.org/10.1000/abc',
        subject: ['Oncology'],
      }),
    ).toEqual({
      type: 'article',
      title: 'The BRCA1 gene & risk',
      authors: [{ first: 'Ana', last: 'Silva' }, { first: '', last: 'The Consortium' }],
      journal: 'Nature',
      year: 2020,
      volume: '5',
      issue: '7',
      pages: 'e123',
      publisher: 'Springer',
      doi: '10.1000/abc',
      url: 'https://doi.org/10.1000/abc',
      abstract: '',
      keywords: ['Oncology'],
    })
  })

  it.each([
    ['book', 'book'], ['book-chapter', 'chapter'], ['proceedings-article', 'conference'],
    ['dissertation', 'thesis'], ['posted-content', 'preprint'], ['dataset', 'other'],
  ])('type %s', (type, expected) => expect(crossrefToArticle({ type }).type).toBe(expected))

  it('survives an empty message', () => {
    expect(crossrefToArticle({})).toMatchObject({ title: '', year: null, doi: null, authors: [], pages: '' })
  })
})
