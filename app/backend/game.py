"""Progreso del autor: racha, XP, nivel, insignias y desbloqueos de skins.

Toda la escritura va a tablas dedicadas (progress, streak_days, achievements),
nunca a projects.meta_json: ese blob se reescribe desde la API y desde el worker
editorial sin bloqueo transaccional y una insignia perdida sería invisible.
"""
from __future__ import annotations

from datetime import date, timedelta

import db


# code -> definición. `unlock` es una pista para la UI, no una restricción:
# todas las skins se pueden elegir siempre; el logro solo las destaca.
ACHIEVEMENTS: dict[str, dict] = {
    "first_answer": {"name": "Primera palabra", "desc": "Respondiste tu primera pregunta", "icon": "✍️", "xp": 10},
    "first_audio": {"name": "Voz encendida", "desc": "Respondiste hablando", "icon": "🎙️", "xp": 15},
    "words_1k": {"name": "Mil palabras", "desc": "Acumulaste 1.000 palabras", "icon": "📝", "xp": 40},
    "words_10k": {"name": "Diez mil palabras", "desc": "Acumulaste 10.000 palabras", "icon": "📚", "xp": 150, "unlock": "gta"},
    "topics_5": {"name": "Cinco temas", "desc": "Cerraste cinco temas de la entrevista", "icon": "🧭", "xp": 50},
    "chapter_done": {"name": "Capítulo cerrado", "desc": "Terminaste tu primer capítulo", "icon": "📖", "xp": 60, "unlock": "sober"},
    "book_done": {"name": "Libro terminado", "desc": "Llegaste al 100% del manuscrito", "icon": "🏆", "xp": 250, "unlock": "atelier"},
    "streak_3": {"name": "Tres días de fuego", "desc": "Tres días seguidos escribiendo", "icon": "🔥", "xp": 45, "unlock": "duo"},
    "streak_7": {"name": "Semana de autor", "desc": "Siete días seguidos escribiendo", "icon": "🗓️", "xp": 90},
    "streak_30": {"name": "Constancia de leyenda", "desc": "Treinta días seguidos escribiendo", "icon": "💎", "xp": 300, "unlock": "noche"},
    "catchup": {"name": "Sin perder el hilo", "desc": "Pediste un resumen para retomar", "icon": "🧵", "xp": 10},
    "visual": {"name": "Imagen en capítulo", "desc": "Añadiste un visual a tu libro", "icon": "🖼️", "xp": 30},
    "cover": {"name": "Portada lista", "desc": "Generaste la portada", "icon": "🎨", "xp": 40},
    "export": {"name": "Listo para KDP", "desc": "Exportaste PDF y EPUB", "icon": "📦", "xp": 50},
    "privacy": {"name": "Confidencial", "desc": "Activaste el modo confidencial", "icon": "🔒", "xp": 20},
}

LEVELS = [
    (0, "Novato"), (150, "Narrador"), (500, "Escritor"),
    (1200, "Maestro"), (3000, "Leyenda"),
]

# Economía de Fortaleza (protección de racha, estilo Duolingo):
# - Chispas: moneda ganada al escribir (1/respuesta + 1/40 palabras).
# - Escudos: protegen/reparan un día perdido. Máx 3. Se ganan por racha o se compran.
# - Reparar (reactivo) es más barato que comprar escudo (proactivo): premia anticiparse.
REPAIR_COST = 40      # chispas para reavivar una racha rota
SHIELD_COST = 60      # chispas para comprar un escudo nuevo
MAX_SHIELDS = 3       # tope de escudos acumulables
DAILY_BONUS = 5       # chispas por la primera respuesta del día (cofre diario)
MILESTONE_BONUS = {7: 30, 14: 50, 30: 120}  # chispas al cruzar hitos de racha


def level_for(xp: int) -> dict:
    idx = 0
    for i, (threshold, _) in enumerate(LEVELS):
        if xp >= threshold:
            idx = i
    name = LEVELS[idx][1]
    nxt = LEVELS[idx + 1] if idx + 1 < len(LEVELS) else None
    base = LEVELS[idx][0]
    span = (nxt[0] - base) if nxt else 1
    return {
        "level": idx + 1, "name": name, "xp": xp,
        "next": nxt[1] if nxt else None,
        "next_at": nxt[0] if nxt else None,
        "progress": 100 if not nxt else min(100, round((xp - base) / span * 100)),
    }


