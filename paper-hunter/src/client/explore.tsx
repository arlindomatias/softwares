import { useState, type FormEvent } from 'react'
import type { ArticleItem, Feed, Journal, Preview } from '../shared/types.ts'
import { api, messageOf } from './api.ts'
import { CardList } from './articles.tsx'
import { plural } from './format.ts'

interface ListProps {
  feeds: Feed[]
  openPmid: number | null
  onOpen: (item: ArticleItem) => void
}

/** One-off PubMed results, with the search PubMed actually ran. */
export function Results({ query, first, ...list }: ListProps & { query: string; first: Preview }) {
  const [result, setResult] = useState(first)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const more = async () => {
    setLoading(true)
    try {
      const next = await api<Preview>(`/api/search?q=${encodeURIComponent(query)}&from=${result.items.length}`)
      setResult({ ...result, items: [...result.items, ...next.items] })
      setError('')
    } catch (reason) {
      setError(messageOf(reason))
    }
    setLoading(false)
  }
  return (
    <section aria-label="Results">
      <p className="summary" role="status">{result.count ? `${plural(result.count, 'article')} in PubMed` : 'No matches found'}</p>
      <details className="translation"><summary>How PubMed read this search</summary><code>{result.translation}</code></details>
      {result.warnings.filter((text) => result.count || text !== 'No items found.').map((text) => (
        <p key={text} className="notice">PubMed did not recognize or ignored: {text}</p>
      ))}
      <CardList items={result.items} {...list} />
      {error && <p className="notice" role="alert">{error}</p>}
      {result.items.length < Math.min(result.count, 9999) && result.items.length > 0 && (
        <button className="more" disabled={loading} onClick={() => void more()}>{loading ? 'Loading' : 'Show more'}</button>
      )}
    </section>
  )
}

export function Explore({ onFollowed, ...list }: ListProps & { onFollowed: (id: number) => void }) {
  const [tab, setTab] = useState<'journals' | 'articles'>('journals')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [journals, setJournals] = useState<Journal[] | null>(null)
  const [preview, setPreview] = useState<{ query: string; result: Preview } | null>(null)

  const search = async (event: FormEvent) => {
    event.preventDefault()
    if (!text.trim()) return
    setBusy('search')
    setError('')
    try {
      const q = encodeURIComponent(text)
      if (tab === 'journals') setJournals(await api<Journal[]>(`/api/journals?q=${q}`))
      else setPreview({ query: text, result: await api<Preview>(`/api/search?q=${q}`) })
    } catch (reason) {
      setError(messageOf(reason))
    }
    setBusy('')
  }

  const follow = async (journal: Journal) => {
    setBusy(journal.nlmId)
    setError('')
    try {
      const { id } = await api<{ id: number }>('/api/feeds', 'POST', {
        name: journal.title, kind: 'journal', query: `"${journal.nlmId}"[jid]`, nlmId: journal.nlmId,
      })
      onFollowed(id)
    } catch (reason) {
      setError(messageOf(reason))
    }
    setBusy('')
  }

  return (
    <>
      <header className="page-head">
        <h1>Explore</h1>
        <div className="switch" role="group" aria-label="Search for">
          {(['journals', 'articles'] as const).map((name) => (
            <button key={name} aria-pressed={tab === name} onClick={() => { setTab(name); setError('') }}>
              {name === 'journals' ? 'Journals' : 'Articles'}
            </button>
          ))}
        </div>
      </header>
      <form className="search" onSubmit={(event) => void search(event)}>
        <label htmlFor="explore">{tab === 'journals' ? 'Journal name or ISSN' : 'Words or a PubMed search'}</label>
        <div className="field-row">
          <input id="explore" type="search" value={text} onChange={(event) => setText(event.target.value)} />
          <button className="primary" disabled={busy === 'search'}>{busy === 'search' ? 'Searching' : 'Search'}</button>
        </div>
      </form>
      {error && <p className="notice" role="alert">{error}</p>}
      {tab === 'journals' && journals && (
        journals.length === 0 ? (
          <p className="empty" role="status">No matches found. Try the full journal name or its ISSN.</p>
        ) : (
          <ul className="rows">
            {journals.map((journal) => {
              const followed = list.feeds.some((feed) => feed.nlmId === journal.nlmId)
              return (
                <li key={journal.nlmId}>
                  <div>
                    <h3>{journal.title}</h3>
                    <p className="hint">{journal.abbreviation}{journal.issns.length > 0 && `, ISSN ${journal.issns.join(' and ')}`}</p>
                  </div>
                  <button className="primary" disabled={followed || !!busy} onClick={() => void follow(journal)} aria-label={`Follow journal ${journal.title}`}>
                    {followed ? 'Following' : busy === journal.nlmId ? 'Following' : 'Follow journal'}
                  </button>
                </li>
              )
            })}
          </ul>
        )
      )}
      {tab === 'articles' && preview && <Results key={preview.query} query={preview.query} first={preview.result} {...list} />}
    </>
  )
}
