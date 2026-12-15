# LibroIA — estado, reparaciones y traspaso (2026-11-30)

> Documento de trabajo para futuras sesiones. Resume **qué se estaba haciendo**, **qué se reparó**,
> **cómo se verificó** y **qué queda pendiente**. No contiene claves ni secretos: las keys viven
> cifradas en `app/data/.secret.key` (Fernet) y solo se muestran enmascaradas.

---

## 1. Contexto del proyecto

LibroIA es una **PWA audio-first** que convierte las ideas de un autor en un manuscrito listo para
Amazon KDP mediante una entrevista conversacional.

| Capa | Tecnología | Ruta |
|---|---|---|
| Backend | FastAPI + SQLite + worker de 4 especialistas | `app/backend/` |
| Frontend | React 19 + Vite 6 + PWA (SW propio) | `app/frontend/` |
| Datos | `app/data/libroia.sqlite3`, audios, portadas, exports | `app/data/` |
| Documentación | Visión, mejoras, estudio y este traspaso | raíz `libro-ia/` |

**Versión actual: `1.7.10`** (API y service worker). Historial completo en `README.md`.

### Servicios y accesos

| Servicio | Comando | Puerto |
|---|---|---|
| Backend | `cd app\backend; python -m uvicorn main:app --host 0.0.0.0 --port 8000` | 8000 |
| Frontend dev | `cd app\frontend; npm run dev` | 5173 |
| Túnel móvil | `cloudflared tunnel --url http://127.0.0.1:5173 --logfile tunnel.log` | — |

`iniciar.bat` levanta los tres y actualiza `ACCESO-MOVIL.txt` + QR. El túnel es **público y temporal**.

---

## 2. Qué se estaba haciendo antes (sesión con Nemotron)

1. Se pidió un análisis de la app → se listaron ~20 “bugs” del frontend, varios exagerados.
2. Se pidió implementar mejoras + UX de audio tipo WhatsApp → se generó una **reescritura completa**
   de `App.jsx` (≈2.200 líneas) para copiar/pegar.
3. Esa reescritura **nunca se aplicó** (no hay `safeCatch`/`useAudioCleanup` en el código) y **no debe
   aplicarse**: perdería detalles ya probados (catch-up por capítulo, `mode:"chat"` con `tts_turn_id`,
   guards de `busyRef`, `spokenTurns` tras `await play()`, etc.).
4. También se propuso “revocar la blob URL dentro de `VoiceNote`”: **era incorrecto** — la URL la crea
   `Chat` y la guarda en `voiceUrlsRef`; revocarla ahí rompería la reproducción.

**Regla para el futuro:** cambios mínimos y verificados; nada de reemplazar archivos completos.

---

## 3. Reparaciones aplicadas hoy

### 3.1 v1.7.9 — velocidad de notas de voz y memoria

| # | Qué | Archivo | Antes → Después |
|---|---|---|---|
| 1 | Botón de velocidad `1× → 1,5× → 2× → 0,5×` en cada nota del autor, con `playbackRate` inmediato y tiempo restante recalculado | `src/App.jsx`, `src/styles.css` | No existía → funciona en caliente sin recargar |
| 2 | Nota indexada por `turn.id` (respaldo por texto para notas antiguas de IndexedDB) | `src/App.jsx` | Dos frases iguales se pisaban → cada nota es independiente |
| 3 | Poda de `spokenTurns` (máx. 12 proyectos) | `src/App.jsx` | Crecía sin límite → acotado |
| 4 | `releaseMic()` aborta `SpeechRecognition` además de `MediaRecorder` | `src/App.jsx` | Callbacks podían quedar vivos → se abortan |
| 5 | El sondeo de `/build` libera el guard antes del `refresh` largo | `src/App.jsx` | Podía saltarse ticks → no se salta |
| 6 | Caché PWA nueva | `public/sw.js` | `libroia-v1.7.8` → `v1.7.9` |
| 7 | Versión API + nota en README | `backend/main.py`, `README.md` | `1.7.8` → `1.7.9` |

### 3.2 v1.7.10 — reproducción por turno y limpieza

| # | Qué | Archivo | Antes → Después |
|---|---|---|---|
| 1 | Estado de reproducción, progreso y velocidad usan `turn.id` (no el texto) | `src/App.jsx` | Dos burbujas con igual texto compartían play → independientes |
| 2 | No se crean entradas de nota sin audio (dictado del teléfono) | `src/App.jsx` | Entradas `{url:null}` → se omiten |
| 3 | Eliminado `app/data/libroia.db` (0 bytes) | `app/data/` | Archivo basura → borrado (la base real es `libroia.sqlite3`) |
| 4 | Caché PWA y versión API | `public/sw.js`, `backend/main.py`, `README.md` | `v1.7.9` → `v1.7.10` |

