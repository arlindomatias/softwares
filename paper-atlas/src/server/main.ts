import { existsSync } from 'node:fs'
import { join } from 'node:path'
import { serve } from '@hono/node-server'
import { serveStatic } from '@hono/node-server/serve-static'
import { createApp } from './app.ts'

const app = createApp({
  dbPath: process.env.PAPER_ATLAS_DB,
  configDir: process.env.PAPER_ATLAS_CONFIG_DIR,
  cacheDir: process.env.PAPER_ATLAS_CACHE_DIR,
})

const dist = join(import.meta.dirname, '../../dist')
if (existsSync(dist)) app.use('*', serveStatic({ root: dist }))

serve({ fetch: app.fetch, hostname: '127.0.0.1', port: 4317 }, () => {
  console.log('Paper Atlas: http://127.0.0.1:4317')
})
