import { AsyncLocalStorage } from 'node:async_hooks'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { Hono } from 'hono'
import { bad, Fail } from './errors.ts'
import { createLibrary } from './library.ts'
import type { Library } from './library.ts'
import { systemOpen } from './opener.ts'
import { articleRoutes } from './routes/articles.ts'
import { libraryRoutes } from './routes/library.ts'
import { organizeRoutes } from './routes/organize.ts'
import { transferRoutes } from './routes/transfer.ts'
import { setLanguageReader, tr, type Language } from '../lib/language.ts'

export interface AppOptions {
  /** Overrides the library saved in the config. Never created if missing. */
  dbPath?: string
  fetch?: typeof fetch
  configDir?: string
  cacheDir?: string
  /** Root of the default library and start folder of /fs. */
  homeDir?: string
  opener?: (path: string) => Promise<void>
  /** Set only when the interface may stop the program. */
  quit?: () => void
}

export interface Deps {
  library: Library
  fetch: typeof fetch
  cacheDir: string
  homeDir: string
  opener: (path: string) => Promise<void>
}

const requestLanguage = new AsyncLocalStorage<Language>()
setLanguageReader(() => requestLanguage.getStore() ?? 'en')

const LOCAL_HOST = /^(localhost|127\.0\.0\.1)(:\d+)?$/i
const LOCAL_ORIGIN = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i

export function createApp(options: AppOptions = {}) {
  const homeDir = options.homeDir ?? homedir()
  const configDir = options.configDir ?? join(homeDir, '.config/paper-atlas')
  const deps: Deps = {
    library: createLibrary({ dbPath: options.dbPath, configDir, homeDir }),
    fetch: options.fetch ?? fetch,
    cacheDir: options.cacheDir ?? join(homeDir, '.cache/paper-atlas'),
    homeDir,
    opener: options.opener ?? systemOpen,
  }
  const app = new Hono()

  app.use((c, next) => requestLanguage.run(c.req.header('accept-language') === 'pt' ? 'pt' : 'en', next))

  app.use(async (c, next) => {
    const host = c.req.header('host') ?? new URL(c.req.url).host
    const origin = c.req.header('origin')
    if (!LOCAL_HOST.test(host) || (origin !== undefined && !LOCAL_ORIGIN.test(origin))) {
      throw bad(tr('Origin not allowed.', 'Origem não permitida.'))
    }
    await next()
  })

  app.route('/api/articles', articleRoutes(deps))
  app.route('/api', organizeRoutes(deps))
  app.route('/api', transferRoutes(deps))
  app.route('/api', libraryRoutes(deps))
  app.get('/api/app', (c) => c.json({ name: 'paper-atlas', canQuit: !!options.quit }))
  app.post('/api/quit', (c) => {
    if (!options.quit) throw new Fail('not_found', tr('Resource not found.', 'Recurso não encontrado.'))
    // Lets the response leave first.
    setTimeout(options.quit, 50)
    return c.body(null, 204)
  })
  app.all('/api/*', () => {
    throw new Fail('not_found', tr('Resource not found.', 'Recurso não encontrado.'))
  })

  app.onError((error, c) => {
    if (error instanceof Fail) return c.json(error.body, error.status)
    console.error(error)
    return c.json(new Fail('internal', tr('Internal server error.', 'Erro interno no servidor.')).body, 500)
  })

  return app
}
