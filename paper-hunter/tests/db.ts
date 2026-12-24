import { readdirSync, readFileSync } from 'node:fs'
import { getPlatformProxy } from 'wrangler'

export async function openDatabase() {
  const { env, dispose } = await getPlatformProxy<{ DB: D1Database }>({ persist: false })
  const folder = new URL('../migrations/', import.meta.url)
  const sql = readdirSync(folder).sort().map((file) => readFileSync(new URL(file, folder), 'utf8')).join('\n')
  await env.DB.batch(sql.split(';').filter((s) => s.trim()).map((s) => env.DB.prepare(s)))
  return { db: env.DB, dispose }
}
