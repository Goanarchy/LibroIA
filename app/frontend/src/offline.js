// Bandeja de salida y caché local de partidas. Solo datos del propio autor:
// ni keys ni respuestas de otros proyectos. IndexedDB con respaldo localStorage.
const DB = 'libroia-offline'
const VERSION = 2
const LS_OPS = 'libroia-outbox'
const LS_STATE = 'libroia-state-'

let dbPromise = null

function open() {
  if (dbPromise) return dbPromise
  dbPromise = new Promise((resolve, reject) => {
    if (!('indexedDB' in window)) { reject(new Error('sin IndexedDB')); return }
    const req = indexedDB.open(DB, VERSION)
    req.onupgradeneeded = () => {
      const db = req.result
      if (!db.objectStoreNames.contains('ops')) db.createObjectStore('ops', { keyPath: 'op_id' })
      if (!db.objectStoreNames.contains('kv')) db.createObjectStore('kv')
      if (!db.objectStoreNames.contains('voice')) db.createObjectStore('voice')
    }
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error || new Error('IndexedDB no disponible'))
  }).catch(() => null)
  return dbPromise
}

const tx = async (store, mode, fn) => {
  const db = await open()
  if (!db) return null
  return new Promise((resolve) => {
    try {
      const t = db.transaction(store, mode)
      const req = fn(t.objectStore(store))
      req.onsuccess = () => resolve(req.result ?? null)
      req.onerror = () => resolve(null)
    } catch { resolve(null) }
  })
}

const readOpsLS = () => {
  try { return JSON.parse(localStorage.getItem(LS_OPS) || '[]') } catch { return [] }
}
const writeOpsLS = (ops) => {
  try { localStorage.setItem(LS_OPS, JSON.stringify(ops.slice(0, 200))) } catch { /* sin espacio */ }
}

export async function queueOp(op) {
  if (!op?.op_id) return
  const wrote = await tx('ops', 'readwrite', (s) => s.put(op))
  if (wrote === null) {
    const ops = readOpsLS().filter((x) => x.op_id !== op.op_id)
    writeOpsLS([...ops, op])
  }
}

export async function listOps() {
  const rows = await tx('ops', 'readonly', (s) => s.getAll())
  if (rows && rows.length) return rows.sort((a, b) => (a.created_at || '').localeCompare(b.created_at || ''))
  return readOpsLS()
}

export async function removeOp(opId) {
  await tx('ops', 'readwrite', (s) => s.delete(opId))
  writeOpsLS(readOpsLS().filter((x) => x.op_id !== opId))
}

export async function countOps() { return (await listOps()).length }

export async function saveState(pid, data) {
  await tx('kv', 'readwrite', (s) => s.put({ at: Date.now(), data }, `state:${pid}`))
  try { localStorage.setItem(LS_STATE + pid, JSON.stringify({ at: Date.now(), data })) } catch { /* sin espacio */ }
}

export async function loadState(pid) {
  const row = await tx('kv', 'readonly', (s) => s.get(`state:${pid}`))
  if (row?.data) return row.data
  try { return JSON.parse(localStorage.getItem(LS_STATE + pid) || 'null')?.data || null } catch { return null }
}

// Notas de voz del autor: quedan en el teléfono, nunca se suben como archivo
// (solo se envía la transcripción). La clave es el texto ya guardado en el turno.
const voiceKey = (pid, text) => `${pid}:${String(text || '').slice(0, 240)}`

export async function saveVoiceNote(pid, text, blob, duration = 0) {
  if (!pid || !text || !blob) return
  await tx('voice', 'readwrite', (s) => s.put({
    pid, text: String(text), blob, duration: Number(duration) || 0, at: Date.now(),
  }, voiceKey(pid, text)))
}

export async function voiceNotes(pid) {
  if (!pid) return []
  const rows = await tx('voice', 'readonly', (s) => s.getAll())
  return (rows || []).filter((r) => r && r.pid === pid && r.blob)
    .sort((a, b) => (a.at || 0) - (b.at || 0)).slice(-120)
}

export const newOpId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 11)}`
