import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { ArticleSummary, SortKey } from '../lib/types.ts'
import { Icon } from './icons.tsx'
import type { Query } from './url.ts'
import { LOCALE, tr } from './i18n.ts'

const ROW = 24
export const DRAG_TYPE = 'application/x-paper-atlas'

export interface Selection {
  ids: Set<number>
  anchor: number | null
  cursor: number | null
}

export const NO_SELECTION: Selection = { ids: new Set(), anchor: null, cursor: null }
export const only = (id: number): Selection => ({ ids: new Set([id]), anchor: id, cursor: id })

const COLUMNS: { key: SortKey | null; label: string; name: string }[] = [
  { key: null, label: '', name: tr('Favorite', 'Favorito') },
  { key: 'read', label: '', name: tr('Read', 'Lido') },
  { key: 'authors', label: tr('Authors', 'Autores'), name: tr('Authors', 'Autores') },
  { key: 'title', label: tr('Title', 'Título'), name: tr('Title', 'Título') },
  { key: 'year', label: tr('Year', 'Ano'), name: tr('Year', 'Ano') },
  { key: 'journal', label: tr('Journal', 'Revista'), name: tr('Journal', 'Revista') },
  { key: 'addedAt', label: tr('Added', 'Adicionado'), name: tr('Added', 'Adicionado') },
]

export function authorsShort(authors: ArticleSummary['authors']): string {
  return authors
    .map((a) => (a.first ? `${a.last}, ${a.first.split(/[\s.]+/).filter(Boolean).map((n) => n[0] + '.').join(' ')}` : a.last))
    .join('; ')
}

interface Props {
  rows: ArticleSummary[]
  query: Query
  selection: Selection
  reveal: number | null
  onRevealed: () => void
  onSelect: (selection: Selection) => void
  onSort: (sort: SortKey) => void
  onOpen: (row: ArticleSummary) => void
  onDelete: () => void
  onMenu: (x: number, y: number, ids: number[]) => void
  onToggle: (row: ArticleSummary, flag: 'read' | 'favorite') => void
}

