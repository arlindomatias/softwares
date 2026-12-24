import type { ArticleItem, StateChange } from '../shared/types.ts'

type Store = 'saved' | 'pending' | 'meta'

const opening = new Promise<IDBDatabase>((resolve, reject) => {
  const request = indexedDB.open('paper-hunter', 1)
  request.onupgradeneeded = () => {
    request.result.createObjectStore('saved', { keyPath: 'pmid' })
    request.result.createObjectStore('pending', { keyPath: 'id' })
    request.result.createObjectStore('meta')
  }
  request.onsuccess = () => resolve(request.result)
  request.onerror = () => reject(request.error)
})

async function run<T>(store: Store, mode: IDBTransactionMode, action: (store: IDBObjectStore) => IDBRequest<T> | void) {
  const transaction = (await opening).transaction(store, mode)
  const request = action(transaction.objectStore(store))
  return new Promise<T>((resolve, reject) => {
    transaction.oncomplete = () => resolve(request?.result as T)
    transaction.onerror = () => reject(transaction.error)
  })
}

export const local = {
  saved: () => run<ArticleItem[]>('saved', 'readonly', (s) => s.getAll()),
  keep: (items: ArticleItem[]) => run('saved', 'readwrite', (s) => items.forEach((item) => s.put(item))),
  drop: (pmids: number[]) => run('saved', 'readwrite', (s) => pmids.forEach((pmid) => s.delete(pmid))),
  pending: () => run<StateChange[]>('pending', 'readonly', (s) => s.getAll()),
  setPending: (changes: StateChange[]) =>
    run('pending', 'readwrite', (s) => {
      s.clear()
      changes.forEach((change) => s.put(change))
    }),
  signedIn: () => run<boolean | undefined>('meta', 'readonly', (s) => s.get('signedIn')),
  setSignedIn: () => run('meta', 'readwrite', (s) => s.put(true, 'signedIn')),
  async clear() {
    for (const store of ['saved', 'pending', 'meta'] as const) await run(store, 'readwrite', (s) => s.clear())
  },
}
