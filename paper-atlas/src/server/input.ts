import type { Context } from 'hono'
import { parseDoi } from '../lib/doi.ts'
import type { ArticleData, ArticleType, Author } from '../lib/types.ts'
import { bad } from './errors.ts'
import { tr } from '../lib/language.ts'

const TYPES: ArticleType[] = ['article', 'book', 'chapter', 'conference', 'thesis', 'preprint', 'other']
const TEXT_FIELDS = ['journal', 'volume', 'issue', 'pages', 'publisher', 'url', 'abstract'] as const

export async function jsonBody(c: Context): Promise<Record<string, unknown>> {
  const body: unknown = await c.req.json().catch(() => null)
  if (!isObject(body)) throw bad()
  return body
}

export async function formBody(c: Context): Promise<FormData> {
  return c.req.formData().catch(() => {
    throw bad(tr('Send the files as multipart/form-data.', 'Envie os arquivos como multipart/form-data.'))
  })
}

export function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function toId(value: unknown): number {
  const id = typeof value === 'string' && /^\d+$/.test(value) ? Number(value) : value
  if (typeof id !== 'number' || !Number.isSafeInteger(id) || id < 1) throw bad(tr('Invalid identifier.', 'Identificador inválido.'))
  return id
}

export function toIds(value: unknown): number[] {
  if (!Array.isArray(value)) throw bad(tr('Invalid article list.', 'Lista de artigos inválida.'))
  return [...new Set(value.map(toId))]
}

export function toName(value: unknown): string {
  if (typeof value !== 'string' || !value.trim()) throw bad(tr('Enter a name.', 'Informe um nome.'))
  return value.trim()
}

function toText(value: unknown): string {
  if (typeof value !== 'string') throw bad(tr('Invalid text field.', 'Campo de texto inválido.'))
  return value.trim()
}

function toAuthor(value: unknown): Author {
  if (!isObject(value)) throw bad(tr('Invalid author.', 'Autor inválido.'))
  return { first: toText(value.first), last: toText(value.last) }
}

/** Keeps only the ArticleData fields present in the body, validated. */
export function articleFields(body: Record<string, unknown>): Partial<ArticleData> {
  const data: Partial<ArticleData> = {}
  for (const key of TEXT_FIELDS) if (body[key] !== undefined) data[key] = toText(body[key])
  if (body.type !== undefined) {
    if (!TYPES.includes(body.type as ArticleType)) throw bad(tr('Invalid article type.', 'Tipo de artigo inválido.'))
    data.type = body.type as ArticleType
  }
  if (body.title !== undefined) {
    data.title = toText(body.title)
    if (!data.title) throw bad(tr('The title is required.', 'O título é obrigatório.'))
  }
  if (body.authors !== undefined) {
    if (!Array.isArray(body.authors)) throw bad(tr('Invalid author list.', 'Lista de autores inválida.'))
    data.authors = body.authors.map(toAuthor).filter((a) => a.first || a.last)
  }
  if (body.keywords !== undefined) {
    if (!Array.isArray(body.keywords)) throw bad(tr('Invalid keyword list.', 'Lista de palavras-chave inválida.'))
    data.keywords = body.keywords.map(toText).filter(Boolean)
  }
  if (body.year !== undefined) {
    if (body.year !== null && !Number.isSafeInteger(body.year)) throw bad(tr('Invalid year.', 'Ano inválido.'))
    data.year = body.year as number | null
  }
  if (body.doi !== undefined) {
    const text = body.doi === null ? '' : toText(body.doi)
    data.doi = text ? parseDoi(text) : null
    if (text && !data.doi) throw bad(tr('Invalid DOI.', 'DOI inválido.'))
  }
  return data
}

export function emptyArticle(title: string): ArticleData {
  return {
    type: 'article', title, authors: [], journal: '', year: null, volume: '', issue: '',
    pages: '', publisher: '', doi: null, url: '', abstract: '', keywords: [],
  }
}
