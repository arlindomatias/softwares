import type { DatabaseSync, SQLInputValue, SQLOutputValue } from 'node:sqlite'
import { normalize } from '../lib/normalize.ts'
import type { Article, ArticleData, ArticleSummary, Scope, SearchField, SortKey } from '../lib/types.ts'
import { bad, Fail } from './errors.ts'
import { tr } from '../lib/language.ts'

type Row = Record<string, SQLOutputValue>

const SUMMARY = `a.id, a.type, a.title, a.authors, a.journal, a.year, a.volume, a.issue, a.pages, a.publisher,
  a.doi, a.url, a.keywords, a.read, a.favorite, a.needs_review, a.added_at, a.updated_at,
  (SELECT filename FROM pdfs p WHERE p.article_id = a.id) AS pdf_name,
  (SELECT json_group_array(folder_id) FROM article_folders f WHERE f.article_id = a.id) AS folder_ids,
  (SELECT json_group_array(tag_id) FROM article_tags t WHERE t.article_id = a.id) AS tag_ids`

function toSummary(row: Row): ArticleSummary {
  return {
    id: row.id as number,
    type: row.type as ArticleData['type'],
    title: row.title as string,
    authors: JSON.parse(row.authors as string),
    journal: row.journal as string,
    year: row.year as number | null,
    volume: row.volume as string,
    issue: row.issue as string,
    pages: row.pages as string,
    publisher: row.publisher as string,
    doi: row.doi as string | null,
    url: row.url as string,
    keywords: JSON.parse(row.keywords as string),
    read: row.read === 1,
    favorite: row.favorite === 1,
    needsReview: row.needs_review === 1,
    hasPdf: row.pdf_name !== null,
    pdfName: row.pdf_name as string | null,
    addedAt: row.added_at as string,
    updatedAt: row.updated_at as string,
    folderIds: JSON.parse(row.folder_ids as string),
    tagIds: JSON.parse(row.tag_ids as string),
  }
}

export function getArticle(db: DatabaseSync, id: number): Article {
  const row = db.prepare(`SELECT ${SUMMARY}, a.abstract FROM articles a WHERE a.id = ?`).get(id)
  if (!row) throw new Fail('not_found', tr('Article not found.', 'Artigo não encontrado.'))
  return { ...toSummary(row), abstract: row.abstract as string }
}

export function findByDoi(db: DatabaseSync, doi: string): number | undefined {
  return db.prepare('SELECT id FROM articles WHERE doi = ?').get(doi)?.id as number | undefined
}

export function assertNewDoi(db: DatabaseSync, doi: string | null, ownId?: number) {
  if (!doi) return
  const id = findByDoi(db, doi)
  if (id !== undefined && id !== ownId) throw new Fail('duplicate', tr('An article with this DOI already exists.', 'Já existe um artigo com este DOI.'), id)
}

function columns(data: ArticleData): Record<string, SQLInputValue> {
  return {
    type: data.type,
    title: data.title,
    authors: JSON.stringify(data.authors),
    journal: data.journal,
    year: data.year,
    volume: data.volume,
    issue: data.issue,
    pages: data.pages,
    publisher: data.publisher,
    doi: data.doi || null,
    url: data.url,
    abstract: data.abstract,
    keywords: JSON.stringify(data.keywords),
    title_norm: normalize(data.title),
    authors_norm: normalize(data.authors.map((a) => `${a.first} ${a.last}`).join('; ')),
    journal_norm: normalize(data.journal),
    abstract_norm: normalize(data.abstract),
    keywords_norm: normalize(data.keywords.join('; ')),
  }
}

export function insertArticle(db: DatabaseSync, data: ArticleData, needsReview = false): number {
  assertNewDoi(db, data.doi)
  const now = new Date().toISOString()
  const row = { ...columns(data), needs_review: Number(needsReview), added_at: now, updated_at: now }
  const names = Object.keys(row)
  const sql = `INSERT INTO articles (${names.join(', ')}) VALUES (${names.map(() => '?').join(', ')})`
  return Number(db.prepare(sql).run(...Object.values(row)).lastInsertRowid)
}

export interface Flags {
  read?: boolean
  favorite?: boolean
  needsReview?: boolean
}

export function updateArticle(db: DatabaseSync, id: number, data: Partial<ArticleData>, flags: Flags = {}) {
  const current = getArticle(db, id)
  const next = { ...current, ...data }
  assertNewDoi(db, next.doi, id)
  const row = {
    ...columns(next),
    read: Number(flags.read ?? current.read),
    favorite: Number(flags.favorite ?? current.favorite),
    needs_review: Number(flags.needsReview ?? current.needsReview),
    updated_at: new Date().toISOString(),
  }
  const set = Object.keys(row).map((name) => `${name} = ?`).join(', ')
  db.prepare(`UPDATE articles SET ${set} WHERE id = ?`).run(...Object.values(row), id)
}

