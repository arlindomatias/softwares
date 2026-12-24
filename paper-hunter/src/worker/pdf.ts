import type { Article } from '../shared/types.ts'

/** Returns a link to a free PDF on the site that hosts it, or null. */
export async function findPdf(article: Pick<Article, 'pmid' | 'doi'>, email: string): Promise<string | null> {
  if (article.doi && email) {
    const url = `https://api.unpaywall.org/v2/${encodeURIComponent(article.doi)}?email=${encodeURIComponent(email)}`
    const response = await fetch(url).catch(() => null)
    if (response?.ok) {
      const { best_oa_location: best } = (await response.json()) as any
      if (best?.url_for_pdf) return best.url_for_pdf
    }
  }
  const query = new URLSearchParams({ ids: String(article.pmid), format: 'json', tool: 'paper-hunter', ...(email && { email }) })
  const response = await fetch(`https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/?${query}`)
  if (!response.ok) throw new Error(`PubMed Central returned HTTP ${response.status}`)
  const { records } = (await response.json()) as any
  const pmcid = records?.[0]?.pmcid
  return pmcid ? `https://pmc.ncbi.nlm.nih.gov/articles/${pmcid}/pdf/` : null
}
