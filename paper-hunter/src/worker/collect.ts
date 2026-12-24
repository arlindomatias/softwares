import type { Article } from '../shared/types.ts'
import { NcbiError, SEARCH_LIMIT, type Ncbi } from './ncbi.ts'

export const BATCH = 25
const HOUR = 3600_000
const DAY = 24 * HOUR

export const isoDay = (time: number) => new Date(time).toISOString().slice(0, 10)
const shift = (day: string, days: number) => isoDay(Date.parse(day) + days * DAY)

interface Job {
  id: number
  feed_id: number
  query_version: number
  kind: 'new' | 'revise'
  date_from: string
  date_to: string
  round_to: string
  position: number
  attempts: number
  query: string
  history_from: string
  keep_days: number
}

const insertJob = `INSERT INTO sync_jobs (feed_id, query_version, kind, date_from, date_to, round_to) VALUES (?, ?, ?, ?, ?, ?)`

/** Creates the jobs that are due. A feed never has two rounds of the same kind open. */
export async function planJobs(db: D1Database, now: number, feedId?: number): Promise<void> {
  const { results } = await db
    .prepare(
      `SELECT id, query_version, history_from, covered_to, completed_at, revised_at,
         EXISTS (SELECT 1 FROM sync_jobs WHERE feed_id = feeds.id) AS busy
       FROM feeds WHERE paused = 0 AND (?1 IS NULL OR id = ?1)`,
    )
    .bind(feedId ?? null)
    .all<any>()
  const today = isoDay(now)
  const statements = []
  for (const feed of results) {
    if (feed.busy) continue
    if (feedId || !feed.completed_at || now - feed.completed_at >= 6 * HOUR) {
      const from = feed.covered_to ? shift(feed.covered_to, -2) : feed.history_from
      statements.push(db.prepare(insertJob).bind(feed.id, feed.query_version, 'new', from, today, today))
    }
    if (feed.revised_at && now - feed.revised_at >= 7 * DAY) {
      statements.push(db.prepare(insertJob).bind(feed.id, feed.query_version, 'revise', isoDay(feed.revised_at - DAY), today, today))
    }
  }
  if (statements.length) await db.batch(statements)
}

export function storeArticles(db: D1Database, articles: Article[]): D1PreparedStatement {
  return db
    .prepare(
      `INSERT INTO articles (pmid, doi, title, journal, authors, published, added, abstract, types, notices)
       SELECT value->>'pmid', value->>'doi', value->>'title', value->>'journal', value->'authors', value->>'published',
         value->>'added', value->'abstract', value->'types', value->'notices'
       FROM json_each(?) WHERE true
       ON CONFLICT (pmid) DO UPDATE SET doi = excluded.doi, title = excluded.title, journal = excluded.journal,
         authors = excluded.authors, published = excluded.published, added = excluded.added,
         abstract = excluded.abstract, types = excluded.types, notices = excluded.notices`,
    )
    .bind(JSON.stringify(articles))
}

async function split(db: D1Database, job: Job): Promise<void> {
  const days = Math.round((Date.parse(job.date_to) - Date.parse(job.date_from)) / DAY)
  const middle = shift(job.date_from, Math.floor(days / 2))
  const add = db.prepare(insertJob)
  await db.batch([
    add.bind(job.feed_id, job.query_version, job.kind, shift(middle, 1), job.date_to, job.round_to),
    add.bind(job.feed_id, job.query_version, job.kind, job.date_from, middle, job.round_to),
    db.prepare(`DELETE FROM sync_jobs WHERE id = ?`).bind(job.id),
  ])
}

async function process(db: D1Database, ncbi: Ncbi, job: Job, now: number): Promise<void> {
  const window = { type: job.kind === 'new' ? 'crdt' : 'lr', from: job.date_from, to: job.date_to } as const
  const size = Math.min(BATCH, SEARCH_LIMIT - job.position)
  // Old articles are edited all the time. A review only concerns the history the feed covers.
  const oldest = [job.history_from, shift(isoDay(now), -job.keep_days)].sort().at(-1)!
  const query = job.kind === 'new' ? job.query : `(${job.query}) AND ${oldest.replaceAll('-', '/')}:3000[crdt]`
  const found = await ncbi.search(query, window, job.position, size)
  const overLimit = found.count > SEARCH_LIMIT
  if (overLimit && job.date_from < job.date_to) return split(db, job)

  let wanted = found.pmids
  if (job.kind === 'new' && wanted.length) {
    const { results } = await db
      .prepare(`SELECT pmid FROM articles WHERE pmid IN (SELECT value FROM json_each(?))`)
      .bind(JSON.stringify(wanted))
      .all<{ pmid: number }>()
    const known = new Set(results.map((row) => row.pmid))
    wanted = wanted.filter((pmid) => !known.has(pmid))
  }
  const articles = await ncbi.fetchArticles(wanted)

  const next = job.position + size
  const done = next >= Math.min(found.count, SEARCH_LIMIT)
  // The feed may be edited or removed while PubMed answers, so every write checks that the job still exists.
  const statements = [
    db
      .prepare(
        `INSERT OR IGNORE INTO feed_articles (feed_id, pmid, included_at)
         SELECT ?1, value, ?2 FROM json_each(?3)
         WHERE EXISTS (SELECT 1 FROM sync_jobs WHERE id = ?4) AND value IN (SELECT pmid FROM articles)`,
      )
      .bind(job.feed_id, now, JSON.stringify(found.pmids), job.id),
  ]
  if (articles.length) statements.unshift(storeArticles(db, articles))
  if (overLimit) {
    statements.push(
      db.prepare(`UPDATE feeds SET partial = 1 WHERE id = ? AND query_version = ?`).bind(job.feed_id, job.query_version),
    )
  }
  if (done) {
    statements.push(
      db.prepare(`DELETE FROM sync_jobs WHERE id = ?`).bind(job.id),
      db
        .prepare(
          job.kind === 'new'
            ? `UPDATE feeds SET completed_at = ?1, revised_at = COALESCE(revised_at, ?1), last_error = NULL, covered_to = ?2
               WHERE id = ?3 AND query_version = ?4 AND NOT EXISTS (SELECT 1 FROM sync_jobs WHERE feed_id = ?3 AND kind = 'new')`
            : `UPDATE feeds SET revised_at = ?1, last_error = NULL
               WHERE id = ?3 AND query_version = ?4 AND NOT EXISTS (SELECT 1 FROM sync_jobs WHERE feed_id = ?3 AND kind = 'revise')`,
        )
        .bind(now, job.round_to, job.feed_id, job.query_version),
    )
  } else {
    statements.push(
      db.prepare(`UPDATE sync_jobs SET position = MAX(position, ?), attempts = 0, last_error = NULL WHERE id = ?`).bind(next, job.id),
    )
  }
  await db.batch(statements)
}