export function setPdf(db: DatabaseSync, id: number, filename: string, bytes: Uint8Array) {
  db.prepare(
    `INSERT INTO pdfs (article_id, filename, data) VALUES (?, ?, ?)
     ON CONFLICT (article_id) DO UPDATE SET filename = excluded.filename, data = excluded.data`,
  ).run(id, filename, bytes)
}

export function getPdf(db: DatabaseSync, id: number): { filename: string; data: Uint8Array } {
  const row = db.prepare('SELECT filename, data FROM pdfs WHERE article_id = ?').get(id)
  if (!row) throw new Fail('not_found', tr('This article has no PDF.', 'Este artigo não tem PDF.'))
  return { filename: row.filename as string, data: row.data as Uint8Array }
}

export const SUBTREE = `WITH RECURSIVE sub(id) AS (
  SELECT ? UNION SELECT f.id FROM folders f JOIN sub ON f.parent_id = sub.id)`

export const RECENT_MS = 30 * 24 * 60 * 60 * 1000

function scopeFilter(scope: string): { sql: string; params: SQLInputValue[] } {
  const simple: Record<string, string> = {
    all: '1',
    favorites: 'a.favorite = 1',
    unread: 'a.read = 0',
    unfiled: 'NOT EXISTS (SELECT 1 FROM article_folders f WHERE f.article_id = a.id)',
    review: 'a.needs_review = 1',
  }
  if (Object.hasOwn(simple, scope)) return { sql: simple[scope], params: [] }
  if (scope === 'recent') {
    return { sql: 'a.added_at >= ?', params: [new Date(Date.now() - RECENT_MS).toISOString()] }
  }
  const match = /^(folder|tag):(\d+)$/.exec(scope)
  if (!match) throw bad(tr('Invalid filter.', 'Filtro inválido.'))
  const params = [Number(match[2])]
  if (match[1] === 'tag') {
    return { sql: 'a.id IN (SELECT article_id FROM article_tags WHERE tag_id = ?)', params }
  }
  return {
    sql: `a.id IN (${SUBTREE} SELECT article_id FROM article_folders WHERE folder_id IN (SELECT id FROM sub))`,
    params,
  }
}

const like = (column: string) => `${column} LIKE ? ESCAPE '\\'`

const FIELDS: Record<Exclude<SearchField, 'all'>, string> = {
  title: like('a.title_norm'),
  authors: like('a.authors_norm'),
  abstract: like('a.abstract_norm'),
  keywords: like('a.keywords_norm'),
  journal: like('a.journal_norm'),
  year: like('CAST(a.year AS TEXT)'),
  tags: `EXISTS (SELECT 1 FROM article_tags at JOIN tags t ON t.id = at.tag_id
    WHERE at.article_id = a.id AND ${like('t.name_norm')})`,
  doi: like('a.doi'),
}

const SORTS: Record<SortKey, string> = {
  read: 'a.read',
  authors: "NULLIF(normalize(json_extract(a.authors, '$[0].last')), '')",
  title: "NULLIF(a.title_norm, '')",
  year: 'a.year',
  journal: "NULLIF(a.journal_norm, '')",
  addedAt: 'a.added_at',
}

export interface ListQuery {
  scope?: Scope | string
  q?: string
  field?: string
  sort?: string
  dir?: string
}

export function listArticles(db: DatabaseSync, query: ListQuery): ArticleSummary[] {
  const { scope = 'all', q = '', field = 'all', sort, dir = sort ? 'asc' : 'desc' } = query
  const key = sort ?? 'addedAt'
  if (field !== 'all' && !Object.hasOwn(FIELDS, field)) throw bad(tr('Invalid search field.', 'Campo de busca inválido.'))
  if (!Object.hasOwn(SORTS, key) || (dir !== 'asc' && dir !== 'desc')) throw bad(tr('Invalid sort order.', 'Ordenação inválida.'))

  const filter = scopeFilter(scope)
  const where = [filter.sql]
  const params = [...filter.params]
  const clauses = field === 'all' ? Object.values(FIELDS) : [FIELDS[field as keyof typeof FIELDS]]
  for (const word of normalize(q).split(' ').filter(Boolean)) {
    where.push(`(${clauses.join(' OR ')})`)
    const pattern = `%${word.replace(/[\\%_]/g, '\\$&')}%`
    params.push(...clauses.map(() => pattern))
  }
  const order = SORTS[key as SortKey]
  const sql = `SELECT ${SUMMARY} FROM articles a WHERE ${where.join(' AND ')}
    ORDER BY (${order}) IS NULL, ${order} ${dir}, a.id ${dir}`
  return db.prepare(sql).all(...params).map(toSummary)
}
