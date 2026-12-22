import { describe, expect, it } from 'vitest'
import { formatCitations } from '../../src/lib/citations.ts'
import { TYPES, article, empty } from './fixtures.ts'

const many = (n: number) => Array.from({ length: n }, (_, i) => ({ first: 'Ana', last: `Nome${i + 1}` }))

describe('formatCitations', () => {
  it('formats a journal article', () => {
    expect(formatCitations([article()], 'abnt')).toBe(
      'SILVA, João A.; SOUZA, Maria. Um título. Revista, v. 1, n. 2, p. 3-4, 2021. DOI: 10.1000/xyz_1.',
    )
    expect(formatCitations([article()], 'apa')).toBe(
      'Silva, J. A., & Souza, M. (2021). Um título. Revista, 1(2), 3-4. https://doi.org/10.1000/xyz_1',
    )
    expect(formatCitations([article()], 'vancouver')).toBe(
      'Silva JA, Souza M. Um título. Revista. 2021;1(2):3-4. doi:10.1000/xyz_1',
    )
  })

  it('shortens long author lists', () => {
    const a = article({ authors: many(22) })
    expect(formatCitations([a], 'abnt')).toMatch(/^NOME1, Ana et al\. Um título\./)
    expect(formatCitations([a], 'apa')).toContain('Nome19, A., . . . Nome22, A. (2021)')
    expect(formatCitations([a], 'vancouver')).toContain('Nome6 A, et al. Um título.')
    expect(formatCitations([article({ authors: many(3) })], 'abnt')).not.toContain('et al')
    expect(formatCitations([article({ authors: many(6) })], 'vancouver')).not.toContain('et al')
  })

  it('handles particles, suffixes and groups', () => {
    const a = article({
      authors: [
        { first: 'João', last: 'de Souza' },
        { first: 'Jean-Paul', last: 'Silva Júnior' },
        { first: 'Martin Luther', last: 'King Jr.' },
      ],
    })
    expect(formatCitations([a], 'abnt')).toMatch(/^SOUZA, João de; SILVA JÚNIOR, Jean-Paul; KING JR\., Martin Luther\./)
    expect(formatCitations([a], 'apa')).toMatch(/^de Souza, J\., Silva Júnior, J\.-P\., & King, M\. L\., Jr\. \(2021\)/)
    expect(formatCitations([a], 'vancouver')).toMatch(/^de Souza J, Silva Júnior JP, King ML Jr\./)
    const group = article({ authors: [{ first: '', last: 'World Health Organization' }] })
    expect(formatCitations([group], 'abnt')).toMatch(/^WORLD HEALTH ORGANIZATION\./)
    expect(formatCitations([group], 'apa')).toMatch(/^World Health Organization\. \(2021\)/)
  })

  it.each(TYPES)('leaves no stray punctuation for %s', (type) => {
    for (const style of ['abnt', 'apa', 'vancouver'] as const) {
      for (const a of [article({ type }), { ...empty, type }]) {
        const text = formatCitations([a], style).replace(/https?:\S+/g, '')
        expect(text).toMatch(/título/i)
        expect(text).not.toMatch(/\.\.|,,|, [.,]|\. [.,;:]|[;:,] *$|\(\)|\[\]|In:? *\.|null|undefined| {2}/)
      }
    }
  })

  it('formats an empty record', () => {
    expect(formatCitations([empty], 'abnt')).toBe('UM TÍTULO.')
    expect(formatCitations([empty], 'apa')).toBe('Um título. (n.d.).')
    expect(formatCitations([empty], 'vancouver')).toBe('Um título.')
  })

  it('numbers several Vancouver entries and delegates BibTeX', () => {
    expect(formatCitations([empty, empty], 'vancouver')).toBe('1. Um título.\n\n2. Um título.')
    expect(formatCitations([empty], 'bibtex')).toContain('@article{titulo,')
  })
})
