import { parseDoi } from './doi.ts'
import { splitSuffix } from './names.ts'
import type { ArticleData, ArticleType, Author } from './types.ts'
import { tr } from './language.ts'

const READ_TYPES: Record<string, ArticleType> = {
  JOUR: 'article', EJOUR: 'article', JFULL: 'article', MGZN: 'article', NEWS: 'article', INPR: 'article',
  BOOK: 'book', EBOOK: 'book', EDBOOK: 'book', CHAP: 'chapter', ECHAP: 'chapter', CONF: 'conference',
  CPAPER: 'conference', THES: 'thesis', UNPB: 'preprint', UNPD: 'preprint',
}

const WRITE_TYPES: Record<ArticleType, string> = {
  article: 'JOUR', book: 'BOOK', chapter: 'CHAP', conference: 'CONF', thesis: 'THES', preprint: 'UNPB',
  other: 'GEN',
}

type Fields = Map<string, string[]>

/** `Last, First, Suffix`. A trailing comma marks a corporate name. */
function parseName(value: string): Author {
  if (value.endsWith(',')) return { first: '', last: value.slice(0, -1).trim() }
  const [last, first = '', suffix = ''] = value.split(',').map((part) => part.trim())
  return { first, last: [last, suffix].filter(Boolean).join(' ') }
}

function toArticle(fields: Fields): ArticleData {
  const all = (...tags: string[]) => tags.flatMap((tag) => fields.get(tag) ?? []).filter(Boolean)
  const get = (...tags: string[]) => all(...tags)[0] ?? ''
  const type = READ_TYPES[get('TY').toUpperCase()] ?? 'other'
  const title = get('TI', 'T1', 'CT') || (type === 'book' ? get('BT') : '')
  const start = get('SP')
  const end = get('EP')
  const url = get('UR')
  return {
    type,
    title,
    authors: all('AU', 'A1').map(parseName).filter((a) => a.last),
    journal: get('T2', 'JO', 'JF', 'JA', 'J2') || (type === 'book' ? '' : get('BT')),
    year: Number(/\d{4}/.exec(get('PY', 'Y1', 'DA'))?.[0]) || null,
    volume: get('VL'),
    issue: get('IS'),
    pages: end && end !== start && start ? `${start}-${end}` : start || end,
    publisher: get('PB'),
    doi: parseDoi(get('DO')) ?? parseDoi(url),
    url,
    abstract: get('AB', 'N2'),
    keywords: all('KW'),
  }
}

export function parseRis(text: string): { articles: ArticleData[]; errors: string[] } {
  const articles: ArticleData[] = []
  const errors: string[] = []
  let fields: Fields | null = null
  let last: string[] | null = null
  let records = 0

  const finish = () => {
    if (!fields) return
    records++
    const article = toArticle(fields)
    if (article.title) articles.push(article)
    else errors.push(tr(`Record ${records}: no title.`, `Registro ${records}: sem título.`))
    fields = last = null
  }

  for (const line of text.replace(/^\uFEFF/, '').split(/\r\n|\r|\n/)) {
    const match = /^([A-Z][A-Z0-9]) {1,2}-(?: (.*))?$/.exec(line)
    if (!match) {
      // Wrapped text continues the previous field.
      if (last && line.trim()) last[last.length - 1] += ` ${line.trim()}`
      continue
    }
    const [, tag, value = ''] = match
    if (tag === 'TY') {
      finish()
      fields = new Map()
    }
    if (tag === 'ER') finish()
    else if (fields) {
      last = fields.get(tag) ?? []
      last.push(value.trim())
      fields.set(tag, last)
    }
  }
  finish()
  if (!records && text.trim()) errors.push(tr('No RIS records found.', 'Nenhum registro RIS encontrado.'))
  return { articles, errors }
}

function writeName({ first, last }: Author): string {
  if (!first) return last.includes(',') ? `${last},` : last
  const { family, suffix } = splitSuffix(last)
  return [family, first, suffix].filter(Boolean).join(', ')
}

export function writeRis(articles: ArticleData[]): string {
  return articles
    .map((a) => {
      const range = /^([^\s\-–]+)\s*[-–]+\s*([^\s\-–]+)$/.exec(a.pages)
      const fields: [string, string][] = [
        ['TY', WRITE_TYPES[a.type]],
        ['TI', a.title],
        ...a.authors.map((author): [string, string] => ['AU', writeName(author)]),
        [a.type === 'article' ? 'JO' : 'T2', a.journal],
        ['PY', a.year === null ? '' : String(a.year)],
        ['VL', a.volume],
        ['IS', a.issue],
        ['SP', range?.[1] ?? a.pages],
        ['EP', range?.[2] ?? ''],
        ['PB', a.publisher],
        ['DO', a.doi ?? ''],
        ['UR', a.url],
        ['AB', a.abstract],
        ...a.keywords.map((keyword): [string, string] => ['KW', keyword]),
      ]
      const lines = fields
        .filter(([, value]) => value)
        .map(([tag, value]) => `${tag}  - ${value.replace(/\s+/g, ' ')}`)
      return [...lines, 'ER  - ', ''].join('\r\n')
    })
    .join('\r\n')
}
