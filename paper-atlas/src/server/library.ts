import { existsSync, lstatSync, mkdirSync, readFileSync, renameSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { dirname, isAbsolute, join, resolve } from 'node:path'
import { DatabaseSync } from 'node:sqlite'
import { normalize } from '../lib/normalize.ts'
import type { LibraryInfo } from '../lib/types.ts'
import { bad, Fail } from './errors.ts'
import { tr } from '../lib/language.ts'

const SCHEMA = readFileSync(new URL('schema.sql', import.meta.url), 'utf8')
const TABLES = ['articles', 'pdfs', 'folders', 'article_folders', 'tags', 'article_tags']

export function transaction<T>(db: DatabaseSync, work: () => T): T {
  db.exec('BEGIN IMMEDIATE')
  try {
    const result = work()
    db.exec('COMMIT')
    return result
  } catch (error) {
    if (db.isTransaction) db.exec('ROLLBACK')
    throw error
  }
}

function configure(db: DatabaseSync) {
  db.exec('PRAGMA foreign_keys=ON; PRAGMA journal_mode=DELETE')
  db.function('normalize', { deterministic: true }, (text) => normalize(String(text ?? '')))
}

/** Throws unless the file is a Paper Atlas database. */
function check(path: string, deep: boolean) {
  let db: DatabaseSync | undefined
  try {
    // Not read only: SQLite may have to roll back a journal left by a crash.
    db = new DatabaseSync(path)
    const version = db.prepare('PRAGMA user_version').get()?.user_version
    const names = db.prepare("SELECT name FROM sqlite_master WHERE type = 'table'").all().map((r) => r.name)
    if (version !== 1 || !TABLES.every((t) => names.includes(t))) throw new Error('not a library')
    if (deep && db.prepare('PRAGMA quick_check').get()?.quick_check !== 'ok') throw new Error('corrupt')
  } catch {
    throw bad(tr('The file is not a Paper Atlas library or is damaged.', 'O arquivo não é uma biblioteca do Paper Atlas ou está danificado.'))
  } finally {
    db?.close()
  }
}

function openExisting(path: string, deep = false): DatabaseSync {
  check(path, deep)
  const db = new DatabaseSync(path)
  configure(db)
  return db
}

function createNew(path: string): DatabaseSync {
  writeFileSync(path, '', { flag: 'wx' })
  try {
    const db = new DatabaseSync(path)
    configure(db)
    transaction(db, () => db.exec(`${SCHEMA}; PRAGMA user_version=1`))
    return db
  } catch (error) {
    rmSync(path, { force: true })
    throw error
  }
}

function newTarget(path: string) {
  if (lstatSync(path, { throwIfNoEntry: false })) throw new Fail('conflict', tr('A file already exists at this path.', 'Já existe um arquivo nesse caminho.'))
  if (!statSync(dirname(path), { throwIfNoEntry: false })?.isDirectory()) {
    throw new Fail('not_found', tr('The destination folder does not exist.', 'A pasta de destino não existe.'))
  }
}

export interface LibraryOptions {
  dbPath?: string
  configDir: string
  homeDir: string
}

export function createLibrary({ dbPath, configDir, homeDir }: LibraryOptions) {
  const configFile = join(configDir, 'config.json')
  const defaultPath = join(homeDir, '.local/share/paper-atlas/library.sqlite')
  let handle: { db: DatabaseSync; file: string } | undefined
  let path = defaultPath
  // Only the untouched default location may be created on first use.
  let mayCreate = false
  let configError = false

  if (dbPath) {
    path = resolve(dbPath)
  } else if (existsSync(configFile)) {
    try {
      const saved: unknown = JSON.parse(readFileSync(configFile, 'utf8')).library
      if (typeof saved !== 'string' || !isAbsolute(saved)) throw new Error()
      path = saved
    } catch {
      configError = true
    }
  } else {
    mayCreate = true
  }

  // Inode and device: a sync client may replace the file while it is open.
  const identity = (file: string) => {
    const stat = statSync(file, { throwIfNoEntry: false })
    return stat && `${stat.dev}:${stat.ino}`
  }

  function use(db: DatabaseSync, next: string) {
    handle?.db.close()
    handle = { db, file: identity(next)! }
    path = next
    mayCreate = false
    configError = false
  }

  function save(library: string) {
    mkdirSync(configDir, { recursive: true })
    writeFileSync(`${configFile}.tmp`, JSON.stringify({ library }, null, 2))
    renameSync(`${configFile}.tmp`, configFile)
  }

  function db(): DatabaseSync {
    if (configError) throw new Fail('conflict', tr(`The configuration file is invalid: ${configFile}`, `O arquivo de configuração é inválido: ${configFile}`))
    const file = identity(path)
    if (handle && handle.file === file) return handle.db
    handle?.db.close()
    handle = undefined
    if (file) {
      use(openExisting(path), path)
    } else if (mayCreate) {
      mkdirSync(dirname(path), { recursive: true })
      use(createNew(path), path)
    } else {
      throw new Fail('conflict', tr(`The library was not found: ${path}`, `A biblioteca não foi encontrada: ${path}`))
    }
    return handle!.db
  }

  function info(): LibraryInfo {
    if (mayCreate) db()
    return { path, sizeBytes: statSync(path, { throwIfNoEntry: false })?.size ?? 0 }
  }

  /** On any failure the current library stays open and configured. */
  function change(target: string, mode: 'open' | 'create' | 'move'): LibraryInfo {
    if (!isAbsolute(target)) throw bad(tr('Enter the full path of the file.', 'Informe o caminho completo do arquivo.'))
    const next = resolve(target)
    if (mode === 'open') {
      if (!statSync(next, { throwIfNoEntry: false })?.isFile()) throw new Fail('not_found', tr('File not found.', 'Arquivo não encontrado.'))
      const opened = openExisting(next)
      try {
        save(next)
      } catch (error) {
        opened.close()
        throw error
      }
      use(opened, next)
      return info()
    }

    const current = mode === 'move' ? db() : undefined
    const old = path
    newTarget(next)
    let created: DatabaseSync | undefined
    try {
      if (current) {
        current.prepare('VACUUM INTO ?').run(next)
        created = openExisting(next, true)
      } else {
        created = createNew(next)
      }
      save(next)
    } catch (error) {
      created?.close()
      rmSync(next, { force: true })
      throw error
    }
    use(created, next)
    if (mode === 'move') rmSync(old, { force: true })
    return info()
  }

  return { db, info, change }
}

export type Library = ReturnType<typeof createLibrary>