def _load() -> dict:
    return db.get_progress("author", {
        "xp": 0, "best_streak": 0, "freezes": 0, "chispas": 0,
        "last_day": "", "hour_counts": {}, "total_answers": 0,
        "last_streak": 0, "repaired_days": [],
    })


def _save(data: dict) -> None:
    db.set_progress("author", data)


def _is_active(row: dict | None) -> bool:
    return bool(row and int(row.get("answers", 0) or 0) > 0)


def _last_active_day(today: date, streak_map: dict[str, dict]) -> date | None:
    for i in range(400):
        d = today - timedelta(days=i)
        if _is_active(streak_map.get(d.isoformat())):
            return d
    return None


def _compute_streak(
    today: date, streak_map: dict[str, dict] | None = None,
    repaired_days: list[str] | None = None,
) -> tuple[int, bool, date | None]:
    """Racha consecutiva real. Devuelve (racha, rota, último_día_activo).

    - Hoy sin escribir aún NO rompe (gracia de Duolingo): el ancla es ayer.
    - Un día en blanco (sin respuestas y sin reparar) SÍ rompe la racha.
    - Los días reparados cuentan como activos (rellenan el hueco).
    """
    if streak_map is None:
        streak_map = db.streak_days_between(
            (today - timedelta(days=401)).isoformat(), today.isoformat()
        )
    repaired = set(repaired_days or [])
    last_active = _last_active_day(today, streak_map)
    today_iso = today.isoformat()
    yday_iso = (today - timedelta(days=1)).isoformat()
    if _is_active(streak_map.get(today_iso)):
        anchor = today
    elif _is_active(streak_map.get(yday_iso)) or yday_iso in repaired:
        anchor = today - timedelta(days=1)
    else:
        return 0, True, last_active
    streak = 0
    cursor = anchor
    for _ in range(400):
        iso = cursor.isoformat()
        if _is_active(streak_map.get(iso)) or iso in repaired:
            streak += 1
            cursor -= timedelta(days=1)
        else:
            break
    return streak, False, last_active


