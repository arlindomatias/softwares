import type { Article, Journal, SearchResult } from '../shared/types.ts'
import { extractArticles } from './extract.ts'

const BASE = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/'
/** PubMed serves only the first 9,999 records of a search. */
export const SEARCH_LIMIT = 9999
const SPACING_MS = 110
/** Waits before trying again when PubMed is busy or down. */
const RETRY_MS = [500, 1500]

export class NcbiError extends Error {
  constructor(message: string, readonly retryAfter = 0) {
    super(message)
  }
}

export interface DateWindow {
  type: 'crdt' | 'lr'
  from: string
  to: string
}

export interface NcbiOptions {
  apiKey?: string
  email?: string
  fetch?: typeof fetch
}

let nextSlot = 0

export class Ncbi {
  constructor(private readonly options: NcbiOptions) {}

  private async call(endpoint: string, params: Record<string, string>, attempt = 0): Promise<Response> {
    const slot = Math.max(Date.now(), nextSlot)
    nextSlot = slot + SPACING_MS
    if (slot > Date.now()) await new Promise((resolve) => setTimeout(resolve, slot - Date.now()))
    const { apiKey, email, fetch: request = fetch } = this.options
    const body = new URLSearchParams({ tool: 'paper-hunter', ...params })
    if (apiKey) body.set('api_key', apiKey)
    if (email) body.set('email', email)
    const response = await request(BASE + endpoint, { method: 'POST', body })
    if (!response.ok) {
      const retryAfter = Number(response.headers.get('retry-after')) || 0
      const wait = Math.max(RETRY_MS[attempt] ?? Infinity, retryAfter * 1000)
      if ((response.status === 429 || response.status >= 500) && wait <= 3000) {
        await new Promise((resolve) => setTimeout(resolve, wait))
        return this.call(endpoint, params, attempt + 1)
      }
      throw new NcbiError(`PubMed returned HTTP ${response.status}`, retryAfter)
    }
    return response
  }

  private async esearch(params: Record<string, string>) {
    const response = await this.call('esearch.fcgi', { retmode: 'json', ...params })
    const { esearchresult: result, error } = (await response.json()) as any
    if (!result || result.ERROR) throw new NcbiError(result?.ERROR ?? error ?? 'PubMed returned an unexpected answer')
    return result
  }

  async search(query: string, window: DateWindow | null, position: number, size: number): Promise<SearchResult> {
    const slash = (date: string) => date.replaceAll('-', '/')
    const term = window ? `(${query}) AND ${slash(window.from)}:${slash(window.to)}[${window.type}]` : query
    const result = await this.esearch({ db: 'pubmed', term, retstart: String(position), retmax: String(size) })
    return {
      count: +result.count,
      pmids: result.idlist.map(Number),
      translation: result.querytranslation ?? '',
      warnings: [...Object.values(result.errorlist ?? {}), ...Object.values(result.warninglist ?? {})].flat() as string[],
    }
  }

  async fetchArticles(pmids: number[]): Promise<Article[]> {
    if (!pmids.length) return []
    const response = await this.call('efetch.fcgi', { db: 'pubmed', retmode: 'xml', id: pmids.join(',') })
    const xml = await response.text()
    if (!xml.includes('</PubmedArticleSet>')) throw new NcbiError('PubMed returned an incomplete answer')
    return extractArticles(xml)
  }

  async findJournals(input: string): Promise<Journal[]> {
    const name = input.trim().replaceAll('"', '')
    const term = /^\d{4}-?\d{3}[\dx]$/i.test(name)
      ? `${name.replace(/^(\d{4})-?/, '$1-')}[ISSN]`
      : `"${name}"[Title] AND ncbijournals[filter]`
    const { idlist } = await this.esearch({ db: 'nlmcatalog', term, retmax: '20' })
    if (!idlist.length) return []
    const response = await this.call('esummary.fcgi', { db: 'nlmcatalog', retmode: 'json', id: idlist.join(',') })
    const { result } = (await response.json()) as any
    return result.uids
      .map((uid: string) => result[uid])
      .map((entry: any): Journal => ({
        nlmId: entry.nlmuniqueid,
        title: (entry.titlemainlist[0]?.title ?? '').replace(/\.$/, ''),
        abbreviation: entry.medlineta,
        issns: entry.issnlist.map((issn: any) => issn.issn),
      }))
      .filter((journal: Journal) => journal.abbreviation)
  }
}
