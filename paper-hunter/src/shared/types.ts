export interface AbstractSection {
  label: string | null
  text: string
}

export interface Notice {
  type: string
  pmid: number | null
}

export interface Article {
  pmid: number
  doi: string | null
  title: string
  journal: string
  authors: string[]
  /** Only the known parts: YYYY, YYYY-MM or YYYY-MM-DD. Free text when PubMed gives a range. */
  published: string
  /** Entry in PubMed: YYYY-MM-DDTHH:MM. */
  added: string
  /** Empty when PubMed has no abstract. */
  abstract: AbstractSection[]
  types: string[]
  notices: Notice[]
}

export interface Journal {
  nlmId: string
  title: string
  abbreviation: string
  issns: string[]
}

export interface SearchResult {
  count: number
  pmids: number[]
  translation: string
  warnings: string[]
}

export interface ArticleState {
  read: boolean
  readVersion: number
  saved: boolean
  savedVersion: number
}

export interface ArticleItem extends Article, ArticleState {
  /** Feeds that matched the article. */
  feedIds: number[]
}

export interface ArticlePage {
  items: ArticleItem[]
  next: string | null
}

export interface Feed {
  id: number
  name: string
  kind: 'journal' | 'search'
  query: string
  nlmId: string | null
  paused: boolean
  historyFrom: string
  completedAt: number | null
  /** One day had more records than PubMed can return. */
  partial: boolean
  lastError: string | null
  updating: boolean
  total: number
  unread: number
}

export interface FeedInput {
  name: string
  kind: 'journal' | 'search'
  query: string
  nlmId?: string | null
}

export interface StateChange {
  /** Unique per user action, so a repeated request has no second effect. */
  id: string
  pmid: number
  field: 'read' | 'saved'
  value: boolean
  /** Version the device last saw. */
  base: number
}

export interface StateResult extends ArticleState {
  id: string
  pmid: number
  conflict: boolean
}

export interface Settings {
  hasApiKey: boolean
  email: string
}

/** Database rows used today, in UTC. */
export interface Usage {
  read: number
  written: number
}

export interface Preview extends SearchResult {
  items: ArticleItem[]
}

export interface Backup {
  app: 'paper-hunter'
  version: 1
  exportedAt: string
  feeds: (FeedInput & { paused: boolean })[]
  articles: { pmid: number; doi: string | null; read: boolean; saved: boolean }[]
}

export interface ImportSummary {
  feeds: number
  saved: number
  read: number
}
