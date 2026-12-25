import { useLayoutEffect, useRef, useState } from 'react'
import type { ArticleData, ArticleType, Author } from '../lib/types.ts'
import { tr } from './i18n.ts'

export const TYPES: [ArticleType, string][] = [
  ['article', tr('Article', 'Artigo')], ['book', tr('Book', 'Livro')], ['chapter', tr('Chapter', 'Capítulo')], ['conference', tr('Conference paper', 'Trabalho em evento')],
  ['thesis', tr('Thesis or dissertation', 'Tese ou dissertação')], ['preprint', 'Preprint'], ['other', tr('Other', 'Outro')],
]

type TextKey = Exclude<keyof ArticleData, 'type'>

export const FORM_FIELDS: { key: TextKey; label: string; lines?: boolean; hint?: string; half?: boolean }[] = [
  { key: 'title', label: tr('Title', 'Título'), lines: true },
  { key: 'authors', label: tr('Authors', 'Autores'), lines: true, hint: tr('One per line: Last name, First name', 'Um por linha: Sobrenome, Nome') },
  { key: 'journal', label: tr('Journal', 'Revista') },
  { key: 'year', label: tr('Year', 'Ano'), half: true },
  { key: 'volume', label: 'Volume', half: true },
  { key: 'issue', label: tr('Issue', 'Número'), half: true },
  { key: 'pages', label: tr('Pages', 'Páginas'), half: true },
  { key: 'publisher', label: tr('Publisher', 'Editora') },
  { key: 'doi', label: 'DOI' },
  { key: 'url', label: 'Link' },
  { key: 'abstract', label: tr('Abstract', 'Resumo'), lines: true },
  { key: 'keywords', label: tr('Keywords', 'Palavras-chave'), lines: true, hint: tr('Separated by semicolons', 'Separadas por ponto e vírgula') },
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
    if (value && !/^\d{1,4}$/.test(value)) throw new Error(tr('Invalid year.', 'Ano inválido.'))
    return { year: value ? Number(value) : null }
  }
  if (key === 'doi') return { doi: value || null }
  if (key === 'title' && !value) throw new Error(tr('The title is required.', 'O título é obrigatório.'))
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
