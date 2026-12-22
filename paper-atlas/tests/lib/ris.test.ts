import { describe, expect, it } from 'vitest'
import { parseRis, writeRis } from '../../src/lib/ris.ts'
import { TYPES, article, empty } from './fixtures.ts'

describe('parseRis', () => {
  it('reads aliases, BOM, CRLF and wrapped lines', () => {
    const text = '\uFEFFTY  - JOUR\r\nT1  - Title\r\nA1  - Silva, Ana\r\nA1  - Souza, Bia\r\nJF  - Journal\r\nY1  - 2019/05/01\r\n' +
      'N2  - Long\r\nabstract\r\nKW  - a\r\nKW  - b\r\nSP  - 1\r\nEP  - 9\r\nUR  - https://doi.org/10.1000/Q\r\nER  - \r\n'
    const { articles, errors } = parseRis(text)
    expect(errors).toEqual([])
    expect(articles[0]).toMatchObject({
      title: 'Title',
      authors: [{ first: 'Ana', last: 'Silva' }, { first: 'Bia', last: 'Souza' }],
      journal: 'Journal',
      year: 2019,
      abstract: 'Long abstract',
      keywords: ['a', 'b'],
      pages: '1-9',
      doi: '10.1000/q',
    })
  })

  it('keeps good records and reports bad ones', () => {
    const { articles, errors } = parseRis('TY  - JOUR\nER  - \nTY  - BOOK\nBT  - Book\nER  -\n')
    expect(articles.map((a) => a.title)).toEqual(['Book'])
    expect(errors).toHaveLength(1)
    expect(parseRis('junk').errors).toHaveLength(1)
  })
})

describe('writeRis', () => {
  it.each(TYPES)('round trips %s', (type) => {
    const original = article({
      type,
      authors: [{ first: 'Martin', last: 'King Jr.' }, { first: '', last: 'University of X, Lab' }],
    })
    expect(parseRis(writeRis([original]))).toEqual({ articles: [original], errors: [] })
  })

  it('round trips empty records', () => {
    expect(parseRis(writeRis([empty, empty])).articles).toEqual([empty, empty])
  })
})
