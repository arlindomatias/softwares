import { parseDoi } from './doi.ts'
import type { ArticleData, ArticleType, Author } from './types.ts'

const ENTITIES: Record<string, string> = {
  amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ',
  ndash: '–', mdash: '—', lsquo: '‘', rsquo: '’', ldquo: '“', rdquo: '”', hellip: '…',
  deg: '°', plusmn: '±', times: '×', micro: 'µ', le: '≤', ge: '≥',
  alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', mu: 'μ',
}

function decodeEntities(text: string): string {
  return text.replace(/&(#x[\da-f]+|#\d+|[a-z]+);/gi, (whole, name: string) => {
    if (name[0] !== '#') return ENTITIES[name] ?? whole
    const code = /^#x/i.test(name) ? parseInt(name.slice(2), 16) : Number(name.slice(1))
    return code <= 0x10ffff ? String.fromCodePoint(code) : whole
  })
}

/** JATS/XML abstract to plain text, entities decoded, paragraphs kept as blank lines. */
export function jatsToText(xml: string): string {
  const marked = xml
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/<(?:jats:)?title\b[^>]*>\s*(?:abstract|summary)\s*<\/(?:jats:)?title>/gi, '')
    .replace(/\s+/g, ' ')
    .replace(/<\/?(?:jats:)?(?:p|title|sec|list|list-item|abstract|br)\b[^<>]*>/gi, '\n\n')
    .replace(/<\/?[a-z][^<>]*>/gi, '')
  return decodeEntities(marked)
    .split(/\n\n/)
    .map((paragraph) => paragraph.replace(/\s+/g, ' ').trim())
    .filter(Boolean)
    .join('\n\n')
}

const TYPES: Record<string, ArticleType> = {
  'journal-article': 'article',
  book: 'book',
  monograph: 'book',
  'edited-book': 'book',
  'reference-book': 'book',
  'book-chapter': 'chapter',
  'book-section': 'chapter',
  'book-part': 'chapter',
  'reference-entry': 'chapter',
  'proceedings-article': 'conference',
  dissertation: 'thesis',
  'posted-content': 'preprint',
}

type Json = Record<string, any>

function plain(value: unknown): string {
  const first = Array.isArray(value) ? value[0] : value
  return typeof first === 'string' ? jatsToText(first).replace(/\s+/g, ' ') : ''
}

function year(message: Json): number | null {
  for (const key of ['published', 'published-print', 'published-online', 'issued', 'posted', 'approved']) {
    const value = message[key]?.['date-parts']?.[0]?.[0]
    if (typeof value === 'number') return value
  }
  return null
}

function author(entry: Json): Author {
  if (!entry.family) return { first: '', last: plain(entry.name ?? entry.given) }
  const last = [plain(entry.family), plain(entry.suffix)].filter(Boolean).join(' ')
  return { first: plain(entry.given), last }
}

/** Maps the `message` object of api.crossref.org/works/<doi>. */
export function crossrefToArticle(message: unknown): ArticleData {
  const data = (message ?? {}) as Json
  const institution = [data.institution].flat()[0]?.name
  return {
    type: TYPES[data.type] ?? 'other',
    title: plain(data.title),
    authors: ((data.author ?? []) as Json[]).map(author).filter((a) => a.last),
    journal: plain(data['container-title']),
    year: year(data),
    volume: plain(data.volume),
    issue: plain(data.issue ?? data['journal-issue']?.issue),
    pages: plain(data.page) || plain(data['article-number']),
    publisher: data.type === 'dissertation' && institution ? plain(institution) : plain(data.publisher),
    doi: parseDoi(String(data.DOI ?? '')),
    url: String(data.URL ?? ''),
    abstract: jatsToText(String(data.abstract ?? '')),
    keywords: ((data.subject ?? []) as unknown[]).map(plain).filter(Boolean),
  }
}
