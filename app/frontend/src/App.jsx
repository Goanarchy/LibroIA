import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowLeft, ArrowRight, AudioLines, Award, BarChart3, BookOpen, Check, CheckCheck, ChevronDown, ChevronRight, Circle, CloudOff,
  Clock, Download, FileText, Flame, FlaskConical, Gauge, HelpCircle, Image as ImageIcon, KeyRound,
  Library, ListChecks, Lock, Maximize2, Mic, MicOff, Moon, MoreVertical, Palette, PenLine, Pause, Play, Plus, RefreshCw,
  Save, Send, Settings as SettingsIcon, Share2, ShieldCheck, Sparkles, Square, Sun, Trash2,
  Trophy, Type, User, Volume2, VolumeX, Wand2, X, Zap,
} from 'lucide-react'
import { api, del, get, post } from './api'
import { countOps, listOps, loadState, newOpId, queueOp, removeOp, saveState, saveVoiceNote, voiceNotes } from './offline'
import { playSample, prefetchSamples, unlockPreviewAudio } from './voicePreview'
import './styles.css'

const KINDS = [
  { id: 'book', label: 'Escribir un libro', desc: 'Entrevista completa, capítulos y portada', icon: BookOpen, color: 'var(--primary)' },
  { id: 'article', label: 'Escribir un artículo', desc: 'Una idea bien estructurada en menos tiempo', icon: PenLine, color: 'var(--accent)' },
  { id: 'research', label: 'Crear una investigación', desc: 'Próximamente · marco, hallazgos y aporte', icon: FlaskConical, color: '#A0AEC0' },
]

const AUTHOR_MODES = [
  { id: 'personal', label: 'Personal', desc: 'Apareces con tu nombre', icon: User },
  { id: 'seudonimo', label: 'Seudónimo', desc: 'Un nombre literario', icon: PenLine },
  { id: 'apodo', label: 'Apodo', desc: 'Como te conoce la gente', icon: Sparkles },
]

const DEFAULT_STAGES = [
  { id: 'descubrimiento', name: 'Descubrimiento' }, { id: 'autor', name: 'El autor' },
  { id: 'origen', name: 'Origen' }, { id: 'dedicatoria', name: 'Dedicatoria' },
  { id: 'audiencia', name: 'Audiencia' }, { id: 'arquitectura', name: 'Arquitectura' },
  { id: 'contenido', name: 'Contenido' }, { id: 'cierre', name: 'Cierre' },
]

const DEFAULT_PERSONAS = {
  clara: { name: 'Clara', avatar: 'C', accent: '#58CC02', voice: 'Kore', style: 'calm, warm' },
  mateo: { name: 'Mateo', avatar: 'M', accent: '#1CB0F6', voice: 'Puck', style: 'upbeat' },
  vega: { name: 'Vega', avatar: 'V', accent: '#CE82FF', voice: 'Charon', style: 'precise' },
  sol: { name: 'Sol', avatar: 'S', accent: '#FF9600', voice: 'Sulafat', style: 'storyteller' },
  nora: { name: 'Nora', avatar: 'N', accent: '#3B82F6', voice: 'Kore', style: 'organized' },
  enzo: { name: 'Enzo', avatar: 'E', accent: '#EF4444', voice: 'Fenrir', style: 'vivid' },
}

const fmt = (n) => new Intl.NumberFormat('es').format(n || 0)

// Ritmo humano por persona (multiplicador del motor de voz del navegador).
// Coincide con el ajuste de Edge TTS del backend (clara -4%, mateo +3%, …).
const PERSONA_RATE = {
  clara: 0.96, mateo: 1.03, vega: 0.98, sol: 0.94, nora: 0.99, enzo: 1.04,
}

// Saludo de regreso por persona: cada entrevistador retoma con su propia voz.
const RETURN_LINES = {
  clara: '¡Hey! Me alegra tenerte de vuelta. ¿Te pongo al día con lo último que hablamos, o seguimos justo donde lo dejamos?',
  mateo: '¡Volviste, genial! ¿Te cuento en un minuto lo último importante, o retomamos justo desde aquí?',
  vega: 'De vuelta. ¿Quieres el resumen de lo último que dejamos abierto, o seguimos sin rodeos?',
  sol: 'Hola de nuevo… qué bueno. ¿Te traigo el hilo de lo último que contaste, o seguimos desde esa escena?',
  nora: '¡Hola otra vez! ¿Te ordeno en breve lo último que hablamos, o retomamos tal cual lo dejamos?',
  enzo: '¡Volviste! ¿Te hago un repaso rápido de lo último, o seguimos la escena justo aquí?',
}

