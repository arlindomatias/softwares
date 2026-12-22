import { useLayoutEffect, useRef, useState } from 'react'
import type { ArticleData, ArticleType, Author } from '../lib/types.ts'

export const TYPES: [ArticleType, string][] = [
  ['article', 'Artigo'], ['book', 'Livro'], ['chapter', 'Capítulo'], ['conference', 'Trabalho em evento'],
  ['thesis', 'Tese ou dissertação'], ['preprint', 'Preprint'], ['other', 'Outro'],
]

type TextKey = Exclude<keyof ArticleData, 'type'>

export const FORM_FIELDS: { key: TextKey; label: string; lines?: boolean; hint?: string; half?: boolean }[] = [
  { key: 'title', label: 'Título', lines: true },
  { key: 'authors', label: 'Autores', lines: true, hint: 'Um por linha: Sobrenome, Nome' },
  { key: 'journal', label: 'Revista' },
  { key: 'year', label: 'Ano', half: true },
  { key: 'volume', label: 'Volume', half: true },
  { key: 'issue', label: 'Número', half: true },
  { key: 'pages', label: 'Páginas', half: true },
  { key: 'publisher', label: 'Editora' },
  { key: 'doi', label: 'DOI' },
  { key: 'url', label: 'Link' },
  { key: 'abstract', label: 'Resumo', lines: true },
  { key: 'keywords', label: 'Palavras-chave', lines: true, hint: 'Separadas por ponto e vírgula' },
]

export function toText(data: ArticleData, key: TextKey): string {
  if (key === 'authors') return data.authors.map((a) => (a.first ? `${a.last}, ${a.first}` : a.last)).join('\n')
  if (key === 'keywords') return data.keywords.join('; ')
  return String(data[key] ?? '')
}

function parseAuthor(line: string): Author {
  const comma = line.indexOf(',')
  if (comma < 0) return { first: '', last: line.trim() }
  return { first: line.slice(comma + 1).trim(), last: line.slice(0, comma).trim() }
}

/** Throws a message for the user when the text is invalid. */
export function fromText(key: TextKey, text: string): Partial<ArticleData> {
  const value = text.trim()
  if (key === 'authors') return { authors: value.split('\n').map(parseAuthor).filter((a) => a.last || a.first) }
  if (key === 'keywords') return { keywords: value.split(/[;\n]/).map((k) => k.trim()).filter(Boolean) }
  if (key === 'year') {
    if (value && !/^\d{1,4}$/.test(value)) throw new Error('Ano inválido.')
    return { year: value ? Number(value) : null }
  }
  if (key === 'doi') return { doi: value || null }
  if (key === 'title' && !value) throw new Error('O título é obrigatório.')
  return { [key]: value }
}

export function AutoTextarea(props: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const ref = useRef<HTMLTextAreaElement>(null)
  const [width, setWidth] = useState(0)

  useLayoutEffect(() => {
    const observer = new ResizeObserver(() => setWidth(ref.current?.clientWidth ?? 0))
    observer.observe(ref.current!)
    return () => observer.disconnect()
  }, [])

  useLayoutEffect(() => {
    const el = ref.current!
    el.style.height = '0'
    el.style.height = `${el.scrollHeight + 2}px`
  }, [props.value, width])

  return <textarea rows={1} ref={ref} {...props} />
}
