import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import type { ArticleItem, ArticlePage, Feed } from '../shared/types.ts'
import { api, messageOf } from './api.ts'
import { formatAuthors, formatDate, formatDay } from './format.ts'
import { local } from './local.ts'
import { currentState, mark, useMarks } from './marks.ts'

export const spine = (feedId: number) => `spine-${feedId % 8}`

const isRetracted = (item: ArticleItem) =>
  item.types.includes('Retracted Publication') || item.notices.some((notice) => notice.type === 'RetractionIn')

function MatchedBy({ item, feeds }: { item: ArticleItem; feeds: Feed[] }) {
  const matched = feeds.filter((feed) => item.feedIds.includes(feed.id))
  if (!matched.length) return null
  return (
    <ul className="matched" aria-label="Matched by">
      {matched.map((feed) => (
        <li key={feed.id} className={spine(feed.id)}>{feed.name}</li>
      ))}
    </ul>
  )
}

export function SaveButton({ item }: { item: ArticleItem }) {
  const { saved } = currentState(item)
  return (
    <button className="quiet" aria-pressed={saved} onClick={() => mark(item, 'saved', !saved)}>
      {saved ? 'Remove from library' : 'Save'}
    </button>
  )
}

function Card({ item, feeds, active, onOpen }: { item: ArticleItem; feeds: Feed[]; active: boolean; onOpen: () => void }) {
  const { read } = currentState(item)
  const matched = feeds.filter((feed) => item.feedIds.includes(feed.id))
  const preview = item.abstract.map((section) => section.text).join(' ')
  return (
    <li className={`card${read ? ' read' : ''}${active ? ' active' : ''}`}>
      <div className="spines" aria-hidden="true">
        {matched.map((feed) => <span key={feed.id} className={spine(feed.id)} />)}
      </div>
      <div className="card-body">
        <p className="source">
          <span>{item.journal}</span>
          <span className="date">{formatDate(item.published)}</span>
        </p>
        <h3>
          <button className="open" onClick={onOpen} aria-current={active || undefined}>
            {!read && <span className="sr-only">Unread: </span>}
            {item.title}
          </button>
        </h3>
        {isRetracted(item) && <p className="retracted">Retracted</p>}
        <p className="authors">{formatAuthors(item.authors)}</p>
        <p className="preview">{preview || 'No abstract available'}</p>
        <div className="card-foot">
          <MatchedBy item={item} feeds={feeds} />
          <SaveButton item={item} />
        </div>
      </div>
    </li>
  )
}

export function CardList(props: {
  items: ArticleItem[]
  feeds: Feed[]
  openPmid: number | null
  onOpen: (item: ArticleItem) => void
  byDay?: boolean
}) {
  useMarks()
  let day = ''
  return (
    <ul className="cards">
      {props.items.flatMap((item) => {
        const card = (
          <Card key={item.pmid} item={item} feeds={props.feeds} active={item.pmid === props.openPmid} onOpen={() => props.onOpen(item)} />
        )
        if (!props.byDay || item.added.slice(0, 10) === day) return [card]
        day = item.added.slice(0, 10)
        return [<li key={day} className="day"><h2>Added {formatDay(day)}</h2></li>, card]
      })}
    </ul>
  )
}

/** Loads pages of a stored list. A new `version` reloads it without losing what is on screen. */
export function StoredList(props: {
  query: string
  version: number
  feeds: Feed[]
  openPmid: number | null
  onOpen: (item: ArticleItem) => void
  byDay?: boolean
  empty: ReactNode
  offline?: () => Promise<ArticleItem[]>
  filter?: (item: ArticleItem) => boolean
}) {
  const { query, version, offline } = props
  const [page, setPage] = useState<ArticlePage | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const shown = useRef('')

  const load = useCallback(
    async (cursor: string | null, isCurrent: () => boolean = () => true) => {
      setLoading(true)
      try {
        const next = await api<ArticlePage>(`/api/articles?${query}${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`)
        if (offline) void local.keep(next.items.filter((item) => currentState(item).saved))
        if (!isCurrent()) return
        setPage((old) => (cursor && old ? { items: [...old.items, ...next.items], next: next.next } : next))
        setError('')
      } catch (reason) {
        if (!isCurrent()) return
        setError(messageOf(reason))
        if (offline && !cursor) setPage({ items: await offline(), next: null })
      } finally {
        if (isCurrent()) setLoading(false)
      }
    },
    [query, offline],
  )

  useEffect(() => {
    let current = true
    if (shown.current !== query) setPage(null)
    shown.current = query
    void load(null, () => current)
    return () => {
      current = false
    }
  }, [load, query, version])

  useMarks()
  const items = page?.items.filter(props.filter ?? (() => true)) ?? []
  return (
    <>
      {error && (
        <p className="notice" role="alert">
          {error}. {offline ? 'Showing the copies on this device.' : page ? 'Showing previous results.' : ''}
        </p>
      )}
      {items.length > 0 ? (
        <CardList items={items} feeds={props.feeds} openPmid={props.openPmid} onOpen={props.onOpen} byDay={props.byDay} />
      ) : (
        !loading && page && !page.next && <div className="empty">{props.empty}</div>
      )}
      {loading && !page && <p className="empty" role="status">Loading articles</p>}
      {page?.next && (
        <button className="more" disabled={loading} onClick={() => void load(page.next)}>
          {loading ? 'Loading' : 'Show more'}
        </button>
      )}
    </>
  )
}

