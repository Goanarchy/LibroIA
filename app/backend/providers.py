"""Proveedores de IA con cadena de fallback: LLM, STT, TTS e imagen.

Principio del producto: usar el mejor disponible para cada tarea; si falla o se
agota el cupo, bajar al siguiente de la cadena sin romper la experiencia.
"""
from __future__ import annotations

import base64
import contextvars
import hashlib
import json
import math
import mimetypes
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
from cryptography.fernet import Fernet

from config import (
    EDGE_ES_VOICES, IMAGE_MODEL, LLM_CHAIN, SECRET_PATH, STT_CHAIN, TTS_CHAIN,
    VOICE_PROFILES,
)

# Modo confidencial: la entrevista solo sale hacia proveedores que no usan el
# contenido para entrenar (Groq y motores locales). Lo activa el usuario en
# Ajustes; nunca silencia la app, solo cambia la cadena de respaldo.
PRIVACY_MODE = False

# Plazos por tipo de llamada. Evitan que un proveedor caído retenga el hilo.
TIMEOUTS = {
    "llm": float(os.environ.get("LIBROIA_LLM_TIMEOUT", "20")),
    "stt": float(os.environ.get("LIBROIA_STT_TIMEOUT", "25")),
    "image": float(os.environ.get("LIBROIA_IMAGE_TIMEOUT", "45")),
    "tts": float(os.environ.get("LIBROIA_TTS_TIMEOUT", "30")),
}
# TTS en memoria: «Escuchar otra vez» y las repeticiones de la entrevista no
# vuelven a pagar ni a esperar al proveedor. Nunca se escribe en disco.
_TTS_CACHE: dict[str, dict] = {}
_TTS_CACHE_LOCK = threading.Lock()
#varias peticiones y el worker escriben contadores a la vez; RLock permite
#anidar el bloqueo de caché con el de métricas sin interbloqueos.
_TELEMETRY_LOCK = threading.RLock()
_CURRENT_PROJECT: contextvars.ContextVar[str] = contextvars.ContextVar(
    "libroia_project", default=""
)


def set_current_project(pid: str) -> None:
    """El ledger de coste sabe a qué libro imputar cada llamada del worker."""
    _CURRENT_PROJECT.set(pid or "")


def set_privacy_mode(enabled: bool) -> None:
    global PRIVACY_MODE
    PRIVACY_MODE = bool(enabled)


def privacy_mode() -> bool:
    return PRIVACY_MODE


def _allow(provider: str) -> bool:
    return not PRIVACY_MODE or provider == "groq"


# Telemetría ligera en memoria: latencias, Proveedores usados y aciertos de caché.
# No guarda contenido de entrevistas, solo contadores para el panel de diagnóstico.
TELEMETRY: dict[str, Any] = {
    "calls": {}, "cached_tokens": 0, "tts_cache_hits": 0, "decisions": 0,
    "embeddings": 0, "live_turns": 0, "errors": {}, "last_ms": {},
}


def _metric(name: str, provider: str, ms: float) -> None:
    with _TELEMETRY_LOCK:
        calls = TELEMETRY["calls"].setdefault(name, {})
        calls[provider] = calls.get(provider, 0) + 1
        TELEMETRY["last_ms"][name] = round(ms, 1)


def metrics_snapshot() -> dict:
    with _TELEMETRY_LOCK:
        return {
            "calls": {k: dict(v) for k, v in TELEMETRY["calls"].items()},
            "cached_tokens": TELEMETRY["cached_tokens"],
            "tts_cache_hits": TELEMETRY["tts_cache_hits"],
            "decisions": TELEMETRY["decisions"],
            "embeddings": TELEMETRY["embeddings"],
            "live_turns": TELEMETRY["live_turns"],
            "errors": {k: dict(v) for k, v in TELEMETRY["errors"].items()},
            "last_ms": dict(TELEMETRY["last_ms"]),
            "privacy_mode": PRIVACY_MODE,
        }


def _track(name: str, provider: str, started: float) -> None:
    """Registra latencia y uso; nunca guarda contenido de la entrevista."""
    _metric(name, provider, (time.perf_counter() - started) * 1000)


def _note_error(name: str, exc: Exception) -> None:
    with _TELEMETRY_LOCK:
        errs = TELEMETRY["errors"].setdefault(name, {})
        key = type(exc).__name__
        errs[key] = errs.get(key, 0) + 1


