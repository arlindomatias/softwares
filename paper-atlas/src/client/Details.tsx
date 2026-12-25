import { useRef, useState } from 'react'
import type { Article, CitationStyle, Tag } from '../lib/types.ts'
import type { ArticlePatch } from './api.ts'
import { AutoTextarea, FORM_FIELDS, TYPES, fromText, toText } from './fields.tsx'
import { Icon } from './icons.tsx'
import { LOCALE, tr } from './i18n.ts'

export const STYLES: [CitationStyle, string][] = [['abnt', 'ABNT'], ['apa', 'APA'], ['vancouver', 'Vancouver'], ['bibtex', 'BibTeX']]

function Editable({ label, value, lines, placeholder, onSave }: {
  label: string
  value: string
  lines?: boolean
  placeholder?: string
  /** Rejects when the value was not saved. */
  onSave: (value: string) => Promise<void>
}) {
  const [draft, setDraft] = useState<string | null>(null)
  const cancelled = useRef(false)
  const props = {
    value: draft ?? value,
    placeholder: placeholder ?? ' ',
    'aria-label': label,
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setDraft(e.target.value),
    onBlur: () => {
      if (cancelled.current || draft === null || draft === value) {
        cancelled.current = false
        return setDraft(null)
      }
      // Keep the draft if the user resumed typing while saving.
      const done = () => setDraft((current) => (current === draft ? null : current))
      onSave(draft).then(done, done)
    },
    onKeyDown: (e: React.KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>) => {
      if (e.key === 'Escape') {
        cancelled.current = true
        setDraft(null)
        e.currentTarget.blur()
      } else if (e.key === 'Enter' && (!lines || label === tr('Title', 'Título'))) {
        e.preventDefault()
        e.currentTarget.blur()
      }
    },
  }
  return lines ? <AutoTextarea {...props} /> : <input {...props} />
}

interface Props {
  article: Article
  tags: Tag[]
  busy: boolean
  onSave: (patch: ArticlePatch) => Promise<void>
  onError: (message: string) => void
  onAddTag: (name: string) => void
  onRemoveTag: (tagId: number) => void
  onRefresh: () => void
  onView: () => void
  onOpen: (target: 'viewer' | 'directory') => void
  onAttach: (file: File) => void
  onRemovePdf: () => void
  onCite: (style: CitationStyle) => void
}

export function Details(props: Props) {
  const { article, tags } = props
  const [style, setStyle] = useState<CitationStyle>('abnt')
  const file = useRef<HTMLInputElement>(null)

  async function save(key: (typeof FORM_FIELDS)[number]['key'], text: string) {
    let patch
    try {
      patch = fromText(key, text)
    } catch (e) {
      props.onError((e as Error).message)
      throw e
    }
    await props.onSave(patch)
  }

  return (
    <div className="details-body">
      {article.needsReview && (
        <div className="banner">
          <Icon name="review" />
          <span>{tr('Review the data of this article.', 'Revise os dados deste artigo.')}</span>
          <button onClick={() => props.onSave({ needsReview: false }).catch(() => {})}>{tr('Mark as reviewed', 'Marcar como revisado')}</button>
        </div>
      )}
      <div className="buttons">
        <button className="primary" disabled={!article.hasPdf} onClick={props.onView}><Icon name="pdf" />{tr('View PDF', 'Ver PDF')}</button>
        <button disabled={!article.hasPdf} onClick={() => props.onOpen('viewer')}>{tr('Open in system', 'Abrir no sistema')}</button>
        <button disabled={!article.hasPdf} onClick={() => props.onOpen('directory')}>{tr('Open folder', 'Abrir pasta')}</button>
        {article.hasPdf ? (
          <button onClick={props.onRemovePdf}>{tr('Remove PDF', 'Remover PDF')}</button>
        ) : (
          <button onClick={() => file.current!.click()}>{tr('Attach PDF', 'Anexar PDF')}</button>
        )}
        <input ref={file} type="file" accept="application/pdf,.pdf" hidden onChange={(e) => {
          const chosen = e.target.files?.[0]
          if (chosen) props.onAttach(chosen)
          e.target.value = ''
        }} />
        <button disabled={!article.doi || props.busy} title={article.doi ? '' : tr('Enter the DOI first', 'Informe o DOI primeiro')} onClick={props.onRefresh}>
          {tr('Update via DOI', 'Atualizar via DOI')}
        </button>
      </div>
      <div className="buttons">
        <select aria-label={tr('Citation style', 'Estilo de citação')} value={style} onChange={(e) => setStyle(e.target.value as CitationStyle)}>
          {STYLES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <button onClick={() => props.onCite(style)}>{tr('Copy citation', 'Copiar citação')}</button>
      </div>

      <div className="fields">
        <label>
          <span>{tr('Type', 'Tipo')}</span>
          <select value={article.type} onChange={(e) => props.onSave({ type: e.target.value as Article['type'] }).catch(() => {})}>
            {TYPES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        {FORM_FIELDS.map((f) => (
          <div key={f.key} className={`field ${f.half ? 'half' : ''} ${f.key}`}>
            <span aria-hidden="true" title={f.hint}>{f.label}</span>
            <Editable label={f.label} lines={f.lines} placeholder={f.hint} value={toText(article, f.key)} onSave={(text) => save(f.key, text)} />
          </div>
        ))}
        <div className="field">
          <span>{tr('Tags', 'Etiquetas')}</span>
          <div className="chips">
            {tags.filter((t) => article.tagIds.includes(t.id)).map((t) => (
              <span key={t.id} className="chip">
                {t.name}
                <button aria-label={tr(`Remove tag ${t.name}`, `Remover etiqueta ${t.name}`)} title={tr('Remove', 'Remover')} onClick={() => props.onRemoveTag(t.id)}><Icon name="close" /></button>
              </span>
            ))}
            <input
              aria-label={tr('Add tag', 'Adicionar etiqueta')}
              placeholder={tr('Add tag', 'Adicionar etiqueta')}
              list="tag-names"
              onKeyDown={(e) => {
                if (e.key === 'Escape') e.currentTarget.value = ''
                const name = e.currentTarget.value.trim()
                if (e.key !== 'Enter' || !name) return
                props.onAddTag(name)
                e.currentTarget.value = ''
              }}
            />
            <datalist id="tag-names">
              {tags.filter((t) => !article.tagIds.includes(t.id)).map((t) => <option key={t.id} value={t.name} />)}
            </datalist>
          </div>
        </div>
      </div>

      <p className="meta">
        {article.doi && <><a href={`https://doi.org/${article.doi}`} target="_blank" rel="noreferrer">{tr('Open on doi.org', 'Abrir no doi.org')}</a><br /></>}
        {/^https?:\/\//i.test(article.url) && <><a href={article.url} target="_blank" rel="noreferrer">{tr('Open link', 'Abrir link')}</a><br /></>}
        {article.pdfName && <>{tr('File', 'Arquivo')}: {article.pdfName}<br /></>}
        {tr('Added on', 'Adicionado em')} {new Date(article.addedAt).toLocaleString(LOCALE)}
      </p>
    </div>
  )
}
