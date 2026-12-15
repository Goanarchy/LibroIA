// v1.10.21: semana racha lunes→domingo + confirmar abrir PDF en Biblioteca.
const CACHE = 'libroia-v1.10.25'
const SHELL = ['/', '/index.html', '/manifest.webmanifest', '/icon.svg', '/icon-192.png', '/icon-512.png']

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).catch(() => undefined))
  self.skipWaiting()
})

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  )
})

self.addEventListener('fetch', (e) => {
  const req = e.request
  if (req.method !== 'GET') return
  const url = new URL(req.url)
  if (url.origin !== self.location.origin || url.pathname.startsWith('/api/')) return

  e.respondWith((async () => {
    const cache = await caches.open(CACHE)
    const cached = await cache.match(req)
    if (cached) {
      // Revalida en segundo plano: si cambia el bundle, la próxima carga ya
      // tendrá el asset con hash nuevo sin dejar la app sin abrir hoy.
      fetch(req).then((r) => { if (r.ok) cache.put(req, r.clone()) }).catch(() => {})
      return cached
    }
    try {
      const r = await fetch(req)
      if (r.ok && r.type === 'basic') cache.put(req, r.clone())
      return r
    } catch {
      return (await cache.match('/index.html')) || Response.error()
    }
  })())
})
