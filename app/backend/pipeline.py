"""Motor editorial en background.

Mientras el autor responde, varios especialistas trabajan en cola: el
archivista fija ideas y frases, el estructurador mide y ordena capítulos, el
redactor escribe los borradores y el integrador los une como una sola pieza.
Nada de esto bloquea la entrevista: el libro se arma al ritmo que se procesa
la información y se puede volver a cualquier parte para reanalizarlo.
"""
from __future__ import annotations

import json
import math
import threading
import time

import db
from engine import (
    _word_count, brief_context, build_spine, chapter_outline, chapter_progress,
    draft_chapter, golden_lines, organize_ideas,
)
from providers import llm_json, set_current_project

AGENTS = {
    "archivist": "Archivista",
    "architect": "Arquitecto",
    "structurer": "Estructura",
    "writer": "Redacción",
    "integrator": "Integrador",
    "continuity": "Continuidad",
}

BIBLE_SCHEMA = {
    "type": "object",
    "properties": {
        "tesis": {"type": "string"},
        "voz": {"type": "string"},
        "hilo": {"type": "string"},
        "transiciones": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["tesis", "voz", "hilo", "transiciones"],
}

_lock = threading.Lock()
_started = False
_thread: threading.Thread | None = None


def worker_alive() -> bool:
    """El worker puede haber muerto por una excepción fuera de _process."""
    return bool(_thread and _thread.is_alive())


# ---------------------------------------------------------------------------
# Estado visible del manuscrito
# ---------------------------------------------------------------------------

def _build_meta(pid: str) -> dict:
    p = db.get_project(pid)
    if not p:
        return {}
    meta = p.get("meta") or {}
    return dict(meta.get("build") or {})


def set_build(pid: str, **patch) -> None:
    """Actualiza el tablero del libro en construcción sin tocar la entrevista."""
    p = db.get_project(pid)
    if not p:
        return
    build = dict((p.get("meta") or {}).get("build") or {})
    build.update(patch)
    build["updated_at"] = db.now()
    db.patch_meta(pid, {"build": build})


def _record_step(pid: str, job_id: str, step: str, status: str, result: dict) -> None:
    """Persiste el resultado de un paso para poder reanudar sin repetirlo."""
    p = db.get_project(pid)
    if not p:
        return
    build = dict((p.get("meta") or {}).get("build") or {})
    steps = dict(build.get("steps") or {})
    steps[step] = {"job": job_id, "status": status, "result": result, "at": db.now()}
    build["steps"] = steps
    build["updated_at"] = db.now()
    db.patch_meta(pid, {"build": build})


def build_status(pid: str) -> dict:
    """Estado ligero para sondeo desde el móvil (sin contenido privado)."""
    p = db.get_project(pid)
    if not p:
        return {"status": "idle", "percent": 0, "chapters": [], "agent": "", "message": ""}
    meta = p.get("meta") or {}
    build = dict(meta.get("build") or {})
    topics = db.get_topics(pid)
    turns = db.get_turns(pid)
    drafts = db.many("SELECT * FROM drafts WHERE project_id=? ORDER BY chapter_no", (pid,))
    build["percent"] = build_percent(p, topics, turns, drafts)
    build["chapters"] = [
        {
            "no": int(d.get("chapter_no") or 0),
            "title": d.get("title") or f"Capítulo {d.get('chapter_no')}",
            "words": _word_count(d.get("content", "")),
            "ready": _word_count(d.get("content", "")) > 80,
        }
        for d in drafts
    ]
    build["jobs"] = [
        {"kind": j["kind"], "status": j["status"], "created_at": j["created_at"]}
        for j in db.jobs_for(pid, 6)
    ]
    build.setdefault("status", "idle")
    build.setdefault("agent", "")
    build.setdefault("message", "")
    build.setdefault("updated_at", p["updated_at"])
    return build


def build_percent(project: dict, topics: list[dict], turns: list[dict], drafts: list[dict]) -> int:
    """Avance real del manuscrito: capítulos listos sobre el total del plan.

    El indicador crece con lo escrito (borradores > 80 palabras), no con las
    palabras dichas en la entrevista: así el número refleja el libro, no la charla.
    """
    meta = project.get("meta") or {}
    plan = meta.get("plan") or {}
    chapters = plan.get("chapters") or []
    if chapters:
        total = len(chapters)
        ready = sum(1 for d in drafts if _word_count(d.get("content", "")) > 80)
        return min(100, round(100 * ready / max(1, total)))
    # Sin plan: cae a la señal de palabras dichas (fase de descubrimiento).
    target = int(plan.get("target_words") or project.get("target_words") or 40000)
    spoken = sum(_word_count(t.get("text", "")) for t in turns if t.get("role") == "user")
    ratio = max(spoken / max(1, target), 0.0)
    return min(100, round(100 * math.sqrt(max(0.0, min(1.0, ratio)))))


# ---------------------------------------------------------------------------
# Especialistas
# ---------------------------------------------------------------------------

def _archivist(pid: str, payload: dict) -> dict:
    p = db.get_project(pid)
    if not p:
        return {}
    set_build(pid, agent=AGENTS["archivist"], message="Fijando ideas y frases del autor")
    p = db.get_project(pid) or p
    topics = db.get_topics(pid)
    turns = db.get_turns(pid, limit=None)
    drafts = db.many("SELECT chapter_no, title FROM drafts WHERE project_id=? ORDER BY chapter_no", (pid,))
    chapters = [{"no": int(d["chapter_no"]), "title": d["title"]} for d in drafts]
    if not chapters:
        chapters = [
            {"no": int(c.get("no") or i + 1), "title": c.get("title", "")}
            for i, c in enumerate((p.get("meta") or {}).get("plan", {}).get("chapters", []))
        ]
    meta = dict(p.get("meta") or {})
    fresh = [t for t in turns if t.get("role") == "user"][-6:]
    turn_ids = list(payload.get("turn_ids") or [])
    if payload.get("turn_id") and payload["turn_id"] not in turn_ids:
        turn_ids.append(payload["turn_id"])
    notes = []
    for t in fresh:
        # El digest coalescido acumula varios turn_id: ninguna respuesta queda fuera.
        if payload.get("kind") == "digest" and turn_ids and t.get("id") not in turn_ids:
            continue
        notes.append(str(t.get("text") or "")[:1200])
    ideas = {"ideas": []}
    if notes and chapters:
        ideas = organize_ideas(p, None, "\n".join(notes), chapters, (meta.get("revisions") or [])[-5:])
    gold = golden_lines(turns, meta.get("golden_lines") or [])
    # Atribución de frases a capítulos: las frases guardadas antes de que el
    # tema existiera no tienen chapter_no; se resuelve por topic_id→chapter_no.
    topic_chapter = {str(t.get("id")): int(t.get("chapter_no") or 0) for t in topics}
    for g in gold:
        if not g.get("chapter_no"):
            g["chapter_no"] = topic_chapter.get(str(g.get("topic_id")), 0) or None
    patch = {"golden_lines": gold}
    if ideas.get("ideas"):
        patch["idea_map"] = (list(meta.get("idea_map") or []) + ideas["ideas"])[-60:]
    db.patch_meta(pid, patch)
    db.log_decision(pid, p["stage"], "archivist", ideas.get("model", "local"),
                    {"ideas": len(ideas.get("ideas") or []), "golden_lines": len(gold)})
    return {"ideas": len(ideas.get("ideas") or []), "golden_lines": len(gold)}


def _architect(pid: str, payload: dict) -> dict:
    """Arquitecto editorial: fija la columna del libro (tesis/voz/hilo) y el orden
    de ideas por capítulo ANTES de redactar, para que el escritor siga una
    secuencia con sentido en vez de un volcado cronológico plano."""
    p = db.get_project(pid)
    if not p:
        return {}
    set_build(pid, agent=AGENTS["architect"], message="Ordenando las ideas del libro")
    p = db.get_project(pid) or p
    meta = dict(p.get("meta") or {})
    topics = db.get_topics(pid)
    turns = db.get_turns(pid, limit=None)
    full = payload.get("kind") == "rebuild"

    spine = meta.get("book_spine") or {}
    built_spine = False
    if full or not str(spine.get("tesis") or "").strip():
        spine = build_spine(p, turns, topics, meta)
        meta["book_spine"] = spine
        # La biblia arranca con el espinazo; el integrador la afinará al final.
        meta["book_bible"] = spine
        built_spine = True

    outlines = dict(meta.get("chapter_outlines") or {})
    made = 0
    for c in chapter_progress(p, topics, turns):
        no = int(c.get("no") or 0)
        if not no:
            continue
        if not full and outlines.get(str(no)):
            continue
        if not full and float(c.get("percent") or 0) <= 0:
            continue
        outlines[str(no)] = chapter_outline(p, no, turns, topics, meta, spine)
        made += 1
    meta["chapter_outlines"] = outlines
    db.patch_meta(pid, {
        "book_spine": meta.get("book_spine"),
        "book_bible": meta.get("book_bible"),
        "chapter_outlines": outlines,
    })
    db.log_decision(pid, p["stage"], "architect",
                    str((meta.get("book_spine") or {}).get("source", "local")),
                    {"outlines": made, "spine": built_spine})
    return {"outlines": made, "spine": built_spine}


def _structurer(pid: str, payload: dict) -> dict:
    p = db.get_project(pid)
    if not p:
        return {}
    set_build(pid, agent=AGENTS["structurer"], message="Midiendo cobertura y orden de capítulos")
    p = db.get_project(pid) or p
    topics = db.get_topics(pid)
    turns = db.get_turns(pid, limit=None)
    progress = chapter_progress(p, topics, turns)
    meta = dict(p.get("meta") or {})
    meta["chapter_progress"] = progress
    if payload.get("kind") == "rebuild" and len(progress) > 2:
        # Reordenación asistida: la IA propone el arco, el código aplica el orden.
        data, model = llm_json([
            {"role": "system", "content": (
                "Eres editor jefe. Reordena los capítulos para que el libro tenga sentido para el lector: "
                "promesa, contexto, cuerpo, evidencia, objeciones, cierre. Devuelve JSON "
                "{\"order\":[1,2,3],\"reason\":\"una frase\"}. Usa solo los números recibidos."
            )},
            {"role": "user", "content": json.dumps({
                "titulo": p.get("title"),
                "capitulos": progress,
                "brief": brief_context(meta.get("brief"), meta.get("memory"))[:1800],
            }, ensure_ascii=False)},
        ], role="synthesis", max_tokens=300, temperature=0.1)
        order = [int(x) for x in (data or {}).get("order", []) if str(x).isdigit()]
        valid = {int(c["no"]) for c in progress}
        if sorted(order) == sorted(valid) and len(order) == len(valid):
            db.patch_meta(pid, {
                "suggested_order": order,
                "order_reason": str((data or {}).get("reason", ""))[:200],
            })
            db.log_decision(pid, p["stage"], "structurer", model, {"reordered": order})
    return {"chapters": len(progress)}


def _writer(pid: str, payload: dict) -> dict:
    p = db.get_project(pid)
    if not p:
        return {}
    set_build(pid, agent=AGENTS["writer"], message="Redactando el manuscrito")
    topics = db.get_topics(pid)
    turns = db.get_turns(pid, limit=None)
    meta = dict(p.get("meta") or {})
    revisions = (meta.get("revisions") or [])[-20:]
    plan = meta.get("plan") or {}
    chapters = plan.get("chapters") or []
    order = meta.get("suggested_order") if payload.get("kind") == "rebuild" else None
    if order:
        by_no = {int(c.get("no") or 0): c for c in chapters}
        chapters = [by_no[n] for n in order if n in by_no] + [c for c in chapters if int(c.get("no") or 0) not in order]

    progress = {int(c["no"]): float(c["percent"]) for c in chapter_progress(p, topics, turns)}
    previous = dict((p.get("meta") or {}).get("build") or {})
    coverages = dict(previous.get("chapter_coverage") or {})
    existing = {int(d["chapter_no"]): d for d in db.many("SELECT * FROM drafts WHERE project_id=?", (pid,))}
    full = payload.get("kind") == "rebuild"
    touched = 0
    for ch in chapters:
        no = int(ch.get("no") or 0)
        if not no:
            continue
        cov = progress.get(no, 0.0)
        draft = existing.get(no)
        has_draft = bool(draft and _word_count(draft.get("content", "")) > 60)
        if not full and not (cov > 0 and (not has_draft or cov > float(coverages.get(str(no), 0)))):
            continue
        if not full and touched >= 2:
            break
        set_build(pid, chapter=no, message=f"Redactando capítulo {no} · {ch.get('title', '')}")
        content = draft_chapter(p, no, turns, topics, revisions)
        coverages[str(no)] = cov
        if draft:
            db.execute(
                "UPDATE drafts SET title=?, content=?, updated_at=? WHERE id=?",
                (ch.get("title", f"Capítulo {no}"), content, db.now(), draft["id"]),
            )
        else:
            db.execute(
                "INSERT INTO drafts(project_id,chapter_no,title,content,updated_at) VALUES(?,?,?,?,?)",
                (pid, no, ch.get("title", f"Capítulo {no}"), content, db.now()),
            )
        touched += 1
    set_build(pid, chapter_coverage=coverages)
    return {"chapters_written": touched}


def _integrator(pid: str, payload: dict) -> dict:
    p = db.get_project(pid)
    if not p:
        return {}
    set_build(pid, agent=AGENTS["integrator"], message="Uniendo el libro como una sola pieza")
    p = db.get_project(pid) or p
    meta = dict(p.get("meta") or {})
    drafts = db.many("SELECT chapter_no,title,content FROM drafts WHERE project_id=? ORDER BY chapter_no", (pid,))
    if not drafts:
        return {"integrated": 0}
    sample = "\n\n".join(
        f"## {d['title']}\n{str(d['content'])[:700]}" for d in drafts[:8]
    )
    data, model = llm_json([
        {"role": "system", "content": (
            "Eres el integrador final de un libro de no ficción. Con el material del autor, escribe una "
            "'biblia' breve y coherente para que todos los capítulos suenen a uno solo. Devuelve un objeto "
            "JSON con las claves tesis, voz, hilo y transiciones. Cada valor debe ser contenido concreto "
            "extraído del material: la tesis en dos frases, la voz en una frase, el hilo en una frase y "
            "dos frases de enlace. No devuelvas las palabras '2 frases', '1 frase' ni ejemplos. Sin inventar datos."
        )},
        {"role": "user", "content": json.dumps({
            "titulo": p.get("title"), "autor": p.get("author"),
            "brief": brief_context(meta.get("brief"), meta.get("memory"))[:1600],
            "capitulos": sample[:9000],
        }, ensure_ascii=False)},
    ], role="synthesis", max_tokens=520, temperature=0.3, schema=BIBLE_SCHEMA)
    bible = data if isinstance(data, dict) else {}
    if not str(bible.get("tesis") or "").strip() or str(bible.get("tesis")).strip() in ("2 frases", "1 frase"):
        bible = {}
    db.patch_meta(pid, {"book_bible": bible})
    db.log_decision(pid, p["stage"], "integrator", model, {"chapters": len(drafts)})
    return {"integrated": len(drafts), "model": model}


def _continuity_check(pid: str, payload: dict) -> dict:
    """Revisión de coherencia global: contradicciones, repeticiones y trazabilidad.

    No reescribe el libro: devuelve un reporte con evidencia por capítulo que el
    autor puede revisar. Se apoya en la 'biblia del libro' y en el material real.
    """
    p = db.get_project(pid)
    if not p:
        return {}
    set_build(pid, agent=AGENTS["continuity"], message="Revisando coherencia entre capítulos")
    p = db.get_project(pid) or p
    meta = dict(p.get("meta") or {})
    drafts = db.many(
        "SELECT chapter_no,title,content FROM drafts WHERE project_id=? ORDER BY chapter_no", (pid,)
    )
    if len(drafts) < 2:
        return {"checked": len(drafts), "issues": []}
    sample = "\n\n".join(
        f"## Capítulo {d['chapter_no']}: {d['title']}\n{str(d['content'])[:1200]}" for d in drafts[:10]
    )
    data, model = llm_json([
        {"role": "system", "content": (
            "Eres editor de continuidad de un libro de no ficción en español. Detecta contradicciones "
            "de hechos, repeticiones de ideas, saltos de cronología y afirmaciones sin respaldo. "
            "Devuelve JSON {\"issues\":[{\"chapter\":\"N\",\"note\":\"problema concreto\",\"fix\":\"sugerencia\"}]}. "
            "Máximo 4 problemas, concretos y con evidencia. No inventes; si no hay problemas, issues vacío."
        )},
        {"role": "user", "content": json.dumps({
            "titulo": p.get("title"),
            "biblia": meta.get("book_bible") or {},
            "capitulos": sample[:12000],
        }, ensure_ascii=False)},
    ], role="synthesis", max_tokens=420, temperature=0.2)
    issues = []
    for x in (data or {}).get("issues", [])[:4]:
        if isinstance(x, dict) and str(x.get("note", "")).strip():
            issues.append({
                "chapter": str(x.get("chapter", ""))[:40],
                "note": str(x.get("note", ""))[:280],
                "fix": str(x.get("fix", ""))[:200],
            })
    db.patch_meta(pid, {"continuity_report": {"issues": issues, "checked": len(drafts), "at": db.now()}})
    db.log_decision(pid, p["stage"], "continuity", model, {"issues": len(issues)})
    return {"checked": len(drafts), "issues": issues, "model": model}


HANDLERS = {
    "archivist": _archivist,
    "architect": _architect,
    "structurer": _structurer,
    "writer": _writer,
    "integrator": _integrator,
    "continuity": _continuity_check,
}


def _process(job: dict) -> dict:
    pid = job["project_id"]
    set_current_project(pid)
    kind = job.get("kind") or "digest"
    payload = job.get("payload_json") or {}
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            payload = {}
    if kind == "rebuild":
        steps = ["archivist", "architect", "structurer", "writer", "integrator", "continuity"]
    else:
        steps = ["archivist", "architect", "structurer", "writer"]
    out: dict = {"kind": kind, "steps": {}}
    set_build(pid, status="running", error="")
    # Reanudación: los pasos ya completados por ESTE mismo job no se repiten.
    prev = _build_meta(pid).get("steps") or {}
    for step in steps:
        done = prev.get(step) or {}
        if done.get("job") == job["id"] and done.get("status") == "done":
            out["steps"][step] = done.get("result") or {"skipped": True}
            continue
        try:
            result = HANDLERS[step](pid, payload)
            out["steps"][step] = result
            _record_step(pid, job["id"], step, "done", result)
        except Exception as exc:
            err = {"error": f"{type(exc).__name__}: {exc}"}
            out["steps"][step] = err
            _record_step(pid, job["id"], step, "error", err)
            db.log_decision(pid, "", AGENTS.get(step, step), "error", {"error": type(exc).__name__})
    failed = [s for s, v in out["steps"].items() if isinstance(v, dict) and v.get("error")]
    out["errors"] = failed
    if len(failed) >= len(steps):
        # Antes el job quedaba `done` y el tablero decía «todo guardado» aunque
        # ningún especialista hubiera producido nada.
        raise RuntimeError("Todos los especialistas fallaron: " + ", ".join(failed))
    p = db.get_project(pid)
    pct = build_percent(p, db.get_topics(pid), db.get_turns(pid, limit=None),
                        db.many("SELECT * FROM drafts WHERE project_id=?", (pid,))) if p else 0
    topics = db.get_topics(pid)
    interview_done = sum(1 for t in topics if t.get("status") == "concluido")
    checkpoint = {
        "at": db.now(), "phase": (p or {}).get("stage", ""), "percent": pct,
        "label": f"Manuscrito al {pct}% · {interview_done}/{len(topics)} temas",
    }
    message = f"Manuscrito al {pct}% · guardado parcialmente (falló: {', '.join(failed)})" if failed \
        else f"Manuscrito al {pct}% · todo guardado"
    if p:
        db.patch_meta(pid, {"checkpoint": checkpoint})
    set_build(pid, status="idle", agent="", percent=pct, message=message, checkpoint=checkpoint)
    return out


def _worker() -> None:
    while True:
        job = db.next_job()
        if not job:
            time.sleep(0.35)
            continue
        try:
            result = _process(job)
            db.finish_job(job["id"], status="done", result=result)
        except Exception as exc:
            msg = f"{type(exc).__name__}: {exc}"
            db.finish_job(job["id"], status="error", error=msg)
            try:
                set_build(job["project_id"], status="error", agent="", message=msg)
            except Exception:
                pass


def start_worker() -> None:
    """Un único hilo daemon; idempotente para recargas del servidor."""
    global _started, _thread
    with _lock:
        if _started and worker_alive():
            return
        _started = True
    _thread = threading.Thread(target=_worker, name="libroia-editorial", daemon=True)
    _thread.start()


def queue_digest(pid: str, turn_id: str = "", topic_id: str = "") -> str:
    set_build(pid, status="queued", message="Analizando lo que acabas de decir")
    pending = db.queued_job(pid, "digest")
    if pending:
        # Varias respuestas seguidas comparten un solo análisis profundo, pero
        # el trabajo en cola debe acumular todos los turn_id nuevos.
        db.append_job_turn(pending["id"], turn_id)
        return pending["id"]
    return db.enqueue_job(pid, "digest", {
        "turn_id": turn_id, "turn_ids": [turn_id] if turn_id else [],
        "topic_id": topic_id, "kind": "digest",
    })


def queue_rebuild(pid: str, reason: str = "") -> str:
    set_build(pid, status="queued", message="Reanalizando y integrando todo el libro")
    pending = db.queued_job(pid, "rebuild")
    if pending:
        # Coalesce: un solo rebuild pendiente por proyecto; no se acumulan.
        return pending["id"]
    return db.enqueue_job(pid, "rebuild", {"kind": "rebuild", "reason": reason})
