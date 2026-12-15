# LibroIA — Visión y flujo del producto

> Documento vivo. Esta sección recoge **únicamente** lo que el usuario pidió. Las decisiones técnicas (APIs, stack, arquitectura) se documentan en archivos separados una vez verificadas con fuentes actuales.
>
> Estado 2026-11-30: **v1.7.7** (dictado del móvil con envío fluido y corrección no bloqueante, literalidad del audio y del análisis, skin GTA por defecto, orden por uso, latencia y fluidez corregidas; además de micrófono con toque único, selección de voz con un solo toque, chat tipo WhatsApp, keys recordadas y safe-area). El flujo de abajo se cumple con entrevista previa obligatoria, plan editable, guardado tipo partida, «Ponerme al día», multi-proyecto, voz latina por defecto y skins completas. Desde v1.7 las respuestas se pueden grabar en el móvil sin red y sincronizar después; la portada, los visuales, la voz y la exportación siguen necesitando conexión. El modo confidencial **no** implica «nada sale del móvil».

## 1. Objetivo

Aplicación móvil que convierte las ideas de una persona en un **libro profesional y vendible**, usando una entrevista conversacional inteligente. El valor central no es "generar texto", sino **extraer lo mejor de la memoria, la experiencia y el criterio del autor** y darle forma editorial.

Frase guía: *extraer el conocimiento de la cabeza de las personas y convertirlo en un libro que otros quieran leer.*

## 2. Flujo principal (primera apertura)

1. **Pantalla de bienvenida / "¿Qué quieres hacer?"**
   - Escribir un libro.
   - Escribir un artículo.
   - Crear una investigación (futuro).
   - Cada opción se selecciona manualmente con un botón grande tipo Duolingo (`Crear libro`, `Crear artículo`, `Crear investigación — próximamente`).
2. **Al elegir "Crear libro"** → se elige también el **autor** (nombre real, seudónimo o apodo) y se abre una **etapa de chat con un color propio** que identifica visualmente esa fase.
3. **Antes de iniciar** hay una entrevista de descubrimiento obligatoria: tipo de libro, orientación, tono, tema principal e información general. Solo entonces la herramienta **sugiere** capítulos y temas, y marca las etapas internas. El usuario puede aceptar, editar o reordenar.
4. **Entrevista por etapas**. El chat hace preguntas inteligentes, variadas y seleccionadas meticulosamente, basadas en lo que la evidencia y las ventas de libros dicen que funciona. Estudia la conversación en vivo, detecta temas importantes y los desarrolla con contenido interesante.
5. **Check por tema**. Al terminar cada parte, el usuario marca un check ("info concluida") y se pasa al siguiente tema/capítulo/etapa. El progreso es visible y continuo.
6. **Contenido**. Las respuestas se transforman en borradores estructurados, capítulo a capítulo.
7. **Cierre y diseño**. Con una herramienta de diseño integrada (API de generación de arte) se crea la portada y la estética del libro; se exporta para publicación (Amazon KDP y otros).
8. **Guardado**. El usuario puede crear varios proyectos y retomar cada uno exactamente donde lo dejó, como cualquier app normal.

## 3. Etapas internas previstas del libro

| # | Etapa | Propósito | Check de salida |
|---|-------|-----------|-----------------|
| 0 | Perfil del autor | Voz, autoridad, trayectoria, por qué él/ella | Perfil validado |
| 1 | Origen de la idea | Momento disparador, problema que resuelve, promesa | Tesis clara |
| 2 | Dedicatorias y agradecimientos | Personas, deuda emocional, tono | Texto cerrado |
| 3 | Audiencia y promesa | Quién lo leerá, transformación, resultado | Promesa y lector definidos |
| 4 | Arquitectura | Capítulos, temas, arco, ritmo | Índice aprobado |
| 5 | Contenido por capítulo | Anécdotas, evidencia, ejemplos, ejercicios | Capítulo concluido (check) |
| 6 | Cierre | Conclusión, llamado a la acción, recursos | Cierre cerrado |
| 7 | Publicación | Título, subtítulo, descripción, keywords, categoría, precio | Metadata lista |
| 8 | Diseño | Portada, paleta, tipografía, lomo, archivos | Export listo |

