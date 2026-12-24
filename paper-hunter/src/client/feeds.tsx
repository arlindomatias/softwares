import { useState, type FormEvent } from 'react'
import { buildQuery, type SimpleSearch } from '../shared/query.ts'
import type { ArticleItem, Feed, Preview } from '../shared/types.ts'
import { api, messageOf } from './api.ts'
import { spine } from './articles.tsx'
import { Results } from './explore.tsx'
import { formatDate, formatTime, plural } from './format.ts'

function status(feed: Feed): string {
  if (feed.paused) return 'Paused'
  if (feed.lastError) return 'Update failed. Showing previous results.'
  if (feed.updating) return 'Updating'
  return feed.completedAt ? `Updated ${formatTime(feed.completedAt)}` : 'Waiting for the first update'
}

export function FeedList(props: {
  feeds: Feed[]
  go: (path: string) => void
  onChange: (startUpdate?: number) => Promise<void>
}) {
  const [error, setError] = useState('')
  const act = async (action: () => Promise<unknown>) => {
    try {
      await action()
      setError('')
      await props.onChange()
    } catch (reason) {
      setError(messageOf(reason))
    }
  }
  return (
    <>
      <header className="page-head">
        <h1>My feeds</h1>
        <button className="primary" onClick={() => props.go('/feeds/new')}>Create feed</button>
      </header>
      {error && <p className="notice" role="alert">{error}</p>}
      {props.feeds.length === 0 && (
        <div className="empty">
          <p>You do not follow anything yet. Find a journal in Explore, or create a feed from a search.</p>
          <button className="quiet" onClick={() => props.go('/explore')}>Find a journal</button>
        </div>
      )}
      <ul className="rows feeds">
        {props.feeds.map((feed) => (
          <li key={feed.id}>
            <span className={`feed-spine ${spine(feed.id)}`} aria-hidden="true" />
            <div>
              <h3><button className="open" onClick={() => props.go(`/feeds/${feed.id}`)}>{feed.name}</button></h3>
              <p className="hint">{plural(feed.unread, 'unread article')} of {feed.total.toLocaleString('en')}</p>
              <p className={feed.lastError && !feed.paused ? 'hint failed' : 'hint'}>{status(feed)}</p>
              {feed.lastError && !feed.paused && <p className="hint">{feed.lastError}</p>}
              {feed.partial && <p className="hint failed">Partial coverage. PubMed limits large results, so use a more specific search.</p>}
              <div className="actions">
                <button className="quiet" onClick={() => props.go(`/feeds/${feed.id}/edit`)}>Edit</button>
                <button className="quiet" onClick={() => void act(() => api(`/api/feeds/${feed.id}`, 'PATCH', { paused: !feed.paused }))}>
                  {feed.paused ? 'Resume' : 'Pause'}
                </button>
                <button
                  className="quiet"
                  onClick={() => {
                    if (confirm(`Unfollow ${feed.name}? Saved articles stay in your library.`)) void act(() => api(`/api/feeds/${feed.id}`, 'DELETE'))
                  }}
                >
                  Unfollow
                </button>
              </div>
            </div>
          </li>
        ))}
      </ul>
    </>
  )
}

