import type { Usage } from '../shared/types.ts'
import { isoDay } from './collect.ts'

/** Wraps the database to add up the rows each query reports, which is what the daily quota counts. */
export function measure(db: D1Database) {
  let read = 0
  let written = 0
  const add = <T extends D1Result<any>>(result: T): T => {
    read += result.meta.rows_read
    written += result.meta.rows_written
    return result
  }
  const originals = new WeakMap<object, D1PreparedStatement>()
  const wrap = (statement: D1PreparedStatement): D1PreparedStatement => {
    const wrapped = {
      bind: (...values: unknown[]) => wrap(statement.bind(...values)),
      all: async () => add(await statement.all()),
      run: async () => add(await statement.run()),
      first: async (column?: string) => {
        const row: any = add(await statement.all()).results[0]
        return (column ? row?.[column] : row) ?? null
      },
    } as unknown as D1PreparedStatement
    originals.set(wrapped, statement)
    return wrapped
  }
  const measured = {
    prepare: (sql: string) => wrap(db.prepare(sql)),
    batch: async (statements: D1PreparedStatement[]) => (await db.batch(statements.map((s) => originals.get(s)!))).map(add),
  } as unknown as D1Database

  /** Saving costs one row read and one written, so they are included. */
  const save = async (now: number) => {
    if (!read && !written) return
    await db
      .prepare(
        `INSERT INTO usage (day, rows_read, rows_written) VALUES (?1, ?2, ?3)
         ON CONFLICT (day) DO UPDATE SET rows_read = rows_read + ?2, rows_written = rows_written + ?3`,
      )
      .bind(isoDay(now), read + 1, written + 1)
      .run()
      .catch((error) => console.error(error))
  }
  return { db: measured, save }
}

export async function getUsage(db: D1Database, now: number): Promise<Usage> {
  const row = await db.prepare('SELECT rows_read, rows_written FROM usage WHERE day = ?').bind(isoDay(now)).first<any>()
  return { read: row?.rows_read ?? 0, written: row?.rows_written ?? 0 }
}
