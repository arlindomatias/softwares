import { Hono, type Context } from 'hono'
import type { Backup, FeedInput, StateChange } from '../shared/types.ts'
import { auth, ownerOnly, sameOrigin } from './auth.ts'
import { cleanUp, hydrateSaved, isoDay, planJobs, runStep, skipWait } from './collect.ts'
import type { Env } from './env.ts'
import { Ncbi, NcbiError } from './ncbi.ts'
import { findPdf } from './pdf.ts'
import { encrypt, getSetting, ncbiClient, setSetting } from './settings.ts'
import {
  applyChanges, createFeed, exportBackup, getArticle, importBackup, listArticles, listFeeds, removeFeed, updateFeed,
  withState,
} from './store.ts'
import { getUsage, measure } from './usage.ts'

type App = { Bindings: Env }
const app = new Hono<App>()
const api = new Hono<App>()

class InputError extends Error {}

async function ncbi(c: Context<App>): Promise<Ncbi> {
  const client = await ncbiClient(c.env)
  if (!client) throw new InputError('Add your NCBI API key in Settings first')
  return client
}

const required = (value: unknown, name: string): string => {
  if (typeof value !== 'string' || !value.trim()) throw new InputError(`${name} is required`)
  return value.trim()
}

app.use(sameOrigin)
app.route('/auth', auth)
app.onError((error, c) => {
  if (error instanceof InputError) return c.json({ error: error.message }, 400)
  if (error instanceof NcbiError) return c.json({ error: error.message }, 502)
  console.error(error)
  return c.json({ error: 'Something went wrong' }, 500)
})

api.use(ownerOnly)

api.get('/settings', async (c) =>
  c.json({ hasApiKey: !!(await getSetting(c.env.DB, 'ncbi_key')), email: (await getSetting(c.env.DB, 'email')) ?? '' }),
)

api.put('/settings', async (c) => {
  const { apiKey, email } = await c.req.json<{ apiKey?: string; email?: string }>()
  const statements = []
  if (apiKey !== undefined) {
    const key = required(apiKey, 'NCBI API key')
    try {
      await new Ncbi({ apiKey: key }).search('cancer', null, 0, 0)
    } catch (error) {
      if (error instanceof NcbiError && error.message.endsWith('HTTP 400')) throw new InputError('PubMed rejected this API key')
      throw error
    }
    statements.push(setSetting(c.env.DB, 'ncbi_key', await encrypt(c.env.APP_SECRET, key)))
  }
  if (email !== undefined) statements.push(setSetting(c.env.DB, 'email', email.trim()))
  if (statements.length) await c.env.DB.batch(statements)
  return c.body(null, 204)
})

api.get('/usage', async (c) => c.json(await getUsage(c.env.DB, Date.now())))

api.get('/journals', async (c) => c.json(await (await ncbi(c)).findJournals(required(c.req.query('q'), 'Journal'))))

api.get('/search', async (c) => {
  const client = await ncbi(c)
  const result = await client.search(required(c.req.query('q'), 'Search'), null, Number(c.req.query('from') ?? 0), 20)
  return c.json({ ...result, items: await withState(c.env.DB, await client.fetchArticles(result.pmids)) })
})

api.get('/feeds', async (c) => c.json(await listFeeds(c.env.DB)))

api.post('/feeds', async (c) => {
  const body = await c.req.json<FeedInput>()
  const input: FeedInput = {
    name: required(body.name, 'Name'),
    kind: body.kind === 'journal' ? 'journal' : 'search',
    query: required(body.query, 'Search'),
    nlmId: body.kind === 'journal' ? required(body.nlmId, 'Journal') : null,
  }
  const { count } = await (await ncbi(c)).search(input.query, null, 0, 0)
  if (input.kind === 'journal' && !count) throw new InputError('PubMed has no articles from this journal')
  const id = await createFeed(c.env.DB, input, Date.now())
  if (!id) throw new InputError('You already follow this journal')
  await planJobs(c.env.DB, Date.now(), id)
  return c.json({ id }, 201)
})

