"""API de LibroIA: entrevista, proyectos, audio y exportación."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

import db
import game
import pipeline
import visuals
from config import (
    AUDIO_DIR, ASSET_DIR, COVER_DIR, DB_PATH, DEFAULT_SKIN, EXPORT_DIR, FORMAT_OPTIONS,
    PALETTES, PERSONAS, PERSONA_GREETINGS, TRIM_SIZES, VOICE_PROFILES, VOICE_SAMPLES, normalize_format,
    suggest_target_words,
)
from engine import (
    BRIEF_KEYS, DISCOVERY_STAGE_ID, MATTER_SECTIONS, STAGES, STAGE_BY_ID,
    analyze_answer, brief_context, build_catchup, build_discovery_topics, build_topics,
    chapter_progress, classify_revision, draft_chapter, generate_matter, golden_lines,
    is_platform_question, next_question, organize_ideas, platform_answer, session_stats,
    suggest_plan, topic_budget,
)
from export import (
    compose_cover, estimate_pages, export_epub, export_interior_pdf, format_spec,
    make_print_cover_pdf, prepend_cover,
)
from providers import (
    TELEMETRY, _TELEMETRY_LOCK, decide, generate_image, inspect_image, live_status, llm_json,
    metrics_snapshot, privacy_mode, roboflow_projects, set_current_project, set_privacy_mode,
    synthesize, transcribe, vault,
)

app = FastAPI(title="LibroIA API", version="1.10.4")


def _allowed_origins() -> list[str]:
    """Solo orígenes propios: el túnel sirve la PWA y /api va por el mismo host.

    Se puede ampliar con LIBROIA_ALLOWED_ORIGINS=https://midominio,https://otro.
    """
    custom = [o.strip() for o in os.environ.get("LIBROIA_ALLOWED_ORIGINS", "").split(",") if o.strip()]
    return custom or [
        "http://127.0.0.1:5173", "http://localhost:5173",
        "http://127.0.0.1:8000", "http://localhost:8000", "http://localhost",
        "capacitor://localhost",
    ]


app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Idempotency-Key", "X-Requested-With"],
)

# Límite de coste por IP y ruta cara. Protege las keys BYOK si el enlace se comparte.
_COST_LIMITS = {
    "/api/projects/*/answer": (60, 60), "/api/projects/*/visual": (30, 60),
    "/api/projects/*/cover": (30, 60), "/api/projects/*/export": (30, 60),
    "/api/projects/*/beta": (20, 60), "/api/stt": (60, 60), "/api/tts": (60, 60),
    "/api/tts/stream": (60, 60), "/api/live/ws": (30, 60),
    "/api/sync": (60, 60), "/api/projects/import": (20, 60),
    "/api/settings/keys": (30, 60), "/api/backup": (10, 60),
}
_RATE: dict[tuple[str, str], list[float]] = {}
_RATE_LOCK = threading.Lock()
_ROUTE_STATS: dict[str, dict] = {}
_ROUTE_LOCK = threading.Lock()


def _cost_rule(path: str) -> tuple[str, int, int] | None:
    for pattern, (max_calls, window) in _COST_LIMITS.items():
        if "*" in pattern:
            head, tail = pattern.split("*", 1)
            if path.startswith(head) and path.endswith(tail):
                return pattern, max_calls, window
        elif path == pattern:
            return pattern, max_calls, window
    return None


def _route_key(path: str) -> str:
    rule = _cost_rule(path)
    return rule[0] if rule else path


def _note_route(path: str, ms: float) -> None:
    """Latencia por ruta para medir mejoras sin exponer contenido privado."""
    key = _route_key(path)
    with _ROUTE_LOCK:
        stat = _ROUTE_STATS.setdefault(key, {"samples": 0, "total": 0.0, "last": 0.0, "window": []})
        stat["samples"] += 1
        stat["total"] += ms
        stat["last"] = round(ms, 1)
        stat["window"].append(round(ms, 1))
        if len(stat["window"]) > 200:
            stat["window"].pop(0)


def route_snapshot() -> dict:
    with _ROUTE_LOCK:
        out = {}
        for key, stat in _ROUTE_STATS.items():
            window = sorted(stat["window"])
            p95 = window[max(0, int(len(window) * 0.95))] if window else 0
            out[key] = {
                "samples": stat["samples"], "last": stat["last"],
                "avg": round(stat["total"] / stat["samples"], 1), "p95": p95,
            }
        return out


@app.middleware("http")
async def limit_costly_routes(request: Request, call_next):
    path = request.url.path
    started = time.perf_counter()
    rule = _cost_rule(path)
    if rule:
        rule_key, max_calls, window = rule
        ip = request.client.host if request.client else "local"
        key = (ip, rule_key)
        now = time.monotonic()
        with _RATE_LOCK:
            hits = [t for t in _RATE.get(key, []) if now - t < window]
            if len(hits) >= max_calls:
                return JSONResponse(
                    {"detail": f"Demasiadas peticiones a {path}. Espera un momento."},
                    status_code=429, headers={"Retry-After": "30"},
                )
            hits.append(now)
            _RATE[key] = hits
            if len(_RATE) > 500:
                for k in [k for k, v in _RATE.items() if not v or now - v[-1] > window]:
                    _RATE.pop(k, None)
    response = await call_next(request)
    _note_route(path, (time.perf_counter() - started) * 1000)
    return response


def _auth_token() -> str:
    return os.environ.get("LIBROIA_AUTH_TOKEN", "").strip()


_MANAGEMENT_PREFIXES = ("/api/settings", "/api/backup")


@app.middleware("http")
async def guard_management(request: Request, call_next):
    """Si se define LIBROIA_AUTH_TOKEN, protege gestión/backup/delete con Bearer.

    Sin la variable, el comportamiento es idéntico al actual (app local/túnel).
    """
    token = _auth_token()
    path = request.url.path
    needs = path.startswith(_MANAGEMENT_PREFIXES) or (path.startswith("/api/projects/") and request.method == "DELETE")
    if token and needs:
        auth = request.headers.get("authorization", "")
        if auth != f"Bearer {token}":
            return JSONResponse({"detail": "No autorizado"}, status_code=401)
    return await call_next(request)


def _warm_voice_samples() -> None:
    """Deja las cuatro muestras listas en caché antes de que el autor las toque."""
    if privacy_mode():
        return
    for key, text in VOICE_SAMPLES.items():
        try:
            synthesize(text, {**PERSONAS.get(key, PERSONAS["clara"]), "key": key})
        except Exception:
            pass


@app.on_event("startup")
def start_background_editor() -> None:
    """El libro se construye en background desde el primer arranque."""
    recovered = db.reclaim_jobs()
    if recovered:
        print(f"[libroia] {recovered} trabajo(s) recuperado(s) tras un arranque anterior")
    pipeline.start_worker()
    set_privacy_mode(db.get_setting("privacy_mode", "0") == "1")
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=_warm_voice_samples, name="voice-samples", daemon=True).start()


STAGE_IDS = [s["id"] for s in STAGES]


class ProjectIn(BaseModel):
    kind: str = "book"
    title: str = "Mi libro"
    hint: str = ""
    palette: str = "editorial"
    persona: str = "clara"
    format: dict | None = None
    author_mode: str = "personal"
    author_name: str = ""
    voice_first: bool = True
    express: bool = False


class ImportIn(BaseModel):
    data: dict


class CatchupIn(BaseModel):
    chapter_no: int | None = None


class PrivacyIn(BaseModel):
    enabled: bool


class AnswerIn(BaseModel):
    topic_id: str
    text: str
    via_audio: bool = False
    # Fecha/hora local del dispositivo (ISO). La racha se calcula en la zona del autor.
    local_day: str = ""
    # Si el móvil se reconecta y reenvía, el mismo op_id evita doble gasto/XP.
    op_id: str = ""
    # "chat" prioriza fluidez: un solo análisis, sin juez extra ni borrador en línea.
    mode: str = "full"
    hands_free: bool = False


class VisualIn(BaseModel):
    instruction: str = ""
    kind: str = "image"
    chapter_no: int | None = None
    palette: str | None = None


class VoiceIn(BaseModel):
    profile: str = "latino"


class SkinIn(BaseModel):
    skin: str = DEFAULT_SKIN


class BudgetIn(BaseModel):
    tokens: int = 0


class SyncIn(BaseModel):
    # Operaciones grabadas sin red en el móvil: {op_id, path, body}.
    ops: list[dict] = []
    cursor: str = ""


class GlossaryIn(BaseModel):
    text: str = ""


class BetaIn(BaseModel):
    chapters: list[int] = []


class CheckIn(BaseModel):
    topic_id: str


class SettingsIn(BaseModel):
    persona: str | None = None
    palette: str | None = None
    question_mode: str | None = None
    answer_mode: str | None = None
    title: str | None = None
    subtitle: str | None = None
    author: str | None = None
    format: dict | None = None
    meta: dict | None = None


class KeyIn(BaseModel):
    provider: str
    key: str


class TTSIn(BaseModel):
    text: str
    persona: str = "clara"
    profile: str | None = None


class CoverIn(BaseModel):
    palette: str = "cool"
    style: str = "minimal"
    subtitle: str = ""
    use_ai: bool = False


class ExportIn(BaseModel):
    formats: list[str] = ["pdf", "epub", "cover_print"]


class AskIn(BaseModel):
    question: str


class RevisionIn(BaseModel):
    text: str
    topic_id: str | None = None


class PlanEditIn(BaseModel):
    kind: str | None = None
    title: str | None = None
    hint: str | None = None
    format: dict | None = None
    chapters: list[dict] | None = None
    extra_topics: list[dict] | None = None
    remove_topic_ids: list[str] | None = None
    topic_overrides: dict | None = None
    target_words: int | None = None


def _pid() -> str:
    return uuid.uuid4().hex[:12]


def _topic_meta(topic: dict) -> dict:
    """meta_json puede venir como string (db.one) o ya parseado (db.many)."""
    raw = topic.get("meta_json") or {}
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {}


def _progress(project_id: str) -> dict:
    topics = db.get_topics(project_id)
    done = sum(1 for t in topics if t["status"] == "concluido")
    return {"done": done, "total": len(topics), "percent": round(100 * done / len(topics)) if topics else 0}


def _state(project_id: str, *, include_game: bool = True) -> dict:
    p = db.get_project(project_id)
    if not p:
        raise HTTPException(404, "Proyecto no encontrado")
    topics = db.get_topics(project_id)
    turns = db.get_turns(project_id)
    drafts = db.many("SELECT * FROM drafts WHERE project_id=? ORDER BY chapter_no", (project_id,))
    assets = db.many("SELECT * FROM assets WHERE project_id=? ORDER BY created_at DESC", (project_id,))
    chapter_assets = db.chapter_assets(project_id)
    current = next((t for t in topics if t["id"] == p.get("current_topic_id")), None)
    if current is None:
        current = next((t for t in topics if t["status"] != "concluido"), None)
    meta = p.get("meta") or {}
    plan = meta.get("plan")
    if not plan:
        plan = {
            "chapters": [
                {"no": t["chapter_no"], "title": t["title"], "theme": _topic_meta(t).get("theme", "")}
                for t in topics if t["stage"] == "contenido"
            ],
            "target_words": p.get("target_words", 40000),
        }
    phase = meta.get("phase")
    if phase == DISCOVERY_STAGE_ID:
        phase = "discovery"
    phase = phase or ("discovery" if any(t["stage"] == DISCOVERY_STAGE_ID and t["status"] != "concluido" for t in topics) else "interview")
    discovery = [t for t in topics if t["stage"] == DISCOVERY_STAGE_ID]
    phase_total = len(discovery) if phase == "discovery" else len(topics)
    phase_done = sum(1 for t in (discovery if phase == "discovery" else topics) if t["status"] == "concluido")
    phase_progress = {
        "phase": phase, "done": phase_done, "total": phase_total,
        "percent": round(100 * phase_done / phase_total) if phase_total else 0,
        "label": {
            "discovery": "Entrevista de descubrimiento",
            "plan_ready": "Plan listo para revisar",
            "interview": "Entrevista del libro",
            "ready": "Libro terminado",
        }.get(phase, phase),
    }
    return {
        "project": p, "topics": topics, "turns": turns,
        "drafts": drafts, "assets": assets, "chapter_assets": chapter_assets,
        "current": current, "plan": plan,
        "game": game.get_progress(project_id) if include_game else {},
        "format": normalize_format(meta.get("format")),
        "phase": phase, "phase_progress": phase_progress,
        "brief": meta.get("brief") or {}, "memory": meta.get("memory") or [],
        "checkpoint": meta.get("checkpoint"),
        "brief_text": brief_context(meta.get("brief"), meta.get("memory")),
        "current_budget": topic_budget(p, current, topics) if current else None,
        "chapter_progress": chapter_progress(p, topics, turns),
        "progress": _progress(project_id),
        "build": pipeline.build_status(project_id),
        "stats": session_stats(turns, drafts, topics),
        "golden_lines": meta.get("golden_lines") or [],
        "book_bible": meta.get("book_bible") or {},
        "author": p.get("author") or meta.get("author_name") or "El autor",
        "author_mode": meta.get("author_mode", "personal"),
        "voice_first": meta.get("voice_first", p.get("question_mode") == "audio"),
        "privacy_mode": privacy_mode(),
        "stages": [{"id": s["id"], "name": s["name"], "icon": s["icon"], "description": s["description"]} for s in STAGES],
        "palettes": PALETTES,
        "personas": {k: {kk: vv for kk, vv in v.items() if kk != "prompt"} for k, v in PERSONAS.items()},
        "key_status": vault.status(),
    }


def _install_discovery(pid: str, persona_key: str) -> None:
    """Prepara la entrevista inicial: nadie ve un índice antes de esta conversación."""
    db.execute("DELETE FROM topics WHERE project_id=?", (pid,))
    topics = build_discovery_topics()
    for t in topics:
        tid = f"desc.{t['order_idx']}.{uuid.uuid4().hex[:6]}"
        db.execute(
            "INSERT INTO topics(id,project_id,stage,chapter_no,title,question,status,score,order_idx,asked,meta_json) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (tid, pid, DISCOVERY_STAGE_ID, 0, t["title"], t["question"], "pendiente", 0,
             t["order_idx"], 0, json.dumps({
                 "bank": t["bank"], "source_id": t["source_id"], "discovery": True,
                 "coverage": 0, "budget_words": 180,
             }, ensure_ascii=False)),
        )
        if t["order_idx"] == 0:
            db.execute(
                "UPDATE projects SET current_topic_id=?, stage=?, status='borrador' WHERE id=?",
                (tid, DISCOVERY_STAGE_ID, pid),
            )
    persona = PERSONAS.get(persona_key, PERSONAS["clara"])
    greeting = PERSONA_GREETINGS.get(persona_key) or (
        f"¡Hola! Soy {persona['name']}, {persona['role'].lower()} de LibroIA. "
        "Esto va de convertir tu voz en un libro: tú me cuentas y yo voy dando orden a tus "
        "ideas, sin teclado. Habla con naturalidad, como si me lo contaras "
        "a alguien de confianza. Cuando sientas que un tema ya está completo, di «listo» o «siguiente» "
        "y lo marco; si quieres cambiar algo, di «corrige» y lo reescribo. También puedes escribir si lo "
        "prefieres. Tú llevas el control y nada se inventa: solo preparamos el terreno para los capítulos. "
        "¿Empezamos?"
    )
    db.execute(
        "INSERT INTO turns(id,project_id,role,text,created_at,meta_json) VALUES(?,?,?,?,?,?)",
        (_pid(), pid, "assistant", greeting, db.now(), json.dumps({
            "type": "discovery_intro", "phase": DISCOVERY_STAGE_ID,
        }, ensure_ascii=False)),
    )
    # La entrevista arranca cuando el autor responde a la presentación (p. ej. «ok»):
    # la primera pregunta la genera el motor de respuesta, no se muestra de entrada.


def _merge_analysis(pid: str, analysis: dict, topic: dict) -> None:
    """Guarda elbrief y la memoria: nada de lo dicho se pierde entre preguntas."""
    p = db.get_project(pid)
    if not p:
        return
    meta = p.get("meta") or {}
    brief = dict(meta.get("brief") or {})
    for k, v in (analysis.get("brief") or {}).items():
        if k in BRIEF_KEYS and v not in (None, "", [], {}):
            brief[k] = v
    memory = list(meta.get("memory") or [])
    seen = {str(m.get("text", "")).strip().lower() for m in memory}
    for item in (analysis.get("memory") or []):
        text = str(item.get("text", "")).strip()
        if text and text.lower() not in seen:
            seen.add(text.lower())
            memory.append({**item, "text": text[:280]})
    db.patch_meta(pid, {"brief": brief, "memory": memory[-80:]})
    tm = {**_topic_meta(topic), "coverage": max(float(tm_coverage(topic)), float(analysis.get("coverage") or 0))}
    db.execute(
        "UPDATE topics SET meta_json=? WHERE id=?",
        (json.dumps(tm, ensure_ascii=False), topic["id"]),
    )


def tm_coverage(topic: dict) -> float:
    try:
        return float((topic.get("meta_json") or {}).get("coverage") or 0)
    except (TypeError, ValueError, AttributeError):
        return 0.0


def _next_turn(
    pid: str, topic: dict, *, discovery: bool = False, judge: bool = True,
    fast: bool = False, reply: str = "",
) -> dict:
    p = db.get_project(pid)
    topics = db.get_topics(pid)
    bank = _topic_meta(topic).get("bank") or [topic["question"]]
    if fast:
        # En el chat audible la pregunta curada entra al instante: no hacemos
        # esperar al autor por otra llamada al modelo. La reacción del turno se
        # conserva como puente, pero la pregunta es siempre la del tema nuevo
        # (si el modelo ya había preguntado, se descarta esa pregunta).
        bridge = " ".join(str(reply or "").split()).strip()
        if "¿" in bridge:
            # Conserva la reacción y descarta solo la última pregunta del modelo:
            # la pregunta que abre el tema nuevo es siempre la del banco.
            bridge = bridge[:bridge.rfind("¿")].strip().rstrip(".,;:")
        if bridge and not bridge.endswith((".", "!", ":", "…")):
            bridge += "."
        q = {
            "question": f"{bridge} {bank[int(topic.get('asked', 0)) % len(bank)]}".strip(),
            "why": "Pregunta curada del banco editorial",
            "depth": "media", "model": "banco",
        }
    else:
        q = next_question(p, {**topic, "bank": bank}, db.get_turns(pid), topics, judge=judge, fast=fast)
    meta_out = {**q, "phase": DISCOVERY_STAGE_ID if discovery else p.get("meta", {}).get("phase", "interview")}
    db.execute(
        "INSERT INTO turns(id,project_id,topic_id,role,text,created_at,meta_json) VALUES(?,?,?,?,?,?,?)",
        (_pid(), pid, topic["id"], "assistant", q["question"], db.now(),
         json.dumps(meta_out, ensure_ascii=False)),
    )
    db.log_decision(pid, topic["stage"], "entrevistador", q.get("model", "demo"), q, q.get("judge_score"))
    return q


def _advance_discovery(
    pid: str, topic_id: str, analysis: dict | None = None, *,
    fast: bool = False, reply: str = "",
) -> dict:
    """Cierra un movimiento del descubrimiento o abre el plan cuando ya hay suficiente."""
    p = db.get_project(pid)
    topic = db.one("SELECT * FROM topics WHERE id=? AND project_id=?", (topic_id, pid))
    if not p or not topic:
        raise HTTPException(404, "Tema de descubrimiento no encontrado")
    if analysis:
        _merge_analysis(pid, analysis, topic)
        topic = db.one("SELECT * FROM topics WHERE id=? AND project_id=?", (topic_id, pid))
    db.execute("UPDATE topics SET status='concluido' WHERE id=?", (topic_id,))
    p = db.get_project(pid)
    meta = p.get("meta") or {}
    pending = [t for t in db.get_topics(pid) if t["stage"] == DISCOVERY_STAGE_ID and t["status"] != "concluido"]
    if pending:
        nxt = pending[0]
        db.execute(
            "UPDATE projects SET current_topic_id=?, stage=?, updated_at=? WHERE id=?",
            (nxt["id"], DISCOVERY_STAGE_ID, db.now(), pid),
        )
        _next_turn(pid, nxt, discovery=True, judge=False, fast=fast, reply=reply)
    else:
        plan = suggest_plan(
            p["kind"], str(meta.get("hint", "")), meta.get("brief"), meta.get("memory"), meta.get("format"),
            fast=fast,
        )
        merged = {
            **meta, "phase": "plan_ready", "plan": plan,
            "target_words": plan["target_words"],
            "checkpoint": {"at": db.now(), "phase": "plan_ready", "percent": 100,
                           "label": "Descubrimiento completo · plan listo"},
        }
        db.execute(
            "UPDATE projects SET target_words=?, stage='plan', status='borrador', meta_json=?, updated_at=? WHERE id=?",
            (plan["target_words"], json.dumps(merged, ensure_ascii=False), db.now(), pid),
        )
        b = meta.get("brief") or {}
        highlights = " · ".join(str(b[k])[:70] for k in ("tipo", "tono", "lector", "promesa") if b.get(k))
        opener = " ".join(str(reply or "").split()).strip()
        if "¿" in opener:
            opener = opener.split("¿")[0].strip().rstrip(".,;:")
        if opener and not opener.endswith((".", "!", ":", "…")):
            opener += "."
        msg = (
            (opener + " " if opener else "") +
            "Ya tengo suficiente para proponerte una estructura. Estudié tu entrevista, no solo una frase: "
            + (highlights + ". " if highlights else "")
            + "He preparado capítulos y temas con sentido. Revisa el plan, cambia lo que quieras y entonces sí empezamos la entrevista del libro."
        )
        db.execute(
            "INSERT INTO turns(id,project_id,role,text,created_at,meta_json) VALUES(?,?,?,?,?,?)",
            (_pid(), pid, "assistant", msg, db.now(), json.dumps({
                "type": "plan", "phase": "plan_ready", "chapters": plan["chapters"],
                "criterio": plan.get("criterio", ""),
            }, ensure_ascii=False)),
        )
        db.log_decision(pid, DISCOVERY_STAGE_ID, "editor-jefe", plan.get("source", "demo"), plan, None)
    return _state(pid)


def _advance_interview(pid: str, topic_id: str, fast: bool = False, reply: str = "") -> None:
    """Concluye un tema y abre el siguiente; si no queda ninguno, cierra la partida."""
    p = db.get_project(pid)
    topics = db.get_topics(pid)
    pending = [t for t in topics if t["status"] != "concluido" and t["id"] != topic_id]
    if pending:
        nxt = pending[0]
        db.execute(
            "UPDATE projects SET stage=?, current_topic_id=?, updated_at=? WHERE id=?",
            (nxt["stage"], nxt["id"], db.now(), pid),
        )
        _next_turn(pid, nxt, judge=not fast, fast=fast, reply=reply)
        return
    db.execute("UPDATE projects SET status='listo', updated_at=? WHERE id=?", (db.now(), pid))
    db.patch_meta(pid, {"phase": "ready", "checkpoint": {
        "at": db.now(), "phase": "ready", "percent": 100, "label": "Entrevista completa",
    }})
    last = db.get_turns(pid)[-1] if db.get_turns(pid) else {}
    if (last.get("meta_json") or {}).get("type") != "finish":
        db.execute(
            "INSERT INTO turns(id,project_id,role,text,created_at,meta_json) VALUES(?,?,?,?,?,?)",
            (_pid(), pid, "assistant",
             "¡Entrevista completa! Ya tenemos el material de todos los temas. Revisa el manuscrito, "
             "diseña la portada y genera tus archivos: PDF para lectura, PDF para Amazon KDP y EPUB. "
             "Si quieres cambiar algo, usa «Corregir / añadir idea» y lo reescribo.",
             db.now(), json.dumps({"type": "finish"}, ensure_ascii=False)),
        )


def _ensure_plan(
    project_id: str, kind: str, hint: str,
    plan: dict | None = None, extra_topics: list[dict] | None = None,
    skip_ids: list[str] | None = None, overrides: dict | None = None,
) -> dict:
    plan = plan or suggest_plan(kind, hint)
    db.execute("DELETE FROM topics WHERE project_id=?", (project_id,))
    for t in build_topics(kind, plan, extra_topics, skip_ids, overrides):
        tid = f"{t['stage']}.{t['order_idx']}.{uuid.uuid4().hex[:6]}"
        db.execute(
            "INSERT INTO topics(id,project_id,stage,chapter_no,title,question,status,score,order_idx,meta_json) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (tid, project_id, t["stage"], t["chapter_no"], t["title"], t["question"], "pendiente", 0, t["order_idx"],
             json.dumps({"bank": t.get("bank", [t["question"]]), "theme": t.get("theme", ""),
                         "source_id": t.get("source_id", ""), "custom": t.get("custom", False)}, ensure_ascii=False)),
        )
        if t["order_idx"] == 0:
            db.execute("UPDATE projects SET current_topic_id=? WHERE id=?", (tid, project_id))
    p = db.get_project(project_id)
    meta = {
        **(p.get("meta") or {}), "plan": plan, "phase": "interview",
        "target_words": plan["target_words"],
        "checkpoint": {"at": db.now(), "phase": "interview", "percent": 0,
                       "label": "Plan aprobado · entrevista iniciada"},
    }
    db.execute(
        "UPDATE projects SET target_words=?, status='borrador', meta_json=?, updated_at=? WHERE id=?",
        (plan["target_words"], json.dumps(meta, ensure_ascii=False), db.now(), project_id),
    )
    return plan


def _start_conversation(
    pid: str, plan: dict, kind: str, title: str, hint: str,
    extra_topics: list[dict] | None = None, skip_ids: list[str] | None = None,
    overrides: dict | None = None,
) -> None:
    """Instala el plan aprobado y abre la entrevista sin borrar el descubrimiento."""
    _ensure_plan(pid, kind, hint, plan, extra_topics, skip_ids, overrides)
    db.execute("DELETE FROM drafts WHERE project_id=?", (pid,))
    p = db.get_project(pid)
    spec = normalize_format((p.get("meta") or {}).get("format"))
    persona = PERSONAS.get(p.get("persona", "clara"), PERSONAS["clara"])
    b = (p.get("meta") or {}).get("brief") or {}
    brief_note = ""
    if b.get("tono") or b.get("lector"):
        bits = []
        if b.get("tono"):
            bits.append(f"el tono {str(b['tono'])[:80]}")
        if b.get("lector"):
            bits.append(f"tu lector ideal ({str(b['lector'])[:90]})")
        brief_note = " Ya sabemos al menos " + " y ".join(bits) + ", así que no repetiremos lo que ya me contaste."
    greeting = (
        f"Perfecto, soy {persona['name']} y sigo llevando el micrófono. "
        f"Abrimos «{title}» con {len(plan['chapters'])} capítulos y un objetivo orientativo de "
        f"{plan['target_words']:,} palabras en {spec['label']} ({spec['font_size']} pt).{brief_note} "
        "Lo que aprobaste es la guía; si un tema se abre hacia otro, lo seguimos sin miedo. "
        "Empezamos."
    )
    db.execute(
        "INSERT INTO turns(id,project_id,role,text,created_at,meta_json) VALUES(?,?,?,?,?,?)",
        (_pid(), pid, "assistant", greeting, db.now(),
         json.dumps({"chapters": plan["chapters"], "type": "plan", "phase": "interview"}, ensure_ascii=False)),
    )
    first = db.get_topics(pid)[0]
    _next_turn(pid, first)
    db.execute("UPDATE projects SET status='borrador', updated_at=? WHERE id=?", (db.now(), pid))


def _current_skin() -> str:
    """GTA por defecto, sin pisar la skin que el autor ya guardó."""
    skin = db.get_setting("skin", DEFAULT_SKIN)
    return skin if skin in PALETTES else DEFAULT_SKIN


@app.get("/api/health")
def health():
    return {
        "ok": True, "keys": vault.status(), "stages": [s["id"] for s in STAGES],
        "personas": list(PERSONAS), "palettes": list(PALETTES),
        "personaDetails": {k: {kk: vv for kk, vv in v.items() if kk != "prompt"} for k, v in PERSONAS.items()},
        "paletteDetails": PALETTES,
        "formats": FORMAT_OPTIONS,
        "version": app.version,
        "privacy_mode": privacy_mode(),
        "voice_profile": db.get_setting("voice_profile", "latino"),
        "voiceProfiles": VOICE_PROFILES,
        "voiceSamples": VOICE_SAMPLES,
        "skin": _current_skin(),
        "visualKinds": visuals.KINDS,
        "capabilities": [
            "discovery", "memory", "chapter_budget", "resume", "catchup",
            "voice_switch", "wizard", "decisions", "embeddings", "structured_output",
            "observability", "live", "cover_ai_fallback", "audio_first", "background_book",
            "specialists", "multi_project", "author_identity", "autosave", "save_import_export",
            "privacy_selector", "chapter_catchup", "golden_lines", "session_stats", "web_share",
            "author_progress", "streaks", "achievements", "chapter_visuals", "voice_profiles",
            "full_skins", "fast_audio_queue",
        ],
    }


@app.get("/health")
def health_alias():
    """Alias para sondas y scripts antiguos que usaban /health."""
    return health()


@app.get("/api/formats")
def formats():
    """Opciones de tamaño, fuente y párrafo para el selector del frontend."""
    return FORMAT_OPTIONS


@app.get("/api/metrics")
def metrics():
    """Diagnóstico ligero: latencias y proveedores usados, sin contenido privado."""
    return {
        "ok": True, "version": app.version, **metrics_snapshot(),
        "route_ms": route_snapshot(), "live": live_status(),
    }


@app.get("/livez")
def livez():
    """El proceso responde; no comprueba dependencias (para el balanceador)."""
    return {"ok": True, "version": app.version}


@app.get("/readyz")
def readyz():
    """DB, worker y cola reales: `/api/health` siempre respondía `ok: true`."""
    checks: dict[str, object] = {}
    try:
        db.one("SELECT 1 AS ok")
        checks["db"] = "ok"
    except Exception as exc:
        checks["db"] = f"error: {type(exc).__name__}"
    checks["worker"] = "ok" if pipeline.worker_alive() else "error: caído"
    from datetime import datetime, timedelta, timezone
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat(timespec="seconds")
    stuck = db.many("SELECT id FROM jobs WHERE status='running' AND updated_at < ?", (cutoff,))
    checks["stuck_jobs"] = len(stuck)
    pending = db.one("SELECT COUNT(*) AS n FROM jobs WHERE status='queued'") or {"n": 0}
    checks["queued_jobs"] = pending["n"]
    healthy = checks["db"] == "ok" and checks["worker"] == "ok" and checks["stuck_jobs"] == 0
    return JSONResponse({"ok": healthy, "version": app.version, "checks": checks},
                        status_code=200 if healthy else 503)


@app.get("/api/live/status")
def live():
    """Voz en vivo (Gemini Live) disponible cuando hay key de Gemini."""
    return live_status()


@app.websocket("/api/live/ws")
async def live_voice(websocket: WebSocket, persona: str = "clara", title: str = ""):
    """Relé de Gemini Live: voz continua, ida y vuelta, con la personalidad elegida.

    El navegador envía PCM 16 kHz como bytes y recibe PCM de la respuesta. Si
    Gemini Live no está disponible, el frontend sigue con TTS/STT normal.
    """
    await websocket.accept()
    if privacy_mode():
        await websocket.send_json({
            "type": "error",
            "message": "La voz en vivo usa Gemini; desactiva el modo confidencial para hablar en vivo.",
        })
        await websocket.close()
        return
    key = vault.get("gemini")
    if not key:
        await websocket.send_json({"type": "error", "message": "Sin key de Gemini para voz en vivo"})
        await websocket.close()
        return
    person = PERSONAS.get(persona, PERSONAS["clara"])
    url = live_status()["endpoint"] + "?key=" + key
    setup = {
        "setup": {
            "model": "models/gemini-3.8-live",
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": person.get("voice", "Kore")}}},
            },
            "systemInstruction": {"parts": [{"text": (
                person["prompt"] + " Entrevista en español sobre el libro «" + str(title)[:120] +
                "». Una sola pregunta corta cada vez, con ritmo de radio; no inventes datos."
            )}]},
        }
    }
    try:
        import websockets

        async with websockets.connect(url, open_timeout=15, ping_interval=None) as upstream:
            await upstream.send(json.dumps(setup))
            ready = asyncio.Event()

            async def client_to_upstream():
                while True:
                    msg = await websocket.receive()
                    if msg.get("type") == "websocket.disconnect":
                        break
                    await ready.wait()
                    if msg.get("bytes"):
                        chunk = base64.b64encode(msg["bytes"]).decode()
                        await upstream.send(json.dumps({
                            "realtimeInput": {"audio": {
                                "data": chunk, "mimeType": "audio/pcm;rate=16000",
                            }},
                        }))
                    elif msg.get("text"):
                        try:
                            payload = json.loads(msg["text"])
                        except json.JSONDecodeError:
                            continue
                        if payload.get("type") == "text":
                            await upstream.send(json.dumps({"clientContent": {
                                "turns": [{"role": "user", "parts": [{"text": str(payload["text"])[:2000]}]}],
                                "turnComplete": True,
                            }}))

            async def upstream_to_client():
                async for raw in upstream:
                    data = json.loads(raw)
                    if "setupComplete" in data:
                        with _TELEMETRY_LOCK:
                            TELEMETRY["live_turns"] += 1
                        ready.set()
                        await websocket.send_json({"type": "ready"})
                    sc = data.get("serverContent") or {}
                    for part in (sc.get("modelTurn") or {}).get("parts") or []:
                        blob = (part.get("inlineData") or {}).get("data")
                        if blob:
                            await websocket.send_bytes(base64.b64decode(blob))
                        if part.get("text"):
                            await websocket.send_json({"type": "text", "text": str(part["text"])[:500]})
                    if sc.get("turnComplete"):
                        with _TELEMETRY_LOCK:
                            TELEMETRY["live_turns"] += 1
                        await websocket.send_json({"type": "turnComplete"})

            tasks = [asyncio.create_task(client_to_upstream()), asyncio.create_task(upstream_to_client())]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        try:
            await websocket.send_json({"type": "error", "message": type(exc).__name__})
        except Exception:
            pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


@app.post("/api/projects")
def create_project(body: ProjectIn):
    """Crea la partida y abre la entrevista de descubrimiento (aún sin temas sugeridos)."""
    pid = _pid()
    spec = normalize_format(body.format)
    mode = body.author_mode if body.author_mode in ("personal", "seudonimo", "apodo") else "personal"
    author = str(body.author_name or "").strip() or ("El autor" if mode == "personal" else "Anónimo")
    qmode = "audio" if body.voice_first else "text"
    meta = {
        "hint": body.hint, "format": spec, "phase": DISCOVERY_STAGE_ID,
        "brief": {}, "memory": [], "target_words": suggest_target_words(spec),
        "author_mode": mode, "author_name": author, "express": bool(body.express),
        "voice_first": bool(body.voice_first),
        "checkpoint": {"at": db.now(), "phase": DISCOVERY_STAGE_ID, "percent": 0,
                       "label": "Partida iniciada · descubrimiento"},
    }
    db.execute(
        "INSERT INTO projects(id,kind,title,subtitle,author,status,palette,persona,question_mode,answer_mode,"
        "stage,target_words,meta_json,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (pid, body.kind, body.title, "", author, "borrador", body.palette, body.persona,
         qmode, qmode, DISCOVERY_STAGE_ID, meta["target_words"],
         json.dumps(meta, ensure_ascii=False), db.now(), db.now()),
    )
    _install_discovery(pid, body.persona)
    return _state(pid)


@app.get("/api/projects")
def projects():
    out = []
    for p in db.list_projects():
        progress = _progress(p["id"])
        p["progress"] = progress
        meta = p.get("meta") or {}
        phase = meta.get("phase", "interview")
        if phase == DISCOVERY_STAGE_ID:
            phase = "discovery"
        p["phase"] = phase
        p["checkpoint"] = meta.get("checkpoint")
        p["brief"] = meta.get("brief") or {}
        phase_topics = db.get_topics(p["id"], DISCOVERY_STAGE_ID) if phase == "discovery" else db.get_topics(p["id"])
        done = sum(1 for t in phase_topics if t["status"] == "concluido")
        p["phase_progress"] = {
            "phase": phase, "done": done, "total": len(phase_topics),
            "percent": round(100 * done / len(phase_topics)) if phase_topics else 0,
            "label": {
                "discovery": "Descubrimiento", "plan_ready": "Plan listo",
                "interview": "Entrevista", "ready": "Terminado",
            }.get(phase, phase),
        }
        p["build"] = pipeline.build_status(p["id"])
        p["level"] = round(0.45 * p["phase_progress"]["percent"] + 0.25 * progress["percent"] + 0.30 * p["build"]["percent"])
        p["kind"] = p.get("kind") or "book"
        out.append(p)
    return out


@app.get("/api/projects/{pid}")
def project_state(pid: str):
    return _state(pid)


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    """Borra el proyecto y todos sus artefactos en una sola transacción."""
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404)
    # Rutas de archivos a eliminar (portadas, exports, audios, assets).
    paths: set[Path] = set()
    for a in db.many("SELECT path FROM assets WHERE project_id=?", (pid,)):
        if a.get("path"):
            paths.add(Path(a["path"]))
    for a in db.chapter_assets(pid):
        if a.get("path"):
            paths.add(Path(a["path"]))
    for folder in (EXPORT_DIR, COVER_DIR, AUDIO_DIR, ASSET_DIR):
        for f in folder.glob(f"{pid}_*"):
            paths.add(f)
    with db.transaction() as conn:
        conn.execute("DELETE FROM projects WHERE id=?", (pid,))  # FK en cascada
        conn.execute("DELETE FROM jobs WHERE project_id=?", (pid,))
        conn.execute("DELETE FROM decision_log WHERE project_id=?", (pid,))
        conn.execute("DELETE FROM usage_ledger WHERE project_id=?", (pid,))
    for f in paths:
        try:
            f.unlink(missing_ok=True)
        except OSError:
            pass
    return {"ok": True}


@app.post("/api/projects/{pid}/plan")
def regenerate_plan(pid: str, body: ProjectIn):
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404)
    meta = p.get("meta") or {}
    plan = suggest_plan(
        body.kind or p["kind"], body.hint or meta.get("hint", ""),
        meta.get("brief"), meta.get("memory"), meta.get("format"),
    )
    _ensure_plan(pid, body.kind or p["kind"], body.hint or meta.get("hint", ""), plan)
    return {"ok": True, "plan": plan, **_state(pid)}


@app.post("/api/projects/{pid}/plan/confirm")
def confirm_plan(pid: str, body: PlanEditIn):
    """Etapa previa al chat: el usuario edita capítulos y temas y da el visto bueno."""
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404)
    meta = p.get("meta") or {}
    plan = dict(meta.get("plan") or suggest_plan(
        p["kind"], str(meta.get("hint", "")), meta.get("brief"), meta.get("memory"), meta.get("format"),
    ))
    if body.chapters is not None:
        chapters = []
        for c in body.chapters:
            title = str(c.get("title", "")).strip()
            if not title:
                continue
            chapters.append({"no": len(chapters) + 1, "title": title[:90], "theme": str(c.get("theme", ""))[:90]})
        if not chapters:
            raise HTTPException(400, "Añade al menos un capítulo")
        plan["chapters"] = chapters
    if body.target_words:
        plan["target_words"] = max(1000, int(body.target_words))
    kind = body.kind or p["kind"]
    title = (body.title or p["title"]).strip() or p["title"]
    hint = body.hint if body.hint is not None else str(meta.get("hint", ""))
    spec = normalize_format(body.format if body.format is not None else meta.get("format"))
    merged = {**meta, "plan": plan, "hint": hint, "format": spec}
    db.execute(
        "UPDATE projects SET kind=?, title=?, meta_json=?, updated_at=? WHERE id=?",
        (kind, title, json.dumps(merged, ensure_ascii=False), db.now(), pid),
    )
    _start_conversation(pid, plan, kind, title, hint, body.extra_topics or [], body.remove_topic_ids or [], body.topic_overrides or {})
    return {"ok": True, **_state(pid)}


@app.post("/api/projects/{pid}/settings")
def update_settings(pid: str, body: SettingsIn):
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404)
    fields, vals = [], []
    for k in ("persona", "palette", "question_mode", "answer_mode", "title", "subtitle", "author"):
        v = getattr(body, k)
        if v is not None:
            fields.append(f"{k}=?")
            vals.append(v)
    if body.meta is not None or body.format is not None:
        merged = {**p.get("meta", {}), **(body.meta or {})}
        if body.format is not None:
            merged["format"] = normalize_format(body.format)
        fields.append("meta_json=?")
        vals.append(json.dumps(merged, ensure_ascii=False))
    if fields:
        fields.append("updated_at=?")
        vals += [db.now(), pid]
        db.execute(f"UPDATE projects SET {','.join(fields)} WHERE id=?", tuple(vals))
    return _state(pid)


def _platform_turn(pid: str, p: dict, question: str) -> dict:
    """Responde una pregunta sobre la app sin consumir el tema de la entrevista."""
    st = _state(pid)
    db.execute(
        "INSERT INTO turns(id,project_id,topic_id,role,text,created_at,meta_json) VALUES(?,?,?,?,?,?,?)",
        (_pid(), pid, None, "user", question, db.now(),
         json.dumps({"type": "platform_question"}, ensure_ascii=False)),
    )
    ans = platform_answer(p, st, question)
    aid = _pid()
    db.execute(
        "INSERT INTO turns(id,project_id,topic_id,role,text,created_at,meta_json) VALUES(?,?,?,?,?,?,?)",
        (aid, pid, None, "assistant", ans["answer"], db.now(),
         json.dumps({"type": "platform_answer", "model": ans["model"]}, ensure_ascii=False)),
    )
    db.log_decision(pid, p["stage"], "asesor-app", ans["model"], {"pregunta": question[:200]}, None)
    return {
        "ok": True, "answer": ans["answer"], "analysis": None, "topics_extracted": [],
        "tts_text": ans["answer"], "tts_turn_id": aid, **_state(pid),
    }


def _merge_reply(reply: str, question: str) -> str:
    """Reacción natural + una sola pregunta; si el modelo preguntó dos veces, deja una."""
    r = " ".join(str(reply or "").split()).strip()
    q = " ".join(str(question or "").split()).strip()
    if not r:
        return q
    if "?" not in r:
        return f"{r} {q}".strip() if q else r
    # El modelo a veces encadena dos preguntas. Conserva el texto previo y la
    # última (la sustantiva), que es la que hace avanzar la entrevista.
    if r.count("¿") >= 2:
        intro = r.split("¿")[0].strip()
        last = "¿" + r.split("¿")[-1].strip()
        r = (intro + " " + last).strip()
    return r


def _side_talk_turn(
    pid: str, p: dict, topic: dict, text: str, intent: str, reply: str,
    model: str, local_day: str = "",
) -> dict:
    """Charla o duda: responde en personaje sin consumir tema, cobertura ni memoria."""
    uid, aid = _pid(), _pid()
    db.execute(
        "INSERT INTO turns(id,project_id,topic_id,role,text,created_at,meta_json) VALUES(?,?,?,?,?,?,?)",
        (uid, pid, None, "user", text, db.now(),
         json.dumps({"type": "side_talk", "intent": intent}, ensure_ascii=False)),
    )
    fallback = (
        "Perdona, reformulo: " + (topic.get("question") or "¿me lo cuentas otra vez?")
        if intent == "duda" else "Aquí sigo, sin prisa."
    )
    answer = " ".join(str(reply or "").split()).strip() or fallback
    db.execute(
        "INSERT INTO turns(id,project_id,topic_id,role,text,created_at,meta_json) VALUES(?,?,?,?,?,?,?)",
        (aid, pid, None, "assistant", answer, db.now(),
         json.dumps({"type": "side_talk", "intent": intent, "model": model}, ensure_ascii=False)),
    )
    db.log_decision(pid, p["stage"], f"charla-{intent}", model, {"texto": text[:200]}, None)
    result = _state(pid, include_game=False)
    result["game"] = game.get_progress(pid)
    return {
        "ok": True, "mode": "chat", "analysis": None, "topics_extracted": [],
        "followup": None, "tts_text": answer, "tts_turn_id": aid,
        "memory_added": [], **result,
    }


@app.post("/api/projects/{pid}/ask")
def ask_platform(pid: str, body: AskIn):
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404)
    question = (body.question or "").strip()
    if not question:
        raise HTTPException(400, "Pregunta vacía")
    return _platform_turn(pid, p, question)


def _valid_local_day(value: str) -> str:
    """Acepta YYYY-MM-DD del dispositivo, pero acota el rango (anti-farmeo)."""
    from datetime import date, datetime, timedelta, timezone
    if not value:
        return ""
    try:
        day = date.fromisoformat(value[:10])
    except ValueError:
        raise HTTPException(400, "local_day debe ser YYYY-MM-DD")
    today = datetime.now(timezone.utc).date()
    if day < today - timedelta(days=7) or day > today + timedelta(days=1):
        raise HTTPException(400, "local_day fuera de rango")
    return value[:10]


def _answer_identity(pid: str, body: AnswerIn, request: Request) -> tuple[str, str]:
    op_id = (request.headers.get("idempotency-key") or body.op_id or "").strip()
    if op_id and not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", op_id):
        raise HTTPException(400, "op_id no válido")
    raw = json.dumps([
        pid, body.topic_id, body.text, body.via_audio, body.local_day,
        body.mode, body.hands_free,
    ], sort_keys=True, ensure_ascii=False)
    return op_id, hashlib.sha256(raw.encode()).hexdigest()


@app.post("/api/projects/{pid}/answer")
def answer(pid: str, body: AnswerIn, request: Request):
    """Reenvíos seguros: el mismo op_id devuelve la respuesta original."""
    op_id, req_hash = _answer_identity(pid, body, request)
    return _run_answer(pid, body, op_id, req_hash)


def _run_answer(pid: str, body: AnswerIn, op_id: str = "", req_hash: str = ""):
    if not op_id:
        return _answer_core(pid, body)
    try:
        state = db.idempotency_begin(op_id, req_hash)
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    if state == "done":
        cached = db.idempotency_response(op_id)
        if cached:
            return cached
    if state == "running":
        for _ in range(120):
            time.sleep(0.5)
            cached = db.idempotency_response(op_id)
            if cached:
                return cached
        raise HTTPException(409, "La respuesta anterior aún se está procesando")
    try:
        result = _answer_core(pid, body)
    except Exception:
        db.idempotency_discard(op_id)
        raise
    db.idempotency_finish(op_id, result)
    return result


def _answer_core(pid: str, body: AnswerIn):
    set_current_project(pid)
    body.mode = "chat" if body.mode == "chat" else "full"
    fast = body.mode == "chat" or body.hands_free
    p = db.get_project(pid)
    topic = db.one("SELECT * FROM topics WHERE id=? AND project_id=?", (body.topic_id, pid))
    if not p or not topic:
        raise HTTPException(404, "Tema no encontrado")
    body.local_day = _valid_local_day(body.local_day)
    text = (body.text or "").strip()
    if not text:
        raise HTTPException(400, "Respuesta vacía")
    if is_platform_question(text):
        return _platform_turn(pid, p, text)

    turns = db.get_turns(pid)
    topics = db.get_topics(pid)
    bank = _topic_meta(topic).get("bank") or [topic["question"]]
    budget = topic_budget(p, {**topic, "bank": bank}, topics)
    requested = {**topic, "asked": int(topic.get("asked", 0)), "bank": bank}
    verdict = analyze_answer(p, requested, text, turns, topics, budget, fast=fast)

    # El autor no siempre está hablando del libro: puede preguntar por la app,
    # saludar, bromear o pedir que le repitas la pregunta. Eso se responde, no
    # se analiza como material del capítulo ni hace avanzar el tema.
    intent = verdict.get("intent") or "contenido"
    if intent == "pregunta_app":
        return _platform_turn(pid, p, text)
    if intent in ("charla", "duda"):
        return _side_talk_turn(
            pid, p, topic, text, intent, verdict.get("reply", ""),
            verdict.get("model", "demo"), body.local_day,
        )

    # Solo el contenido real se rechaza si el tema ya se cerró. Las dudas,
    # saludos o preguntas sobre la app de un tema cerrado se responden arriba,
    # así el autor nunca recibe un 409 por decir «no entendí».
    if topic["status"] == "concluido" and topic["id"] != p.get("current_topic_id"):
        raise HTTPException(409, "Este tema ya está cerrado; ábrelo para volver a responder")

    turn_id = _pid()
    db.execute(
        "INSERT INTO turns(id,project_id,topic_id,role,text,created_at,meta_json) VALUES(?,?,?,?,?,?,?)",
        (turn_id, pid, topic["id"], "user", text, db.now(),
         json.dumps({
             "score": verdict["score"], "features": verdict["features"],
             "topics": verdict["topics"], "coverage": verdict["coverage"],
             "budget": budget["words"], "phase": (p.get("meta") or {}).get("phase"),
             "chapter_no": topic.get("chapter_no", 0),
         }, ensure_ascii=False)),
    )
    asked = int(topic.get("asked", 0)) + 1
    tm = {**_topic_meta(topic), "coverage": max(tm_coverage(topic), float(verdict.get("coverage") or 0))}
    db.execute(
        "UPDATE topics SET asked=?, score=?, meta_json=? WHERE id=?",
        (asked, verdict["score"], json.dumps(tm, ensure_ascii=False), topic["id"]),
    )

    if topic["stage"] == DISCOVERY_STAGE_ID:
        # La memoria se guarda en cada respuesta, aunque haya seguimiento.
        _merge_analysis(pid, verdict, topic)
        if verdict.get("complete") or asked >= 3:
            result = _advance_discovery(pid, topic["id"], fast=fast, reply=verdict.get("reply", ""))
        else:
            follow = _merge_reply(verdict.get("reply"), verdict.get("followup") or bank[asked % len(bank)])
            db.execute("UPDATE projects SET current_topic_id=?, updated_at=? WHERE id=?", (topic["id"], db.now(), pid))
            db.execute(
                "INSERT INTO turns(id,project_id,topic_id,role,text,created_at,meta_json) VALUES(?,?,?,?,?,?,?)",
                (_pid(), pid, topic["id"], "assistant", follow, db.now(),
                 json.dumps({
                     "question": follow, "why": verdict.get("reason", "Necesito un detalle más"),
                     "depth": "breve", "model": verdict.get("model", "demo"),
                     "followup": True, "phase": DISCOVERY_STAGE_ID,
                     "coverage": verdict["coverage"],
                 }, ensure_ascii=False)),
            )
            db.log_decision(pid, DISCOVERY_STAGE_ID, "cierre-de-brecha", verdict.get("model", "demo"), verdict, None)
            result = _state(pid, include_game=False)
    else:
        p = db.get_project(pid)
        revisions = (p.get("meta") or {}).get("revisions") or []
        if topic["stage"] == "contenido" and verdict["complete"] and not fast:
            content = draft_chapter(p, topic["chapter_no"], db.get_turns(pid, limit=None), db.get_topics(pid), revisions)
            db.execute(
                "INSERT INTO drafts(id,project_id,chapter_no,title,content,updated_at) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(project_id,chapter_no) DO UPDATE SET content=excluded.content, updated_at=excluded.updated_at",
                (_pid(), pid, topic["chapter_no"], topic["title"], content, db.now()),
            )
        if verdict.get("complete"):
            db.execute("UPDATE topics SET status='concluido' WHERE id=?", (topic["id"],))
            _advance_interview(pid, topic["id"], fast=fast, reply=verdict.get("reply", ""))
        else:
            follow = _merge_reply(verdict.get("reply"), verdict.get("followup") or bank[asked % len(bank)])
            db.execute("UPDATE projects SET current_topic_id=?, updated_at=? WHERE id=?", (topic["id"], db.now(), pid))
            db.execute(
                "INSERT INTO turns(id,project_id,topic_id,role,text,created_at,meta_json) VALUES(?,?,?,?,?,?,?)",
                (_pid(), pid, topic["id"], "assistant", follow, db.now(),
                 json.dumps({
                     "question": follow, "why": verdict.get("reason", "Brecha de información"),
                     "depth": "breve", "model": verdict.get("model", "demo"),
                     "followup": True, "coverage": verdict["coverage"],
                 }, ensure_ascii=False)),
            )
            db.log_decision(pid, topic["stage"], "cierre-de-brecha", verdict.get("model", "demo"), verdict, None)
        result = _state(pid, include_game=False)
    # Constancia: la fecha local del dispositivo manda, no la del servidor.
    progress_delta = game.record_answer(
        pid, words=len(text.split()), via_audio=body.via_audio,
        local_day=body.local_day, stats=result.get("stats"),
    )
    result["game"] = game.get_progress(pid)
    # Análisis profundo en segundo plano: la entrevista sigue sin esperar al libro.
    pipeline.queue_digest(pid, turn_id, topic["id"])
    # Autoguardado: cada respuesta deja una partida exacta, sin depender del botón.
    db.patch_meta(pid, {"checkpoint": {
        "at": db.now(), "phase": result["phase"], "percent": result["phase_progress"]["percent"],
        "label": result["phase_progress"]["label"],
        "next": (result.get("current") or {}).get("title", "Revisar el plan"),
    }})
    # El cliente puede empezar a hablar esta respuesta mientras termina de pintar.
    # El último turno ya viene en el estado: evitar otra conexión y `rowid DESC`.
    assistant = next((t for t in reversed(result.get("turns") or []) if t.get("role") == "assistant"), {})
    return {
        "ok": True, "mode": body.mode,
        "analysis": {k: verdict[k] for k in ("score", "features", "coverage")},
        "topics_extracted": verdict["topics"],
        "followup": None if verdict.get("complete") else {
            "question": verdict.get("followup"), "reason": verdict.get("reason"),
            "model": verdict.get("model"),
        },
        "tts_text": assistant.get("text", ""), "tts_turn_id": assistant.get("id", ""),
        "memory_added": verdict.get("memory") or [], "progress_delta": progress_delta, **result,
    }


@app.post("/api/projects/{pid}/check")
def check_topic(pid: str, body: CheckIn):
    topic = db.one("SELECT * FROM topics WHERE id=? AND project_id=?", (body.topic_id, pid))
    if not topic:
        raise HTTPException(404)
    if topic["stage"] == DISCOVERY_STAGE_ID:
        return _advance_discovery(pid, topic["id"])
    p = db.get_project(pid)
    if topic["stage"] == "contenido":
        revisions = (p.get("meta") or {}).get("revisions") or []
        content = draft_chapter(p, topic["chapter_no"], db.get_turns(pid, limit=None), db.get_topics(pid), revisions)
        db.execute(
            "INSERT INTO drafts(id,project_id,chapter_no,title,content,updated_at) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(project_id,chapter_no) DO UPDATE SET content=excluded.content, updated_at=excluded.updated_at",
            (_pid(), pid, topic["chapter_no"], topic["title"], content, db.now()),
        )
    db.execute("UPDATE topics SET status='concluido' WHERE id=?", (topic["id"],))
    _advance_interview(pid, topic["id"])
    pipeline.queue_digest(pid, "", topic["id"])
    s = _state(pid)
    badges = game.sync_stats(pid, s.get("stats"))
    s["game"] = game.get_progress(pid)
    return {"ok": True, "progress_delta": {"badges": badges, "xp_delta": sum(b["xp"] for b in badges)}, **s}


@app.post("/api/projects/{pid}/checkpoint")
def save_checkpoint(pid: str):
    """Guarda explicí-tamente la partida con fase, porcentaje y siguiente acción."""
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404)
    st = _state(pid)
    cp = {
        "at": db.now(), "phase": st["phase"], "percent": st["phase_progress"]["percent"],
        "label": st["phase_progress"]["label"],
        "next": (st.get("current") or {}).get("title", "Revisar el plan"),
    }
    db.patch_meta(pid, {"checkpoint": cp})
    return {"ok": True, "checkpoint": cp, **_state(pid)}


@app.post("/api/projects/{pid}/catchup")
def catchup(pid: str, body: CatchupIn | None = None):
    """Ponerme al día: resumen general o de un capítulo, y continuación exacta."""
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404)
    st = _state(pid)
    chapter = (body.chapter_no if body else None)
    result = build_catchup(p, st, p.get("persona", "clara"), chapter)
    db.execute(
        "INSERT INTO turns(id,project_id,topic_id,role,text,created_at,meta_json) VALUES(?,?,?,?,?,?,?)",
        (_pid(), pid, (st.get("current") or {}).get("id"), "assistant", result["greeting"], db.now(),
         json.dumps({"type": "catchup", "phase": st["phase"], "model": result["model"]}, ensure_ascii=False)),
    )
    badge = game.record_event(pid, "catchup")
    return {"ok": True, "badge": badge, **result}


@app.post("/api/projects/{pid}/reopen")
def reopen_topic(pid: str, body: CheckIn):
    db.execute("UPDATE topics SET status='pendiente' WHERE id=? AND project_id=?", (body.topic_id, pid))
    db.execute("UPDATE projects SET status='borrador', current_topic_id=?, updated_at=? WHERE id=?",
               (body.topic_id, db.now(), pid))
    return _state(pid)


@app.post("/api/projects/{pid}/revise")
def revise_project(pid: str, body: RevisionIn):
    """Correcciones o ideas nuevas (texto o voz): la IA las ordena y reescribe capítulos."""
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404)
    text = (body.text or "").strip()
    if not text:
        raise HTTPException(400, "Escribe o dicta el cambio")
    topic = None
    if body.topic_id:
        topic = db.one("SELECT * FROM topics WHERE id=? AND project_id=?", (body.topic_id, pid))
    if topic is None:
        topic = db.one(
            "SELECT * FROM topics WHERE id=? AND project_id=?",
            (p.get("current_topic_id") or "", pid),
        )
    meta = p.get("meta") or {}
    revisions = list(meta.get("revisions") or [])
    chapters = [
        {"no": d["chapter_no"], "title": d["title"]}
        for d in db.many("SELECT * FROM drafts WHERE project_id=? ORDER BY chapter_no", (pid,))
    ] or (meta.get("plan") or {}).get("chapters", [])
    classified = classify_revision(text)
    organized = organize_ideas(p, topic, text, chapters, revisions)
    entry = {
        "id": _pid(), "type": classified["type"], "text": text,
        "summary": classified["summary"], "topic_id": (topic or {}).get("id"),
        "chapter_no": (topic or {}).get("chapter_no", 0),
        "ideas": organized["ideas"], "created_at": db.now(),
    }
    revisions.append(entry)
    db.patch_meta(pid, {"revisions": revisions[-60:], "idea_map": organized["ideas"]})
    # Reanálisis completo en background: reordena, regenera e integra todo como
    # una sola pieza, sin hacer esperar al autor en el chat.
    pipeline.queue_rebuild(pid, classified["type"])
    db.execute(
        "INSERT INTO turns(id,project_id,topic_id,role,text,created_at,meta_json) VALUES(?,?,?,?,?,?,?)",
        (_pid(), pid, (topic or {}).get("id"), "user", text, db.now(),
         json.dumps({"type": "revision", "kind": classified["type"]}, ensure_ascii=False)),
    )
    ack = (
        f"Anotado como {classified['type']}. He registrado {len(organized['ideas'])} idea(s) "
        "y estoy reordenando y reescribiendo el libro en segundo plano. Verás cada capítulo "
        "actualizarse en la pestaña «Libro»."
    )
    db.execute(
        "INSERT INTO turns(id,project_id,topic_id,role,text,created_at,meta_json) VALUES(?,?,?,?,?,?,?)",
        (_pid(), pid, (topic or {}).get("id"), "assistant", ack, db.now(),
         json.dumps({"type": "revision_ack", "ideas": organized["ideas"], "model": organized["model"]}, ensure_ascii=False)),
    )
    db.log_decision(pid, p["stage"], "editor-de-ideas", organized["model"], organized, None)
    return {"ok": True, "revision": entry, "organized": organized, **_state(pid)}


@app.post("/api/projects/{pid}/revise_audio")
async def revise_audio(pid: str, audio: UploadFile = File(...), hint: str = Form("")):
    """Corrección dictada: STT + clasificación + orden y formato para el libro."""
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404)
    data = await audio.read()
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(413, "Audio demasiado grande (máx. 25 MB)")
    suffix = Path(audio.filename or "audio.webm").suffix or ".webm"
    apath = AUDIO_DIR / f"{pid}_{_pid()}{suffix}"
    await run_in_threadpool(apath.write_bytes, data)
    result = await run_in_threadpool(transcribe, data, apath.name, "")
    if not result:
        raise HTTPException(502, "Sin transcripción disponible: escribe el cambio o configura una key de STT")
    text = (result.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "No se capturó voz: inténtalo de nuevo")
    return await run_in_threadpool(
        revise_project, pid, RevisionIn(text=text, topic_id=p.get("current_topic_id"))
    )


class DraftIn(BaseModel):
    content: str


@app.post("/api/projects/{pid}/draft/{chapter_no}")
def save_draft(pid: str, chapter_no: int, body: DraftIn):
    """Guarda la edición manual del capítulo hecha en el editor."""
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404)
    topic = db.one("SELECT * FROM topics WHERE project_id=? AND chapter_no=? ORDER BY order_idx LIMIT 1",
                   (pid, chapter_no))
    title = (topic or {}).get("title") or f"Capítulo {chapter_no}"
    db.execute(
        "INSERT INTO drafts(id,project_id,chapter_no,title,content,updated_at) VALUES(?,?,?,?,?,?) "
        "ON CONFLICT(project_id,chapter_no) DO UPDATE SET content=excluded.content, updated_at=excluded.updated_at",
        (_pid(), pid, chapter_no, title, body.content, db.now()),
    )
    return {"ok": True, "chapter_no": chapter_no}


@app.post("/api/stt")
async def stt(project_id: str = Form(...), audio: UploadFile = File(...), hint: str = Form("")):
    """Transcripción literal: ni pistas del tema ni limpieza destructiva.

    El trabajo de red va en threadpool para no congelar /api/health ni el relay
    de voz en vivo mientras Groq o Gemini responden.
    """
    data = await audio.read()
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(413, "Audio demasiado grande (máx. 25 MB)")
    if not _SAFE_NAME.match(project_id or ""):
        raise HTTPException(400, "project_id no válido")
    suffix = Path(audio.filename or "audio.webm").suffix or ".webm"
    if not re.match(r"^\.[A-Za-z0-9]{1,8}$", suffix):
        suffix = ".webm"
    # Modo confidencial: el audio no se persiste en disco.
    if privacy_mode():
        result = await run_in_threadpool(transcribe, data, "", "")
        result = result or {}
        result["ok"] = bool(result.get("text"))
        result["audio_path"] = ""
        return result
    apath = AUDIO_DIR / f"{project_id}_{_pid()}{suffix}"
    await run_in_threadpool(apath.write_bytes, data)
    result = await run_in_threadpool(transcribe, data, apath.name, "")
    if not result:
        return {"ok": False, "text": "", "confidence": None, "provider": "none",
                "message": "Sin key de STT: escribe la respuesta o usa el micrófono del navegador."}
    result["ok"] = True
    result["audio_path"] = ""
    return result


@app.post("/api/tts")
def tts(body: TTSIn):
    if privacy_mode():
        return Response(status_code=503, content=b"")
    persona = {**PERSONAS.get(body.persona, PERSONAS["clara"]), "key": body.persona}
    chosen = VOICE_PROFILES.get(body.profile) if body.profile else None
    profile = {**chosen, "key": body.profile} if chosen else None
    result = synthesize(_clean_speech(body.text)[:1200] or body.text[:1200], persona, profile=profile)
    if not result:
        return Response(status_code=503, content=b"")
    return Response(content=result["audio"], media_type=result["mime"], headers={"X-Provider": result["provider"]})


_FILLER_RE = re.compile(
    r"\b(?:mmm+|mm+|eh+|em+|ehm+|uh+|um+|hmm+|hm+|pff+|uf+|ay+|oh+|ah+)\b",
    re.IGNORECASE,
)
_EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\u2b00-\u2bff]+"
)


def _clean_speech(text: str) -> str:
    """Texto listo para voz: sin muletillas leídas letra a letra, emojis ni markdown."""
    t = str(text or "")
    t = _EMOJI_RE.sub("", t)
    t = re.sub(r"[*_#`>~|]+", "", t)
    t = _FILLER_RE.sub("", t)
    t = t.replace("…", ".")
    t = re.sub(r"\.{2,}", ".", t)
    t = re.sub(r",{2,}", ",", t)
    t = re.sub(r"([!?])\1+", r"\1", t)
    t = re.sub(r"\s+\.", ".", t)
    t = re.sub(r"\.\s*,", ".", t)
    t = re.sub(r",\s*\.", ".", t)
    t = re.sub(r"(?:\.\s*){2,}", ". ", t)
    t = re.sub(r"\s+([,;:!?])", r"\1", t)
    t = re.sub(r",\s*,", ",", t)
    t = re.sub(r"\s+(?:y|e|o)\.$", ".", t, flags=re.IGNORECASE)
    t = re.sub(r"\s{2,}", " ", t).strip()
    t = re.sub(r"^[\s,.\-]+", "", t)
    t = re.sub(r"[\s,;:\-]+$", "", t)
    return t


def _tts_phrases(text: str, target: int = 240, limit: int = 6) -> list[str]:
    """Agrupa frases completas en bloques cortos: suena antes sin romper la entonación.

    Solo parte por comas cuando la frase es muy larga (evita cortes robóticos).
    """
    clean = _clean_speech(text)[:1600]
    if not clean:
        return []
    out: list[str] = []
    cur = ""
    for sentence in re.split(r"(?<=[.!?…])\s+", clean):
        if not sentence:
            continue
        pieces = re.split(r"(?<=,)\s+", sentence) if len(sentence) > 360 else [sentence]
        for piece in pieces:
            if not piece:
                continue
            if not cur:
                cur = piece
            elif len(cur) + 1 + len(piece) <= target:
                cur += " " + piece
            else:
                out.append(cur)
                cur = piece
    if cur:
        out.append(cur)
    # Fusiona fragmentos muy cortos con el anterior para que no suenen a telegrama.
    merged: list[str] = []
    for p in out:
        if merged and len(p) < 28:
            merged[-1] = merged[-1] + " " + p
        else:
            merged.append(p)
    out = merged
    # Latencia: si el primer bloque es largo, adelanta su primera frase como
    # bloque inicial corto. El reproductor arranca con i=0, así el audio suena
    # enseguida mientras se sintetiza el resto (menos tiempo hasta el primer sonido).
    if out and len(out[0]) > 110:
        head = out[0]
        for m in re.finditer(r"[.!?…]\s", head):
            end = m.start() + 1
            if 40 <= end <= 110:
                rest = head[m.end():].strip()
                if rest:
                    out = [head[:end], rest] + out[1:]
                break
    if len(out) > limit:
        out = out[: limit - 1] + [" ".join(out[limit - 1:])]
    return out


@app.post("/api/tts/stream")
def tts_stream(body: TTSIn):
    """Voz por frases: sintetiza en paralelo y envía cada bloque en cuanto está listo.

    NDJSON (una línea por bloque) con el audio en base64. El cliente reproduce
    en orden y arranca con el primero, sin esperar al MP3 completo.
    """
    if privacy_mode():
        return StreamingResponse(iter(()), media_type="application/x-ndjson")
    persona = {**PERSONAS.get(body.persona, PERSONAS["clara"]), "key": body.persona}
    chosen = VOICE_PROFILES.get(body.profile) if body.profile else None
    profile = {**chosen, "key": body.profile} if chosen else None
    phrases = _tts_phrases(body.text)
    if not phrases:
        return StreamingResponse(iter(()), media_type="application/x-ndjson")

    pool = ThreadPoolExecutor(max_workers=min(4, len(phrases)))

    def frames():
        futures = [pool.submit(synthesize, phrase, persona, profile=profile) for phrase in phrases]
        try:
            for i, future in enumerate(futures):
                try:
                    result = future.result()
                except Exception:
                    result = None
                if not result:
                    continue
                line = json.dumps({
                    "i": i,
                    "audio": base64.b64encode(result["audio"]).decode("ascii"),
                    "mime": result["mime"],
                    "provider": result["provider"],
                }, ensure_ascii=False)
                yield (line + "\n").encode("utf-8")
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    return StreamingResponse(
        frames(), media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Stream": "phrases"},
    )


@app.post("/api/projects/{pid}/cover")
def cover(pid: str, body: CoverIn):
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404)
    ai, ai_model = None, None
    if body.use_ai:
        meta = p.get("meta") or {}
        hint = meta.get("hint") if isinstance(meta, dict) else None
        promise = meta.get("promise") if isinstance(meta, dict) else None
        prompt = (
            f"Artistic book cover artwork for a Spanish nonfiction book. "
            f"Title (do NOT render any text): '{p['title']}'. "
            f"Theme: {hint or promise or 'ideas of the author'}. "
            f"Visual style: {body.style}. Color palette: {body.palette}. "
            "Composition: one clear focal subject, cinematic lighting, rich texture, "
            "vertical 2:3, subject in the lower two thirds, calm uncluttered area in the "
            "upper third reserved for the title, strong contrast so type will read at thumbnail size. "
            "Premium editorial illustration, painterly and atmospheric, not flat or clipart. "
            "No text, no letters, no words, no watermark, no logo, no border."
        )
        res = generate_image(prompt)
        ai = res["image"] if res else None
        ai_model = res["provider"] if res else None
    path = compose_cover(p, palette=body.palette, style=body.style, subtitle_override=body.subtitle, ai_image=ai)
    aid = _pid()
    db.execute(
        "INSERT INTO assets(id,project_id,kind,path,prompt,model,license_flag,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (aid, pid, "cover", str(path), f"style={body.style};palette={body.palette}",
         ai_model or "local", "verificar" if ai else "comercial-local", db.now()),
    )
    qa = inspect_image(
        path.read_bytes(),
        "Revisión de portada: ¿el título es legible y la composición tiene buen contraste? Responde en español con una frase corta.",
    )
    # QA con Decisiones: una comprobación calibrada y de 0 tokens de salida.
    qa_decision = decide(
        {"titulo_legible": {
            "type": "noul",
            "instructions": "¿La portada descrita tiene un título legible y buen contraste para una miniatura de librería?",
            "criteria": {
                "true_description": "Alto contraste, título claro, composición equilibrada en vertical.",
                "false_description": "Texto ilegible, poco contraste o composición recargada.",
            },
        }},
        json.dumps({"titulo": p["title"], "estilo": body.style, "paleta": body.palette,
                    "revision_visual": qa or "sin revisión visual disponible"}, ensure_ascii=False),
    )
    return {
        "ok": True,
        "badge": game.record_event(pid, "cover"),
        "url": f"/api/files/{path.name}",
        "asset": db.one("SELECT * FROM assets WHERE id=?", (aid,)),
        "qa": qa,
        "qa_probability": ((qa_decision or {}).get("titulo_legible") or {}).get("noul"),
        "ai_model": ai_model,
        "fallback": bool(body.use_ai and not ai),
    }


@app.post("/api/projects/{pid}/export")
def export_project(pid: str, body: ExportIn):
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404)
    chapters = []
    visuals_by_chapter = {}
    for a in db.chapter_assets(pid):
        visuals_by_chapter.setdefault(a["chapter_no"], []).append({
            "path": a["path"], "caption": a["caption"], "alt": a["alt"],
            "width_pct": a["width_pct"], "model": a["model"],
        })
    for d in db.many("SELECT * FROM drafts WHERE project_id=? ORDER BY chapter_no", (pid,)):
        chapters.append({"no": d["chapter_no"], "title": d["title"], "content": d["content"],
                         "visuals": visuals_by_chapter.get(d["chapter_no"], [])})
    if not chapters:
        raise HTTPException(400, "Aún no hay capítulos redactados")
    cover_asset = db.one("SELECT * FROM assets WHERE project_id=? AND kind='cover' ORDER BY created_at DESC LIMIT 1", (pid,))
    cover_path = Path(cover_asset["path"]) if cover_asset else None
    urls = {}
    requested = set(body.formats)
    if "pdf" in requested or "pdf_read" in requested:
        f = export_interior_pdf(p, chapters)
        urls["pdf"] = f"/api/files/{f.name}"
    if requested & {"pdf_kdp", "pdf_amazon", "amazon"}:
        f = export_interior_pdf(p, chapters, amazon=True)
        urls["pdf_kdp"] = f"/api/files/{f.name}"
    if "epub" in requested:
        f = export_epub(p, chapters, cover_path)
        urls["epub"] = f"/api/files/{f.name}"
    if requested & {"cover_print", "print_cover", "pdf_print"} and cover_path:
        f = make_print_cover_pdf(cover_path, p, estimate_pages(p, chapters))
        urls["cover_print"] = f"/api/files/{f.name}"
    if cover_path:
        urls["cover_png"] = f"/api/files/{cover_path.name}"
    db.execute(
        "INSERT INTO assets(id,project_id,kind,path,prompt,model,license_flag,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (_pid(), pid, "export", json.dumps(urls), "+".join(sorted(requested)), "local", "local", db.now()),
    )
    badges = [b for b in (game.record_event(pid, "export"),
                          game.book_completed(pid, pipeline.build_status(pid).get("percent", 0))) if b]
    return {"ok": True, "files": urls, "badges": badges}


class MatterIn(BaseModel):
    sections: list[str] = []


@app.get("/api/projects/{pid}/matter")
def matter_get(pid: str):
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404, "Proyecto no encontrado")
    meta = p.get("meta") or {}
    if isinstance(meta, str):
        meta = json.loads(meta or "{}")
    return {"ok": True, "matter": meta.get("matter") or {}, "sections": list(MATTER_SECTIONS.keys())}


@app.post("/api/projects/{pid}/matter")
def matter_generate(pid: str, body: MatterIn):
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404, "Proyecto no encontrado")
    chapters = [{"no": d["chapter_no"], "title": d["title"], "content": d["content"]}
                for d in db.many("SELECT * FROM drafts WHERE project_id=? ORDER BY chapter_no", (pid,))]
    turns = db.get_turns(pid, limit=None)
    topics = db.get_topics(pid)
    meta = p.get("meta") or {}
    if isinstance(meta, str):
        meta = json.loads(meta or "{}")
    existing = meta.get("matter") or {}
    want = body.sections or list(MATTER_SECTIONS.keys())
    generated = generate_matter(p, chapters, turns, topics, want)
    merged = {**existing, **generated}
    db.patch_meta(pid, {"matter": merged})
    return {"ok": True, "matter": merged}


@app.post("/api/projects/{pid}/package")
def package_project(pid: str):
    """Paquete ZIP: carpeta 'amazon' (listo para KDP) y carpeta 'digital' (PDF con portada)."""
    import zipfile
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404, "Proyecto no encontrado")
    chapters = [{"no": d["chapter_no"], "title": d["title"], "content": d["content"],
                 "visuals": []} for d in db.many("SELECT * FROM drafts WHERE project_id=? ORDER BY chapter_no", (pid,))]
    if not chapters:
        raise HTTPException(400, "Aún no hay capítulos redactados")
    cover_asset = db.one("SELECT * FROM assets WHERE project_id=? AND kind='cover' ORDER BY created_at DESC LIMIT 1", (pid,))
    cover_path = Path(cover_asset["path"]) if cover_asset else None
    meta = p.get("meta") or {}
    if isinstance(meta, str):
        meta = json.loads(meta or "{}")

    reading = export_interior_pdf(p, chapters)
    kdp = export_interior_pdf(p, chapters, amazon=True)
    epub_path = export_epub(p, chapters, cover_path)
    cover_pdf = make_print_cover_pdf(cover_path, p, estimate_pages(p, chapters)) if cover_path else None
    digital = prepend_cover(cover_path, reading, TRIM_SIZES[format_spec(p)["trim"]]) if cover_path else reading

    matter = meta.get("matter") or {}
    blurb = (matter.get("back_blurb") or {}).get("text") or meta.get("back_blurb") or p.get("subtitle") or ""
    meta_txt = (
        f"TITULO: {p.get('title','')}\nAUTOR: {p.get('author','')}\n"
        f"SUBTITULO: {p.get('subtitle','')}\n\nDESCRIPCION:\n{blurb}\n\n"
        f"KEYWORDS: (añade 7)\nCATEGORIAS: (elige 2)\nPRECIO: (tú decides)\n"
        f"ISBN: {meta.get('isbn','')}\n"
    )

    zip_path = EXPORT_DIR / f"{pid}_paquete.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(kdp, f"amazon/{kdp.name}")
        z.write(epub_path, f"amazon/{epub_path.name}")
        if cover_pdf:
            z.write(cover_pdf, f"amazon/{cover_pdf.name}")
        z.writestr("amazon/metadata.txt", meta_txt)
        z.write(digital, f"digital/{digital.name}")
        z.write(epub_path, f"digital/{epub_path.name}")
        if cover_path:
            z.write(cover_path, f"digital/{cover_path.name}")
    return {"ok": True, "url": f"/api/files/{zip_path.name}", "files": {
        "amazon": ["interior_kdp.pdf", "epub", "cover_print.pdf", "metadata.txt"],
        "digital": ["pdf_con_portada.pdf", "epub", "portada.png"],
    }}


_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_FILE_FOLDERS = tuple(f.resolve() for f in (EXPORT_DIR, COVER_DIR, AUDIO_DIR, ASSET_DIR))


@app.get("/api/files/{name}")
def get_file(name: str):
    """Sirve solo archivos generados por la app, nunca rutas del servidor."""
    if not _SAFE_NAME.match(name) or ".." in name or "/" in name or "\\" in name:
        raise HTTPException(400, "Nombre de archivo no válido")
    for folder in _FILE_FOLDERS:
        p = (folder / name).resolve()
        if p.parent == folder and p.is_file():
            return FileResponse(str(p), filename=name)
    raise HTTPException(404, "Archivo no encontrado")


KEY_PROVIDERS = ("groq", "gemini", "openrouter", "google", "nvidia", "roboflow", "moondream")


@app.get("/api/settings/keys")
def keys_status():
    return {p: {"set": bool(vault.get(p)), "masked": vault.masked(p)} for p in KEY_PROVIDERS}


@app.post("/api/settings/keys")
def set_key(body: KeyIn):
    if body.provider not in KEY_PROVIDERS:
        raise HTTPException(400, "Proveedor no soportado")
    vault.set(body.provider, body.key)
    return {"ok": True, "provider": body.provider, "masked": vault.masked(body.provider)}


@app.get("/api/settings/integrations")
def integrations():
    """Estado de integraciones avanzadas (QA visual de portada)."""
    if privacy_mode():
        # Modo confidencial: ni se consultan servicios visuales externos.
        return {"roboflow_projects": [], "moondream": False, "privacy_mode": True}
    return {
        "roboflow_projects": roboflow_projects(),
        "moondream": bool(vault.get("moondream")),
        "privacy_mode": False,
    }


# ---------------------------------------------------------------------------
# v1.5: libro en vivo, partidas portables y privacidad
# ---------------------------------------------------------------------------

@app.get("/api/projects/{pid}/build")
def build_state(pid: str):
    """Tablero del manuscrito en construcción ( sondeo ligero del móvil )."""
    if not db.get_project(pid):
        raise HTTPException(404)
    return pipeline.build_status(pid)


@app.post("/api/projects/{pid}/rebuild")
def rebuild_book(pid: str):
    """Volver a analizar, reordenar, regenerar e integrar todo el libro."""
    if not db.get_project(pid):
        raise HTTPException(404)
    job = pipeline.queue_rebuild(pid, "reanálisis manual")
    return {"ok": True, "job": job, **pipeline.build_status(pid)}


@app.get("/api/projects/{pid}/save")
def export_save(pid: str):
    """Descarga de la partida completa: nada de lo conversado se pierde."""
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404)
    return {
        "format": "libroia-save-v1.7", "version": app.version, "exported_at": db.now(),
        "project": p,
        "topics": db.get_topics(pid),
        "turns": db.get_turns(pid, limit=None),
        "drafts": db.many("SELECT * FROM drafts WHERE project_id=? ORDER BY chapter_no", (pid,)),
        "assets": db.many("SELECT * FROM assets WHERE project_id=? ORDER BY created_at", (pid,)),
        "chapter_assets": db.chapter_assets(pid),
    }


_PROJECT_COLUMNS = ("id", "kind", "title", "subtitle", "author", "status", "palette", "persona",
                    "question_mode", "answer_mode", "stage", "current_topic_id", "target_words",
                    "meta_json", "created_at", "updated_at")
# Allowlist explícita: una partida es un archivo del usuario y no puede elegir
# columnas SQL arbitrarias ni colar `project_id` de otro proyecto.
_IMPORT_COLUMNS = {
    "topics": ("id", "stage", "chapter_no", "title", "question", "status", "score",
               "order_idx", "asked", "meta_json"),
    "turns": ("id", "topic_id", "role", "text", "audio_path", "confidence", "created_at",
              "meta_json", "op_id"),
    "drafts": ("id", "chapter_no", "title", "content", "updated_at"),
    "assets": ("id", "kind", "path", "prompt", "model", "license_flag", "created_at"),
    "chapter_assets": ("id", "chapter_no", "kind", "path", "caption", "alt", "width_pct",
                       "prompt", "source", "model", "license_flag", "created_at"),
}


@app.post("/api/projects/import")
def import_save(body: ImportIn):
    """Restaura una partida exportada como proyecto nuevo, en una sola transacción."""
    data = body.data or {}
    project = data.get("project") or {}
    if not isinstance(project, dict) or not project.get("id"):
        raise HTTPException(400, "Partida no válida")
    if len(json.dumps(data, ensure_ascii=False, default=str)) > 50_000_000:
        raise HTTPException(413, "Partida demasiado grande")
    if not isinstance(data.get("topics"), list):
        data["topics"] = []
    pid = _pid()
    p = dict(project)
    p.update({"id": pid, "created_at": db.now(), "updated_at": db.now()})
    defaults = {"kind": "book", "title": "Libro importado", "subtitle": "", "author": "",
                "status": "borrador", "palette": "editorial", "persona": "clara",
                "question_mode": "audio", "answer_mode": "audio", "stage": DISCOVERY_STAGE_ID,
                "subtitle": "", "author": "", "current_topic_id": ""}
    stage_ids = {t.get("id") for t in STAGES}
    values = []
    for c in _PROJECT_COLUMNS:
        if c == "meta_json":
            meta = p.get("meta") if isinstance(p.get("meta"), dict) else data.get("meta")
            v = json.dumps(meta or {}, ensure_ascii=False)
        elif c == "target_words":
            try:
                v = max(1000, min(200000, int(p.get(c) or 40000)))
            except (TypeError, ValueError):
                v = 40000
        else:
            v = p.get(c)
            if v is None or (isinstance(v, str) and not v.strip()):
                v = defaults.get(c, "")
            if c == "stage" and v not in stage_ids:
                v = DISCOVERY_STAGE_ID
            if c in ("question_mode", "answer_mode") and v not in ("audio", "text"):
                v = "audio"
            if c == "persona" and v not in PERSONAS:
                v = "clara"
            if c == "palette" and v not in PALETTES:
                v = "editorial"
        values.append(v)
    with db.transaction() as conn:
        conn.execute(
            f"INSERT INTO projects({','.join(_PROJECT_COLUMNS)}) "
            f"VALUES({','.join('?' for _ in _PROJECT_COLUMNS)})",
            tuple(values),
        )
        for table, cols in _IMPORT_COLUMNS.items():
            rows = data.get(table) or []
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                r = {c: row.get(c) for c in cols}
                r["id"] = _pid()
                row_defaults = {
                    "topics": {"stage": DISCOVERY_STAGE_ID, "title": "Tema", "question": "¿Qué nos cuentas?"},
                    "turns": {"role": "user", "text": "", "created_at": db.now()},
                    "drafts": {"title": "Capítulo", "updated_at": db.now()},
                }.get(table, {})
                for col, default in row_defaults.items():
                    if col in r and (r[col] is None or (isinstance(r[col], str) and not r[col].strip())):
                        r[col] = default() if callable(default) else default
                if table == "drafts" and r.get("chapter_no") is None:
                    r["chapter_no"] = 1
                if "meta_json" in r and not isinstance(r["meta_json"], str):
                    r["meta_json"] = json.dumps(r["meta_json"] or {}, ensure_ascii=False)
                if "created_at" in r and not r["created_at"]:
                    r["created_at"] = db.now()
                # Los campos ausentes usan el DEFAULT de la tabla: un JSON
                # recortado no debe convertir un NOT NULL en None explícito.
                present = [c for c in cols if r[c] is not None]
                conn.execute(
                    f"INSERT INTO {table}(id,project_id,{','.join(present)}) "
                    f"VALUES(?,?,{','.join('?' for _ in present)})",
                    (r["id"], pid, *(r[c] for c in present)),
                )
    # La partida ya trae borradores y memoria: restaurarla debe ser exacto,
    # no sobrescribirla con una regeneración costosa. Si venía vacía, se arma.
    if not data.get("drafts"):
        pipeline.queue_rebuild(pid, "partida restaurada sin borradores")
    return {"ok": True, "id": pid, **_state(pid)}


@app.post("/api/sync")
def sync_ops(body: SyncIn):
    """Replay de operaciones offline con op_id estable e idempotente."""
    results: list[dict] = []
    for op in (body.ops or [])[:100]:
        op_id = str(op.get("op_id") or "")
        path = str(op.get("path") or "")
        try:
            match = re.fullmatch(r"/api/projects/([^/]+)/answer", path)
            if not match:
                raise ValueError("operación no soportada")
            if op_id and not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", op_id):
                raise ValueError("op_id no válido")
            payload = AnswerIn(**(op.get("body") or {}))
            result = _run_answer(match.group(1), payload, op_id)
            results.append({"op_id": op_id, "ok": True, "result": result})
        except Exception as exc:
            results.append({
                "op_id": op_id, "ok": False,
                "error": exc.detail if isinstance(exc, HTTPException) else
                         f"{type(exc).__name__}: {exc}"[:300],
            })
    return {
        "ok": all(r["ok"] for r in results),
        "results": results, "cursor": db.now(), "progress": game.get_progress(),
    }


@app.get("/api/backup")
def backup_encrypted():
    """Copia completa y cifrada de la base (WAL consolidado), sin keys en claro."""
    import sqlite3
    import tempfile
    fd, path = tempfile.mkstemp(prefix="libroia-backup-", suffix=".sqlite3", dir=EXPORT_DIR)
    os.close(fd)
    try:
        src = sqlite3.connect(DB_PATH)
        dst = sqlite3.connect(path)
        try:
            src.backup(dst)  # incluye el WAL: no se pierden respuestas recientes
        finally:
            dst.close(); src.close()
        raw = Path(path).read_bytes()
        blob = vault.encrypt_bytes(raw)
    finally:
        try: Path(path).unlink(missing_ok=True)
        except OSError: pass
    stamp = time.strftime("%Y%m%d-%H%M", time.gmtime())
    return Response(content=blob, media_type="application/octet-stream", headers={
        "Content-Disposition": f'attachment; filename="libroia-{stamp}.sqlite3.enc"',
        "Cache-Control": "no-store",
    })


@app.post("/api/settings/keys/rotate")
def rotate_keys():
    """Rota la clave maestra y vuelve a cifrar todas las keys BYOK."""
    count = vault.rotate()
    return {"ok": True, "rotated": count}


@app.get("/api/settings/glossary")
def glossary_status():
    return {"text": db.get_setting("glossary", "")}


@app.post("/api/settings/glossary")
def glossary_update(body: GlossaryIn):
    text = re.sub(r"[ \t]+", " ", body.text or "")[:6000].strip()
    db.set_setting("glossary", text)
    return {"ok": True, "text": text}


@app.post("/api/projects/{pid}/beta")
def beta_read(pid: str, body: BetaIn | None = None):
    """Lectura beta: señales concretas para revisar, nunca reescribe el libro."""
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404)
    wanted = set(body.chapters or []) if body else set()
    drafts = [d for d in db.many("SELECT * FROM drafts WHERE project_id=? ORDER BY chapter_no", (pid,))
              if not wanted or d["chapter_no"] in wanted]
    if not drafts:
        raise HTTPException(400, "Aún no hay capítulos para revisar")
    sample = "\n\n".join(f"Capítulo {d['chapter_no']} · {d['title']}\n{str(d['content'])[:3500]}" for d in drafts[:6])
    meta = p.get("meta") or {}
    model = "local"
    notes = []
    strengths = "El material conserva la voz del autor y ejemplos concretos."
    data, used = llm_json([
        {"role": "system", "content": "Eres un lector beta editorial en español. Devuelve JSON con "
         "'strengths' (frase), 'issues' (array de hasta 3 objetos con 'chapter' y 'note'). "
         "Sé específico y amable; nunca reescribas el texto; no inventes datos."},
        {"role": "user", "content": json.dumps({
            "titulo": p.get("title"),
            "brief": brief_context(meta.get("brief"), meta.get("memory"))[:1800],
            "capitulos": sample[:16000],
        }, ensure_ascii=False)},
    ], role="synthesis", max_tokens=380, temperature=0.3)
    if isinstance(data, dict):
        strengths = str(data.get("strengths") or strengths)[:400]
        notes = [{"chapter": str(x.get("chapter", "")), "note": str(x.get("note", ""))[:300]}
                 for x in (data.get("issues") or [])[:3] if isinstance(x, dict) and x.get("note")]
        model = used or "llm"
    if not notes:
        # Regla local: capítulos muy cortos o que empiezan igual necesitan revisión.
        openers = [re.sub(r"\W+", " ", str(d["content"])[:80]).strip().lower()[:28] for d in drafts]
        repeated = sorted({o for o in openers if openers.count(o) > 1 and o})
        notes = [{"chapter": str(d["chapter_no"]), "note": "Capítulo breve: conviene añadir un ejemplo concreto."}
                 for d in drafts if len(str(d["content"]).split()) < 160][:3]
        notes += [{"chapter": "varios", "note": "Varios capítulos empiezan de forma parecida; varía el arranque."}
                  for _ in repeated[:1]]
    return {"ok": True, "model": model, "strengths": strengths, "issues": notes,
            "chapters": [d["chapter_no"] for d in drafts]}


@app.get("/api/usage")
def usage_status():
    """Coste y tokens de hoy, sin contenido ni claves. 0 tokens = sin límite."""
    return {
        **db.usage_today(),
        "budget_tokens": int(float(db.get_setting("usage_budget_tokens", "0") or 0)),
        "pending_ops": db.idempotency_pending(),
    }


@app.post("/api/settings/budget")
def budget_update(body: BudgetIn):
    value = max(0, min(50_000_000, int(body.tokens or 0)))
    db.set_setting("usage_budget_tokens", str(value))
    return {"ok": True, "budget_tokens": value, **db.usage_today()}


@app.get("/api/settings/privacy")
def privacy_status():
    return {"enabled": privacy_mode(), "note": "Confidencial usa solo Groq y motores locales; Gemini, Edge TTS, Google Web Speech y Gemini Live quedan fuera."}


@app.post("/api/settings/privacy")
def privacy_update(body: PrivacyIn):
    set_privacy_mode(body.enabled)
    db.set_setting("privacy_mode", "1" if body.enabled else "0")
    badge = None
    if body.enabled:
        # El logro es global: se concede una sola vez aunque se active y desactive.
        badge = game.unlock("privacy")
    return {**privacy_status(), "badge": badge}


# ---------------------------------------------------------------------------
# v1.6 · progreso del autor, voces con personalidad y visuales por capítulo
# ---------------------------------------------------------------------------

@app.get("/api/progress")
def author_progress():
    return game.get_progress()


@app.post("/api/progress/repair")
def repair_progress():
    """Reaviva la racha rota (gasta escudo o chispas)."""
    return game.repair_streak()


@app.post("/api/progress/buy-shield")
def buy_shield_progress():
    """Compra un escudo de racha con chispas."""
    return game.buy_shield()


@app.get("/api/settings/voice")
def voice_setting():
    return {"profile": db.get_setting("voice_profile", "latino"),
            "profiles": VOICE_PROFILES}


@app.post("/api/settings/voice")
def voice_update(body: VoiceIn):
    if body.profile not in VOICE_PROFILES:
        raise HTTPException(400, "Perfil de voz no disponible")
    db.set_setting("voice_profile", body.profile)
    return {"ok": True, "profile": body.profile, "profiles": VOICE_PROFILES}


@app.get("/api/settings/skin")
def skin_setting():
    return {"skin": _current_skin(), "palettes": PALETTES}


@app.post("/api/settings/skin")
def skin_update(body: SkinIn):
    if body.skin not in PALETTES:
        raise HTTPException(400, "Skin no disponible")
    db.set_setting("skin", body.skin)
    return {"ok": True, "skin": body.skin, "palette": PALETTES[body.skin]}


@app.post("/api/projects/{pid}/visual")
def create_visual(pid: str, body: VisualIn):
    """Pide a la IA un visual del último audio y lo deja listo en el capítulo.

    La petición nace de un botón junto a la respuesta grabada: se usa el texto
    de esa respuesta como contexto, no un prompt genérico. Si no hay cupo de
    imagen, se compone una pieza local con los datos reales dichos por el autor.
    """
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404)
    kind = body.kind if body.kind in visuals.KINDS else "image"
    turns = db.get_turns(pid)
    last_user = next((t for t in reversed(turns) if t["role"] == "user"), None)
    context = (last_user or {}).get("text") or ""
    if not context:
        context = (p.get("meta") or {}).get("hint") or p.get("title") or "Ideas del autor"
    chapter = body.chapter_no
    if chapter is None:
        chapter = (db.one("SELECT chapter_no FROM topics WHERE project_id=? AND id=?",
                          (pid, p.get("current_topic_id") or "")) or {}).get("chapter_no") or 1
    chapters = (p.get("meta") or {}).get("plan") or {}
    chapter_title = next(
        (c.get("title", "") for c in chapters.get("chapters", []) if c.get("no") == chapter), "")
    instruction = (body.instruction or "").strip() or visuals.KINDS[kind]
    prompt = visuals.build_prompt(context, instruction, kind,
                                  title=p.get("title", ""), chapter=chapter_title)
    palette = body.palette or p.get("palette") or "editorial"
    seed = f"{pid}|{chapter}|{context}|{instruction}|{kind}"
    res = None
    if not privacy_mode():
        res = generate_image(prompt, aspect="4:3")
    if res:
        path = visuals.save_ai_image(res["image"], kind, seed)
        model, source, license_flag = res.get("provider", "ai"), "ai", "verificar"
        mime = res.get("mime", "image/jpeg")
    else:
        local = visuals.local_visual(context, instruction, kind, palette=palette, title=p.get("title", ""))
        path, model, source, license_flag, mime = local["path"], "local", "local", "comercial-local", local["mime"]
    extract = visuals.extract_data(context)
    caption = instruction[:90]
    if extract:
        caption += " · " + ", ".join(f"{int(d['number'])}{d['suffix']}" for d in extract[:3])
    aid = _pid()
    db.add_chapter_asset({
        "id": aid, "project_id": pid, "chapter_no": chapter, "kind": kind,
        "path": str(path), "caption": caption, "alt": instruction[:160],
        "width_pct": 100, "prompt": prompt, "source": source, "model": model,
        "license_flag": license_flag, "created_at": db.now(),
    })
    badge = game.record_event(pid, "visual")
    asset = db.one("SELECT * FROM chapter_assets WHERE id=?", (aid,))
    asset["url"] = f"/api/files/{path.name}"
    asset["mime"] = mime
    return {"ok": True, "asset": asset, "badge": badge,
            "context": context[:160], "fallback": source == "local",
            "game": game.get_progress(pid)}


@app.get("/api/projects/{pid}/visuals")
def list_visuals(pid: str):
    assets = db.chapter_assets(pid)
    for a in assets:
        a["url"] = f"/api/files/{Path(a['path']).name}"
    return {"ok": True, "assets": assets}


@app.delete("/api/projects/{pid}/visual/{asset_id}")
def remove_visual(pid: str, asset_id: str):
    if not db.delete_chapter_asset(asset_id, pid):
        raise HTTPException(404)
    return {"ok": True}

