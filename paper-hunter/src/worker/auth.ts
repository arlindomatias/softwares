import { Hono, type MiddlewareHandler } from 'hono'
import { deleteCookie, getSignedCookie, setSignedCookie } from 'hono/cookie'
import type { Env } from './env.ts'
import { getSetting } from './settings.ts'

const SESSION = '__Host-session'
const LOGIN = '__Host-login'
const MONTH = 30 * 86400
const COOKIE = { path: '/', secure: true, httpOnly: true, sameSite: 'Lax' } as const

const base64url = (data: Uint8Array) =>
  btoa(String.fromCharCode(...data)).replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '')
const random = () => base64url(crypto.getRandomValues(new Uint8Array(32)))

const isLocal = (url: string) => new URL(url).hostname === 'localhost'
const callback = (url: string) => new URL('/auth/callback', url).href

/** Blocks changes requested by other sites. */
export const sameOrigin: MiddlewareHandler = async (c, next) => {
  if (!['GET', 'HEAD'].includes(c.req.method) && c.req.header('origin') !== new URL(c.req.url).origin) {
    return c.json({ error: 'Request blocked' }, 403)
  }
  await next()
}

export const ownerOnly: MiddlewareHandler<{ Bindings: Env }> = async (c, next) => {
  const session = await getSignedCookie(c, c.env.APP_SECRET, SESSION)
  const [sub, expires] = (session || '').split('|')
  if (!sub || Number(expires) < Date.now() || sub !== (await getSetting(c.env.DB, 'owner_sub'))) {
    return c.json({ error: 'Sign in to continue' }, 401)
  }
  await next()
}

export const auth = new Hono<{ Bindings: Env }>()

async function signIn(c: Parameters<typeof setSignedCookie>[0], env: Env, sub: string) {
  await setSignedCookie(c, SESSION, `${sub}|${Date.now() + MONTH * 1000}`, env.APP_SECRET, { ...COOKIE, maxAge: MONTH })
}

auth.get('/login', async (c) => {
  if (c.env.DEV_LOGIN === 'true' && isLocal(c.req.url)) {
    await c.env.DB.prepare(`INSERT OR IGNORE INTO settings (key, value) VALUES ('owner_sub', 'local')`).run()
    await signIn(c, c.env, 'local')
    return c.redirect('/')
  }
  const state = random()
  const verifier = random()
  const challenge = base64url(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))))
  await setSignedCookie(c, LOGIN, `${state}|${verifier}`, c.env.APP_SECRET, { ...COOKIE, maxAge: 600 })
  const url = new URL('https://accounts.google.com/o/oauth2/v2/auth')
  url.search = new URLSearchParams({
    client_id: c.env.GOOGLE_CLIENT_ID,
    redirect_uri: callback(c.req.url),
    response_type: 'code',
    scope: 'openid email',
    state,
    code_challenge: challenge,
    code_challenge_method: 'S256',
    prompt: 'select_account',
  }).toString()
  return c.redirect(url.href)
})

auth.get('/callback', async (c) => {
  const login = await getSignedCookie(c, c.env.APP_SECRET, LOGIN)
  deleteCookie(c, LOGIN, COOKIE)
  const [state, verifier] = (login || '').split('|')
  const code = c.req.query('code')
  if (!state || !verifier || !code || c.req.query('state') !== state) return c.redirect('/?login=failed')

  const response = await fetch('https://oauth2.googleapis.com/token', {
    method: 'POST',
    body: new URLSearchParams({
      code,
      client_id: c.env.GOOGLE_CLIENT_ID,
      client_secret: c.env.GOOGLE_CLIENT_SECRET,
      redirect_uri: callback(c.req.url),
      grant_type: 'authorization_code',
      code_verifier: verifier,
    }),
  })
  if (!response.ok) return c.redirect('/?login=failed')
  // The token comes straight from Google over TLS, so its signature needs no separate check.
  const { id_token } = (await response.json()) as { id_token: string }
  const payload = id_token.split('.')[1]!.replaceAll('-', '+').replaceAll('_', '/')
  const claims = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(payload), (char) => char.charCodeAt(0))))
  const valid =
    claims.aud === c.env.GOOGLE_CLIENT_ID &&
    ['https://accounts.google.com', 'accounts.google.com'].includes(claims.iss) &&
    claims.exp * 1000 > Date.now()
  if (!valid) return c.redirect('/?login=failed')

  // The email only claims the app on the first login. Afterwards the permanent Google account ID decides.
  if (claims.email_verified === true && claims.email.toLowerCase() === c.env.OWNER_EMAIL.toLowerCase()) {
    await c.env.DB.prepare(`INSERT OR IGNORE INTO settings (key, value) VALUES ('owner_sub', ?)`).bind(claims.sub).run()
  }
  if (claims.sub !== (await getSetting(c.env.DB, 'owner_sub'))) return c.redirect('/?login=denied')
  await signIn(c, c.env, claims.sub)
  return c.redirect('/')
})

auth.post('/logout', (c) => {
  deleteCookie(c, SESSION, COOKIE)
  return c.body(null, 204)
})