> El color del chat cambia por etapa (ver paletas en el trabajo de UX). Cada etapa tiene su propio "personaje-entrevistador" opcional.

## 4. Requisitos funcionales

- [x] Pantalla inicial con selección manual de tipo de obra.
- [x] Chat con burbujas emergentes tipo WhatsApp, fondo relajado, colores cool.
- [x] Elección del formato de pregunta: **texto o audio**.
- [x] Elección del formato de respuesta del usuario: **texto o audio**.
- [x] Audio natural y humano, **no robótico**; existe un personaje por voz y el usuario elige quién lo acompaña.
- [x] Procesamiento de audio → texto **fiel, acertado y constructivo**, listo para reutilizar como dato.
- [x] Entrevista adaptativa: preguntas inteligentes y variadas, estudio en vivo de la conversación.
- [x] Sugerencia inicial de capítulos y temas por capítulo, editable.
- [x] Check manual por tema para concluir y avanzar.
- [x] Múltiples libros guardados con avance persistente.
- [x] Transformación de entrevistas en manuscrito estructurado.
- [x] Herramienta de diseño de portada/estética con APIs de imagen.
- [x] Ingreso de APIs del usuario (BYOK cifrado con Fernet).
- [x] Exportación KDP / EPUB / PDF y portada de imprenta.
- [x] Autor elegido al crear (Personal / Seudónimo / apodo).
- [x] Audio-first: el entrevistador responde tras transcribir, sin play manual; texto siempre visible.
- [x] Análisis en background con especialistas y libro armándose en vivo.
- [x] Varios proyectos simultáneos con avance tipo partida de videojuego.
- [x] «Ponerme al día» general y por capítulo; guardar/importar partida.
- [x] Identidad editorial premium con personalización de colores, fuentes, tamaños y burbujas.
- [x] Modo confidencial y auditoría de uso de IA por proveedor/campo.
- [x] Visuales por capítulo a partir del último audio (ilustración, gráfico o datos), guardados en el manuscrito y exportados en PDF/EPUB, con fallback local si no hay cupo de IA.
- [x] Constancia de autor: racha, objetivo semanal flexible, XP/nivel e insignias, sin competencia entre usuarios ni castigos.
- [x] Voces con personalidad (perfil latino por defecto) y reproducción sin dobles ni latencia; skins completas que cubren toda la interfaz.
- [ ] Artículo e investigación (futuro).

## 5. Requisitos no funcionales

- **Offline-first**: grabar, escribir y marcar checks sin internet; sincronizar después.
- **Latencia percibida baja**: respuesta visible en segundos; audio con streaming cuando sea posible.
- **Privacidad**: el contenido del autor es sensible; cifrado local y control claro de qué se envía a terceros.
- **Confiabilidad**: si un proveedor falla o agota cupo, la app debe seguir funcionando con el siguiente de la cadena.
- **Trazabilidad**: registrar qué pregunta se hizo, por qué y con qué modelo, para auditar la calidad.

## 6. Preguntas abiertas a resolver con investigación

- ¿Qué proveedor de LLM gratuito conviene como principal y cuáles son los fallbacks reales?
- ¿Qué STT y TTS gratuitos dan fidelidad en español y voces humanas creíbles?
- ¿Qué exige realmente KDP hoy (incluida su política de IA) y qué vende?
- ¿Flutter, React Native o nativo, y qué base de datos local?
- ¿Qué framework multiagente open-source soporta human-in-the-loop y modelos gratuitos?
- ¿Cómo enrutar modelos baratos vs modelos de razonamiento fuerte sin romper el personaje?

## 7. Criterio de decisión

> **Usar el mejor disponible para cada tarea; si no está disponible, el segundo mejor mundial; y así sucesivamente.** "Mejor" = calidad medible para la tarea + límite gratuito real + privacidad aceptable + estabilidad de API. Nunca sacrificar la fidelidad de la entrevista por un ahorro marginal.

