import { afterAll, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import type { ArticlePage, Backup, Feed, StateResult, Usage } from '../src/shared/types.ts'
import type { Env } from '../src/worker/env.ts'
import worker from '../src/worker/index.ts'
import { decrypt } from '../src/worker/settings.ts'
import { openDatabase } from './db.ts'

const ORIGIN = 'https://hunter.test'
let env: Env
let dispose: () => Promise<void>
let cookie = ''
let google = { sub: '1', email: 'owner@example.org' }

beforeAll(async () => {
  const opened = await openDatabase()
  dispose = opened.dispose
  env = { DB: opened.db, APP_SECRET: 'test-secret', OWNER_EMAIL: 'Owner@example.org', GOOGLE_CLIENT_ID: 'client', GOOGLE_CLIENT_SECRET: 's' }
})
afterAll(() => dispose())

const record = (id: string) => `<PubmedArticle><PMID Version="1">${id}</PMID><Article PubModel="Print"><Journal><Title>J</Title></Journal>
  <ArticleTitle>Title ${id}</ArticleTitle></Article><PubMedPubDate PubStatus="entrez"><Year>2026</Year><Month>12</Month><Day>${id.slice(-1)}</Day></PubMedPubDate></PubmedArticle>`

vi.stubGlobal('fetch', async (input: string, init?: { body: URLSearchParams }) => {
  const url = String(input)
  if (url.includes('oauth2.googleapis.com')) {
    const claims = { aud: 'client', iss: 'https://accounts.google.com', exp: Date.now() / 1000 + 60, email_verified: true, ...google }
    return Response.json({ id_token: `x.${btoa(JSON.stringify(claims))}.x` })
  }
  if (url.includes('unpaywall')) return new Response('', { status: 404 })
  if (url.includes('idconv')) return Response.json({ records: [{ pmcid: 'PMC7' }] })
  if (init!.body.get('api_key') === 'bad') return new Response('', { status: 400 })
  if (url.endsWith('esearch.fcgi')) {
    const ids = +init!.body.get('retmax')! ? ['11', '12', '13'] : []
    return Response.json({ esearchresult: { count: '3', idlist: ids, querytranslation: 't' } })
  }
  return new Response(`<PubmedArticleSet>${init!.body.get('id')!.split(',').map(record).join('')}</PubmedArticleSet>`)
})

const tasks: Promise<unknown>[] = []
const call = (path: string, method = 'GET', body?: unknown, headers: Record<string, string> = {}) =>
  worker.fetch(
    new Request(ORIGIN + path, {
      method,
      headers: { cookie, ...(method !== 'GET' && { origin: ORIGIN }), ...headers },
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
    env,
    { waitUntil: (task: Promise<unknown>) => tasks.push(task) } as unknown as ExecutionContext,
  )
const json = async <T>(response: Response | Promise<Response>) => (await (await response).json()) as T
const cookies = (response: Response) => response.headers.getSetCookie().map((c) => c.split(';')[0]).join('; ')

async function login() {
  const start = await call('/auth/login')
  const state = new URL(start.headers.get('location')!).searchParams.get('state')
  return call(`/auth/callback?code=c&state=${state}`, 'GET', undefined, { cookie: cookies(start) })
}

beforeEach(async () => {
  await Promise.all(tasks.splice(0))
  const tables = ['sync_jobs', 'feed_articles', 'articles', 'feeds', 'article_state', 'applied_ops', 'settings', 'usage']
  await env.DB.batch(tables.map((t) => env.DB.prepare(`DELETE FROM ${t}`)))
  google = { sub: '1', email: 'owner@example.org' }
  cookie = cookies(await login())
  await call('/api/settings', 'PUT', { apiKey: 'good-key' })
})

async function follow() {
  const { id } = await json<{ id: number }>(call('/api/feeds', 'POST', { name: 'Gut', kind: 'search', query: 'gut' }))
  while ((await json<{ more: boolean }>(call('/api/refresh', 'POST', { feed: id }))).more);
  return id
}

test('refuses visitors, other accounts and forged sessions', async () => {
  const owner = cookie
  cookie = ''
  for (const path of ['feeds', 'articles', 'settings', 'export']) expect((await call(`/api/${path}`)).status).toBe(401)
  expect((await call('/api/refresh', 'POST', {})).status).toBe(401)
  cookie = owner.replace('=1', '=2')
  expect((await call('/api/feeds')).status).toBe(401)

  google = { sub: '2', email: 'other@example.org' }
  const denied = await login()
  expect(denied.headers.get('location')).toBe('/?login=denied')
  expect(cookies(denied)).not.toContain('session')
  google = { sub: '2', email: 'owner@example.org' }
  expect((await login()).headers.get('location')).toBe('/?login=denied')
})

test('refuses a login with the wrong state and changes from other sites', async () => {
  const start = await call('/auth/login')
  const forged = await call('/auth/callback?code=c&state=wrong', 'GET', undefined, { cookie: cookies(start) })
  expect(forged.headers.get('location')).toBe('/?login=failed')
  expect((await call('/api/feeds', 'POST', {}, { origin: 'https://evil.test' })).status).toBe(403)
})

test('ignores development login outside localhost', async () => {
  env.DEV_LOGIN = 'true'
  expect((await call('/auth/login')).headers.get('location')).toContain('accounts.google.com')
  delete env.DEV_LOGIN
})

test('validates the NCBI key, stores it encrypted and never returns it', async () => {
  expect(await json(call('/api/settings', 'PUT', { apiKey: 'bad' }))).toEqual({ error: 'PubMed rejected this API key' })
  const stored = (await env.DB.prepare(`SELECT value FROM settings WHERE key = 'ncbi_key'`).first<string>('value'))!
  expect(stored).not.toContain('good-key')
  expect(await decrypt('test-secret', stored)).toBe('good-key')
  expect(await json(call('/api/settings'))).toEqual({ hasApiKey: true, email: '' })
})

test('requires a key before collecting', async () => {
  await env.DB.prepare(`DELETE FROM settings WHERE key = 'ncbi_key'`).run()
  const response = await call('/api/feeds', 'POST', { name: 'Gut', kind: 'search', query: 'gut' })
  expect([response.status, await response.json()]).toEqual([400, { error: 'Add your NCBI API key in Settings first' }])
})

test('shows an article of two feeds once and keeps saved articles after unfollowing', async () => {
  const first = await follow()
  const second = await follow()
  const page = await json<ArticlePage>(call('/api/articles'))
  expect(page.items.map((a) => a.pmid)).toEqual([13, 12, 11])
  expect(page.items[0]!.feedIds.sort()).toEqual([first, second].sort())
  await call('/api/state', 'POST', [{ id: 'a', pmid: 12, field: 'saved', value: true, base: 0 }])
  await call(`/api/feeds/${first}`, 'DELETE')
  expect((await json<ArticlePage>(call('/api/articles'))).items).toHaveLength(3)
  await call(`/api/feeds/${second}`, 'DELETE')
  expect((await json<ArticlePage>(call('/api/articles'))).items).toHaveLength(0)
  expect((await json<ArticlePage>(call('/api/articles?saved=1&q=TITLE'))).items.map((a) => a.pmid)).toEqual([12])
})

test('editing a search recollects it and keeps personal marks', async () => {
  const id = await follow()
  await call('/api/state', 'POST', [{ id: 'a', pmid: 11, field: 'read', value: true, base: 0 }])
  await call(`/api/feeds/${id}`, 'PATCH', { query: 'other' })
  expect((await json<Feed[]>(call('/api/feeds')))[0]).toMatchObject({ query: 'other', total: 0, updating: true })
  await call('/api/refresh', 'POST', {})
  expect((await json<Feed[]>(call('/api/feeds')))[0]).toMatchObject({ total: 3, unread: 2, updating: false })
  expect((await json<ArticlePage>(call('/api/articles?unread=1'))).items.map((a) => a.pmid)).toEqual([13, 12])
})

test('merges different fields, ignores repeats and reports conflicts', async () => {
  const send = (...changes: object[]) => json<StateResult[]>(call('/api/state', 'POST', changes))
  const save = { id: 'pc', pmid: 5, field: 'saved', value: true, base: 0 }
  await send({ id: 'phone', pmid: 5, field: 'read', value: true, base: 0 })
  expect((await send(save))[0]).toMatchObject({ read: true, saved: true, conflict: false })
  await send({ id: 'undo', pmid: 5, field: 'saved', value: false, base: 1 })
  expect((await send(save))[0]).toMatchObject({ saved: false, savedVersion: 2, conflict: false })
  expect((await send({ id: 'late', pmid: 5, field: 'saved', value: true, base: 0 }))[0]).toMatchObject({ saved: false, conflict: true })
  expect((await send({ id: 'mine', pmid: 5, field: 'saved', value: true, base: 2 }))[0]).toMatchObject({ saved: true, conflict: false })
})

test('restores a backup into an empty database without duplicates or secrets', async () => {
  await follow()
  await call('/api/state', 'POST', [{ id: 'a', pmid: 12, field: 'saved', value: true, base: 0 }])
  const text = await (await call('/api/export')).text()
  expect(text).not.toMatch(/key|owner|secret/i)
  const backup = JSON.parse(text) as Backup
  await env.DB.batch(['sync_jobs', 'feed_articles', 'articles', 'feeds', 'article_state'].map((t) => env.DB.prepare(`DELETE FROM ${t}`)))

  expect(await json(call('/api/import?preview=1', 'POST', backup))).toEqual({ feeds: 1, saved: 1, read: 0 })
  expect(await json(call('/api/feeds'))).toEqual([])
  await call('/api/import', 'POST', backup)
  expect(await json(call('/api/import', 'POST', backup))).toEqual({ feeds: 0, saved: 0, read: 0 })
  while ((await json<{ more: boolean }>(call('/api/refresh', 'POST', {}))).more);
  expect((await json<ArticlePage>(call('/api/articles?saved=1'))).items[0]).toMatchObject({ pmid: 12, title: 'Title 12' })
})

test('finds a free PDF through PubMed Central', async () => {
  await call('/api/settings', 'PUT', { email: 'reader@example.org' })
  expect(await json(call('/api/articles/11/pdf?doi=10.1/x'))).toEqual({ url: 'https://pmc.ncbi.nlm.nih.gov/articles/PMC7/pdf/' })
})

test('adds up the database rows used today', async () => {
  await Promise.all(tasks.splice(0))
  const before = await json<Usage>(call('/api/usage'))
  await Promise.all(tasks.splice(0))
  await call('/api/state', 'POST', [{ id: 'q', pmid: 11, field: 'read', value: true, base: 0 }])
  await Promise.all(tasks.splice(0))
  const after = await json<Usage>(call('/api/usage'))
  expect(after.read).toBeGreaterThan(before.read)
  expect(after.written).toBeGreaterThan(before.written + 2)
  expect((await call('/api/usage', 'GET', undefined, { cookie: '' })).status).toBe(401)
})
