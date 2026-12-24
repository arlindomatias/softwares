import type {
  Article, ArticleItem, ArticlePage, Backup, Feed, FeedInput, ImportSummary, StateChange, StateResult,
} from '../shared/types.ts'
import { isoDay } from './collect.ts'

const PAGE = 30
const DAY = 86400_000

const ITEM = `SELECT a.*, COALESCE(s.read, 0) AS read, COALESCE(s.read_version, 0) AS read_version,
    COALESCE(s.saved, 0) AS saved, COALESCE(s.saved_version, 0) AS saved_version,
    (SELECT json_group_array(feed_id) FROM feed_articles WHERE pmid = a.pmid) AS feed_ids
  FROM articles a LEFT JOIN article_state s ON s.pmid = a.pmid`

function toItem(row: any): ArticleItem {
  return {
    pmid: row.pmid, doi: row.doi, title: row.title, journal: row.journal, published: row.published, added: row.added,
    authors: JSON.parse(row.authors), abstract: JSON.parse(row.abstract), types: JSON.parse(row.types),
    notices: JSON.parse(row.notices), feedIds: JSON.parse(row.feed_ids),
    read: !!row.read, readVersion: row.read_version, saved: !!row.saved, savedVersion: row.saved_version,
  }
}

export interface ListOptions {
  feed?: number
  unread?: boolean
  saved?: boolean
  text?: string
  cursor?: string
}

export async function listArticles(db: D1Database, options: ListOptions): Promise<ArticlePage> {
  const where: string[] = []
  const values: unknown[] = []
  if (options.saved) where.push('s.saved = 1')
  else if (options.feed) {
    where.push('EXISTS (SELECT 1 FROM feed_articles f WHERE f.pmid = a.pmid AND f.feed_id = ?)')
    values.push(options.feed)
  } else where.push('EXISTS (SELECT 1 FROM feed_articles f WHERE f.pmid = a.pmid)')
  if (options.unread) where.push('COALESCE(s.read, 0) = 0')
  if (options.text) {
    where.push(`(instr(lower(a.title), ?) OR instr(lower(a.authors), ?) OR instr(lower(a.journal), ?))`)
    const text = options.text.toLowerCase()
    values.push(text, text, text)
  }
  if (options.cursor) {
    const [added, pmid] = options.cursor.split('_')
    where.push('(a.added, a.pmid) < (?, ?)')
    values.push(added, Number(pmid))
  }
  const { results } = await db
    .prepare(`${ITEM} WHERE ${where.join(' AND ')} ORDER BY a.added DESC, a.pmid DESC LIMIT ${PAGE + 1}`)
    .bind(...values)
    .all()
  const items = results.slice(0, PAGE).map(toItem)
  const last = items.at(-1)
  return { items, next: results.length > PAGE && last ? `${last.added}_${last.pmid}` : null }
}

export async function getArticle(db: D1Database, pmid: number): Promise<ArticleItem | null> {
  const row = await db.prepare(`${ITEM} WHERE a.pmid = ?`).bind(pmid).first()
  return row && toItem(row)
}

/** Adds personal marks to articles that came straight from PubMed. */
export async function withState(db: D1Database, articles: Article[]): Promise<ArticleItem[]> {
  const { results } = await db
    .prepare(
      `SELECT j.value AS pmid, COALESCE(s.read, 0) AS read, COALESCE(s.read_version, 0) AS read_version,
         COALESCE(s.saved, 0) AS saved, COALESCE(s.saved_version, 0) AS saved_version,
         (SELECT json_group_array(feed_id) FROM feed_articles WHERE pmid = j.value) AS feed_ids
       FROM json_each(?) j LEFT JOIN article_state s ON s.pmid = j.value`,
    )
    .bind(JSON.stringify(articles.map((article) => article.pmid)))
    .all<any>()
  const states = new Map(results.map((row) => [row.pmid, row]))
  return articles.map((article) => {
    const row = states.get(article.pmid)
    return {
      ...article, feedIds: JSON.parse(row.feed_ids),
      read: !!row.read, readVersion: row.read_version, saved: !!row.saved, savedVersion: row.saved_version,
    }
  })
}

