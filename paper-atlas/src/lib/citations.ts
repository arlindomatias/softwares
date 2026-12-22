import { writeBibtex } from './bibtex.ts'
import { splitSuffix } from './names.ts'
import type { ArticleData, Author, CitationStyle } from './types.ts'

const PARTICLES = /^([Dd][AEOaeo]|[Dd][AOao][Ss]|e)$/

function sentence(text: string): string {
  return !text || /[.?!]["”’]?$/.test(text) ? text : `${text}.`
}

function join(parts: string[], separator: string): string {
  return parts.filter(Boolean).join(separator)
}

function sentences(...parts: string[]): string {
  return join(parts.map(sentence), ' ')
}

function initials(first: string): string[] {
  return first
    .split(/[\s.]+/)
    .filter((word) => word && !PARTICLES.test(word))
    .map((word) => word.split('-').filter(Boolean).map((part) => [...part][0].toUpperCase()).join('-'))
}

function abntName({ first, last }: Author): string {
  if (!first) return last.toUpperCase()
  const words = last.split(' ')
  const particles: string[] = []
  while (words.length > 1 && /^(de|da|do|das|dos)$/.test(words[0])) particles.push(words.shift()!)
  return `${words.join(' ').toUpperCase()}, ${join([first, ...particles], ' ')}`
}

function abntAuthors(authors: Author[]): string {
  if (authors.length > 3) return `${abntName(authors[0])} et al.`
  return authors.map(abntName).join('; ')
}

/** Entry by title: the first word, plus a leading article, goes in capitals. */
function abntTitleEntry(title: string): string {
  return title.replace(/^((?:(?:o|a|os|as|um|uma|the|an)\s+)?\S+)/i, (word) => word.toUpperCase())
}

function abnt(a: ArticleData): string {
  const authors = abntAuthors(a.authors)
  const title = authors ? a.title : abntTitleEntry(a.title)
  const year = a.year === null ? '' : String(a.year)
  const pages = a.pages && `p. ${a.pages}`
  let body: string[]
  if (a.type === 'article') {
    body = [join([a.journal, a.volume && `v. ${a.volume}`, a.issue && `n. ${a.issue}`, pages, year], ', ')]
  } else if (a.type === 'chapter' || a.type === 'conference') {
    body = [a.journal && `In: ${a.journal}`, join([a.publisher, year], ', '), pages]
  } else if (a.type === 'book') {
    body = [join([a.publisher, year], ', ')]
  } else if (a.type === 'thesis') {
    body = [year, join([join(['Trabalho acadêmico', a.publisher], ' – '), year], ', ')]
  } else {
    body = [join([a.journal || a.publisher, year], ', '), a.type === 'preprint' ? 'Preprint' : '']
  }
  const link = a.doi ? `DOI: ${a.doi}` : a.url && `Disponível em: ${a.url}`
  return sentences(authors, title, ...body, link)
}

function apaName({ first, last }: Author): string {
  if (!first) return last
  const { family, suffix } = splitSuffix(last)
  const letters = initials(first).map((i) => `${i.replaceAll('-', '.-')}.`).join(' ')
  return join([family, letters, suffix], ', ')
}

function apaAuthors(authors: Author[]): string {
  const names = authors.map(apaName)
  if (names.length < 2) return names.join('')
  if (names.length > 20) return `${names.slice(0, 19).join(', ')}, . . . ${names.at(-1)}`
  return `${names.slice(0, -1).join(', ')}, & ${names.at(-1)}`
}

function apa(a: ArticleData): string {
  const authors = apaAuthors(a.authors)
  const date = `(${a.year ?? 'n.d.'})`
  const bracket = a.type === 'thesis' ? join(['Thesis', a.publisher], ', ') : a.type === 'preprint' ? 'Preprint' : ''
  const title = join([a.title, bracket && `[${bracket}]`], ' ')
  const head = authors ? [authors, date, title] : [title, date]
  let body: string[]
  if (a.type === 'article') {
    const volume = join([a.volume, a.issue && `(${a.issue})`], '')
    body = [join([a.journal, volume, a.pages], ', ')]
  } else if (a.type === 'chapter' || a.type === 'conference') {
    const pages = a.pages && `(${a.pages.includes('-') ? 'pp.' : 'p.'} ${a.pages})`
    const book = join([a.journal, pages], ' ')
    body = [book && `In ${book}`, a.publisher]
  } else if (a.type === 'book') {
    body = [a.publisher]
  } else if (a.type === 'thesis') {
    body = []
  } else {
    body = [a.journal || a.publisher]
  }
  const link = a.doi ? `https://doi.org/${a.doi}` : a.url
  return join([sentences(...head, ...body), link], ' ')
}

function vancouverName({ first, last }: Author): string {
  if (!first) return last
  const { family, suffix } = splitSuffix(last)
  const letters = initials(first).join('').replaceAll('-', '')
  return join([family, letters, suffix.replace('.', '')], ' ')
}

function vancouver(a: ArticleData): string {
  const names = a.authors.slice(0, 6).map(vancouverName)
  if (a.authors.length > 6) names.push('et al')
  const year = a.year === null ? '' : String(a.year)
  const bracket = a.type === 'thesis' ? ' [thesis]' : a.type === 'preprint' ? ' [preprint]' : ''
  const pages = a.pages && `p. ${a.pages}`
  let body: string[]
  if (a.type === 'article') {
    const volume = join([a.volume, a.issue && `(${a.issue})`], '')
    body = [a.journal, join([join([year, volume], ';'), a.pages], ':')]
  } else if (a.type === 'chapter' || a.type === 'conference') {
    body = [a.journal && `In: ${a.journal}`, join([a.publisher, year], '; '), pages]
  } else if (a.type === 'preprint') {
    body = [a.journal || a.publisher, year]
  } else if (a.type === 'other') {
    body = [join([a.journal || a.publisher, year], '; '), pages]
  } else {
    body = [join([a.publisher, year], '; ')]
  }
  const link = a.doi ? `doi:${a.doi}` : a.url && `Available from: ${a.url}`
  return join([sentences(names.join(', '), join([a.title, bracket.trim()], ' '), ...body), link], ' ')
}

/** Plain text. Several articles are joined by a blank line (Vancouver numbers them). */
export function formatCitations(articles: ArticleData[], style: CitationStyle): string {
  if (style === 'bibtex') return writeBibtex(articles)
  if (style === 'abnt') return articles.map(abnt).join('\n\n')
  if (style === 'apa') return articles.map(apa).join('\n\n')
  const numbered = articles.length > 1
  return articles.map((a, i) => (numbered ? `${i + 1}. ` : '') + vancouver(a)).join('\n\n')
}
