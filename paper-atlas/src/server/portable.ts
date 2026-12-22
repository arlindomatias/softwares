import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import type { AddressInfo } from 'node:net'
import { dirname, join } from 'node:path'
import { getAsset, getAssetKeys } from 'node:sea'
import { serve } from '@hono/node-server'
// Registers the PDF worker on globalThis: an executable cannot load it from a file.
import 'pdfjs-dist/legacy/build/pdf.worker.mjs'
import { createApp } from './app.ts'

const PORT = 4317
const TYPES: Record<string, string> = { html: 'text/html; charset=utf-8', js: 'text/javascript', css: 'text/css' }

function openBrowser(port: number) {
  const url = `http://127.0.0.1:${port}`
  console.log(`Paper Atlas: ${url}`)
  spawn('xdg-open', [url], { detached: true, stdio: 'ignore' }).on('error', () => {}).unref()
}

async function alreadyRunning(): Promise<boolean> {
  try {
    const response = await fetch(`http://127.0.0.1:${PORT}/api/app`, { signal: AbortSignal.timeout(2000) })
    return ((await response.json()) as { name?: string }).name === 'paper-atlas'
  } catch {
    return false
  }
}

function start(port: number) {
  const beside = join(dirname(process.execPath), 'library.sqlite')
  const app = createApp({
    dbPath: process.env.PAPER_ATLAS_DB ?? (existsSync(beside) ? beside : undefined),
    configDir: process.env.PAPER_ATLAS_CONFIG_DIR,
    cacheDir: process.env.PAPER_ATLAS_CACHE_DIR,
    // close() waits for requests in progress, such as a PDF upload.
    quit: () => server.close(() => process.exit(0)),
  })
  const assets = new Set(getAssetKeys())
  app.get('*', (c) => {
    const key = c.req.path === '/' ? 'index.html' : c.req.path.slice(1)
    if (!assets.has(key)) return c.notFound()
    return c.body(getAsset(key) as ArrayBuffer, 200, { 'Content-Type': TYPES[key.split('.').pop()!] ?? 'application/octet-stream' })
  })
  const server = serve({ fetch: app.fetch, hostname: '127.0.0.1', port }, (info: AddressInfo) => openBrowser(info.port))
  server.on('error', async (error: NodeJS.ErrnoException) => {
    if (error.code !== 'EADDRINUSE' || port === 0) throw error
    if (await alreadyRunning()) openBrowser(PORT)
    // Another program has the port: take any free one.
    else start(0)
  })
}

start(PORT)