## 8. v1.5 — cómo quedó el producto

- **Cuatro áreas separadas**: Inicio (tarjetas de proyecto con nivel y %), Entrevista (chat), Libro (manuscrito vivo, portada, publicación) y Ajustes (estilo, privacidad, BYOK, partidas, diagnóstico).
- **La información no se olvida**: autoguardado tras cada respuesta, partida exportable/importable, resumen «Ponerme al día» con ideas y continuación exacta, y vuelta a cualquier tema para reanalizar, reordenar y regenerar integrando todo como una sola pieza.
- **Conversación fluida**: audio por defecto con respuesta automática del entrevistador y texto siempre visible; switch a «Escrito» en cualquier momento sin perder la personalidad de Clara, Mateo, Vega o Sol.
- **Motor editorial en background**: cola SQLite con Archivista, Estructura, Redacción e Integrador. El chat nunca espera al libro; el avance se sondea en `/api/projects/{id}/build`.
- **Identidad y confianza**: estética editorial premium personalizable, modo confidencial (solo Groq/local), telemetría sin contenido y cumplimiento KDP: la app prepara archivos, el autor declara el uso de IA al publicar.

## 9. v1.6 — cómo quedó el producto

- **El audio se convierte también en imagen**: desde cada respuesta se puede pedir un visual para el capítulo; la IA usa el último audio como contexto y el recurso se guarda con pie y texto alternativo. No hay cupo de IA → se compone una pieza local con datos reales del audio (`fallback: true`). El manuscrito y los archivos de exportación lo incluyen.
- **La constancia se mide sin competir**: racha con escudos, semana flexible, XP/nivel de autor, insignias concretas y skins como recompensa. No hay ligas entre usuarios, vidas/corazones ni monedas: escribir por voz es un hábito, no un juego competitivo.
- **La voz tiene personalidad**: perfil `latino` por defecto con voces Edge Neural mexicanas/argentinas, y perfiles `gemini`, `radio` y `neutro`. El texto que acompaña al audio en vivo no dispara un segundo TTS.
- **La apariencia es completa**: siete skins repintan fondo, superficies, texto, botones, burbujas y estados desde tokens; no quedan paneles blancos fijos.
- **Los controles se entienden**: «Pedir un visual», «Ponerme al día», «Mapa del libro y temas», «Guardar ahora (autoguardado activo)» y ayudas contextuales explican qué hace cada botón antes de pulsarlo.

## 10. v1.7.7 — dictado como el teléfono, sin cuadros

- **Reconocedor del móvil**: en modo normal el micrófono usa `SpeechRecognition` (el motor del teléfono: Google en Android, Siri en iOS), con resultado provisional mientras hablas y envío automático al terminar. No añade API ni key; en modo confidencial queda bloqueado y manda Groq/local.
- **Sin confirmaciones bloqueantes**: se retiró el cuadro editable por confianza baja. La transcripción ya enviada deja una nota no bloqueante con «Editar» (rellena el campo para corregir sin perder el turno). La entrevista sigue siendo audio-first.
- **Respaldo más exacto**: `STT_CHAIN` empieza por `groq:whisper-large-v3`; en un audio real del Pixel «La Curiós y Arlo está.» pasó a «La curiosidad lo es todo.» (confianza 0.826, 412 ms). Se calibró `confidence` y se graba un único bloque Opus para que Gemini no rechace el audio como corrupto.
- **Verificación**: `npm run build` OK (`index-Dqv2FZkJ.js` / `index-C7LHILuu.css`), `py_compile` OK, unittest 18/18, smoke test verde y PWA con caché `libroia-v1.7.7`; en el Pixel con Chrome 158: v1.7.7, GTA activa, voz latino, `projects=0`, `lastProject=null`, 0 botones <44 px, 0 textos <12 px, sin overflow ni errores de consola/red.

## 10b. v1.7.6 — lo que dice el autor, literal

