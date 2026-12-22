// Builds release/paper-atlas, one executable with Node, the server and the interface.
import { execFileSync } from 'node:child_process'
import { chmodSync, copyFileSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { inject } from 'postject'
import { rolldown } from 'rolldown'

const root = join(import.meta.dirname, '..')
const work = join(root, 'release/build')
const target = join(root, 'release/paper-atlas')
mkdirSync(work, { recursive: true })

const SCHEMA_READ = "readFileSync(new URL('schema.sql', import.meta.url), 'utf8')"
const bundle = await rolldown({
  input: join(root, 'src/server/portable.ts'),
  platform: 'node',
  plugins: [{
    name: 'embed-schema',
    transform(code, id) {
      if (!id.endsWith('src/server/library.ts')) return
      if (!code.includes(SCHEMA_READ)) throw new Error('library.ts no longer reads schema.sql as expected')
      return code.replace(SCHEMA_READ, () => JSON.stringify(readFileSync(join(root, 'src/server/schema.sql'), 'utf8')))
    },
  }],
})
await bundle.write({ file: join(work, 'main.cjs'), format: 'cjs', codeSplitting: false })

const dist = join(root, 'dist')
const files = readdirSync(dist, { recursive: true, withFileTypes: true }).filter((f) => f.isFile())
const assets = Object.fromEntries(files.map((f) => join(f.parentPath, f.name)).map((p) => [p.slice(dist.length + 1), p]))
const config = { main: join(work, 'main.cjs'), output: join(work, 'app.blob'), disableExperimentalSEAWarning: true, assets }
writeFileSync(join(work, 'sea.json'), JSON.stringify(config))
execFileSync(process.execPath, ['--experimental-sea-config', join(work, 'sea.json')], { stdio: 'inherit' })

rmSync(target, { force: true })
copyFileSync(process.execPath, target)
chmodSync(target, 0o755)
await inject(target, 'NODE_SEA_BLOB', readFileSync(join(work, 'app.blob')), {
  sentinelFuse: 'NODE_SEA_FUSE_fce680ab2cc467b6e072b8b5df1996b2',
})
rmSync(work, { recursive: true })
console.log(target)
