import type { Env } from './env.ts'
import { Ncbi } from './ncbi.ts'

const bytes = (text: string) => new TextEncoder().encode(text)

async function cipherKey(secret: string): Promise<CryptoKey> {
  const material = await crypto.subtle.importKey('raw', bytes(secret), 'HKDF', false, ['deriveKey'])
  return crypto.subtle.deriveKey(
    { name: 'HKDF', hash: 'SHA-256', salt: new Uint8Array(), info: bytes('ncbi-key') },
    material,
    { name: 'AES-GCM', length: 256 },
    false,
    ['encrypt', 'decrypt'],
  )
}

export async function encrypt(secret: string, value: string): Promise<string> {
  const iv = crypto.getRandomValues(new Uint8Array(12))
  const data = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, await cipherKey(secret), bytes(value))
  return btoa(String.fromCharCode(...iv, ...new Uint8Array(data)))
}

export async function decrypt(secret: string, value: string): Promise<string> {
  const data = Uint8Array.from(atob(value), (char) => char.charCodeAt(0))
  const plain = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: data.slice(0, 12) }, await cipherKey(secret), data.slice(12))
  return new TextDecoder().decode(plain)
}

export const getSetting = (db: D1Database, key: string) =>
  db.prepare('SELECT value FROM settings WHERE key = ?').bind(key).first<string>('value')

export const setSetting = (db: D1Database, key: string, value: string) =>
  db.prepare('INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value').bind(key, value)

/** Null until the owner registers a key. PubMed blocks shared Cloudflare addresses without one. */
export async function ncbiClient(env: Env): Promise<Ncbi | null> {
  const stored = await getSetting(env.DB, 'ncbi_key')
  if (!stored) return null
  const email = (await getSetting(env.DB, 'email')) ?? undefined
  return new Ncbi({ apiKey: await decrypt(env.APP_SECRET, stored), email })
}