### 3.3 Lo que se decidió NO tocar (y por qué)

- **`catch(() => {})` en escrituras locales** (`saveState`, `saveVoiceNote`, `countOps`): son
  best-effort; convertirlas en toasts generaría ruido constante. Solo se mantienen silenciosas ahí.
- **`spokenTurns` global**: se poda, no se elimina; es intencional para no repetir una pregunta ya oída.
- **Reescritura monolítica**: descartada (ver §2).
- **Caché de `voicePreview`**: pequeño y por perfil; no supone fuga relevante.

---

### 3.4 v1.8.0 — la conversación entiende la intención

| # | Qué | Archivo | Antes → Después |
|---|---|---|---|
| 1 | Clasificación de intención por turno (`contenido`, `pregunta_app`, `charla`, `duda`) dentro del mismo análisis | `engine.py` (`analyze_answer`) | Todo se analizaba como material del libro → solo `contenido` lo hace |
| 2 | Campo `reply`: reacción concreta + **una** pregunta ≤25 palabras, con la voz del entrevistador | `engine.py` | El turno devolvía solo `followup` (pregunta seca) → mensaje humano |
| 3 | Enrutado en la API: `pregunta_app` → `platform_answer` (datos reales); `charla`/`duda` → `_side_talk_turn` (no consume tema, no mueve cobertura) | `main.py` | Todo avanzaba el tema → los turnos sociales no lo tocan |
| 4 | Aperturas sin fórmula y reformulación en las dudas | `engine.py` (`HOSTING_STYLE`) | «Para empezar…» → pregunta viva y específica |
| 5 | Las respuestas de ayuda se pueden escuchar (`tts_text`) | `main.py` (`_platform_turn`) | Solo texto → también voz |
| 6 | Marcadores de pregunta a la app más estrictos (fuera «precio»/«portada») | `engine.py` (`is_platform_question`) | Falsos positivos con respuestas reales → corregido |
| 7 | El micrófono detiene el TTS antes de grabar | `src/App.jsx` (`startRecording`) | La transcripción capturaba la voz del entrevistador por el altavoz → silencio primero |
| 8 | El watcher de Vite ignora los temporales del editor | `vite.config.js` | Vite caía con `EBUSY` al editar → estable |

**Prueba creada:** `C:\Users\Andrés Montoya\Documents\APPS de IA\ManifestoApp\tests\conversacion_qa.py`
(ejecuta 7 turnos, verifica que charla/duda/pregunta_app no muevan `asked` ni el progreso, y avisa de
preguntas dobles o aperturas formulaicas).

**Resultado medido (Clara, Mateo, Vega):** 0,6–2,6 s por respuesta; los cuatro turnos no-contenido
dejaron `asked` y el progreso intactos; respuestas del tipo *«Diez años en urgencias y esas
despedidas… ¿esas vivencias toman forma de memorias o buscas otro camino?»*.

**Nota de la prueba en el Pixel:** el aviso `[vite] failed to connect to websocket` es del HMR de Vite
al pasar por el túnel; no afecta a la app. En producción (dist) no aparece.

### 3.5 v1.9.0 — interfaz: avisos, grabación, menos configuración y skins

| # | Qué | Archivo | Antes → Después |
|---|---|---|---|
| 1 | Avisos e insignias arriba, apilados (máx. 3) y con auto-cierre; insignia con medalla | `src/App.jsx` (estado `toasts`), `styles.css` | Un toast abajo sobre el composer → banner superior flotante |
| 2 | Grabación: onda suavizada, contador, pulso del micro, halo del composer, `+` oculto | `src/App.jsx`, `styles.css` | Onda a saltos y sin tiempo → animación fluida con `0:02` |
| 3 | Creación simplificada: fuera paleta de portada, formato KDP y exprés | `src/App.jsx` (`NewProjectModal`) | Modal largo y técnico → 4 campos + 1 interruptor |
| 4 | Seis skins nuevas con tokens completos y pareja claro/oscuro | `backend/config.py`, `src/App.jsx` | 7 skins → 13 |
| 5 | Tipografías Fraunces, Inter, Source Serif 4, Manrope y Space Grotesk | `index.html`, `src/App.jsx` | Solo fuentes del sistema → fuentes actuales con `swap` |
| 6 | Fondo de arranque para las skins nuevas (sin destello) | `index.html` | Solo 4 skins tenían fondo previo → las 13 |
| 7 | El modal envía la paleta de la skin activa al proyecto | `src/App.jsx` | La portada no seguía tu skin → sí |