export async function listFeeds(db: D1Database): Promise<Feed[]> {
  const { results } = await db
    .prepare(
      `SELECT f.*, COUNT(fa.pmid) AS total, COUNT(fa.pmid) - COALESCE(SUM(s.read), 0) AS unread,
         EXISTS (SELECT 1 FROM sync_jobs j WHERE j.feed_id = f.id) AS updating
       FROM feeds f LEFT JOIN feed_articles fa ON fa.feed_id = f.id LEFT JOIN article_state s ON s.pmid = fa.pmid
       GROUP BY f.id ORDER BY f.name COLLATE NOCASE`,
    )
    .all<any>()
  return results.map((row) => ({
    id: row.id, name: row.name, kind: row.kind, query: row.query, nlmId: row.nlm_id, paused: !!row.paused,
    historyFrom: row.history_from, completedAt: row.completed_at, partial: !!row.partial, lastError: row.last_error,
    updating: !!row.updating, total: row.total, unread: row.unread,
  }))
}

const insertFeed = `INSERT INTO feeds (name, kind, query, nlm_id, history_from, paused) VALUES (?, ?, ?, ?, ?, ?)`

/** Returns null when the journal is already followed. */
export async function createFeed(db: D1Database, input: FeedInput, now: number): Promise<number | null> {
  const row = await db
    .prepare(`${insertFeed} ON CONFLICT DO NOTHING RETURNING id`)
    .bind(input.name, input.kind, input.query, input.nlmId ?? null, isoDay(now - 30 * DAY), 0)
    .first<{ id: number }>()
  return row?.id ?? null
}

export async function updateFeed(
  db: D1Database, id: number, change: { name?: string; query?: string; paused?: boolean; historyFrom?: string }, now: number,
): Promise<void> {
  const statements: D1PreparedStatement[] = []
  if (change.name !== undefined) statements.push(db.prepare('UPDATE feeds SET name = ? WHERE id = ?').bind(change.name, id))
  if (change.paused !== undefined) statements.push(db.prepare('UPDATE feeds SET paused = ? WHERE id = ?').bind(+change.paused, id))
  if (change.query !== undefined) {
    statements.push(
      db.prepare('UPDATE feeds SET query = ? WHERE id = ?').bind(change.query, id),
      db.prepare('DELETE FROM feed_articles WHERE feed_id = ?').bind(id),
    )
  }
  if (change.historyFrom !== undefined) {
    const days = Math.ceil((now - Date.parse(change.historyFrom)) / DAY)
    statements.push(
      db.prepare('UPDATE feeds SET history_from = ?, keep_days = MAX(90, ?) WHERE id = ?').bind(change.historyFrom, days, id),
    )
  }
  if (change.query !== undefined || change.historyFrom !== undefined) {
    statements.push(
      db.prepare('DELETE FROM sync_jobs WHERE feed_id = ?').bind(id),
      db
        .prepare(
          `UPDATE feeds SET query_version = query_version + 1, covered_to = NULL, completed_at = NULL, partial = 0,
             last_error = NULL WHERE id = ?`,
        )
        .bind(id),
    )
  }
  if (statements.length) await db.batch(statements)
}

export async function removeFeed(db: D1Database, id: number): Promise<void> {
  await db.batch(
    ['DELETE FROM sync_jobs WHERE feed_id = ?', 'DELETE FROM feed_articles WHERE feed_id = ?', 'DELETE FROM feeds WHERE id = ?'].map(
      (sql) => db.prepare(sql).bind(id),
    ),
  )
}