/** Lets a manual refresh skip the wait after a failure, unless PubMed asked for fewer requests. Returns when that wait ends. */
export async function skipWait(db: D1Database, now: number, feedId?: number): Promise<number | null> {
  const waiting = `not_before > ?1 AND (?2 IS NULL OR feed_id = ?2) AND feed_id IN (SELECT id FROM feeds WHERE paused = 0)`
  const [, left] = await db.batch<{ until: number | null }>([
    db.prepare(`UPDATE sync_jobs SET not_before = 0 WHERE ${waiting} AND last_error NOT LIKE '%HTTP 429'`).bind(now, feedId ?? null),
    db.prepare(`SELECT MIN(not_before) AS until FROM sync_jobs WHERE ${waiting}`).bind(now, feedId ?? null),
  ])
  return left!.results[0]!.until
}

/** Runs one small batch. Returns false when nothing is due. */
export async function runStep(db: D1Database, ncbi: Ncbi, now: number, feedId?: number): Promise<boolean> {
  const job = await db
    .prepare(
      `SELECT j.*, f.query, f.history_from, f.keep_days FROM sync_jobs j JOIN feeds f ON f.id = j.feed_id
       WHERE f.paused = 0 AND j.not_before <= ?1 AND (?2 IS NULL OR j.feed_id = ?2) ORDER BY j.id LIMIT 1`,
    )
    .bind(now, feedId ?? null)
    .first<Job>()
  if (!job) return false
  try {
    await process(db, ncbi, job, now)
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error)
    const retryAfter = error instanceof NcbiError ? error.retryAfter * 1000 : 0
    const wait = Math.max(retryAfter, Math.min(2 ** job.attempts * 60_000, 6 * HOUR))
    await db.batch([
      db
        .prepare(`UPDATE sync_jobs SET attempts = attempts + 1, not_before = ?, last_error = ? WHERE id = ?`)
        .bind(now + wait, message, job.id),
      db.prepare(`UPDATE feeds SET last_error = ? WHERE id = ?`).bind(message, job.feed_id),
    ])
  }
  return true
}

export const unfetchedSaved = (db: D1Database) =>
  db
    .prepare(`SELECT pmid FROM article_state WHERE saved = 1 AND pmid NOT IN (SELECT pmid FROM articles) LIMIT ?`)
    .bind(BATCH)

/** Fetches saved articles that have no metadata yet, as after an import. */
export async function hydrateSaved(db: D1Database, ncbi: Ncbi): Promise<boolean> {
  const { results } = await unfetchedSaved(db).all<{ pmid: number }>()
  if (!results.length) return false
  const articles = await ncbi.fetchArticles(results.map((row) => row.pmid))
  const found = new Set(articles.map((article) => article.pmid))
  for (const { pmid } of results) {
    if (found.has(pmid)) continue
    articles.push({
      pmid, doi: null, title: `PMID ${pmid} is not available in PubMed`, journal: '', authors: [], published: '',
      added: '', abstract: [], types: [], notices: [],
    })
  }
  await storeArticles(db, articles).run()
  return true
}

/** Removes old unsaved metadata. Reading marks and saved articles stay. */
export async function cleanUp(db: D1Database, now: number): Promise<void> {
  const today = isoDay(now)
  const unsaved = `NOT EXISTS (SELECT 1 FROM article_state s WHERE s.pmid = articles.pmid AND s.saved = 1)`
  await db.batch([
    db
      .prepare(
        `DELETE FROM feed_articles WHERE EXISTS (
           SELECT 1 FROM articles JOIN feeds f ON f.id = feed_articles.feed_id
           WHERE articles.pmid = feed_articles.pmid AND articles.added < date(?, '-' || f.keep_days || ' days') AND ${unsaved})`,
      )
      .bind(today),
    db
      .prepare(
        `DELETE FROM articles WHERE added < ? AND ${unsaved}
           AND NOT EXISTS (SELECT 1 FROM feed_articles f WHERE f.pmid = articles.pmid)`,
      )
      .bind(shift(today, -90)),
    db.prepare(`DELETE FROM applied_ops WHERE applied_at < ?`).bind(now - 30 * DAY),
    db.prepare(`DELETE FROM usage WHERE day < ?`).bind(shift(today, -30)),
  ])
}
