# LibroIA v1.6 — mejoras propuestas

> Estado: mejoras 1–8 implementadas y verificadas en **v1.7.0** (`smoke_test.py` verde, `test_core.py` 5/5, `npm run build` correcto). La mejora 7 se resolvió con la **opción C híbrida** decidida el 2026-11-30. El modo confidencial mantiene su significado actual (solo Groq y motores locales en la nube): **no** significa «nada sale del móvil».

## 1. Visuales por capítulo

- Tras una respuesta (normalmente un audio), el autor pulsa **«Pedir visual»** y elige *Ilustración*, *Gráfico* o *Datos*; puede añadir una instrucción libre.
- El backend usa el **último audio/turno como contexto** (`visuals.extract_data` + `build_prompt`), genera la imagen con la cadena de proveedores y la guarda en `ASSET_DIR`.
- El recurso se expone por `/api/files/{name}`, se guarda en la partida (`chapter_assets`, formato `libroia-save-v1.6`) y se inserta en el **PDF interior/KDP y el EPUB** con pie y texto alternativo (`html.escape` + `RLImage`/`KeepTogether`).
- Si no hay cupo de IA (`429/402`) se compone una pieza **local con los datos reales del audio**: `source=local`, `fallback=true`. Nunca bloquea la entrevista y se indica en la tarjeta.
- Se puede quitar un visual desde chat y desde «Libro → Manuscrito» (`DELETE /api/projects/{pid}/visual/{asset_id}`).

## 2. Sistema de logros y constancia (investigación + diseño)

### Qué se estudió

- **Duolingo**: racha diaria con icono de fuego, *Friend Streak*, ligas semanales por XP, insignias por objetivos, avatares, gemas y notificaciones personalizadas con un algoritmo de bandidos multi-brazo.
- **Streaks** (Apple Design Award): «no rompas la cadena», frecuencia flexible por tarea (no todo debe ser diario), estadísticas de racha actual y mejor, widgets visibles, temas y responsabilidad compartida.

### Qué se descarta y por qué

- **Ligas entre usuarios**: LibroIA es una experiencia solitaria y confidencial; introducir competencia con desconocidos añadiría ruido, presión y un backend social que el producto no necesita.
- **Vidas/corazones**: castigar al autor por un día malo es contraproducente cuando escribir un libro es un proyecto largo.
- **Monedas virtuales**: no hay nada que comprar; sería decoración sin valor.

### Mecánica adaptada a LibroIA

1. **Racha de Autor** (🔥): días consecutivos con al menos **una respuesta aceptada** (audio o texto). Se cuenta por fecha local del dispositivo: el cliente envía `local_day` y el backend lo normaliza con `date.fromisoformat(local_day[:10])`.
2. **Escudo de racha** (🛡️): se gana automáticamente cada 7 días; si se omite un día se consume un escudo y la racha sigue viva (máximo 2). Evita culpa y abandono.
3. **Objetivo semanal flexible**: 3 sesiones productivas por semana, sin exigir qué día. Tomado de Streaks.
4. **XP y Nivel de Autor**: XP por respuesta útil, tema concluido, capítulo avanzado y palabras acumuladas. Niveles `Novato`, `Narrador`, `Escritor`, `Maestro`, `Leyenda`, visibles en Inicio.
5. **Insignias concretas**: primera respuesta, primer audio, cautela (pregunta de seguimiento), primer visual, portada, primera exportación, catch-up, modo confidencial, hitos de palabras y de racha.
6. **Skins como recompensa**: los logros conectan con la personalización (p. ej. Duo con racha, GTA al cerrar el primer capítulo). Hoy las siete paletas están disponibles desde Ajustes.
7. **Feedback inmediato**: toast breve con la insignia ganada tras responder, catch-up, portada, exportación o privacidad; barra discreta. No interrumpe la entrevista.

### Persistencia final (corregida respecto al diseño inicial)

- **No se guarda en `settings` ni en `projects.meta_json`**: ese blob se reescribe desde la API y el worker sin locking, así que los logros se perderían o se sobrescribirían.
- Tablas dedicadas en SQLite: **`progress`** (contador global del autor), **`streak_days`** (días productivos y escudos) y **`achievements`** (insignias por ámbito/código). Helpers en `db.py`; reglas en `game.py` (`record_answer`, `sync_stats`, `record_event`, `book_completed`, `level_for`).
- `/answer` devuelve `progress_delta`; `/check`, `/catchup`, `/cover`, `/export` y `/api/settings/privacy` sincronizan logros. `/api/progress` alimenta el panel «Tu constancia» en Inicio.

## 3. Voces con personalidad

- Perfil **`latino` por defecto**: `es-MX-DaliaNeural`, `es-MX-JorgeNeural`, `es-AR-ElenaNeural`, `es-CO-SalomeNeural` (Edge Neural, acento y ritmo latinos). **Corrección v1.7.6:** los nombres originales de esta nota (`JulioNeural`, `PaulinaNeural`, `BernardoNeural`) no existen en Edge TTS; fallaban en silencio y sonaban con acento de España al caer a Gemini.
- Perfiles `gemini`, `radio` y `neutro` seleccionables en Ajustes; `/api/settings/voice` persiste el perfil y `/api/health` lo reporta.
- `/api/tts` pasa la `key` del personaje a `synthesize` y devuelve la cabecera `x-provider` real (verificado: `edge-tts:es-MX-DaliaNeural`).
- Nota: Gemini TTS rechazó `languageCode` dentro de `generation_config.speech_config`; el acento se controla eligiendo proveedor/voces Edge Neural, no ese parámetro.