def _note_cache(usage: Any) -> None:
    """Caché implícita de Gemini: token reutilizados en la respuesta."""
    if not isinstance(usage, dict):
        return
    n = (usage.get("cached_tokens") or usage.get("total_cached_tokens")
         or usage.get("cachedContentTokenCount") or usage.get("cached_content_token_count") or 0)
    try:
        n = int(n)
    except (TypeError, ValueError):
        return
    if n > 0:
        with _TELEMETRY_LOCK:
            TELEMETRY["cached_tokens"] += n


def _usage_tokens(payload: dict, provider: str) -> tuple[int, int]:
    """Extrae tokens de entrada/salida según el formato de cada proveedor."""
    u = payload.get("usage") or payload.get("usageMetadata") or {}
    if not isinstance(u, dict):
        return 0, 0
    if provider == "gemini":
        return int(u.get("promptTokenCount") or 0), int(u.get("candidatesTokenCount") or 0)
    return int(u.get("prompt_tokens") or u.get("input_tokens") or 0), int(
        u.get("completion_tokens") or u.get("output_tokens") or 0
    )


# Precios orientativos USD por 1K tokens (entrada, salida). Solo para detectar
# subidas anómalas; el coste real lo factura cada proveedor según su tarifa.
_PRICE_PER_1K = {
    "groq": (0.0001, 0.0003), "gemini": (0.0002, 0.0008),
    "openrouter": (0.0003, 0.0009), "nvidia": (0.0002, 0.0006),
}


def _record_call(provider: str, field: str, payload: dict, started: float,
                 label: str | None = None) -> None:
    """Libro mayor de coste + latencia. Nunca guarda prompts ni respuestas."""
    tin, tout = _usage_tokens(payload, provider)
    pin, pout = _PRICE_PER_1K.get(provider, (0.0, 0.0))
    cost = (tin / 1000) * pin + (tout / 1000) * pout
    _track(field, label or provider, started)
    try:
        from db import record_usage
        record_usage(provider, field, tokens_in=tin, tokens_out=tout, cost_est=cost,
                     project_id=_CURRENT_PROJECT.get())
    except Exception:
        pass  # la telemetría nunca puede romper la entrevista


class Vault:
    """Guarda las API keys del usuario cifradas en local (BYOK)."""

    def __init__(self, path: Path = SECRET_PATH):
        self.path = Path(path)
        if not self.path.exists():
            # O_EXCL + 0600: la clave nace con permisos restrictivos aunque el
            # directorio tenga umask permisivo. En Windows os.chmod es best-effort.
            try:
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as fh:
                    fh.write(Fernet.generate_key())
            except FileExistsError:
                pass
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        try:
            self.fernet = Fernet(self.path.read_bytes().strip())
        except Exception as exc:
            raise RuntimeError(
                f"Clave de cifrado inválida en {self.path}. "
                "No la borres: las API keys quedarían ilegibles. Restaura una copia "
                "o genera una nueva y vuelve a introducir las keys en Ajustes."
            ) from exc
        self._cache: dict[str, str] = {}
        self._lock = threading.Lock()

    def set(self, provider: str, key: str) -> None:
        from db import set_setting
        encrypted = self.fernet.encrypt(key.strip().encode()).decode()
        set_setting(f"key:{provider}", encrypted)
        with self._lock:
            self._cache[provider] = key.strip()

    def get(self, provider: str) -> str:
        with self._lock:
            if provider in self._cache:
                return self._cache[provider]
        from db import get_setting
        raw = get_setting(f"key:{provider}")
        if not raw:
            return ""
        try:
            value = self.fernet.decrypt(raw.encode()).decode()
        except Exception:
            return ""
        with self._lock:
            self._cache[provider] = value
        return value

    def encrypt_bytes(self, data: bytes) -> bytes:
        """Cifra una copia completa de la base con la misma clave maestra."""
        return self.fernet.encrypt(bytes(data))

    def decrypt_bytes(self, data: bytes) -> bytes:
        return self.fernet.decrypt(bytes(data))

    def rotate(self) -> int:
        """Cambia la clave maestra re-cifrando todas las keys. Devuelve cuántas."""
        from db import many, set_setting
        rows = many("SELECT key,value FROM settings WHERE key LIKE 'key:%'")
        plaintext = {}
        for row in rows:
            try:
                plaintext[row["key"][4:]] = self.fernet.decrypt(row["value"].encode()).decode()
            except Exception:
                continue
        new_key = Fernet.generate_key()
        self.fernet = Fernet(new_key)
        for provider, key in plaintext.items():
            set_setting(f"key:{provider}", self.fernet.encrypt(key.encode()).decode())
        with self._lock:
            self._cache = dict(plaintext)
        with open(self.path, "wb") as fh:
            fh.write(new_key)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        return len(plaintext)

    def masked(self, provider: str) -> str:
        k = self.get(provider)
        return f"••••{k[-4:]}" if k else ""

    def status(self) -> dict[str, bool]:
        return {
            p: bool(self.get(p))
            for p in ("groq", "gemini", "openrouter", "google", "nvidia", "roboflow", "moondream")
        }


