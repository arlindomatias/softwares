export interface SimpleSearch {
  all: string
  any: string
  none: string
  field: 'ti' | 'tiab'
}

const terms = (input: string, field: string) =>
  input
    .split(',')
    .map((term) => term.replaceAll('"', '').trim())
    .filter(Boolean)
    .map((term) => (/\s/.test(term) ? `"${term}"[${field}]` : `${term}[${field}]`))

/** Empty when there is nothing to look for. PubMed cannot run a search made only of exclusions. */
export function buildQuery({ all, any, none, field }: SimpleSearch): string {
  const every = terms(all, field)
  const some = terms(any, field)
  const excluded = terms(none, field)
  const parts = [...every, ...(some.length > 1 && (every.length || excluded.length) ? [`(${some.join(' OR ')})`] : [some.join(' OR ')])]
  const query = parts.filter(Boolean).join(' AND ')
  if (!query || !excluded.length) return query
  return `${every.length + (some.length ? 1 : 0) > 1 ? `(${query})` : query} NOT (${excluded.join(' OR ')})`
}