## 4. Audio sin dobles ni latencia

- Cola de reproducción en `Chat` con `speakingId`, `abortRef` y `genRef`; al llegar una respuesta nueva se cancela la anterior (`audioRef`, `speechSynthesis` y PCM en vivo).
- `spokenTurns` se marca solo después de `await a.play()` o del fin del fallback; el botón «Escuchar» no vuelve a hablar un turno ya oído.
- «Texto sin audio» y «Hablar en vivo» llaman a `stopAudio()`. En vivo, el texto que acompaña al PCM se muestra pero **no** dispara TTS: el backend ya envía el audio del mismo turno.
- Cambio de modo medido en v1.5: ~484 ms; sin regresiones en v1.6.

## 5. Skins completas

- Siete paletas en `config.py:PALETTES`: `editorial`, `duo`, `gta`, `sober`, `noche`, `atelier` y alias `cool`.
- `paintTheme` reescribe **todos** los tokens desde la paleta (`--bg`, `--surface`, `--surface-alt`, `--primary`, `--on-primary`, `--ink`, `--muted`, `--line`, `--accent`, `--on-accent`, `--ok`, `--danger`, `--live`, `--overlay`, `--backdrop`, `--bubble-*`, `--stage-*`). No quedan `#fff` fijos ni sobrescrituras de burbujas en `[data-theme='dark']`.
- `/api/settings/skin` persiste la skin; Ajustes muestra una cuadrícula con seis muestras por paleta y estado activo.

## 6. Botón ambiguo de la entrevista

- El botón de envío tenía un ícono sin etiqueta y un significado distinto según el modo. Ahora lleva `title`/`aria-label` dinámicos: «Enviar respuesta al entrevistador», «Preguntar a la app» o «Enviar corrección al capítulo».
- «Temas» → **«Mapa del libro y temas»**; «Guardar partida» → **«Guardar ahora (autoguardado activo)»**; «Ponerme al día» explica que es un resumen en audio.
- El switch VOZ/Texto usa `aria-pressed` y el encabezado muestra `Hoy · modo VOZ|texto`; «Hablar en vivo» advierte que desactiva la reproducción automática.

## 7. ¿Dónde se procesa la información? — propuesta pendiente de decisión

Hoy el audio se transcribe y se procesa **en la nube** (Groq Whisper → Gemini) y el manuscrito vive en SQLite en el servidor. Para móvil con cobertura irregular, se proponen tres esquemas. **No he elegido ninguno: necesito tu decisión.**

| Opción | Cómo funciona | Ventajas | Costes / riesgos |
|---|---|---|---|
| **A. 100 % nube (estado actual)** | Grabar → subir audio → STT/LLM en servidores → guardar en SQLite. | Cero trabajo extra, mismos modelos, sync inmediata entre dispositivos. | Sin internet no se puede avanzar; el audio sale del móvil; latencia ligada a la red. |
| **B. Todo local en el móvil** | STT y modelo pequeño en el teléfono (Whisper.cpp / Gemma nano); SQLite local; nube solo para exportación. | Funciona sin red; privacidad máxima; sin coste por llamada. | Modelos y voces peores, descarga de cientos de MB, batería caliente, y el libro dejaría de estar disponible desde otro dispositivo. |
| **C. Híbrido (recomendación preliminary)** | **Caché local en el móvil + procesamiento pesado en background en la nube.** Grabas y ves el texto/partida al instante desde la caché local; la transcripción, el análisis y los visuales se encolan en la nube (SQLite `jobs` ya existente) y se sincronizan cuando hay red. Modo confidencial = solo Groq/local. | Respuesta inmediata y offline para leer/continuar; calidad de los modelos actuales; sin duplicar motores en el teléfono; aprovecha la cola ya construida. | Hay que implementar caché local y reconciliación (qué pasa si editas offline y el servidor también cambia). Más complejo que A, mucho más ligero que B. |

**Recomendación:** la **C**, porque mantiene la calidad editorial y el audio-first sin exigir red en cada interacción, y reutiliza la cola de trabajos y las partidas exportables que ya existen. La B solo tendría sentido si la privacidad offline fuera un requisito duro; la A es la más simple pero deja la experiencia incompleta en el móvil.

**Decisión del usuario (2026-11-30): opción C — híbrida.** Queda pendiente definir si el modo confidencial se refuerza a «nada sale del móvil»; por ahora se mantiene su significado actual (solo Groq y motores locales en la nube).

### Plan derivado para v1.7 (implementado)

