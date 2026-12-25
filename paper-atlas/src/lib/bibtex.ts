import { parseDoi } from './doi.ts'
import { splitSuffix } from './names.ts'
import { normalize } from './normalize.ts'
import type { ArticleData, ArticleType, Author } from './types.ts'
import { tr } from './language.ts'

const ACCENTS: Record<string, string> = {
  '`': '\u0300', "'": '\u0301', '^': '\u0302', '~': '\u0303', '=': '\u0304', u: '\u0306', '.': '\u0307',
  '"': '\u0308', r: '\u030a', H: '\u030b', v: '\u030c', d: '\u0323', c: '\u0327', k: '\u0328', b: '\u0331',
}

const COMMANDS: Record<string, string> = {
  ss: 'ß', o: 'ø', O: 'Ø', ae: 'æ', AE: 'Æ', oe: 'œ', OE: 'Œ', aa: 'å', AA: 'Å', l: 'ł', L: 'Ł', i: 'ı', j: 'ȷ',
  textbackslash: '\\', textasciitilde: '~', textasciicircum: '^', textendash: '–', textemdash: '—',
  textquoteright: '’', textquoteleft: '‘', textdegree: '°', textmu: 'µ', times: '×', pm: '±', S: '§',
  alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', epsilon: 'ε', kappa: 'κ', lambda: 'λ', mu: 'μ', sigma: 'σ',
}

