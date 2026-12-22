export type ArticleType = 'article' | 'book' | 'chapter' | 'conference' | 'thesis' | 'preprint' | 'other'

export interface Author {
  first: string
  last: string
}

/** Bibliographic fields. Unknown text is '', unknown year or DOI is null. */
export interface ArticleData {
  type: ArticleType
  title: string
  authors: Author[]
  journal: string
  year: number | null
  volume: string
  issue: string
  pages: string
  publisher: string
  /** Bare and lowercase: 10.1000/xyz */
  doi: string | null
  url: string
  abstract: string
  keywords: string[]
}

export interface Article extends ArticleData {
  id: number
  read: boolean
  favorite: boolean
  needsReview: boolean
  hasPdf: boolean
  pdfName: string | null
  /** ISO 8601 UTC */
  addedAt: string
  updatedAt: string
  folderIds: number[]
  tagIds: number[]
}

/** List row: everything but the abstract. */
export type ArticleSummary = Omit<Article, 'abstract'>

export interface Folder {
  id: number
  name: string
  parentId: number | null
  count: number
}

export interface Tag {
  id: number
  name: string
  count: number
}

export type SearchField = 'all' | 'title' | 'authors' | 'abstract' | 'keywords' | 'journal' | 'year' | 'tags' | 'doi'
export type SortKey = 'read' | 'authors' | 'title' | 'year' | 'journal' | 'addedAt'
export type Scope = 'all' | 'recent' | 'favorites' | 'unread' | 'unfiled' | 'review' | `folder:${number}` | `tag:${number}`
export type CitationStyle = 'abnt' | 'apa' | 'vancouver' | 'bibtex'
export type ExportFormat = 'bibtex' | 'ris'

export interface Counts {
  all: number
  recent: number
  favorites: number
  unread: number
  unfiled: number
  review: number
}

export interface PdfUploadResult {
  filename: string
  /** attached: DOI already existed without a PDF, so the file was added to it. */
  status: 'added' | 'review' | 'duplicate' | 'attached' | 'error'
  articleId: number | null
  message: string
}

export interface ImportSummary {
  added: number
  duplicates: { title: string; doi: string }[]
  errors: string[]
}

export interface LibraryInfo {
  path: string
  sizeBytes: number
}

export interface ApiError {
  error: 'bad_request' | 'not_found' | 'duplicate' | 'doi_not_found' | 'network' | 'conflict' | 'internal'
  message: string
  /** Set for 'duplicate'. */
  articleId?: number
}
