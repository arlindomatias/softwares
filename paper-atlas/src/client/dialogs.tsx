import { useEffect, useId, useRef, useState } from 'react'
import type { Article, ExportFormat, ImportSummary, LibraryInfo, PdfUploadResult } from '../lib/types.ts'
import { ApiFailure, api, type Listing } from './api.ts'
import { AutoTextarea, FORM_FIELDS, TYPES, fromText } from './fields.tsx'
import { Icon } from './icons.tsx'
import { LOCALE, tr } from './i18n.ts'

export function Modal({ title, onClose, wide, children }: { title: string; onClose: () => void; wide?: boolean; children: React.ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  const id = useId()
  const [previous] = useState(() => document.activeElement as HTMLElement | null)

  useEffect(() => {
    const dialog = ref.current!
    if (!dialog.open) dialog.showModal()
    dialog.querySelector<HTMLElement>('[data-focus]')?.focus()
    return () => previous?.focus()
  }, [])

  return (
    <dialog ref={ref} className={wide ? 'wide' : ''} aria-labelledby={id} onCancel={(e) => {
      e.preventDefault()
      onClose()
    }}>
      <header>
        <h1 id={id}>{title}</h1>
        <button className="plain" aria-label={tr('Close', 'Fechar')} onClick={onClose}><Icon name="close" /></button>
      </header>
      <div className="content">{children}</div>
    </dialog>
  )
}

export interface Confirmation {
  title: string
  message: string
  action: string
  run: () => void
}

export function Confirm({ confirmation, onClose }: { confirmation: Confirmation; onClose: () => void }) {
  return (
    <Modal title={confirmation.title} onClose={onClose}>
      <p>{confirmation.message}</p>
      <footer>
        <button data-focus onClick={onClose}>{tr('Cancel', 'Cancelar')}</button>
        <button className="primary" onClick={() => {
          onClose()
          confirmation.run()
        }}>{confirmation.action}</button>
      </footer>
    </Modal>
  )
}

export type AddTab = 'doi' | 'pdf' | 'manual'

const UPLOAD_STATUS: Record<PdfUploadResult['status'], string> = {
  added: tr('Added', 'Adicionado'), review: tr('Needs review', 'Revisar dados'), duplicate: tr('Duplicate', 'Duplicado'), attached: tr('PDF attached', 'PDF anexado'), error: tr('Error', 'Erro'),
}

interface AddProps {
  tab: AddTab
  onTab: (tab: AddTab) => void
  uploads: PdfUploadResult[]
  uploading: number
  onUpload: (files: File[]) => void
  onCreated: (article: Article) => void
  onShow: (articleId: number) => void
  onClose: () => void
}

export function AddDialog(props: AddProps) {
  const { tab } = props
  const [doi, setDoi] = useState('')
  const [manual, setManual] = useState<Record<string, string>>({ type: 'article' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<{ message: string; articleId?: number } | null>(null)

  async function submit(create: () => Promise<Article>) {
    setBusy(true)
    setError(null)
    try {
      props.onCreated(await create())
    } catch (e) {
      setError({ message: (e as Error).message, articleId: e instanceof ApiFailure ? e.articleId : undefined })
      setBusy(false)
    }
  }

  const problem = error && (
    <p className="error" role="alert">
      {error.message}{' '}
      {error.articleId !== undefined && (
        <button type="button" className="link" onClick={() => props.onShow(error.articleId!)}>{tr('View existing article', 'Ver artigo existente')}</button>
      )}
    </p>
  )

  return (
    <Modal title={tr('Add article', 'Adicionar artigo')} onClose={props.onClose} wide>
      <div className="tabs" role="tablist">
        {([['doi', 'DOI'], ['pdf', 'PDF'], ['manual', 'Manual']] as const).map(([value, label]) => (
          <button key={value} role="tab" aria-selected={tab === value} onClick={() => {
            setError(null)
            props.onTab(value)
          }}>{label}</button>
        ))}
      </div>

      {tab === 'doi' && (
        <form onSubmit={(e) => {
          e.preventDefault()
          submit(() => api.createByDoi(doi.trim()))
        }}>
          <label className="stack">
            {tr('DOI or doi.org link', 'DOI ou link doi.org')}
            <input data-focus autoFocus value={doi} placeholder="10.1000/xyz123" onChange={(e) => setDoi(e.target.value)} />
          </label>
          {problem}
          <footer>
            <button className="primary" disabled={busy || !doi.trim()}>{busy ? tr('Searching...', 'Buscando...') : tr('Add', 'Adicionar')}</button>
          </footer>
        </form>
      )}

      {tab === 'pdf' && (
        <>
          <label className="dropzone">
            <Icon name="pdf" />
            <span>{tr('Drag PDFs to the window or choose the files', 'Arraste PDFs para a janela ou escolha os arquivos')}</span>
            <input type="file" accept="application/pdf,.pdf" multiple onChange={(e) => {
              if (e.target.files?.length) props.onUpload([...e.target.files])
              e.target.value = ''
            }} />
          </label>
          <ul className="results" aria-live="polite">
            {props.uploads.map((u, i) => (
              <li key={i}>
                <span className={`status ${u.status}`}>{UPLOAD_STATUS[u.status]}</span>
                <span>
                  <b>{u.filename}</b><br />{u.message}{' '}
                  {u.articleId !== null && <button className="link" onClick={() => props.onShow(u.articleId!)}>{tr('View article', 'Ver artigo')}</button>}
                </span>
              </li>
            ))}
          </ul>
          {props.uploading > 0 && <p role="status">{tr(`Uploading ${props.uploading} file(s)...`, `Enviando ${props.uploading} arquivo(s)...`)}</p>}
          <footer><button onClick={props.onClose}>{tr('Close', 'Fechar')}</button></footer>
        </>
      )}

      {tab === 'manual' && (
        <form onSubmit={(e) => {
          e.preventDefault()
          submit(async () => {
            const data = { type: manual.type as Article['type'] }
            for (const f of FORM_FIELDS) Object.assign(data, fromText(f.key, manual[f.key] ?? ''))
            return api.create(data)
          })
        }}>
          <div className="fields">
            <label>
              <span>{tr('Type', 'Tipo')}</span>
              <select value={manual.type} onChange={(e) => setManual({ ...manual, type: e.target.value })}>
                {TYPES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            {FORM_FIELDS.map((f) => {
              const field = {
                value: manual[f.key] ?? '',
                placeholder: f.hint,
                required: f.key === 'title',
                onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setManual({ ...manual, [f.key]: e.target.value }),
              }
              return (
                <label key={f.key} className={`field ${f.half ? 'half' : ''} ${f.key}`}>
                  <span>{f.label}</span>
                  {f.lines ? <AutoTextarea {...field} /> : <input {...field} />}
                </label>
              )
            })}
          </div>
          {problem}
          <footer>
            <button type="button" onClick={props.onClose}>{tr('Cancel', 'Cancelar')}</button>
            <button className="primary" disabled={busy}>{tr('Add', 'Adicionar')}</button>
          </footer>
        </form>
      )}
    </Modal>
  )
}

export function ImportDialog({ summary, onClose }: { summary: ImportSummary; onClose: () => void }) {
  return (
    <Modal title={tr('Import finished', 'Importação concluída')} onClose={onClose}>
      <p>
        {tr(
          `${summary.added} added, ${summary.duplicates.length} skipped as duplicates, ${summary.errors.length} error(s).`,
          `${summary.added} adicionado(s), ${summary.duplicates.length} ignorado(s) por duplicidade, ${summary.errors.length} erro(s).`,
        )}
      </p>
      {summary.duplicates.length > 0 && (
        <>
          <h3>{tr('Duplicates', 'Duplicados')}</h3>
          <ul className="list">{summary.duplicates.map((d, i) => <li key={i}>{d.title} <small>{d.doi}</small></li>)}</ul>
        </>
      )}
      {summary.errors.length > 0 && (
        <>
          <h3>{tr('Errors', 'Erros')}</h3>
          <ul className="list">{summary.errors.map((e, i) => <li key={i}>{e}</li>)}</ul>
        </>
      )}
      <footer><button data-focus className="primary" onClick={onClose}>OK</button></footer>
    </Modal>
  )
}

export type ExportRange = 'library' | 'folder' | 'selection'

export function ExportDialog({ folderName, selected, onExport, onClose }: {
  folderName: string | null
  selected: number
  onExport: (format: ExportFormat, range: ExportRange) => void
  onClose: () => void
}) {
  const [format, setFormat] = useState<ExportFormat>('bibtex')
  const [range, setRange] = useState<ExportRange>(selected ? 'selection' : folderName ? 'folder' : 'library')
  const ranges: [ExportRange, string, boolean][] = [
    ['library', tr('Entire library', 'Biblioteca inteira'), true],
    ['folder', folderName ? tr(`Current folder: ${folderName}`, `Pasta atual: ${folderName}`) : tr('Current folder', 'Pasta atual'), folderName !== null],
    ['selection', tr(`Selection (${selected})`, `Seleção (${selected})`), selected > 0],
  ]
  return (
    <Modal title={tr('Export', 'Exportar')} onClose={onClose}>
      <fieldset>
        <legend>{tr('Format', 'Formato')}</legend>
        {([['bibtex', 'BibTeX (.bib)'], ['ris', 'RIS (.ris)']] as const).map(([value, label]) => (
          <label key={value}><input type="radio" name="format" checked={format === value} onChange={() => setFormat(value)} />{label}</label>
        ))}
      </fieldset>
      <fieldset>
        <legend>{tr('Articles', 'Artigos')}</legend>
        {ranges.map(([value, label, enabled]) => (
          <label key={value}>
            <input type="radio" name="range" disabled={!enabled} checked={range === value} onChange={() => setRange(value)} />{label}
          </label>
        ))}
      </fieldset>
      <footer>
        <button onClick={onClose}>{tr('Cancel', 'Cancelar')}</button>
        <button data-focus className="primary" onClick={() => {
          onClose()
          onExport(format, range)
        }}>{tr('Export', 'Exportar')}</button>
      </footer>
    </Modal>
  )
}

// A Windows drive such as C:\ is already a full path.
const join = (dir: string, name: string) => /^[A-Z]:\\$/.test(name) ? name : `${dir.replace(/\/$/, '')}/${name}`

export function LibraryDialog({ onChanged, onClose }: { onChanged: () => void; onClose: () => void }) {
  const [current, setCurrent] = useState<LibraryInfo | string | null>(null)
  const [dir, setDir] = useState<string | null>(null)
  const [listing, setListing] = useState<Listing | null>(null)
  const [name, setName] = useState(tr('library.sqlite', 'biblioteca.sqlite'))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    api.library(controller.signal).then(setCurrent, (e) => {
      if (!controller.signal.aborted) setCurrent((e as Error).message)
    })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    api.fs(dir, controller.signal).then(
      (l) => {
        setListing(l)
        setError('')
      },
      (e) => {
        if (!controller.signal.aborted) setError((e as Error).message)
      },
    )
    return () => controller.abort()
  }, [dir])

  // The browser only lists *.sqlite files.
  const file = /\.sqlite$/i.test(name.trim()) ? name.trim() : `${name.trim()}.sqlite`

  async function apply(mode: 'open' | 'create' | 'move') {
    setBusy(true)
    setError('')
    try {
      setCurrent(await api.setLibrary(join(listing!.dir, file), mode))
      onChanged()
      onClose()
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  const exists = listing?.libraries.includes(file) ?? false
  const ready = !busy && listing !== null && name.trim() !== ''
  const missing = current === null || typeof current === 'string' || current.sizeBytes === 0

  return (
    <Modal title={tr('Library file', 'Arquivo da biblioteca')} onClose={onClose} wide>
      <p className="path">
        {current === null ? tr('Loading...', 'Carregando...') : typeof current === 'string' ? (
          <span className="error">{current}</span>
        ) : (
          <>
            {tr('Current', 'Atual')}: <b>{current.path}</b>{' '}
            {current.sizeBytes ? `(${(current.sizeBytes / 1024 / 1024).toLocaleString(LOCALE, { maximumFractionDigits: 1 })} MB)` : tr('(file not found)', '(arquivo não encontrado)')}
          </>
        )}
      </p>
      <div className="browser-bar">
        <button disabled={!listing?.parent} onClick={() => setDir(listing!.parent)}><Icon name="up" />{tr('Up', 'Acima')}</button>
        <span title={listing?.dir}>{listing?.dir}</span>
      </div>
      <ul className="browser" aria-label={tr('Folders and libraries', 'Pastas e bibliotecas')}>
        {listing?.directories.map((d) => (
          <li key={d}><button onClick={() => setDir(join(listing.dir, d))}><Icon name="folder" />{d}</button></li>
        ))}
        {listing?.libraries.map((l) => (
          <li key={l}>
            <button aria-pressed={l === name} onClick={() => setName(l)}><Icon name="database" />{l}</button>
          </li>
        ))}
        {listing && !listing.directories.length && !listing.libraries.length && <li className="hint">{tr('Empty folder.', 'Pasta vazia.')}</li>}
      </ul>
      <label className="stack">
        {tr('File name', 'Nome do arquivo')}
        <input data-focus value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <footer>
        <button onClick={onClose}>{tr('Cancel', 'Cancelar')}</button>
        <button disabled={!ready || exists} title={tr('Create an empty library in this folder', 'Criar uma biblioteca vazia nesta pasta')} onClick={() => apply('create')}>{tr('Create new', 'Criar nova')}</button>
        <button disabled={!ready || exists || missing} title={tr('Move the current library here', 'Mover a biblioteca atual para cá')} onClick={() => apply('move')}>{tr('Move here', 'Mover para cá')}</button>
        <button className="primary" disabled={!ready || !exists} onClick={() => apply('open')}>{tr('Open', 'Abrir')}</button>
      </footer>
    </Modal>
  )
}