def get_progress(project_id: str = "") -> dict:
    data = _load()
    today = date.today()
    streak_map = db.streak_days_between(
        (today - timedelta(days=401)).isoformat(), today.isoformat()
    )
    repaired = data.get("repaired_days") or []
    streak, broken, last_active = _compute_streak(today, streak_map, repaired)
    # Semana real: lunes→domingo (las etiquetas L M X J V S D del front van en ese orden).
    monday = today - timedelta(days=today.weekday())
    week_isos = [(monday + timedelta(days=i)).isoformat() for i in range(7)]
    week_rows = [streak_map.get(iso) for iso in week_isos]
    week_days = [(_is_active(r) or iso in repaired) for iso, r in zip(week_isos, week_rows)]
    weekly_sessions = sum(int((r or {}).get("sessions", 0) or 0) for r in week_rows)
    missed = (today - last_active).days - 1 if (broken and last_active) else 0
    freezes = int(data.get("freezes", 0))
    chispas = int(data.get("chispas", 0))
    repair_cost = REPAIR_COST
    last_streak = int(data.get("last_streak", 0)) or streak
    can_repair = bool(broken and missed == 1 and last_streak > 0
                      and (freezes > 0 or chispas >= repair_cost))
    can_buy_shield = bool(freezes < MAX_SHIELDS and chispas >= SHIELD_COST)
    earned = db.achievements_for(project_id)
    badges = []
    for row in earned:
        info = ACHIEVEMENTS.get(row["code"], {})
        badges.append({
            "code": row["code"], "name": info.get("name", row["code"]),
            "desc": info.get("desc", ""), "icon": info.get("icon", "🏅"),
            "unlock": info.get("unlock"), "scope": row["scope"],
            "unlocked_at": row["unlocked_at"],
        })
    # Desbloqueos acumulados (globales + del proyecto) para marcar skins en la UI.
    unlocked_skins = sorted({b["unlock"] for b in badges if b.get("unlock")})
    return {
        **level_for(int(data.get("xp", 0))),
        "streak": streak, "broken": broken, "missed_days": missed,
        "last_streak": last_streak, "best_streak": max(int(data.get("best_streak", 0)), streak),
        "freezes": freezes, "chispas": chispas,
        "repair_cost": repair_cost, "can_repair": can_repair,
        "shield_cost": SHIELD_COST, "max_shields": MAX_SHIELDS, "can_buy_shield": can_buy_shield,
        "multiplier": 1 + min(2.0, (streak // 7) * 0.5),
        "total_answers": int(data.get("total_answers", 0)),
        "weekly_sessions": weekly_sessions,
        "week_days": week_days, "week_today": today.weekday(),
        "badges": badges,
        "unlocked_skins": unlocked_skins,
        "suggested_hour": _suggested_hour(data.get("hour_counts", {})),
    }


def _suggested_hour(counts: dict) -> int | None:
    if not counts:
        return None
    try:
        return max(counts.items(), key=lambda kv: int(kv[1]))[0]
    except (TypeError, ValueError):
        return None


def unlock(code: str, *, project_id: str = "", meta: dict | None = None) -> dict | None:
    """Devuelve la insignia recién desbloqueada, o None si ya estaba."""
    info = ACHIEVEMENTS.get(code)
    if not info:
        return None
    created = db.unlock_achievement(
        code, scope="project" if project_id else "global",
        project_id=project_id, meta=meta,
    )
    if not created:
        return None
    data = _load()
    data["xp"] = int(data.get("xp", 0)) + int(info.get("xp", 0))
    _save(data)
    return {"code": code, "name": info["name"], "desc": info["desc"],
            "icon": info["icon"], "xp": int(info.get("xp", 0)), "unlock": info.get("unlock")}


def record_answer(project_id: str, *, words: int = 0, via_audio: bool = False,
                  local_day: str = "", stats: dict | None = None) -> dict:
    """Registra una respuesta y devuelve el delta de progreso para el toast."""
    today = date.fromisoformat(local_day[:10]) if local_day else date.today()
    # Cofre diario: la primera respuesta del día da chispas extra (gancho de hábito).
    first_today = not _is_active(db.streak_day(today.isoformat()))
    db.add_streak_day(today.isoformat(), answers=1, words=int(words), sessions=1)
    data = _load()
    data["total_answers"] = int(data.get("total_answers", 0)) + 1
    # Chispas: 1 por respuesta + 1 por cada 40 palabras (+ cofre diario).
    data["chispas"] = int(data.get("chispas", 0)) + 1 + int(words) // 40 + (DAILY_BONUS if first_today else 0)
    hour = str(today.isoformat())
    hours = dict(data.get("hour_counts", {}))
    # La hora real se toma del payload cuando viene; si no, se omite el aprendizaje.
    if local_day and len(local_day) > 10:
        hour = local_day[11:13]
        hours[hour] = int(hours.get(hour, 0)) + 1
        data["hour_counts"] = hours
    data["last_day"] = today.isoformat()

    streak_map = db.streak_days_between(
        (today - timedelta(days=401)).isoformat(), today.isoformat()
    )
    streak, _broken, _la = _compute_streak(today, streak_map, data.get("repaired_days"))
    if streak > int(data.get("last_streak", 0)):
        data["last_streak"] = streak
    if streak > int(data.get("best_streak", 0)):
        data["best_streak"] = streak
    # Un escudo cada 7 días de racha, hasta el tope.
    if streak and streak % 7 == 0 and int(data.get("freezes", 0)) < MAX_SHIELDS:
        data["freezes"] = int(data.get("freezes", 0)) + 1
    # Hitos de racha: chispas extra (alimentan la compra de escudos).
    bonus = MILESTONE_BONUS.get(streak, 0) if streak else 0
    if bonus:
        data["chispas"] = int(data.get("chispas", 0)) + bonus
    _save(data)

    gained = []
    for badge in (unlock("first_answer", project_id=project_id),
                  unlock("first_audio", project_id=project_id) if via_audio else None):
        if badge:
            gained.append(badge)
    if streak >= 3:
        b = unlock("streak_3", project_id=project_id)
        if b: gained.append(b)
    if streak >= 7:
        b = unlock("streak_7", project_id=project_id)
        if b: gained.append(b)
    if streak >= 30:
        b = unlock("streak_30", project_id=project_id)
        if b: gained.append(b)
    gained.extend(sync_stats(project_id, stats))

    xp_delta = 8 + min(12, words // 25) + sum(int(b["xp"]) for b in gained)
    return {"xp_delta": xp_delta, "streak": streak, "chispas": data["chispas"],
            "badges": gained, "level": level_for(int(_load().get("xp", 0)))}


def repair_streak() -> dict:
    """Reaviva la racha rota gastando un escudo o chispas (mecánica adictiva).

    Solo se puede reparar UN día en blanco (el más reciente). Varios días
    seguidos de ausencia obligan a reiniciar la racha.
    """
    data = _load()
    today = date.today()
    streak_map = db.streak_days_between(
        (today - timedelta(days=401)).isoformat(), today.isoformat()
    )
    _streak, broken, last_active = _compute_streak(today, streak_map, data.get("repaired_days"))
    if not broken:
        return {"ok": False, "reason": "sin_racha_rota", "game": get_progress()}
    missed = (today - last_active).days - 1 if last_active else 0
    if missed != 1:
        return {"ok": False, "reason": "varios_dias", "game": get_progress()}
    freezes = int(data.get("freezes", 0))
    chispas = int(data.get("chispas", 0))
    cost = 40
    if freezes > 0:
        data["freezes"] = freezes - 1
        paid = "escudo"
    elif chispas >= cost:
        data["chispas"] = chispas - cost
        paid = "chispas"
    else:
        return {"ok": False, "reason": "sin_recursos", "game": get_progress()}
    repaired = list(data.get("repaired_days") or [])
    repaired.append((today - timedelta(days=1)).isoformat())
    data["repaired_days"] = repaired[-30:]
    _save(data)
    return {"ok": True, "paid": paid, "game": get_progress()}


def buy_shield() -> dict:
    """Compra un escudo con chispas (protección proactiva de la racha).

    Adictivo por anticipación: cuesta más que reparar, pero evita perder la racha.
    Tope MAX_SHIELDS; si no hay chispas suficientes, devuelve el faltante.
    """
    data = _load()
    freezes = int(data.get("freezes", 0))
    chispas = int(data.get("chispas", 0))
    if freezes >= MAX_SHIELDS:
        return {"ok": False, "reason": "tope", "game": get_progress()}
    if chispas < SHIELD_COST:
        return {"ok": False, "reason": "sin_chispas",
                "missing": SHIELD_COST - chispas, "game": get_progress()}
    data["chispas"] = chispas - SHIELD_COST
    data["freezes"] = freezes + 1
    _save(data)
    return {"ok": True, "game": get_progress()}


def sync_stats(project_id: str, stats: dict | None) -> list[dict]:
    """Desbloquea insignias según estadísticas reales de la partida."""
    stats = stats or {}
    gained = []
    total_words = int(stats.get("words", 0) or 0) + int(stats.get("draft_words", 0) or 0)
    for code, ready in (
        ("words_1k", total_words >= 1000),
        ("words_10k", total_words >= 10000),
        ("topics_5", int(stats.get("topics_closed", 0) or 0) >= 5),
        ("chapter_done", int(stats.get("chapters", 0) or 0) >= 1),
    ):
        if ready:
            badge = unlock(code, project_id=project_id)
            if badge:
                gained.append(badge)
    return gained


def record_event(project_id: str, code: str, *, meta: dict | None = None) -> dict | None:
    return unlock(code, project_id=project_id, meta=meta)


def book_completed(project_id: str, percent: float) -> dict | None:
    return unlock("book_done", project_id=project_id, meta={"percent": percent}) if percent >= 100 else None
