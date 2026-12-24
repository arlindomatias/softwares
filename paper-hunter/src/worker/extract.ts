import type { Article } from '../shared/types.ts'

// A full XML parser exceeds the 10 ms CPU limit of the free Workers plan.

const ENTITIES: Record<string, string> = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" }
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

const first = (xml: string, re: RegExp) => xml.match(re)?.[1] ?? ''
const tag = (xml: string, name: string) => first(xml, new RegExp(`<${name}(?: [^>]*)?>([\\s\\S]*?)</${name}>`))

export function text(xml: string): string {
  return xml
    .replace(/<[^>]+>/g, '')
    .replace(/&(?:#x([0-9a-f]+)|#(\d+)|(\w+));/gi, (all, hex, dec, name) =>
      hex ? String.fromCodePoint(parseInt(hex, 16)) : dec ? String.fromCodePoint(+dec) : (ENTITIES[name] ?? all),
    )
    .replace(/\s+/g, ' ')
    .trim()
}

function published(pubDate: string): string {
  const year = tag(pubDate, 'Year')
  if (!year) return text(tag(pubDate, 'MedlineDate'))
  const raw = tag(pubDate, 'Month')
  const month = /^\d+$/.test(raw) ? +raw : MONTHS.indexOf(raw) + 1
  if (!month) return year
  const day = tag(pubDate, 'Day')
  return [year, String(month).padStart(2, '0'), ...(day ? [day.padStart(2, '0')] : [])].join('-')
}

function added(record: string): string {
  const date = first(record, /<PubMedPubDate PubStatus="entrez">([\s\S]*?)<\/PubMedPubDate>/)
  const part = (name: string) => (tag(date, name) || '0').padStart(2, '0')
  return `${part('Year')}-${part('Month')}-${part('Day')}T${part('Hour')}:${part('Minute')}`
}

function extractArticle(record: string): Article {
  const article = first(record, /<Article [^>]*>([\s\S]*?)<\/Article>/)
  const authors = [...tag(article, 'AuthorList').matchAll(/<Author[ >][\s\S]*?<\/Author>/g)].map(([a]) =>
    text(tag(a, 'CollectiveName')) || [text(tag(a, 'LastName')), text(tag(a, 'Initials'))].filter(Boolean).join(' '),
  )
  const abstract = [...tag(article, 'Abstract').matchAll(/<AbstractText([^>]*)>([\s\S]*?)<\/AbstractText>/g)]
    .map((m) => ({ label: text(first(m[1]!, / Label="([^"]*)"/)) || null, text: text(m[2]!) }))
    .filter((section) => section.text)
  const notices = [...record.matchAll(/<CommentsCorrections RefType="([^"]*)">([\s\S]*?)<\/CommentsCorrections>/g)]
    .filter((m) => /Retract|Erratum|ExpressionOfConcern/.test(m[1]!))
    .map((m) => ({ type: m[1]!, pmid: +tag(m[2]!, 'PMID') || null }))
  return {
    pmid: +first(record, /<PMID[^>]*>(\d+)/),
    doi: text(first(article, /<ELocationID[^>]*EIdType="doi"[^>]*>([^<]+)/)) || null,
    title: text(tag(article, 'ArticleTitle')) || text(tag(article, 'VernacularTitle')),
    journal: text(tag(tag(article, 'Journal'), 'Title')),
    authors: authors.filter(Boolean),
    published: published(tag(article, 'PubDate')),
    added: added(record),
    abstract,
    types: [...tag(article, 'PublicationTypeList').matchAll(/<PublicationType [^>]*>([^<]*)/g)].map((m) => text(m[1]!)),
    notices,
  }
}

export function extractArticles(xml: string): Article[] {
  return xml.split('<PubmedArticle>').slice(1).map(extractArticle)
}