// Escape cierra la capa superior y devuelve al autor a donde estaba.
function useEscape(active, onClose) {
  const handler = useRef(onClose)
  handler.current = onClose
  useEffect(() => {
    if (!active) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape') { e.stopPropagation(); handler.current() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [active])
}

const FORMAT_FALLBACK = {
  trims: {
    '5x8': { label: '5 × 8 in', cm: '12,7 × 20,3 cm', w: 5, h: 8, use: 'Poesía y bolsillo', hint: 'Compacto y económico' },
    '5.5x8.5': { label: '5,5 × 8,5 in', cm: '13,97 × 21,59 cm', w: 5.5, h: 8.5, use: 'Novela y no ficción', hint: 'El favorito para ficción' },
    '6x9': { label: '6 × 9 in', cm: '15,24 × 22,86 cm', w: 6, h: 9, use: 'Estándar profesional', hint: 'El más común en KDP' },
    '7x10': { label: '7 × 10 in', cm: '17,78 × 25,4 cm', w: 7, h: 10, use: 'Manuales y técnicos', hint: 'Más espacio para esquemas' },
    '8.5x11': { label: '8,5 × 11 in', cm: '21,59 × 27,94 cm', w: 8.5, h: 11, use: 'Infantil y workbooks', hint: 'Ideal para ilustraciones' },
  },
  font_sizes: [9, 10, 11, 12, 13],
  font_families: {
    serif: { label: 'Times / lectura', css: "Georgia, 'Times New Roman', serif" },
    sans: { label: 'Arial / moderna', css: 'Arial, Helvetica, sans-serif' },
  },
  paragraph_styles: {
    compact: { label: 'Compacto', hint: 'Más texto por página', leading: 1.28 },
    normal: { label: 'Normal', hint: 'Equilibrado para leer', leading: 1.42 },
    ample: { label: 'Amplio', hint: 'Más aire entre líneas', leading: 1.58 },
  },
  default: { trim: '6x9', font_size: 11, paragraph_style: 'normal', font_family: 'serif' },
}

const fmtsOf = (options) => (options?.trims && options?.default ? options : FORMAT_FALLBACK)

function clientFormat(raw, options) {
  const o = fmtsOf(options)
  const f = raw && typeof raw === 'object' ? raw : {}
  const size = Number(f.font_size)
  return {
    trim: o.trims[f.trim] ? f.trim : o.default.trim,
    font_size: o.font_sizes.includes(size) ? size : o.default.font_size,
    paragraph_style: o.paragraph_styles[f.paragraph_style] ? f.paragraph_style : o.default.paragraph_style,
    font_family: o.font_families[f.font_family] ? f.font_family : o.default.font_family,
  }
}

function FormatPreview({ format, options, compact = false }) {
  const o = fmtsOf(options)
  const f = clientFormat(format, o)
  const trim = o.trims[f.trim]
  const para = o.paragraph_styles[f.paragraph_style]
  const family = o.font_families[f.font_family].css
  return (
    <div className={`format-preview ${compact ? 'compact' : ''}`}>
      <div className="preview-sheet" style={{ aspectRatio: `${trim.w} / ${trim.h}`, fontFamily: family, fontSize: `${f.font_size}px`, lineHeight: para.leading }}>
        <div className="preview-title">Tu título aquí</div>
        <p>Una idea clara, contada con tus palabras y lista para compartir.</p>
        <p>Cada párrafo respira. Cada capítulo avanza.</p>
      </div>
      <div className="preview-foot"><strong>{trim.label}</strong><span>{f.font_size} pt · {o.font_families[f.font_family].label}</span></div>
    </div>
  )
}

function FormatSelector({ options, value, onChange, compact = false }) {
  const o = fmtsOf(options)
  const f = clientFormat(value, o)
  const set = (key, v) => onChange((prev) => ({ ...clientFormat(prev, o), [key]: v }))
  return (
    <div className={`format-selector ${compact ? 'compact' : ''}`}>
      <FormatPreview format={f} options={o} compact={compact} />
      <div className="field">
        <span>Tamaño de página · opciones reales de KDP</span>
        <div className="trim-grid">
          {Object.entries(o.trims).map(([id, t]) => (
            <button type="button" key={id} className={`trim-card ${f.trim === id ? 'active' : ''}`} onClick={() => set('trim', id)}>
              <span className="trim-shape" style={{ aspectRatio: `${t.w} / ${t.h}` }} />
              <span className="trim-copy"><strong>{t.label}</strong><small>{t.use}</small><em>{t.cm}</em></span>
              {f.trim === id && <Check size={14} className="trim-check" />}
            </button>
          ))}
        </div>
      </div>
      <div className="field">
        <span>Tamaño de letra</span>
        <div className="chip-row">
          {o.font_sizes.map((n) => <button type="button" key={n} className={`size-chip ${f.font_size === n ? 'active' : ''}`} onClick={() => set('font_size', n)}>{n} pt</button>)}
        </div>
      </div>
      <div className="format-row">
        <div className="field">
          <span>Párrafos</span>
          <div className="chip-row">
            {Object.entries(o.paragraph_styles).map(([id, s]) => <button type="button" key={id} className={`size-chip ${f.paragraph_style === id ? 'active' : ''}`} onClick={() => set('paragraph_style', id)} title={s.hint}>{s.label}</button>)}
          </div>
        </div>
        <div className="field">
          <span>Tipografía</span>
          <div className="chip-row">
            {Object.entries(o.font_families).map(([id, s]) => <button type="button" key={id} className={`size-chip ${f.font_family === id ? 'active' : ''}`} onClick={() => set('font_family', id)}>{s.label}</button>)}
          </div>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Identidad visual: editorial premium + personalización del usuario
// ---------------------------------------------------------------------------

const THEME_KEY = 'libroia-theme'
const STYLE_KEY = 'libroia-style'
const SKIN_KEY = 'libroia-skin'
// Instalaciones limpias arrancan en GTA; la skin ya guardada se respeta.
const DEFAULT_SKIN = 'gta'
const DEFAULT_STYLE = { font: 'editorial', scale: 1, density: 'comfort', accent: '', bubble: 'soft' }
// Cada skin trae TODOS los tokens: fondo, superficie, burbujas, botones y estados.
const SKIN_DARK = {
  editorial: 'noche', duo: 'gta', sober: 'noche', atelier: 'noche', cool: 'gta', gta: 'noche',
  noche: 'editorial', aurora: 'paper', midnight: 'candy', sand: 'forest', forest: 'sand', candy: 'midnight', paper: 'aurora',
}
const SKIN_LIGHT = {
  noche: 'editorial', gta: 'duo', editorial: 'editorial', duo: 'duo', sober: 'sober', atelier: 'atelier',
  cool: 'duo', aurora: 'paper', midnight: 'candy', sand: 'sand', forest: 'forest', candy: 'candy', paper: 'paper',
}
const FONT_CHOICES = [
  { id: 'editorial', label: 'Editorial', css: "'Fraunces', Georgia, 'Times New Roman', serif" },
  { id: 'moderna', label: 'Moderna', css: "'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif" },
  { id: 'lectura', label: 'Lectura', css: "'Source Serif 4', 'Palatino Linotype', 'Book Antiqua', Palatino, serif" },
  { id: 'redonda', label: 'Redonda', css: "'Manrope', 'Trebuchet MS', 'Segoe UI', sans-serif" },
  { id: 'tecnica', label: 'Técnica', css: "'Space Grotesk', 'Segoe UI Variable', 'Segoe UI', system-ui, sans-serif" },
]
const ACCENT_CHOICES = ['', '#A4643C', '#2F6F6A', '#7C5CFC', '#1CB0F6', '#E0663C', '#CE82FF', '#58CC02']

let activePalette = null
let activeTheme = 'dark'
let activeSkin = DEFAULT_SKIN
let skinCatalog = {}
let activeStyle = { ...DEFAULT_STYLE }
try { activeSkin = localStorage.getItem(SKIN_KEY) || DEFAULT_SKIN } catch { /* sin almacenamiento */ }
try { activeTheme = localStorage.getItem(THEME_KEY) || (activeSkin === DEFAULT_SKIN ? 'dark' : 'light') } catch { /* sin almacenamiento */ }
try { activeStyle = { ...DEFAULT_STYLE, ...(JSON.parse(localStorage.getItem(STYLE_KEY) || '{}')) } } catch { /* sin almacenamiento */ }

const FALLBACK_SKINS = {
  editorial: { name: 'Editorial premium', mode: 'light', bg: '#F6F1E8', surface: '#FFFDF8', surfaceAlt: '#F1E8DA', ink: '#25201C', muted: '#776F66', line: '#E6DED2', primary: '#A4643C', primaryInk: '#FFFDF8', accent: '#2F6F6A', accentInk: '#F4FBFA', bubbleA: { bg: '#FFFFFF', ink: '#1B2430', meta: '#5C6758' }, bubbleU: { bg: '#DDEFCA', ink: '#16240C', meta: '#4F5A49' }, stages: ['#A4643C', '#2F6F6A', '#B8863B', '#7A5C8E', '#B4553F', '#4E7A56', '#3E6188', '#8A6D3B'] },
  gta: { name: 'GTA / Neón', mode: 'dark', bg: '#0E0B16', surface: '#181326', surfaceAlt: '#231B36', ink: '#F5F3FF', muted: '#B8B1CC', line: '#352A52', primary: '#FF3D9A', primaryInk: '#14040C', accent: '#00E5FF', accentInk: '#001418', bubbleA: { bg: '#241A36', ink: '#F5F3FF', meta: '#B8B1CC' }, bubbleU: { bg: '#2A1030', ink: '#FFEAF5', meta: '#F2B6D3' }, ok: '#00FFA3', danger: '#FF4B6E', live: '#FF3D9A', overlay: 'rgba(4,2,10,.76)', backdrop: '#080510', stages: ['#FF3D9A', '#00E5FF', '#B6FF00', '#FFB100', '#A55BFF', '#FF4B4B', '#00FFA3', '#FF7A00'] },
  aurora: { name: 'Aurora', mode: 'dark', bg: '#070B14', surface: '#0E1524', surfaceAlt: '#16203A', ink: '#E8F0FF', muted: '#9DB0CE', line: '#23314F', primary: '#4ADE80', primaryInk: '#04140A', accent: '#60A5FA', accentInk: '#04101F', bubbleA: { bg: '#121C30', ink: '#E8F0FF', meta: '#9DB0CE' }, bubbleU: { bg: '#123A2A', ink: '#D8FFE8', meta: '#8FD3AE' }, ok: '#34D399', danger: '#FB7185', live: '#4ADE80', overlay: 'rgba(2,6,14,.72)', backdrop: '#04070E', stages: ['#4ADE80', '#60A5FA', '#FBBF24', '#C084FC', '#FB7185', '#2DD4BF', '#93C5FD', '#F472B6'] },
  midnight: { name: 'Medianoche', mode: 'dark', bg: '#0A0A0F', surface: '#12121A', surfaceAlt: '#1A1A26', ink: '#F2F2F7', muted: '#A1A1B5', line: '#2A2A3A', primary: '#F5C543', primaryInk: '#1A1200', accent: '#7C9EFF', accentInk: '#050B22', bubbleA: { bg: '#161622', ink: '#F2F2F7', meta: '#A1A1B5' }, bubbleU: { bg: '#2A2410', ink: '#FFF6D6', meta: '#D8C690' }, ok: '#4ADE80', danger: '#FF6B6B', live: '#F5C543', overlay: 'rgba(0,0,0,.78)', backdrop: '#050508', stages: ['#F5C543', '#7C9EFF', '#4ADE80', '#FF8A65', '#B388FF', '#4DD0E1', '#F06292', '#AED581'] },
  sand: { name: 'Arena', mode: 'light', bg: '#FBF7F0', surface: '#FFFFFF', surfaceAlt: '#F3EADF', ink: '#2A241E', muted: '#7A6C5D', line: '#E6D9C9', primary: '#B45309', primaryInk: '#FFF7ED', accent: '#0F766E', accentInk: '#F0FDFA', bubbleA: { bg: '#FFFFFF', ink: '#2A241E', meta: '#6B5D4F' }, bubbleU: { bg: '#FDE68A', ink: '#3A2A05', meta: '#7A6430' }, ok: '#15803D', danger: '#B91C1C', live: '#B45309', overlay: 'rgba(40,30,20,.5)', backdrop: '#EFE6DA', stages: ['#B45309', '#0F766E', '#CA8A04', '#7E22CE', '#DC2626', '#15803D', '#1D4ED8', '#92400E'] },
  forest: { name: 'Bosque', mode: 'dark', bg: '#0B120E', surface: '#101A14', surfaceAlt: '#16251C', ink: '#E7F3EA', muted: '#9BB5A4', line: '#22362A', primary: '#86EFAC', primaryInk: '#052E16', accent: '#FDE68A', accentInk: '#1C1400', bubbleA: { bg: '#14221A', ink: '#E7F3EA', meta: '#9BB5A4' }, bubbleU: { bg: '#1F3A2A', ink: '#D9F7E5', meta: '#8FC3A6' }, ok: '#4ADE80', danger: '#F87171', live: '#86EFAC', overlay: 'rgba(2,8,4,.74)', backdrop: '#060A07', stages: ['#86EFAC', '#FDE68A', '#7DD3FC', '#F0ABFC', '#FCA5A5', '#A7F3D0', '#C4B5FD', '#FDBA74'] },
  candy: { name: 'Caramelo', mode: 'light', bg: '#FFF5FB', surface: '#FFFFFF', surfaceAlt: '#FDE7F4', ink: '#3B1F33', muted: '#8A6B80', line: '#F3D3E6', primary: '#DB2777', primaryInk: '#FFFFFF', accent: '#7C3AED', accentInk: '#F5F3FF', bubbleA: { bg: '#FFFFFF', ink: '#3B1F33', meta: '#7A5A6F' }, bubbleU: { bg: '#FBCFE8', ink: '#4A0E2A', meta: '#8A4B6B' }, ok: '#059669', danger: '#DC2626', live: '#DB2777', overlay: 'rgba(50,10,35,.5)', backdrop: '#F7E4F1', stages: ['#DB2777', '#7C3AED', '#F59E0B', '#06B6D4', '#EF4444', '#10B981', '#6366F1', '#F97316'] },
  paper: { name: 'Papel', mode: 'light', bg: '#F7F6F2', surface: '#FFFFFF', surfaceAlt: '#ECEAE3', ink: '#141414', muted: '#6B6B6B', line: '#DAD8D0', primary: '#111111', primaryInk: '#FFFFFF', accent: '#C2410C', accentInk: '#FFF7ED', bubbleA: { bg: '#FFFFFF', ink: '#141414', meta: '#666666' }, bubbleU: { bg: '#E8E6DF', ink: '#141414', meta: '#555555' }, ok: '#166534', danger: '#B91C1C', live: '#C2410C', overlay: 'rgba(0,0,0,.55)', backdrop: '#E8E6DF', stages: ['#111111', '#C2410C', '#0F766E', '#7C3AED', '#B91C1C', '#166534', '#1D4ED8', '#92400E'] },
}

function paintTheme() {
  const root = document.documentElement
  const p = activePalette || FALLBACK_SKINS[activeSkin] || FALLBACK_SKINS.editorial
  activeTheme = p.mode === 'dark' ? 'dark' : 'light'
  root.dataset.theme = activeTheme
  const font = FONT_CHOICES.find((f) => f.id === activeStyle.font) || FONT_CHOICES[0]
  const set = (k, v) => root.style.setProperty(k, v)
  set('--bg', p.bg)
  set('--surface', p.surface)
  set('--surface-alt', p.surfaceAlt || p.surface)
  set('--primary', p.primary)
  set('--on-primary', p.primaryInk || '#FFFFFF')
  set('--ink', p.ink)
  set('--muted', p.muted || '#776F66')
  set('--line', p.line || '#E6DED2')
  set('--accent', activeStyle.accent || p.accent)
  set('--on-accent', p.accentInk || p.primaryInk || '#FFFFFF')
  set('--ok', p.ok || '#3E7A56')
  set('--danger', p.danger || '#B4483F')
  set('--live', p.live || p.danger || '#B4483F')
  set('--overlay', p.overlay || 'rgba(18,16,14,.58)')
  set('--backdrop', p.backdrop || p.bg)
  try {
    const tc = document.querySelector('meta[name="theme-color"]')
    if (tc) tc.setAttribute('content', p.backdrop || p.bg)
  } catch { /* sin meta */ }
  set('--bubble-a-bg', p.bubbleA?.bg || p.surface)
  set('--bubble-a-ink', p.bubbleA?.ink || p.ink)
  set('--bubble-u-bg', p.bubbleU?.bg || p.primary)
  set('--bubble-u-ink', p.bubbleU?.ink || p.primaryInk || '#FFFFFF')
  set('--bubble-meta', p.bubbleA?.meta || p.muted)
  set('--font-ui', font.css)
  set('--font-scale', String(activeStyle.scale || 1))
  set('--nav-h', activeStyle.density === 'compact' ? '60px' : '70px')
  set('--bubble-radius', activeStyle.bubble === 'editorial' ? '8px' : '20px')
  ;(p.stages || []).forEach((c, i) => set(`--stage-${i}`, c))
  try { localStorage.setItem(THEME_KEY, activeTheme) } catch { /* sin almacenamiento */ }
}

function applyPalette(p) { if (p) { activePalette = p; paintTheme() } }
function applySkin(id, catalog = skinCatalog) {
  const p = catalog[id] || FALLBACK_SKINS[id]
  if (!p) return
  skinCatalog = catalog
  activeSkin = id
  activePalette = p
  try { localStorage.setItem(SKIN_KEY, id) } catch { /* sin almacenamiento */ }
  paintTheme()
}
function applyTheme(t) {
  const next = t === 'dark' ? (SKIN_DARK[activeSkin] || 'noche') : (SKIN_LIGHT[activeSkin] || 'editorial')
  applySkin(next)
}
function applyStyle(patch) {
  activeStyle = { ...activeStyle, ...patch }
  try { localStorage.setItem(STYLE_KEY, JSON.stringify(activeStyle)) } catch { /* sin almacenamiento */ }
  paintTheme()
}
paintTheme()

// Las muestras canónicas viven en el backend (/api/health → voiceSamples).
// Estas solo son respaldo si la API aún no responde.
const VOICE_SAMPLES = {
  clara: 'Hola, soy Clara. Cuéntame qué momento cambió tu forma de ver este tema.',
  mateo: '¡Vamos! Dame un ejemplo concreto, con números y fecha.',
  vega: 'Precisión: dime qué evidencia respalda esa afirmación.',
  sol: 'Cierra los ojos. ¿Qué olor y qué voz recuerdas de aquel día?',
}

function Avatar({ persona, size = 36 }) {
  const p = persona || DEFAULT_PERSONAS.clara
  return <div className="avatar" style={{ background: p.accent, width: size, height: size, fontSize: size * 0.42 }}>{p.avatar}</div>
}

const WIZARD_STEPS = [
  { icon: Mic, color: '#2F6F6A', title: 'Habla o escribe: la IA te escucha', body: 'Clara, Mateo, Vega o Sol te hacen una pregunta cada vez. Puedes contestar hablando o escribiendo, y la respuesta se convierte en material del libro. No hay formularios largos.', bullets: ['Toca el micrófono para hablar; si prefieres, escribe.', 'La transcripción queda a la vista y puedes corregirla.'] },
  { icon: ListChecks, color: '#B8863B', title: 'Tú marcas cuándo un tema está listo', body: 'La barra y el porcentaje son indicadores, no límites. Cuando sientas que ya contaste lo importante, pulsa el check de la etapa y seguimos con la siguiente.', bullets: ['Nada avanza sin tu confirmación.', 'Puedes volver a un tema cerrado cuando quieras.'] },
  { icon: BookOpen, color: '#58CC02', title: 'El libro se arma mientras hablas', body: 'En «Libro» ves capítulos, portada y archivos. Al final exportas PDF, PDF para KDP o EPUB; tú los subes a Amazon y declaras el uso de IA si corresponde.', bullets: ['La app no publica por ti: prepara los archivos.', 'Puedes ajustar formato y portada cuando el texto exista.'] },
]

function Wizard({ onFinish }) {
  const [step, setStep] = useState(0)
  const s = WIZARD_STEPS[step]
  const Icon = s.icon
  const finish = () => { try { localStorage.setItem('libroia-wizard-seen', '1') } catch { /* sin almacenamiento */ } onFinish() }
  return (
    <div className="wizard-backdrop" role="dialog" aria-modal="true" aria-label="Guía de LibroIA">
      <div className="wizard">
        <div className="wizard-top">
          <div className="wizard-brand"><Sparkles size={16} /> LibroIA · guía rápida</div>
          <button className="icon-btn" onClick={finish} title="Omitir guía"><X size={20} /></button>
        </div>
        <div className="wizard-hero" style={{ '--wc': s.color }}><span className="wizard-icon"><Icon size={34} /></span><span className="wizard-step">Paso {step + 1} de {WIZARD_STEPS.length}</span></div>
        <h2>{s.title}</h2>
        <p className="wizard-body">{s.body}</p>
        <ul className="wizard-list">{s.bullets.map((b, i) => <li key={i}><Check size={16} /> <span>{b}</span></li>)}</ul>
        <div className="wizard-dots">{WIZARD_STEPS.map((_, i) => <button key={i} className={i === step ? 'active' : ''} onClick={() => setStep(i)} aria-label={`Paso ${i + 1}`} />)}</div>
        <div className="wizard-actions">
          <button className="ghost-btn" onClick={finish}>Omitir guía</button>
          {step < WIZARD_STEPS.length - 1
            ? <button className="primary-btn" onClick={() => setStep((v) => v + 1)}>Siguiente <ArrowRight size={17} /></button>
            : <button className="primary-btn" onClick={finish}>Empezar a crear <Sparkles size={17} /></button>}
        </div>
      </div>
    </div>
  )
}

function Progress({ value, label, tone = '' }) {
  return (
    <div className="progress-wrap">
      <div className="progress-top"><span>{label || 'Progreso'}</span><strong>{value}%</strong></div>
      <div className="progress-track"><div className={`progress-fill ${tone}`} style={{ width: `${Math.max(0, Math.min(100, value))}%` }} /></div>
    </div>
  )
}

function LevelBadge({ level }) {
  const n = Math.max(1, Math.floor((level || 0) / 12) + 1)
  return <span className="level-badge"><Trophy size={13} /> Nivel {n}</span>
}

function AuthorProgress({ progress }) {
  if (!progress) return null
  const badges = (progress.badges || []).slice(-6).reverse()
  return (
    <section className="author-progress">
      <div className="section-head"><h2><Flame size={18} /> Tu constancia</h2><span>{progress.name || 'Novato'}</span></div>
      <div className="progress-hero">
        <div className="streak-box"><Flame size={22} /><strong>{progress.streak || 0}</strong><small>días seguidos</small></div>
        <div className="progress-meta">
          <div className="progress-top"><span>Nivel {progress.level} · {progress.name}</span><strong>{fmt(progress.xp)} XP</strong></div>
          <div className="progress-track"><div className="progress-fill" style={{ width: `${progress.progress || 0}%` }} /></div>
          <small>{progress.next ? `${fmt(Math.max(0, (progress.next_at || 0) - (progress.xp || 0)))} XP para ${progress.next}` : 'Nivel máximo alcanzado'}</small>
        </div>
      </div>
      <div className="week-dots">
        {(progress.week_days || []).map((on, i) => <span key={i} className={on ? 'on' : ''} title={on ? 'Día activo' : 'Sin actividad'}>{['L', 'M', 'X', 'J', 'V', 'S', 'D'][i]}</span>)}
        <small>{progress.weekly_sessions || 0} sesiones esta semana · mejor racha {progress.best_streak || 0}</small>
      </div>
      {badges.length > 0 && (
        <div className="badge-row">
          {badges.map((b) => <span key={`${b.scope}-${b.code}`} className="badge-chip" title={`${b.name}: ${b.desc}`}><i>{b.icon || '🏅'}</i>{b.name}</span>)}
        </div>
      )}
    </section>
  )
}

const VISUAL_KINDS = [
  { id: 'image', label: 'Ilustración', icon: ImageIcon },
  { id: 'chart', label: 'Gráfico', icon: BarChart3 },
  { id: 'data', label: 'Datos', icon: Gauge },
]

const visualUrl = (a) => a?.url || (a?.path ? `/api/files/${String(a.path).split(/[\\/]/).pop()}` : '')

function VisualCard({ asset, onDelete, compact = false }) {
  const url = visualUrl(asset)
  return (
    <div className={`visual-card ${compact ? 'compact' : ''}`}>
      {url && <img src={url} alt={asset.alt || asset.caption || 'Visual del capítulo'} />}
      <div className="visual-meta"><span>{asset.caption || 'Visual del capítulo'}</span><small>{asset.source === 'local' ? 'Datos reales del audio · uso comercial' : `IA · ${asset.model || 'generada'}`}</small></div>
      {onDelete && <button className="icon-btn tiny" onClick={() => onDelete(asset.id)} title="Quitar visual"><Trash2 size={14} /></button>}
    </div>
  )
}

function Home({ projects, onNew, onOpen, health, progress, onGuide }) {
  const last = projects[0]
  const configured = Object.values(health?.keys || {}).some(Boolean)
  return (
    <div className="screen home">
      <div className="hero">
        <div className="hero-glow" aria-hidden="true" />
        <div className="hero-badge"><Sparkles size={14} /> Tu idea, convertida en libro</div>
        <h1>¿Qué vamos a crear hoy?</h1>
        <p>Cada proyecto es una partida: hablas, el libro se arma solo y retomas exactamente donde lo dejaste.</p>
        <div className="hero-art" aria-hidden="true">
          <div className="fake-msg left">¿Cuál fue el momento exacto?</div>
          <div className="fake-msg right">En 2019, con mi primer cliente…</div>
          <div className="fake-book"><BookOpen size={30} /></div>
        </div>
      </div>

      {last && (
        <button className="continue-card" onClick={() => onOpen(last.id)}>
          <div className="continue-icon"><Play size={22} fill="currentColor" /></div>
          <div className="continue-text">
            <small>Seguir donde lo dejaste</small>
            <strong>{last.title}</strong>
            <span>{(last.checkpoint?.label) || 'Partida guardada'}</span>
          </div>
          <div className="continue-level"><LevelBadge level={last.build?.percent || last.level} /><b>{last.build?.percent || 0}%</b></div>
        </button>
      )}

      <section className="home-section">
        <div className="section-head"><h2><Library size={18} /> Tus partidas</h2><span>{projects.length} proyecto{projects.length === 1 ? '' : 's'}</span></div>
        <div className="kind-grid">
          {KINDS.map((k) => {
            const Icon = k.icon
            const disabled = k.id === 'research'
            return (
              <button key={k.id} className={`kind-card ${disabled ? 'disabled' : ''}`} style={{ '--k': k.color }} onClick={() => !disabled && onNew(k.id)} disabled={disabled}>
                <span className="kind-icon"><Icon size={24} /></span>
                <strong>{k.label}</strong><small>{k.desc}</small>
              </button>
            )
          })}
          <button className="kind-card" style={{ '--k': 'var(--accent)' }} onClick={onGuide}>
            <span className="kind-icon"><HelpCircle size={24} /></span>
            <strong>Guía rápida</strong><small>Cómo funciona en 1 minuto</small>
          </button>
        </div>
      </section>

      <div className="home-status">
        <span className={navigator.onLine ? 'status-dot ok' : 'status-dot'}><i />{navigator.onLine ? 'Network ON' : 'Network OFF'}</span>
      </div>
    </div>
  )
}

function NewProjectModal({ kind, health, onClose, onCreated, toast }) {
  const [title, setTitle] = useState(kind === 'article' ? 'Mi artículo' : 'Mi libro')
  const [hint, setHint] = useState('')
  const [authorMode, setAuthorMode] = useState('personal')
  const [authorName, setAuthorName] = useState('')
  const [persona, setPersona] = useState('clara')
  const [voiceFirst, setVoiceFirst] = useState(true)
  const [busy, setBusy] = useState(false)
  const [previewing, setPreviewing] = useState('')
  const personaList = health?.personas || Object.keys(DEFAULT_PERSONAS)

  const preview = async (key) => {
    setPersona(key)
    unlockPreviewAudio()
    setPreviewing(key)
    try {
      await playSample(key, health?.voiceSamples?.[key] || VOICE_SAMPLES[key] || VOICE_SAMPLES.clara, health?.voice_profile || '')
    } catch { toast('No se pudo reproducir la muestra', 'error') }
    finally { setPreviewing('') }
  }

  const submit = async () => {
    if (busy) return
    setBusy(true)
    try {
      const state = await post('/api/projects', {
        kind, title: title.trim() || 'Mi libro', hint: hint.trim(),
        palette: activeSkin || 'editorial', persona,
        author_mode: authorMode, author_name: authorName.trim(), voice_first: voiceFirst,
      })
      onCreated(state)
    } catch (e) { toast(e, 'error') } finally { setBusy(false) }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Nuevo proyecto">
      <div className="modal-sheet wide">
        <div className="modal-head"><div><small>Nueva partida</small><h2>{kind === 'article' ? 'Crear artículo' : 'Crear libro'}</h2></div><button className="icon-btn" onClick={onClose}><X size={20} /></button></div>

        <p className="modal-sub">Solo lo esencial para empezar. El formato, la portada y el tono se ajustan después, dentro del plan y del libro.</p>

        <div className="field"><span>Título provisional</span><input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Ej. Lo que aprendí emprendiendo" />{!title.trim() && <small className="field-hint">Ponle un título para empezar (puedes cambiarlo luego).</small>}</div>
        <div className="field"><span>Tu idea en una frase <em>opcional</em></span><textarea rows="2" value={hint} onChange={(e) => setHint(e.target.value)} placeholder="De qué va, para quién y qué promete" />
          <div className="idea-chips">
            {['Mi experiencia con…', 'Cómo aprendí a…', 'Lo que nadie te cuenta de…'].map((s) => (
              <button key={s} type="button" className="idea-chip" onClick={() => setHint(s)}>{s}</button>
            ))}
          </div>
        </div>

        <div className="field">
          <span>¿Cómo firmas? <em>va en portada, PDF y EPUB; puedes cambiarlo luego</em></span>
          <div className="author-grid compact">
            {AUTHOR_MODES.map((m) => {
              const Icon = m.icon
              return <button key={m.id} className={`author-card ${authorMode === m.id ? 'active' : ''}`} onClick={() => setAuthorMode(m.id)}><Icon size={16} /><strong>{m.label}</strong></button>
            })}
          </div>
          <input value={authorName} onChange={(e) => setAuthorName(e.target.value)} placeholder={authorMode === 'personal' ? 'Tu nombre (opcional)' : 'Escribe tu seudónimo o apodo'} />
        </div>

        <div className="field"><span>Quién te entrevista <em>toca una voz para elegirla y oírla</em></span>
          <div className="persona-grid">
            {personaList.map((k) => {
              const p = (health?.personaDetails || {})[k] || DEFAULT_PERSONAS[k] || { name: k, avatar: k[0]?.toUpperCase(), accent: 'var(--primary)' }
              return (
                <div key={k} className={`persona-card ${persona === k ? 'active' : ''}`} aria-pressed={persona === k}>
                  <button className="persona-select" onClick={() => preview(k)} aria-label={`Elegir a ${p.name} y escuchar su voz`}>
                    <Avatar persona={p} size={34} /><strong>{p.name}</strong>
                  </button>
                  <button className={`persona-play ${previewing === k ? 'busy' : ''}`} onClick={() => preview(k)} aria-label={`Escuchar y elegir a ${p.name}`}>
                    {previewing === k ? <RefreshCw size={14} /> : <Volume2 size={14} />}
                  </button>
                </div>
              )
            })}
          </div>
        </div>

        <div className="switch-row">
          <div><strong>Preguntas en audio</strong><small>Se reproducen solas. Respondes con voz y la IA contesta sin que des play.</small></div>
          <button role="switch" aria-checked={voiceFirst} className={`toggle ${voiceFirst ? 'on' : ''}`} onClick={() => setVoiceFirst((v) => !v)}><span /></button>
        </div>

        <div className="modal-actions"><button className="ghost-btn" onClick={onClose}>Cancelar</button><button className="primary-btn" onClick={submit} disabled={busy || !title.trim()}>{busy ? 'Creando…' : 'Empezar entrevista'} <ArrowRight size={17} /></button></div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Chat: WhatsApp propio, audio por defecto, respuesta automática
// ---------------------------------------------------------------------------

const spokenTurns = {}

const formatSeconds = (seconds) => {
  const raw = Number(seconds)
  const n = Math.max(0, Number.isFinite(raw) ? Math.round(raw) : 0)
  return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, '0')}`
}

function VoiceNote({ noteKey, url, duration = 0, playing, progress = 0, onToggle, onTime, onEnded, onSeek, rate = 1, onRate }) {
  const ref = useRef(null)
  const cbs = useRef({})
  cbs.current = { onTime, onEnded }
  useEffect(() => {
    const a = new Audio(url)
    ref.current = a
    const tick = () => cbs.current.onTime?.(noteKey, a.currentTime || 0)
    const done = () => cbs.current.onEnded?.(noteKey)
    a.addEventListener('timeupdate', tick)
    a.addEventListener('ended', done)
    return () => {
      a.pause()
      a.removeEventListener('timeupdate', tick)
      a.removeEventListener('ended', done)
      ref.current = null
    }
  }, [url, noteKey])
  useEffect(() => {
    const a = ref.current
    if (!a) return
    a.playbackRate = Number(rate) || 1
    if (playing) a.play().catch(() => {})
    else a.pause()
  }, [playing, rate])
  const rawTotal = Number(duration)
  const mediaTotal = Number(ref.current?.duration)
  const total = Number.isFinite(rawTotal) && rawTotal > 0 ? rawTotal
    : Number.isFinite(mediaTotal) && mediaTotal > 0 ? mediaTotal : 0
  const pct = total ? Math.min(100, (Number(progress) || 0) / total * 100) : 0
  const wave = useMemo(() => {
    let seed = 0
    const s = String(noteKey || url || 'x')
    for (let i = 0; i < s.length; i += 1) seed = (seed * 31 + s.charCodeAt(i)) >>> 0
    const n = 26
    const out = []
    for (let i = 0; i < n; i += 1) {
      seed = (seed * 1103515245 + 12345) >>> 0
      const r = (seed % 1000) / 1000
      const env = 0.45 + 0.55 * Math.sin(i * 0.55)
      out.push(Math.round(5 + r * 20 * env + 3))
    }
    return out
  }, [noteKey, url])
  const playedBars = Math.round((pct / 100) * wave.length)
  return (
    <div className={`voice-note ${playing ? 'playing' : ''}`}>
      <button className="voice-play" onClick={onToggle} title={playing ? 'Pausar nota de voz' : 'Escuchar nota de voz'} aria-label={playing ? 'Pausar nota de voz' : 'Escuchar nota de voz'}>
        {playing ? <Pause size={16} fill="currentColor" /> : <Play size={16} fill="currentColor" />}
      </button>
      <button className="voice-track" title="Avanzar en la nota" onClick={(e) => {
        const a = ref.current
        if (!a || !total) return
        const box = e.currentTarget.getBoundingClientRect()
        a.currentTime = Math.max(0, Math.min(1, (e.clientX - box.left) / box.width)) * total
        onTime?.(noteKey, a.currentTime)
      }}>
        <span className="vn-wave" aria-hidden="true">
          {wave.map((h, i) => <i key={i} className={i < playedBars ? 'on' : ''} style={{ height: `${h}px`, animationDelay: `${(i % 7) * 0.08}s` }} />)}
        </span>
      </button>
      <span className="voice-time">{formatSeconds((total - (Number(progress) || 0)) / (Number(rate) || 1))}</span>
      {onRate && (
        <button type="button" className="voice-rate" onClick={() => onRate(Number(rate) >= 2 ? 0.5 : Number(rate) === 0.5 ? 1 : Number(rate) === 1 ? 1.5 : 2)} title="Velocidad de reproducción" aria-label={`Velocidad de reproducción ${rate}x`}>{rate}×</button>
      )}
      <AudioLines size={13} className="voice-wave-icon" />
    </div>
  )
}

function Bubble({ turn, persona, onSpeak, speakingId, speaking, onCatchup, onVisual, visualBusy,
  voice, voicePlaying, voiceProgress, onVoiceToggle, onVoiceTime, onVoiceEnded, onVoiceSeek, voiceRate, onVoiceRate, onBodyClick }) {
  const isUser = turn.role === 'user'
  const p = persona || DEFAULT_PERSONAS.clara
  let meta = null
  try { meta = typeof turn.meta_json === 'string' ? JSON.parse(turn.meta_json) : turn.meta_json } catch { meta = null }
  const time = turn.created_at ? new Date(turn.created_at).toLocaleTimeString('es', { hour: '2-digit', minute: '2-digit' }) : ''
  const isQuestion = !!meta?.question || meta?.type === 'catchup'
  return (
    <div className={`bubble-row ${isUser ? 'user' : 'assistant'}`}>
      {!isUser && <Avatar persona={p} size={30} />}
      <div className="bubble-col">
        <div className="bubble">
          {isQuestion && !isUser && <span className="bubble-tag">{meta?.followup ? 'Seguimiento' : meta?.type === 'catchup' ? 'Ponerme al día' : 'Pregunta'}</span>}
          <p className={isUser && voice?.url ? 'voice-transcript' : ''} onClick={() => onBodyClick?.(turn)} title={!isUser ? (speaking ? 'Detener la voz' : 'Escuchar de nuevo') : undefined}>{turn.text}</p>
          {isUser && voice?.url && (
            <VoiceNote noteKey={turn.id} url={voice.url} duration={voice.duration}
              playing={!!voicePlaying} progress={voiceProgress || 0} rate={voiceRate || 1} onRate={onVoiceRate}
              onToggle={onVoiceToggle} onTime={onVoiceTime} onEnded={onVoiceEnded} onSeek={onVoiceSeek} />
          )}
          {meta?.chapters && (
            <div className="plan-card">
              <div className="plan-title"><ListChecks size={14} /> Estructura · {meta.chapters.length} capítulos</div>
              {meta.chapters.slice(0, 4).map((c) => <div className="plan-row" key={c.no}><b>{c.no}</b><span>{c.title}</span></div>)}
              {meta.chapters.length > 4 && <small>y {meta.chapters.length - 4} capítulos más…</small>}
            </div>
          )}
          {meta?.ideas?.length > 0 && (
            <div className="plan-card"><div className="plan-title"><Sparkles size={14} /> Ideas registradas</div>{meta.ideas.slice(0, 3).map((i, n) => <div className="plan-row" key={n}><b>{n + 1}</b><span>{typeof i === 'string' ? i : i.idea || i.text}</span></div>)}</div>
          )}
          {meta?.type === 'catchup' && (
            <div className="catchup-mini">
              <div><strong>Ideas</strong><ul>{(meta.ideas || []).slice(0, 3).map((i, n) => <li key={n}>{i}</li>)}</ul></div>
              <div><strong>Sigue por aquí</strong><p>{meta.next?.instruction || meta.next?.question || 'Continúa la entrevista'}</p></div>
            </div>
          )}
          <div className="bubble-foot">
            {!isUser && <button className="bubble-speak" onClick={() => onSpeak(turn.text, turn.id)} title="Escuchar otra vez" aria-label="Escuchar otra vez"><Volume2 size={13} /></button>}
            <span>{time}</span>{isUser && <CheckCheck size={14} />}
          </div>
        </div>
      </div>
    </div>
  )
}

function Chat({ state, onState, refresh, onBook, onEditPlan, toast, queued, setQueued, privacy }) {
  const [input, setInput] = useState('')
  const [drawer, setDrawer] = useState(false)
  const [recording, setRecording] = useState(false)
  const [speechActive, setSpeechActive] = useState(false)
  const [recordSeconds, setRecordSeconds] = useState(0)
  const [transcript, setTranscript] = useState('')
  const [busy, setBusy] = useState(false)
  const [speakingId, setSpeakingId] = useState(null)
  const [askMode, setAskMode] = useState(false)
  const [revMode, setRevMode] = useState(false)
  const [catchupBusy, setCatchupBusy] = useState(false)
  const [liveAvailable, setLiveAvailable] = useState(false)
  const [liveOn, setLiveOn] = useState(false)
  const [livePhase, setLivePhase] = useState('listening')
  const [returnDismissed, setReturnDismissed] = useState(false)
  const [levels, setLevels] = useState(Array(18).fill(8))
  const [pendingBuild, setPendingBuild] = useState(state.build || null)
  const [visualTurn, setVisualTurn] = useState(null)
  const [visualKind, setVisualKind] = useState('image')
  const [visualInstr, setVisualInstr] = useState('')
  const [visualBusy, setVisualBusy] = useState(false)
  const [handsFree, setHandsFree] = useState(false)
  const [menu, setMenu] = useState(false)
  const [attach, setAttach] = useState(false)
  const [voiceNoteMap, setVoiceNoteMap] = useState({})
  const [voicePlaying, setVoicePlaying] = useState('')
  const [voiceProgress, setVoiceProgress] = useState({})
  const [voiceRate, setVoiceRateState] = useState(() => {
    try { const v = Number(localStorage.getItem('libroia-voice-rate')); return [0.5, 1, 1.5, 2].includes(v) ? v : 1 } catch { return 1 }
  })
  const setVoiceRate = (rate) => {
    setVoiceRateState(rate)
    try { localStorage.setItem('libroia-voice-rate', String(rate)) } catch { /* sin almacenamiento */ }
  }
  const [atBottom, setAtBottom] = useState(true)
  const atBottomRef = useRef(true)
  const [recPaused, setRecPaused] = useState(false)
  const [canPause, setCanPause] = useState(false)
  const [showTip, setShowTip] = useState(() => {
    try { return localStorage.getItem('libroia-tip-chat') !== '1' } catch { return false }
  })
  const [slideCancel, setSlideCancel] = useState(false)
  // Transcripción ya enviada: permite corregir sin bloquear la entrevista.
  const [lastTranscript, setLastTranscript] = useState('')
  useEscape(!!(drawer || visualTurn || menu || attach), () => { setVisualTurn(null); setDrawer(false); setMenu(false); setAttach(false) })
  const recorderRef = useRef(null)
  // Reconocedor del propio móvil (Chrome/Android, Safari/iOS). Se usa solo
  // fuera de modo confidencial; en confidencial manda el STT de Groq/local.
  const speechRef = useRef(null)
  const speechTextRef = useRef('')
  const speechInterimRef = useRef('')
  const stopRequestedRef = useRef(false)
  const speechRestartsRef = useRef(0)
  const speechMeterRef = useRef(null)
  const privacyRef = useRef(privacy)
  privacyRef.current = privacy
  const recordingRef = useRef(false)
  const streamRef = useRef(null)
  const audioRef = useRef(null)
  const abortRef = useRef(null)
  const genRef = useRef(0)
  const unlockRef = useRef(null)
  const playChainRef = useRef(null)
  const scrollRef = useRef(null)
  const liveRef = useRef({ ws: null, ctx: null, playCtx: null, stream: null, analyser: null, raf: 0, nextTime: 0, recorder: null, recording: false, processing: false, silenceSince: 0, lastFrame: 0, chunks: [], muteUntil: 0, wake: null, onVis: null })
  const livePhaseRef = useRef('listening')
  const overlayRef = useRef(null)
  const exitTimer = useRef(0)
  const cancelRef = useRef(false)
  const releasePendingRef = useRef(false)
  const recordStartRef = useRef(null)
  const recordTimerRef = useRef(null)
  const micWatchRef = useRef(null)
  const handsFreeRef = useRef(false)
  const nextMicRef = useRef(null)
  const pendingNoteRef = useRef(null)
  const voiceUrlsRef = useRef([])
  const meterRef = useRef({ ctx: null, analyser: null, timer: null })
  const busyRef = useRef(false)
  const buildPollRef = useRef(false)
  const chatDoneRef = useRef('')
  const refreshRef = useRef(refresh)
  refreshRef.current = refresh

  const project = state.project
  const persona = (state.personas || {})[project.persona] || DEFAULT_PERSONAS[project.persona] || DEFAULT_PERSONAS.clara
  const stageName = (state.stages || DEFAULT_STAGES).find((s) => s.id === state.current?.stage)?.name || 'Entrevista'
  const voiceMode = project.question_mode === 'audio' && project.answer_mode === 'audio'

  const unlockAudio = () => {
    try {
      const AC = window.AudioContext || window.webkitAudioContext
      if (!AC) return
      if (!unlockRef.current) unlockRef.current = new AC()
      unlockRef.current.resume?.()
      const src = unlockRef.current.createBufferSource()
      src.buffer = unlockRef.current.createBuffer(1, 1, 22050)
      src.connect(unlockRef.current.destination)
      src.start(0)
    } catch { /* el navegador decidirá */ }
  }

  // Reproduce un clip del entrevistador por una cadena única de Web Audio:
  // ganancia fija (volumen estable entre modo normal y podcast) + compresor/
  // limitador (evita los 'estruendos' y picos). Si Web Audio no está
  // disponible, cae al reproductor nativo del elemento.
  const playClip = async (a) => {
    try {
      unlockAudio()
      const ctx = unlockRef.current
      if (ctx && !playChainRef.current) {
        const gain = ctx.createGain(); gain.gain.value = 0.9
        const comp = ctx.createDynamicsCompressor()
        comp.threshold.value = -18; comp.knee.value = 20; comp.ratio.value = 8
        comp.attack.value = 0.003; comp.release.value = 0.25
        gain.connect(comp); comp.connect(ctx.destination)
        playChainRef.current = { gain, comp }
      }
      if (ctx && playChainRef.current) {
        const src = ctx.createMediaElementSource(a)
        src.connect(playChainRef.current.gain)
        await a.play()
        return
      }
    } catch { /* cae al reproductor nativo */ }
    await a.play()
  }

  useEffect(() => {
    const once = () => { unlockAudio(); window.removeEventListener('pointerdown', once) }
    window.addEventListener('pointerdown', once)
    return () => window.removeEventListener('pointerdown', once)
  }, [])

  useEffect(() => { handsFreeRef.current = handsFree }, [handsFree])

  // Contador visible mientras se graba, como en una nota de voz de WhatsApp.
  useEffect(() => {
    if (!recording) { setRecordSeconds(0); return undefined }
    const started = Date.now()
    const timer = setInterval(() => setRecordSeconds(Math.floor((Date.now() - started) / 1000)), 250)
    return () => clearInterval(timer)
  }, [recording])

  useEffect(() => {
    let alive = true
    voiceNotes(project.id).then((rows) => {
      const map = {}
      rows.forEach((r) => {
        const url = URL.createObjectURL(r.blob)
        voiceUrlsRef.current.push(url)
        map[r.text] = { url, duration: r.duration || 0 }
      })
      if (alive) setVoiceNoteMap((old) => ({ ...map, ...old }))
    }).catch(() => {})
    return () => { alive = false }
  }, [project.id])

  useEffect(() => () => {
    clearTimeout(nextMicRef.current)
    clearTimeout(recordTimerRef.current)
    clearTimeout(micWatchRef.current)
    recordingRef.current = false
    const m = meterRef.current
    clearInterval(m.timer)
    try { m.analyser?.disconnect() } catch { /* ya cerrado */ }
    try { m.ctx?.close() } catch { /* ya cerrado */ }
    voiceUrlsRef.current.forEach((u) => { try { URL.revokeObjectURL(u) } catch { /* ya liberado */ } })
  }, [])

  useEffect(() => {
    if (atBottomRef.current) scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' })
  }, [state.turns?.length, busy])

  const onMessagesScroll = (e) => {
    const el = e.currentTarget
    const near = el.scrollHeight - el.scrollTop - el.clientHeight < 90
    atBottomRef.current = near
    setAtBottom(near)
  }

  const scrollToBottom = () => {
    atBottomRef.current = true
    setAtBottom(true)
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' })
  }

  useEffect(() => {
    const turns = state.turns || []
    const intro = turns.find((t) => {
      if (t.role !== 'assistant') return false
      try {
        const m = typeof t.meta_json === 'string' ? JSON.parse(t.meta_json) : t.meta_json
        return m?.type === 'discovery_intro'
      } catch { return false }
    })
    // En un libro nuevo (sin respuestas del autor), la presentación se escucha
    // antes que la primera pregunta.
    const hasUser = turns.some((t) => t.role === 'user')
    if (intro && !hasUser && spokenTurns[project.id] !== intro.id) {
      if (voiceMode && !liveRef.current.ws) speak(intro.text, intro.id, true)
      else spokenTurns[project.id] = intro.id
      return
    }
    const last = [...turns].reverse().find((t) => t.role === 'assistant')
    if (!last || spokenTurns[project.id] === last.id) return
    if (voiceMode && !liveRef.current.ws) speak(last.text, last.id, true)
    else spokenTurns[project.id] = last.id
  }, [state.turns?.length, project.id, voiceMode])

  useEffect(() => { setReturnDismissed(false) }, [project.id])

  // spokenTurns es global para no repetir una pregunta ya oída; poda los
  // proyectos viejos para que no crezca sin límite en sesiones largas.
  useEffect(() => {
    const keys = Object.keys(spokenTurns)
    if (keys.length > 12) keys.slice(0, keys.length - 12).forEach((k) => { delete spokenTurns[k] })
  }, [project.id, state.turns?.length])

  useEffect(() => {
    let alive = true
    let timer = null
    const poll = async () => {
      // Un solo sondeo a la vez y nunca mientras se espera una respuesta: en
      // móvil ese refresco competía con /answer y encarecía la conversación.
      if (buildPollRef.current || document.hidden || busyRef.current) return
      buildPollRef.current = true
      try {
        const b = await get(`/api/projects/${project.id}/build`)
        if (!alive) return
        setPendingBuild((old) => (JSON.stringify(old) === JSON.stringify(b) ? old : b))
        const last = b.jobs?.[b.jobs.length - 1]
        const sig = `${project.id}:${last?.id || ''}:${last?.status || ''}:${b.status}`
        if (last?.status === 'done' && b.status === 'idle' && sig !== chatDoneRef.current) {
          // Solo un refresco por build terminado; antes se repetía cada tick
          // y traía tres peticiones más (proyecto, proyectos y progreso).
          chatDoneRef.current = sig
          buildPollRef.current = false
          await refreshRef.current()
          return
        }
      } catch (e) {
        // Si el proyecto ya no existe (borrado), se deja de sondear para no
        // inundar la consola y el túnel con 404.
        if (e?.status === 404) { alive = false; if (timer) clearInterval(timer); return }
      } finally { buildPollRef.current = false }
    }
    poll()
    timer = setInterval(poll, 1400)
    return () => { alive = false; if (timer) clearInterval(timer) }
  }, [project.id])

  const stopAudio = () => {
    genRef.current += 1
    clearTimeout(nextMicRef.current)
    try { abortRef.current?.abort() } catch { /* ya abortada */ }
    try { if (audioRef.current) { audioRef.current.pause(); URL.revokeObjectURL(audioRef.current.src) } } catch { /* ya cerrada */ }
    audioRef.current = null
    setSpeakingId(null)
    if ('speechSynthesis' in window) window.speechSynthesis.cancel()
    const l = liveRef.current
    if (l.playCtx) { try { l.playCtx.close() } catch { /* ya cerrado */ } l.playCtx = null }
    // Al cortar el audio, el micrófono vuelve a estar activo (por si un speak
    // anterior lo había silenciado para evitar el modo manos libres).
    setLiveMicEnabled(true)
  }

  // En un manos libres (Bluetooth HFP) el navegador abre un enlace bidireccional
  // de baja calidad y aplica cancelación de eco a lo que suena por el altavoz:
  // la voz del entrevistador se oye corrupta y baja de volumen. Silenciar la
  // pista del micrófono mientras habla el entrevistador libera ese enlace y el
  // TTS vuelve a sonar por el altavoz en alta calidad. Se reactiva al terminar.
  const setLiveMicEnabled = (on) => {
    const l = liveRef.current
    try { (l.stream?.getAudioTracks?.() || []).forEach((t) => { t.enabled = on }) } catch { /* sin pista */ }
  }

  useEffect(() => () => {
    stopAudio()
    streamRef.current?.getTracks().forEach((t) => t.stop())
    try { liveRef.current.ws?.close() } catch { /* ya cerrado */ }
  }, [])
  useEffect(() => { get('/api/live/status').then((r) => setLiveAvailable(!!r.available)).catch(() => {}) }, [])

  const speak = async (text, turnId = null, auto = false) => {
    if (!text) return
    stopAudio()
    const gen = genRef.current
    const markSpoken = () => { if (turnId) spokenTurns[project.id] = turnId }
    const finish = () => {
      if (genRef.current !== gen) return
      setSpeakingId(null)
      if (liveOn) {
        // El entrevistador terminó: reactivar el micrófono (pista silenciada
        // durante el habla para no corromper el audio en manos libres).
        setLiveMicEnabled(true)
        livePhaseRef.current = 'listening'
        setLivePhase('listening')
        liveRef.current.muteUntil = performance.now() + 800
      }
      // Manos libres: en cuanto termina la pregunta, vuelve a escuchar al autor.
      if (auto && handsFreeRef.current && voiceMode && !liveRef.current.ws && !busyRef.current) {
        clearTimeout(nextMicRef.current)
        nextMicRef.current = setTimeout(() => startRecording(), 350)
      }
    }
    setSpeakingId(turnId || 'manual')
    if (liveOn) {
      // Silenciar la pista del micrófono mientras suena el entrevistador.
      setLiveMicEnabled(false)
      livePhaseRef.current = 'speaking'
      setLivePhase('speaking')
    }
    const ctrl = new AbortController()
    abortRef.current = ctrl
    const queue = []
    let next = 0
    let current = null
    let reader = null
    let playing = false
    let ended = false
    const done = () => {
      if (ended) return
      ended = true
      markSpoken()
      finish()
    }
    const playReady = () => {
      if (genRef.current !== gen || current) return
      queue.sort((a, b) => a.i - b.i)
      while (queue.length && queue[0].i === next) {
        const item = queue.shift()
        next += 1
        if (!item.audio) continue
        const bytes = Uint8Array.from(atob(item.audio), (c) => c.charCodeAt(0))
        const a = new Audio(URL.createObjectURL(new Blob([bytes], { type: item.mime || 'audio/mpeg' })))
        audioRef.current = a
        current = a
        playing = true
        a.onended = a.onerror = () => {
          try { URL.revokeObjectURL(a.src) } catch { /* ya liberada */ }
          current = null
          if (genRef.current !== gen) return
          if (queue.length) playReady()
          else done()
        }
        playClip(a).catch(() => done())
        return
      }
    }
    try {
      const res = await fetch('/api/tts/stream', {
        method: 'POST', signal: ctrl.signal,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, persona: project.persona }),
      })
      if (genRef.current !== gen) return
      if (!res.ok || !res.body) throw new Error('stream no disponible')
      reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buf = ''
      while (true) {
        const { value, done: streamDone } = await reader.read()
        if (streamDone) break
        buf += decoder.decode(value, { stream: true })
        let nl = buf.indexOf('\n')
        while (nl >= 0) {
          const line = buf.slice(0, nl).trim()
          buf = buf.slice(nl + 1)
          if (line) {
            try {
              const item = JSON.parse(line)
              if (item.audio) queue.push(item)
            } catch { /* línea partida: se completa con el siguiente chunk */ }
          }
          nl = buf.indexOf('\n')
        }
        if (!current) playReady()
      }
      if (genRef.current !== gen) return
      if (!playing) throw new Error('stream vacío')
      return
    } catch { /* cae al MP3 completo y luego a la voz del sistema */ }
    if (genRef.current !== gen) return
    if (playing) {
      // El stream se cortó a mitad: agota lo que ya llegó en lugar de reiniciar.
      try { await reader?.cancel() } catch { /* ya cerrado */ }
      if (current) return
      if (queue.length) { playReady(); return }
      done()
      return
    }
    try {
      const res = await fetch('/api/tts', {
        method: 'POST', signal: ctrl.signal,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, persona: project.persona }),
      })
      if (genRef.current !== gen) return
      if (res.ok) {
        const a = new Audio(URL.createObjectURL(await res.blob()))
        if (genRef.current !== gen) return
        audioRef.current = a
        playing = true
        a.onended = a.onerror = done
        await playClip(a)
        return
      }
    } catch { /* cae a voz del sistema */ }
    if (genRef.current !== gen) return
    if ('speechSynthesis' in window) {
      const u = new SpeechSynthesisUtterance(text)
      u.lang = 'es-MX'
      u.rate = PERSONA_RATE[project.persona] ?? 0.96
      u.pitch = project.persona === 'vega' ? 0.85 : project.persona === 'sol' ? 1.15 : 1
      const v = window.speechSynthesis.getVoices().find((x) => x.lang.toLowerCase().startsWith('es'))
      if (v) u.voice = v
      u.onend = u.onerror = done
      window.speechSynthesis.speak(u)
      playing = true
    } else done()
  }

  const submitText = async (text, viaAudio = false) => {
    const clean = String(text || '').trim()
    if (!clean || busy || busyRef.current) return
    unlockAudio()
    setBusy(true); busyRef.current = true
    if (viaAudio) {
      const cmd = clean.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
      try {
        if (/^(guardar|guarda|graba)( la)? partida/.test(cmd)) {
          await post(`/api/projects/${project.id}/checkpoint`); await refresh(); toast('Partida guardada', 'ok'); return
        }
        if (/^(ponerme al dia|resumir|resumen)/.test(cmd)) {
          await catchup(); return
        }
        if (/^(abrir|ir al) libro/.test(cmd)) { onBook(); toast('Abriendo el libro', 'ok'); return }
        if (/^(siguiente|sigue|continua|continuar|ya esta|listo)( tema| por favor)?[.!?]*$/.test(cmd)) {
          await check(); return
        }
        if (/^(repite|repetir|otra vez)/.test(cmd)) {
          const last = [...(state.turns || [])].reverse().find((t) => t.role === 'assistant')
          if (last) speak(last.text, last.id, handsFreeRef.current)
          return
        }
        if (/^(cambiar a|modo) texto/.test(cmd)) { await setBothModes('text'); toast('Modo texto activado', 'ok'); return }
        if (/^(cambiar a|modo) voz/.test(cmd)) { await setBothModes('audio'); toast('Modo voz activado', 'ok'); return }
        if (/^(cambiar a|modo) manos libres/.test(cmd)) { setHandsFree(true); toast('Manos libres activado', 'ok'); return }
        if (/^(salir de|apagar|desactivar) manos libres/.test(cmd)) { setHandsFree(false); toast('Manos libres desactivado', 'ok'); return }
      } catch (e) { toast(e, 'error'); return }
      finally { setBusy(false); busyRef.current = false }
    }
    const canQueue = !askMode && !revMode && !!state.current
    const body = canQueue ? {
      topic_id: state.current.id, text: clean, via_audio: viaAudio,
      local_day: new Date().toISOString(), op_id: newOpId(),
      mode: 'chat', hands_free: handsFreeRef.current,
    } : null
    try {
      let r
      if (askMode) r = await post(`/api/projects/${project.id}/ask`, { question: clean })
      else if (revMode) r = await post(`/api/projects/${project.id}/revise`, { text: clean, topic_id: state.current?.id })
      else if (state.current) r = await post(`/api/projects/${project.id}/answer`, body, { opId: body.op_id })
      else { toast('Abre un libro o pregunta a la app', 'error'); return }
      setInput(''); setAskMode(false); setRevMode(false)
      if (r?.turns && onState) {
        // La respuesta ya trae el estado: evitamos una segunda petición completa.
        if (r.tts_turn_id) spokenTurns[project.id] = r.tts_turn_id
        onState(r)
        saveState(project.id, r).catch(() => {})
        if (viaAudio && pendingNoteRef.current) {
          const lastUser = [...r.turns].reverse().find((t) => t.role === 'user')
          if (lastUser && pendingNoteRef.current?.url) {
            const note = pendingNoteRef.current
            const entry = { url: note.url, duration: note.duration }
            setVoiceNoteMap((old) => ({ ...old, [lastUser.id]: entry, [lastUser.text]: entry }))
            saveVoiceNote(project.id, lastUser.text, note.blob, note.duration).catch(() => {})
          }
          pendingNoteRef.current = null
        }
        if (r.tts_text && (voiceMode || liveOn) && !liveRef.current.ws) speak(r.tts_text, r.tts_turn_id, true)
      } else await refresh()
      const gained = r?.progress_delta?.badges || []
      if (gained.length) toast(`Insignia · ${gained.map((b) => b.name).join(', ')}`, 'ok')
    } catch (e) {
      if (canQueue && (e.offline || !navigator.onLine)) {
        await queueOp({ op_id: body.op_id, path: `/api/projects/${project.id}/answer`,
          body, created_at: new Date().toISOString() })
        setQueued(await countOps())
        setInput('')
        toast('Guardado en el móvil · se enviará al volver la conexión', 'ok')
      } else toast(e, 'error')
    } finally { setBusy(false); busyRef.current = false }
  }

  // La transcripción se envía sola. Si el reconocedor se equivoca, el autor
  // puede tocar «Editar» y mandar la corrección sin perder el turno.
  const editTranscript = () => {
    if (!lastTranscript) return
    setInput(lastTranscript)
    setLastTranscript('')
    toast('Texto en el campo: corrígelo y envíalo', 'ok')
  }

  const send = () => submitText(input)

  const check = async (id = state.current?.id) => {
    if (!id) return
        try { await post(`/api/projects/${project.id}/check`, { topic_id: id }); await refresh(); setDrawer(false); toast('Tema concluido ✓ · puedes reabrirlo', 'ok', { label: 'Deshacer', run: () => post(`/api/projects/${project.id}/reopen`, { topic_id: id }).then(refresh).catch((e) => toast(e, 'error')) }) }
    catch (e) { toast(e, 'error') }
  }
  const reopen = async (id) => {
    try { await post(`/api/projects/${project.id}/reopen`, { topic_id: id }); await refresh(); setDrawer(false) }
    catch (e) { toast(e, 'error') }
  }

  const noteDuration = (url) => new Promise((resolve) => {
    // WebM puede reportar Infinity en loadedmetadata; esperamos durationchange
    // y nunca dejamos una duración infinita/NaN en la nota de voz.
    const a = new Audio(url)
    let done = false
    const finish = (d) => {
      if (done) return
      done = true
      clearTimeout(timer)
      const seconds = Number(d)
      resolve(Number.isFinite(seconds) && seconds > 0 ? seconds : 0)
    }
    const read = () => {
      const d = Number(a.duration)
      if (Number.isFinite(d) && d > 0) finish(d)
    }
    a.preload = 'metadata'
    a.onloadedmetadata = read
    a.ondurationchange = read
    a.onerror = () => finish(0)
    const timer = setTimeout(() => finish(0), 2500)
    a.src = url
  })

  const clearMicWatch = () => { clearTimeout(micWatchRef.current); micWatchRef.current = null }

  const releaseMic = () => {
    clearTimeout(recordTimerRef.current)
    clearMicWatch()
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
    if (speechRef.current) {
      try { speechRef.current.abort() } catch { /* ya cerrado */ }
      speechRef.current = null
    }
    const m = meterRef.current
    clearInterval(m.timer)
    try { m.analyser?.disconnect() } catch { /* ya cerrado */ }
    try { m.ctx?.close() } catch { /* ya cerrado */ }
    meterRef.current = { ctx: null, analyser: null, timer: null }
    if (speechMeterRef.current) { clearInterval(speechMeterRef.current); speechMeterRef.current = null }
    setSpeechActive(false)
    setLevels(Array(18).fill(8))
    setRecording(false)
    setCanPause(false)
    setRecPaused(false)
    stopRequestedRef.current = false
    recordingRef.current = false
  }

  // Audio-first: ni play ni Enviar ni cuadro de confirmación. Si el texto
  // salió mal, el propio transcript deja un botón «Editar» sin perder el turno.
  const sendTranscript = async (text, note = null) => {
    const clean = String(text || '').trim()
    if (!clean) { toast('No se entendió lo que dijiste; inténtalo otra vez', 'error'); return }
    pendingNoteRef.current = note
    setLastTranscript(clean)
    setTranscript(`Transcripción: ${clean.slice(0, 140)}`)
    await submitText(clean, true)
  }

  const armMicWatch = () => {
    clearMicWatch()
    micWatchRef.current = null
  }

  const stopSpeechMeter = () => {
    if (speechMeterRef.current) { clearInterval(speechMeterRef.current); speechMeterRef.current = null }
    setSpeechActive(false)
  }

  // Dictado del teléfono con sesión continua: el motor puede detenerse solo
  // (silencio, fin de frase), así que se reabre sin cortar la grabación. Solo
  // se envía cuando el autor pulsa el cuadrado, como en una nota de voz.
  const startDeviceSpeech = (resume = false) => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SR) { startMediaRecording(); return }
    let rec
    try { rec = new SR() } catch { startMediaRecording(); return }
    rec.lang = 'es-MX'
    rec.continuous = true
    rec.interimResults = true
    rec.maxAlternatives = 1
    speechRef.current = rec
    if (!resume) {
      speechTextRef.current = ''
      speechInterimRef.current = ''
      speechRestartsRef.current = 0
      setSpeechActive(true)
      setTranscript('Escuchando… toca el cuadrado para enviar')
      if (speechMeterRef.current) clearInterval(speechMeterRef.current)
      let phase = 0
      speechMeterRef.current = setInterval(() => {
        phase += 0.5
        setLevels(Array.from({ length: 18 }, (_, i) => {
          const wave = Math.sin(phase + i * 0.55) * 0.5 + 0.5
          return Math.round(8 + wave * 22)
        }))
      }, 110)
    }
    rec.onstart = () => { clearMicWatch(); setSpeechActive(true) }
    rec.onresult = (ev) => {
      let finalText = speechTextRef.current
      let interim = ''
      for (let i = ev.resultIndex; i < ev.results.length; i += 1) {
        const res = ev.results[i]
        const txt = res[0]?.transcript || ''
        if (res.isFinal) finalText += txt
        else interim += txt
      }
      speechTextRef.current = finalText
      speechInterimRef.current = interim
      const live = `${finalText} ${interim}`.trim()
      if (live) setTranscript(live.length > 140 ? `…${live.slice(-140)}` : live)
    }
    rec.onerror = (ev) => {
      if (ev.error === 'aborted' || ev.error === 'no-speech') return
      if (ev.error === 'not-allowed' || ev.error === 'service-not-allowed') {
        speechRef.current = null
        stopSpeechMeter()
        releaseMic()
        toast('Permite el micrófono para dictar o escribe tu respuesta', 'error')
        return
      }
      // Fallo de red o del servicio: si ya hay texto se conserva; si no, se
      // graba el audio completo y se transcribe en el servidor.
      if (!speechTextRef.current.trim() && !speechInterimRef.current.trim()) {
        speechRef.current = null
        stopSpeechMeter()
        toast('Dictado del móvil no disponible; uso el respaldo', 'ok')
        startMediaRecording()
      }
    }
    rec.onend = () => {
      if (speechRef.current !== rec) return
      speechRef.current = null
      if (cancelRef.current) {
        stopSpeechMeter(); releaseMic(); setSlideCancel(false); setTranscript(''); toast('Dictado cancelado', 'ok'); return
      }
      if (stopRequestedRef.current || !recordingRef.current) {
        const text = `${speechTextRef.current} ${speechInterimRef.current}`.trim()
        speechTextRef.current = ''
        speechInterimRef.current = ''
        stopSpeechMeter()
        releaseMic()
        stopRequestedRef.current = false
        if (!text) { setTranscript(''); toast('No se entendió lo que dijiste; inténtalo otra vez', 'error'); return }
        sendTranscript(text).catch((e) => toast(e, 'error'))
        return
      }
      // Se detuvo solo: se reabre la escucha sin perder lo ya dictado.
      if (speechRestartsRef.current < 40) {
        speechRestartsRef.current += 1
        setTimeout(() => {
          if (recordingRef.current && !stopRequestedRef.current && !speechRef.current) startDeviceSpeech(true)
        }, 120)
      } else {
        const text = `${speechTextRef.current} ${speechInterimRef.current}`.trim()
        stopSpeechMeter(); releaseMic()
        if (text) sendTranscript(text).catch((e) => toast(e, 'error'))
        else { setTranscript(''); toast('No se entendió lo que dijiste; inténtalo otra vez', 'error') }
      }
    }
    try { rec.start() } catch { startMediaRecording() }
    armMicWatch()
    if (releasePendingRef.current) releasePendingRef.current = false
  }

  // Respaldo: grabación completa (un solo bloque webm) + STT de Groq/Gemini.
  // Se usa en modo confidencial o si el reconocedor del navegador falla.
  const startMediaRecording = async () => {
    stopSpeechMeter()
    armMicWatch()
    try {
      if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
        throw new Error('Este navegador no permite grabar audio')
      }
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      if (!recordingRef.current) { stream.getTracks().forEach((t) => t.stop()); return }
      streamRef.current = stream
      const AC = window.AudioContext || window.webkitAudioContext
      if (AC) {
        const ctx = new AC()
        const src = ctx.createMediaStreamSource(stream)
        const analyser = ctx.createAnalyser()
        analyser.fftSize = 256
        src.connect(analyser)
        meterRef.current = { ctx, analyser, timer: null }
        meterRef.current.timer = setInterval(() => {
          const data = new Uint8Array(analyser.frequencyBinCount)
          analyser.getByteTimeDomainData(data)
          let sum = 0
          for (let i = 0; i < data.length; i += 1) { const v = (data[i] - 128) / 128; sum += v * v }
          const rms = Math.sqrt(sum / data.length)
          setLevels(Array.from({ length: 18 }, (_, i) => Math.max(
            6, Math.min(34, 7 + rms * 70 * (0.7 + Math.sin(i * 0.9) * 0.3)),
          )))
        }, 120)
      }
      const mime = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
        ? 'audio/webm;codecs=opus' : ''
      const opts = mime ? { mimeType: mime, audioBitsPerSecond: 128000 } : {}
      const rec = new MediaRecorder(stream, opts)
      const chunks = []
      rec.ondataavailable = (ev) => ev.data.size && chunks.push(ev.data)
      rec.onstop = async () => {
        clearTimeout(recordTimerRef.current)
        stream.getTracks().forEach((t) => t.stop())
        streamRef.current = null
        recordingRef.current = false
        const m = meterRef.current
        clearInterval(m.timer)
        try { m.analyser?.disconnect() } catch { /* ya cerrado */ }
        try { m.ctx?.close() } catch { /* ya cerrado */ }
        meterRef.current = { ctx: null, analyser: null, timer: null }
        setRecording(false)
        setLevels(Array(18).fill(8))
        stopSpeechMeter()
        stopRequestedRef.current = false
        speechTextRef.current = ''
        speechInterimRef.current = ''
        if (cancelRef.current) { setSlideCancel(false); setTranscript(''); toast('Grabación cancelada', 'ok'); return }
        const blob = new Blob(chunks, { type: rec.mimeType || 'audio/webm' })
        if (blob.size < 1000) { setTranscript(''); toast('No se capturó audio; vuelve a tocar', 'error'); return }
        const url = URL.createObjectURL(blob)
        voiceUrlsRef.current.push(url)
        const duration = await noteDuration(url)
        const note = { url, blob, duration }
        try {
          if (revMode) {
            const fd = new FormData()
            fd.append('audio', blob, 'correccion.webm')
            const r = await api(`/api/projects/${project.id}/revise_audio`, { method: 'POST', body: fd })
            if (r?.turns && onState) {
              onState(r)
              saveState(project.id, r).catch(() => {})
            } else await refreshRef.current()
            setRevMode(false)
            toast('Corrección añadida con tus palabras', 'ok')
          } else {
            const fd = new FormData()
            fd.append('project_id', project.id)
            fd.append('audio', blob, 'respuesta.webm')
            const r = await api('/api/stt', { method: 'POST', body: fd })
            await sendTranscript(r.text, note)
          }
        } catch (e) { toast(e, 'error') }
      }
      recorderRef.current = rec
      rec.onpause = () => setRecPaused(true)
      rec.onresume = () => setRecPaused(false)
      setCanPause(true)
      // Sin timeslice: un webm íntegro, también válido para Gemini.
      rec.start()
      clearMicWatch()
      setTranscript('Grabando… suelta el dedo para enviar · arrastra para cancelar')
    } catch (err) {
      recordingRef.current = false
      setRecording(false)
      setTranscript('')
      const name = err?.name || ''
      toast(name === 'NotAllowedError' ? 'Permite el micrófono en los permisos del sitio y vuelve a tocar'
        : name === 'NotFoundError' ? 'No encontramos un micrófono en este dispositivo'
        : name === 'NotReadableError' ? 'Otra app está usando el micrófono; ciérrala y vuelve a tocar'
        : 'No se pudo abrir el micrófono; vuelve a tocar', 'error')
    }
  }

  const startRecording = async () => {
    // Segundo toque, o manos libres duplicado: detenemos y enviamos.
    if (recordingRef.current) { endRecording(); return }
    if (busyRef.current) { toast('Espera a que termine la respuesta', 'ok'); return }
    // Si el entrevistador sigue hablando, se calla al tomar el micrófono: si no,
    // la transcripción captura su propia voz por el altavoz.
    if (speakingId || audioRef.current) stopAudio()
    recordingRef.current = true
    releasePendingRef.current = false
    cancelRef.current = false
    stopRequestedRef.current = false
    speechRestartsRef.current = 0
    speechTextRef.current = ''
    speechInterimRef.current = ''
    setSlideCancel(false)
    clearTimeout(recordTimerRef.current)
    unlockAudio()
    // Respuesta visual inmediata: el botón se pone rojo antes de pedir permiso.
    setRecording(true)
    setTranscript('Preparando el micrófono…')
    armMicWatch()
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition
    if (SR && !privacyRef.current) { startDeviceSpeech(); return }
    await startMediaRecording()
  }

  const stopRecording = () => {
    stopRequestedRef.current = true
    if (speechRef.current) { try { speechRef.current.stop() } catch { /* ya detenido */ }; return }
    const rec = recorderRef.current
    if (rec && (rec.state === 'recording' || rec.state === 'paused')) {
      try { rec.stop() } catch { /* ya detenido */ }
      return
    }
    // Puede caer entre dos reinicios del dictado: se cierra con lo ya dicho.
    if (!rec) {
      const text = `${speechTextRef.current} ${speechInterimRef.current}`.trim()
      speechTextRef.current = ''
      speechInterimRef.current = ''
      stopSpeechMeter()
      releaseMic()
      if (text) sendTranscript(text).catch((e) => toast(e, 'error'))
      else { setTranscript(''); toast('No se entendió lo que dijiste; inténtalo otra vez', 'error') }
    }
  }
  const moveRecording = (e) => {
    if (!recordingRef.current || !recordStartRef.current) return
    const dy = Math.abs((e.clientY || 0) - recordStartRef.current.y)
    const dx = Math.abs((e.clientX || 0) - recordStartRef.current.x)
    if (dy > 70 || dx > 110) {
      cancelRef.current = true
      setSlideCancel(true)
      stopRecording()
    }
  }
  const endRecording = (e) => {
    if (!recordingRef.current) return
    try { e?.currentTarget?.releasePointerCapture?.(e.pointerId) } catch { /* ya liberado */ }
    recordStartRef.current = null
    // Si el micrófono aún se está abriendo, lo cerramos en cuanto esté listo.
    if (speechRef.current || recorderRef.current?.state === 'recording' || recorderRef.current?.state === 'paused') stopRecording()
    else releasePendingRef.current = true
  }

  const setMode = async (field, value) => {
    try { await post(`/api/projects/${project.id}/settings`, { [field]: value }); await refresh() } catch (e) { toast(e, 'error') }
  }
  const setBothModes = async (value) => {
    unlockAudio()
    try {
      await post(`/api/projects/${project.id}/settings`, { question_mode: value, answer_mode: value })
      await refresh()
      toast(value === 'audio' ? 'VOZ activada · te hablo y te escucho' : 'Texto sin audio activado', 'ok')
    } catch (e) { toast(e, 'error') }
  }
  const toggleVoice = () => setBothModes(voiceMode ? 'text' : 'audio')

  const catchup = async (chapterNo = null) => {
    setCatchupBusy(true)
    try {
      const r = await post(`/api/projects/${project.id}/catchup`, { chapter_no: chapterNo })
      await refresh()
      const gained = r?.progress_delta?.badges || []
      toast(gained.length ? `Insignia · ${gained.map((b) => b.name).join(', ')}` : (chapterNo ? `Puesto al día · capítulo ${chapterNo}` : 'Te pongo al día'), 'ok')
    } catch (e) { toast(e, 'error') } finally { setCatchupBusy(false) }
  }

  const openVisual = (turn) => {
    setVisualTurn(turn)
    setVisualInstr('')
    setVisualKind('image')
  }
  const makeVisual = async () => {
    if (!visualTurn) return
    setVisualBusy(true)
    try {
      const r = await post(`/api/projects/${project.id}/visual`, {
        instruction: visualInstr.trim() || VISUAL_KINDS.find((k) => k.id === visualKind)?.label,
        kind: visualKind,
        chapter_no: state.current?.chapter_no || 1,
      })
      await refresh()
      setVisualTurn(null)
      toast(r.badge ? `Insignia · ${r.badge.name}` : (r.fallback ? 'Visual con datos reales de tu audio' : 'Visual de la IA añadido'), 'ok')
    } catch (e) { toast(e, 'error') } finally { setVisualBusy(false) }
  }
  const removeVisual = async (id) => {
    try { await del(`/api/projects/${project.id}/visual/${id}`); await refresh(); toast('Visual quitado', 'ok') }
    catch (e) { toast(e, 'error') }
  }
  const chapterVisuals = (state.chapter_assets || []).filter((a) => Number(a.chapter_no) === Number(state.current?.chapter_no || 1))
  const lastAssistant = [...(state.turns || [])].reverse().find((t) => t.role === 'assistant')
  const menuRun = (fn) => () => { setMenu(false); fn() }
  const clearSpecialModes = () => { setAskMode(false); setRevMode(false) }

  const stopLive = () => {
    const l = liveRef.current
    clearTimeout(l.thinkTimer)
    try { if (l.recorder && l.recorder.state !== 'inactive') l.recorder.stop() } catch { /* ya cerrado */ }
    l.stream?.getTracks().forEach((t) => t.stop())
    if (l.raf) cancelAnimationFrame(l.raf)
    try { l.analyser?.disconnect() } catch { /* ya cerrado */ }
    try { l.ctx?.close() } catch { /* ya cerrado */ }
    if (l.onVis) document.removeEventListener('visibilitychange', l.onVis)
    try { l.wake?.release() } catch { /* ya liberado */ }
    liveRef.current = { ctx: null, stream: null, analyser: null, raf: 0, recorder: null, recording: false, processing: false, silenceSince: 0, lastFrame: 0, chunks: [], muteUntil: 0, wake: null, onVis: null }
    livePhaseRef.current = 'listening'
    overlayRef.current?.style.setProperty('--live-level', '0')
    setLiveOn(false)
  }
  const sendLiveUtterance = async (blob) => {
    const l = liveRef.current
    if (!blob || blob.size < 1200 || l.processing) return
    l.processing = true
    livePhaseRef.current = 'thinking'
    setLivePhase('thinking')
    setTranscript('…')
    clearTimeout(l.thinkTimer)
    l.thinkTimer = setTimeout(() => {
      if (liveRef.current === l && livePhaseRef.current === 'thinking') {
        livePhaseRef.current = 'listening'
        setLivePhase('listening')
      }
    }, 25000)
    try {
      const fd = new FormData()
      fd.append('project_id', project.id)
      fd.append('audio', blob, 'voz.webm')
      const r = await api('/api/stt', { method: 'POST', body: fd })
      const text = String(r.text || '').trim()
      if (text) {
        setTranscript(`Tú: ${text.slice(0, 140)}`)
        // Misma conversación, misma persona: usa el motor de chat normal.
        await submitText(text, true)
        clearTimeout(l.thinkTimer)
        if (liveRef.current === l && livePhaseRef.current === 'thinking') {
          livePhaseRef.current = 'listening'
          setLivePhase('listening')
        }
      } else {
        livePhaseRef.current = 'listening'
        setLivePhase('listening')
        setTranscript('Te escucho')
      }
    } catch {
      livePhaseRef.current = 'listening'
      setLivePhase('listening')
      toast('No se entendió lo que dijiste', 'error')
    } finally {
      l.processing = false
    }
  }
  const driveLiveMeter = () => {
    const l = liveRef.current
    if (!l.analyser || !overlayRef.current) return
    const bins = new Uint8Array(l.analyser.frequencyBinCount)
    const bars = overlayRef.current.querySelectorAll('.live-bars i')
    const loop = (ts) => {
      if (!liveRef.current.analyser) return
      const dt = l.lastFrame ? Math.min(0.1, (ts - l.lastFrame) / 1000) : 0.016
      l.lastFrame = ts
      l.analyser.getByteFrequencyData(bins)
      let sum = 0
      for (let i = 0; i < bins.length; i += 1) sum += bins[i]
      const level = Math.min(1, (sum / bins.length / 255) * 2.4)
      overlayRef.current.style.setProperty('--live-level', level.toFixed(3))
      const t = ts / 1000
      for (let i = 0; i < bars.length; i += 1) {
        const wave = 0.5 + 0.5 * Math.sin(t * 6 + i * 0.55)
        const h = 0.12 + level * (0.55 + 0.45 * wave)
        bars[i].style.transform = `scaleY(${h.toFixed(3)})`
      }
      // VAD: graba mientras hablas; corta tras ~0.8 s de silencio.
      if (livePhaseRef.current === 'listening' && !l.processing && l.recorder && ts > (l.muteUntil || 0)) {
        if (!l.recording) {
          if (level > 0.20) {
            l.loudMs = (l.loudMs || 0) + dt
            if (l.loudMs > 0.18) {
              l.chunks = []
              try { l.recorder.start() } catch { /* ya activo */ }
              l.recording = true
              l.silenceSince = 0
              l.talkStart = ts
              l.discard = false
              l.loudMs = 0
            }
          } else l.loudMs = 0
        } else if (l.recording) {
          if (level < 0.10) {
            l.silenceSince += dt
            if (l.silenceSince > 0.8) {
              l.recording = false
              l.discard = (ts - (l.talkStart || ts)) < 500
              try { l.recorder.stop() } catch { /* ya detenido */ }
            }
          } else l.silenceSince = 0
        }
      } else if (l.recording) {
        // Gemini habla o se procesa: descarta lo grabado.
        l.recording = false
        l.silenceSince = 0
        try { l.recorder.stop() } catch { /* ya detenido */ }
      }
      l.raf = requestAnimationFrame(loop)
    }
    l.raf = requestAnimationFrame(loop)
  }
  useEffect(() => {
    if (!liveOn) return undefined
    const l = liveRef.current
    if (l.raf) cancelAnimationFrame(l.raf)
    driveLiveMeter()
    return () => { if (l.raf) cancelAnimationFrame(l.raf) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [liveOn])
  const startLive = async () => {
    unlockAudio()
    stopAudio()
    setTranscript('')
    const lastAssistant = [...(state.turns || [])].reverse().find((t) => t.role === 'assistant')
    if (lastAssistant) spokenTurns[project.id] = lastAssistant.id
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        // autoGainControl debe ir en false: con el micrófono abierto en continuo
        // (modo podcast) el AGC del navegador bombea y atenúa la voz del
        // entrevistador que suena por el altavoz, y el volumen dejaba de
        // coincidir con el modo normal. echoCancellation sigue evitando feedback.
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: false, channelCount: 1 },
      })
      const l = liveRef.current
      l.stream = stream
      l.nextTime = 0
      const acquireWake = async () => {
        try { l.wake = await navigator.wakeLock?.request('screen') } catch { /* sin wake lock */ }
      }
      await acquireWake()
      l.onVis = () => {
        if (document.visibilityState === 'visible' && liveRef.current.stream) {
          acquireWake()
          if (l.ctx?.state === 'suspended') l.ctx.resume()
          l.lastFrame = 0
          l.silenceSince = 0
        }
      }
      document.addEventListener('visibilitychange', l.onVis)
      const AC = window.AudioContext || window.webkitAudioContext
      l.ctx = new AC({ sampleRate: 16000 })
      const src = l.ctx.createMediaStreamSource(stream)
      l.analyser = l.ctx.createAnalyser()
      l.analyser.fftSize = 128
      l.analyser.smoothingTimeConstant = 0.6
      src.connect(l.analyser)
      if (typeof MediaRecorder !== 'undefined') {
        try {
          l.recorder = new MediaRecorder(stream)
          l.recorder.ondataavailable = (e) => { if (e.data && e.data.size) l.chunks.push(e.data) }
          l.recorder.onstop = () => {
            const rec = liveRef.current.recorder
            const blob = new Blob(l.chunks, { type: rec?.mimeType || 'audio/webm' })
            l.chunks = []
            if (!l.discard && livePhaseRef.current === 'listening') sendLiveUtterance(blob)
          }
        } catch { l.recorder = null }
      }
      livePhaseRef.current = 'listening'
      setLiveOn(true)
      setLivePhase('listening')
      setTranscript('Te escucho')
    } catch { toast('No se pudo abrir la voz en vivo', 'error') }
  }

  const toggleHandsFree = () => {
    if (!handsFree) unlockAudio()
    else clearTimeout(nextMicRef.current)
    setHandsFree((v) => !v)
    toast(handsFree ? 'Manos libres desactivado' : 'Manos libres activado · te hablo y te escucho sin tocar nada', 'ok')
  }
  const toggleVoiceNote = (key) => {
    stopAudio()
    setVoicePlaying((cur) => cur === key ? '' : key)
  }
  const onVoiceTime = (key, value) => setVoiceProgress((old) => ({ ...old, [key]: value }))
  const onVoiceEnded = (key) => {
    setVoicePlaying('')
    setVoiceProgress((old) => ({ ...old, [key]: 0 }))
  }

  const build = pendingBuild || state.build || {}
  const lastTurnIsAssistant = (state.turns || []).slice(-1)[0]?.role === 'assistant'
  return (
    <div className="screen chat-screen">
      {liveOn && (
        <div ref={overlayRef} className={`live-overlay ${livePhase}`} role="dialog" aria-label="Voz en vivo">
          <div className="live-top">
            <span className="live-badge"><span className="live-dot" /> En vivo</span>
            <button className="live-exit" onClick={stopLive} aria-label="Salir del modo podcast"><X size={18} /><span>Salir</span></button>
          </div>
          <div className="live-stage">
            <div className="live-orb"><span /><span /><span /></div>
            <div className="live-bars">{Array.from({ length: 28 }).map((_, i) => <i key={i} />)}</div>
            <p className="live-caption">{livePhase === 'speaking' ? 'Te hablo' : livePhase === 'thinking' ? 'Pienso…' : 'Te escucho'}</p>
            {transcript && <p className="live-transcript">{transcript}</p>}
          </div>
        </div>
      )}
      <header className="chat-header">
        <button className="icon-btn" onClick={() => setDrawer(true)} title="Mapa del libro: temas y capítulos" aria-label="Abrir mapa de temas"><ListChecks size={20} /></button>
        <Avatar persona={persona} size={38} />
        <div className="chat-head-copy"><strong>{persona.name}</strong><span><i className="online-dot" /> {stageName} · {state.progress?.percent || 0}% del tema</span></div>
        <button className="icon-btn" onClick={toggleVoice} title={voiceMode ? 'Pasar a texto sin audio' : 'Activar voz'} aria-label={voiceMode ? 'Pasar a texto sin audio' : 'Activar voz'}>{voiceMode ? <AudioLines size={19} /> : <VolumeX size={19} />}</button>
        {liveAvailable && <button className={`live-switch ${liveOn ? 'on' : ''}`} onClick={liveOn ? stopLive : startLive} aria-label="Modo Podcast Live" aria-pressed={liveOn}><span className="live-dot" /> Podcast Live</button>}
        <button className="icon-btn" onClick={() => setMenu((v) => !v)} title="Más opciones" aria-label="Más opciones" aria-expanded={menu}><MoreVertical size={20} /></button>
        {menu && <button className="menu-scrim" aria-label="Cerrar menú" onClick={() => setMenu(false)} />}
        {menu && (
          <div className="chat-menu" role="menu">
            <button role="menuitem" onClick={menuRun(toggleHandsFree)}><Mic size={16} /> {handsFree ? 'Apagar manos libres' : 'Manos libres'}</button>
            <button role="menuitem" onClick={menuRun(() => catchup())}><RefreshCw size={16} /> Ponerme al día</button>
            <div className="chat-menu-label">Más herramientas</div>
            <button role="menuitem" onClick={menuRun(async () => { await post(`/api/projects/${project.id}/checkpoint`); await refresh(); toast('Partida guardada', 'ok') })}><Save size={16} /> Guardar ahora</button>
            <button role="menuitem" onClick={menuRun(onBook)}><BookOpen size={16} /> Ver libro</button>
            <button role="menuitem" onClick={menuRun(() => { setAskMode((v) => !v); setRevMode(false) })}><HelpCircle size={16} /> {askMode ? 'Salir de preguntar' : 'Preguntar a la app'}</button>
            <button role="menuitem" onClick={menuRun(() => { setRevMode((v) => !v); setAskMode(false) })}><PenLine size={16} /> {revMode ? 'Salir de corregir' : 'Corregir / añadir'}</button>
            {liveAvailable && <button role="menuitem" onClick={menuRun(liveOn ? stopLive : startLive)}><AudioLines size={16} /> {liveOn ? 'Salir en vivo' : 'Hablar en vivo'}</button>}
          </div>
        )}
      </header>

      {state.phase === 'plan_ready' && (
        <div className="notice"><div><strong>El plan está listo</strong><small>Revisa capítulos y temas antes de seguir.</small></div><button className="small-btn" onClick={onEditPlan}>Ver plan</button></div>
      )}
      {(build.status === 'running' || build.status === 'queued') && (
        <div className="live-build-strip"><span className="pulse-dot" /><strong>{build.agent || 'Especialistas'}</strong><span>{build.message}</span></div>
      )}
      {build.checkpoint && <div className="save-strip"><Check size={13} /> Guardado · {build.checkpoint.label}</div>}
      {queued > 0 && <div className="offline-strip" role="status"><CloudOff size={14} /> {queued} {queued === 1 ? 'respuesta guardada' : 'respuestas guardadas'} en el móvil · se enviarán solas</div>}

      {showTip && (
        <div className="tip-strip">
          <span>Habla o escribe con naturalidad. Marca ✓ cuando sientas que el tema está completo.</span>
          <button className="icon-btn tiny" onClick={() => { setShowTip(false); try { localStorage.setItem('libroia-tip-chat', '1') } catch { /* sin almacenamiento */ } }} aria-label="Cerrar consejo"><X size={16} /></button>
        </div>
      )}

      <div className="messages" ref={scrollRef} onScroll={onMessagesScroll}>
        <div className="day-chip">Hoy</div>
        {!returnDismissed && (state.turns || []).some((t) => t.role === 'user') && !liveOn && (
          <div className="bubble-row assistant">
            <Avatar persona={persona} size={30} />
            <div className="bubble-col">
              <div className="bubble return-bubble">
                <p>{RETURN_LINES[project.persona] || RETURN_LINES.clara}</p>
                <div className="return-actions">
                  <button className="small-btn" onClick={async () => { setReturnDismissed(true); await catchup() }}>Ponerme al día</button>
                  <button className="ghost-btn" onClick={() => setReturnDismissed(true)}>Seguir desde aquí</button>
                </div>
              </div>
            </div>
          </div>
        )}
        {(state.turns || []).map((t) => <Bubble key={t.id} turn={t} persona={persona}
          onSpeak={speak} speakingId={speakingId} speaking={speakingId === t.id}
          onCatchup={() => catchup()} onVisual={openVisual} visualBusy={visualBusy}
          onBodyClick={(turn) => { if (speakingId === turn.id) stopAudio(); else if (turn.role === 'assistant') speak(turn.text, turn.id) }}
          voice={voiceNoteMap[t.id] || voiceNoteMap[t.text]} voicePlaying={voicePlaying === t.id}
          voiceProgress={voiceProgress[t.id] || 0}
          voiceRate={voiceRate} onVoiceRate={setVoiceRate}
          onVoiceToggle={() => toggleVoiceNote(t.id)} onVoiceTime={onVoiceTime}
          onVoiceEnded={onVoiceEnded} />)}
        {chapterVisuals.length > 0 && (
          <div className="chat-visuals">
            <small><ImageIcon size={13} /> Visuales del capítulo {state.current?.chapter_no || 1}</small>
            {chapterVisuals.map((a) => <VisualCard key={a.id} asset={a} compact onDelete={removeVisual} />)}
          </div>
        )}
        {busy && <div className="bubble-row assistant"><Avatar persona={persona} size={30} /><div className="typing"><i /><i /><i /></div></div>}
      </div>

      {!atBottom && (
        <button className="scroll-chip" onClick={scrollToBottom} aria-label="Ir al final de la conversación">
          {lastTurnIsAssistant ? 'Nuevo mensaje' : 'Ir al final'} <span aria-hidden="true">↓</span>
        </button>
      )}

      {transcript && (
        <div className="transcript-note">
          <AudioLines size={14} /> <span>{transcript}</span>
          {lastTranscript && <button className="transcript-fix" onClick={editTranscript} title="Corregir lo que dije" aria-label="Corregir transcripción">Editar</button>}
        </div>
      )}

      {(askMode || revMode || handsFree || liveOn) && (
        <div className="mode-strip">
          <span>{askMode ? 'Preguntando a la app' : revMode ? 'Corrigiendo el capítulo' : liveOn ? 'Conversación en vivo' : 'Manos libres activo'}</span>
          <button className="icon-btn tiny" title="Salir de este modo" aria-label="Salir de este modo" onClick={() => { clearSpecialModes(); if (liveOn) stopLive(); if (handsFree) toggleHandsFree() }}><X size={16} /></button>
        </div>
      )}

      <div className={`composer ${recording ? 'recording' : ''} ${speechActive ? 'speech' : ''} ${slideCancel ? 'cancel' : ''}`}>
        <div className="waveform" aria-hidden="true">{levels.map((h, i) => <i key={i} style={{ height: `${h}px`, animationDelay: `${(i % 9) * 0.06}s` }} />)}</div>
        {recording && <span className="rec-time"><i aria-hidden="true" />{formatSeconds(recordSeconds)}</span>}
        {slideCancel && <span className="cancel-hint">Suelta para cancelar</span>}
        {!recording && <button className="attach-btn" onClick={() => setAttach(true)} title="Adjuntar: visual, resumen o mapa del libro" aria-label="Abrir acciones adjuntas"><Plus size={21} /></button>}
        <textarea rows="1" value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }} placeholder={recording ? 'Grabando…' : 'Mensaje…'} />
        {recording && canPause && (
          <button className="rec-pause" onClick={() => { const r = recorderRef.current; if (!r) return; try { if (r.state === 'paused') r.resume(); else r.pause() } catch { /* sin grabador */ } }} aria-label={recPaused ? 'Reanudar grabación' : 'Pausar grabación'} title={recPaused ? 'Reanudar' : 'Pausar'}>
            {recPaused ? <Play size={16} /> : <Pause size={16} />}
          </button>
        )}
        {input.trim() ? (
          <button className="send-btn" onClick={send} disabled={busy}
            title={askMode ? 'Preguntar a la app' : revMode ? 'Enviar corrección al capítulo' : 'Enviar respuesta al entrevistador'}
            aria-label={askMode ? 'Preguntar a la app' : revMode ? 'Enviar corrección' : 'Enviar respuesta'}><Send size={19} /></button>
        ) : (
          <button className={`mic-btn ${recording ? 'stop' : ''}`}
            onPointerDown={(e) => {
              // Solo preparamos el deslizamiento de cancelación si ya estamos grabando.
              if (!recordingRef.current) return
              recordStartRef.current = { x: e.clientX || 0, y: e.clientY || 0 }
              try { e.currentTarget.setPointerCapture?.(e.pointerId) } catch { /* sin captura */ }
            }}
            onPointerMove={moveRecording}
            onPointerUp={() => { recordStartRef.current = null }}
            onPointerCancel={() => { recordStartRef.current = null }}
            onClick={() => { if (recordingRef.current) endRecording(); else startRecording() }}
            title={recording ? 'Toca para enviar · desliza para cancelar' : 'Toca para grabar tu respuesta'}
            aria-label={recording ? 'Detener y enviar la nota de voz' : 'Grabar nota de voz'}>
            {recording ? <Square size={19} fill="currentColor" /> : <Mic size={21} />}
          </button>
        )}
      </div>

      {attach && (
        <div className="visual-backdrop" onClick={() => setAttach(false)}>
          <div className="visual-panel" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-head"><h3>Adjuntar</h3><button className="icon-btn" onClick={() => setAttach(false)} title="Cerrar"><X size={20} /></button></div>
            <button className="ghost-btn wide-btn" onClick={() => { setAttach(false); catchup() }}><RefreshCw size={17} /> Ponerme al día</button>
            <button className="ghost-btn wide-btn" onClick={() => { setAttach(false); setDrawer(true) }}><ListChecks size={17} /> Mapa del libro</button>
            <button className="ghost-btn wide-btn" onClick={() => { setAttach(false); if (lastAssistant) openVisual(lastAssistant); else toast('Todavía no hay una respuesta para ilustrar', 'error') }}><ImageIcon size={17} /> Pedir un visual</button>
            <button className="ghost-btn wide-btn" onClick={() => { setAttach(false); onBook() }}><BookOpen size={17} /> Ver libro</button>
          </div>
        </div>
      )}

      {visualTurn && (
        <div className="visual-backdrop" onClick={() => setVisualTurn(null)}>
          <div className="visual-panel" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-head"><h3>Pedir un visual</h3><button className="icon-btn" onClick={() => setVisualTurn(null)} title="Cerrar"><X size={20} /></button></div>
            <p className="fineprint">Usaremos lo que dijiste en tu último audio como contexto para el capítulo {state.current?.chapter_no || 1}.</p>
            <div className="chip-row">{VISUAL_KINDS.map((k) => { const Icon = k.icon; return <button key={k.id} className={`size-chip ${visualKind === k.id ? 'active' : ''}`} onClick={() => setVisualKind(k.id)}><Icon size={14} /> {k.label}</button> })}</div>
            <div className="field"><span>¿Qué quieres ver?</span><input value={visualInstr} onChange={(e) => setVisualInstr(e.target.value)} placeholder="Ej.: gráfico de los 35 episodios y 120 lectores" /></div>
            <button className="primary-btn wide-btn" onClick={makeVisual} disabled={visualBusy}><Wand2 size={16} /> {visualBusy ? 'Creando…' : 'Crear y guardar en el capítulo'}</button>
            <small className="fineprint">Si no hay cupo de IA, se compone una pieza local con tus datos reales.</small>
          </div>
        </div>
      )}

      {drawer && (
        <div className="drawer-backdrop" onClick={() => setDrawer(false)}>
          <aside className="drawer" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-head"><h3>Mapa del libro</h3><button className="icon-btn" onClick={() => setDrawer(false)}><X size={20} /></button></div>
            <div className="drawer-progress"><Progress value={state.phase_progress?.percent || 0} label={state.phase_progress?.label || 'Avance'} /><Progress value={build.percent || 0} label="Manuscrito" tone="warm" /></div>
            <div className="drawer-actions"><button className="small-btn" onClick={() => catchup()}><RefreshCw size={14} /> Ponerme al día</button><button className="small-btn" onClick={onEditPlan}><ListChecks size={14} /> Editar plan</button></div>
            <div className="topic-list">
              {(state.topics || []).map((t) => (
                <div className={`topic-item ${t.status === 'concluido' ? 'done' : ''}`} key={t.id}>
                  <button className="topic-main" onClick={() => t.status === 'concluido' ? reopen(t.id) : check(t.id)}><span className="topic-check">{t.status === 'concluido' ? <Check size={14} /> : <Circle size={14} />}</span><span><strong>{t.title}</strong><small>{t.stage === 'descubrimiento' ? 'Descubrimiento' : `Capítulo ${t.chapter_no || '—'}`}</small></span></button>
                  {t.status === 'concluido' && t.chapter_no > 0 && <button className="icon-btn tiny" onClick={() => catchup(t.chapter_no)} title="Ponerme al día de este capítulo"><RefreshCw size={14} /></button>}
                </div>
              ))}
            </div>
            <button className="primary-btn wide-btn" onClick={() => { setDrawer(false); onBook() }}><BookOpen size={16} /> Ir al libro en construcción</button>
          </aside>
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Libro: manuscrito vivo, portada y publicación
// ---------------------------------------------------------------------------

function Book({ state, refresh, onChat, toast }) {
  const bookPid = state.project.id
  const [tab, setTab] = useState(() => {
    try { return localStorage.getItem(`libroia-book-tab-${bookPid}`) || 'manuscript' } catch { return 'manuscript' }
  })
  const [selected, setSelected] = useState(() => {
    try { return Number(localStorage.getItem(`libroia-book-chapter-${bookPid}`)) || 1 } catch { return 1 }
  })
  const [focus, setFocus] = useState(false)
  const [sessionGoal, setSessionGoal] = useState(() => {
    try { return Number(localStorage.getItem('libroia-session-goal')) || 500 } catch { return 500 }
  })
  const [content, setContent] = useState('')
  const [build, setBuild] = useState(state.build || {})
  const [rebuilding, setRebuilding] = useState(false)
  const [palette, setPalette] = useState(state.project.palette || 'editorial')
  const [style, setStyle] = useState('minimal')
  const [subtitle, setSubtitle] = useState('')
  const [useAi, setUseAi] = useState(false)
  const [coverUrl, setCoverUrl] = useState('')
  const [coverQa, setCoverQa] = useState(null)
  const [busyCover, setBusyCover] = useState(false)
  const [files, setFiles] = useState(null)
  const [preflight, setPreflight] = useState(null)
  const [exportBusy, setExportBusy] = useState(false)
  const [checklist, setChecklist] = useState(() => {
    try { return JSON.parse(localStorage.getItem(`libroia-checklist-${state.project.id}`) || '{}') } catch { return {} }
  })
  const [aiText, setAiText] = useState('')
  const [beta, setBeta] = useState(null)
  const [betaBusy, setBetaBusy] = useState(false)
  const [matter, setMatter] = useState({})
  const [matterBusy, setMatterBusy] = useState(false)
  const [matterHelp, setMatterHelp] = useState(false)
  const pollBusyRef = useRef(false)
  const lastDoneRef = useRef('')
  const refreshRef = useRef(refresh)
  refreshRef.current = refresh
  const project = state.project
  const drafts = state.drafts || []
  const current = drafts.find((d) => d.chapter_no === selected) || drafts[0]
  const chapters = state.plan?.chapters || []

  useEffect(() => { setContent(current?.content || '') }, [current?.id, current?.content])
  useEffect(() => {
    try {
      localStorage.setItem(`libroia-book-tab-${bookPid}`, tab)
      localStorage.setItem(`libroia-book-chapter-${bookPid}`, String(selected))
      localStorage.setItem('libroia-session-goal', String(sessionGoal))
    } catch { /* sin almacenamiento */ }
  }, [tab, selected, sessionGoal, bookPid])
  useEffect(() => {
    let alive = true
    let timer = null
    const poll = async () => {
      if (pollBusyRef.current || document.hidden) return
      pollBusyRef.current = true
      try {
        const b = await get(`/api/projects/${project.id}/build`)
        if (!alive) return
        setBuild(b)
        const last = b.jobs?.[b.jobs.length - 1]
        const sig = `${last?.id || ''}:${last?.status || ''}:${b.status}`
        if (last?.status === 'done' && b.status === 'idle' && sig !== lastDoneRef.current) {
          lastDoneRef.current = sig
          await refreshRef.current()
        }
      } catch (e) {
        // Proyecto borrado: se detiene el sondeo en lugar de repetir 404.
        if (e?.status === 404) { alive = false; if (timer) clearInterval(timer); return }
      } finally { pollBusyRef.current = false }
    }
    poll()
    timer = setInterval(poll, 1200)
    return () => { alive = false; if (timer) clearInterval(timer) }
  }, [project.id])

  const saveDraft = async () => {
    try { await post(`/api/projects/${project.id}/draft/${selected}`, { content }); await refresh(); toast('Capítulo guardado', 'ok') }
    catch (e) { toast(e, 'error') }
  }
  const rebuild = async () => {
    setRebuilding(true)
    try { await post(`/api/projects/${project.id}/rebuild`); toast('Reanalizando todo el libro…', 'ok') }
    catch (e) { toast(e, 'error') } finally { setRebuilding(false) }
  }
  const generateCover = async () => {
    setBusyCover(true)
    try {
      await post(`/api/projects/${project.id}/settings`, { palette, subtitle })
      const r = await post(`/api/projects/${project.id}/cover`, { palette, style, subtitle, use_ai: useAi })
      const png = r.urls?.cover_png || r.url || (r.files || {}).cover_png
      if (png) setCoverUrl(png + `?t=${Date.now()}`)
      setCoverQa(r.qa || null)
      toast(r.fallback ? 'Portada editorial lista (sin cupo de IA)' : 'Portada lista', 'ok')
      await refresh()
    } catch (e) { toast(e, 'error') } finally { setBusyCover(false) }
  }
  const doExport = async () => {
    setExportBusy(true)
    try { const r = await post(`/api/projects/${project.id}/export`, { formats: ['pdf', 'pdf_kdp', 'epub', 'cover_print'] }); setFiles(r.files || {}); toast('Archivos listos', 'ok') }
    catch (e) { toast(e, 'error') } finally { setExportBusy(false) }
  }
  useEffect(() => {
    let alive = true
    get(`/api/projects/${project.id}/matter`).then((r) => { if (alive && r?.matter) setMatter(r.matter) }).catch(() => {})
    return () => { alive = false }
  }, [project.id])
  const MATTER_CARDS = [
    ['introduction', 'Introducción', 'front'],
    ['preface', 'Prefacio', 'front'],
    ['dedication', 'Dedicatoria', 'front'],
    ['acknowledgments', 'Agradecimientos', 'back'],
    ['about_author', 'Sobre el autor', 'back'],
    ['glossary', 'Glosario', 'back'],
    ['bibliography', 'Bibliografía', 'back'],
    ['index', 'Índice analítico', 'back'],
    ['appendix', 'Apéndice', 'back'],
    ['cta', 'Tu próximo paso', 'back'],
    ['back_blurb', 'Contraportada', 'cover'],
  ]
  const generateMatter = async () => {
    setMatterBusy(true)
    try {
      const r = await post(`/api/projects/${project.id}/matter`, { sections: MATTER_CARDS.map(([k]) => k) })
      setMatter(r.matter || {}); toast('Extras y cierre generados', 'ok')
    } catch (e) { toast(e, 'error') } finally { setMatterBusy(false) }
  }
  const share = async () => {
    // El manuscrito no se comparte por URL: el endpoint /save no tiene token ni
    // caducidad. Compartimos la app y avisamos; la partida completa se exporta
    // desde Ajustes → Partidas.
    const url = `${location.origin}/`
    const text = `Mi libro «${project.title}» va al ${state.progress?.percent || 0}% en LibroIA. El manuscrito no viaja en este enlace.`
    try {
      if (navigator.share) await navigator.share({ title: project.title, text, url })
      else {
        await navigator.clipboard.writeText(`${text}\n${url}`)
        toast('Enlace de la app copiado · el manuscrito no se comparte', 'ok')
      }
    } catch { /* el usuario canceló */ }
  }
  const toggleCheck = (k) => {
    const next = { ...checklist, [k]: !checklist[k] }
    setChecklist(next)
    try { localStorage.setItem(`libroia-checklist-${project.id}`, JSON.stringify(next)) } catch { /* sin almacenamiento */ }
  }
  const makeDisclosure = async () => {
    const text = useAi
      ? `Declaración de uso de IA (Amazon KDP)\n\nSe utilizó inteligencia artificial generativa para ayudar a crear parte del texto y/o de las imágenes de este libro. El autor revisó, editó y asumió la responsabilidad final de todo el contenido publicado.\n\nObra: ${project.title} · Autor: ${project.author || 'El autor'}.`
      : `Declaración de uso de IA (Amazon KDP)\n\nSe utilizó inteligencia artificial como herramienta de asistencia para organizar y dar forma a las ideas del autor. El texto y las imágenes fueron revisados y editados por el autor, que asume la responsabilidad final del contenido publicado.\n\nObra: ${project.title} · Autor: ${project.author || 'El autor'}.`
    setAiText(text)
    let copied = false
    try {
      if (navigator.clipboard?.writeText) { await navigator.clipboard.writeText(text); copied = true }
    } catch { /* el móvil puede negar el permiso de portapapeles */ }
    toast(copied ? 'Declaración copiada para KDP' : 'Declaración lista: selecciónala y cópiala', 'ok')
  }
  const readBeta = async () => {
    setBetaBusy(true)
    try {
      const r = await post(`/api/projects/${project.id}/beta`, {})
      setBeta(r)
      toast(r.model === 'local' ? 'Lectura beta local lista' : 'Lectura beta lista', 'ok')
    } catch (e) { toast(e, 'error') } finally { setBetaBusy(false) }
  }
  const validateKdp = () => {
    const issues = []
    if (!drafts.length) issues.push('Aún no hay capítulos en el manuscrito')
    if (drafts.some((d) => !String(d.content || '').trim())) issues.push('Hay capítulos vacíos')
    if (!coverUrl && !(state.assets || []).some((a) => String(a.kind || '').includes('cover'))) issues.push('Falta generar la portada')
    if (build.status === 'running' || build.status === 'queued') issues.push('El motor editorial todavía está trabajando')
    if (!checklist.ai) issues.push('Falta declarar el uso de IA en KDP')
    if (issues.length) { toast(issues.join(' · '), 'error'); return }
    toast('Listo: revisa los archivos y súbelos tú a KDP', 'ok')
  }
  const removeVisual = async (id) => {
    try { await del(`/api/projects/${project.id}/visual/${id}`); await refresh(); toast('Visual quitado del capítulo', 'ok') }
    catch (e) { toast(e, 'error') }
  }
  const chapterVisuals = (state.chapter_assets || []).filter((a) => Number(a.chapter_no) === Number(selected))
  const wordCount = content.trim().split(/\s+/).filter(Boolean).length
  const coverPal = skinCatalog[palette] || skinCatalog[state.project?.palette] || null
  const runExport = async () => {
    const blockers = []
    const warnings = []
    if (build.status === 'running' || build.status === 'queued') blockers.push('El motor editorial todavía está trabajando')
    if (!drafts.length) blockers.push('Aún no hay capítulos en el manuscrito')
    if (drafts.some((d) => !String(d.content || '').trim())) blockers.push('Hay capítulos vacíos')
    if (!coverUrl && !(state.assets || []).some((a) => String(a.kind || '').includes('cover'))) blockers.push('Falta generar la portada')
    if (!checklist.ai) warnings.push('Falta declarar el uso de IA en KDP')
    const issues = [...blockers, ...warnings]
    if (blockers.length) { setPreflight({ issues, blockers: blockers.length }); return }
    if (warnings.length) { setPreflight({ issues, blockers: 0 }); return }
    setPreflight(null)
    await doExport()
  }
  useEscape(!!focus, () => setFocus(false))

  if (focus) {
    return (
      <div className="screen focus-screen">
        <header className="focus-head">
          <button className="icon-btn" onClick={() => setFocus(false)} aria-label="Salir del modo enfoque"><X size={20} /></button>
          <div><small>Modo enfoque</small><strong>{current?.title || `Capítulo ${selected}`}</strong></div>
          <span className="focus-words">{fmt(wordCount)} / {fmt(sessionGoal)}</span>
        </header>
        <div className="focus-bar"><span style={{ width: `${Math.min(100, Math.round((wordCount / Math.max(1, sessionGoal)) * 100))}%` }} /></div>
        <textarea className="focus-editor" value={content} onChange={(e) => setContent(e.target.value)} placeholder="Escribe aquí…" autoFocus />
        <div className="focus-foot">
          <label>Meta <input type="number" min="100" step="100" value={sessionGoal} onChange={(e) => setSessionGoal(Math.max(100, Number(e.target.value) || 500))} /> palabras</label>
          <small className="focus-hint">Pulsa Esc o la X para salir</small>
          <button className="primary-btn" onClick={saveDraft}><Save size={16} /> Guardar</button>
        </div>
      </div>
    )
  }

  return (
    <div className="screen book-screen">
      <header className="book-header">
        <button className="icon-btn" onClick={onChat}><ArrowLeft size={20} /></button>
        <div><small>Libro en construcción</small><strong>{project.title}</strong></div>
        <button className="icon-btn" onClick={share} title="Compartir partida"><Share2 size={19} /></button>
      </header>

      <div className="build-card">
        <div className="build-head"><div><span className={`build-status ${build.status}`}>{build.status === 'running' ? '● Trabajando' : build.status === 'queued' ? '◌ En cola' : (build.steps && Object.values(build.steps).some((s) => s && s.status === 'error')) || /fall[oó]/i.test(build.message || '') ? '⚠ Revisar' : '✓ Al día'}</span><strong>{build.agent || 'Especialistas editoriales'}</strong><p>{build.message || 'El libro se actualiza mientras entrevistas.'}</p></div><b>{build.percent || 0}%</b></div>
        <Progress value={build.percent || 0} label="Manuscrito" tone="warm" />
        <div className="specialist-row"><span className={build.steps?.archivist?.status === 'done' ? 'done' : ''}>Archivista</span><span className={build.steps?.structurer?.status === 'done' ? 'done' : ''}>Estructura</span><span className={build.steps?.writer?.status === 'done' ? 'done' : ''}>Redacción</span><span className={build.steps?.integrator?.status === 'done' ? 'done' : ''}>Integrador</span><span className={build.steps?.continuity?.status === 'done' ? 'done' : ''}>Continuidad</span></div>
        <button className="small-btn" onClick={rebuild} disabled={rebuilding}><RefreshCw size={14} /> {rebuilding ? 'Reanalizando…' : 'Reanalizar y unir todo'}</button>
      </div>

      <div className="book-tabs">
        <button className={tab === 'manuscript' ? 'active' : ''} onClick={() => setTab('manuscript')}><BookOpen size={15} /> Manuscrito</button>
        <button className={tab === 'design' ? 'active' : ''} onClick={() => setTab('design')}><ImageIcon size={15} /> Portada</button>
        <button className={tab === 'publish' ? 'active' : ''} onClick={() => setTab('publish')}><Download size={15} /> Publicar</button>
      </div>

      {tab === 'manuscript' && (
        <div className="book-panel">
          <div className="chapter-tabs">
            {chapters.map((c) => {
              const cp = (state.chapter_progress || []).find((x) => x.no === c.no)
              return <button key={c.no} className={Number(selected) === Number(c.no) ? 'active' : ''} onClick={() => setSelected(c.no)}><b>{c.no}</b><span>{c.title}</span><small>{cp?.percent || 0}%</small></button>
            })}
          </div>
          {(state.chapter_progress || []).map((cp) => (
            <div className="chapter-bar" key={cp.no}><span>{cp.no}. {cp.title}</span><Progress value={cp.percent} label={`${fmt(cp.spoken_words)} palabras dichas`} /></div>
          ))}
          <div className="editor-head"><div><strong>{current?.title || `Capítulo ${selected}`}</strong><small>{fmt(content.trim().split(/\s+/).filter(Boolean).length)} palabras · guardado automático del servidor</small></div><div className="editor-actions"><button className="small-btn" onClick={() => setFocus(true)}><Maximize2 size={14} /> Enfoque</button><button className="small-btn" onClick={saveDraft}><Save size={14} /> Guardar</button></div></div>
          <textarea className="chapter-editor" value={content} onChange={(e) => setContent(e.target.value)} placeholder="El manuscrito aparece aquí a medida que la IA procesa la entrevista…" />
          {chapterVisuals.length > 0 && (
            <div className="book-visuals">
              <div className="section-head"><h2><ImageIcon size={15} /> Visuales de este capítulo</h2><small>Se exportan en PDF y EPUB</small></div>
              {chapterVisuals.map((a) => <VisualCard key={a.id} asset={a} onDelete={removeVisual} />)}
            </div>
          )}
          <div className="editor-foot"><button className="ghost-btn" onClick={onChat}><Mic size={15} /> Añadir información desde la entrevista</button></div>
          {(state.golden_lines || []).length > 0 && (
            <div className="golden-card"><div className="section-head"><h2><Sparkles size={16} /> Frases de oro del autor</h2></div><ul>{state.golden_lines.slice(0, 4).map((g, i) => <li key={i}>«{g.text}»</li>)}</ul></div>
          )}
        </div>
      )}

      {tab === 'design' && (
        <div className="book-panel">
          <div className="cover-preview">{coverUrl ? <img src={coverUrl} alt="Portada del libro" /> : <div className="cover-placeholder"><BookOpen size={46} /><strong>{project.title}</strong><span>{state.author}</span></div>}</div>
          {coverQa && <div className="qa-note"><ShieldCheck size={15} /> {typeof coverQa === 'string' ? coverQa : coverQa.note || coverQa.summary || 'Portada revisada'}</div>}
          <div className="field"><span>Subtítulo</span><input value={subtitle} onChange={(e) => setSubtitle(e.target.value)} placeholder="Una promesa clara para el lector" /></div>
          <div className="cover-tpl-row">
            {['minimal', 'editorial', 'bold', 'artistic'].map((s) => (
              <button key={s} className={`cover-tpl ${style === s ? 'active' : ''}`} onClick={() => setStyle(s)}>
                <span className={`cover-tpl-art ${s}`} style={coverPal ? { background: `linear-gradient(160deg, ${coverPal.primary}, ${coverPal.bg})`, color: coverPal.ink } : undefined}>
                  <b>{project.title.slice(0, 20)}</b><i>{subtitle || 'Subtítulo del libro'}</i>
                </span>
                <em>{s === 'minimal' ? 'Minimal' : s === 'editorial' ? 'Editorial' : s === 'bold' ? 'Audaz' : 'Artístico'}</em>
              </button>
            ))}
          </div>
          <div className="switch-row"><div><strong>Usar arte con IA</strong><small>Si no hay cupo, se genera una portada editorial igual.</small></div><button role="switch" aria-checked={useAi} className={`toggle ${useAi ? 'on' : ''}`} onClick={() => setUseAi((v) => !v)}><span /></button></div>
          <button className="primary-btn wide-btn" onClick={generateCover} disabled={busyCover}><Wand2 size={16} /> {busyCover ? 'Generando…' : 'Generar portada'}</button>
          {coverUrl && <a className="ghost-btn wide-btn" href={coverUrl} download><Download size={16} /> Descargar PNG</a>}
        </div>
      )}

      {tab === 'publish' && (
        <div className="book-panel">
          <div className="section-head">
            <h2><Sparkles size={17} /> Extras y cierre</h2>
            <button className="ghost-btn tiny-btn" onClick={() => setMatterHelp((v) => !v)}>{matterHelp ? 'Ocultar ayuda' : '¿Qué es esto?'}</button>
          </div>
          {matterHelp && <p className="fineprint">Un libro profesional incluye piezas antes y después del texto: introducción, dedicatoria, agradecimientos, sobre el autor, glosario, bibliografía, índice y contraportada. Se generan con tus propias palabras y se añaden al PDF y al EPUB en el orden correcto. Puedes editarlas luego en el manuscrito.</p>}
          <div className="matter-grid">
            {MATTER_CARDS.map(([k, label, where]) => {
              const sec = matter[k]
              return (
                <div key={k} className={`matter-card ${sec?.text ? 'done' : ''}`}>
                  <strong>{label}</strong>
                  <small>{where === 'front' ? 'Antes del texto' : where === 'back' ? 'Al final' : 'Portada'}</small>
                  {sec?.text ? <details><summary>Ver</summary><p className="matter-preview">{sec.text}</p></details> : <span className="muted">Pendiente</span>}
                </div>
              )
            })}
          </div>
          <button className="primary-btn wide-btn" onClick={generateMatter} disabled={matterBusy}><Sparkles size={16} /> {matterBusy ? 'Generando extras…' : 'Generar extras y cierre'}</button>
          <div className="section-head"><h2><ListChecks size={17} /> Checklist antes de KDP</h2></div>
          <div className="checklist" role="group" aria-label="Checklist de publicación">
            {[
              ['drafts', 'Manuscrito revisado capítulo por capítulo'],
              ['cover', 'Portada generada y legible'],
              ['format', 'Tamaño y tipografía elegidos'],
              ['isbn', 'ISBN propio si vas a vender impreso'],
            ].map(([k, label]) => (
              <button key={k} className="check-item" onClick={() => toggleCheck(k)}><span className="topic-check">{checklist[k] ? <Check size={14} /> : <Circle size={14} />}</span><span>{label}</span></button>
            ))}
          </div>
          <button className="ghost-btn wide-btn" onClick={readBeta} disabled={betaBusy}><BookOpen size={15} /> {betaBusy ? 'Leyendo el manuscrito…' : 'Pedir lectura beta'}</button>
          {beta && <div className="beta-card">
            <strong>Lo que funciona</strong><p>{beta.strengths}</p>
            {!!beta.issues?.length && <><strong>Para revisar</strong><ul>{beta.issues.map((x, i) => <li key={i}><b>{x.chapter || 'General'}:</b> {x.note}</li>)}</ul></>}
          </div>}
          <button className="ghost-btn wide-btn" onClick={validateKdp}><CheckCheck size={15} /> Comprobar antes de subir</button>
          <div className="format-summary"><div><strong>{state.format?.trim?.toUpperCase() || '6x9'}</strong><small>{state.format?.font_size || 11} pt · {(state.chapter_progress || []).reduce((a, c) => a + (c.spoken_words || 0), 0).toLocaleString('es')} palabras dichas</small></div><span>{state.stats?.chapters || 0} capítulos</span></div>
          <div className="export-grid">
            {[['pdf', 'PDF para lectura', FileText], ['pdf_kdp', 'PDF para KDP', BookOpen], ['epub', 'EPUB', Library], ['cover_print', 'Portada de imprenta', ImageIcon]].map(([id, label, Icon]) => {
              const url = files?.[id]
              return url ? <a key={id} className="export-file" href={url} download><Icon size={18} /><strong>{label}</strong><Download size={15} /></a>
                : <div key={id} className="export-file muted"><Icon size={18} /><strong>{label}</strong><small>Pendiente</small></div>
            })}
          </div>
          {preflight && (
            <div className="preflight">
              <strong>Antes de exportar</strong>
              <ul>{preflight.issues.map((issue, i) => <li key={i}>{issue}</li>)}</ul>
              <div className="preflight-actions">
                <button className="ghost-btn" onClick={() => setPreflight(null)}>Revisar</button>
                <button className="primary-btn" onClick={() => { setPreflight(null); doExport() }}>Exportar igualmente</button>
              </div>
            </div>
          )}
          <button className="primary-btn wide-btn" onClick={runExport} disabled={exportBusy}><Download size={16} /> {exportBusy ? 'Preparando archivos…' : 'Preparar todos los archivos'}</button>
          {!!(files && Object.keys(files).length) && (
            <div className="next-step">
              <strong>¿Qué quieres hacer con el libro?</strong>
              <div className="next-grid">
                <a className="next-card" href={files.pdf || '#'} download><FileText size={20} /><b>Leer en mi móvil</b><small>PDF listo para leer</small></a>
                <a className="next-card" href={files.epub || '#'} download><Library size={20} /><b>Llevar en el Kindle</b><small>EPUB universal</small></a>
                <a className="next-card" href="https://kdp.amazon.com/es/bookshelf" target="_blank" rel="noopener"><BookOpen size={20} /><b>Vender en Amazon KDP</b><small>Sube el PDF KDP y la portada</small></a>
              </div>
              <p className="fineprint">KDP es gratis. La app no publica por ti: descargas los archivos y los subes.</p>
            </div>
          )}
          <p className="fineprint">La app no publica en Amazon. Subes tú los archivos y declaras el uso de IA si corresponde.</p>
        </div>
      )}
    </div>
  )
}

const PLAN_TEMPLATES = {
  actos: { label: '3 actos', chapters: [
    { title: 'Planteamiento: el mundo antes', theme: 'Contexto y promesa' },
    { title: 'Nudo: lo que cambió', theme: 'Conflicto, método y evidencia' },
    { title: 'Desenlace: el nuevo mapa', theme: 'Aplicación y cierre' },
  ] },
  pasos: { label: '5 pasos', chapters: [
    { title: 'Paso 1: el problema', theme: 'Diagnóstico' },
    { title: 'Paso 2: el método', theme: 'Marco propio' },
    { title: 'Paso 3: la práctica', theme: 'Ejercicios' },
    { title: 'Paso 4: los obstáculos', theme: 'Objeciones' },
    { title: 'Paso 5: el plan', theme: 'Cierre práctico' },
  ] },
  arco: { label: 'Arco narrativo', chapters: [
    { title: 'La pregunta', theme: 'Gancho' },
    { title: 'Lo que creíamos', theme: 'Creencias previas' },
    { title: 'Lo que descubrí', theme: 'Hallazgo' },
    { title: 'Lo que cambia', theme: 'Aplicación' },
    { title: 'Lo que sigue', theme: 'Llamado a la acción' },
  ] },
}

function PlanScreen({ state, formats, onDone, onChat, toast }) {
  const existing = state.plan?.chapters || []
  const [chapters, setChapters] = useState(existing.map((c, i) => ({ no: i + 1, title: c.title || '', theme: c.theme || '' })))
  const [sel, setSel] = useState(existing.map(() => true))
  const [target, setTarget] = useState(state.plan?.target_words || state.project.target_words || 40000)
  const [format, setFormat] = useState(state.format)
  const [busy, setBusy] = useState(false)
  const project = state.project

  const change = (i, key, value) => setChapters((cs) => cs.map((c, n) => (n === i ? { ...c, [key]: value } : c)))
  const move = (i, dir) => setChapters((cs) => {
    const j = i + dir
    if (j < 0 || j >= cs.length) return cs
    const next = [...cs]
    ;[next[i], next[j]] = [next[j], next[i]]
    return next.map((c, n) => ({ ...c, no: n + 1 }))
  })

  const confirm = async () => {
    const chosen = chapters.filter((c, i) => sel[i] !== false && c.title.trim())
    if (!chosen.length) { toast('Marca al menos un capítulo', 'error'); return }
    setBusy(true)
    try {
      await post(`/api/projects/${project.id}/plan/confirm`, {
        chapters: chosen, target_words: target, format,
        title: project.title, kind: project.kind,
      })
      toast('Plan aprobado · empieza la entrevista', 'ok')
      await onDone()
    } catch (e) { toast(e, 'error') } finally { setBusy(false) }
  }
  const regenerate = async () => {
    setBusy(true)
    try {
      const r = await post(`/api/projects/${project.id}/plan`, { kind: project.kind, title: project.title })
      setChapters((r.plan?.chapters || []).map((c, i) => ({ no: i + 1, title: c.title || '', theme: c.theme || '' })))
      toast('Nueva estructura propuesta', 'ok')
    } catch (e) { toast(e, 'error') } finally { setBusy(false) }
  }

  return (
    <div className="screen plan-screen">
      <header className="book-header"><button className="icon-btn" onClick={onChat}><ArrowLeft size={20} /></button><div><small>Paso 4 · define tus capítulos</small><strong>¿Qué capítulos tendrá tu libro?</strong></div></header>
      <div className="brief-card"><summary>Lo que aprendí de ti</summary><p>{state.brief_text || 'Todavía no hay notas del descubrimiento.'}</p></div>
      <p className="fineprint">Esta entrevista previa sirvió para entender tu libro. Marca los capítulos que quieres, cámbiales el nombre, añade o elimina. Al confirmar, seguimos en un chat nuevo: el Contenido del libro.</p>
      <div className="plan-editor">
        <div className="template-row">
          {Object.entries(PLAN_TEMPLATES).map(([id, tpl]) => (
            <button key={id} className="size-chip" onClick={() => setChapters(tpl.chapters.map((c, i) => ({ no: i + 1, title: c.title, theme: c.theme })))}>{tpl.label}</button>
          ))}
        </div>
        <small className="fineprint">Empieza con una plantilla y cámbiale los títulos; también puedes regenerar con la IA.</small>
        {chapters.map((c, i) => (
          <div className="plan-edit-row" key={i}>
            <input type="checkbox" className="plan-check" checked={sel[i] !== false} onChange={(e) => setSel((s) => s.map((v, n) => (n === i ? e.target.checked : v)))} aria-label={`Incluir capítulo ${i + 1}`} />
            <div className="plan-index">{i + 1}</div>
            <div className="plan-inputs"><input value={c.title} onChange={(e) => change(i, 'title', e.target.value)} placeholder="Título del capítulo" /><input value={c.theme} onChange={(e) => change(i, 'theme', e.target.value)} placeholder="Temas que incluye" /></div>
            <div className="plan-move"><button className="icon-btn tiny" onClick={() => move(i, -1)} disabled={i === 0}>↑</button><button className="icon-btn tiny" onClick={() => move(i, 1)} disabled={i === chapters.length - 1}>↓</button><button className="icon-btn tiny" onClick={() => setChapters((cs) => cs.filter((_, n) => n !== i))}><Trash2 size={14} /></button></div>
          </div>
        ))}
        <button className="ghost-btn wide-btn" onClick={() => setChapters((cs) => [...cs, { no: cs.length + 1, title: '', theme: '' }])}><Plus size={16} /> Añadir capítulo</button>
      </div>
      <div className="plan-controls">
        <div className="field"><span>Objetivo de palabras</span><input type="number" min="1000" step="1000" value={target} onChange={(e) => setTarget(Number(e.target.value))} /></div>
        <details className="fold"><summary>Formato editorial</summary><FormatSelector options={formats} value={format} onChange={setFormat} compact /></details>
      </div>
      <div className="plan-actions"><button className="ghost-btn" onClick={regenerate} disabled={busy}><RefreshCw size={16} /> Regenerar</button><button className="primary-btn" onClick={confirm} disabled={busy}>{busy ? 'Guardando…' : 'Confirmar y entrevistar'} <ArrowRight size={17} /></button></div>
    </div>
  )
}

function Diagnostics({ health }) {
  const [metrics, setMetrics] = useState(null)
  useEffect(() => { get('/api/metrics').then(setMetrics).catch(() => {}) }, [])
  return (
    <div className="diagnostics">
      <div className="section-head"><h2><Gauge size={16} /> Diagnóstico</h2><span>v{health?.version || '1.7.8'}</span></div>
      <div className="metric-grid">
        <div><span>Latencia LLM</span><strong>{metrics?.last_ms?.llm ?? '—'} ms</strong></div>
        <div><span>Latencia voz</span><strong>{metrics?.last_ms?.tts ?? '—'} ms</strong></div>
        <div><span>Decisiones</span><strong>{metrics?.decisions ?? 0}</strong></div>
        <div><span>Tokens en caché</span><strong>{fmt(metrics?.cached_tokens || 0)}</strong></div>
        <div><span>Recuerdos vectoriales</span><strong>{fmt(metrics?.embeddings || 0)}</strong></div>
        <div><span>Gemini Live</span><strong>{metrics?.live?.available ? 'Sí' : 'No'}</strong></div>
      </div>
      <small className="fineprint">Solo contadores: nunca se muestran tus respuestas ni tus keys.</small>
    </div>
  )
}

function Settings({ health, projects, onGuide, onOpen, toast, refresh, onVoiceChange, privacy, onPrivacyChange, onDeleteProject, progress, onRefresh }) {
  const [keys, setKeys] = useState({})
  const [buying, setBuying] = useState(false)
  const [repairing, setRepairing] = useState(false)
  const [unlocked, setUnlocked] = useState({})
  const [values, setValues] = useState({})
  const [style, setStyle] = useState(activeStyle)
  const [skin, setSkin] = useState(activeSkin)
  const [voiceProfile, setVoiceProfile] = useState(health?.voice_profile || 'latino')
  const [showDiag, setShowDiag] = useState(false)
  const [importText, setImportText] = useState('')
  const [glossary, setGlossary] = useState('')
  const [autoNight, setAutoNight] = useState(() => {
    try { return localStorage.getItem('libroia-auto-night') === '1' } catch { return false }
  })
  const [reminder, setReminder] = useState(() => {
    try { return JSON.parse(localStorage.getItem('libroia-reminder') || '{"enabled":false,"hour":"20:00"}') } catch { return { enabled: false, hour: '20:00' } }
  })

  const saveAutoNight = (value) => {
    setAutoNight(value)
    try { localStorage.setItem('libroia-auto-night', value ? '1' : '0') } catch { /* sin almacenamiento */ }
    toast(value ? 'Oscuro de noche activado (20:00–7:00)' : 'Modo noche automático desactivado', 'ok')
  }
  const saveReminder = async (next) => {
    setReminder(next)
    try { localStorage.setItem('libroia-reminder', JSON.stringify(next)) } catch { /* sin almacenamiento */ }
    if (next.enabled && 'Notification' in window && Notification.permission === 'default') {
      try { await Notification.requestPermission() } catch { /* el navegador decide */ }
    }
    toast(next.enabled ? `Recordatorio diario a las ${next.hour}` : 'Recordatorio desactivado', 'ok')
  }

  const loadKeys = () => get('/api/settings/keys').then(setKeys).catch(() => {})

  const buyShield = async () => {
    setBuying(true)
    try {
      const r = await post('/api/progress/buy-shield')
      if (r?.ok) toast('Escudo comprado · tu racha está protegida', 'ok')
      else if (r?.reason === 'tope') toast('Ya tienes el máximo de escudos', 'error')
      else if (r?.reason === 'sin_chispas') toast(`Te faltan ${r.missing} chispas`, 'error')
      else toast('No se pudo comprar el escudo', 'error')
      await onRefresh?.()
    } catch (e) { toast(e, 'error') }
    finally { setBuying(false) }
  }
  const repairShield = async () => {
    setRepairing(true)
    try {
      const r = await post('/api/progress/repair')
      if (r?.ok) toast(`Racha reavivada · ${r.paid === 'escudo' ? 'usaste un escudo' : 'gastaste chispas'}`, 'ok')
      else if (r?.reason === 'sin_recursos') toast('Necesitas un escudo o 40 chispas', 'error')
      else toast('No hay una racha que reparar', 'error')
      await onRefresh?.()
    } catch (e) { toast(e, 'error') }
    finally { setRepairing(false) }
  }

  useEffect(() => {
    if (health?.skin) setSkin(health.skin)
    if (health?.voice_profile) setVoiceProfile(health.voice_profile)
    get('/api/settings/glossary').then((r) => setGlossary(r.text || '')).catch(() => {})
  }, [health?.skin, health?.voice_profile])

  useEffect(() => { loadKeys() }, [])

  const saveGlossary = async () => {
    try { await post('/api/settings/glossary', { text: glossary }); toast('Glosario aplicado a la redacción', 'ok') }
    catch (e) { toast(e, 'error') }
  }

  const changeSkin = async (id) => {
    try { applySkin(id, health?.paletteDetails || skinCatalog); setSkin(id); await post('/api/settings/skin', { skin: id }); toast('Apariencia aplicada a toda la app', 'ok') }
    catch (e) { toast(e, 'error') }
  }
  const changeVoice = async (id) => {
    const previous = voiceProfile
    setVoiceProfile(id)
    onVoiceChange?.(id)
    unlockPreviewAudio()
    playSample('clara', health?.voiceSamples?.clara || VOICE_SAMPLES.clara, id).catch(() => {})
    try { await post('/api/settings/voice', { profile: id }); toast(`Voz aplicada · ${health?.voiceProfiles?.[id]?.label || id}`, 'ok') }
    catch (e) { setVoiceProfile(previous); onVoiceChange?.(previous); toast(e, 'error') }
  }

  const saveKey = async (p) => {
    if (!values[p]) return
    try {
      await post('/api/settings/keys', { provider: p, key: values[p] })
      setValues((v) => ({ ...v, [p]: '' }))
      setUnlocked((u) => ({ ...u, [p]: false }))
      await loadKeys()
      toast(`${p} guardado cifrado`, 'ok')
    } catch (e) { toast(e, 'error') }
  }
  const togglePrivacy = async () => {
    try { const r = await post('/api/settings/privacy', { enabled: !privacy }); onPrivacyChange?.(r.enabled); toast(r.enabled ? 'Modo confidencial activado' : 'Modo confidencial desactivado', 'ok') }
    catch (e) { toast(e, 'error') }
  }
  const importSave = async () => {
    try {
      const data = JSON.parse(importText)
      const r = await post('/api/projects/import', { data })
      setImportText('')
      toast('Partida restaurada', 'ok')
      await refresh()
      onOpen(r.id)
    } catch (e) { toast('No se pudo importar: ' + e.message, 'error') }
  }
  return (
    <div className="screen settings">
      <div className="section-head"><h2><SettingsIcon size={18} /> Ajustes</h2><span>v{health?.version || '1.7.8'}</span></div>

      <div className="settings-card">
        <div className="section-head"><h3><Award size={16} /> Apariencia</h3><small>{Object.keys(health?.paletteDetails || {}).length || 7} skins</small></div>
        <div className="skin-grid">
          {Object.entries(health?.paletteDetails || {}).map(([id, p]) => (
            <button key={id} className={`skin-card ${skin === id ? 'active' : ''}`} onClick={() => changeSkin(id)} aria-pressed={skin === id}>
              <span className="skin-preview" style={{ background: p.bg, borderColor: p.line }}>
                <i className="sp-bar" style={{ background: p.surface }} />
                <i className="sp-a" style={{ background: p.bubbleA?.bg }} />
                <i className="sp-u" style={{ background: p.bubbleU?.bg }} />
              </span>
              <span className="skin-swatches"><i style={{ background: p.bg }} /><i style={{ background: p.surface }} /><i style={{ background: p.primary }} /><i style={{ background: p.accent }} /><i style={{ background: p.bubbleA?.bg }} /><i style={{ background: p.bubbleU?.bg }} /></span>
              <strong>{p.name || id}</strong><small>{p.mode === 'dark' ? 'Oscura' : 'Clara'}</small>
            </button>
          ))}
        </div>
        <small className="fineprint">Cambia fondo, superficies, texto, botones, burbujas y estados. Sin ventanas blancas.</small>
      </div>

      <div className="settings-card">
        <div className="section-head"><h3><ShieldCheck size={16} /> Fortaleza</h3><span>{progress?.chispas || 0} chispas</span></div>
        <div className="fort-row">
          <div className="fort-shields">
            {Array.from({ length: progress?.max_shields || 3 }).map((_, i) => (
              <span key={i} className={`shield ${i < (progress?.freezes || 0) ? 'on' : ''}`}>🛡️</span>
            ))}
          </div>
          <small className="muted">{progress?.freezes || 0}/{progress?.max_shields || 3} escudos · racha {progress?.streak || 0} {progress?.broken ? '(rota)' : 'días'}</small>
        </div>
        <p className="fineprint">Un escudo reaviva un día perdido sin gastar chispas. Cómpralo antes de romper la racha: anticiparte sale más a cuenta que reparar.</p>
        {progress?.broken && progress?.can_repair && (
          <button className="ghost-btn wide-btn" onClick={repairShield} disabled={repairing}>{repairing ? 'Reavivando…' : 'Reparar racha · 1 escudo'}</button>
        )}
        <button className="primary-btn wide-btn" onClick={buyShield}
          disabled={buying || (progress?.freezes || 0) >= (progress?.max_shields || 3) || (progress?.chispas || 0) < (progress?.shield_cost || 60)}>
          {buying ? 'Comprando…' : `Comprar escudo · ${progress?.shield_cost || 60} chispas`}
        </button>
        {(progress?.chispas || 0) < (progress?.shield_cost || 60) && (progress?.freezes || 0) < (progress?.max_shields || 3) && (
          <small className="fineprint">Te faltan {(progress?.shield_cost || 60) - (progress?.chispas || 0)} chispas. Escribe hoy para ganar más (cofre diario +5).</small>
        )}
      </div>

      <div className="settings-card">
        <div className="section-head"><h3><Palette size={16} /> Tu estilo</h3></div>
        <div className="field"><span>Tipografía de la app</span><div className="chip-row">{FONT_CHOICES.map((f) => <button key={f.id} className={`size-chip ${style.font === f.id ? 'active' : ''}`} onClick={() => { applyStyle({ font: f.id }); setStyle(activeStyle) }}>{f.label}</button>)}</div></div>
        <div className="field"><span>Tamaño del texto</span><div className="chip-row">{[[0.9, 'Pequeño'], [1, 'Normal'], [1.12, 'Grande']].map(([v, l]) => <button key={l} className={`size-chip ${style.scale === v ? 'active' : ''}`} onClick={() => { applyStyle({ scale: v }); setStyle(activeStyle) }}>{l}</button>)}</div></div>
        <div className="field"><span>Menú</span><div className="chip-row">{[['comfort', 'Cómodo'], ['compact', 'Compacto']].map(([v, l]) => <button key={v} className={`size-chip ${style.density === v ? 'active' : ''}`} onClick={() => { applyStyle({ density: v }); setStyle(activeStyle) }}>{l}</button>)}</div></div>
        <div className="field"><span>Color de acento</span><div className="swatch-row"><button className={`swatch ${!style.accent ? 'active' : ''}`} style={{ background: 'var(--primary)' }} onClick={() => { applyStyle({ accent: '' }); setStyle(activeStyle) }} /><span>Autor</span>{ACCENT_CHOICES.filter(Boolean).map((c) => <button key={c} className={`swatch ${style.accent === c ? 'active' : ''}`} style={{ background: c }} onClick={() => { applyStyle({ accent: c }); setStyle(activeStyle) }} />)}</div></div>
        <div className="field"><span>Burbujas</span><div className="chip-row">{[['soft', 'Redondeadas'], ['editorial', 'Editorial']].map(([v, l]) => <button key={v} className={`size-chip ${style.bubble === v ? 'active' : ''}`} onClick={() => { applyStyle({ bubble: v }); setStyle(activeStyle) }}>{l}</button>)}</div></div>
      </div>

      <div className="settings-card">
        <div className="section-head"><h3><Volume2 size={16} /> Voz con personalidad</h3></div>
        <div className="chip-row">{Object.entries(health?.voiceProfiles || {}).map(([id, p]) => (
          <button key={id} className={`size-chip ${voiceProfile === id ? 'active' : ''}`} aria-pressed={voiceProfile === id} title={p.desc || ''} onClick={() => changeVoice(id)}>{p.label || id}</button>
        ))}</div>
        <div className="switch-row"><div><strong>{health?.voiceProfiles?.[voiceProfile]?.label || voiceProfile}</strong><small>{health?.voiceProfiles?.[voiceProfile]?.desc || 'Acento y ritmo del entrevistador.'}</small></div></div>
        <small className="fineprint">Toca un perfil para seleccionarlo y oír cómo suena al instante.</small>
      </div>

      <div className="settings-card">
        <div className="section-head"><h3><Clock size={16} /> Rutina</h3></div>
        <div className="switch-row">
          <div><strong>Oscuro de noche</strong><small>Entre 20:00 y 7:00 la app cambia sola; el resto del día, clara.</small></div>
          <button role="switch" aria-checked={autoNight} className={`toggle ${autoNight ? 'on' : ''}`} onClick={() => saveAutoNight(!autoNight)}><span /></button>
        </div>
        <div className="switch-row">
          <div><strong>Recordatorio diario</strong><small>Un aviso suave a la hora que elijas (con la app abierta o instalada).</small></div>
          <button role="switch" aria-checked={reminder.enabled} className={`toggle ${reminder.enabled ? 'on' : ''}`} onClick={() => saveReminder({ ...reminder, enabled: !reminder.enabled })}><span /></button>
        </div>
        {reminder.enabled && (
          <div className="field"><span>Hora del recordatorio</span>
            <input type="time" value={reminder.hour} onChange={(e) => saveReminder({ ...reminder, hour: e.target.value || '20:00' })} />
          </div>
        )}
      </div>

      <div className="settings-card">
        <div className="section-head"><h3><Save size={16} /> Partidas</h3><span>{projects.length}</span></div>
        <div className="project-list">
          {projects.map((p) => (
            <div key={p.id} className="project-row">
              <button className="project-main" onClick={() => onOpen(p.id)}>
                <strong>{p.title}</strong>
                <small>{p.author || 'El autor'} · {p.kind === 'article' ? 'Artículo' : 'Libro'}</small>
              </button>
              <button className="small-btn danger-lite" onClick={() => onDeleteProject?.(p.id)} aria-label={`Borrar ${p.title}`}>Borrar</button>
            </div>
          ))}
          {!projects.length && <small className="fineprint">Todavía no hay partidas.</small>}
        </div>
        <button className="ghost-btn wide-btn" disabled={!projects.length} onClick={() => {
          if (!projects[0]) { toast('Aún no hay partidas que descargar', 'error'); return }
          window.location.href = `/api/projects/${projects[0].id}/save`
        }}><Download size={15} /> Descargar partida activa</button>
        <a className="ghost-btn wide-btn" href="/api/backup" download><Lock size={15} /> Descargar copia cifrada de todas las partidas</a>
        <button className="small-btn" onClick={async () => {
          if (!window.confirm('¿Rotar la clave de cifrado? Las copias anteriores dejarán de abrirse.')) return
          try { const r = await post('/api/settings/keys/rotate', {}); toast(`Clave rotada · ${r.rotated} keys recifradas`, 'ok') }
          catch (e) { toast(e, 'error') }
        }}><KeyRound size={14} /> Rotar clave de cifrado</button>
        <textarea rows="3" value={importText} onChange={(e) => setImportText(e.target.value)} placeholder="Pega aquí el JSON de una partida exportada" />
        <button className="primary-btn wide-btn" onClick={importSave}><RefreshCw size={15} /> Importar partida</button>
      </div>

      <div className="settings-card">
        <div className="section-head"><h3><BookOpen size={16} /> Glosario del autor</h3></div>
        <p className="fineprint">Términos que la IA debe respetar tal cual: nombres, lugar, conceptos propios. Uno por línea.</p>
        <textarea rows="3" aria-label="Glosario del autor" value={glossary} onChange={(e) => setGlossary(e.target.value)} placeholder="Ej.: bitácora de vuelo, Casa Verde, maestro Ibera" />
        <button className="small-btn" onClick={saveGlossary}>Guardar glosario</button>
      </div>

      <div className="settings-card">
        <div className="section-head"><h3><ShieldCheck size={16} /> Privacidad</h3></div>
        <div className="switch-row"><div><strong>Modo confidencial</strong><small>Solo Groq y motores locales: Gemini, Edge TTS, el dictado del navegador (Google/Apple) y Gemini Live quedan bloqueados. En modo normal el micrófono usa el reconocedor del móvil. No significa que nada salga del móvil.</small></div><button role="switch" aria-checked={privacy} className={`toggle ${privacy ? 'on' : ''}`} onClick={togglePrivacy}><span /></button></div>
      </div>

      <div className="settings-card">
        <div className="section-head"><h3><KeyRound size={16} /> APIs (BYOK)</h3><small>Cifradas en local</small></div>
        <small className="fineprint">{Object.values(keys).filter((k) => k?.set).length} de {Object.keys(keys).length} proveedores listos. Las configuradas aparecen bloqueadas; toca «Cambiar» solo si vas a reemplazarla.</small>
        {Object.keys(keys).map((p) => {
          const configured = !!keys[p]?.set
          const editing = !configured || !!unlocked[p]
          return (
            <div className="key-row" key={p}>
              <span><i className={configured ? 'status-dot ok' : 'status-dot'}><i /></i>{p}</span>
              {editing ? (
                <input type="password" value={values[p] || ''} onChange={(e) => setValues((v) => ({ ...v, [p]: e.target.value }))} placeholder={configured ? keys[p].masked : 'Pega tu key'} aria-label={`Key de ${p}`} />
              ) : (
                <input type="password" readOnly disabled value={keys[p].masked || 'Configurada'} aria-label={`Key de ${p} configurada, bloqueada`} />
              )}
              {editing ? (
                <button className="small-btn" onClick={() => saveKey(p)} disabled={!values[p]?.trim()}>Guardar</button>
              ) : (
                <button className="small-btn" onClick={() => setUnlocked((u) => ({ ...u, [p]: true }))}>Cambiar</button>
              )}
            </div>
          )
        })}
      </div>

      <div className="settings-foot">
        <button className="ghost-btn" onClick={onGuide}><HelpCircle size={16} /> Ver guía rápida</button>
        <button className="ghost-btn" onClick={() => setShowDiag((v) => !v)}><Gauge size={16} /> {showDiag ? 'Ocultar diagnóstico' : 'Ver diagnóstico'}</button>
      </div>
      {showDiag && <Diagnostics health={health} />}
    </div>
  )
}

function Biblioteca({ projects, onOpen, toast }) {
  const [sel, setSel] = useState(null)
  const [ask, setAsk] = useState(null)
  const [pdf, setPdf] = useState('')
  const [busy, setBusy] = useState('')
  const finished = (projects || []).filter((p) => p.phase === 'ready' || (p.phase_progress?.percent || 0) >= 100)
  const open = async (p) => {
    setAsk(null); setSel(p); setPdf(''); setBusy(p.id)
    try {
      const r = await post(`/api/projects/${p.id}/export`, { formats: ['pdf'] })
      setPdf(r.files?.pdf || '')
      if (!r.files?.pdf) toast('Aún no se pudo generar el PDF', 'error')
    } catch (e) { toast(e, 'error') } finally { setBusy('') }
  }
  return (
    <div className="screen biblioteca">
      <div className="section-head"><h2><BookOpen size={18} /> Biblioteca</h2><span>{finished.length} {finished.length === 1 ? 'libro' : 'libros'}</span></div>
      <p className="muted">Tus obras terminadas. Toca un libro y decide si quieres abrirlo.</p>
      {finished.length === 0 ? (
        <div className="empty-state"><BookOpen size={34} /><strong>Aún no hay libros terminados</strong><span>Cuando termines un libro, aparecerá aquí como una pieza de museo.</span></div>
      ) : (
        <div className="shelf">
          {finished.map((p) => (
            <button key={p.id} className="book-piece" onClick={() => setAsk(p)}>
              <span className="book-3d" style={{ '--c1': p.palette || '#7C5CFC' }}>
                <span className="book-3d-title">{p.title}</span>
                <span className="book-3d-author">{p.author || 'Anónimo'}</span>
              </span>
              <span className="book-meta"><strong>{p.title}</strong><small>{p.author || 'Anónimo'}</small></span>
            </button>
          ))}
        </div>
      )}
      {ask && (
        <div className="modal-scrim" onClick={() => setAsk(null)}>
          <div className="confirm-modal" onClick={(e) => e.stopPropagation()}>
            <div className="confirm-icon"><BookOpen size={26} /></div>
            <strong>¿Abrir «{ask.title}»?</strong>
            <p className="muted">Se generará el PDF y lo verás aquí mismo, sin descargarlo.</p>
            <div className="confirm-actions">
              <button className="ghost-btn" onClick={() => setAsk(null)}>Ahora no</button>
              <button className="primary-btn" onClick={() => open(ask)}>Abrir PDF</button>
            </div>
          </div>
        </div>
      )}
      {sel && (
        <div className="modal-scrim" onClick={() => setSel(null)}>
          <div className="reader-modal" onClick={(e) => e.stopPropagation()}>
            <div className="reader-head"><strong>{sel.title}</strong><button className="icon-btn" onClick={() => setSel(null)} aria-label="Cerrar"><X size={18} /></button></div>
            {busy === sel.id ? <div className="reader-loading">Preparando tu PDF…</div>
              : pdf ? <iframe title={sel.title} src={pdf} className="reader-frame" />
              : <div className="reader-loading">No se pudo abrir el PDF.</div>}
          </div>
        </div>
      )}
      {onOpen && <button className="ghost-btn wide" onClick={() => onOpen(finished[0])} disabled={!finished.length}>Seguir trabajando</button>}
    </div>
  )
}

function Logros({ progress, onRefresh, toast }) {
  const badges = progress?.badges || []
  const level = progress?.level || 1
  const pct = Math.max(0, Math.min(100, progress?.progress || 0))
  const streak = progress?.streak || 0
  const broken = !!progress?.broken
  const canRepair = !!progress?.can_repair
  const mult = progress?.multiplier || 1
  const [repairing, setRepairing] = useState(false)
  const repair = async () => {
    setRepairing(true)
    try {
      const r = await post('/api/progress/repair')
      if (r?.ok) toast(`Racha reavivada · ${r.paid === 'escudo' ? 'usaste un escudo' : 'gastaste chispas'}`, 'ok')
      else if (r?.reason === 'sin_recursos') toast('Necesitas un escudo o 40 chispas para reparar', 'error')
      else if (r?.reason === 'varios_dias') toast('Pasaron varios días: escribe hoy para una racha nueva', 'error')
      else toast('No hay una racha que reparar', 'error')
      await onRefresh?.()
    } catch (e) { toast(e, 'error') }
    finally { setRepairing(false) }
  }
  return (
    <div className="screen logros">
      <div className="section-head"><h2><Trophy size={18} /> Logros</h2><span>{progress?.name || 'Novato'}</span></div>
      <div className="level-ring" style={{ '--pct': `${pct * 3.6}deg` }}>
        <div className="level-ring-inner"><Trophy size={26} /><strong>{level}</strong><small>Nivel</small></div>
      </div>

      <div className="xp-block">
        <div className="xp-top"><span>Nivel {level} · {progress?.name || 'Novato'}</span><strong>{pct}%</strong></div>
        <div className="xp-track"><span style={{ width: `${pct}%` }} /></div>
        <small className="muted">{pct >= 100 ? '¡Subes de nivel!' : `Vas ${pct}% hacia el nivel ${level + 1} · ${fmt(progress?.xp || 0)} XP`}</small>
      </div>

      <div className={`streak-card ${broken ? 'broken' : ''}`}>
        <div className="streak-flame">{broken ? '💔' : '🔥'}</div>
        <div className="streak-main">
          <strong>{broken ? (progress?.last_streak || 0) : streak}</strong>
          <span>{broken ? 'racha perdida' : 'días seguidos'}</span>
          {!broken && mult > 1 && <em className="mult">×{mult.toFixed(1)} XP</em>}
        </div>
        {broken && (canRepair ? (
          <button className="repair-btn" onClick={repair} disabled={repairing}>
            {repairing ? 'Reavivando…' : (progress?.freezes > 0 ? 'Reparar · 1 escudo' : `Reparar · ${progress?.repair_cost} chispas`)}
          </button>
        ) : (
          <small className="streak-note">
            {progress?.missed_days > 1
              ? 'Pasaron varios días. Escribe hoy para arrancar una racha nueva.'
              : 'Sin recursos para reparar. Escribe hoy y empieza de nuevo.'}
          </small>
        ))}
      </div>

      <div className="stat-grid">
        <div className="stat-card"><Flame size={18} /><strong>{streak}</strong><span>días seguidos</span></div>
        <div className="stat-card"><Sparkles size={18} /><strong>{fmt(progress?.chispas || 0)}</strong><span>chispas</span></div>
        <div className="stat-card"><ShieldCheck size={18} /><strong>{progress?.freezes || 0}</strong><span>escudos</span></div>
      </div>

      <div className="rhythm-card">
        <div className="section-head"><h3><Flame size={15} /> Ritmo de la semana</h3><span>{progress?.weekly_sessions || 0} sesiones</span></div>
        <div className="week-bars">
          {(progress?.week_days || []).map((on, i) => (
            <div key={i} className={`week-bar ${on ? 'on' : ''} ${i === progress?.week_today ? 'today' : ''}`}>
              <i style={{ height: on ? '100%' : '16%' }} />
              <span>{['L', 'M', 'X', 'J', 'V', 'S', 'D'][i]}</span>
            </div>
          ))}
        </div>
        <small className="muted">{streak > 0
          ? `${streak} días seguidos${mult > 1 ? ` · ×${mult.toFixed(1)} XP` : ''} · ¡no rompas la racha!`
          : 'Escribe hoy para encender la primera barra.'}</small>
      </div>

      <div className="section-head"><h3>Todos tus trofeos</h3><span>{badges.length}</span></div>
      {badges.length === 0 ? (
        <div className="empty-state"><Trophy size={30} /><strong>Por conquistar</strong><span>Habla, escribe y termina capítulos para desbloquear trofeos.</span></div>
      ) : (
        <div className="trophy-grid">
          {badges.map((b) => (
            <div key={`${b.scope}-${b.code}`} className="trophy-card" title={b.desc}>
              <span className="trophy-icon">{b.icon || '🏅'}</span>
              <strong>{b.name}</strong><small>{b.desc}</small>
            </div>
          ))}
        </div>
      )}
      <div className="week-dots logros-week">
        {(progress?.week_days || []).map((on, i) => <span key={i} className={`${on ? 'on' : ''} ${i === progress?.week_today ? 'today' : ''}`}>{['L', 'M', 'X', 'J', 'V', 'S', 'D'][i]}</span>)}
      </div>
      <small className="muted">{progress?.weekly_sessions || 0} sesiones esta semana · mejor racha {progress?.best_streak || 0} · {fmt(progress?.xp || 0)} XP</small>
    </div>
  )
}

function Avances({ projects, progress, onOpen }) {
  return (
    <div className="screen avances">
      <div className="section-head"><h2><BarChart3 size={18} /> Avances</h2><span>{progress?.name || 'Novato'}</span></div>
      <AuthorProgress progress={progress} />
      <div className="section-head"><h3>Libros en marcha</h3><span>{projects?.length || 0}</span></div>
      {(projects || []).length === 0 ? (
        <div className="empty-state"><BookOpen size={30} /><strong>Sin libros aún</strong><span>Crea tu primer libro y verás aquí su avance.</span></div>
      ) : (
        <div className="advance-list">
          {projects.map((p) => (
            <button key={p.id} className="advance-row" onClick={() => onOpen(p)}>
              <span className="advance-cover" style={{ '--c1': p.palette || '#7C5CFC' }} />
              <span className="advance-copy"><strong>{p.title}</strong><small>{p.phase_progress?.label || p.phase || '—'} · {p.phase_progress?.percent || 0}%</small>
                <Progress value={p.level || 0} label="" /></span>
              <ChevronRight size={18} />
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

function BottomNav({ tab, setTab, theme, toggleTheme, hasProject }) {
  const items = [
    ['inicio', 'Inicio', Library],
    ['avances', 'Avances', BarChart3],
    ['logros', 'Logros', Trophy],
    ['biblioteca', 'Biblioteca', BookOpen],
    ['ajustes', 'Ajustes', SettingsIcon],
  ]
  return (
    <nav className="bottom-nav">
      {items.map(([id, label, Icon]) => (
        <button key={id} className={tab === id ? 'active' : ''} onClick={() => setTab(id)}>
          <Icon size={20} /><span>{label}</span>
        </button>
      ))}
    </nav>
  )
}

export default function App() {
  const [tab, setTab] = useState(() => {
    try {
      const t = localStorage.getItem('libroia-tab')
      return ['inicio', 'entrevista', 'libro', 'ajustes', 'avances', 'biblioteca', 'logros'].includes(t) ? t : 'inicio'
    } catch { return 'inicio' }
  })
  const [projects, setProjects] = useState([])
  const [state, setState] = useState(null)
  const [health, setHealth] = useState(null)
  const [progress, setProgress] = useState(null)
  const [newKind, setNewKind] = useState(null)
  const [showPlan, setShowPlan] = useState(false)
  const [showWizard, setShowWizard] = useState(() => { try { return !localStorage.getItem('libroia-wizard-seen') } catch { return true } })
  const [theme, setTheme] = useState(activeTheme)
  // El modo confidencial vive en App para que Chat y Settings vean el mismo valor.
  const [privacy, setPrivacy] = useState(false)
  const [toasts, setToasts] = useState([])
  const [queued, setQueued] = useState(0)
  const toastSeq = useRef(0)

  useEscape(!!(newKind || showWizard || showPlan), () => {
    if (newKind) setNewKind(null)
    else if (showWizard) setShowWizard(false)
    else if (showPlan) setShowPlan(false)
  })

  const toast = (msg, type = 'ok', action = null) => {
    const err = msg instanceof Error ? msg : null
    const id = ++toastSeq.current
    const item = { id, msg: err ? err.message : String(msg), type, retry: err?.retry || null, action }
    // Como en un juego: entran arriba, se apilan y se van solas. Máximo 3.
    setToasts((list) => [item, ...list].slice(0, 3))
    setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), action ? 9000 : err?.retry ? 7000 : 3200)
  }
  const loadProjects = () => get('/api/projects').then(setProjects).catch(() => {})
  const loadProgress = () => get('/api/progress').then(setProgress).catch(() => {})
  const loadHealth = () => get('/api/health').then((h) => {
    setHealth(h)
    setPrivacy(!!h.privacy_mode)
    if (h.voiceSamples) prefetchSamples(h.voiceSamples, h.voice_profile || '')
    if (h.paletteDetails) {
      skinCatalog = h.paletteDetails
      applySkin(h.skin || activeSkin, h.paletteDetails)
    }
  }).catch(() => {})
  const openProject = async (id) => {
    try {
      const s = await get(`/api/projects/${id}`)
      setState(s)
      try { localStorage.setItem('libroia-last-project', id) } catch { /* sin almacenamiento */ }
      // La paleta del proyecto viaja a portadas/exportaciones, pero no debe
      // pisar la skin global que el autor eligió en Ajustes.
      setShowPlan(s.phase === 'plan_ready')
      setTab('entrevista')
    } catch (e) {
      if (!navigator.onLine) {
        const local = await loadState(id)
        if (local?.project) { setState(local); setShowPlan(local.phase === 'plan_ready'); setTab('entrevista'); return }
      }
      toast(e, 'error')
    }
  }
  const refresh = async () => {
    if (!state?.project?.id) return
    try {
      const s = await get(`/api/projects/${state.project.id}`)
      setState(s); loadProjects(); loadProgress()
      await saveState(s.project.id, s)
    } catch {
      const local = await loadState(state.project.id)
      if (local?.project) setState(local)
    }
  }
  const flushOffline = async () => {
    const ops = await listOps()
    if (!ops.length) { setQueued(0); return }
    if (!navigator.onLine) { setQueued(ops.length); return }
    try {
      const r = await post('/api/sync', { ops: ops.map(({ op_id, path, body }) => ({ op_id, path, body })) })
      for (const item of r.results || []) if (item.ok) await removeOp(item.op_id)
      const left = await countOps()
      setQueued(left)
      if (left < ops.length) {
        toast(`${ops.length - left} ${ops.length - left === 1 ? 'respuesta enviada' : 'respuestas enviadas'} al sincronizar`, 'ok')
        if (state?.project?.id) await refresh()
      }
    } catch { setQueued(ops.length) }
  }
  const deleteProject = async (id) => {
    // Se descarga la partida antes de borrar: el aviso permite deshacer durante 9 s.
    let saved = null
    try { saved = await get(`/api/projects/${id}/save`) } catch { /* sin red: se borra igual */ }
    try {
      await del(`/api/projects/${id}`)
      if (state?.project?.id === id) { setState(null); setTab('inicio') }
      await loadProjects()
      toast('Proyecto eliminado', 'ok', saved ? {
        label: 'Deshacer',
        run: async () => {
          try {
            const r = await post('/api/projects/import', { data: saved })
            await loadProjects(); loadProgress()
            toast('Proyecto restaurado', 'ok')
            if (r?.id) openProject(r.id)
          } catch (e) { toast(e, 'error') }
        },
      } : null)
    } catch (e) { toast(e, 'error') }
  }

  useEffect(() => { loadHealth(); loadProjects(); loadProgress() }, [])
  useEffect(() => {
    if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {})
  }, [])
  const flushRef = useRef(flushOffline)
  flushRef.current = flushOffline
  useEffect(() => {
    countOps().then(setQueued).catch(() => {})
    const onOnline = () => flushRef.current()
    window.addEventListener('online', onOnline)
    flushRef.current()
    return () => window.removeEventListener('online', onOnline)
  }, [])
  useEffect(() => {
    const tick = () => {
      let auto = false
      let reminder = null
      try {
        auto = localStorage.getItem('libroia-auto-night') === '1'
        reminder = JSON.parse(localStorage.getItem('libroia-reminder') || 'null')
      } catch { /* sin almacenamiento */ }
      if (auto) {
        const hour = new Date().getHours()
        const want = hour >= 20 || hour < 7 ? 'dark' : 'light'
        if (activeTheme !== want) { applyTheme(want); setTheme(activeTheme) }
      }
      if (reminder?.enabled && reminder.hour) {
        const now = new Date()
        const hhmm = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`
        const today = now.toISOString().slice(0, 10)
        let fired = ''
        try { fired = localStorage.getItem('libroia-reminder-fired') || '' } catch { /* nada */ }
        if (hhmm === reminder.hour && fired !== today) {
          try { localStorage.setItem('libroia-reminder-fired', today) } catch { /* nada */ }
          toast('Es hora de escribir un poco. Tu entrevistador te espera.', 'ok')
          try {
            if ('Notification' in window && Notification.permission === 'granted') {
              new Notification('LibroIA', { body: 'Es hora de escribir un poco.' })
            }
          } catch { /* sin notificaciones */ }
        }
      }
    }
    tick()
    const timer = setInterval(tick, 30000)
    return () => clearInterval(timer)
  }, [])

  useEffect(() => {
    let id = null
    try { id = localStorage.getItem('libroia-last-project') } catch { /* sin almacenamiento */ }
    if (!id) {
      // Sin partida guardada, las pestañas que necesitan proyecto vuelven a Inicio.
      setTab((current) => (current === 'entrevista' || current === 'libro') ? 'inicio' : current)
      return
    }
    const restore = (s) => {
      if (!s?.project) {
        setTab((current) => (current === 'entrevista' || current === 'libro') ? 'inicio' : current)
        return
      }
      setState(s)
      setShowPlan(s.phase === 'plan_ready')
    }
    if (navigator.onLine) {
      get(`/api/projects/${id}`).then(restore)
        .catch(() => {
          try { localStorage.removeItem('libroia-last-project') } catch { /* nada */ }
          setTab((current) => (current === 'entrevista' || current === 'libro') ? 'inicio' : current)
        })
    } else {
      loadState(id).then(restore)
    }
  }, [])
  useEffect(() => {
    try { localStorage.setItem('libroia-tab', tab) } catch { /* sin almacenamiento */ }
  }, [tab])
  const toggleTheme = () => {
    try { localStorage.setItem('libroia-auto-night', '0') } catch { /* sin almacenamiento */ }
    applyTheme(activeTheme === 'dark' ? 'light' : 'dark')
    setTheme(activeTheme)
    post('/api/settings/skin', { skin: activeSkin }).catch(() => {})
  }

  return (
    <div className="app-shell">
      <div className="phone">
        {showPlan && state ? (
          <PlanScreen state={state} formats={health?.formats} toast={toast}
            onChat={() => { setShowPlan(false); setTab('entrevista') }}
            onDone={async () => { setShowPlan(false); await refresh(); setTab('entrevista') }} />
        ) : (
          <>
            {tab === 'inicio' && <Home projects={projects} onNew={setNewKind} onOpen={openProject} health={health} progress={progress} onGuide={() => setShowWizard(true)} />}
            {(tab === 'entrevista' || tab === 'libro') && !state && <div className="screen loading-screen">Abriendo tu partida…</div>}
            {tab === 'entrevista' && state && <Chat key={state.project.id} state={state} onState={setState} refresh={refresh} onBook={() => setTab('libro')} onEditPlan={() => setShowPlan(true)} toast={toast} queued={queued} setQueued={setQueued} privacy={privacy} />}
            {tab === 'libro' && state && <Book key={state.project.id} state={state} refresh={refresh} onChat={() => setTab('entrevista')} toast={toast} />}
            {tab === 'ajustes' && <Settings health={health} projects={projects} onGuide={() => setShowWizard(true)} onOpen={openProject} toast={toast} refresh={loadProjects} onVoiceChange={(id) => setHealth((h) => ({ ...h, voice_profile: id }))} privacy={privacy} onPrivacyChange={setPrivacy} onDeleteProject={deleteProject} progress={progress} onRefresh={loadProgress} />}
            {tab === 'avances' && <Avances projects={projects} progress={progress} onOpen={openProject} />}
            {tab === 'biblioteca' && <Biblioteca projects={projects} onOpen={openProject} toast={toast} />}
            {tab === 'logros' && <Logros progress={progress} onRefresh={loadProgress} toast={toast} />}
          </>
        )}
        <BottomNav tab={showPlan ? '' : tab} setTab={(v) => { setShowPlan(false); setTab(v) }} theme={theme} toggleTheme={toggleTheme} hasProject={!!state} />
      </div>

      {newKind && (
        <NewProjectModal kind={newKind} health={health} toast={toast}
          onClose={() => setNewKind(null)}
          onCreated={async (s) => { setNewKind(null); setState(s); setTab('entrevista'); await loadProjects() }} />
      )}
      {showWizard && <Wizard onFinish={() => setShowWizard(false)} />}
      {toasts.length > 0 && (
        <div className="toast-stack" aria-live="polite">
          {toasts.map((t) => {
            const badge = /^(insignia|nivel|has subido|xp)/i.test(t.msg)
            return (
              <div key={t.id} className={`toast ${t.type} ${badge ? 'badge' : ''} ${(t.retry || t.action) ? 'sticky' : ''}`} role={t.type === 'error' ? 'alert' : 'status'}>
                {badge && <span className="toast-medal" aria-hidden="true">🏅</span>}
                <span>{t.msg}</span>
                {t.action && <button className="toast-retry" onClick={() => { setToasts((list) => list.filter((x) => x.id !== t.id)); t.action.run() }}>{t.action.label}</button>}
                {t.retry && <button className="toast-retry" onClick={() => { const fn = t.retry; setToasts((list) => list.filter((x) => x.id !== t.id)); fn().catch((e) => toast(e, 'error')) }}>Reintentar</button>}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