**Prueba creada:** `C:\Users\Andrés Montoya\Documents\APPS de IA\ManifestoApp\tests\visual_qa.py`
(modal, cuadrícula de skins, aplicación real de Aurora, aviso arriba, grabación y limpieza).

**Resultado medido en Pixel 9 Pro XL:** modal `fields=4`, `switches=1`, sin paleta/formato/exprés; 13 skins;
Aurora pinta `--bg #070B14` y `--primary #4ADE80`; aviso `top=10`; grabación con `0:02`, 18 barras y estado
`micStop`. Los proyectos de prueba se eliminaron (solo se borran los que empiezan por `QA visual`).

---

### 3.6 v1.10.0 — continuidad, deshacer y guía

| # | Qué | Archivo | Antes → Después |
|---|---|---|---|
| 1 | Retomar pestaña, proyecto y capítulo al recargar | `App.jsx`, `Book` | Volvía a Inicio → abre donde estaba (con estado de carga) |
| 2 | Deshacer borrado: descarga la partida, borra y restaura desde `/import` | `App.jsx` (`deleteProject`), `Settings` | Borrado definitivo → aviso «Deshacer» 9 s |
| 3 | Tutorial de 3 pasos y consejo en el primer chat | `App.jsx` (`WIZARD_STEPS`, `.tip-strip`) | 6 pasos → 3; sin consejo → consejo descartable |
| 4 | Chip «Nuevo mensaje ↓» y no arrastrar el scroll si lees arriba | `Chat` | Auto-scroll siempre → solo si estás abajo |
| 5 | Tocar la burbuja detiene/repite la voz | `Bubble`, `Chat` | Solo el altavoz del pie → toda la burbuja |
| 6 | Recordar velocidad de notas | `Chat` (`libroia-voice-rate`) | Volvía a 1× → conserva la elegida |
| 7 | Pausa/reanudación de grabación (MediaRecorder) | `Chat` | Solo grabar/detener → pausa disponible |
| 8 | Previsualización de skins como mini chat | `Settings`, CSS | Muestras de color → mini chat por skin |
| 9 | Oscuro de noche y recordatorio diario | `Settings`, `App` | Manual → automático 20:00–7:00 + aviso opcional |
| 10 | Plantillas de plan (3 actos, 5 pasos, arco) | `PlanScreen` | Empezar de cero → plantilla editable |
| 11 | Miniaturas de portada antes de generar | `Book` | Solo chips de estilo → 3 previews |
| 12 | Modo enfoque con meta de sesión y nav oculta | `Book`, CSS | Editor normal → foco con progreso |
| 13 | Preflight de exportación con «Exportar igualmente» | `Book` | Exportaba y fallaba después → avisa antes |

**Límites honestos:** el recordatorio solo se dispara con la app abierta o instalada (PWA sin servidor de push);
la pausa de grabación aplica al audio completo, no al dictado del sistema; deshacer restaura la partida como
proyecto nuevo (nuevo `id`, mismo contenido).

**Pruebas creadas:** `tests/undo_qa.py` (save → delete → import) y `tests/ux_qa.py` (consejo, enfoque, portada,
preflight, skins, borrado con deshacer y persistencia). Resultado en Pixel: todo en verde; `undo_qa` restaura
2 turnos y el mismo título.

---

### 3.7 v1.10.1 — grabación continua y onda animada

| # | Qué | Archivo | Antes → Después |
|---|---|---|---|
| 1 | Dictado continuo con reapertura automática y texto acumulado | `App.jsx` (`startDeviceSpeech`) | `continuous=false` + envío en `onend` cortaba a los segundos → sigue hasta que el autor detiene |
| 2 | Onda animada durante el dictado | `App.jsx`, `styles.css` | Barras estáticas → `waveBar` + medidor suave |
| 3 | Detener con grabación pausada o entre reinicios | `App.jsx` (`stopRecording`) | Podía quedar grabando → cierra con lo dictado |
| 4 | Caché PWA y versión | `sw.js`, `main.py` | `1.10.0` → `1.10.1` |

**Causa raíz:** el reconocedor del teléfono no es un grabador; entrega una frase y termina. El código lo trataba como “fin de la nota” y enviaba. Ahora se trata como una sesión que puede pausarse sola y reabrirse.

