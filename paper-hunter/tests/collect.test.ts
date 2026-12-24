import { afterAll, beforeAll, beforeEach, expect, test } from 'vitest'
import { cleanUp, planJobs, runStep, skipWait, unfetchedSaved } from '../src/worker/collect.ts'
import { Ncbi } from '../src/worker/ncbi.ts'
import { openDatabase } from './db.ts'

const NOW = Date.parse('2026-12-24T12:00:00Z')
let db: D1Database
let dispose: () => Promise<void>

beforeAll(async () => {
  ;({ db, dispose } = await openDatabase())
})
afterAll(() => dispose())

/** PubMed stand-in: a list of records with creation dates. */
let records: { pmid: number; day: string }[]
let fail: (endpoint: string, call: number) => Response | null
let calls: { endpoint: string; body: URLSearchParams }[]

const ncbi = new Ncbi({
  fetch: (async (url: string, init: { body: URLSearchParams }) => {
    const endpoint = url.split('/').at(-1)!
    calls.push({ endpoint, body: init.body })
    const failure = fail(endpoint, calls.length)
    if (failure) return failure
    if (endpoint === 'esearch.fcgi') {
      const [, from, to] = init.body.get('term')!.match(/AND (\S+):(\S+)\[(?:crdt|lr)\]$/)!
      const hits = records.filter((r) => r.day >= from!.replaceAll('/', '-') && r.day <= to!.replaceAll('/', '-'))
      const start = +init.body.get('retstart')!
      const idlist = hits.slice(start, start + +init.body.get('retmax')!).map((r) => String(r.pmid))
      return Response.json({ esearchresult: { count: String(hits.length), idlist, querytranslation: '' } })
    }
    const body = init.body.get('id')!.split(',').map((id) =>
      `<PubmedArticle><PMID Version="1">${id}</PMID><Article PubModel="Print"><ArticleTitle>T${id}</ArticleTitle></Article></PubmedArticle>`)
    return new Response(`<PubmedArticleSet>${body.join('')}</PubmedArticleSet>`)
  }) as unknown as typeof fetch,
})

const days = (n: number, day = '2026-12-10', from = 1) => Array.from({ length: n }, (_, i) => ({ pmid: from + i, day }))
const count = async (table: string) => (await db.prepare(`SELECT COUNT(*) AS n FROM ${table}`).first<number>('n'))!
const feed = (id = 1) => db.prepare('SELECT * FROM feeds WHERE id = ?').bind(id).first<any>()
const drain = async (now = NOW) => {
  let steps = 0
  while (await runStep(db, ncbi, now)) steps++
  return steps
}

beforeEach(async () => {
  calls = []
  fail = () => null
  await db.batch(['sync_jobs', 'feed_articles', 'articles', 'feeds'].map((t) => db.prepare(`DELETE FROM ${t}`)))
  await db.prepare(`INSERT INTO feeds (id, name, kind, query, history_from) VALUES (1, 'A', 'search', 'a', '2026-11-24'), (2, 'B', 'search', 'b', '2026-11-24')`).run()
  await db.prepare('UPDATE feeds SET paused = 1 WHERE id = 2').run()
})

test('collects every page and stores each article once', async () => {
  records = days(120)
  await planJobs(db, NOW)
  expect(await drain()).toBe(5)
  expect([await count('articles'), await count('feed_articles')]).toEqual([120, 120])
  expect(await feed()).toMatchObject({ covered_to: '2026-12-24', completed_at: NOW, partial: 0, last_error: null })

  await db.prepare('UPDATE feeds SET paused = 0').run()
  await planJobs(db, NOW)
  calls = []
  await drain()
  expect([await count('articles'), await count('feed_articles')]).toEqual([120, 240])
  expect(calls.every((c) => c.endpoint === 'esearch.fcgi')).toBe(true)
})

test('waits six hours, then repeats the last 48 hours', async () => {
  records = days(1)
  await planJobs(db, NOW)
  await drain()
  await planJobs(db, NOW + 5 * 3600_000)
  expect(await count('sync_jobs')).toBe(0)
  await planJobs(db, NOW + 6 * 3600_000)
  await planJobs(db, NOW + 6 * 3600_000)
  const { results } = await db.prepare('SELECT date_from, date_to FROM sync_jobs').all()
  expect(results).toEqual([{ date_from: '2026-12-22', date_to: '2026-12-24' }])
})

test('resumes after a failure in the middle without losing results', async () => {
  records = days(120)
  await planJobs(db, NOW)
  fail = (_, call) => (call === 4 ? new Response('', { status: 429, headers: { 'retry-after': '300' } }) : null)
  await drain()
  expect(await count('articles')).toBe(25)
  expect(await feed()).toMatchObject({ completed_at: null, last_error: 'PubMed returned HTTP 429' })
  expect(await runStep(db, ncbi, NOW + 299_000)).toBe(false)
  await drain(NOW + 300_000)
  expect(await count('articles')).toBe(120)
  expect(await feed()).toMatchObject({ completed_at: NOW + 300_000, last_error: null })
})

test('tries again when PubMed is briefly down', async () => {
  records = days(1)
  fail = (_, call) => (call <= 2 ? new Response('', { status: 502 }) : null)
  expect((await ncbi.search('a', { type: 'crdt', from: '2026-12-01', to: '2026-12-24' }, 0, 5)).pmids).toEqual([1])
  expect(calls).toHaveLength(3)
})

