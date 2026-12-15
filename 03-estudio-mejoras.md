# LibroIA — estudio de mejoras candidatas (2026-11-30)

Fuente: cuatro estudios cruzados — auditoría backend/API, auditoría frontend/PWA, benchmark de herramientas similares (Wispr Flow, Otter, Google Docs voice, ChatGPT voice, Sudowrite, Novelcrafter, Jasper, Scrivener, Vellum, Atticus, Reedsy, KDP, Duolingo, Streaks) y buenas prácticas técnicas. Se descartó lo ya implementado en v1.6 y lo que requiere infraestructura ajena (ligas sociales, modelos propios, CRM, video).

> **Resultado (2026-11-30):** el usuario eligió los 8 paquetes; todos quedaron implementados en **v1.7.0**. La decisión 7 fue la **opción C híbrida** (caché local + nube). Paquete 1: CORS/rate limit/import allowlist/Vault/rotación/backup WAL cifrado/migraciones. Paquete 2: idempotencia, lease y `meta_rev`. Paquete 3: ledger, presupuesto, timeouts, enfriamiento, coalescer y LRU de embeddings. Paquete 4: IndexedDB + `/sync` + SW con assets con hash. Paquete 5: errores con reintento, Escape, foco, sin flash, micrófono y comandos de voz. Paquete 6: ASR, glosario, lectura beta. Paquete 7: checklist KDP y declaración de IA. Paquete 8: `unittest` + smoke test + auditoría móvil (detalle en `README.md`).

Los hallazgos se agruparon en paquetes para poder elegir por bloques coherentes. El esfuerzo es S (horas), M (días), L (semana+).

## Paquete 1 — Seguridad, secretos y backups **[recomendado]**

- CORS fijo a orígenes propios + rate limit en endpoints que gastan keys (`/tts`, `/visual`, `/cover`, `/answer`).
- `/api/files/{name}`: allowlist de nombre, `resolve()` y comprobación de que quede dentro de las carpetas permitidas.
- `/projects/import`: allowlist de columnas por tabla, transacción `BEGIN/COMMIT`, sin INSERT construido con claves del JSON.
- `.secret.key`: permisos 0600/ACL, ruta separada de la BD, error accionable si falta, rotación con re-cifrado; backups cifrados.
- WAL + `VACUUM INTO` diario, tabla `schema_meta` con versión y migraciones `ALTER TABLE` incrementales.
- *Esfuerzo:* M · *Beneficio:* evita robo de keys, traversal, importaciones corruptas y pérdida total del libro. Invisible pero crítico: el túnel es público.

## Paquete 2 — Idempotencia y cola robusta **[recomendado]**

- `Idempotency-Key`/`op_id` en `/answer` y `/sync`: tabla `idempotency`, `UNIQUE` en `turns`, reenvío devuelve la respuesta original sin repetir STT/LLM/XP.
- Jobs `running` huérfanos tras crash: lease con `updated_at`, `attempts`, backoff y reclamación; propagar error a `status=error` en vez de «todo guardado».
- `json_set()` o columna `revision` para evitar que API y worker se sobrescriban el `meta_json`.
- Validar `topic_id` (proyecto, estado, tema actual) y `local_day` (formato y rango).
- *Esfuerzo:* M · *Beneficio:* base técnica de la v1.7 elegida; evita doble gasto, dobles turnos y triunfos falsos.

## Paquete 3 — Coste y latencia LLM **[recomendado]**

- `usage_ledger` con input/output tokens y coste estimado por proveedor/campo/proyecto; presupuesto diario y aviso.
- Timeouts por campo (STT 20 s, LLM 15 s, imagen 45 s) + circuit breaker formal (3 fallos/60 s, enfriamiento, sonda única), enfriamiento también en 404 de modelo inexistente.
- Coalescer digests pendientes, cachear análisis por hash de turno y `vault.get()` en memoria invalidada al cambiar key.
- LRU con TTL para embeddings y lotes de 64 reales.
- *Esfuerzo:* M · *Beneficio:* baja de 4–8 llamadas LLM por respuesta, protege el cupo gratuito y reduce espera en móvil.

