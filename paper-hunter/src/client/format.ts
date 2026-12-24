const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** Shows only the parts PubMed gives. Other text, such as "2026 Nov-Dec", stays as it is. */
export function formatDate(value: string): string {
  const match = value.match(/^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?(?:T.*)?$/)
  if (!match) return value
  const [, year, month, day] = match
  return [day && String(+day), month && MONTHS[+month - 1], year].filter(Boolean).join(' ')
}

export function formatDay(value: string): string {
  const days = Math.round((Date.parse(new Date().toISOString().slice(0, 10)) - Date.parse(value.slice(0, 10))) / 86400_000)
  return days === 0 ? 'today' : days === 1 ? 'yesterday' : formatDate(value)
}

export function formatTime(time: number): string {
  return new Date(time).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export function formatAuthors(authors: string[]): string {
  return authors.length > 4 ? `${authors.slice(0, 3).join(', ')} and ${authors.length - 3} more` : authors.join(', ')
}

export const plural = (count: number, word: string) => `${count.toLocaleString('en')} ${word}${count === 1 ? '' : 's'}`