**Límite:** durante el dictado la onda es una animación (Web Speech no expone niveles); con `MediaRecorder` (modo confidencial) sí refleja el micrófono real.

**Verificación (`tests/record_qa.py`):** a los 2 s y a los 10 s `recording=true`, temporizador `0:02`/`0:10`, `animationName=waveBar`, 0 burbujas enviadas; al detener, transcripción y envío. Capturas `v4-01-grabando-10s.png` y `v4-02-detenido.png`.

---

## 4. Cómo se verificó

### 4.1 Build y servicios

```powershell
cd app\frontend ; npm run build
# dist/assets/index-BWctenqd.js · index-fXGB64Yn.css
```

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health   # version 1.7.10
Invoke-WebRequest  http://127.0.0.1:5173/            # 200
```

### 4.2 Prueba de escritorio (Chrome headless, 448×900)

Script: `C:\Users\Andrés Montoya\Documents\APPS de IA\ManifestoApp\tests\cdp_smoke.py`

```powershell
python tests\cdp_smoke.py https://<tu-tunel>.trycloudflare.com
```

Resultado: Inicio 448 px sin desbordes; 0 botones <44 px; 0 textos <12 px; creación de libro; chat;
burbuja del autor + respuesta nueva del entrevistador; nota de voz con `1×/1.5×/2×`; **0 errores de
consola**; proyecto de prueba eliminado.

### 4.3 Prueba en el dispositivo real (Pixel 9 Pro XL)

Requisitos: ADB en el PATH y el teléfono emparejado por WiFi (`Depuración inalámbrica`).

```powershell
adb devices
adb forward tcp:9333 localabstract:chrome_devtools_remote
python tests\cdp_phone.py https://<tu-tunel>.trycloudflare.com 9333
```

Resultado (Android 17, Chrome 158):

| Comprobación | Resultado |
|---|---|
| Viewport | 448 × 827, DPR 2,25, `scrollWidth=448` |
| Objetivos táctiles | 0 botones <44 px · 0 textos <12 px |
| Micrófono | Permiso concedido; grabación inicia/termina; **transcripción real** “cualquiera” |
| Nota de voz | Velocidades `1× → 1,5× → 2×`; reproducción real al 41 % con icono de pausa |
| Errores de consola | 0 |
| Limpieza | Proyecto de prueba eliminado |

> Nota: el test usa `Browser.grantPermissions` (audioCapture) y `appops set com.android.chrome
> RECORD_AUDIO allow`; el WebSocket CDP necesita `suppress_origin=True` porque Chrome rechaza el
> handshake con cabecera `Origin`.

### 4.4 Evidencia

- `tests/artifacts/phone-01-inicio.png` … `phone-05-nota-voz.png`
- `tests/artifacts/01-inicio.png`, `03-chat.png`, `04-chat-respuesta.png`, `05-nota-voz.png`

---

## 5. Estado actual y cómo arrancar

| Recurso | Valor |
|---|---|
| Versión | `1.10.1` |
| Backend | `http://127.0.0.1:8000` (corriendo) |
| Frontend | `http://127.0.0.1:5173` (corriendo) |
| Túnel | `https://dennis-bedroom-courtesy-campaigns.trycloudflare.com` (temporal) |
| ADB | `C:\Users\Andrés Montoya\TV tools\platform-tools` (en PATH de usuario) |
| Dispositivo | Pixel 9 Pro XL · `192.168.1.242:34193` |

**Para reiniciar todo:** doble clic en `iniciar.bat` (backend + frontend + túnel + QR).
**Para el móvil:** abrir la URL del túnel en Chrome; si la PWA estaba instalada, cerrarla y abrirla
para que tome `libroia-v1.7.10`.

### Reversión

```powershell
cd app\frontend\src
copy App.jsx.bak-20261130 App.jsx
copy styles.css.bak-20261130 styles.css
cd ..\public ; copy sw.js.bak-20261130 sw.js
cd .. ; npm run build
```

---

## 6. Pendientes priorizados

### Alto valor

1. **Probar el TTS audible y el manos libres** en el teléfono (requiere oído humano).
2. **Export KDP de extremo a extremo**: generar PDF, PDF_KDP, EPUB y portada de un libro de prueba y
   revisar archivos (hoy no se revalidó en esta sesión).
3. **Partir `App.jsx`** (≈2.088 líneas) en `components/`, `hooks/` y `stores/` **sin cambiar
   comportamiento**: hacerlo por extracción mecánica y con la prueba CDP como red.