const LATEX =
  /\\(?:([`'^"~=.])[ \t]*|([cvuHrkdb])(?![A-Za-z])\s*)(?:\{\s*(\\[ij]|[A-Za-z])\s*\}|(\\[ij](?![A-Za-z])|[A-Za-z]))|\\([A-Za-z]+)[ \t]*(?:\{\})?|\\([^A-Za-z])|---|--|``|''|[{}$~]/g

const LITERALS: Record<string, string> = { '---': '—', '--': '–', '``': '“', "''": '”', '~': ' ' }

function latexToText(value: string): string {
  return value
    .replace(LATEX, (match, symbol, letter, braced, bare, command, escaped) => {
      const accent = symbol ?? letter
      if (accent) {
        const base: string = (braced ?? bare).replace('\\', '')
        return (base + ACCENTS[accent]).normalize('NFC')
      }
      if (command) return COMMANDS[command] ?? ''
      if (escaped) return escaped === '\\' ? ' ' : escaped
      return LITERALS[match] ?? ''
    })
    .normalize('NFC')
}

function clean(value: string): string {
  return latexToText(value).replace(/\s+/g, ' ').trim()
}

/** Splits on a separator, ignoring whatever sits inside braces. */
function splitOutsideBraces(text: string, separator: RegExp): string[] {
  const parts: string[] = []
  const sticky = new RegExp(separator.source, 'iy')
  let depth = 0
  let start = 0
  for (let i = 0; i < text.length; i++) {
    if (text[i] === '\\') i++
    else if (text[i] === '{') depth++
    else if (text[i] === '}') depth--
    else if (depth === 0) {
      sticky.lastIndex = i
      const match = sticky.exec(text)
      if (match) {
        parts.push(text.slice(start, i))
        start = i + match[0].length
        i = start - 1
      }
    }
  }
  parts.push(text.slice(start))
  return parts.map((part) => part.trim())
}

function parseName(raw: string): Author {
  const parts = splitOutsideBraces(raw, /,/)
  if (parts.length === 2) return { last: clean(parts[0]), first: clean(parts[1]) }
  if (parts.length > 2) return { last: clean(`${parts[0]} ${parts[1]}`), first: clean(parts.slice(2).join(' ')) }
  const words = splitOutsideBraces(raw, /[\s~]+/).filter(Boolean)
  let start = words.findIndex((word, i) => i < words.length - 1 && /^\p{Ll}/u.test(latexToText(word)))
  if (start < 0) {
    start = words.length - 1
    if (start > 1 && /^(júnior|junior|filho|neto|sobrinho|jr\.?|sr\.?|ii|iii|iv)$/i.test(latexToText(words[start]))) start--
  }
  return { first: clean(words.slice(0, start).join(' ')), last: clean(words.slice(start).join(' ')) }
}

function parseNames(value: string): Author[] {
  return splitOutsideBraces(value.replace(/\s+/g, ' '), /(?<=\s)and(?=\s|$)/)
    .filter((name) => name && name !== 'others')
    .map(parseName)
    .filter((author) => author.last)
}

const ENTRY = /@[ \t]*([A-Za-z]+)\s*([{(])/g
const NEW_ENTRY = /\n[ \t]*@[A-Za-z]+[ \t]*[{(]/y

class Reader {
  text: string
  pos: number

  constructor(text: string, pos: number) {
    this.text = text
    this.pos = pos
  }

  space() {
    while (/\s/.test(this.text[this.pos] ?? '')) this.pos++
  }

  take(char: string): boolean {
    this.space()
    if (this.text[this.pos] !== char) return false
    this.pos++
    return true
  }

  word(pattern: RegExp): string {
    this.space()
    pattern.lastIndex = this.pos
    const found = pattern.exec(this.text)?.[0] ?? ''
    this.pos += found.length
    return found
  }

  /** Reads up to the closing delimiter at brace depth zero. */
  until(close: string): string {
    const start = this.pos
    let depth = 0
    for (; this.pos < this.text.length; this.pos++) {
      const char = this.text[this.pos]
      NEW_ENTRY.lastIndex = this.pos
      if (char === '\n' && NEW_ENTRY.test(this.text)) break
      if (char === '\\') this.pos++
      else if (depth === 0 && char === close) return this.text.slice(start, this.pos++)
      else if (char === '{') depth++
      else if (char === '}') depth--
    }
    throw new Error(tr('unclosed braces or quotes', 'chaves ou aspas não fechadas'))
  }

  value(macros: Map<string, string>): string {
    let value = ''
    do {
      if (this.take('{')) value += this.until('}')
      else if (this.take('"')) value += this.until('"')
      else {
        const name = this.word(/[^\s,#{}()="]+/y)
        if (!name) throw new Error(tr('missing value', 'valor ausente'))
        value += macros.get(name.toLowerCase()) ?? name
      }
    } while (this.take('#'))
    return value
  }

  fields(close: string, macros: Map<string, string>): Map<string, string> {
    const fields = new Map<string, string>()
    while (!this.take(close)) {
      const name = this.word(/[^\s,={}()"#]+/y).toLowerCase()
      if (!name || !this.take('=')) throw new Error(tr('malformed field', 'campo mal formado'))
      fields.set(name, this.value(macros))
      if (!this.take(',')) {
        if (!this.take(close)) throw new Error(tr('missing comma or closing delimiter', 'falta vírgula ou fechamento'))
        break
      }
    }
    return fields
  }
}

const READ_TYPES: Record<string, ArticleType> = {
  article: 'article', book: 'book', booklet: 'book', proceedings: 'book', inbook: 'chapter',
  incollection: 'chapter', inproceedings: 'conference', conference: 'conference', phdthesis: 'thesis',
  mastersthesis: 'thesis', thesis: 'thesis', unpublished: 'preprint', preprint: 'preprint',
}

function toArticle(entryType: string, fields: Map<string, string>): ArticleData {
  const get = (...names: string[]) => names.map((n) => fields.get(n)).find((v) => v?.trim()) ?? ''
  const raw = (name: string) => get(name).replace(/\\([_%&#$])/g, '$1').replace(/[{}]/g, '').trim()
  let type = READ_TYPES[entryType] ?? 'other'
  if (entryType === 'misc' && get('eprint', 'archiveprefix')) type = 'preprint'
  const inBook = type === 'chapter' || type === 'conference'
  const url = raw('url').replace(/^\\url/, '')
  const keywords = get('keywords', 'keyword')
  return {
    type,
    title: clean(get('title')),
    authors: parseNames(get('author')),
    journal: clean(inBook ? get('booktitle', 'journal') : get('journal', 'journaltitle', 'booktitle')),
    year: Number(/\d{4}/.exec(get('year', 'date'))?.[0]) || null,
    volume: clean(get('volume')),
    issue: clean(get('number', 'issue')),
    pages: clean(get('pages')).replace(/\s*[-–—]+\s*/g, '-'),
    publisher: clean(get('publisher', 'school', 'institution', 'organization')),
    doi: parseDoi(raw('doi')) ?? parseDoi(url),
    url,
    abstract: get('abstract')
      .split(/\n\s*\n/)
      .map(clean)
      .filter(Boolean)
      .join('\n\n'),
    keywords: splitOutsideBraces(keywords, keywords.includes(';') ? /;/ : /,/)
      .map(clean)
      .filter(Boolean),
  }
}

export function parseBibtex(text: string): { articles: ArticleData[]; errors: string[] } {
  const articles: ArticleData[] = []
  const errors: string[] = []
  const macros = new Map(
    'january february march april may june july august september october november december'
      .split(' ')
      .map((month) => [month.slice(0, 3), month]),
  )
  const source = text.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n')
  const entry = new RegExp(ENTRY)
  let match: RegExpExecArray | null
  while ((match = entry.exec(source))) {
    const type = match[1].toLowerCase()
    const close = match[2] === '{' ? '}' : ')'
    const reader = new Reader(source, entry.lastIndex)
    let key = ''
    try {
      if (type === 'comment' || type === 'preamble') {
        reader.until(close)
      } else if (type === 'string') {
        for (const [name, value] of reader.fields(close, macros)) macros.set(name, value)
      } else {
        key = reader.word(/[^\s,{}()=]*/y)
        if (!reader.take(',')) throw new Error(tr('missing citation key', 'falta a chave de citação'))
        const article = toArticle(type, reader.fields(close, macros))
        if (article.title) articles.push(article)
        else errors.push(tr(`Entry "${key}": no title.`, `Entrada "${key}": sem título.`))
      }
      entry.lastIndex = reader.pos
    } catch (error) {
      if (type !== 'comment') errors.push(`${tr('Entry', 'Entrada')} "${key || type}": ${(error as Error).message}.`)
    }
  }
  if (!articles.length && !errors.length && source.trim()) errors.push(tr('No BibTeX entries found.', 'Nenhuma entrada BibTeX encontrada.'))
  return { articles, errors }
}

const WRITE_TYPES: Record<ArticleType, string> = {
  article: 'article', book: 'book', chapter: 'incollection', conference: 'inproceedings',
  thesis: 'phdthesis', preprint: 'unpublished', other: 'misc',
}

const ESCAPES: Record<string, string> = {
  '\\': '\\textbackslash{}', '~': '\\textasciitilde{}', '^': '\\textasciicircum{}',
}

function escape(value: string): string {
  return value.replace(/[\\{}&%$#_~^]/g, (c) => ESCAPES[c] ?? `\\${c}`).replace(/-(?=-)/g, '-{}')
}

function verbatim(value: string): string {
  return value.replaceAll('{', '%7B').replaceAll('}', '%7D')
}

function writeName({ first, last }: Author): string {
  if (!first) return `{${escape(last)}}`
  const { family, suffix } = splitSuffix(last)
  const safe = /,|\band\b/i.test(family) ? `{${escape(family)}}` : escape(family)
  return [safe, suffix, escape(first)].filter(Boolean).join(', ')
}

function citationKey(article: ArticleData): string {
  const slug = (text: string) => normalize(text).replace(/[^a-z0-9]/g, '')
  const author = slug(article.authors[0]?.last ?? '')
  const word = normalize(article.title).split(/[^a-z0-9]+/).find((w) => w.length > 3) ?? ''
  return `${author}${article.year ?? ''}${word}` || 'ref'
}

/** Citation keys are unique within one call. */
export function writeBibtex(articles: ArticleData[]): string {
  const used = new Set<string>()
  const entries = articles.map((a) => {
    const base = citationKey(a)
    let key = base
    for (let i = 1; used.has(key); i++) key = base + (i < 26 ? String.fromCharCode(97 + i) : i + 1)
    used.add(key)
    const container = a.type === 'chapter' || a.type === 'conference' ? 'booktitle' : 'journal'
    const fields: [string, string][] = [
      ['author', a.authors.map(writeName).join(' and ')],
      ['title', escape(a.title)],
      [container, escape(a.journal)],
      ['year', a.year === null ? '' : String(a.year)],
      ['volume', escape(a.volume)],
      ['number', escape(a.issue)],
      ['pages', escape(a.pages).replace(/(?<=\w)[-–](?=\w)/g, '--')],
      [a.type === 'thesis' ? 'school' : 'publisher', escape(a.publisher)],
      ['doi', verbatim(a.doi ?? '')],
      ['url', verbatim(a.url)],
      ['abstract', escape(a.abstract)],
      ['keywords', a.keywords.map((k) => (/[,;]/.test(k) ? `{${escape(k)}}` : escape(k))).join('; ')],
    ]
    const body = fields.filter(([, value]) => value).map(([name, value]) => `  ${name} = {${value}}`)
    return `@${WRITE_TYPES[a.type]}{${key},\n${body.join(',\n')}\n}`
  })
  return entries.join('\n\n') + (entries.length ? '\n' : '')
}
