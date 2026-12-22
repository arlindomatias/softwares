// Builds release/paper-atlas (.exe on Windows), one executable with Node, the server and the interface.
import { execFileSync } from 'node:child_process'
import { chmodSync, copyFileSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { inject } from 'postject'
import { rolldown } from 'rolldown'

/** Drops the Node signature, which the injection breaks, and the console window. */
function patchExe() {
  const exe = readFileSync(target)
  const header = exe.readUInt32LE(0x3c) + 24
  if (exe.toString('latin1', header - 24, header - 20) !== 'PE\0\0' || exe.readUInt16LE(header) !== 0x20b) {
    throw new Error('node.exe is not a 64-bit PE file')
  }
  exe.writeUInt16LE(2, header + 68) // subsystem: 2 is GUI
  exe.fill(0, header + 144, header + 152) // certificate table
  writeFileSync(target, exe)
}

const root = join(import.meta.dirname, '..')
const windows = process.platform === 'win32'
const work = join(root, 'release/build')
const target = join(root, 'release', windows ? 'paper-atlas.exe' : 'paper-atlas')
mkdirSync(work, { recursive: true })

const SCHEMA_READ = "readFileSync(new URL('schema.sql', import.meta.url), 'utf8')"
const bundle = await rolldown({
  input: join(root, 'src/server/portable.ts'),
  platform: 'node',
  plugins: [{
    name: 'embed-schema',
    transform(code, id) {
      if (!id.replaceAll('\\', '/').endsWith('src/server/library.ts')) return
      if (!code.includes(SCHEMA_READ)) throw new Error('library.ts no longer reads schema.sql as expected')
      return code.replace(SCHEMA_READ, () => JSON.stringify(readFileSync(join(root, 'src/server/schema.sql'), 'utf8')))
    },
  }],
})
await bundle.write({ file: join(work, 'main.cjs'), format: 'cjs', codeSplitting: false })

const dist = join(root, 'dist')
const files = readdirSync(dist, { recursive: true, withFileTypes: true }).filter((f) => f.isFile())
const assets = Object.fromEntries(files.map((f) => join(f.parentPath, f.name)).map((p) => [p.slice(dist.length + 1).replaceAll('\\', '/'), p]))
const config = { main: join(work, 'main.cjs'), output: join(work, 'app.blob'), disableExperimentalSEAWarning: true, assets }
writeFileSync(join(work, 'sea.json'), JSON.stringify(config))
execFileSync(process.execPath, ['--experimental-sea-config', join(work, 'sea.json')], { stdio: 'inherit' })

rmSync(target, { force: true })
copyFileSync(process.execPath, target)
if (windows) patchExe()
chmodSync(target, 0o755)
await inject(target, 'NODE_SEA_BLOB', readFileSync(join(work, 'app.blob')), {
  sentinelFuse: 'NODE_SEA_FUSE_fce680ab2cc467b6e072b8b5df1996b2',
})
rmSync(work, { recursive: true })
console.log(target)
