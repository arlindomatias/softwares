// Keeps the app shell available offline. Personal data never enters this cache.
const CACHE = 'shell-v1'

async function storeShell(response) {
  const cache = await caches.open(CACHE)
  await cache.put('/', response.clone())
  const assets = [...(await response.text()).matchAll(/"(\/assets\/[^"]+)"/g)].map((match) => match[1])
  for (const request of await cache.keys()) {
    const { pathname } = new URL(request.url)
    if (/^\/assets\/.*\.(js|css)$/.test(pathname) && !assets.includes(pathname)) await cache.delete(request)
  }
  await Promise.all(assets.map(async (asset) => (await cache.match(asset)) || cache.add(asset)))
}

self.addEventListener('install', (event) => {
  event.waitUntil(fetch('/', { cache: 'no-store' }).then(storeShell).then(() => self.skipWaiting()))
})
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

self.addEventListener('fetch', (event) => {
  const { request } = event
  const url = new URL(request.url)
  if (request.method !== 'GET' || url.origin !== location.origin) return
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/auth/')) return
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok) event.waitUntil(storeShell(response.clone()))
          return response
        })
        .catch(() => caches.match('/')),
    )
  } else if (url.pathname.startsWith('/assets/') || url.pathname.startsWith('/icon-')) {
    event.respondWith(
      caches.match(request).then(
        (hit) =>
          hit ||
          fetch(request).then((response) => {
            const copy = response.clone()
            if (response.ok) event.waitUntil(caches.open(CACHE).then((cache) => cache.put(request, copy)))
            return response
          }),
      ),
    )
  }
})