test('gives up after two more tries, and at once on other errors', async () => {
  const search = () => ncbi.search('a', { type: 'crdt', from: '2026-12-01', to: '2026-12-24' }, 0, 5)
  fail = () => new Response('', { status: 503 })
  await expect(search()).rejects.toThrow('HTTP 503')
  expect(calls).toHaveLength(3)
  calls = []
  fail = () => new Response('', { status: 400 })
  await expect(search()).rejects.toThrow('HTTP 400')
  expect(calls).toHaveLength(1)
})

test('a manual refresh skips the wait after a failure but not a pause PubMed asked for', async () => {
  records = days(1)
  await planJobs(db, NOW)
  const wait = (error: string) =>
    db.prepare('UPDATE sync_jobs SET not_before = ?, last_error = ?').bind(NOW + 60_000, error).run()
  await wait('PubMed returned HTTP 429')
  expect(await skipWait(db, NOW, 1)).toBe(NOW + 60_000)
  expect(await runStep(db, ncbi, NOW)).toBe(false)
  await wait('PubMed returned HTTP 502')
  expect(await skipWait(db, NOW, 1)).toBe(null)
  expect(await runStep(db, ncbi, NOW)).toBe(true)
  expect(await count('articles')).toBe(1)
})

test('rejects a truncated answer', async () => {
  records = days(1)
  await planJobs(db, NOW)
  fail = (endpoint) => (endpoint === 'efetch.fcgi' ? new Response('<PubmedArticleSet><PubmedArticle>') : null)
  await drain()
  expect(await count('feed_articles')).toBe(0)
  expect((await feed()).last_error).toBe('PubMed returned an incomplete answer')
})

test('splits a window above the PubMed limit', async () => {
  records = [...days(6000, '2026-11-25'), ...days(6000, '2026-12-20', 6001)]
  await planJobs(db, NOW)
  await runStep(db, ncbi, NOW)
  const { results } = await db.prepare('SELECT date_from, date_to, round_to FROM sync_jobs ORDER BY date_from').all()
  expect(results).toEqual([
    { date_from: '2026-11-24', date_to: '2026-12-09', round_to: '2026-12-24' },
    { date_from: '2026-12-10', date_to: '2026-12-24', round_to: '2026-12-24' },
  ])
  expect((await feed()).partial).toBe(0)
})

test('marks partial coverage when one day exceeds the limit', async () => {
  records = days(10_000, '2026-12-24')
  await db.prepare(`UPDATE feeds SET history_from = '2026-12-24'`).run()
  await planJobs(db, NOW)
  await db.prepare('UPDATE sync_jobs SET position = 9975').run()
  expect(await drain()).toBe(1)
  expect(calls[0]!.body.get('retmax')).toBe('24')
  expect(await feed()).toMatchObject({ partial: 1, completed_at: NOW })
})

test('discards a late answer after the feed is removed', async () => {
  records = days(3)
  await planJobs(db, NOW)
  fail = () => null
  const slow = new Ncbi({
    fetch: (async (url: string, init: any) => {
      await db.batch([db.prepare('DELETE FROM sync_jobs'), db.prepare('DELETE FROM feeds WHERE id = 1')])
      return (ncbi as any).options.fetch(url, init)
    }) as unknown as typeof fetch,
  })
  await runStep(db, slow, NOW)
  expect(await count('feed_articles')).toBe(0)
})

test('reviews changed records weekly', async () => {
  records = days(2)
  await planJobs(db, NOW)
  await drain()
  await db.prepare(`UPDATE articles SET title = 'old'`).run()
  const later = NOW + 7 * 86400_000
  records = days(2, '2026-12-28')
  await planJobs(db, later)
  await drain(later)
  expect(await db.prepare('SELECT title FROM articles WHERE pmid = 1').first('title')).toBe('T1')
  expect((await feed()).revised_at).toBe(later)
  const reviews = calls.map((c) => c.body.get('term') ?? '').filter((term) => term.includes('[lr]'))
  expect(reviews[0]).toContain('(a) AND 2026/11/24:3000[crdt]')
})

test('clean-up keeps saved articles and recent history', async () => {
  records = days(3)
  await planJobs(db, NOW)
  await drain()
  await db.batch([
    db.prepare(`UPDATE articles SET added = '2026-01-01T00:00' WHERE pmid < 3`),
    db.prepare(`UPDATE articles SET added = '2026-12-10T00:00' WHERE pmid = 3`),
    db.prepare('INSERT INTO article_state (pmid, saved) VALUES (1, 1)'),
  ])
  await cleanUp(db, NOW)
  const { results } = await db.prepare('SELECT pmid FROM articles ORDER BY pmid').all()
  expect(results).toEqual([{ pmid: 1 }, { pmid: 3 }])
  expect(await count('feed_articles')).toBe(2)
})

test('the check for saved articles does not read every reading mark', async () => {
  await db.prepare('DELETE FROM article_state').run()
  await db
    .prepare(
      `WITH RECURSIVE n (i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 1000)
       INSERT INTO article_state (pmid, read, saved) SELECT i, 1, i = 1000 FROM n`,
    )
    .run()
  const { results, meta } = await unfetchedSaved(db).all()
  expect(results).toEqual([{ pmid: 1000 }])
  expect(meta.rows_read).toBeLessThan(10)
  await db.prepare('DELETE FROM article_state').run()
})