1. **Caché local en el móvil**: persistir estado de partida, turnos y borradores en IndexedDB/localStorage con el mismo esquema que `/api/projects/{id}`; lectura inmediata al abrir, incluso sin red.
2. **Cola de acciones offline**: grabar audio o escribir una respuesta encola el pago local con un `op_id` estable; el backend expone `POST /api/projects/{id}/sync` con `op_id` para que reintentos no dupliquen STT/LLM ni respuestas.
3. **Reconciliación**: el servidor conserva `updated_at` por entidad; la caché local guarda un `cursor`; al volver la red se aplican primero las operaciones locales y después se refresca el estado. Un avatar de «sincronizando / sin conexión» lo hace visible sin interrumpir la entrevista.
4. **Procesamiento pesado en background**: lo ya existente (`jobs` + worker) se usa tal cual para transcripción, análisis y visuales; la UI solo espera al resultado cuando el autor pide el visual o exporta.
5. **Partidas portables**: extender `libroia-save-v1.7` con el cursor y la cola de operaciones pendientes para que una partida exportada siga siendo consistente al importarla en otro dispositivo.

## 8. Robustez, coste y calidad (paquetes 1, 3, 5, 6 y cierre)

- **Fiabilidad:** `ClosingConnection` cierra de verdad, `PRAGMA synchronous=NORMAL`, migraciones con `schema_meta` (v3), `patch_meta()` con `meta_rev` para que API y worker no se sobrescriban, `reclaim_jobs()` recupera trabajos atascados al arrancar, `/livez` y `/readyz`.
- **Idempotencia:** `Idempotency-Key`/`op_id` en `/answer`, tabla `idempotency`, reenvíos con el mismo `op_id` devuelven la respuesta original sin duplicar turnos ni XP. `/api/sync` replaya respuestas grabadas sin red.
- **Coste:** `usage_ledger` por proveedor/campo/tokens con coste orientativo, `/api/usage`, presupuesto diario opcional, timeouts por campo, enfriamiento de modelos caídos (incluido 404), coalescer de digests y caché de embeddings acotada a 512 entradas.
- **UX:** errores con botón «Reintentar», Escape cierra capas, foco visible, `aria-live` en avisos, sin flash de tema al cargar, guía de micrófono, comandos de voz («guardar partida», «ponerme al día», «abrir libro», «cambiar a texto/voz»).
- **Editorial:** glosario del autor inyectado en el contexto de todos los modelos, limpieza de ASR (muletillas y palabras repetidas), lectura beta con regla local de respaldo y declaración de IA editable para KDP.
- **Seguridad y copias:** CORS restringido por defecto, allowlist en `/projects/import`, validación de `/api/files/{name}`, Vault con permisos 0600, rotación de clave y `/api/backup` (SQLite + WAL cifrado con Fernet).

## Verificación v1.7

- `python -m py_compile config.py db.py engine.py game.py visuals.py providers.py export.py pipeline.py main.py smoke_test.py test_core.py`: correcto.
- `python -m unittest -v test_core`: 5/5 (transcripción, `local_day`, vault, `patch_meta`, glosario).
- `python -u smoke_test.py`: verde en v1.7; partida `libroia-save-v1.7`.
- Doble POST con el mismo `op_id`: 4 turnos y XP idénticos; `/api/sync` idempotente y con rutas no soportadas rechazadas; `/readyz` con `stuck_jobs=0`.
- `npm run build`: correcto (`index-DpwddhP3.js`, CSS 31,52 kB); service worker `libroia-v1.7.0` con assets con hash cacheados.
- Auditoría móvil CDP 448 × 1000 (dpr 2,25) sobre el `dist` real: 0 botones <44 px y 0 textos <12 px en Inicio, Ajustes, Libro y Publicar; 7 skins y 4 voces, sin desbordes ni errores de consola. KDP: declaración generada y editable en el `textarea`, «Comprobar antes de subir» avisa de lo pendiente; lectura beta y checklist presentes. Bandeja llena → aviso «1 respuesta guardada en el móvil · se enviarán solas». 16 llamadas API proxyadas sin incidencias.

## Verificación v1.6

- `python -m py_compile config.py db.py game.py visuals.py providers.py export.py pipeline.py main.py smoke_test.py`: correcto.
- `npm run build`: correcto (bundle `index-BvR6L21V.js`, CSS 30,32 kB).
- `python -u smoke_test.py`: verde. Health `1.6.0`, 32 capacidades, 7 paletas, 4 voces; create/answer 200; racha 1, insignias `first_answer`/`first_audio`; visual fallback local `model=local` servido y exportado; progreso `Nivel 1 Novato`/`Nivel 2 Narrador`, XP > 0; voice/skin POST 200; TTS `edge-tts:es-MX-DaliaNeural`; partida `libroia-save-v1.6` con `chapter_assets`.
- Auditoría móvil CDP 448 × 1000 (dpr 2,25): bundle de producción sin desbordes, 0 botones <44 px, 0 textos <12 px, 7 skins y 4 voces visibles; skin `noche` repinta todos los tokens y voz `radio` se aplica, con restauración a `editorial`/`latino`; 13 llamadas API sin errores y consola limpia. Detalle y matiz del túnel en `README.md` (sección «Verificación final»).
