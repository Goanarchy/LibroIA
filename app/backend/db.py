"""Persistencia local (SQLite) de proyectos, entrevistas, borradores y auditoría."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any

from config import DB_PATH

# Versión del esquema. Las tablas nuevas se crean con CREATE TABLE IF NOT EXISTS;
# las columnas nuevas se añaden con MIGRATIONS para no perder bases ya existentes.
SCHEMA_VERSION = 3
MIGRATIONS: dict[int, list[tuple[str, str, str]]] = {
    # 1 = esquema base v1.6 (ya presente en las bases existentes).
    2: [
        ("jobs", "attempts", "INTEGER NOT NULL DEFAULT 0"),
        ("jobs", "lease_until", "TEXT NOT NULL DEFAULT ''"),
        ("jobs", "op_id", "TEXT NOT NULL DEFAULT ''"),
        ("turns", "op_id", "TEXT NOT NULL DEFAULT ''"),
    ],
    3: [
        ("projects", "meta_rev", "INTEGER NOT NULL DEFAULT 0"),
    ],
}

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Idempotencia: un reenvío del móvil no puede transcribir/analizar dos veces.
CREATE TABLE IF NOT EXISTS idempotency (
    op_id TEXT PRIMARY KEY,
    request_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running',
    response_json TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

-- Libro mayor de uso de modelos: coste y tokens, nunca contenido.
CREATE TABLE IF NOT EXISTS usage_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    provider TEXT NOT NULL,
    field TEXT NOT NULL DEFAULT '',
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    cost_est REAL NOT NULL DEFAULT 0,
    project_id TEXT NOT NULL DEFAULT '',
    ok INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_usage_day ON usage_ledger(ts, provider);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL DEFAULT 'book',
    title TEXT NOT NULL DEFAULT 'Sin título',
    subtitle TEXT NOT NULL DEFAULT '',
    author TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'borrador',
    palette TEXT NOT NULL DEFAULT 'cool',
    persona TEXT NOT NULL DEFAULT 'clara',
    question_mode TEXT NOT NULL DEFAULT 'audio',
    answer_mode TEXT NOT NULL DEFAULT 'audio',
    stage TEXT NOT NULL DEFAULT 'autor',
    current_topic_id TEXT,
    target_words INTEGER NOT NULL DEFAULT 40000,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS topics (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    stage TEXT NOT NULL,
    chapter_no INTEGER NOT NULL DEFAULT 0,
    title TEXT NOT NULL,
    question TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pendiente',
    score REAL NOT NULL DEFAULT 0,
    order_idx INTEGER NOT NULL DEFAULT 0,
    asked INTEGER NOT NULL DEFAULT 0,
    meta_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(project_id, id)
);

CREATE TABLE IF NOT EXISTS turns (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    topic_id TEXT,
    role TEXT NOT NULL,
    text TEXT NOT NULL,
    audio_path TEXT,
    confidence REAL,
    created_at TEXT NOT NULL,
    meta_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS drafts (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    chapter_no INTEGER NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    UNIQUE(project_id, chapter_no)
);

CREATE TABLE IF NOT EXISTS assets (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    path TEXT NOT NULL,
    prompt TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT 'local',
    license_flag TEXT NOT NULL DEFAULT 'verificar',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decision_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    project_id TEXT,
    stage TEXT,
    agent TEXT,
    model TEXT,
    decision TEXT NOT NULL,
    judge_score REAL
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    payload_json TEXT NOT NULL DEFAULT '{}',
    result_json TEXT NOT NULL DEFAULT '{}',
    error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Progreso del autor: tablas dedicadas para no competir con meta_json, que se
-- reescribe desde el worker editorial y desde la API sin bloqueo transaccional.
CREATE TABLE IF NOT EXISTS progress (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS streak_days (
    day TEXT PRIMARY KEY,
    answers INTEGER NOT NULL DEFAULT 0,
    words INTEGER NOT NULL DEFAULT 0,
    sessions INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS achievements (
    code TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT 'global',
    project_id TEXT NOT NULL DEFAULT '',
    unlocked_at TEXT NOT NULL,
    meta_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY(code, scope, project_id)
);

CREATE TABLE IF NOT EXISTS chapter_assets (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    chapter_no INTEGER NOT NULL DEFAULT 0,
    kind TEXT NOT NULL DEFAULT 'image',
    path TEXT NOT NULL,
    caption TEXT NOT NULL DEFAULT '',
    alt TEXT NOT NULL DEFAULT '',
    width_pct INTEGER NOT NULL DEFAULT 100,
    prompt TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT 'local',
    license_flag TEXT NOT NULL DEFAULT 'verificar',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_queue ON jobs(status, created_at);
CREATE INDEX IF NOT EXISTS idx_jobs_project ON jobs(project_id, created_at);
CREATE INDEX IF NOT EXISTS idx_chapter_assets ON chapter_assets(project_id, chapter_no);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ClosingConnection(sqlite3.Connection):
    """`with connect()` también cierra la conexión, no solo hace commit.

    Antes cada petición dejaba la conexión abierta hasta que el GC la recogía;
    con Downloads/ polls frecuentes eso agotaba descriptores en el móvil.
    """

    def __exit__(self, exc_type, exc, tb):
        try:
            return super().__exit__(exc_type, exc, tb)
        finally:
            self.close()


def _migrate(conn: sqlite3.Connection) -> None:
    row = conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()
    current = int(row["value"]) if row else 1
    for version, steps in sorted(MIGRATIONS.items()):
        if version <= current:
            continue
        for table, column, definition in steps:
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            if column not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        conn.execute(
            "INSERT INTO schema_meta(key,value) VALUES('schema_version',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (str(version),),
        )
    if current < max(MIGRATIONS, default=1):
        conn.execute(
            "INSERT INTO schema_meta(key,value) VALUES('schema_version',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (str(max(MIGRATIONS, default=1)),),
        )


_SCHEMA_LOCK = threading.Lock()
_SCHEMA_READY = False


def _ensure_schema() -> None:
    """DDL y migraciones una sola vez por proceso.

    Antes cada una de las ~60-100 conexiones de una respuesta ejecutaba todo el
    SCHEMA; en móvil eso era el coste invisible de cada turno.
    """
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    with _SCHEMA_LOCK:
        if _SCHEMA_READY:
            return
        conn = sqlite3.connect(DB_PATH, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            conn.executescript(SCHEMA)
            _migrate(conn)
            conn.commit()
        finally:
            conn.close()
        _SCHEMA_READY = True


def connect() -> sqlite3.Connection:
    _ensure_schema()
    conn = sqlite3.connect(
        DB_PATH, timeout=30, check_same_thread=False, factory=ClosingConnection
    )
    conn.row_factory = sqlite3.Row
    # Estos PRAGMA son por conexión; journal_mode=WAL ya quedó fijado arriba.
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


class transaction:
    """Transacción real: todo o nada (usada por importaciones y operaciones críticas)."""

    def __init__(self):
        self.conn = None

    def __enter__(self):
        self.conn = connect()
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type:
                self.conn.rollback()
            else:
                self.conn.commit()
        finally:
            self.conn.close()


def rows_to_dicts(rows) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        d = dict(r)
        for k in ("meta_json",):
            if k in d and isinstance(d[k], str):
                try:
                    d[k] = json.loads(d[k])
                except json.JSONDecodeError:
                    d[k] = {}
        out.append(d)
    return out


def one(sql: str, params: tuple = ()) -> dict | None:
    with connect() as conn:
        r = conn.execute(sql, params).fetchone()
        return dict(r) if r else None


def many(sql: str, params: tuple = ()) -> list[dict]:
    with connect() as conn:
        return rows_to_dicts(conn.execute(sql, params).fetchall())


def execute(sql: str, params: tuple = ()) -> None:
    with connect() as conn:
        conn.execute(sql, params)


def _parse_project(p: dict) -> dict:
    raw = p.pop("meta_json", "{}")
    try:
        p["meta"] = json.loads(raw) if isinstance(raw, str) else (raw or {})
    except json.JSONDecodeError:
        p["meta"] = {}
    return p


def get_project(project_id: str) -> dict | None:
    p = one("SELECT * FROM projects WHERE id=?", (project_id,))
    return _parse_project(p) if p else None


def list_projects() -> list[dict]:
    return [_parse_project(p) for p in many("SELECT * FROM projects ORDER BY updated_at DESC")]


def get_topics(project_id: str, stage: str | None = None) -> list[dict]:
    if stage:
        return many("SELECT * FROM topics WHERE project_id=? AND stage=? ORDER BY order_idx", (project_id, stage))
    return many("SELECT * FROM topics WHERE project_id=? ORDER BY order_idx", (project_id,))


def get_turns(project_id: str, limit: int | None = 200) -> list[dict]:
    """Devuelve los turnos. `limit=None` = partida completa (exportar/sync)."""
    if limit is None:
        return many(
            "SELECT *, rowid AS rid FROM turns WHERE project_id=? ORDER BY created_at, rowid",
            (project_id,),
        )
    return many(
        "SELECT * FROM (SELECT *, rowid AS rid FROM turns WHERE project_id=? ORDER BY created_at DESC, rowid DESC LIMIT ?) ORDER BY created_at, rid",
        (project_id, limit),
    )


def log_decision(project_id, stage, agent, model, decision: dict, judge_score=None) -> None:
    execute(
        "INSERT INTO decision_log(ts,project_id,stage,agent,model,decision,judge_score) VALUES(?,?,?,?,?,?,?)",
        (now(), project_id, stage, agent, model, json.dumps(decision, ensure_ascii=False), judge_score),
    )


def get_setting(key: str, default: str = "") -> str:
    r = one("SELECT value FROM settings WHERE key=?", (key,))
    return r["value"] if r else default


def set_setting(key: str, value: str) -> None:
    execute(
        "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


# ---------------------------------------------------------------------------
# Cola de trabajo en background (análisis editorial y construcción del libro)
# ---------------------------------------------------------------------------

def enqueue_job(project_id: str, kind: str, payload: dict | None = None) -> str:
    """Encola un trabajo y devuelve su id. El worker lo recoge en cuanto puede."""
    import uuid

    jid = uuid.uuid4().hex[:12]
    ts = now()
    execute(
        "INSERT INTO jobs(id,project_id,kind,status,payload_json,result_json,error,created_at,updated_at) "
        "VALUES(?,?,?,'queued',?,'{}','',?,?)",
        (jid, project_id, kind, json.dumps(payload or {}, ensure_ascii=False), ts, ts),
    )
    return jid


def next_job() -> dict | None:
    """Reserva atómicamente el trabajo más antiguo; evita duplicados entre workers."""
    import uuid

    conn = connect()
    try:
        with conn:
            row = conn.execute(
                "SELECT id FROM jobs WHERE status='queued' ORDER BY created_at, rowid LIMIT 1"
            ).fetchone()
            if not row:
                return None
            worker = uuid.uuid4().hex[:8]
            cur = conn.execute(
                "UPDATE jobs SET status='running', result_json=?, updated_at=? WHERE id=? AND status='queued'",
                (json.dumps({"worker": worker}), now(), row["id"]),
            )
            if cur.rowcount == 0:
                return None
            return dict(conn.execute("SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone())
    finally:
        conn.close()


def queued_job(project_id: str, kind: str) -> dict | None:
    """Coalesce: si ya hay un digest esperando, no encolar otro."""
    return one(
        "SELECT id FROM jobs WHERE project_id=? AND kind=? AND status='queued' "
        "ORDER BY created_at, rowid LIMIT 1", (project_id, kind),
    )


def append_job_turn(job_id: str, turn_id: str) -> None:
    """Añade una respuesta al digest ya en cola; ninguna se queda sin analizar."""
    if not turn_id:
        return
    row = one("SELECT payload_json FROM jobs WHERE id=?", (job_id,))
    if not row:
        return
    try:
        payload = json.loads(row["payload_json"] or "{}")
    except json.JSONDecodeError:
        payload = {}
    ids = list(payload.get("turn_ids") or [])
    if payload.get("turn_id") and payload["turn_id"] not in ids:
        ids.append(payload["turn_id"])
    if turn_id not in ids:
        ids.append(turn_id)
    payload["turn_ids"] = ids
    execute(
        "UPDATE jobs SET payload_json=?, updated_at=? WHERE id=?",
        (json.dumps(payload, ensure_ascii=False), now(), job_id),
    )


def finish_job(job_id: str, *, status: str, result: dict | None = None, error: str = "") -> None:
    execute(
        "UPDATE jobs SET status=?, result_json=?, error=?, updated_at=? WHERE id=?",
        (status, json.dumps(result or {}, ensure_ascii=False), str(error)[:500], now(), job_id),
    )


def jobs_for(project_id: str, limit: int = 20) -> list[dict]:
    return many(
        "SELECT * FROM (SELECT *, rowid AS rid FROM jobs WHERE project_id=? "
        "ORDER BY created_at DESC, rowid DESC LIMIT ?) ORDER BY created_at, rid",
        (project_id, limit),
    )


# ---------------------------------------------------------------------------
# Progreso, logros y recursos visuales por capítulo
# ---------------------------------------------------------------------------

def get_progress(key: str, default: dict | None = None) -> dict:
    r = one("SELECT value FROM progress WHERE key=?", (key,))
    if not r:
        return dict(default or {})
    try:
        value = json.loads(r["value"])
        return value if isinstance(value, dict) else dict(default or {})
    except json.JSONDecodeError:
        return dict(default or {})


def set_progress(key: str, value: dict) -> None:
    execute(
        "INSERT INTO progress(key,value) VALUES(?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, json.dumps(value, ensure_ascii=False)),
    )


def add_streak_day(day: str, *, answers: int = 0, words: int = 0, sessions: int = 0) -> None:
    execute(
        "INSERT INTO streak_days(day,answers,words,sessions) VALUES(?,?,?,?) "
        "ON CONFLICT(day) DO UPDATE SET answers=answers+excluded.answers, "
        "words=words+excluded.words, sessions=sessions+excluded.sessions",
        (day, answers, words, sessions),
    )


def streak_day(day: str) -> dict | None:
    return one("SELECT * FROM streak_days WHERE day=?", (day,))


def streak_days_between(start: str, end: str) -> dict[str, dict]:
    """Un solo viaje a SQLite para la racha y la semana (antes ~400 consultas)."""
    return {
        r["day"]: r for r in many(
            "SELECT day,answers,words,sessions FROM streak_days "
            "WHERE day BETWEEN ? AND ? ORDER BY day DESC", (start, end),
        )
    }


def unlock_achievement(code: str, *, scope: str = "global", project_id: str = "",
                       meta: dict | None = None) -> bool:
    """Devuelve True solo la primera vez que se desbloquea."""
    conn = connect()
    try:
        with conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO achievements(code,scope,project_id,unlocked_at,meta_json) "
                "VALUES(?,?,?,?,?)",
                (code, scope, project_id, now(), json.dumps(meta or {}, ensure_ascii=False)),
            )
            return cur.rowcount > 0
    finally:
        conn.close()


def achievements_for(project_id: str = "") -> list[dict]:
    rows = many(
        "SELECT * FROM achievements WHERE scope='global' OR project_id=? ORDER BY unlocked_at",
        (project_id,),
    )
    for r in rows:
        raw = r.get("meta_json")
        if isinstance(raw, str):
            try:
                r["meta_json"] = json.loads(raw)
            except json.JSONDecodeError:
                r["meta_json"] = {}
    return rows


def add_chapter_asset(asset: dict) -> None:
    execute(
        "INSERT INTO chapter_assets(id,project_id,chapter_no,kind,path,caption,alt,width_pct,"
        "prompt,source,model,license_flag,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            asset["id"], asset["project_id"], asset.get("chapter_no", 0),
            asset.get("kind", "image"), asset["path"], asset.get("caption", ""),
            asset.get("alt", ""), int(asset.get("width_pct", 100)), asset.get("prompt", ""),
            asset.get("source", ""), asset.get("model", "local"),
            asset.get("license_flag", "verificar"), asset.get("created_at") or now(),
        ),
    )


def chapter_assets(project_id: str, chapter_no: int | None = None) -> list[dict]:
    if chapter_no is None:
        return many(
            "SELECT * FROM chapter_assets WHERE project_id=? ORDER BY chapter_no, created_at, rowid",
            (project_id,),
        )
    return many(
        "SELECT * FROM chapter_assets WHERE project_id=? AND chapter_no=? ORDER BY created_at, rowid",
        (project_id, chapter_no),
    )


def delete_chapter_asset(asset_id: str, project_id: str) -> bool:
    conn = connect()
    try:
        with conn:
            cur = conn.execute(
                "DELETE FROM chapter_assets WHERE id=? AND project_id=?", (asset_id, project_id)
            )
            return cur.rowcount > 0
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Idempotencia, coste y recuperación de la cola
# ---------------------------------------------------------------------------

def patch_meta(project_id: str, patch: dict) -> bool:
    """Actualiza solo las claves indicadas con control de revisión.

    API y worker escriben el mismo blob; sin esta comparación el último en
    llegar se llevaba por delante ideas, checkpoints o_build del otro.
    """
    conn = connect()
    try:
        with conn:
            for _ in range(8):
                row = conn.execute(
                    "SELECT meta_json, meta_rev FROM projects WHERE id=?", (project_id,)
                ).fetchone()
                if not row:
                    return False
                try:
                    meta = json.loads(row["meta_json"] or "{}")
                except json.JSONDecodeError:
                    meta = {}
                if not isinstance(meta, dict):
                    meta = {}
                meta.update(patch)
                cur = conn.execute(
                    "UPDATE projects SET meta_json=?, meta_rev=meta_rev+1, updated_at=? "
                    "WHERE id=? AND meta_rev=?",
                    (json.dumps(meta, ensure_ascii=False), now(), project_id, row["meta_rev"]),
                )
                if cur.rowcount:
                    return True
            return False
    finally:
        conn.close()


def idempotency_begin(op_id: str, request_hash: str) -> str:
    """Devuelve 'new' para procesar, 'done' con respuesta previa o 'running'."""
    conn = connect()
    try:
        with conn:
            row = conn.execute("SELECT * FROM idempotency WHERE op_id=?", (op_id,)).fetchone()
            if not row:
                conn.execute(
                    "INSERT INTO idempotency(op_id,request_hash,status,response_json,created_at) "
                    "VALUES(?,?,'running','',?)", (op_id, request_hash, now()),
                )
                return "new"
            if row["status"] == "done":
                if row["request_hash"] != request_hash:
                    raise ValueError("El mismo op_id ya se usó con otra respuesta")
                return "done"
            return "running"
    finally:
        conn.close()


def idempotency_response(op_id: str) -> dict | None:
    row = one("SELECT response_json FROM idempotency WHERE op_id=? AND status='done'", (op_id,))
    if not row or not row["response_json"]:
        return None
    try:
        return json.loads(row["response_json"])
    except json.JSONDecodeError:
        return None


def idempotency_finish(op_id: str, response: dict) -> None:
    execute(
        "UPDATE idempotency SET status='done', response_json=? WHERE op_id=?",
        (json.dumps(response, ensure_ascii=False, default=str), op_id),
    )


def idempotency_discard(op_id: str) -> None:
    execute("DELETE FROM idempotency WHERE op_id=?", (op_id,))


def idempotency_pending() -> int:
    r = one("SELECT COUNT(*) AS n FROM idempotency WHERE status='running'")
    return int((r or {}).get("n", 0))


def record_usage(provider: str, field: str, *, tokens_in: int = 0, tokens_out: int = 0,
                 cost_est: float = 0.0, project_id: str = "", ok: bool = True) -> None:
    execute(
        "INSERT INTO usage_ledger(ts,provider,field,tokens_in,tokens_out,cost_est,project_id,ok) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (now(), provider, field, int(tokens_in), int(tokens_out), float(cost_est),
         project_id, 1 if ok else 0),
    )


def usage_today() -> dict:
    day = now()[:10]
    rows = many(
        "SELECT provider, field, SUM(tokens_in) AS tin, SUM(tokens_out) AS tout, "
        "SUM(cost_est) AS cost, COUNT(*) AS calls FROM usage_ledger WHERE ts>=? GROUP BY provider, field",
        (day,),
    )
    return {
        "day": day,
        "total_calls": sum(int(r["calls"]) for r in rows),
        "tokens_in": sum(int(r["tin"]) for r in rows),
        "tokens_out": sum(int(r["tout"]) for r in rows),
        "cost_est": round(sum(float(r["cost"]) for r in rows), 4),
        "by_provider": {r["provider"]: int(r["calls"]) for r in rows},
    }


def reclaim_jobs(timeout_minutes: int = 10, max_attempts: int = 3) -> int:
    """Reclama jobs 'running' de un worker que murió; marca los agotados como error."""
    from datetime import datetime, timedelta, timezone
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=timeout_minutes)).isoformat(timespec="seconds")
    conn = connect()
    recovered = 0
    try:
        with conn:
            conn.execute(
                "UPDATE jobs SET status='error', error='reintentos agotados', updated_at=? "
                "WHERE status='running' AND attempts>=? AND updated_at<?",
                (now(), max_attempts, cutoff),
            )
            cur = conn.execute(
                "UPDATE jobs SET status='queued', attempts=attempts+1, lease_until='', updated_at=? "
                "WHERE status='running' AND attempts<? AND updated_at<?",
                (now(), max_attempts, cutoff),
            )
            recovered = cur.rowcount
            # Operaciones pendientes de idempotencia que nunca terminaron.
            conn.execute(
                "DELETE FROM idempotency WHERE status='running' "
                "AND created_at < ?", (cutoff,),
            )
        return recovered
    finally:
        conn.close()