- **Palabras intactas**: la transcripción solo normaliza espacios; las muletillas no se borran del texto del autor (solo filtran `golden_lines`). Se retiró el `hint` con el título del tema para no sesgar a Whisper hacia su vocabulario.
- **Citas verificadas**: el analista debe devolver fragmentos exactos y `_verbatim()` los valida contra la respuesta; una respuesta real ya no se interpreta como pregunta a la app.
- **Cuando la voz se oye mal (v1.7.6)**: con `confidence < 0.6` se mostraba la transcripción editable antes de enviar; en v1.7.7 se sustituyó por envío inmediato y corrección no bloqueante. Sin proveedor de STT avisa en vez de inventar texto.
- **GTA y orden por uso**: skin global `gta` por defecto; la paleta del proyecto queda separada y viaja a portadas/exportaciones. Navegación Inicio → Entrevista → Libro → Ajustes, sin cambiar rutas ni contratos API.
- **Fluido y honesto**: `busyRef` y guards de poll evitan envíos dobles; muestras de voz con timeout de 12 s y limpieza de `objectURL`s. Confidencial bloquea Google Web Speech, Edge TTS y Gemini Live y avisa si no queda motor permitido.
- **Consistencia**: `queue_digest()` conserva todos los `turn_id`; racha y progreso comparten el mapa `BETWEEN`; telemetría con `_TELEMETRY_LOCK` y rate limit en las rutas caras.
- **Voces latinas reales**: tres voces del perfil `latino` tenían nombres inexistentes en Edge TTS; caían a Gemini con acento de España y hasta 60 s de espera. Ahora son `es-MX-DaliaNeural`, `es-MX-JorgeNeural`, `es-AR-ElenaNeural` y `es-CO-SalomeNeural`, validadas contra `EDGE_ES_VOICES`; `gemini` también pide acento latinoamericano. `neutro` sigue siendo la única opción con acento de España, y es deliberada.
- **Verificación (v1.7.6)**: build, `py_compile`, unittest 17/17 y smoke test verdes; en el Pixel con Chrome 158: GTA activa, voz latino, `projects=0`, caché `libroia-v1.7.6`, 0 botones <44 px, 0 textos <12 px, sin overflow ni errores de consola/red. STT Groq 3/3 exactas y `/api/answer` 3/3 literales.

## 11. v1.7.5 — el botón de grabar ya responde

- **Un toque para grabar, otro para enviar**: se eliminó el *push-to-talk* que hacía `return` cuando ya estaba grabando. Con manos libres, o mientras el navegador pedía permiso, el botón quedaba rojo pero mudo; ahora `click` alterna iniciar/detener y el deslizamiento solo cancela.
- **Feedback inmediato**: el botón se pone rojo en el mismo toque, «Preparando el micrófono…» pasa a «Escuchando… toca para enviar» y un watchdog de 12 s evita que se quede colgado si el permiso no llega. Los errores de permiso, ausencia de micrófono o micrófono ocupado se explican por separado.
- **Notas sin `Infinity:NaN`**: se espera un chunk antes de parar una grabación muy corta y se valida que la duración sea finita al mostrarla.
- **Verificación**: build, `py_compile`, 8/8 y smoke test verdes. En el Pixel, el primer toque activó `mic-btn stop`, el permiso concedido por CDP mostró «Escuchando» y el segundo toque transcribió y envió la nota. SW `libroia-v1.7.5`.

## 12. v1.7.3 — tocar una voz la elige

- **Un solo gesto**: en el asistente, el nombre y el altavoz de cada persona seleccionan la voz y reproducen su muestra. El altavoz ya no detiene el clic (`stopPropagation`); dejó de haber un elemento interactivo anidado dentro de otro.
- **Muestra coherente**: la muestra se pide con el perfil activo, así que suena como la voz que queda elegida y aprovecha la precarga. En Ajustes, el perfil se marca activo al instante y la cabecera local se actualiza para que no se revierta; si el guardado falla, sí se revierte y se avisa.
- **Verificación**: build, `py_compile`, 8/8 y smoke test verdes; en el móvil, el altavoz de Mateo activó su tarjeta (`aria-pressed=true`) y no aparecieron botones <44 px ni desbordamiento. SW `libroia-v1.7.3`.

