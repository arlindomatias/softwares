import { crossrefToArticle } from '../lib/crossref.ts'
import type { ArticleData } from '../lib/types.ts'
import { Fail } from './errors.ts'
import { tr } from '../lib/language.ts'

export async function fetchByDoi(fetcher: typeof fetch, doi: string): Promise<ArticleData> {
  const unreachable = new Fail('network', tr('Could not reach Crossref. Try again.', 'Não foi possível consultar o Crossref. Tente novamente.'))
  let message: unknown
  try {
    const response = await fetcher(`https://api.crossref.org/works/${encodeURIComponent(doi)}`, {
      headers: { 'User-Agent': 'paper-atlas/0.2' },
      signal: AbortSignal.timeout(15_000),
    })
    if (response.status === 404) throw new Fail('doi_not_found', tr('DOI not found in Crossref.', 'DOI não encontrado no Crossref.'))
    if (!response.ok) throw unreachable
    message = ((await response.json()) as { message?: unknown }).message
    if (!message) throw unreachable
    return { ...crossrefToArticle(message), doi }
  } catch (error) {
    throw error instanceof Fail ? error : unreachable
  }
}
