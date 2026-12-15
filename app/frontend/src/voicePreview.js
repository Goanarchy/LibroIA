// Muestras de voz ya cargadas en memoria: tocar una voz reproduce al instante.
// El backend calienta las mismas muestras al arrancar, así que la petición es
// una respuesta de caché. Nunca guardamos keys ni texto del autor aquí.
const cache = new Map()
const objectUrls = new Set()
let ctx = null
let currentAudio = null

// Si el móvil cierra la pestaña, soltamos las muestras en memoria (y sus URLs).
if (typeof window !== 'undefined') {
  window.addEventListener('pagehide', () => {
    objectUrls.forEach((url) => URL.revokeObjectURL(url))
    objectUrls.clear()
    cache.clear()
    currentAudio = null
  })
}

const keyFor = (persona, profile) => `${profile || ''}:${persona}`

export function unlockPreviewAudio() {
  try {
    const AC = window.AudioContext || window.webkitAudioContext
    if (!AC) return
    if (!ctx) ctx = new AC()
    ctx.resume?.()
  } catch { /* el navegador decidirá */ }
}

async function createSample(text, persona, profile) {
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), 12000)
  try {
    const res = await fetch('/api/tts', {
      method: 'POST', signal: ctrl.signal,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, persona, ...(profile ? { profile } : {}) }),
    })
    if (!res.ok) throw new Error('No se pudo preparar la muestra')
    const objectUrl = URL.createObjectURL(await res.blob())
    objectUrls.add(objectUrl)
    const audio = new Audio(objectUrl)
    audio.preload = 'auto'
    audio.load?.()
    return audio
  } finally {
    clearTimeout(timer)
  }
}

export function prepareSample(persona, text, profile = '') {
  const key = keyFor(persona, profile)
  if (!cache.has(key)) {
    const pending = createSample(text, persona, profile).catch((e) => {
      cache.delete(key)
      throw e
    })
    cache.set(key, pending)
  }
  return cache.get(key)
}

export function prefetchSamples(samples = {}, profile = '') {
  Object.entries(samples).forEach(([persona, text]) => {
    prepareSample(persona, text, profile).catch(() => {})
  })
}

export async function playSample(persona, text, profile = '') {
  unlockPreviewAudio()
  const audio = await prepareSample(persona, text, profile)
  if (currentAudio && currentAudio !== audio) currentAudio.pause()
  currentAudio = audio
  audio.pause()
  audio.currentTime = 0
  await audio.play()
  return audio
}
