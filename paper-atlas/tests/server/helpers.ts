import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, vi } from 'vitest'
import { createApp } from '../../src/server/app.ts'
import type { AppOptions } from '../../src/server/app.ts'

const temporary: string[] = []
afterEach(() => {
  for (const dir of temporary.splice(0)) {
    try {
      rmSync(dir, { recursive: true, force: true })
    } catch (error) {
      // Windows cannot remove a database that the app still has open.
      if (process.platform !== 'win32') throw error
    }
  }
})


export function setup(options: AppOptions = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'paper-atlas-'))
  temporary.push(dir)
  const fetch = vi.fn<typeof globalThis.fetch>(async () =>
    Response.json({
      message: {
        type: 'journal-article',
        title: ['Fetched title'],
        author: [{ given: 'Ana', family: 'Souza' }],
        'container-title': ['Journal of Tests'],
        issued: { 'date-parts': [[2021]] },
      },
    }),
  )
  const opener = vi.fn(async (_path: string) => {})
  const all: AppOptions = {
    homeDir: join(dir, 'home'),
    configDir: join(dir, 'config'),
    cacheDir: join(dir, 'cache'),
    fetch,
    opener,
    ...options,
  }
  const app = createApp(all)

  const send = async (method: string, path: string, body?: unknown) => {
    const form = body instanceof FormData
    const response = await app.request(`/api${path}`, {
      method,
      body: body === undefined ? undefined : form ? body : JSON.stringify(body),
      headers: body === undefined || form ? {} : { 'Content-Type': 'application/json' },
    })
    const type = response.headers.get('content-type') ?? ''
    const json: any = type.includes('json') ? await response.json() : null
    return { status: response.status, json, response }
  }

  const add = async (data: object) => (await send('POST', '/articles', data)).json

  return { dir, app, send, add, fetch, opener, options: all }
}

export function makePdf(text: string): Uint8Array<ArrayBuffer> {
  const stream = `BT /F1 12 Tf 20 700 Td (${text.replace(/[\\()]/g, '\\$&')}) Tj ET`
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  ]
  let pdf = '%PDF-1.4\n'
  const offsets = objects.map((object, i) => {
    const offset = pdf.length
    pdf += `${i + 1} 0 obj\n${object}\nendobj\n`
    return offset
  })
  const xref = pdf.length
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`
  pdf += offsets.map((o) => `${String(o).padStart(10, '0')} 00000 n \n`).join('')
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`
  return new Uint8Array(Buffer.from(pdf, 'latin1'))
}

export function fileForm(field: string, ...files: [name: string, content: Uint8Array<ArrayBuffer> | string][]) {
  const form = new FormData()
  for (const [name, content] of files) form.append(field, new File([content], name))
  return form
}
