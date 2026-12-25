import { useCallback, useEffect, useState } from 'react'
import type { Scope, SearchField, SortKey } from '../lib/types.ts'
import { tr } from './i18n.ts'

export interface Query {
  scope: Scope
  field: SearchField
  q: string
  sort: SortKey
  dir: 'asc' | 'desc'
}

export const FIELDS: [SearchField, string][] = [
  ['all', tr('All fields', 'Todos os campos')], ['title', tr('Title', 'Título')], ['authors', tr('Authors', 'Autores')], ['abstract', tr('Abstract', 'Resumo')],
  ['keywords', tr('Keywords', 'Palavras-chave')], ['journal', tr('Journal', 'Revista')], ['year', tr('Year', 'Ano')], ['tags', tr('Tags', 'Etiquetas')], ['doi', 'DOI'],
]

const SORTS: SortKey[] = ['read', 'authors', 'title', 'year', 'journal', 'addedAt']
const DEFAULTS: Query = { scope: 'all', field: 'all', q: '', sort: 'addedAt', dir: 'desc' }

function read(): Query {
  const p = new URLSearchParams(location.search)
  const scope = p.get('scope') ?? ''
  const field = FIELDS.find(([f]) => f === p.get('field'))?.[0]
  return {
    scope: /^(all|recent|favorites|unread|unfiled|review|folder:\d+|tag:\d+)$/.test(scope) ? (scope as Scope) : 'all',
    field: field ?? 'all',
    q: p.get('q') ?? '',
    sort: SORTS.find((s) => s === p.get('sort')) ?? DEFAULTS.sort,
    dir: p.get('dir') === 'asc' ? 'asc' : 'desc',
  }
}

function write(query: Query): string {
  const p = new URLSearchParams()
  for (const key of Object.keys(DEFAULTS) as (keyof Query)[]) {
    if (query[key] !== DEFAULTS[key]) p.set(key, query[key])
  }
  const s = p.toString()
  return s ? `?${s}` : location.pathname
}

export function useUrlQuery() {
  const [query, setState] = useState(read)

  useEffect(() => {
    const onPop = () => setState(read())
    addEventListener('popstate', onPop)
    return () => removeEventListener('popstate', onPop)
  }, [])

  const setQuery = useCallback((patch: Partial<Query>) => {
    const previous = read()
    const next = { ...previous, ...patch }
    const url = write(next)
    if (url === write(previous)) return
    // Keystrokes replace the entry, so "back" leaves the whole search at once.
    const typing = Object.keys(patch).join() === 'q' && previous.q !== '' && next.q !== ''
    history[typing ? 'replaceState' : 'pushState'](null, '', url)
    setState(next)
  }, [])

  return [query, setQuery] as const
}
