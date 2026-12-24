import '@fontsource-variable/commissioner/wght.css'
import '@fontsource-variable/literata/wght.css'
import './styles.css'
import { StrictMode, useCallback, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import type { ArticleItem, Feed, Settings as SettingsData } from '../shared/types.ts'
import { api, ApiError, messageOf, OFFLINE } from './api.ts'
import { Reader, StoredList } from './articles.tsx'
import { Explore } from './explore.tsx'
import { FeedForm, FeedHeader, FeedList } from './feeds.tsx'
import { formatTime } from './format.ts'
import { local } from './local.ts'
import { currentState, flush, loadPending, mark, resolveConflict, syncLibrary, useMarks } from './marks.ts'
import { Settings } from './settings.tsx'

const TABS = [
  ['/', 'Home'],
  ['/explore', 'Explore'],
  ['/feeds', 'My feeds'],
  ['/library', 'Library'],
  ['/settings', 'Settings'],
] as const

function usePath() {
  const [path, setPath] = useState(location.pathname)
  useEffect(() => {
    const update = () => setPath(location.pathname)
    window.addEventListener('popstate', update)
    return () => window.removeEventListener('popstate', update)
  }, [])
  const go = useCallback((next: string) => {
    if (next !== location.pathname) history.pushState(null, '', next)
    setPath(next)
  }, [])
  return [path, go] as const
}

function Conflicts() {
  const { conflicts } = useMarks()
  return conflicts.map((conflict) => {
    const { field, value } = conflict.change
    const now = field === 'saved' ? (value ? 'not in your library' : 'in your library') : value ? 'unread' : 'read'
    return (
      <div key={conflict.change.id} className="notice conflict" role="alert">
        <p>Another device changed “{conflict.title}”. It is now {now}.</p>
        <div className="actions">
          <button className="primary" onClick={() => resolveConflict(conflict, true)}>Apply my change</button>
          <button className="quiet" onClick={() => resolveConflict(conflict, false)}>Keep as it is</button>
        </div>
      </div>
    )
  })
}

function App() {
  const [path, go] = usePath()
  const [feeds, setFeeds] = useState<Feed[]>([])
  const [needsKey, setNeedsKey] = useState(false)
  const [version, setVersion] = useState(0)
  const [unreadOnly, setUnreadOnly] = useState(false)
  const [libraryText, setLibraryText] = useState('')
  const [updating, setUpdating] = useState(false)
  const [error, setError] = useState('')
  const [open, setOpen] = useState<ArticleItem | null>(null)
  const { pending } = useMarks()
  const running = useRef(false)

  const loadFeeds = useCallback(async () => {
    try {
      setFeeds(await api<Feed[]>('/api/feeds'))
      setNeedsKey(!(await api<SettingsData>('/api/settings')).hasApiKey)
      setError('')
    } catch (reason) {
      setError(messageOf(reason))
    }
  }, [])
  const reload = useCallback(async () => {
    await flush()
    await loadFeeds()
    setVersion((v) => v + 1)
  }, [loadFeeds])

  const update = useCallback(
    async (feed?: number, start = true) => {
      if (running.current) return
      running.current = true
      setUpdating(true)
      try {
        let more = true
        let paused: number | null = null
        for (let step = 0; more && step < 100; step++) {
          const result = await api<{ more: boolean; waitUntil: number | null }>('/api/refresh', 'POST', { feed, start: start && step === 0 })
          more = result.more
          paused ??= result.waitUntil
          if (step % 5 === 0) await reload()
        }
        await reload()
        setError(paused ? `PubMed asked for a pause. Some feeds can update after ${formatTime(paused)}.` : '')
      } catch (reason) {
        setError(messageOf(reason))
      }
      running.current = false
      setUpdating(false)
    },
    [reload],
  )

  useEffect(() => {
    void loadPending().then(reload).then(syncLibrary).catch(() => {})
    const visible = () => document.visibilityState === 'visible' && void reload()
    const online = () => void reload()
    document.addEventListener('visibilitychange', visible)
    window.addEventListener('online', online)
    return () => {
      document.removeEventListener('visibilitychange', visible)
      window.removeEventListener('online', online)
    }
  }, [reload])

  // The open article is a history entry, so the phone's back gesture closes it.
  useEffect(() => {
    const back = () => setOpen(null)
    const key = (event: KeyboardEvent) => event.key === 'Escape' && history.state?.article && history.back()
    window.addEventListener('popstate', back)
    window.addEventListener('keydown', key)
    return () => {
      window.removeEventListener('popstate', back)
      window.removeEventListener('keydown', key)
    }
  }, [])
  const openArticle = (item: ArticleItem) => {
    mark(item, 'read', true)
    if (history.state?.article) history.replaceState({ article: item.pmid }, '')
    else history.pushState({ article: item.pmid }, '')
    setOpen(item)
  }
  const navigate = (next: string) => {
    setOpen(null)
    go(next)
    void flush().then(loadFeeds)
  }

  const list = { feeds, openPmid: open?.pmid ?? null, onOpen: openArticle }
  const [, feedId, action] = path.match(/^\/feeds\/(\d+)(\/edit)?$/) ?? []
  const feed = feeds.find((f) => f.id === Number(feedId))
  const failed = feeds.filter((f) => f.lastError && !f.paused)
  const refresh = (id?: number) => (
    <button disabled={updating || needsKey} onClick={() => void update(id)}>{updating ? 'Updating' : 'Refresh'}</button>
  )
  const readFilter = (
    <div className="switch" role="group" aria-label="Show">
      <button aria-pressed={!unreadOnly} onClick={() => setUnreadOnly(false)}>All</button>
      <button aria-pressed={unreadOnly} onClick={() => setUnreadOnly(true)}>Unread</button>
    </div>
  )

  let page
  if (path === '/explore') {
    page = <Explore {...list} onFollowed={(id) => { void loadFeeds(); void update(id, false) }} />
  } else if (path === '/feeds') {
    page = <FeedList feeds={feeds} go={navigate} onChange={reload} />
  } else if (path === '/feeds/new' || (feed && action)) {
    page = (
      <FeedForm
        key={path} feed={feed} {...list} onCancel={() => navigate('/feeds')}
        onDone={(id, start) => { navigate(`/feeds/${id}`); void loadFeeds(); if (start) void update(id, false) }}
      />
    )
  } else if (feed) {
    page = (
      <>
        <header className="page-head"><h1>{feed.name}</h1><div className="actions">{readFilter}{refresh(feed.id)}</div></header>
        <FeedHeader feed={feed} />
        <StoredList
          {...list} byDay version={version} query={`feed=${feed.id}${unreadOnly ? '&unread=1' : ''}`}
          empty={<p>{feed.updating ? 'Collecting articles from PubMed.' : 'No matches found'}</p>}
        />
      </>
    )
  } else if (path === '/library') {
    const text = libraryText.trim()
    page = (
      <>
        <header className="page-head"><h1>Library</h1></header>
        <form className="search" onSubmit={(event) => event.preventDefault()}>
          <label htmlFor="library">Title, author or journal</label>
          <input id="library" type="search" value={libraryText} onChange={(event) => setLibraryText(event.target.value)} />
        </form>
        <StoredList
          {...list} version={version} query={`saved=1${text ? `&q=${encodeURIComponent(text)}` : ''}`} offline={offlineLibrary}
          filter={(item) =>
            currentState(item).saved &&
            [item.title, item.authors.join(' '), item.journal].some((value) => value.toLowerCase().includes(text.toLowerCase()))
          }
          empty={<p>{text ? 'No matches found' : 'Articles you save appear here, on all your devices.'}</p>}
        />
      </>
    )
  } else if (path === '/settings') {
    page = <Settings onChange={async () => { await reload(); void update() }} />
  } else {
    page = (
      <>
        <header className="page-head"><h1>Home</h1><div className="actions">{readFilter}{refresh()}</div></header>
        {failed.length > 0 && (
          <p className="notice">Update failed. Showing previous results. Affected: {failed.map((f) => f.name).join(', ')}.</p>
        )}
        <StoredList
          {...list} byDay version={version} query={unreadOnly ? 'unread=1' : ''}
          empty={
            feeds.length ? <p>{unreadOnly ? 'You have read everything.' : 'No articles yet. Refresh to collect them from PubMed.'}</p> : (
              <>
                <p>Follow a journal or create a feed, and new articles appear here.</p>
                <button className="primary" onClick={() => navigate('/explore')}>Find a journal</button>
              </>
            )
          }
        />
      </>
    )
  }

  const tab = path === '/' ? '/' : `/${path.split('/')[1]}`
  return (
    <div className={open ? 'app reading' : 'app'}>
      <nav aria-label="Main">
        <p className="brand">Paper Hunter</p>
        {TABS.map(([target, label]) => (
          <a
            key={target} href={target} aria-current={tab === target ? 'page' : undefined}
            onClick={(event) => {
              if (event.metaKey || event.ctrlKey) return
              event.preventDefault()
              navigate(target)
            }}
          >
            {label}
          </a>
        ))}
        {pending > 0 && <p className="pending" role="status">Pending sync</p>}
      </nav>
      <main key={path}>
        <Conflicts />
        {needsKey && path !== '/settings' && (
          <div className="notice">
            <p>Add your NCBI API key to start collecting articles.</p>
            <button className="primary" onClick={() => navigate('/settings')}>Open Settings</button>
          </div>
        )}
        {error && path !== '/library' && <p className="notice" role="alert">{error}</p>}
        {page}
      </main>
      <aside aria-label="Article">
        {open ? <Reader key={open.pmid} item={open} feeds={feeds} onClose={() => history.back()} /> : <p className="empty">Choose an article to read it here.</p>}
      </aside>
    </div>
  )
}

const offlineLibrary = async () => (await local.saved()).sort((a, b) => b.added.localeCompare(a.added) || b.pmid - a.pmid)

function Root() {
  const [session, setSession] = useState<'checking' | 'in' | 'out'>('checking')
  useEffect(() => {
    const signedOut = () => setSession('out')
    window.addEventListener('signed-out', signedOut)
    api('/api/settings')
      .then(async () => {
        await local.setSignedIn()
        setSession('in')
      })
      .catch(async (error) => {
        if (error instanceof ApiError && error.status !== 401) {
          setSession(error.status !== OFFLINE || (await local.signedIn()) ? 'in' : 'out')
        }
      })
    return () => window.removeEventListener('signed-out', signedOut)
  }, [])
  if (session === 'checking') return null
  if (session === 'in') return <App />
  const result = new URLSearchParams(location.search).get('login')
  return (
    <main className="welcome">
      <div className="shelf" aria-hidden="true">{Array.from({ length: 8 }, (_, i) => <span key={i} className={`spine-${i}`} />)}</div>
      <h1>Paper Hunter</h1>
      <p>New articles from the journals and searches you follow in PubMed.</p>
      {result && (
        <p className="notice" role="alert">
          {result === 'denied' ? 'This Google account does not own this installation.' : 'Sign-in did not finish. Try again.'}
        </p>
      )}
      <a className="primary" href="/auth/login">Sign in with Google</a>
    </main>
  )
}

createRoot(document.getElementById('root')!).render(<StrictMode><Root /></StrictMode>)
if (import.meta.env.PROD && 'serviceWorker' in navigator) void navigator.serviceWorker.register('/sw.js')