export function Table(props: Props) {
  const { rows, query, selection, reveal, onSelect } = props
  const body = useRef<HTMLDivElement>(null)
  const [view, setView] = useState({ top: 0, height: 600 })
  const key = `${query.scope} ${query.field} ${query.q} ${query.sort} ${query.dir}`

  useLayoutEffect(() => {
    const el = body.current!
    const measure = () => setView({ top: el.scrollTop, height: el.clientHeight })
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    measure()
    return () => observer.disconnect()
  }, [])

  useLayoutEffect(() => {
    body.current!.scrollTop = 0
  }, [key])

  function scrollTo(index: number) {
    const el = body.current!
    const top = index * ROW
    const height = el.clientHeight - ROW
    if (top < el.scrollTop) el.scrollTop = top
    else if (top + ROW > el.scrollTop + height) el.scrollTop = top + ROW - height
  }

  useEffect(() => {
    if (reveal === null) return
    const index = rows.findIndex((r) => r.id === reveal)
    if (index < 0) return
    scrollTo(index)
    props.onRevealed()
  }, [reveal, rows])

  function range(from: number | null, to: number): Set<number> {
    const a = Math.max(0, rows.findIndex((r) => r.id === from))
    const b = rows.findIndex((r) => r.id === to)
    return new Set(rows.slice(Math.min(a, b), Math.max(a, b) + 1).map((r) => r.id))
  }

  function click(e: React.MouseEvent, id: number) {
    if (e.shiftKey) {
      onSelect({ ids: range(selection.anchor, id), anchor: selection.anchor ?? id, cursor: id })
    } else if (e.ctrlKey || e.metaKey) {
      const ids = new Set(selection.ids)
      if (!ids.delete(id)) ids.add(id)
      onSelect({ ids, anchor: id, cursor: id })
    } else onSelect(only(id))
  }

  const selectedIds = () => rows.filter((r) => selection.ids.has(r.id)).map((r) => r.id)

  function keyDown(e: React.KeyboardEvent) {
    if (e.target !== body.current) return
    const at = rows.findIndex((r) => r.id === selection.cursor)
    const page = Math.max(1, Math.floor(body.current.clientHeight / ROW) - 2)
    const steps: Record<string, number> = { ArrowDown: 1, ArrowUp: -1, PageDown: page, PageUp: -page, Home: -rows.length, End: rows.length }
    if (e.key in steps && rows.length) {
      const next = at < 0 ? 0 : Math.min(rows.length - 1, Math.max(0, at + steps[e.key]))
      const id = rows[next].id
      onSelect(e.shiftKey ? { ids: range(selection.anchor, id), anchor: selection.anchor ?? id, cursor: id } : only(id))
      scrollTo(next)
    } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'a') {
      onSelect({ ids: new Set(rows.map((r) => r.id)), anchor: rows[0]?.id ?? null, cursor: selection.cursor })
    } else if (e.key === 'Delete' && selection.ids.size) props.onDelete()
    else if (e.key === 'Enter' && at >= 0) props.onOpen(rows[at])
    else if (e.key === 'Escape') onSelect(NO_SELECTION)
    else return
    e.preventDefault()
  }

  const first = Math.max(0, Math.floor(view.top / ROW) - 5)
  const visible = rows.slice(first, first + Math.ceil(view.height / ROW) + 10)

  return (
    <div
      className="table"
      role="grid"
      aria-label={tr('Articles', 'Artigos')}
      aria-multiselectable="true"
      aria-rowcount={rows.length + 1}
      aria-activedescendant={visible.some((r) => r.id === selection.cursor) ? `row-${selection.cursor}` : undefined}
      tabIndex={0}
      ref={body}
      onScroll={(e) => setView({ top: e.currentTarget.scrollTop, height: e.currentTarget.clientHeight })}
      onKeyDown={keyDown}
      onContextMenu={(e) => {
        if (e.target !== body.current || !selection.ids.size) return
        e.preventDefault()
        const box = body.current.getBoundingClientRect()
        props.onMenu(box.left + 40, box.top + 30, selectedIds())
      }}
    >
      <div className="row head" role="row">
        {COLUMNS.map((c) => (
          <div key={c.name} role="columnheader" aria-sort={query.sort === c.key ? (query.dir === 'asc' ? 'ascending' : 'descending') : undefined}>
            {c.key ? (
              <button onClick={() => props.onSort(c.key!)} aria-label={tr(`Sort by ${c.name}`, `Ordenar por ${c.name}`)} title={tr(`Sort by ${c.name}`, `Ordenar por ${c.name}`)}>
                {c.key === 'read' ? <Icon name="unread" filled /> : <span>{c.label}</span>}
                {query.sort === c.key && <Icon name={query.dir === 'asc' ? 'up' : 'down'} />}
              </button>
            ) : (
              <span className="center" title={c.name}><Icon name="star" /></span>
            )}
          </div>
        ))}
      </div>
      <div className="rows" style={{ height: rows.length * ROW }}>
        {visible.map((row, i) => (
          <div
            key={row.id}
            id={`row-${row.id}`}
            role="row"
            aria-rowindex={first + i + 2}
            aria-selected={selection.ids.has(row.id)}
            className={`row ${selection.ids.has(row.id) ? 'selected' : ''} ${selection.cursor === row.id ? 'cursor' : ''} ${row.read ? '' : 'unread'} ${(first + i) % 2 ? 'odd' : ''}`}
            style={{ top: (first + i) * ROW }}
            draggable
            onDragStart={(e) => {
              const ids = selection.ids.has(row.id) ? selectedIds() : [row.id]
              if (!selection.ids.has(row.id)) onSelect(only(row.id))
              e.dataTransfer.setData(DRAG_TYPE, JSON.stringify(ids))
              e.dataTransfer.effectAllowed = 'copy'
            }}
            onClick={(e) => click(e, row.id)}
            onDoubleClick={() => props.onOpen(row)}
            onContextMenu={(e) => {
              e.preventDefault()
              const keep = selection.ids.has(row.id)
              if (!keep) onSelect(only(row.id))
              props.onMenu(e.clientX, e.clientY, keep ? selectedIds() : [row.id])
            }}
          >
            {(['favorite', 'read'] as const).map((flag) => {
              const label = flag === 'favorite'
                ? (row.favorite ? tr('Remove from favorites', 'Remover dos favoritos') : tr('Mark as favorite', 'Marcar como favorito'))
                : (row.read ? tr('Mark as unread', 'Marcar como não lido') : tr('Mark as read', 'Marcar como lido'))
              return (
                <div key={flag} role="gridcell" className="center">
                  <button
                    className={`flag ${flag} ${row[flag] ? 'on' : ''}`}
                    tabIndex={-1}
                    aria-label={label}
                    title={label}
                    onClick={(e) => {
                      e.stopPropagation()
                      props.onToggle(row, flag)
                    }}
                    onDoubleClick={(e) => e.stopPropagation()}
                  >
                    {flag === 'favorite' ? <Icon name="star" filled={row.favorite} /> : <Icon name="unread" filled={!row.read} />}
                  </button>
                </div>
              )
            })}
            <div role="gridcell" title={authorsShort(row.authors)}>{authorsShort(row.authors)}</div>
            <div role="gridcell" title={row.title}>
              {row.needsReview && <span className="warn" title={tr('Needs review', 'Revisar dados')}><Icon name="review" /></span>}
              {row.hasPdf && <span className="clip" title={tr('Has PDF', 'Com PDF')}><Icon name="pdf" /></span>}
              {row.title}
            </div>
            <div role="gridcell">{row.year}</div>
            <div role="gridcell" title={row.journal}>{row.journal}</div>
            <div role="gridcell">{new Date(row.addedAt).toLocaleDateString(LOCALE)}</div>
          </div>
        ))}
      </div>
    </div>
  )
}