export function FeedForm(props: {
  feed?: Feed
  feeds: Feed[]
  openPmid: number | null
  onOpen: (item: ArticleItem) => void
  onDone: (id: number, startUpdate: boolean) => void
  onCancel: () => void
}) {
  const { feed } = props
  const [name, setName] = useState(feed?.name ?? '')
  const [advanced, setAdvanced] = useState(!!feed)
  const [raw, setRaw] = useState(feed?.query ?? '')
  const [simple, setSimple] = useState<SimpleSearch>({ all: '', any: '', none: '', field: 'tiab' })
  const [historyFrom, setHistoryFrom] = useState(feed?.historyFrom ?? '')
  const [preview, setPreview] = useState<{ query: string; result: Preview } | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const query = advanced ? raw.trim() : buildQuery(simple)
  const isJournal = feed?.kind === 'journal'
  const checked = isJournal || query === feed?.query || preview?.query === query

  const attempt = async (action: () => Promise<void>) => {
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (reason) {
      setError(messageOf(reason))
    }
    setBusy(false)
  }
  const save = (event: FormEvent) => {
    event.preventDefault()
    void attempt(async () => {
      if (!feed) {
        const { id } = await api<{ id: number }>('/api/feeds', 'POST', { name, kind: 'search', query })
        return props.onDone(id, true)
      }
      const change = {
        name,
        ...(query !== feed.query && { query }),
        ...(historyFrom !== feed.historyFrom && { historyFrom }),
      }
      await api(`/api/feeds/${feed.id}`, 'PATCH', change)
      props.onDone(feed.id, 'query' in change || 'historyFrom' in change)
    })
  }
  const text = (key: 'all' | 'any' | 'none', label: string) => (
    <label>
      {label}
      <input value={simple[key]} onChange={(event) => setSimple({ ...simple, [key]: event.target.value })} />
    </label>
  )

  return (
    <>
      <header className="page-head"><h1>{feed ? 'Edit feed' : 'Create feed'}</h1></header>
      <form className="form" onSubmit={save}>
        <label>Feed name<input value={name} required onChange={(event) => setName(event.target.value)} /></label>
        {!isJournal && (
          <>
            <div className="switch" role="group" aria-label="Search mode">
              <button type="button" aria-pressed={!advanced} onClick={() => setAdvanced(false)}>Simple search</button>
              <button type="button" aria-pressed={advanced} onClick={() => { setRaw(raw || query); setAdvanced(true) }}>Advanced search</button>
            </div>
            {advanced ? (
              <label>
                PubMed search
                <textarea rows={4} value={raw} spellCheck={false} onChange={(event) => setRaw(event.target.value)} />
              </label>
            ) : (
              <>
                <p className="hint">Separate terms with commas.</p>
                {text('all', 'All of these terms')}
                {text('any', 'Any of these terms')}
                {text('none', 'None of these terms')}
                <label>
                  Look in
                  <select value={simple.field} onChange={(event) => setSimple({ ...simple, field: event.target.value as SimpleSearch['field'] })}>
                    <option value="tiab">Title and abstract</option>
                    <option value="ti">Title only</option>
                  </select>
                </label>
              </>
            )}
            {query && !advanced && <p className="hint">PubMed search: <code>{query}</code></p>}
            <p className="hint">Filters by MeSH term or publication type can miss recent articles that PubMed has not indexed yet.</p>
          </>
        )}
        {feed && (
          <label>
            Show articles added since
            <input type="date" value={historyFrom} max={new Date().toISOString().slice(0, 10)} required onChange={(event) => setHistoryFrom(event.target.value)} />
          </label>
        )}
        {error && <p className="notice" role="alert">{error}</p>}
        <div className="actions">
          {!isJournal && (
            <button
              type="button"
              disabled={busy || !query}
              onClick={() => void attempt(async () => setPreview({ query, result: await api<Preview>(`/api/search?q=${encodeURIComponent(query)}`) }))}
            >
              Preview results
            </button>
          )}
          <button className="primary" disabled={busy || !query || !checked}>{feed ? 'Save changes' : 'Create feed'}</button>
          <button type="button" className="quiet" onClick={props.onCancel}>Cancel</button>
        </div>
        {!checked && query && <p className="hint">Preview the results before saving.</p>}
      </form>
      {preview && <Results key={preview.query} query={preview.query} first={preview.result} feeds={props.feeds} openPmid={props.openPmid} onOpen={props.onOpen} />}
    </>
  )
}

export function FeedHeader({ feed }: { feed: Feed }) {
  return <p className="hint">Covers articles added since {formatDate(feed.historyFrom)}. {status(feed)}</p>
}
