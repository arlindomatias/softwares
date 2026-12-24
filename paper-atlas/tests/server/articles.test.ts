import { describe, expect, it } from 'vitest'
import { setup } from './helpers.ts'

describe('articles', () => {
  it('creates, updates and rejects duplicate or invalid data', async () => {
    const { send, add } = setup()
    const first = await send('POST', '/articles', { title: 'One', doi: 'https://doi.org/10.1000/ABC' })
    expect(first.status).toBe(201)
    expect(first.json).toMatchObject({ doi: '10.1000/abc', hasPdf: false, folderIds: [], read: false })

    const again = await send('POST', '/articles', { title: 'Two', doi: '10.1000/abc' })
    expect(again.status).toBe(409)
    expect(again.json).toMatchObject({ error: 'duplicate', articleId: first.json.id })

    const other = await add({ title: 'Other' })
    expect((await send('PATCH', `/articles/${other.id}`, { doi: '10.1000/abc' })).status).toBe(409)
    expect((await send('PATCH', `/articles/${first.json.id}`, { doi: '10.1000/abc', read: true })).json.read).toBe(true)
    expect((await send('POST', '/articles', { title: ' ' })).status).toBe(400)
    expect((await send('PATCH', `/articles/${other.id}`, { year: 'x' })).status).toBe(400)
    expect((await send('GET', '/articles/999')).status).toBe(404)
    expect((await send('GET', '/nothing')).json.error).toBe('not_found')
  })

  it('searches without accents, treats wildcards literally and sorts empty values last', async () => {
    const { send, add } = setup()
    await add({ title: 'Revisão de 100% dos casos', authors: [{ first: 'João', last: 'Álvares' }], year: 2020 })
    await add({ title: 'Other_work', authors: [{ first: 'Bia', last: 'Zago' }], abstract: 'revisao' })
    await add({ title: 'No authors', year: 1999 })
    const titles = async (query: string) =>
      (await send('GET', `/articles?${query}`)).json.map((a: { title: string }) => a.title)

    expect(await titles('q=REVISAO&field=title')).toEqual(['Revisão de 100% dos casos'])
    expect(await titles('q=revisao')).toHaveLength(2)
    expect(await titles('q=revisao+alvares')).toHaveLength(1)
    expect(await titles('q=%25')).toEqual(['Revisão de 100% dos casos'])
    expect(await titles('q=_')).toEqual(['Other_work'])
    expect(await titles('q=%5C')).toEqual([])
    expect(await titles('q=2020&field=year')).toHaveLength(1)
    expect(await titles('sort=authors&dir=asc')).toEqual(['Revisão de 100% dos casos', 'Other_work', 'No authors'])
    expect(await titles('sort=authors&dir=desc')).toEqual(['Other_work', 'Revisão de 100% dos casos', 'No authors'])
    expect((await titles('sort=year&dir=asc'))[2]).toBe('Other_work')
    expect((await titles(''))[0]).toBe('No authors')
    expect((await send('GET', '/articles?scope=nope')).status).toBe(400)
    expect((await send('GET', '/articles')).json[0]).not.toHaveProperty('abstract')
  })

  it('handles folders, tags, scopes, counts and bulk actions', async () => {
    const { send, add } = setup()
    const a = await add({ title: 'A' })
    const b = await add({ title: 'B' })
    const parent = (await send('POST', '/folders', { name: 'Doutorado', parentId: null })).json
    const child = (await send('POST', '/folders', { name: 'Cap. 2', parentId: parent.id })).json
    const tag = (await send('POST', '/tags', { name: 'Método' })).json
    expect((await send('POST', '/tags', { name: 'metodo' })).json.id).toBe(tag.id)

    const bulk = async (ids: number[], action: object) => (await send('POST', '/articles/bulk', { ids, action })).json
    expect(await bulk([a.id, 999], { type: 'addFolder', folderId: child.id })).toEqual({ affected: 1 })
    await bulk([a.id], { type: 'addFolder', folderId: parent.id })
    await bulk([b.id], { type: 'addTag', tagId: tag.id })
    await bulk([b.id], { type: 'favorite', value: true })

    expect((await send('GET', '/folders')).json).toMatchObject([{ count: 1 }, { count: 1 }])
    expect((await send('GET', `/articles?scope=folder:${parent.id}`)).json).toHaveLength(1)
    expect((await send('GET', `/articles?scope=tag:${tag.id}&q=metodo&field=tags`)).json[0].id).toBe(b.id)
    expect((await send('GET', '/counts')).json).toEqual({
      all: 2, recent: 2, favorites: 1, unread: 2, unfiled: 1, review: 0,
    })

    const cycle = await send('PATCH', `/folders/${parent.id}`, { parentId: child.id })
    expect(cycle.status).toBe(409)
    expect((await send('PATCH', `/folders/${parent.id}`, { parentId: parent.id })).status).toBe(409)

    await bulk([a.id], { type: 'moveFolder', from: child.id, to: parent.id })
    expect((await send('GET', `/articles/${a.id}`)).json.folderIds).toEqual([parent.id])
    expect((await send('POST', '/articles/bulk', { ids: [a.id], action: { type: 'addTag', tagId: 99 } })).status).toBe(404)

    expect((await send('DELETE', `/folders/${parent.id}`)).status).toBe(204)
    expect((await send('GET', '/folders')).json).toEqual([])
    expect((await send('DELETE', `/tags/${tag.id}`)).status).toBe(204)
    expect(await bulk([a.id, b.id], { type: 'delete' })).toEqual({ affected: 2 })
  })

  it('adds and refreshes by DOI', async () => {
    const { send, fetch } = setup()
    const added = await send('POST', '/articles/doi', { doi: '10.1000/A(1)' })
    expect(added.status).toBe(201)
    expect(added.json).toMatchObject({ title: 'Fetched title', doi: '10.1000/a(1)' })
    expect(fetch.mock.calls[0][0]).toBe('https://api.crossref.org/works/10.1000%2Fa(1)')
    expect((await send('POST', '/articles/doi', { doi: '10.1000/a(1)' })).status).toBe(409)

    await send('PATCH', `/articles/${added.json.id}`, { title: 'Mine', volume: '7', needsReview: true })
    const refreshed = (await send('POST', `/articles/${added.json.id}/refresh`)).json
    expect(refreshed).toMatchObject({ title: 'Fetched title', volume: '7', needsReview: false })

    fetch.mockResolvedValueOnce(new Response('', { status: 404 }))
    expect((await send('POST', '/articles/doi', { doi: '10.1000/none' })).json.error).toBe('doi_not_found')
    fetch.mockRejectedValueOnce(new Error('offline'))
    expect((await send('POST', '/articles/doi', { doi: '10.1000/off' })).status).toBe(502)
  })

  it('rejects foreign hosts and origins', async () => {
    const { app } = setup()
    const status = async (headers: Record<string, string>) =>
      (await app.request('/api/counts', { headers })).status
    expect(await status({ host: 'evil.example' })).toBe(400)
    expect(await status({ host: 'localhost.evil.example:4317' })).toBe(400)
    expect(await status({ origin: 'https://evil.example' })).toBe(400)
    expect(await status({ origin: 'null' })).toBe(400)
    expect(await status({ host: '127.0.0.1:4317', origin: 'http://localhost:5173' })).toBe(200)
  })
})