api.patch('/feeds/:id', async (c) => {
  const id = Number(c.req.param('id'))
  const body = await c.req.json<{ name?: string; query?: string; paused?: boolean; historyFrom?: string }>()
  if (body.name !== undefined) body.name = required(body.name, 'Name')
  if (body.query !== undefined) {
    body.query = required(body.query, 'Search')
    await (await ncbi(c)).search(body.query, null, 0, 0)
  }
  if (body.historyFrom !== undefined && !/^\d{4}-\d{2}-\d{2}$/.test(body.historyFrom)) throw new InputError('Invalid date')
  if (body.historyFrom && body.historyFrom > isoDay(Date.now())) throw new InputError('Invalid date')
  await updateFeed(c.env.DB, id, body, Date.now())
  if (body.query !== undefined || body.historyFrom !== undefined) await planJobs(c.env.DB, Date.now(), id)
  return c.body(null, 204)
})

api.delete('/feeds/:id', async (c) => {
  await removeFeed(c.env.DB, Number(c.req.param('id')))
  return c.body(null, 204)
})

/** One batch per request keeps each call inside the CPU limit. The client repeats while `more` is true. */
api.post('/refresh', async (c) => {
  const { feed, start } = await c.req.json<{ feed?: number; start?: boolean }>()
  const client = await ncbi(c)
  const now = Date.now()
  let waitUntil: number | null = null
  if (start) {
    waitUntil = await skipWait(c.env.DB, now, feed)
    const { results } = await c.env.DB.prepare('SELECT id FROM feeds WHERE paused = 0 AND (?1 IS NULL OR id = ?1)').bind(feed ?? null).all<{ id: number }>()
    for (const { id } of results) await planJobs(c.env.DB, now, id)
  }
  return c.json({ more: (await runStep(c.env.DB, client, now, feed)) || (await hydrateSaved(c.env.DB, client)), waitUntil })
})

api.get('/articles', async (c) => {
  const { feed, unread, saved, q, cursor } = c.req.query()
  return c.json(await listArticles(c.env.DB, { feed: Number(feed) || undefined, unread: !!unread, saved: !!saved, text: q, cursor }))
})

api.get('/articles/:pmid', async (c) => {
  const article = await getArticle(c.env.DB, Number(c.req.param('pmid')))
  return article ? c.json(article) : c.json({ error: 'Article not found' }, 404)
})

api.get('/articles/:pmid/pdf', async (c) => {
  const pmid = Number(c.req.param('pmid'))
  const url = await findPdf({ pmid, doi: c.req.query('doi') ?? null }, (await getSetting(c.env.DB, 'email')) ?? '')
  return c.json({ url })
})

api.post('/state', async (c) => {
  const changes = await c.req.json<StateChange[]>()
  const valid =
    Array.isArray(changes) &&
    changes.length <= 50 &&
    changes.every((x) => x.id && Number.isInteger(x.pmid) && ['read', 'saved'].includes(x.field) && typeof x.value === 'boolean')
  if (!valid) throw new InputError('Invalid changes')
  const results = await applyChanges(c.env.DB, changes, Date.now())
  // An article saved from a one-off search is not stored yet.
  const saved = changes.filter((x) => x.field === 'saved' && x.value).map((x) => x.pmid)
  if (saved.length) {
    const client = await ncbiClient(c.env)
    if (client) await hydrateSaved(c.env.DB, client).catch((error) => console.error(error))
  }
  return c.json(results)
})

api.get('/export', async (c) => c.json(await exportBackup(c.env.DB, Date.now())))

api.post('/import', async (c) => {
  const backup = await c.req.json<Backup>()
  if (backup?.app !== 'paper-hunter' || backup.version !== 1 || !Array.isArray(backup.feeds) || !Array.isArray(backup.articles)) {
    throw new InputError('This file is not a Paper Hunter backup')
  }
  return c.json(await importBackup(c.env.DB, backup, c.req.query('preview') === '1', Date.now()))
})

app.route('/api', api)

async function runSchedule(env: Env, now: number) {
  if (new Date(now).toISOString().slice(11, 16) === '04:00') return cleanUp(env.DB, now)
  const client = await ncbiClient(env)
  if (!client) return
  await planJobs(env.DB, now)
  if (!(await runStep(env.DB, client, now))) await hydrateSaved(env.DB, client)
}

export default {
  async fetch(request: Request, env, ctx) {
    const { db, save } = measure(env.DB)
    const response = await app.fetch(request, { ...env, DB: db }, ctx)
    ctx.waitUntil(save(Date.now()))
    return response
  },
  async scheduled(controller, env) {
    const { db, save } = measure(env.DB)
    try {
      await runSchedule({ ...env, DB: db }, controller.scheduledTime)
    } finally {
      await save(controller.scheduledTime)
    }
  },
} satisfies ExportedHandler<Env>
