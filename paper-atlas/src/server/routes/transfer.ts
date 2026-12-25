import { Hono } from 'hono'
import { parseBibtex, writeBibtex } from '../../lib/bibtex.ts'
import { formatCitations } from '../../lib/citations.ts'
import { parseDoi } from '../../lib/doi.ts'
import { parseRis, writeRis } from '../../lib/ris.ts'
import type { CitationStyle, ImportSummary } from '../../lib/types.ts'
import type { Deps } from '../app.ts'
import { bad } from '../errors.ts'
import { formBody, jsonBody, toIds } from '../input.ts'
import { transaction } from '../library.ts'
import { findByDoi, getArticle, insertArticle, listArticles } from '../store.ts'
import { tr } from '../../lib/language.ts'

const STYLES: CitationStyle[] = ['abnt', 'apa', 'vancouver', 'bibtex']

const FORMATS = {
  bibtex: { write: writeBibtex, file: 'paper-atlas.bib', mime: 'application/x-bibtex' },
  ris: { write: writeRis, file: 'paper-atlas.ris', mime: 'application/x-research-info-systems' },
}

export function transferRoutes({ library }: Deps) {
  const routes = new Hono()

  routes.post('/citations', async (c) => {
    const body = await jsonBody(c)
    const style = body.style as CitationStyle
    if (!STYLES.includes(style)) throw bad(tr('Invalid citation style.', 'Estilo de citação inválido.'))
    const ids = toIds(body.ids)
    const db = library.db()
    return c.json({ text: formatCitations(ids.map((id) => getArticle(db, id)), style) })
  })

  routes.post('/import', async (c) => {
    const file = (await formBody(c)).get('file')
    if (!(file instanceof File)) throw bad(tr('Send a .bib or .ris file.', 'Envie um arquivo .bib ou .ris.'))
    const extension = /\.(bib|ris)$/i.exec(file.name)?.[1].toLowerCase()
    if (!extension) throw bad(tr('Send a .bib or .ris file.', 'Envie um arquivo .bib ou .ris.'))
    const parse = extension === 'bib' ? parseBibtex : parseRis
    const { articles, errors } = parse(await file.text())

    const db = library.db()
    const summary: ImportSummary = { added: 0, duplicates: [], errors: [...errors] }
    transaction(db, () => {
      for (const article of articles) {
        const doi = article.doi ? parseDoi(article.doi) : null
        if (doi && findByDoi(db, doi) !== undefined) {
          summary.duplicates.push({ title: article.title, doi })
        } else if (!article.title.trim()) {
          summary.errors.push(`${tr('Record without a title skipped', 'Registro sem título ignorado')}${doi ? ` (${doi})` : ''}.`)
        } else {
          insertArticle(db, { ...article, doi })
          summary.added++
        }
      }
    })
    return c.json(summary)
  })

  routes.post('/export', async (c) => {
    const body = await jsonBody(c)
    if (body.format !== 'bibtex' && body.format !== 'ris') throw bad(tr('Invalid format.', 'Formato inválido.'))
    const format = FORMATS[body.format]
    if (body.ids === undefined && typeof body.scope !== 'string') throw bad(tr('Choose the articles to export.', 'Informe os artigos a exportar.'))
    const ids = body.ids === undefined ? undefined : toIds(body.ids)
    const db = library.db()
    const selected = ids ?? listArticles(db, { scope: body.scope as string, sort: 'addedAt' }).map((a) => a.id)
    return new Response(format.write(selected.map((id) => getArticle(db, id))), {
      headers: {
        'Content-Type': `${format.mime}; charset=utf-8`,
        'Content-Disposition': `attachment; filename="${format.file}"`,
      },
    })
  })

  return routes
}
