import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { Hono } from 'hono'
import { findDoi, parseDoi } from '../../lib/doi.ts'
import type { ArticleData, PdfUploadResult } from '../../lib/types.ts'
import type { Deps } from '../app.ts'
import { fetchByDoi } from '../crossref.ts'
import { bad, Fail } from '../errors.ts'
import { articleFields, emptyArticle, formBody, isObject, jsonBody, toId, toIds } from '../input.ts'
import { transaction } from '../library.ts'
import { diskName, isPdf, pdfText, safeName } from '../pdf.ts'
import {
  assertNewDoi, findByDoi, getArticle, getPdf, insertArticle, listArticles, setPdf, updateArticle,
} from '../store.ts'
import { tr } from '../../lib/language.ts'

async function pdfFile(file: unknown): Promise<{ name: string; bytes: Uint8Array }> {
  if (!(file instanceof File)) throw bad(tr('Send a PDF file.', 'Envie um arquivo PDF.'))
  const bytes = new Uint8Array(await file.arrayBuffer())
  if (!isPdf(bytes)) throw bad(tr('The file is not a PDF.', 'O arquivo não é um PDF.'))
  return { name: safeName(file.name), bytes }
}

async function upload({ library, fetch }: Deps, file: File | string): Promise<PdfUploadResult> {
  const filename = file instanceof File ? file.name : ''
  try {
    const { name, bytes } = await pdfFile(file)
    const doi = findDoi(await pdfText(bytes))

    const attach = (): PdfUploadResult | undefined => {
      const db = library.db()
      const id = doi ? findByDoi(db, doi) : undefined
      if (id === undefined) return
      if (getArticle(db, id).hasPdf) {
        return { filename, status: 'duplicate', articleId: id, message: tr('The article is already in the library.', 'Artigo já está na biblioteca.') }
      }
      setPdf(db, id, name, bytes)
      return { filename, status: 'attached', articleId: id, message: tr('PDF attached to the existing article.', 'PDF anexado ao artigo existente.') }
    }
    const existing = attach()
    if (existing) return existing

    let data: ArticleData = { ...emptyArticle(name.slice(0, -4)), doi }
    let review = true
    let message = tr('No DOI found in the PDF. Review the data.', 'DOI não encontrado no PDF. Revise os dados.')
    if (doi) {
      try {
        const found = await fetchByDoi(fetch, doi)
        review = !found.title
        data = { ...found, title: found.title || data.title }
        message = review ? tr('Crossref has no title. Review the data.', 'Crossref sem título. Revise os dados.') : tr('Article added.', 'Artigo adicionado.')
      } catch (error) {
        if (!(error instanceof Fail)) throw error
        message = `${error.message} ${tr('Review the data.', 'Revise os dados.')}`
      }
    }
    // Another request may have added the DOI while Crossref answered.
    const added = attach()
    if (added) return added
    const db = library.db()
    const id = transaction(db, () => {
      const id = insertArticle(db, data, review)
      setPdf(db, id, name, bytes)
      return id
    })
    return { filename, status: review ? 'review' : 'added', articleId: id, message }
  } catch (error) {
    if (!(error instanceof Fail)) console.error(error)
    const message = error instanceof Fail ? error.message : tr('Failed to process the file.', 'Falha ao processar o arquivo.')
    return { filename, status: 'error', articleId: null, message }
  }
}

function parseRange(header: string | undefined, size: number): [number, number] | 'invalid' | undefined {
  const match = /^bytes=(\d*)-(\d*)$/.exec(header ?? '')
  if (!match || (!match[1] && !match[2])) return
  const start = match[1] ? Number(match[1]) : Math.max(size - Number(match[2]), 0)
  const end = match[1] && match[2] ? Math.min(Number(match[2]), size - 1) : size - 1
  return start > end || start >= size ? 'invalid' : [start, end]
}

