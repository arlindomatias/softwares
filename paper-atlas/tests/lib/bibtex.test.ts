import { describe, expect, it } from 'vitest'
import { parseBibtex, writeBibtex } from '../../src/lib/bibtex.ts'
import { TYPES, article, empty } from './fixtures.ts'

describe('parseBibtex', () => {
  it('reads strings, concatenation, macros, accents and names', () => {
    const { articles, errors } = parseBibtex(String.raw`
      Free text with an email a@b.org
      @comment{ @article{no, title={No}} }
      @string{jn = "Journal of " # {Things}}
      @Article{k1,
        author = {Jos{\'e} da Silva and {Barnes and Noble} and Ludwig van Beethoven and M{\"u}ller, Jr., Hans and others},
        title = "The {DNA} of \c{c} and \'{\i} \& {\ss}" ,
        journal = jn # ", part " # 2,
        month = jan, year = 2020, pages = {10 -- 20},
        keywords = {a, b},
        doi = {https://doi.org/10.1000/A\_B},
      }`)
    expect(errors).toEqual([])
    expect(articles).toHaveLength(1)
    expect(articles[0]).toMatchObject({
      title: 'The DNA of ç and í & ß',
      journal: 'Journal of Things, part 2',
      year: 2020,
      pages: '10-20',
      keywords: ['a', 'b'],
      doi: '10.1000/a_b',
      authors: [
        { first: 'José', last: 'da Silva' },
        { first: '', last: 'Barnes and Noble' },
        { first: 'Ludwig', last: 'van Beethoven' },
        { first: 'Hans', last: 'Müller Jr.' },
      ],
    })
  })

  it('keeps good entries around bad ones', () => {
    const { articles, errors } = parseBibtex(`
@article{a, title={A}}
@article{bad, title={unclosed, year={2000}
}
@article{bad2, title }
@book(b, title={B})
@misc{c, title={C}, eprint={2101.1}}
@article{d, year={2000}}`)
    expect(articles.map((a) => [a.title, a.type])).toEqual([['A', 'article'], ['B', 'book'], ['C', 'preprint']])
    expect(errors).toHaveLength(3)
  })

  it('reports a file without entries', () => expect(parseBibtex('hello').errors).toHaveLength(1))
})

describe('writeBibtex', () => {
  it.each(TYPES)('round trips %s', (type) => {
    const original = article({
      type,
      title: 'A & B: 50% of $x_1 # {y} ~ ^ \\ -- é',
      authors: [
        { first: 'Martin', last: 'King Jr.' },
        { first: '', last: 'World Health Organization' },
        { first: 'João', last: 'de Souza' },
      ],
      abstract: 'One.\n\nTwo.',
      keywords: ['a, b', 'c'],
    })
    expect(parseBibtex(writeBibtex([original]))).toEqual({ articles: [original], errors: [] })
  })

  it('round trips an empty record and keeps keys unique', () => {
    const text = writeBibtex([empty, empty, empty])
    expect(text).toContain('{titulo,')
    expect(text).toContain('{titulob,')
    expect(text).toContain('{tituloc,')
    expect(parseBibtex(text).articles).toEqual([empty, empty, empty])
  })
})
