import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { basename, dirname, join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { diskName, safeName } from '../../src/server/pdf.ts'
import { fileForm, makePdf, setup } from './helpers.ts'

describe('pdf', () => {
  it('imports PDFs by DOI, filename, duplicate and error', async () => {
    const { send, add, fetch } = setup()
    const existing = await add({ title: 'Known', doi: '10.1000/known' })
    const form = fileForm(
      'files',
      ['new.pdf', makePdf('doi: 10.1000/new')],
      ['again.pdf', makePdf('doi: 10.1000/new')],
      ['known.pdf', makePdf('doi: 10.1000/known')],
      ['Sem DOI.pdf', makePdf('nothing here')],
      ['broken.pdf', '%PDF-1.4 garbage'],
      ['notes.txt', 'hello'],
    )
    const results = (await send('POST', '/articles/pdf', form)).json
    expect(results.map((r: { status: string }) => r.status)).toEqual(
      ['added', 'duplicate', 'attached', 'review', 'review', 'error'],
    )
    expect(results[2].articleId).toBe(existing.id)
    expect((await send('GET', `/articles/${results[3].articleId}`)).json).toMatchObject({
      title: 'Sem DOI', needsReview: true, hasPdf: true, pdfName: 'Sem DOI.pdf',
    })

    fetch.mockRejectedValueOnce(new Error('offline'))
    const offline = (await send('POST', '/articles/pdf', fileForm('files', ['off.pdf', makePdf('doi: 10.1000/off')]))).json
    expect(offline[0].status).toBe('review')
    expect((await send('GET', `/articles/${offline[0].articleId}`)).json.doi).toBe('10.1000/off')
  })

  it('serves ranges, opens, replaces and removes', async () => {
    const { app, send, add, opener, options } = setup()
    const { id } = await add({ title: 'A' })
    const bytes = makePdf('hello')
    expect((await send('PUT', `/articles/${id}/pdf`, fileForm('file', ['../../x.desktop', bytes]))).json.pdfName)
      .toBe('x.desktop.pdf')

    const get = async (range?: string) =>
      app.request(`/api/articles/${id}/pdf`, { headers: range ? { range } : {} })
    const full = await get()
    expect(full.headers.get('content-disposition')).toMatch(/^inline/)
    expect(new Uint8Array(await full.arrayBuffer())).toEqual(bytes)
    const part = await get('bytes=0-4')
    expect(part.status).toBe(206)
    expect(part.headers.get('content-range')).toBe(`bytes 0-4/${bytes.length}`)
    expect(await part.text()).toBe('%PDF-')
    expect(await (await get('bytes=-6')).text()).toBe('%%EOF\n')
    expect((await get('bytes=99999-')).status).toBe(416)

    const file: string = (await send('POST', `/articles/${id}/open`, { target: 'viewer' })).json.path
    expect(dirname(dirname(file))).toBe(join(options.cacheDir!))
    expect(basename(file)).toBe('x.desktop.pdf')
    expect(new Uint8Array(readFileSync(file))).toEqual(bytes)
    await send('POST', `/articles/${id}/open`, { target: 'directory' })
    expect(opener.mock.calls).toEqual([[file], [dirname(file)]])
    writeFileSync(file, 'annotated')
    await send('POST', `/articles/${id}/open`, { target: 'viewer' })
    expect(readFileSync(file, 'utf8')).toBe('annotated')

    expect((await send('PUT', `/articles/${id}/pdf`, fileForm('file', ['a.pdf', 'no']))).status).toBe(400)
    expect((await send('DELETE', `/articles/${id}/pdf`)).json.hasPdf).toBe(false)
    expect((await send('GET', `/articles/${id}/pdf`)).status).toBe(404)
    expect(existsSync(file)).toBe(true)
  })

  it('reduces names to a safe basename', () => {
    expect(safeName('/etc/passwd')).toBe('passwd.pdf')
    expect(safeName('..\\..\\.bashrc')).toBe('bashrc.pdf')
    expect(safeName('..')).toBe('article.pdf')
    expect(diskName('a: b?.pdf', 'linux')).toBe('a: b?.pdf')
    expect(diskName('a: b?.pdf', 'win32')).toBe('a_ b_.pdf')
    expect(diskName('NUL.pdf', 'win32')).toBe('_NUL.pdf')
    expect(Buffer.byteLength(safeName('é'.repeat(500)))).toBeLessThanOrEqual(204)
  })
})

describe('import, export and citations', () => {
  it('skips duplicates by DOI in the library and in the file', async () => {
    const { send, add } = setup()
    await add({ title: 'Known', doi: '10.1000/known' })
    const bib = [
      '@article{a, title={Known again}, doi={10.1000/KNOWN}}',
      '@article{b, title={Fresh}, author={Souza, Ana}, year={2020}, doi={10.1000/fresh}}',
      '@article{c, title={Fresh twice}, doi={10.1000/fresh}}',
    ].join('\n')
    const summary = (await send('POST', '/import', fileForm('file', ['refs.bib', bib]))).json
    expect(summary.added).toBe(1)
    expect(summary.duplicates.map((d: { doi: string }) => d.doi)).toEqual(['10.1000/known', '10.1000/fresh'])
    expect((await send('POST', '/import', fileForm('file', ['refs.txt', bib]))).status).toBe(400)

    const exported = await send('POST', '/export', { format: 'ris', scope: 'all' })
    expect(exported.response.headers.get('content-disposition')).toContain('attachment')
    expect(await exported.response.text()).toContain('Fresh')

    const ids = (await send('GET', '/articles?sort=title&dir=desc')).json.map((a: { id: number }) => a.id)
    const { text } = (await send('POST', '/citations', { ids, style: 'bibtex' })).json
    expect(text.indexOf('Known')).toBeLessThan(text.indexOf('Fresh'))
    expect((await send('POST', '/citations', { ids, style: 'mla' })).status).toBe(400)
  })
})
