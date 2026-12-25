import { existsSync, readdirSync, statSync } from 'node:fs'
import { dirname, isAbsolute, join, resolve } from 'node:path'
import { Hono } from 'hono'
import type { Deps } from '../app.ts'
import { bad, Fail } from '../errors.ts'
import { jsonBody } from '../input.ts'
import { tr } from '../../lib/language.ts'

/** Windows only: stands for the list of drives, above C:\ and the others. */
const drivesName = () => tr('Drives', 'Unidades')

function drives() {
  const directories = [...'ABCDEFGHIJKLMNOPQRSTUVWXYZ'].map((letter) => `${letter}:\\`).filter((drive) => existsSync(drive))
  return { dir: drivesName(), parent: null, directories, libraries: [] }
}

function browse(dir: string) {
  let entries
  try {
    entries = readdirSync(dir, { withFileTypes: true })
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') throw new Fail('not_found', tr('Folder not found.', 'Pasta não encontrada.'))
    throw bad(tr('Could not read this folder.', 'Não foi possível ler esta pasta.'))
  }
  const directories: string[] = []
  const libraries: string[] = []
  for (const entry of entries) {
    if (entry.name.startsWith('.')) continue
    let target: { isDirectory(): boolean; isFile(): boolean } | undefined = entry
    if (entry.isSymbolicLink()) {
      try {
        target = statSync(join(dir, entry.name))
      } catch {
        continue
      }
    }
    if (target.isDirectory()) directories.push(entry.name)
    else if (target.isFile() && /\.sqlite$/i.test(entry.name)) libraries.push(entry.name)
  }
  const byName = (a: string, b: string) => a.localeCompare(b, 'pt-BR')
  const parent = dirname(dir)
  const top = process.platform === 'win32' ? drivesName() : null
  return { dir, parent: parent === dir ? top : parent, directories: directories.sort(byName), libraries: libraries.sort(byName) }
}

export function libraryRoutes({ library, homeDir }: Deps) {
  const routes = new Hono()

  routes.get('/library', (c) => c.json(library.info()))

  routes.post('/library', async (c) => {
    const { path, mode } = await jsonBody(c)
    if (typeof path !== 'string' || !path) throw bad(tr('Enter the path of the file.', 'Informe o caminho do arquivo.'))
    if (mode !== 'open' && mode !== 'create' && mode !== 'move') throw bad()
    return c.json(library.change(path, mode))
  })

  routes.get('/fs', (c) => {
    const dir = c.req.query('dir') || homeDir
    if (process.platform === 'win32' && dir === drivesName()) return c.json(drives())
    if (!isAbsolute(dir)) throw bad(tr('Enter the full path of the folder.', 'Informe o caminho completo da pasta.'))
    return c.json(browse(resolve(dir)))
  })

  return routes
}