export function articleRoutes(deps: Deps) {
  const { library, fetch, cacheDir, opener } = deps
  const routes = new Hono()

  routes.get('/', (c) => c.json(listArticles(library.db(), c.req.query())))

  routes.post('/', async (c) => {
    const fields = articleFields(await jsonBody(c))
    if (!fields.title) throw bad(tr('The title is required.', 'O título é obrigatório.'))
    const db = library.db()
    const id = insertArticle(db, { ...emptyArticle(fields.title), ...fields })
    return c.json(getArticle(db, id), 201)
  })

  routes.post('/doi', async (c) => {
    const { doi: input } = await jsonBody(c)
    const doi = typeof input === 'string' ? parseDoi(input) : null
    if (!doi) throw bad(tr('Invalid DOI.', 'DOI inválido.'))
    assertNewDoi(library.db(), doi)
    const found = await fetchByDoi(fetch, doi)
    const db = library.db()
    const id = insertArticle(db, { ...found, title: found.title || doi }, !found.title)
    return c.json(getArticle(db, id), 201)
  })

  routes.post('/pdf', async (c) => {
    const files = (await formBody(c)).getAll('files')
    if (!files.length) throw bad(tr('No files sent.', 'Nenhum arquivo enviado.'))
    library.db()
    const results: PdfUploadResult[] = []
    for (const file of files) results.push(await upload(deps, file))
    return c.json(results)
  })

  routes.post('/bulk', async (c) => {
    const body = await jsonBody(c)
    const ids = toIds(body.ids)
    const action = body.action
    if (!isObject(action)) throw bad(tr('Invalid action.', 'Ação inválida.'))
    const db = library.db()

    const folder = (value: unknown) => {
      const id = toId(value)
      if (!db.prepare('SELECT 1 FROM folders WHERE id = ?').get(id)) throw new Fail('not_found', tr('Folder not found.', 'Pasta não encontrada.'))
      return id
    }
    const flag = (column: 'read' | 'favorite') => {
      if (typeof action.value !== 'boolean') throw bad(tr('Invalid action.', 'Ação inválida.'))
      const value = Number(action.value)
      const statement = db.prepare(`UPDATE articles SET ${column} = ?, updated_at = ? WHERE id = ?`)
      return (id: number) => statement.run(value, new Date().toISOString(), id)
    }
    const insert = (table: string, column: string, value: number) => {
      const statement = db.prepare(`INSERT OR IGNORE INTO ${table} (article_id, ${column}) VALUES (?, ?)`)
      return (id: number) => statement.run(id, value)
    }
    const remove = (table: string, column: string, value: number) => {
      const statement = db.prepare(`DELETE FROM ${table} WHERE article_id = ? AND ${column} = ?`)
      return (id: number) => statement.run(id, value)
    }

    const affected = transaction(db, () => {
      let apply: (id: number) => unknown
      switch (action.type) {
        case 'delete': {
          const statement = db.prepare('DELETE FROM articles WHERE id = ?')
          apply = (id) => statement.run(id)
          break
        }
        case 'read':
        case 'favorite':
          apply = flag(action.type)
          break
        case 'addFolder':
          apply = insert('article_folders', 'folder_id', folder(action.folderId))
          break
        case 'removeFolder':
          apply = remove('article_folders', 'folder_id', toId(action.folderId))
          break
        case 'moveFolder': {
          const out = remove('article_folders', 'folder_id', toId(action.from))
          const into = insert('article_folders', 'folder_id', folder(action.to))
          apply = (id) => (out(id), into(id))
          break
        }
        case 'addTag': {
          const tag = toId(action.tagId)
          if (!db.prepare('SELECT 1 FROM tags WHERE id = ?').get(tag)) throw new Fail('not_found', tr('Tag not found.', 'Etiqueta não encontrada.'))
          apply = insert('article_tags', 'tag_id', tag)
          break
        }
        case 'removeTag':
          apply = remove('article_tags', 'tag_id', toId(action.tagId))
          break
        default:
          throw bad(tr('Invalid action.', 'Ação inválida.'))
      }
      const exists = db.prepare('SELECT 1 FROM articles WHERE id = ?')
      const found = ids.filter((id) => exists.get(id))
      found.forEach(apply)
      return found.length
    })
    return c.json({ affected })
  })

  routes.get('/:id', (c) => c.json(getArticle(library.db(), toId(c.req.param('id')))))

  routes.patch('/:id', async (c) => {
    const id = toId(c.req.param('id'))
    const body = await jsonBody(c)
    for (const key of ['read', 'favorite', 'needsReview']) {
      if (body[key] !== undefined && typeof body[key] !== 'boolean') throw bad()
    }
    const db = library.db()
    updateArticle(db, id, articleFields(body), body)
    return c.json(getArticle(db, id))
  })

  routes.post('/:id/refresh', async (c) => {
    const id = toId(c.req.param('id'))
    const { doi } = getArticle(library.db(), id)
    if (!doi) throw bad(tr('This article has no DOI.', 'Este artigo não tem DOI.'))
    const found = await fetchByDoi(fetch, doi)
    const filled = Object.fromEntries(
      Object.entries(found).filter(([key, value]) => {
        if (key === 'type') return value !== 'other'
        return value !== null && value !== '' && !(Array.isArray(value) && !value.length)
      }),
    )
    const db = library.db()
    updateArticle(db, id, filled, found.title ? { needsReview: false } : {})
    return c.json(getArticle(db, id))
  })

  routes.get('/:id/pdf', (c) => {
    const { filename, data } = getPdf(library.db(), toId(c.req.param('id')))
    const headers: Record<string, string> = {
      'Content-Type': 'application/pdf',
      'Content-Disposition': `inline; filename*=UTF-8''${encodeURIComponent(safeName(filename))}`,
      'Accept-Ranges': 'bytes',
      'X-Content-Type-Options': 'nosniff',
    }
    const range = parseRange(c.req.header('range'), data.length)
    if (range === 'invalid') {
      return new Response(null, { status: 416, headers: { 'Content-Range': `bytes */${data.length}` } })
    }
    const [start, end] = range ?? [0, data.length - 1]
    const body = new Uint8Array(data.subarray(start, end + 1))
    headers['Content-Length'] = String(body.length)
    if (range) headers['Content-Range'] = `bytes ${start}-${end}/${data.length}`
    return new Response(body, { status: range ? 206 : 200, headers })
  })

  routes.put('/:id/pdf', async (c) => {
    const id = toId(c.req.param('id'))
    const { name, bytes } = await pdfFile((await formBody(c)).get('file'))
    const db = library.db()
    transaction(db, () => {
      updateArticle(db, id, {})
      setPdf(db, id, name, bytes)
    })
    return c.json(getArticle(db, id))
  })

  routes.delete('/:id/pdf', (c) => {
    const id = toId(c.req.param('id'))
    const db = library.db()
    transaction(db, () => {
      updateArticle(db, id, {})
      db.prepare('DELETE FROM pdfs WHERE article_id = ?').run(id)
    })
    return c.json(getArticle(db, id))
  })

  routes.post('/:id/open', async (c) => {
    const id = toId(c.req.param('id'))
    const { target } = await jsonBody(c)
    if (target !== 'viewer' && target !== 'directory') throw bad()
    const { filename, data } = getPdf(library.db(), id)
    // Named by content, so annotations saved in the copy survive the next opening.
    const directory = join(cacheDir, createHash('sha256').update(data).digest('hex').slice(0, 16))
    const file = join(directory, diskName(filename))
    mkdirSync(directory, { recursive: true, mode: 0o700 })
    if (!existsSync(file)) writeFileSync(file, data, { mode: 0o600 })
    const path = target === 'viewer' ? file : directory
    await opener(path).catch(() => {
      throw new Fail('internal', tr('Could not open the file in the system.', 'Não foi possível abrir o arquivo no sistema.'))
    })
    return c.json({ path })
  })

  return routes
}
