import { readFileSync } from 'node:fs'
import { getPlatformProxy } from 'wrangler'

export async function openDatabase() {
  const { env, dispose } = await getPlatformProxy<{ DB: D1Database }>({ persist: false })
  const sql = readFileSync(new URL('../migrations/0001_init.sql', import.meta.url), 'utf8')
  await env.DB.batch(sql.split(';').filter((s) => s.trim()).map((s) => env.DB.prepare(s)))
  return { db: env.DB, dispose }
}