## Paquete 4 — PWA offline/híbrida (v1.7 decidida)

- Caché IndexedDB de partidas/turnos/borradores + `pending_ops` con `op_id` y cursor; `/sync` idempotente.
- Service worker con precache de assets con hash y stale-while-revalidate, solo en PROD; banner «sin conexión / sincronizando».
- Persistencia de UI (pestaña, proyecto, capítulo) en sessionStorage/hash.
- *Esfuerzo:* M–L · *Beneficio:* seguir entrevistando sin red y no perder lo grabado; es la decisión #7 ya aprobada.

## Paquete 5 — UX móvil, errores y accesibilidad **[recomendado]**

- Errores de red/429/5xx con `AbortController`, reintento de GET y toast con «Reintentar»; salir del estado `busy` colgado.
- Botón «Atrás» de Android y Esc: historial por pestaña, cerrar overlays, focus trap y restauración de foco.
- Corregir theme flash (inline script en `index.html`) y `meta theme-color` por skin.
- «Descargar partida activa» usa el proyecto abierto (no `projects[0]`); diagnóstico real de permisos de micrófono con botón de descartar grabación.
- `aria-live` en toast/transcripción, `role=progressbar`, contraste ≥4,5:1 en las 7 skins, 12 px/44 px en plan, pausar polling con pantalla oculta.
- *Esfuerzo:* M · *Beneficio:* es lo que el usuario nota: sabe si guardó, puede salir de modales y lee bien en cualquier skin.

## Paquete 6 — Calidad editorial asistida por IA

- Limpieza ASR estilo Wispr: muletillas, repeticiones y correcciones a mitad de frase, con un prompt.
- Glosario por libro (nombres, lugares, términos) inyectado en transcripción y revisión; fichas de capítulo con snapshot y reordenación.
- 3 beta-readers fijos (emoción / estructura / coherencia) con anotaciones y reescrituras sugeridas.
- Detector de AI-isms, frases repetidas e incoherencias de glosario (Novelcrafter).
- Perfil de estilo/dialecto del autor (Jasper) y ~10 comandos de voz en español tipo Google Docs.
- Chat «pregúntale a tu entrevista» sobre el libro ya hablado (Otter).
- *Esfuerzo:* L · *Beneficio:* diferencia el producto frente a un simple dictado; es una feature visible y vendible.

## Paquete 7 — KDP y exportación confiable **[recomendado]**

- Checklist previo a exportar (TOC, páginas iniciales/finales, metadatos) y `checklist_kdp.md` junto al paquete.
- Asistente de divulgación IA: distingue **generado** de **asistido** (texto, imagen, portada) según política actual de KDP.
- Validación de dimensiones de portada y vista previa responsive + botón «regenerar EPUB/PDF» sin recurrir a escritorio.
- 2–3 plantillas CSS deterministas y arreglo del audio temporal que nunca se limpia.
- *Esfuerzo:* S–M · *Beneficio:* es el objetivo declarado del producto (preparar para KDP sin publicar) y cuesta poco.

## Paquete 8 — Observabilidad y pruebas

- `/readyz` separado de `/livez` (DB + worker + cola), request-id en logs y jobs atascados visibles.
- Logs JSON con allowlist y sin contenido ni keys; retención 30 días.
- `pytest + TestClient` con DB temporal para traversal, import malicioso, truncado de turnos, reintentos y migraciones.
- E2E Playwright/CDP a 448×1000: offline, permiso denegado, back/Esc, cancelación TTS, descarga, contraste de skins y reintento ante 500.
- *Esfuerzo:* M · *Beneficio:* congela las regresiones de los otros paquetes; hoy el smoke test depende de red y solo busca cadenas en el bundle.

## Recomendación de combinación inicial

Si se quiere un incremento corto con mucho retorno: **1 + 3 + 5 + 7**. El **2** es prerequisites del **4** (v1.7) y conviene hacerlo antes de cualquier trabajo offline. El **6** es el más visible pero también el más caro; merece un ciclo propio. El **8** acompaña a los demás como red de seguridad.