/** Each field has its own version, so marking as read on one device never undoes a save on another. */
export async function applyChanges(db: D1Database, changes: StateChange[], now: number): Promise<StateResult[]> {
  const statements = changes.flatMap(({ id, pmid, field, value, base }) => [
    db.prepare('INSERT OR IGNORE INTO article_state (pmid) VALUES (?)').bind(pmid),
    db.prepare('SELECT EXISTS (SELECT 1 FROM applied_ops WHERE id = ?) AS seen').bind(id),
    db
      .prepare(
        `UPDATE article_state SET ${field} = ?1, ${field}_version = ${field}_version + 1
         WHERE pmid = ?2 AND ${field}_version = ?3 AND ${field} <> ?1 AND NOT EXISTS (SELECT 1 FROM applied_ops WHERE id = ?4)`,
      )
      .bind(+value, pmid, base, id),
    db.prepare('SELECT * FROM article_state WHERE pmid = ?').bind(pmid),
    db
      .prepare(
        `INSERT OR IGNORE INTO applied_ops (id, applied_at)
         SELECT ?1, ?2 FROM article_state WHERE pmid = ?3 AND ${field} = ?4`,
      )
      .bind(id, now, pmid, +value),
  ])
  if (!statements.length) return []
  const results = await db.batch<any>(statements)
  return changes.map(({ id, pmid, field, value }, i) => {
    const seen = results[i * 5 + 1]!.results[0].seen
    const row = results[i * 5 + 3]!.results[0]
    return {
      id, pmid, read: !!row.read, readVersion: row.read_version, saved: !!row.saved, savedVersion: row.saved_version,
      conflict: !seen && !!row[field] !== value,
    }
  })
}

export async function exportBackup(db: D1Database, now: number): Promise<Backup> {
  const feeds = await db.prepare('SELECT name, kind, query, nlm_id, paused FROM feeds ORDER BY id').all<any>()
  const states = await db
    .prepare(
      `SELECT s.pmid, a.doi, s.read, s.saved FROM article_state s LEFT JOIN articles a ON a.pmid = s.pmid
       WHERE s.read = 1 OR s.saved = 1 ORDER BY s.pmid`,
    )
    .all<any>()
  return {
    app: 'paper-hunter',
    version: 1,
    exportedAt: new Date(now).toISOString(),
    feeds: feeds.results.map(({ nlm_id, paused, ...feed }) => ({ ...feed, nlmId: nlm_id, paused: !!paused })),
    articles: states.results.map((row) => ({ pmid: row.pmid, doi: row.doi, read: !!row.read, saved: !!row.saved })),
  }
}

/** Merges a backup. Nothing already present is removed or unmarked. */
export async function importBackup(db: D1Database, backup: Backup, preview: boolean, now: number): Promise<ImportSummary> {
  const current = await db.prepare('SELECT kind, query, nlm_id FROM feeds').all<any>()
  const known = new Set(current.results.map((feed) => feed.nlm_id ?? feed.query))
  const feeds = backup.feeds.filter((feed) => !known.has(feed.nlmId ?? feed.query))
  const marks = JSON.stringify(backup.articles.map(({ pmid, read, saved }) => ({ pmid, read: +read, saved: +saved })))
  const summary = await db
    .prepare(
      `SELECT COALESCE(SUM(value->>'saved' = 1 AND COALESCE(s.saved, 0) = 0), 0) AS saved,
         COALESCE(SUM(value->>'read' = 1 AND COALESCE(s.read, 0) = 0), 0) AS read
       FROM json_each(?) LEFT JOIN article_state s ON s.pmid = value->>'pmid'`,
    )
    .bind(marks)
    .first<{ saved: number; read: number }>()
  if (!preview) {
    await db.batch([
      ...feeds.map((feed) =>
        db
          .prepare(`${insertFeed} ON CONFLICT DO NOTHING`)
          .bind(feed.name, feed.kind, feed.query, feed.nlmId ?? null, isoDay(now - 30 * DAY), +feed.paused),
      ),
      db
        .prepare(
          `INSERT INTO article_state (pmid, read, read_version, saved, saved_version)
           SELECT value->>'pmid', value->>'read', value->>'read', value->>'saved', value->>'saved' FROM json_each(?) WHERE true
           ON CONFLICT (pmid) DO UPDATE SET
             read_version = read_version + (excluded.read > read), read = MAX(read, excluded.read),
             saved_version = saved_version + (excluded.saved > saved), saved = MAX(saved, excluded.saved)`,
        )
        .bind(marks),
    ])
  }
  return { feeds: feeds.length, saved: summary!.saved, read: summary!.read }
}
