import type {
  ApiError, Article, ArticleData, ArticleSummary, CitationStyle, Counts, ExportFormat, Folder,
  ImportSummary, LibraryInfo, PdfUploadResult, Scope, Tag,
} from '../lib/types.ts'
import type { Query } from './url.ts'
import { language, tr } from './i18n.ts'

export class ApiFailure extends Error {
  code: ApiError['error']
  articleId: number | undefined
  constructor(body: ApiError) {
    super(body.message)
    this.code = body.error
    this.articleId = body.articleId
  }
}

async function send(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
  const json = body !== undefined && !(body instanceof FormData)
  let res: Response
  try {
    res = await fetch(`/api${path}`, {
      method,
      signal,
      headers: { 'accept-language': language, ...(json && { 'content-type': 'application/json' }) },
      body: json ? JSON.stringify(body) : (body as FormData | undefined),
    })
  } catch (e) {
    if (signal?.aborted) throw e
    throw new ApiFailure({ error: 'network', message: tr('Could not reach the server.', 'Não foi possível falar com o servidor.') })
  }
  if (res.ok) return res
  const error = (await res.json().catch(() => null)) as ApiError | null
  throw new ApiFailure(error?.message ? error : { error: 'internal', message: tr(`Server error (${res.status}).`, `Erro no servidor (${res.status}).`) })
}

async function call<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const res = await send(method, path, body, signal)
  return (res.status === 204 ? undefined : await res.json()) as T
}

function form(name: string, files: File[]): FormData {
  const data = new FormData()
  for (const file of files) data.append(name, file)
  return data
}

export type BulkAction =
  | { type: 'delete' }
  | { type: 'read' | 'favorite'; value: boolean }
  | { type: 'addFolder' | 'removeFolder'; folderId: number }
  | { type: 'moveFolder'; from: number; to: number }
  | { type: 'addTag' | 'removeTag'; tagId: number }

export type ArticlePatch = Partial<ArticleData> & { read?: boolean; favorite?: boolean; needsReview?: boolean }

export interface Listing {
  dir: string
  parent: string | null
  directories: string[]
  libraries: string[]
}

export const api = {
  articles: (q: Query, signal: AbortSignal) =>
    call<ArticleSummary[]>('GET', `/articles?${new URLSearchParams({ ...q })}`, undefined, signal),
  article: (id: number, signal: AbortSignal) => call<Article>('GET', `/articles/${id}`, undefined, signal),
  create: (data: Partial<ArticleData>) => call<Article>('POST', '/articles', data),
  createByDoi: (doi: string) => call<Article>('POST', '/articles/doi', { doi }),
  uploadPdfs: (files: File[]) => call<PdfUploadResult[]>('POST', '/articles/pdf', form('files', files)),
  patch: (id: number, patch: ArticlePatch) => call<Article>('PATCH', `/articles/${id}`, patch),
  refresh: (id: number) => call<Article>('POST', `/articles/${id}/refresh`),
  bulk: (ids: number[], action: BulkAction) => call<{ affected: number }>('POST', '/articles/bulk', { ids, action }),
  attachPdf: (id: number, file: File) => call<Article>('PUT', `/articles/${id}/pdf`, form('file', [file])),
  removePdf: (id: number) => call<Article>('DELETE', `/articles/${id}/pdf`),
  open: (id: number, target: 'viewer' | 'directory') => call<{ path: string }>('POST', `/articles/${id}/open`, { target }),
  counts: (signal: AbortSignal) => call<Counts>('GET', '/counts', undefined, signal),
  folders: (signal: AbortSignal) => call<Folder[]>('GET', '/folders', undefined, signal),
  createFolder: (name: string, parentId: number | null) => call<Folder>('POST', '/folders', { name, parentId }),
  renameFolder: (id: number, name: string) => call<Folder>('PATCH', `/folders/${id}`, { name }),
  deleteFolder: (id: number) => call<void>('DELETE', `/folders/${id}`),
  tags: (signal: AbortSignal) => call<Tag[]>('GET', '/tags', undefined, signal),
  createTag: (name: string) => call<Tag>('POST', '/tags', { name }),
  renameTag: (id: number, name: string) => call<Tag>('PATCH', `/tags/${id}`, { name }),
  deleteTag: (id: number) => call<void>('DELETE', `/tags/${id}`),
  citations: (ids: number[], style: CitationStyle) => call<{ text: string }>('POST', '/citations', { ids, style }),
  importFile: (file: File) => call<ImportSummary>('POST', '/import', form('file', [file])),
  exportFile: async (format: ExportFormat, what: { ids: number[] } | { scope: Scope }) => {
    const res = await send('POST', '/export', { format, ...what })
    const name = /filename="?([^";]+)"?/.exec(res.headers.get('content-disposition') ?? '')?.[1]
    return { blob: await res.blob(), name: name ?? `${tr('library', 'biblioteca')}.${format === 'bibtex' ? 'bib' : 'ris'}` }
  },
  app: () => call<{ canQuit: boolean }>('GET', '/app'),
  quit: () => call<void>('POST', '/quit'),
  library: (signal: AbortSignal) => call<LibraryInfo>('GET', '/library', undefined, signal),
  setLibrary: (path: string, mode: 'open' | 'create' | 'move') => call<LibraryInfo>('POST', '/library', { path, mode }),
  fs: (dir: string | null, signal: AbortSignal) =>
    call<Listing>('GET', dir === null ? '/fs' : `/fs?${new URLSearchParams({ dir })}`, undefined, signal),
}
