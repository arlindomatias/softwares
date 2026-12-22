// SICI DOIs carry one <...::...> group. Other angle brackets are markup.
const BODY = String.raw`(?:[^\s"<>]|<[^\s"<>]*::[^\s"<>]*>)`
const BARE = new RegExp(String.raw`^10\.\d{4,9}(?:\.\d+)*/${BODY}+$`)
const IN_TEXT = new RegExp(String.raw`(?<![\w.])10\.\d{4,9}(?:\.\d+)*/${BODY}*`, 'g')
const NEXT_LINE = new RegExp(String.raw`^[ \t]*\r?\n[ \t]*(${BODY}+)`)

const OPENING: Record<string, string> = { ')': '(', ']': '[', '}': '{' }

function trimDoi(doi: string): string {
  for (;;) {
    const last = doi.at(-1) ?? ''
    const open = OPENING[last]
    const unbalanced = open !== undefined && doi.split(last).length > doi.split(open).length
    if (!unbalanced && !/[.,;:!?'’”*]/.test(last)) return doi
    doi = doi.slice(0, -1)
  }
}

function validDoi(candidate: string): string | null {
  const doi = trimDoi(candidate)
  return BARE.test(doi) ? doi.toLowerCase() : null
}

/** Accepts a bare DOI, `doi:` prefix or doi.org link. Returns it bare and lowercase, or null. */
export function parseDoi(input: string): string | null {
  let text = input.trim()
  const link = /^(?:https?:\/\/)?(?:dx\.|www\.)?doi\.org\//i.exec(text)
  if (link) {
    text = text.slice(link[0].length).split(/[?#]/)[0]
    try {
      text = decodeURIComponent(text)
    } catch {
      // A stray % stays literal.
    }
  } else {
    text = text.replace(/^doi\s*:\s*/i, '')
  }
  return validDoi(text)
}

function continuesOnNextLine(doi: string, next: string): boolean {
  if (/[-_/(]$/.test(doi)) return true
  if (!doi.endsWith('.')) return false
  // A final period may end a sentence, so require something DOI shaped.
  if (!/\d/.test(doi.slice(doi.indexOf('/') + 1))) return /^[a-z0-9]/.test(next)
  return /^[a-z0-9]*\d[\w()-]*\.[\w()-]/.test(next)
}

/** First DOI in free text such as PDF pages. Handles trailing punctuation and line breaks. */
export function findDoi(text: string): string | null {
  const clean = text.replace(/[\u00ad\u200b]/g, '')
  for (const match of clean.matchAll(IN_TEXT)) {
    let candidate = match[0]
    let rest = clean.slice(match.index + candidate.length)
    for (;;) {
      const next = NEXT_LINE.exec(rest)
      if (!next || !continuesOnNextLine(candidate, next[1])) break
      candidate += next[1]
      rest = rest.slice(next[0].length)
    }
    const doi = validDoi(candidate)
    if (doi) return doi
  }
  return null
}
