import { Hono } from 'hono'
import { normalize } from '../../lib/normalize.ts'
import type { Counts, Folder, Tag } from '../../lib/types.ts'
import type { DatabaseSync } from 'node:sqlite'
import type { Deps } from '../app.ts'
import { Fail } from '../errors.ts'
import { jsonBody, toId, toName } from '../input.ts'
import { RECENT_MS, SUBTREE } from '../store.ts'
import { tr } from '../../lib/language.ts'

function counts(db: DatabaseSync): Counts {
  const since = new Date(Date.now() - RECENT_MS).toISOString()
  const row = db.prepare(`SELECT COUNT(*) AS "all",
      COUNT(*) FILTER (WHERE added_at >= ?) AS recent,
      COUNT(*) FILTER (WHERE favorite = 1) AS favorites,
      COUNT(*) FILTER (WHERE read = 0) AS unread,
      COUNT(*) FILTER (WHERE id NOT IN (SELECT article_id FROM article_folders)) AS unfiled,
      COUNT(*) FILTER (WHERE needs_review = 1) AS review
    FROM articles`).get(since)
  return { ...row } as unknown as Counts
}

function folder(db: DatabaseSync, id: number): Folder {
  const row = db.prepare('SELECT id, name, parent_id FROM folders WHERE id = ?').get(id)
  if (!row) throw new Fail('not_found', tr('Folder not found.', 'Pasta não encontrada.'))
  const count = db.prepare(`${SUBTREE} SELECT COUNT(DISTINCT article_id) AS n FROM article_folders
    WHERE folder_id IN (SELECT id FROM sub)`).get(id)!.n as number
  return { id, name: row.name as string, parentId: row.parent_id as number | null, count }
}

const TAGS = `SELECT t.id, t.name, COUNT(a.article_id) AS count
  FROM tags t LEFT JOIN article_tags a ON a.tag_id = t.id`

function tag(db: DatabaseSync, id: number): Tag {
  const row = db.prepare(`${TAGS} WHERE t.id = ? GROUP BY t.id`).get(id)
  if (!row) throw new Fail('not_found', tr('Tag not found.', 'Etiqueta não encontrada.'))
  return { ...row } as unknown as Tag
}

export function organizeRoutes({ library }: Deps) {
  const routes = new Hono()

  routes.get('/counts', (c) => c.json(counts(library.db())))

  routes.get('/folders', (c) => {
    const db = library.db()
    const ids = db.prepare('SELECT id FROM folders ORDER BY normalize(name), id').all()
    return c.json(ids.map((row) => folder(db, row.id as number)))
  })

  routes.post('/folders', async (c) => {
    const body = await jsonBody(c)
    const name = toName(body.name)
    const db = library.db()
    const parentId = body.parentId == null ? null : folder(db, toId(body.parentId)).id
    const result = db.prepare('INSERT INTO folders (name, parent_id) VALUES (?, ?)').run(name, parentId)
    return c.json(folder(db, Number(result.lastInsertRowid)))
  })

  routes.patch('/folders/:id', async (c) => {
    const id = toId(c.req.param('id'))
    const body = await jsonBody(c)
    const db = library.db()
    const current = folder(db, id)
    const name = body.name === undefined ? current.name : toName(body.name)
    let parentId = current.parentId
    if (body.parentId !== undefined) {
      parentId = body.parentId === null ? null : folder(db, toId(body.parentId)).id
      if (parentId !== null && db.prepare(`${SUBTREE} SELECT 1 FROM sub WHERE id = ?`).get(id, parentId)) {
        throw new Fail('conflict', tr('A folder cannot be inside itself.', 'Uma pasta não pode ficar dentro dela mesma.'))
      }
    }
    db.prepare('UPDATE folders SET name = ?, parent_id = ? WHERE id = ?').run(name, parentId, id)
    return c.json(folder(db, id))
  })

  routes.delete('/folders/:id', (c) => {
    const db = library.db()
    const { id } = folder(db, toId(c.req.param('id')))
    db.prepare('DELETE FROM folders WHERE id = ?').run(id)
    return c.body(null, 204)
  })

  routes.get('/tags', (c) => {
    const rows = library.db().prepare(`${TAGS} GROUP BY t.id ORDER BY t.name_norm`).all()
    return c.json(rows.map((row) => ({ ...row }) as unknown as Tag))
  })

  routes.post('/tags', async (c) => {
    const name = toName((await jsonBody(c)).name)
    const db = library.db()
    db.prepare('INSERT INTO tags (name, name_norm) VALUES (?, ?) ON CONFLICT (name_norm) DO NOTHING')
      .run(name, normalize(name))
    const id = db.prepare('SELECT id FROM tags WHERE name_norm = ?').get(normalize(name))!.id as number
    return c.json(tag(db, id))
  })

  routes.patch('/tags/:id', async (c) => {
    const id = toId(c.req.param('id'))
    const name = toName((await jsonBody(c)).name)
    const db = library.db()
    tag(db, id)
    if (db.prepare('SELECT 1 FROM tags WHERE name_norm = ? AND id <> ?').get(normalize(name), id)) {
      throw new Fail('conflict', tr('A tag with this name already exists.', 'Já existe uma etiqueta com este nome.'))
    }
    db.prepare('UPDATE tags SET name = ?, name_norm = ? WHERE id = ?').run(name, normalize(name), id)
    return c.json(tag(db, id))
  })

  routes.delete('/tags/:id', (c) => {
    const db = library.db()
    const { id } = tag(db, toId(c.req.param('id')))
    db.prepare('DELETE FROM tags WHERE id = ?').run(id)
    return c.body(null, 204)
  })

  return routes
}
