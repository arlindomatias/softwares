import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { DatabaseSync } from 'node:sqlite'
import { describe, expect, it } from 'vitest'
import { setup } from './helpers.ts'

describe('library', () => {
  it('creates the default on first use and moves, opens and creates safely', async () => {
    const { dir, send, add, options } = setup()
    const initial = join(dir, 'home/.local/share/paper-atlas/library.sqlite')
    expect((await send('GET', '/library')).json.path).toBe(initial)
    await add({ title: 'Kept' })

    const moved = join(dir, 'moved.sqlite')
    const taken = join(dir, 'taken.sqlite')
    writeFileSync(taken, 'precious')
    for (const mode of ['move', 'create']) {
      expect((await send('POST', '/library', { path: taken, mode })).status).toBe(409)
    }
    expect((await send('POST', '/library', { path: taken, mode: 'open' })).status).toBe(400)
    expect(readFileSync(taken, 'utf8')).toBe('precious')

    const foreign = join(dir, 'foreign.sqlite')
    const db = new DatabaseSync(foreign)
    db.exec('CREATE TABLE t (x)')
    db.close()
    expect((await send('POST', '/library', { path: foreign, mode: 'open' })).status).toBe(400)
    expect((await send('GET', '/library')).json.path).toBe(initial)

    expect((await send('POST', '/library', { path: moved, mode: 'move' })).json.path).toBe(moved)
    expect(existsSync(initial)).toBe(false)
    expect((await send('GET', '/counts')).json.all).toBe(1)
    expect(JSON.parse(readFileSync(join(options.configDir!, 'config.json'), 'utf8'))).toEqual({ library: moved })

    const fresh = join(dir, 'fresh.sqlite')
    await send('POST', '/library', { path: fresh, mode: 'create' })
    expect((await send('GET', '/counts')).json.all).toBe(0)
    await send('POST', '/library', { path: moved, mode: 'open' })
    expect((await send('GET', '/counts')).json.all).toBe(1)

    const restarted = setup({ configDir: options.configDir })
    expect((await restarted.send('GET', '/library')).json.path).toBe(moved)
  })

  it('does not create a missing configured library', async () => {
    const { dir, send } = setup()
    const path = join(dir, 'cloud/library.sqlite')
    const app = setup({ dbPath: path })
    const failed = await app.send('GET', '/articles')
    expect(failed.status).toBe(409)
    expect(failed.json.message).toContain(path)
    expect((await app.send('GET', '/library')).json).toEqual({ path, sizeBytes: 0 })
    expect((await app.send('GET', `/fs?dir=${encodeURIComponent(dir)}`)).status).toBe(200)
    expect(existsSync(path)).toBe(false)

    // The folder appears later, for example after mounting.
    mkdirSync(join(dir, 'cloud'))
    await send('POST', '/library', { path: join(dir, 'other.sqlite'), mode: 'create' })
    copyFileSync(join(dir, 'other.sqlite'), path)
    expect((await app.send('GET', '/counts')).status).toBe(200)
  })

  it('lists folders and libraries', async () => {
    const { dir, send } = setup()
    mkdirSync(join(dir, 'b'))
    mkdirSync(join(dir, '.hidden'))
    writeFileSync(join(dir, 'x.sqlite'), '')
    writeFileSync(join(dir, 'x.txt'), '')
    const listing = (await send('GET', `/fs?dir=${encodeURIComponent(dir)}`)).json
    expect(listing).toMatchObject({ dir, directories: ['b'], libraries: ['x.sqlite'] })
    expect((await send('GET', '/fs?dir=/')).json.parent).toBe(process.platform === 'win32' ? 'Unidades' : null)
    expect((await send('GET', '/fs?dir=relative')).status).toBe(400)
  })
})
