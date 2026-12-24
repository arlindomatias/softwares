import { useSyncExternalStore } from 'react'
import type { ArticleItem, ArticlePage, ArticleState, StateChange, StateResult } from '../shared/types.ts'
import { api, ApiError } from './api.ts'
import { local } from './local.ts'

type Field = StateChange['field']

export interface Conflict {
  change: StateChange
  title: string
}

/** Latest marks confirmed by the server, newer than what a loaded list may hold. */
const confirmed = new Map<number, ArticleState>()
let pending: StateChange[] = []
let conflicts: Conflict[] = []
let sending = new Set<string>()
let flushing: Promise<void> | null = null
let version = 0
const titles = new Map<number, string>()
const listeners = new Set<() => void>()

function changed() {
  version++
  listeners.forEach((listener) => listener())
}

function serverState(item: ArticleItem): ArticleState {
  const known = confirmed.get(item.pmid)
  if (!known) return item
  const read = known.readVersion >= item.readVersion ? known : item
  const saved = known.savedVersion >= item.savedVersion ? known : item
  return { read: read.read, readVersion: read.readVersion, saved: saved.saved, savedVersion: saved.savedVersion }
}

export function currentState(item: ArticleItem): ArticleState {
  const state = { ...serverState(item) }
  for (const change of pending) if (change.pmid === item.pmid) state[change.field] = change.value
  return state
}

export function mark(item: ArticleItem, field: Field, value: boolean) {
  const state = currentState(item)
  if (state[field] === value) return
  titles.set(item.pmid, item.title)
  const base = serverState(item)[`${field}Version`]
  const waiting = pending.filter((c) => c.pmid === item.pmid && c.field === field && !sending.has(c.id))
  pending = pending.filter((c) => !waiting.includes(c))
  const inFlight = pending.some((c) => c.pmid === item.pmid && c.field === field)
  if (inFlight || serverState(item)[field] !== value) {
    pending = [...pending, { id: crypto.randomUUID(), pmid: item.pmid, field, value, base }]
  }
  if (field === 'saved') {
    void (value ? local.keep([{ ...item, ...state, saved: true }]) : local.drop([item.pmid]))
  }
  changed()
  void local.setPending(pending).then(flush)
}

async function send() {
  while (pending.length) {
    // One change per article and field at a time, so each starts from the version the previous one produced.
    const batch = pending
      .filter((c, i) => pending.findIndex((other) => other.pmid === c.pmid && other.field === c.field) === i)
      .slice(0, 50)
    sending = new Set(batch.map((c) => c.id))
    let results: StateResult[]
    try {
      results = await api<StateResult[]>('/api/state', 'POST', batch)
    } catch (error) {
      if (error instanceof ApiError && error.status === 400) {
        pending = pending.filter((c) => !sending.has(c.id))
        await local.setPending(pending)
      }
      return
    } finally {
      sending = new Set()
    }
    for (const result of results) {
      const change = batch.find((c) => c.id === result.id)!
      confirmed.set(result.pmid, result)
      if (result.conflict) conflicts = [...conflicts, { change, title: titles.get(result.pmid) ?? `PMID ${result.pmid}` }]
    }
    pending = pending
      .filter((c) => !batch.includes(c))
      .map((c) => {
        const done = results.find((r) => r.pmid === c.pmid && batch.some((b) => b.id === r.id && b.field === c.field))
        return done ? { ...c, base: done[`${c.field}Version`] } : c
      })
    await local.setPending(pending)
    changed()
  }
}

export function flush(): Promise<void> {
  flushing ??= send().finally(() => {
    flushing = null
    changed()
  })
  return flushing
}

export function resolveConflict(conflict: Conflict, applyMine: boolean) {
  conflicts = conflicts.filter((c) => c !== conflict)
  if (applyMine) {
    const { pmid, field, value } = conflict.change
    const base = confirmed.get(pmid)![`${field}Version`]
    pending = [...pending, { id: crypto.randomUUID(), pmid, field, value, base }]
    void local.setPending(pending).then(flush)
  }
  changed()
}

export async function loadPending() {
  pending = await local.pending()
  changed()
}

/** Copies the whole library to this device. */
export async function syncLibrary() {
  const items: ArticleItem[] = []
  let cursor = ''
  do {
    const page = await api<ArticlePage>(`/api/articles?saved=1&cursor=${encodeURIComponent(cursor)}`)
    items.push(...page.items)
    cursor = page.next ?? ''
  } while (cursor)
  const keep = new Set(items.map((item) => item.pmid))
  for (const change of pending) if (change.field === 'saved' && change.value) keep.add(change.pmid)
  const old = (await local.saved()).filter((item) => !keep.has(item.pmid))
  await local.drop(old.map((item) => item.pmid))
  await local.keep(items)
}

export function useMarks() {
  useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    () => version,
  )
  return { pending: pending.length, conflicts }
}
