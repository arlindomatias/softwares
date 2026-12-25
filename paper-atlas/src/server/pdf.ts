import { getDocument } from 'pdfjs-dist/legacy/build/pdf.mjs'
import { tr } from '../lib/language.ts'

export function isPdf(bytes: Uint8Array): boolean {
  return Buffer.from(bytes.subarray(0, 1024)).includes('%PDF-')
}

/** Text of the first 3 pages. A broken or encrypted PDF gives ''. */
export async function pdfText(bytes: Uint8Array): Promise<string> {
  // pdf.js takes ownership of the buffer, so it gets a copy.
  const task = getDocument({ data: new Uint8Array(bytes), verbosity: 0 })
  try {
    const document = await task.promise
    let text = ''
    for (let n = 1; n <= Math.min(3, document.numPages); n++) {
      const content = await (await document.getPage(n)).getTextContent()
      for (const item of content.items) {
        if ('str' in item) text += item.str + (item.hasEOL ? '\n' : '')
      }
      text += '\n'
    }
    return text
  } catch {
    return ''
  } finally {
    await task.destroy()
  }
}

/** A basename that fits any file system and always ends in .pdf. */
export function safeName(name: string): string {
  let stem = (name.split(/[/\\]/).pop() ?? '')
    .replace(/[\p{Cc}\p{Cf}]/gu, '')
    .replace(/\.pdf$/i, '')
    .replace(/^[.\s-]+/, '')
    .trim()
  while (Buffer.byteLength(stem) > 200) stem = stem.slice(0, -1)
  return `${stem.toWellFormed() || tr('article', 'artigo')}.pdf`
}

/** Windows rejects some characters and device names that are valid elsewhere. */
export function diskName(name: string, platform: string = process.platform): string {
  const safe = safeName(name)
  if (platform !== 'win32') return safe
  return safe.replace(/[<>:"|?*]/g, '_').replace(/^(con|prn|aux|nul|com\d|lpt\d)(?=\.)/i, '_$1')
}
