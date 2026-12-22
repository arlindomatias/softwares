// Runs the packaged executable alone in a temporary folder, beside a copy of the example library.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { copyFileSync, mkdirSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const root = join(import.meta.dirname, '..')
const name = process.platform === 'win32' ? 'paper-atlas.exe' : 'paper-atlas'
const dir = mkdtempSync(join(tmpdir(), 'atlas smoke é '))
const home = join(dir, 'home')
mkdirSync(home)
copyFileSync(join(root, 'release', name), join(dir, name))
copyFileSync(join(root, 'data/example.sqlite'), join(dir, 'library.sqlite'))

const base = 'http://127.0.0.1:4317'
const json = async (path, init) => (await fetch(base + path, init)).json()
await assert.rejects(fetch(base), 'port 4317 is already in use')

const child = spawn(join(dir, name), { env: { ...process.env, HOME: home, USERPROFILE: home }, stdio: 'inherit' })
const exited = once(child, 'exit')
try {
  for (let i = 0; ; i++) {
    try {
      assert.equal((await json('/api/app')).canQuit, true)
      break
    } catch (error) {
      if (i > 100 || child.exitCode !== null) throw error
      await new Promise((r) => setTimeout(r, 200))
    }
  }
  assert.equal((await json('/api/library')).path, join(dir, 'library.sqlite'))
  const page = await (await fetch(base)).text()
  for (const [asset] of page.matchAll(/\/assets\/[^"]+/g)) assert.equal((await fetch(base + asset)).status, 200, asset)
  // The same PDF again: only its extracted text can tell that it is a duplicate.
  const pdf = await (await fetch(`${base}/api/articles/1/pdf`)).blob()
  const form = new FormData()
  form.append('files', pdf, 'copy.pdf')
  assert.equal((await json('/api/articles/pdf', { method: 'POST', body: form }))[0].status, 'duplicate')
  assert.equal((await fetch(`${base}/api/quit`, { method: 'POST' })).status, 204)
  assert.deepEqual(await exited, [0, null])
  console.log('smoke test passed')
} finally {
  if (child.exitCode === null) child.kill()
  await exited
  rmSync(dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 })
}
