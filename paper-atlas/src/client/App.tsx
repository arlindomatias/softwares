import { useCallback, useEffect, useRef, useState } from 'react'
import type {
  Article, ArticleSummary, CitationStyle, Counts, ExportFormat, Folder, ImportSummary, PdfUploadResult, Scope, SortKey, Tag,
} from '../lib/types.ts'
import { api, type ArticlePatch, type BulkAction } from './api.ts'
import { Details, STYLES } from './Details.tsx'
import {
  AddDialog, Confirm, ExportDialog, ImportDialog, LibraryDialog, Modal, type AddTab, type Confirmation, type ExportRange,
} from './dialogs.tsx'
import { Icon } from './icons.tsx'
import { Menu, menuBelow, type MenuItem, type MenuState } from './Menu.tsx'
import { Sidebar } from './Sidebar.tsx'
import { NO_SELECTION, Table, only, type Selection } from './Table.tsx'
import { FIELDS, useUrlQuery } from './url.ts'
import logo from '../../paper-atlas.svg'
import { LANGUAGES, LOCALE, language, setLanguage, tr } from './i18n.ts'

function Splitter({ label, width, sign, onResize }: { label: string; width: number; sign: 1 | -1; onResize: (width: number) => void }) {
  const start = useRef({ x: 0, width: 0 })
  const resize = (w: number) => onResize(Math.min(600, Math.max(160, w)))
  return (
    <div
      className="splitter"
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuenow={width}
      aria-valuemin={160}
      aria-valuemax={600}
      tabIndex={0}
      onPointerDown={(e) => {
        e.preventDefault()
        e.currentTarget.setPointerCapture(e.pointerId)
        start.current = { x: e.clientX, width }
      }}
      onPointerMove={(e) => {
        if (e.currentTarget.hasPointerCapture(e.pointerId)) resize(start.current.width + sign * (e.clientX - start.current.x))
      }}
      onKeyDown={(e) => {
        if (e.key === 'ArrowLeft') resize(width - sign * 16)
        if (e.key === 'ArrowRight') resize(width + sign * 16)
      }}
    />
  )
}