vault = Vault()


def _extract_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```", 2)[1]
        if text.lstrip().startswith("json"):
            text = text.lstrip()[4:]
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        text = text[start:end + 1]
    return json.loads(text)


def _parse_json_fields(message: dict) -> dict | None:
    """Los modelos reasoning reparten el JSON entre content y reasoning."""
    for key in ("content", "reasoning", "reasoning_content"):
        value = message.get(key)
        if not isinstance(value, str) or not value.strip():
            continue
        try:
            data = _extract_json(value)
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return None


# Los proveedores que devuelven 429/402 o timeouts se dejan enfriar unos
# segundos: repetirlos en cada llamada era la principal causa de latencia.
_COOLDOWN: dict[str, float] = {}


def _cooling(label: str) -> bool:
    return bool(_COOLDOWN.get(label, 0) > time.monotonic())


def _penalize(label: str, exc: Exception) -> None:
    delay = 0.0
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        # 404 de modelo inexistente también se enfría: antes se reintentaba en cada respuesta.
        delay = 60.0 if code in (402, 429) else (20.0 if code >= 500 or code == 404 else 0.0)
    elif isinstance(exc, (httpx.ReadTimeout, httpx.ConnectTimeout)):
        delay = 20.0
    elif isinstance(exc, ValueError):
        delay = 15.0
    if delay:
        _COOLDOWN[label] = time.monotonic() + delay


def llm_json(
    messages: list[dict],
    *,
    role: str = "dialogue",
    max_tokens: int = 700,
    temperature: float = 0.4,
    schema: dict | None = None,
) -> tuple[dict | None, str]:
    """Devuelve (JSON, proveedor_usado). Sin keys devuelve (None, 'demo').

    `schema` activa structured outputs: los proveedores que lo aceptan devuelven
    un objeto validado contra ese JSON Schema; el resto cae a json_object.
    """
    # Presupuesto diario opcional del autor: 0 = sin límite. Se mide en tokens,
    # que es lo que realmente facturan los proveedores, no en llamadas.
    try:
        from db import get_setting, usage_today
        limit = int(float(get_setting("usage_budget_tokens", "0") or 0))
        if limit > 0:
            used = usage_today()
            if used["tokens_in"] + used["tokens_out"] >= limit:
                return None, "budget"
    except Exception:
        pass
    chain = [c for c in LLM_CHAIN if c["role"] == role] + [c for c in LLM_CHAIN if c["role"] != role]
    chain = [c for c in chain if _allow(c["provider"])]
    groq = vault.get("groq")
    gemini = vault.get("gemini") if _allow("gemini") else None
    openrouter = vault.get("openrouter") if _allow("openrouter") else None
    nvidia = vault.get("nvidia") if _allow("nvidia") else None
    # OpenAI-compatible proveedores usan json_object (soportado por toda la
    # cadena); Gemini aplica `responseSchema` porque es el que lo garantiza.
    # Así la estructura es estricta donde está disponible sin romper fallbacks.
    oai_format = {"type": "json_object"}

    for entry in chain:
        provider, model = entry["provider"], entry["model"]
        label = f"{provider}:{model}"
        if _cooling(label):
            continue
        started = time.perf_counter()
        try:
            if provider == "groq" and groq:
                r = httpx.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {groq}"},
                    json={
                        "model": model, "messages": messages, "temperature": temperature,
                        "max_tokens": max_tokens, "response_format": oai_format,
                    },
                    timeout=TIMEOUTS["llm"],
                )
                r.raise_for_status()
                payload = r.json()
                msg = payload["choices"][0]["message"]
                _note_cache(payload.get("usage"))
                out = _parse_json_fields(msg)
                if out is None:
                    raise ValueError("respuesta sin JSON válido")
                _COOLDOWN.pop(label, None)
                _record_call(provider, "llm", payload, started, label)
                return out, label

            if provider == "nvidia" and nvidia:
                r = httpx.post(
                    "https://integrate.api.nvidia.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {nvidia}"},
                    json={
                        "model": model, "messages": messages, "temperature": temperature,
                        "max_tokens": max_tokens, "response_format": oai_format,
                    },
                    timeout=TIMEOUTS["llm"],
                )
                r.raise_for_status()
                payload = r.json()
                msg = payload["choices"][0]["message"]
                _note_cache(payload.get("usage"))
                out = _parse_json_fields(msg)
                if out is None:
                    raise ValueError("respuesta sin JSON válido")
                _COOLDOWN.pop(label, None)
                _record_call(provider, "llm", payload, started, label)
                return out, label

            if provider == "gemini" and gemini:
                prompt = "\n\n".join(
                    f"{m['role'].upper()}: {m['content']}" for m in messages
                )
                gen = {
                    "responseMimeType": "application/json",
                    "temperature": temperature,
                    "maxOutputTokens": max_tokens,
                }
                if schema:
                    gen["responseSchema"] = schema
                r = httpx.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini}",
                    json={
                        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                        "generationConfig": gen,
                    },
                    timeout=TIMEOUTS["llm"],
                )
                r.raise_for_status()
                payload = r.json()
                _note_cache(payload.get("usageMetadata"))
                txt = payload["candidates"][0]["content"]["parts"][0]["text"]
                out = _extract_json(txt)
                if not isinstance(out, dict):
                    raise ValueError("respuesta sin JSON válido")
                _COOLDOWN.pop(label, None)
                _record_call(provider, "llm", payload, started, label)
                return out, label

            if provider == "openrouter" and openrouter:
                r = httpx.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={"Authorization": f"Bearer {openrouter}"},
                    json={
                        "model": model, "messages": messages, "temperature": temperature,
                        "max_tokens": max_tokens, "response_format": oai_format,
                    },
                    timeout=TIMEOUTS["llm"],
                )
                r.raise_for_status()
                payload = r.json()
                msg = payload["choices"][0]["message"]
                _note_cache(payload.get("usage"))
                # Algunos modelos "reasoning" reparten el JSON entre content
                # y reasoning; se prueban todos antes de descartar la llamada.
                out = _parse_json_fields(msg)
                if out is None:
                    raise ValueError("respuesta sin JSON válido")
                _COOLDOWN.pop(label, None)
                _record_call(provider, "llm", payload, started, label)
                return out, label
        except Exception as exc:
            _note_error("llm", exc)
            _penalize(label, exc)
            continue
    return None, "demo"


def transcribe(audio: bytes, filename: str, prompt: str = "") -> dict | None:
    """STT literal: Groq o Gemini, sin pistas que sesguen las palabras.

    `prompt` se conserva por compatibilidad de firmas pero ya no se envía: el
    título del tema hacía que Whisper sustituyera términos por otros del tema.
    """
    mime = mimetypes.guess_type(filename)[0] or "audio/webm"
    for spec in STT_CHAIN:
        provider, _, model = spec.partition(":")
        label = f"{provider}:{model}"
        if not _allow(provider) or _cooling(label):
            continue
        key = vault.get(provider)
        if not key:
            continue
        started = time.perf_counter()
        try:
            if provider == "groq":
                r = httpx.post(
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {key}"},
                    files={"file": (filename, audio, mime)},
                    data={
                        "model": model,
                        "language": "es",
                        "response_format": "verbose_json",
                        "temperature": 0,
                    },
                    timeout=TIMEOUTS["stt"],
                )
                r.raise_for_status()
                data = r.json()
                text = (data.get("text") or "").strip()
                if not text:
                    raise ValueError("Whisper devolvió una transcripción vacía")
                segs = data.get("segments") or []
                conf = None
                if segs:
                    # avg_logprob de Whisper suele estar entre -0.1 y -0.6;
                    # la escala anterior (1 + 1.6*logprob) marcaba como
                    # "dudosa" incluso la frase correcta. Calibración más
                    # suave y penalización si el propio modelo oye silencio.
                    vals = [
                        max(0.0, 1.0 + float(s.get("avg_logprob", -1)))
                        for s in segs if s.get("avg_logprob") is not None
                    ]
                    if vals:
                        conf = sum(vals) / len(vals)
                        no_speech = max(
                            (float(s.get("no_speech_prob", 0)) for s in segs),
                            default=0.0,
                        )
                        conf *= 1.0 - min(0.9, no_speech)
                        conf = round(min(1.0, conf), 3)
                out = {
                    "text": text,
                    "confidence": conf,
                    "provider": f"groq:{model}",
                }
                _track("stt", out["provider"], started)
                return out

            if provider == "gemini":
                r = httpx.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
                    json={
                        "contents": [{"role": "user", "parts": [
                            {"inlineData": {"mimeType": mime, "data": base64.b64encode(audio).decode()}},
                            {"text": "Transcribe este audio en español, sin comentarios."},
                        ]}],
                        "generationConfig": {"temperature": 0},
                    },
                    timeout=TIMEOUTS["stt"],
                )
                r.raise_for_status()
                parts = r.json()["candidates"][0]["content"]["parts"]
                txt = " ".join(str(p.get("text") or "") for p in parts).strip()
                if txt:
                    out = {"text": txt, "confidence": None, "provider": f"gemini:{model}"}
                    _track("stt", out["provider"], started)
                    return out

            if provider == "google":
                r = httpx.post(
                    f"https://speech.googleapis.com/v1/speech:recognize?key={key}",
                    json={
                        "config": {"languageCode": "es-ES", "enableAutomaticPunctuation": True, "model": "latest_long"},
                        "audio": {"content": base64.b64encode(audio).decode()},
                    },
                    timeout=TIMEOUTS["stt"],
                )
                r.raise_for_status()
                results = r.json().get("results") or []
                text = " ".join(
                    alt.get("transcript", "") for res in results
                    for alt in (res.get("alternatives") or [])[:1]
                ).strip()
                confs = [
                    alt.get("confidence", 0) for res in results
                    for alt in (res.get("alternatives") or [])[:1]
                ]
                out = {
                    "text": text,
                    "confidence": round(sum(confs) / len(confs), 3) if confs else None,
                    "provider": "google:stt",
                }
                _track("stt", out["provider"], started)
                return out
        except Exception as exc:
            _note_error("stt", exc)
            _penalize(label, exc)
    return None


def _local_stt(audio: bytes, filename: str) -> dict | None:
    """Sin key de STT no hay terceros: el autor escribe o activa una key.

    Antes este «fallback local» llamaba a Google Web Speech, lo que enviaba la
    grabación a un tercero incluso en modo confidencial. Las únicas fuentes de
    transcripción son ahora Groq y Gemini Developer API.
    """
    return None


def voice_profile() -> dict:
    """Perfil de voz elegido por el autor; latino por defecto."""
    try:
        import db
        name = db.get_setting("voice_profile", "latino")
    except Exception:
        name = "latino"
    return {**VOICE_PROFILES.get(name, VOICE_PROFILES["latino"]), "key": name}


def synthesize(text: str, persona: dict, profile: dict | None = None) -> dict | None:
    """TTS con la voz local primero cuando el perfil lo pide (latino por defecto).

    Gemini se usa cuando el perfil lo elige o cuando la voz local falla. El
    resultado se cachea en memoria para que repetir una pregunta no espere ni
    gaste de nuevo. En modo confidencial nunca se llama a Edge TTS.
    `profile` permite elegir el acento en la petición sin esperar a que se
    guarde el ajuste: la vista previa suena en cuanto se toca la voz.
    """
    prof = profile or voice_profile()
    cache_raw = json.dumps([
        text[:1200], persona.get("key") or persona.get("name", ""),
        persona.get("voice", ""), prof.get("key", ""), prof.get("style", ""),
        prof.get("rate", ""),
    ], ensure_ascii=False, sort_keys=True)
    cache_key = hashlib.sha256(cache_raw.encode()).hexdigest()
    with _TTS_CACHE_LOCK:
        hit = _TTS_CACHE.get(cache_key)
        if hit:
            with _TELEMETRY_LOCK:
                TELEMETRY["tts_cache_hits"] += 1
            return dict(hit)
    out = None
    # Los perfiles «edge_first» (latino por defecto) deben sonar ya: primero la
    # voz local y solo después Gemini. Antes se pagaban hasta 2 llamadas a Gemini
    # antes de caer a la voz que el perfil había pedido.
    if prof.get("order") == "edge_first":
        out = _local_tts(text, persona, profile=prof)

    key = vault.get("gemini") if _allow("gemini") else None
    if not out and key:
        extra = prof.get("style", "")
        styled = {**persona, "style": extra + persona.get("style", "calm, friendly")}
        gemini_models = [
            spec.split(":", 1)[1] for spec in TTS_CHAIN if spec.startswith("gemini:")
        ]
        # Si el perfil pidió voz local y falló, no encadenamos dos esperas de 30 s:
        # el presupuesto corto evita que «escuchar» parezca colgado.
        budget = 18.0 if prof.get("order") == "edge_first" else TIMEOUTS["tts"] * 2
        deadline = time.perf_counter() + budget
        for model in gemini_models:
            remaining = deadline - time.perf_counter()
            if remaining <= 1:
                break
            started = time.perf_counter()
            try:
                r = httpx.post(
                    "https://generativelanguage.googleapis.com/v1beta/interactions",
                    headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                    json={
                        "model": model,
                        "input": [{
                            "type": "user_input",
                            "content": [{
                                "type": "text",
                                "text": text,
                                "annotations": [{
                                    "type": "speech_metadata",
                                    "style": styled.get("style", "calm, friendly"),
                                }],
                            }],
                        }],
                        "response_format": {"type": "audio"},
                        "generation_config": {"speech_config": [{"voice": persona.get("voice", "Kore")}]},
                    },
                    timeout=min(TIMEOUTS["tts"], remaining),
                )
                r.raise_for_status()
                data = r.json()
                for step in data.get("steps", []):
                    for part in step.get("content", []):
                        if part.get("type") == "audio" and part.get("data"):
                            out = {
                                "audio": base64.b64decode(part["data"]),
                                "mime": part.get("mime_type") or "audio/wav",
                                "provider": f"gemini:{model}",
                            }
                            _track("tts", out["provider"], started)
                            break
                    if out:
                        break
                if out:
                    break
            except Exception as exc:
                _note_error("tts", exc)
                continue

    if not out:
        out = _local_tts(text, persona, profile=prof)
    if out:
        with _TTS_CACHE_LOCK:
            _TTS_CACHE[cache_key] = dict(out)
            while len(_TTS_CACHE) > 64:
                _TTS_CACHE.pop(next(iter(_TTS_CACHE)))
    return out


def _combine_rate(base: str | None, offset: str | None) -> str:
    """Suma el ritmo base del perfil y el ajuste de la persona en un solo %.

    Edge TTS acepta un único `rate` (p. ej. '-3%'); la persona aporta su matiz
    humano (Clara más pausada, Mateo más ágil…) que se suma al acento del perfil.
    """
    def _pct(v: Any) -> int:
        try:
            return int(str(v if v is not None else "").strip().replace("%", "").replace("+", ""))
        except (TypeError, ValueError):
            return 0
    total = max(-50, min(50, _pct(base) + _pct(offset)))
    return "0%" if total == 0 else f"{total:+d}%"


def _local_tts(text: str, persona: dict, profile: dict | None = None) -> dict | None:
    """TTS natural sin key: Microsoft Edge Neural -> SAPI local."""
    # Edge TTS es un servicio online de Microsoft: el modo confidencial solo
    # permite motores realmente locales (SAPI/pyttsx3).
    if not privacy_mode():
        out = None
        try:
            import asyncio
            import tempfile
            from pathlib import Path as _Path

            import edge_tts

            prof = profile or voice_profile()
            voice_map = dict(prof.get("edge", {}))
            persona_key = str(persona.get("key") or persona.get("name") or "clara").lower()
            voice = voice_map.get(persona_key, voice_map.get("clara", "es-MX-DaliaNeural"))
            # Un nombre inexistente fallaba en silencio y disparaba el costoso
            # fallback a Gemini (acento de España). Validarlo aquí lo hace visible.
            if voice not in EDGE_ES_VOICES:
                raise ValueError(f"Voz Edge no disponible: {voice}")
            out = _Path(tempfile.gettempdir()) / f"libroia_edge_{uuid.uuid4().hex[:8]}.mp3"

            async def _run():
                comm = edge_tts.Communicate(
                    text[:1200], voice,
                    rate=_combine_rate(prof.get("rate", "-3%"), persona.get("rate")),
                )
                await asyncio.wait_for(comm.save(str(out)), timeout=12)

            asyncio.run(_run())
            if not out.exists() or out.stat().st_size <= 100:
                raise RuntimeError("Edge TTS devolvió un audio vacío")
            audio = out.read_bytes()
            out.unlink(missing_ok=True)
            return {"audio": audio, "mime": "audio/mpeg", "provider": f"edge-tts:{voice}"}
        except Exception as exc:
            if out is not None:
                out.unlink(missing_ok=True)
            _note_error("tts", exc)
    try:
        import re as _re
        import tempfile
        from pathlib import Path as _Path

        import pyttsx3

        engine = pyttsx3.init()
        voices = engine.getProperty("voices") or []
        wanted = str(persona.get("voice", "")).lower()
        preferred = next(
            (v for v in voices if wanted in str(v.name).lower() or wanted in str(v.id).lower()),
            None,
        )
        if not preferred:
            preferred = next(
                (v for v in voices if _re.search(r"spanish|espa|es-es", str(v.name) + " " + str(v.id), _re.I)),
                None,
            )
        if preferred:
            engine.setProperty("voice", preferred.id)
        engine.setProperty("rate", 165)
        # SAPI no escribe en BytesIO: necesita una ruta de archivo real.
        out = _Path(tempfile.gettempdir()) / f"libroia_tts_{uuid.uuid4().hex[:8]}.wav"
        engine.save_to_file(text[:1200], str(out))
        engine.runAndWait()
        if out.exists() and out.stat().st_size > 100:
            audio = out.read_bytes()
            out.unlink(missing_ok=True)
            return {"audio": audio, "mime": "audio/wav", "provider": "local:sapi"}
    except Exception:
        pass
    return None


def generate_image(prompt: str, *, aspect: str = "2:3") -> dict | None:
    """Arte generativo de portada con reintento y fallback local transparente.

    Prueba Nano Banana 2.1 y, si no hay cupo, Gemini 3 Pro Image. Si ninguno
    responde, devuelve None y `main.cover` compone una portada editorial local:
    el usuario nunca se queda sin portada por un límite de cuota.
    """
    key = vault.get("gemini") if _allow("gemini") else None
    if not key:
        return None
    models = [IMAGE_MODEL, "gemini-3-pro-image"]
    for model in models:
        started = time.perf_counter()
        try:
            r = httpx.post(
                "https://generativelanguage.googleapis.com/v1beta/interactions",
                headers={"x-goog-api-key": key, "Content-Type": "application/json", "Api-Revision": "2026-05-20"},
                json={
                    "model": model,
                    "input": [{"type": "text", "text": prompt}],
                    # La API solo acepta image/jpeg en response_format.mime_type.
                    "response_format": {"type": "image", "mime_type": "image/jpeg", "aspect_ratio": aspect},
                },
                timeout=TIMEOUTS["image"],
            )
            r.raise_for_status()
            data = r.json()
            img = data.get("output_image") or {}
            if not img.get("data"):
                for step in data.get("steps", []):
                    for part in step.get("content", []):
                        if part.get("type") == "image" and part.get("data"):
                            img = part
                            break
            if img.get("data"):
                out = {"image": base64.b64decode(img["data"]), "mime": "image/jpeg", "provider": model}
                _track("image", model, started)
                return out
        except Exception as exc:
            _note_error("image", exc)
            continue
    return None


def inspect_image(image: bytes, question: str) -> str | None:
    """Control de calidad visual de la portada con Moondream (visión por IA)."""
    key = vault.get("moondream") if _allow("moondream") else None
    if not key:
        return None
    started = time.perf_counter()
    try:
        import mimetypes as _mt

        mime = _mt.guess_type("cover.jpg")[0] or "image/jpeg"
        url = f"data:{mime};base64,{base64.b64encode(image).decode()}"
        r = httpx.post(
            "https://api.moondream.ai/v1/chat/completions",
            headers={"X-Moondream-Auth": key, "Content-Type": "application/json"},
            json={
                "model": "moondream/moondream3-preview",
                "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": url}},
                    {"type": "text", "text": question},
                ]}],
                "max_tokens": 120,
            },
            timeout=TIMEOUTS["image"],
        )
        r.raise_for_status()
        out = str(r.json()["choices"][0]["message"].get("content") or "").strip()[:240] or None
        _track("vision", "moondream", started)
        return out
    except Exception as exc:
        _note_error("vision", exc)
        return None


def roboflow_projects() -> list[str]:
    """Proyectos disponibles de Roboflow (para QC personalizado de portadas)."""
    if not _allow("roboflow"):
        return []
    key = vault.get("roboflow")
    if not key:
        return []
    try:
        r = httpx.get("https://api.roboflow.com/user", params={"api_key": key}, timeout=45)
        r.raise_for_status()
        ws = r.json().get("workspace") or {}
        return [p.get("name", "") for p in (ws.get("projects") or []) if p.get("name")]
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Mejoras v1.4: Decisiones, embeddings/RAG y voz en vivo
# ---------------------------------------------------------------------------

DECISION_MODEL = "gemini-decision-1"
EMBED_MODEL = "gemini-embedding-2"
LIVE_MODEL = "gemini-3.8-live"
_EMBED_CACHE: dict[str, list[float]] = {}


def decide(questions: dict, context: str, *, timeout: float = 15) -> dict | None:
    """Juicios tipados con probabilidad calibrada, 0 tokens de salida.

    Se usa para suficiencia editorial y QA de portada: el código decide con
    `if`, sin parsear texto generado. Si falla, el motor sigue con su regla
    determinista; nunca bloquea la entrevista.
    """
    key = vault.get("gemini") if _allow("gemini") else None
    if not key or not questions:
        return None
    started = time.perf_counter()
    try:
        r = httpx.post(
            "https://generativelanguage.googleapis.com/v1beta/decisions",
            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
            json={
                "model": DECISION_MODEL,
                "input": str(context)[:24000],
                "questions": questions,
            },
            timeout=timeout,
        )
        r.raise_for_status()
        payload = r.json()
        with _TELEMETRY_LOCK:
            TELEMETRY["decisions"] += 1
        _note_cache(payload.get("usage"))
        _record_call("gemini", "decision", payload, started, DECISION_MODEL)
        return payload.get("answers") or {}
    except Exception as exc:
        _note_error("decision", exc)
        return None


def _embed_text(text: str, *, document: bool = False) -> str:
    """Formato asimétrico recomendado para `gemini-embedding-2`."""
    clean = str(text)[:1200]
    return f"title: none | text: {clean}" if document else f"task: search result | query: {clean}"


def embed(texts: list[str], *, document: bool = False) -> list[list[float]] | None:
    """Embeddings semánticos con caché local en memoria (sin contenido persistido)."""
    key = vault.get("gemini") if _allow("gemini") else None
    if not key or not texts:
        return None
    def token_of(t: str) -> str:
        return hashlib.sha256((("d:" if document else "q:") + str(t)[:1200]).encode()).hexdigest()

    tokens = [token_of(t) for t in texts]
    pending = [(token, t) for token, t in zip(tokens, texts) if token not in _EMBED_CACHE]
    started = time.perf_counter()
    # Lotes reales de 64: antes se enviaban 64 pero se contaban todos y los
    # restantes nunca se cacheaban. La caché se acota para no crecer sin límite.
    for offset in range(0, len(pending), 64):
        batch = pending[offset:offset + 64]
        try:
            r = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{EMBED_MODEL}:batchEmbedContents",
                headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                json={"requests": [{
                    "model": f"models/{EMBED_MODEL}",
                    "content": {"parts": [{"text": _embed_text(t, document=document)}]},
                    "output_dimensionality": 768,
                } for _, t in batch]},
                timeout=TIMEOUTS["llm"],
            )
            r.raise_for_status()
            for (token, _), item in zip(batch, r.json().get("embeddings") or []):
                vals = item.get("values") or []
                if vals:
                    _EMBED_CACHE[token] = [float(v) for v in vals]
            with _TELEMETRY_LOCK:
                TELEMETRY["embeddings"] += len(batch)
            while len(_EMBED_CACHE) > 512:
                _EMBED_CACHE.pop(next(iter(_EMBED_CACHE)))
        except Exception as exc:
            _note_error("embedding", exc)
    if pending:
        _track("embedding", EMBED_MODEL, started)
    out = []
    for token in tokens:
        vec = _EMBED_CACHE.get(token)
        if vec is None:
            return None
        out.append(vec)
    return out


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def semantic_recall(query: str, items: list[dict], top_k: int = 6) -> list[dict]:
    """RAG local: recuerda los fragmentos más parecidos al tema en curso."""
    if not items:
        return []
    texts = [str(it.get("text", "")) for it in items]
    qv = embed([query])
    dv = embed(texts, document=True)
    if not qv or not dv:
        return []
    scored = sorted(
        ({"item": it, "similarity": round(_cosine(qv[0], v), 3)} for it, v in zip(items, dv)),
        key=lambda x: x["similarity"], reverse=True,
    )
    return scored[:top_k]


def live_status() -> dict:
    """Gemini Live: modelo y disponibilidad para la voz en vivo opcional."""
    return {
        "model": LIVE_MODEL,
        "available": bool(vault.get("gemini")) and not privacy_mode(),
        "endpoint": "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent",
    }