## 13. v1.7.2 — cuatro arreglos para el móvil

- **Las keys ya configuradas se respetan**: Ajustes lee `/api/settings/keys`, muestra `Configurada ••••abcd`, bloquea el campo y solo ofrece «Cambiar» cuando el autor quiere reemplazarla. El resumen indica cuántos proveedores están listos; `health.keys` era solo un booleano y dejó de usarse para el formulario. Las keys completas nunca se imprimen ni se documentan.
- **El navegador no tapa los encabezados**: `env(safe-area-inset-top/bottom)` y `100dvh` protegen `.phone`, `.screen`, `.chat-header`, `.bottom-nav`, modales y hojas. Comprobado en Pixel 9 Pro XL: `visualViewport 448×771`, sin desbordamiento, 0 botones <44 px y 0 textos <12 px.
- **Escuchar una voz no espera 5 s**: el backend calienta `VOICE_SAMPLES` en el arranque y `/api/tts` acepta `profile`; la PWA precarga las cuatro muestras y `playSample` aplica el acento antes de guardar el ajuste. Tras calentar: 5/5/2/2 ms por muestra, frente a 2781/3098 ms de `vega/sol` sin calentar.
- **El chat se parece más a WhatsApp**: el `⋮` del header reúne ponerme al día, guardar, manos libres, preguntar, corregir, vivo y ver libro. Salieron la fila de modos y el interruptor VOZ/texto del área de mensajes; entran el composer `+` · campo · micrófono/enviar, el altavoz compacto en el pie de burbuja, el strip de modo activo y la hoja «Adjuntar».SW `libroia-v1.7.2` fuerza el bundle nuevo sin cachear `/api`.
- **Verificación**: `npm run build` OK, `py_compile` OK, unittest 8/8 y smoke test verde. En el teléfono, una respuesta `mode:"chat"` apareció en 2717 ms con `decisions: 0` y `tts_cache_hits: 16`.

## 14. v1.7.1 — la entrevista se siente como WhatsApp

- **La conversación manda**: la entrevista ocurre en una pestaña de chat con burbujas con cola, hora y doble check; notas de voz reproducibles y micro de toque único con medidor real y cancelación al deslizar. No hay un «formulario de preguntas»: el autor escribe o habla igual que en WhatsApp.
- **Manos libres de verdad**: en modo «Manos libres» el micrófono se rearma automáticamente cuando el entrevistador termina de hablar, para aportar conocimiento caminando, en el auto o con audífonos. Comandos de voz cubren guardar, ponerse al día, siguiente, repetir y cambiar de modalidad. `⚠️` el audio de la nota se queda en el teléfono; la transcripción y la respuesta viajan a la nube salvo en modo confidencial.
- **Latencia medible**: `/answer` en `mode:"chat"` devuelve el estado completo en ~1,4–3,1 s (antes 16–23 s) usando la cadena `chat`, sin juez de suficiencia ni borrador inline. `tts_text`/`tts_turn_id` inician la voz en el mismo turno. El análisis editorial pesado y los cuatro especialistas siguen en background.
- **Voz latina sin espera**: Gemini `3.8-flash-tts` es la cabecera de TTS; las repeticiones se sirven desde caché en memoria (~7 ms). La entrevista completa mantiene la cadena de síntesis y el plan derivado del brief también usa la cabecera ligera en modo chat.
- **Dos APIs recomendadas, no tres**: Gemini Developer API para conversación/análisis, TTS, STT avanzado y Live; Groq API para chat rápido, Whisper y modo confidencial. Gemini Free puede usar contenido para mejorar productos → queda fuera del modo confidencial; Groq no retiene inferencias por defecto y permite ZDR.
- **⚠️ Confidencialidad honesta**: «Modo confidencial» = solo Groq y motores locales; **no** significa «nada sale del móvil». Tampoco lo es el guardado local de notas de voz: el texto transcrito se envía igual al Proveedor activo.