export function App() {
  const [query, setQuery] = useUrlQuery()
  const [term, setTerm] = useState(query.q)
  const [version, setVersion] = useState(0)
  const [rows, setRows] = useState<ArticleSummary[]>([])
  const [loaded, setLoaded] = useState<string | null>(null)
  const [loadError, setLoadError] = useState('')
  const [counts, setCounts] = useState<Counts | null>(null)
  const [folders, setFolders] = useState<Folder[]>([])
  const [tags, setTags] = useState<Tag[]>([])
  const [selection, setSelection] = useState<Selection>(NO_SELECTION)
  const [reveal, setReveal] = useState<number | null>(null)
  const [detail, setDetail] = useState<Article | null>(null)
  const [viewer, setViewer] = useState<ArticleSummary | Article | null>(null)
  const [status, setStatus] = useState<{ text: string; error?: boolean } | null>(null)
  const [busy, setBusy] = useState(false)
  const [menu, setMenu] = useState<MenuState | null>(null)
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null)
  const [addTab, setAddTab] = useState<AddTab | null>(null)
  const [uploads, setUploads] = useState<PdfUploadResult[]>([])
  const [uploading, setUploading] = useState(0)
  const [summary, setSummary] = useState<ImportSummary | null>(null)
  const [exporting, setExporting] = useState(false)
  const [library, setLibrary] = useState(false)
  const [manualCopy, setManualCopy] = useState<string | null>(null)
  const [canQuit, setCanQuit] = useState(false)
  const [closed, setClosed] = useState(false)
  const [dropping, setDropping] = useState(false)
  const [sideWidth, setSideWidth] = useState(() => (innerWidth < 1200 ? 180 : 220))
  const [detailsWidth, setDetailsWidth] = useState(() => (innerWidth < 1200 ? 280 : 330))
  const importInput = useRef<HTMLInputElement>(null)
  const lastKey = useRef<string | null>(null)
  const uploadQueue = useRef(Promise.resolve())

  const key = JSON.stringify(query)
  const selected = [...selection.ids]
  const singleId = selected.length === 1 ? selected[0] : null
  const article = detail?.id === singleId ? detail : null

  const reload = useCallback(() => setVersion((v) => v + 1), [])
  const closeMenu = useCallback(() => setMenu(null), [])
  const fail = useCallback((e: unknown) => setStatus({ text: (e as Error).message, error: true }), [])

  /** Runs a change, reports its error and reloads everything. */
  async function change<T>(task: () => Promise<T>): Promise<T | undefined> {
    setStatus(null)
    try {
      return await task()
    } catch (e) {
      fail(e)
    } finally {
      reload()
    }
  }

  useEffect(() => setTerm(query.q), [query.q])
  useEffect(() => {
    if (term === query.q) return
    const timer = setTimeout(() => setQuery({ q: term }), 250)
    return () => clearTimeout(timer)
  }, [term])

  useEffect(() => {
    const controller = new AbortController()
    api.articles(query, controller.signal).then(
      (list) => {
        if (controller.signal.aborted) return
        const newView = lastKey.current !== key
        lastKey.current = key
        setRows(list)
        setLoaded(key)
        setLoadError('')
        // An edit may drop the open article from the filter: keep it in the details.
        setSelection((s) => {
          if (!s.ids.size || (!newView && s.ids.size === 1)) return s
          const ids = new Set(list.filter((r) => s.ids.has(r.id)).map((r) => r.id))
          return ids.size === s.ids.size ? s : { ...s, ids }
        })
      },
      (e) => {
        if (controller.signal.aborted) return
        setRows([])
        setLoaded(key)
        setLoadError((e as Error).message)
      },
    )
    return () => controller.abort()
  }, [key, version])

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    Promise.all([api.counts(signal), api.folders(signal), api.tags(signal)]).then(
      ([c, f, t]) => {
        setCounts(c)
        setFolders(f)
        setTags(t)
      },
      (e) => {
        if (signal.aborted) return
        setCounts(null)
        setFolders([])
        setTags([])
        fail(e)
      },
    )
    return () => controller.abort()
  }, [version])

  useEffect(() => {
    if (singleId === null) return
    const controller = new AbortController()
    api.article(singleId, controller.signal).then(setDetail, (e) => {
      if (controller.signal.aborted) return
      setSelection(NO_SELECTION)
      fail(e)
    })
    return () => controller.abort()
  }, [singleId, version])

  useEffect(() => setViewer(null), [query.scope])

  useEffect(() => {
    api.app().then((a) => setCanQuit(a.canQuit), () => {})
  }, [])

  function upload(files: File[]) {
    setAddTab('pdf')
    setUploading((n) => n + files.length)
    // One request at a time: Crossref rate-limits parallel lookups.
    uploadQueue.current = uploadQueue.current.then(async () => {
      try {
        const results = await api.uploadPdfs(files)
        setUploads((u) => [...u, ...results])
      } catch (e) {
        const message = (e as Error).message
        setUploads((u) => [...u, ...files.map((f) => ({ filename: f.name, status: 'error' as const, articleId: null, message }))])
      }
      setUploading((n) => n - files.length)
      reload()
    })
  }

  useEffect(() => {
    const files = (e: DragEvent) => e.dataTransfer?.types.includes('Files')
    const over = (e: DragEvent) => {
      if (!files(e)) return
      e.preventDefault()
      setDropping(true)
    }
    const leave = (e: DragEvent) => {
      if (!e.relatedTarget) setDropping(false)
    }
    const drop = (e: DragEvent) => {
      if (!files(e)) return
      e.preventDefault()
      setDropping(false)
      if (e.dataTransfer!.files.length) upload([...e.dataTransfer!.files])
    }
    addEventListener('dragover', over)
    addEventListener('dragleave', leave)
    addEventListener('drop', drop)
    return () => {
      removeEventListener('dragover', over)
      removeEventListener('dragleave', leave)
      removeEventListener('drop', drop)
    }
  }, [])

  function closeAdd() {
    setAddTab(null)
    setUploads([])
  }

  function show(id: number) {
    closeAdd()
    setViewer(null)
    setTerm('')
    setQuery({ scope: 'all', q: '' })
    setSelection(only(id))
    setReveal(id)
    reload()
  }

  const bulk = (ids: number[], action: BulkAction) => change(() => api.bulk(ids, action))

  function confirmDelete(ids: number[]) {
    setConfirmation({
      title: tr('Delete articles', 'Excluir artigos'),
      message: tr(
        `Delete ${ids.length === 1 ? 'the selected article' : `the ${ids.length} selected articles`}? Stored PDFs are deleted too. This cannot be undone.`,
        `Excluir ${ids.length === 1 ? 'o artigo selecionado' : `os ${ids.length} artigos selecionados`}? Os PDFs guardados também serão apagados. Não é possível desfazer.`,
      ),
      action: tr('Delete', 'Excluir'),
      run: async () => {
        await bulk(ids, { type: 'delete' })
        setSelection(NO_SELECTION)
        if (viewer && ids.includes(viewer.id)) setViewer(null)
      },
    })
  }

  async function cite(ids: number[], style: CitationStyle) {
    setStatus(null)
    let text: string
    try {
      text = (await api.citations(ids, style)).text
    } catch (e) {
      reload()
      return fail(e)
    }
    try {
      await navigator.clipboard.writeText(text)
      setStatus({ text: tr('Citation copied.', 'Citação copiada.') })
    } catch {
      setManualCopy(text)
    }
  }

  async function exportArticles(format: ExportFormat, range: ExportRange) {
    // Selected ids follow the table order.
    const what = range === 'selection'
      ? { ids: rows.filter((r) => selection.ids.has(r.id)).map((r) => r.id) }
      : { scope: range === 'folder' ? query.scope : ('all' as Scope) }
    try {
      const { blob, name } = await api.exportFile(format, what)
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = name
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 10_000)
      setStatus({ text: tr(`File exported: ${name}`, `Arquivo exportado: ${name}`) })
    } catch (e) {
      reload()
      fail(e)
    }
  }

  async function importFile(file: File) {
    setStatus({ text: tr(`Importing ${file.name}...`, `Importando ${file.name}...`) })
    const result = await change(() => api.importFile(file))
    if (result) setSummary(result)
  }

  async function openInSystem(id: number, target: 'viewer' | 'directory') {
    try {
      const { path } = await api.open(id, target)
      setStatus({ text: tr(`Opened: ${path}`, `Aberto: ${path}`) })
    } catch (e) {
      fail(e)
    }
  }

  function bulkItems(ids: number[]): MenuItem[] {
    const inFolder = folders.find((f) => query.scope === `folder:${f.id}`)
    const path = (f: Folder): string => {
      const parent = folders.find((p) => p.id === f.parentId)
      return parent ? `${path(parent)} / ${f.name}` : f.name
    }
    const chosen = rows.filter((r) => ids.includes(r.id))
    const sorted = folders.map((f) => ({ id: f.id, name: path(f) })).sort((a, b) => a.name.localeCompare(b.name, 'pt-BR'))
    return [
      { label: tr('Add to folder', 'Adicionar à pasta'), items: sorted.map((f) => ({ label: f.name, run: () => bulk(ids, { type: 'addFolder', folderId: f.id }) })) },
      {
        label: tr('Remove from folder', 'Remover da pasta'),
        items: sorted.filter((f) => chosen.some((r) => r.folderIds.includes(f.id)))
          .map((f) => ({ label: f.name, run: () => bulk(ids, { type: 'removeFolder', folderId: f.id }) })),
      },
      ...(inFolder ? [{
        label: tr(`Move from "${inFolder.name}" to`, `Mover de "${inFolder.name}" para`),
        items: sorted.filter((f) => f.id !== inFolder.id)
          .map((f) => ({ label: f.name, run: () => bulk(ids, { type: 'moveFolder', from: inFolder.id, to: f.id }) })),
      }, { label: tr(`Remove from "${inFolder.name}"`, `Remover de "${inFolder.name}"`), run: () => bulk(ids, { type: 'removeFolder', folderId: inFolder.id }) }] : []),
      { label: tr('Add tag', 'Adicionar etiqueta'), line: true, items: tags.map((t) => ({ label: t.name, run: () => bulk(ids, { type: 'addTag', tagId: t.id }) })) },
      {
        label: tr('Remove tag', 'Remover etiqueta'),
        items: tags.filter((t) => chosen.some((r) => r.tagIds.includes(t.id)))
          .map((t) => ({ label: t.name, run: () => bulk(ids, { type: 'removeTag', tagId: t.id }) })),
      },
      { label: tr('Mark as read', 'Marcar como lido'), line: true, run: () => bulk(ids, { type: 'read', value: true }) },
      { label: tr('Mark as unread', 'Marcar como não lido'), run: () => bulk(ids, { type: 'read', value: false }) },
      { label: tr('Add to favorites', 'Adicionar aos favoritos'), run: () => bulk(ids, { type: 'favorite', value: true }) },
      { label: tr('Remove from favorites', 'Remover dos favoritos'), run: () => bulk(ids, { type: 'favorite', value: false }) },
      { label: tr('Copy citation', 'Copiar citação'), line: true, items: STYLES.map(([style, label]) => ({ label, run: () => cite(ids, style) })) },
      { label: tr('Export...', 'Exportar...'), run: () => setExporting(true) },
      { label: tr('Delete...', 'Excluir...'), line: true, danger: true, run: () => confirmDelete(ids) },
    ]
  }

  function view(row: ArticleSummary | Article) {
    if (row.hasPdf) setViewer(row)
    else setStatus({ text: tr('This article has no PDF.', 'Este artigo não tem PDF.') })
  }

  const sort = (s: SortKey) =>
    setQuery({ sort: s, dir: query.sort === s ? (query.dir === 'asc' ? 'desc' : 'asc') : s === 'year' || s === 'addedAt' ? 'desc' : 'asc' })

  async function save(id: number, patch: ArticlePatch) {
    setStatus(null)
    try {
      const saved = await api.patch(id, patch)
      setDetail((d) => (d?.id === id ? saved : d))
      reload()
    } catch (e) {
      fail(e)
      throw e
    }
  }

  const folder = folders.find((f) => query.scope === `folder:${f.id}`)

  if (closed) return <p className="closed" role="status">{tr('Paper Atlas has stopped. You can close this tab.', 'O Paper Atlas foi encerrado. Você já pode fechar esta aba.')}</p>

  return (
    <div className="app">
      <header className="toolbar">
        <img className="logo" src={logo} alt="Paper Atlas" />
        <div className="search" role="search">
          <Icon name="search" />
          <input
            type="search"
            aria-label={tr('Search', 'Pesquisar')}
            placeholder={tr('Search...', 'Pesquisar...')}
            value={term}
            onChange={(e) => setTerm(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') setTerm('')
              if (e.key === 'Enter') setQuery({ q: term })
            }}
          />
        </div>
        <select aria-label={tr('Search field', 'Campo da pesquisa')} value={query.field} onChange={(e) => setQuery({ field: e.target.value as typeof query.field, q: term })}>
          {FIELDS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <span className="gap" />
        <button className="primary" onClick={() => setAddTab('doi')}><Icon name="plus" />{tr('Add', 'Adicionar')}</button>
        <button onClick={() => importInput.current!.click()}><Icon name="import" />{tr('Import', 'Importar')}</button>
        <button onClick={() => setExporting(true)}><Icon name="export" />{tr('Export', 'Exportar')}</button>
        <button onClick={() => setLibrary(true)}><Icon name="database" />{tr('Library', 'Biblioteca')}</button>
        {canQuit && <button onClick={() => api.quit().then(() => setClosed(true), fail)}><Icon name="close" />{tr('Quit', 'Sair')}</button>}
        <select aria-label={tr('Language', 'Idioma')} value={language} onChange={(e) => setLanguage(e.target.value as typeof language)}>
          {LANGUAGES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <input ref={importInput} type="file" accept=".bib,.ris" hidden onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) importFile(file)
          e.target.value = ''
        }} />
      </header>

      <main style={{ gridTemplateColumns: `${sideWidth}px 4px minmax(360px, 1fr) 4px ${detailsWidth}px` }}>
        <Sidebar
          scope={query.scope}
          counts={counts}
          folders={folders}
          tags={tags}
          onScope={(scope) => setQuery({ scope })}
          onDropOnFolder={(folderId, ids) => bulk(ids, { type: 'addFolder', folderId })}
          onCreateFolder={(name, parentId) => change(() => api.createFolder(name, parentId))}
          onRenameFolder={(id, name) => change(() => api.renameFolder(id, name))}
          onDeleteFolder={(f) => setConfirmation({
            title: tr('Delete folder', 'Excluir pasta'),
            message: tr(`Delete the folder "${f.name}" and its subfolders? The articles stay in the library.`, `Excluir a pasta "${f.name}" e as subpastas? Os artigos continuam na biblioteca.`),
            action: tr('Delete', 'Excluir'),
            run: async () => {
              await change(() => api.deleteFolder(f.id))
              if (query.scope.startsWith('folder:')) setQuery({ scope: 'all' })
            },
          })}
          onCreateTag={(name) => change(() => api.createTag(name))}
          onRenameTag={(id, name) => change(() => api.renameTag(id, name))}
          onDeleteTag={(tag) => setConfirmation({
            title: tr('Delete tag', 'Excluir etiqueta'),
            message: tr(`Delete the tag "${tag.name}"? The articles stay in the library.`, `Excluir a etiqueta "${tag.name}"? Os artigos continuam na biblioteca.`),
            action: tr('Delete', 'Excluir'),
            run: async () => {
              await change(() => api.deleteTag(tag.id))
              if (query.scope === `tag:${tag.id}`) setQuery({ scope: 'all' })
            },
          })}
        />
        <Splitter label={tr('Sidebar width', 'Largura da barra lateral')} width={sideWidth} sign={1} onResize={setSideWidth} />

        <section className="center-pane" aria-busy={loaded !== key}>
          <Table
            rows={rows}
            query={query}
            selection={selection}
            reveal={reveal}
            onRevealed={() => setReveal(null)}
            onSelect={setSelection}
            onSort={sort}
            onOpen={view}
            onDelete={() => confirmDelete(selected)}
            onMenu={(x, y, ids) => setMenu({ x, y, items: bulkItems(ids) })}
            onToggle={(row, flag) => change(() => api.patch(row.id, { [flag]: !row[flag] }))}
          />
          {!rows.length && (
            <div className="empty" role="status">
              {loaded === null ? tr('Loading...', 'Carregando...') : loadError ? (
                <>
                  <p className="error">{loadError}</p>
                  <button onClick={reload}>{tr('Try again', 'Tentar novamente')}</button>
                  <button onClick={() => setLibrary(true)}>{tr('Choose library', 'Escolher biblioteca')}</button>
                </>
              ) : query.q ? tr('No articles found.', 'Nenhum artigo encontrado.') : query.scope === 'all' ? (
                <>
                  <p>{tr('The library is empty.', 'A biblioteca está vazia.')}</p>
                  <button className="primary" onClick={() => setAddTab('doi')}>{tr('Add article', 'Adicionar artigo')}</button>
                </>
              ) : tr('No articles here.', 'Nenhum artigo aqui.')}
            </div>
          )}
          {viewer && (
            <div className="viewer">
              <header>
                <span title={viewer.title}>{viewer.title}</span>
                <button autoFocus onClick={() => setViewer(null)}><Icon name="close" />{tr('Close PDF', 'Fechar PDF')}</button>
              </header>
              <iframe key={`${viewer.id} ${viewer.updatedAt}`} title={tr(`PDF of ${viewer.title}`, `PDF de ${viewer.title}`)} src={`/api/articles/${viewer.id}/pdf`} />
            </div>
          )}
        </section>
        <Splitter label={tr('Details width', 'Largura dos detalhes')} width={detailsWidth} sign={-1} onResize={setDetailsWidth} />

        <aside className="details" aria-label={tr('Article details', 'Detalhes do artigo')}>
          <h2>{tr('Article details', 'Detalhes do artigo')}</h2>
          {article ? (
            <Details
              key={article.id}
              article={article}
              tags={tags}
              busy={busy}
              onSave={(patch) => save(article.id, patch)}
              onError={(text) => setStatus({ text, error: true })}
              onAddTag={(name) => change(async () => {
                const tag = await api.createTag(name)
                await api.bulk([article.id], { type: 'addTag', tagId: tag.id })
              })}
              onRemoveTag={(tagId) => bulk([article.id], { type: 'removeTag', tagId })}
              onRefresh={async () => {
                setBusy(true)
                const fresh = await change(() => api.refresh(article.id))
                if (fresh) setStatus({ text: tr('Data updated from the DOI.', 'Dados atualizados pelo DOI.') })
                setBusy(false)
              }}
              onView={() => view(article)}
              onOpen={(target) => openInSystem(article.id, target)}
              onAttach={(file) => change(() => api.attachPdf(article.id, file))}
              onRemovePdf={() => setConfirmation({
                title: tr('Remove PDF', 'Remover PDF'),
                message: tr('Delete the PDF stored in this article? The article data stays.', 'Apagar o PDF guardado neste artigo? Os dados do artigo continuam.'),
                action: tr('Remove', 'Remover'),
                run: async () => {
                  await change(() => api.removePdf(article.id))
                  if (viewer?.id === article.id) setViewer(null)
                },
              })}
              onCite={(style) => cite([article.id], style)}
            />
          ) : selected.length > 1 ? (
            <div className="details-body">
              <p className="big">{selected.length} {tr('articles selected', 'artigos selecionados')}</p>
              <div className="bulk">
                {bulkItems(selected).map((item) => (
                  <button
                    key={item.label}
                    className={`${item.line ? 'line' : ''} ${item.danger ? 'danger' : ''}`}
                    disabled={item.items?.length === 0}
                    aria-haspopup={item.items ? 'menu' : undefined}
                    onClick={(e) => (item.items ? setMenu(menuBelow(e.currentTarget, item.items)) : item.run?.())}
                  >
                    {item.label}
                    {item.items && <Icon name="down" />}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <p className="hint">{singleId === null ? tr('Select an article.', 'Selecione um artigo.') : tr('Loading...', 'Carregando...')}</p>
          )}
        </aside>
      </main>

      <footer className="statusbar">
        <span>{rows.length.toLocaleString(LOCALE)} {tr('article(s)', 'artigo(s)')}{selected.length > 1 && `, ${selected.length} ${tr('selected', 'selecionados')}`}</span>
        <span className={status?.error ? 'error' : ''} role={status?.error ? 'alert' : 'status'}>{status?.text}</span>
      </footer>

      {dropping && <div className="drop-hint">{tr('Drop the PDFs to add them', 'Solte os PDFs para adicionar')}</div>}
      {menu && <Menu menu={menu} onClose={closeMenu} />}
      {addTab && (
        <AddDialog
          tab={addTab}
          onTab={setAddTab}
          uploads={uploads}
          uploading={uploading}
          onUpload={upload}
          onCreated={(a) => show(a.id)}
          onShow={show}
          onClose={closeAdd}
        />
      )}
      {summary && <ImportDialog summary={summary} onClose={() => setSummary(null)} />}
      {exporting && (
        <ExportDialog folderName={folder?.name ?? null} selected={selected.length} onExport={exportArticles} onClose={() => setExporting(false)} />
      )}
      {library && (
        <LibraryDialog
          onClose={() => setLibrary(false)}
          onChanged={() => {
            setSelection(NO_SELECTION)
            setViewer(null)
            setTerm('')
            setQuery({ scope: 'all', q: '' })
            setStatus(null)
            reload()
          }}
        />
      )}
      {confirmation && <Confirm confirmation={confirmation} onClose={() => setConfirmation(null)} />}
      {manualCopy !== null && (
        <Modal title={tr('Copy citation', 'Copiar citação')} onClose={() => setManualCopy(null)} wide>
          <textarea data-focus readOnly rows={10} aria-label={tr('Citation', 'Citação')} value={manualCopy} onFocus={(e) => e.target.select()} />
          <footer><button onClick={() => setManualCopy(null)}>{tr('Close', 'Fechar')}</button></footer>
        </Modal>
      )}
    </div>
  )
}