4. **Tests de frontend** con Vitest + Testing Library para `offline.js`, `api.js` y `voicePreview.js`
   (hoy solo hay prueba E2E por CDP).

### Medio

5. Mensaje único (no toast por evento) cuando `localStorage` está lleno: hoy solo hay `console.warn`.
6. Accesibilidad: `aria-live` en la transcripción y en el estado de grabación.
7. Revisar el `voiceNoteMap` con doble clave (id y texto): duplica referencias; aceptable, pero puede
   simplificarse cuando ya no haya notas antiguas guardadas por texto.
8. Limpieza de `tests/artifacts/*.png` si se quiere mantener el repo ligero.
9. **Servir el `dist` desde FastAPI** (con fallback SPA) y apuntar el túnel a `:8000`: quita el aviso
   `[vite] failed to connect to websocket` del HMR en el móvil y prueba el bundle real de producción.
10. Añadir a `conversacion_qa.py` una comprobación de que el turno de duda **reformula** y no repite la
    pregunta textual (hoy se valida a ojo).

### Bajo / decisiones de producto

9. “Investigación” sigue deshabilitada (decisión de producto).
10. Modo confidencial **no** significa “nada sale del móvil”: usa Groq y motores locales en la nube.
11. La portada con arte IA requiere tier de pago; el fallback editorial local ya funciona.
12. El túnel es público: no compartirlo con entrevistas confidenciales.

---

## 7. Convenciones para la próxima sesión

1. **No pegar archivos completos**: usar parches mínimos y reconstruir.
2. **Bumpear** `CACHE` en `public/sw.js` y `version` en `backend/main.py` cuando cambie el frontend.
3. **Verificar siempre** con `npm run build` + `cdp_smoke.py`; en dispositivo con `cdp_phone.py`.
4. **No ejecutar `smoke_test.py`** sin querer: crea y borra proyectos y deja XP/racha en la base real.
5. Detener el dev server de Vite **antes de editar** `App.jsx`: el escritor atómico crea un archivo
   temporal y el watcher de Vite puede caer con `EBUSY` (pasó hoy; se reinició sin consecuencias).
6. No incluir claves en documentos, capturas ni commits.

---

## 8. Registro de archivos tocados hoy

| Archivo | Cambio | Respaldo |
|---|---|---|
| `app/frontend/src/App.jsx` | notas de voz, silencio del TTS, avisos arriba, grabación, modal simple, skins, persistencia, deshacer, enfoque, plantillas, preflight y rutina | `App.jsx.bak-20261130` |
| `app/frontend/src/styles.css` | `.voice-rate` (contraste en ambos lados) | `styles.css.bak-20261130` |
| `app/frontend/public/sw.js` | caché `libroia-v1.10.1` | `sw.js.bak-20261130` |
| `app/frontend/index.html` | fuentes de Google y fondo de arranque de las 13 skins | — |
| `app/frontend/vite.config.js` | `server.watch.ignored` para temporales del editor | — |
| `app/frontend/dist/` | build final (`index-dfZgl1zG.js` / `index-CEIGjsON.css`) | — |
| `app/backend/config.py` | seis paletas nuevas | — |
| `app/backend/main.py` | versión `1.10.0`, enrutado por intención, TTS en ayuda | — |
| `app/backend/engine.py` | `intent`/`reply` en el análisis, estilo sin fórmulas, marcadores de ayuda | — |
| `app/data/libroia.db` | eliminado (0 bytes) | — |
| `README.md` | secciones v1.7.9, v1.7.10, v1.8.0, v1.9.0 y v1.10.0 | — |
| `C:\...\ManifestoApp\tests\cdp_smoke.py` | prueba E2E escritorio | — |
| `C:\...\ManifestoApp\tests\cdp_phone.py` | prueba E2E dispositivo (ADB + CDP) | — |
| `C:\...\ManifestoApp\tests\conversacion_qa.py` | prueba de naturalidad y de no-avance del tema | — |
| `C:\...\ManifestoApp\tests\visual_qa.py` | prueba visual: modal, skins, aviso y grabación | — |
| `C:\...\ManifestoApp\tests\undo_qa.py` | guardar → borrar → restaurar | — |
| `C:\...\ManifestoApp\tests\ux_qa.py` | consejo, enfoque, portada, preflight, deshacer y persistencia | — |
| `C:\...\ManifestoApp\tests\record_qa.py` | grabación de 10 s, onda animada y envío al detener | — |
