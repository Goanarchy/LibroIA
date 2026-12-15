// Cliente con plazos, errores accionables y reintento seguro solo en lecturas.
// Las escrituras no se reintentan solas: usan op_id para ser idempotentes.
const TIMEOUTS = {
  export: 180000, cover: 120000, visual: 120000, tts: 90000,
  answer: 45000, stt: 45000, import: 60000, sync: 120000,
}
const timeoutFor = (path) => {
  const key = Object.keys(TIMEOUTS).find((k) => path.includes(`/${k}`))
  return key ? TIMEOUTS[key] : 30000
}

export class ApiError extends Error {
  constructor(message, status, retry, offline = false) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.retry = retry || null
    this.offline = offline
  }
}

const describe = async (res) => {
  try {
    const ct = res.headers.get('content-type') || ''
    if (ct.includes('application/json')) {
      const j = await res.json()
      const d = j.detail || j.message
      if (typeof d === 'string') return d
      if (Array.isArray(d)) return d.map((x) => x.msg || JSON.stringify(x)).join(' · ')
      if (d) return JSON.stringify(d)
    }
    const text = (await res.text()).slice(0, 300)
    return text || `Error ${res.status}`
  } catch {
    return `Error ${res.status}`
  }
}

export async function api(path, options = {}) {
  const { body, timeout, retry = true, opId, ...rest } = options
  const isForm = body instanceof FormData
  const method = (rest.method || 'GET').toUpperCase()
  const headers = { ...(rest.headers || {}) }
  if (!isForm) headers['Content-Type'] = 'application/json'
  if (opId) headers['Idempotency-Key'] = opId
  const controller = new AbortController()
  const ms = timeout || timeoutFor(path)
  const timer = setTimeout(() => controller.abort(), ms)
  let res
  try {
    res = await fetch(path, { ...rest, method, headers, signal: controller.signal,
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body) })
  } catch (e) {
    clearTimeout(timer)
    const offline = !navigator.onLine || /network|failed to fetch/i.test(e.message || '')
    const message = offline
      ? 'Sin conexión. Tu partida sigue en el móvil; se enviará cuando vuelva la red.'
      : 'El servidor no respondió a tiempo.'
    const retryFn = retry && method === 'GET'
      ? () => api(path, { ...options, retry: false })
      : null
    throw new ApiError(message, 0, retryFn, offline)
  }
  clearTimeout(timer)
  if (!res.ok) {
    const msg = await describe(res)
    const canRetry = retry && (res.status === 429 || res.status >= 500)
    const retryFn = method === 'GET' && canRetry
      ? () => api(path, { ...options, retry: false })
      : null
    throw new ApiError(msg, res.status, retryFn)
  }
  const ct = res.headers.get('content-type') || ''
  return ct.includes('application/json') ? res.json() : res.blob()
}

export const get = (p, opts) => api(p, { ...opts, method: 'GET' })
export const post = (p, body, opts) => api(p, { ...opts, method: 'POST', body })
export const del = (p, opts) => api(p, { ...opts, method: 'DELETE' })