const NOTICES: Record<string, string> = {
  RetractionIn: 'This article was retracted',
  RetractionOf: 'This is a retraction notice',
  ErratumIn: 'A correction was published',
  ErratumFor: 'This is a correction',
  ExpressionOfConcernIn: 'An expression of concern was published',
  ExpressionOfConcernFor: 'This is an expression of concern',
}

export function Reader({ item, feeds, onClose }: { item: ArticleItem; feeds: Feed[]; onClose: () => void }) {
  useMarks()
  const { read } = currentState(item)
  const heading = useRef<HTMLHeadingElement>(null)
  const [pdf, setPdf] = useState<{ status: 'loading' | 'none' | 'failed' } | { status: 'found'; url: string }>({ status: 'loading' })

  useEffect(() => {
    heading.current?.focus({ preventScroll: true })
    let current = true
    setPdf({ status: 'loading' })
    api<{ url: string | null }>(`/api/articles/${item.pmid}/pdf?doi=${encodeURIComponent(item.doi ?? '')}`)
      .then(({ url }) => current && setPdf(url ? { status: 'found', url } : { status: 'none' }))
      .catch(() => current && setPdf({ status: 'failed' }))
    return () => {
      current = false
    }
  }, [item.pmid, item.doi])

  return (
    <article className="reader" aria-labelledby="reader-title">
      <div className="reader-bar">
        <button className="quiet" onClick={onClose}>Close</button>
        <button className="quiet" onClick={() => mark(item, 'read', !read)}>{read ? 'Mark as unread' : 'Mark as read'}</button>
        <SaveButton item={item} />
      </div>
      <p className="source"><span>{item.journal}</span></p>
      <h1 id="reader-title" ref={heading} tabIndex={-1}>{item.title}</h1>
      <p className="authors">{item.authors.join(', ')}</p>
      {item.notices.map((notice, i) => (
        <p key={i} className={/Retract/.test(notice.type) ? 'notice retracted-notice' : 'notice'}>
          {NOTICES[notice.type] ?? 'PubMed has a notice about this article'}.{' '}
          {notice.pmid && <a href={`https://pubmed.ncbi.nlm.nih.gov/${notice.pmid}/`} target="_blank" rel="noreferrer">Read the notice</a>}
        </p>
      ))}
      <div className="links">
        {pdf.status === 'found' && <a className="primary" href={pdf.url} target="_blank" rel="noreferrer">Open free PDF</a>}
        {item.doi && <a href={`https://doi.org/${encodeURI(item.doi)}`} target="_blank" rel="noreferrer">View publisher page</a>}
        <a href={`https://pubmed.ncbi.nlm.nih.gov/${item.pmid}/`} target="_blank" rel="noreferrer">View on PubMed</a>
        <span className="hint" role="status">
          {{ loading: 'Looking for a free PDF', none: 'No free PDF found', failed: 'Could not check for a free PDF', found: '' }[pdf.status]}
        </span>
      </div>
      <h2>Abstract</h2>
      <div className="abstract">
        {item.abstract.length === 0 && <p>No abstract available</p>}
        {item.abstract.map((section, i) => (
          <section key={i}>
            {section.label && <h3>{section.label.charAt(0) + section.label.slice(1).toLowerCase()}</h3>}
            <p>{section.text}</p>
          </section>
        ))}
      </div>
      <dl className="facts">
        <dt>Published</dt><dd>{formatDate(item.published) || 'Not given'}</dd>
        <dt>Added to PubMed</dt><dd>{formatDate(item.added) || 'Not given'}</dd>
        {item.types.length > 0 && <><dt>Type</dt><dd>{item.types.join(', ')}</dd></>}
        <dt>PMID</dt><dd>{item.pmid}</dd>
        {item.doi && <><dt>DOI</dt><dd>{item.doi}</dd></>}
        {item.feedIds.length > 0 && <><dt>Matched by</dt><dd><MatchedBy item={item} feeds={feeds} /></dd></>}
      </dl>
    </article>
  )
}
