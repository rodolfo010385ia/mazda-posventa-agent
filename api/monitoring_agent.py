"""Agente de monitoreo de la Consola de auditoría (Fase 4, migración 032).

Cada ejecución:
1. Arma un resumen **agregado** del periodo (KPI, serie por hora, errores principales y hallazgos abiertos).
   Nunca incluye contenido de conversaciones; además se limpian correos, teléfonos, VIN, UUID y credenciales.
2. Pide a Gemini (Google AI Studio) que identifique fallas y mejoras, con salida JSON estructurada.
3. Valida la respuesta (máximo 5 hallazgos, severidad permitida y métricas que existan en el resumen) y
   guarda cada hallazgo con origen «agente» para revisión humana. El agente no ejecuta acciones.
4. Registra la ejecución en `monitoring_agent_runs` y la llamada a Gemini en `audit_events`.

Se activa con `MONITORING_AGENT_ENABLED=1` y `GEMINI_API_KEY` en el archivo de configuración privado.
La frecuencia se configura en horas con `MONITORING_AGENT_EVERY_HOURS` (1–168; por defecto 5).
Los datos de DEV son sintéticos: los hallazgos describen el prototipo, no un taller real.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from api.observability import log_audit_event, redact_credentials

logger = logging.getLogger("api.monitoring_agent")

DEFAULT_MODEL = "gemini-flash-lite-latest"
DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
MAX_FINDINGS = 5
DEFAULT_EVERY_HOURS = 5
MAX_EVERY_HOURS = 168
SEVERITIES = ("alta", "media", "baja")
GEMINI_TIMEOUT_SECONDS = 45.0

SYSTEM_PROMPT = (
    "Eres el agente de monitoreo de un prototipo académico de posventa Mazda (canales web y Telegram, "
    "orquestación n8n, agente con Gemini, API FastAPI, Supabase, aprobación humana en Slack y correo SMTP). "
    "Recibes SOLO métricas agregadas de un periodo en DEV con datos sintéticos. Identifica fallas, riesgos y "
    "mejoras concretas. Reglas: (1) no inventes métricas ni cifras: cita en 'metricas' la ruta exacta de cada "
    "dato que uses (por ejemplo 'kpis.ia.errores' o 'kpis.respuesta.flujo_canal_ms.p95'); solo valen datos medidos "
    "('kpis', 'serie_horaria' o 'errores_principales'): 'hallazgos_abiertos' y 'hallazgos_cerrados_recientes' son "
    "contexto, no métricas; (2) si la muestra es "
    "pequeña, dilo en el detalle; (3) no propongas acciones automáticas: la recomendación es para una persona; "
    "(4) no repitas hallazgos que ya aparecen en 'hallazgos_abiertos' ni los que una persona ya cerró en "
    "'hallazgos_cerrados_recientes' (su nota explica la causa), salvo que las métricas muestren que el problema volvió "
    "después de la fecha de cierre; (5) máximo 5 hallazgos, en español, "
    "severidad 'alta' solo si afecta a clientes o a la seguridad; (6) 'kpis.asesor' cubre TODAS las solicitudes "
    "correctivas que revisa un asesor, no solo las críticas: usa «crítico/crítica» únicamente si citas una métrica "
    "de casos críticos ('kpis.asesor.criticas', 'kpis.ia.alertas_criticas' o 'kpis.ia.bloqueos_seguridad'). "
    "Si todo está bien, devuelve una lista vacía."
)

RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "hallazgos": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "titulo": {"type": "STRING"},
                    "detalle": {"type": "STRING"},
                    "recomendacion": {"type": "STRING"},
                    "severidad": {"type": "STRING", "enum": list(SEVERITIES)},
                    "metricas": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
                "required": ["titulo", "detalle", "recomendacion", "severidad", "metricas"],
            },
        }
    },
    "required": ["hallazgos"],
}


@dataclass(frozen=True)
class AgentSettings:
    enabled: bool
    api_key: str
    model: str
    base_url: str
    window_hours: int
    every_hours: int

    @property
    def every_seconds(self) -> int:
        return self.every_hours * 3600


def _int_env(name: str, default: int, low: int, high: int) -> int:
    """Entero del entorno acotado; un valor vacío o no numérico usa el valor por defecto."""
    raw = os.getenv(name, "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError:
        logger.warning("%s no es un número entero; se usa %s.", name, default)
        value = default
    return max(low, min(value, high))


def agent_settings() -> AgentSettings:
    """Configuración desde el entorno (archivo privado de DEV); la llave nunca se registra."""
    return AgentSettings(
        enabled=os.getenv("MONITORING_AGENT_ENABLED", "").strip().lower() in {"1", "true", "si", "sí", "yes"},
        api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        model=os.getenv("MONITORING_AGENT_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL,
        base_url=os.getenv("MONITORING_GEMINI_BASE_URL", DEFAULT_BASE_URL).strip().rstrip("/") or DEFAULT_BASE_URL,
        window_hours=_int_env("MONITORING_AGENT_WINDOW_HOURS", 24, 1, 168),
        # Cada cuántas horas corre el agente (DEV arranca con 5 para cuidar la cuota gratuita de Gemini).
        every_hours=_int_env("MONITORING_AGENT_EVERY_HOURS", DEFAULT_EVERY_HOURS, 1, MAX_EVERY_HOURS),
    )


# ---------------------------------------------------------------------------
# Limpieza de datos personales y credenciales
# ---------------------------------------------------------------------------
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_VIN = re.compile(r"\b(?=[A-Za-z0-9]*[A-Za-z])(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{17}\b")
_LONG_NUMBER = re.compile(r"\+?\d[\d\s-]{8,}\d")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def scrub_text(text: str) -> str:
    text = _EMAIL.sub("[correo]", text)
    text = _UUID.sub("[id]", text)
    text = _VIN.sub("[vin]", text)
    return _LONG_NUMBER.sub("[numero]", text)


def scrub(value: Any, _depth: int = 0) -> Any:
    """Quita correos, teléfonos, VIN, UUID y credenciales de cualquier estructura (antes de enviarla a Gemini)."""
    if _depth > 12:
        return "[profundidad]"
    value = redact_credentials(value, "masked")
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, dict):
        return {str(k): scrub(v, _depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v, _depth + 1) for v in value]
    return value


# ---------------------------------------------------------------------------
# Resumen agregado del periodo
# ---------------------------------------------------------------------------
async def build_snapshot(gateway: Any, window_hours: int = 24, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(hours=window_hours)
    rng = {"p_from": since.isoformat(), "p_to": now.isoformat()}
    kpis = await gateway.rpc("monitoring_kpis", payload=rng)
    series = await gateway.rpc("monitoring_timeseries", payload={**rng, "p_bucket": "hour"})
    active = [b for b in (series or []) if any((b.get(k) or 0) for k in ("mensajes_web", "mensajes_telegram", "errores", "solicitudes"))]

    error_rows = await gateway.rest_get("audit_events", params={
        "select": "component,operation,http_status",
        "level": "eq.error",
        "occurred_at": f"gte.{since.isoformat()}",
        "limit": "1000",
    })
    grouped: dict[tuple[str, str, Any], int] = {}
    for row in error_rows or []:
        key = (row.get("component") or "", row.get("operation") or "", row.get("http_status"))
        grouped[key] = grouped.get(key, 0) + 1
    top_errors = [
        {"componente": c, "operacion": o, "http": h, "eventos": n}
        for (c, o, h), n in sorted(grouped.items(), key=lambda kv: -kv[1])[:10]
    ]

    open_findings = await gateway.rest_get("audit_findings", params={
        "select": "rule_code,title,severity,occurrences,origin",
        "status": "eq.abierto",
        "order": "last_seen.desc",
        "limit": "30",
    })
    closed = await gateway.rest_get("audit_findings", params={
        "select": "title,status,status_note,status_changed_at",
        "status": "in.(revisado,descartado)",
        "status_changed_at": f"gte.{(now - timedelta(days=14)).isoformat()}",
        "order": "status_changed_at.desc",
        "limit": "20",
    })
    snapshot = {
        "ventana_horas": window_hours,
        "generado": now.isoformat(),
        "kpis": kpis or {},
        "serie_horaria": active[-48:],
        "errores_principales": top_errors,
        "hallazgos_abiertos": [
            {"regla": f.get("rule_code"), "titulo": f.get("title"), "severidad": f.get("severity"),
             "ocurrencias": f.get("occurrences"), "origen": f.get("origin")}
            for f in (open_findings or [])
        ],
        "hallazgos_cerrados_recientes": [
            {"titulo": f.get("title"), "estado": f.get("status"), "nota": (f.get("status_note") or "")[:200],
             "cerrado": f.get("status_changed_at")}
            for f in (closed or [])
        ],
    }
    return scrub(snapshot)


# Raíces del resumen con datos medidos. 'hallazgos_abiertos' y 'hallazgos_cerrados_recientes' son contexto:
# un hallazgo que solo los cita repite uno existente (caso DEV 2026-12-02: la unión por métrica juntó un 404
# de la herramienta de horarios con «Errores de JavaScript en chat.html» porque ambos citaban 'hallazgos_abiertos').
MEASURED_ROOTS = ("kpis", "serie_horaria", "errores_principales")


def is_measured_metric(path: str) -> bool:
    return str(path).strip().split(".", 1)[0] in MEASURED_ROOTS


def metric_exists(snapshot: dict[str, Any], path: str) -> bool:
    """Comprueba que una ruta citada por Gemini (p. ej. 'kpis.ia.errores') exista en el resumen."""
    node: Any = snapshot
    for part in str(path).strip().split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            return False
    return True


def _clean(text: Any, limit: int) -> str:
    text = _CONTROL.sub("", str(text or ""))
    text = re.sub(r"<[^>]*>", "", text)
    return scrub_text(" ".join(text.split()))[:limit]


_CRITICAL_WORD = re.compile(r"\s*\b(?:cr[ií]tic[oa]s?|cr[ií]ticamente)\b", re.IGNORECASE)
_CRITICAL_METRIC = re.compile(r"critic|seguridad", re.IGNORECASE)


def mislabels_critical(text: str, metrics: list[str]) -> bool:
    """True si el texto llama «crítico» a algo sin citar una métrica de casos críticos.

    Caso DEV 2026-12-02: Gemini tituló «Demora alta en aprobaciones críticas» con
    'kpis.asesor.minutos_a_decision', que mide todas las correctivas (ninguna era crítica).
    """
    return bool(_CRITICAL_WORD.search(text or "")) and not any(_CRITICAL_METRIC.search(m) for m in metrics)


def strip_critical_label(text: str, metrics: list[str]) -> str:
    """Quita «crítico/a(s)» cuando las métricas citadas no son de casos críticos (filtro determinista)."""
    if not mislabels_critical(text, metrics):
        return text
    return " ".join(_CRITICAL_WORD.sub("", text).split())


def validate_findings(raw: Any, snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """Deja solo hallazgos bien formados y respaldados por métricas reales del resumen."""
    items = raw.get("hallazgos") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        raise ValueError("La respuesta de Gemini no trae la lista 'hallazgos'.")
    cleaned: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = _clean(item.get("titulo"), 160)
        severity = str(item.get("severidad") or "").strip().lower()
        metrics = [m for m in (item.get("metricas") or [])
                   if isinstance(m, str) and is_measured_metric(m) and metric_exists(snapshot, m)][:6]
        if not title or severity not in SEVERITIES or not metrics:
            continue
        cleaned.append({
            "titulo": strip_critical_label(title, metrics),
            "detalle": strip_critical_label(_clean(item.get("detalle"), 1200), metrics),
            "recomendacion": strip_critical_label(_clean(item.get("recomendacion"), 800), metrics),
            "severidad": severity,
            "metricas": metrics,
        })
        if len(cleaned) >= MAX_FINDINGS:
            break
    return cleaned


def merge_by_metric(cleaned: list[dict[str, Any]], existing: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Une hallazgos por su métrica principal: Gemini cambia la redacción del título entre ejecuciones.

    Si ya existe un hallazgo del agente con la misma métrica principal, se reutiliza su título para que la
    base lo actualice (y uno descartado por una persona siga descartado). En la misma ejecución solo queda
    el primero por métrica. No se reutiliza un título existente que llame «crítico» a algo que no lo es, ni uno
    cuya métrica principal no sea un dato medido.
    """
    by_metric: dict[str, str] = {}
    for f in existing or []:
        metrics = ((f.get("evidence") or {}).get("metricas") or []) if isinstance(f, dict) else []
        if metrics and f.get("title") and is_measured_metric(metrics[0]):
            by_metric.setdefault(str(metrics[0]), str(f["title"]))
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in cleaned:
        key = item["metricas"][0]
        if key in seen:
            continue
        seen.add(key)
        previous = by_metric.get(key)
        if previous and mislabels_critical(previous, item["metricas"]):
            previous = None
        merged.append({**item, "titulo": previous or item["titulo"]})
    return merged


# ---------------------------------------------------------------------------
# Llamada a Gemini
# ---------------------------------------------------------------------------
class GeminiCallError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


async def call_gemini(
    snapshot: dict[str, Any], settings: AgentSettings, client: httpx.AsyncClient | None = None
) -> tuple[Any, dict[str, int]]:
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": json.dumps(snapshot, ensure_ascii=False, default=str)}]}],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 2048,
            "responseMimeType": "application/json",
            "responseSchema": RESPONSE_SCHEMA,
        },
    }
    url = f"{settings.base_url}/models/{settings.model}:generateContent"
    # La llave viaja en cabecera, no en la URL, para que nunca aparezca en bitácoras.
    headers = {"x-goog-api-key": settings.api_key, "Content-Type": "application/json"}
    owns_client = client is None
    client = client or httpx.AsyncClient(timeout=GEMINI_TIMEOUT_SECONDS)
    try:
        try:
            resp = await client.post(url, json=body, headers=headers, timeout=GEMINI_TIMEOUT_SECONDS)
        except httpx.TimeoutException as exc:
            raise GeminiCallError("GEMINI_TIMEOUT", "Gemini no respondió a tiempo.") from exc
        except httpx.HTTPError as exc:
            raise GeminiCallError("GEMINI_UNREACHABLE", f"No se pudo contactar a Gemini ({type(exc).__name__}).") from exc
        if resp.status_code == 429:
            raise GeminiCallError("GEMINI_QUOTA", "Gemini respondió 429: cuota agotada o límite por minuto.")
        if resp.status_code >= 400:
            raise GeminiCallError(f"GEMINI_HTTP_{resp.status_code}", f"Gemini respondió HTTP {resp.status_code}.")
        try:
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(text)
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise GeminiCallError("GEMINI_MALFORMED", "La respuesta de Gemini no es JSON válido con el formato pedido.") from exc
        usage = data.get("usageMetadata") or {}
        return parsed, {
            "prompt_tokens": int(usage.get("promptTokenCount") or 0),
            "completion_tokens": int(usage.get("candidatesTokenCount") or 0),
        }
    finally:
        if owns_client:
            await client.aclose()


# ---------------------------------------------------------------------------
# Ejecución completa
# ---------------------------------------------------------------------------
async def run_monitoring_agent(
    gateway: Any,
    settings: AgentSettings | None = None,
    *,
    client: httpx.AsyncClient | None = None,
    now: datetime | None = None,
    force: bool = False,
) -> dict[str, Any]:
    settings = settings or agent_settings()
    if not settings.api_key or not (settings.enabled or force):
        return {"estado": "deshabilitado"}

    started = datetime.now(timezone.utc)
    t0 = time.monotonic()
    run: dict[str, Any] = {
        "started_at": started.isoformat(), "model": settings.model, "window_hours": settings.window_hours,
        "findings_proposed": 0, "findings_saved": 0,
    }
    snapshot: dict[str, Any] = {}
    cleaned: list[dict[str, Any]] = []
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    try:
        snapshot = await build_snapshot(gateway, settings.window_hours, now=now)
        raw, usage = await call_gemini(snapshot, settings, client)
        proposed = raw.get("hallazgos") if isinstance(raw, dict) else None
        run["findings_proposed"] = len(proposed) if isinstance(proposed, list) else 0
        existing = await gateway.rest_get("audit_findings", params={
            "select": "title,status,evidence", "origin": "eq.agente", "order": "last_seen.desc", "limit": "200",
        })
        cleaned = merge_by_metric(validate_findings(raw, snapshot), existing or [])
        saved = 0
        for item in cleaned:
            try:
                await gateway.rpc("audit_agent_upsert_finding", payload={
                    "p_title": item["titulo"], "p_detail": item["detalle"], "p_recommendation": item["recomendacion"],
                    "p_severity": item["severidad"],
                    "p_evidence": {"metricas": item["metricas"], "ventana_horas": settings.window_hours,
                                   "origen": "agente_monitoreo", "modelo": settings.model},
                })
                saved += 1
            except Exception as exc:  # noqa: BLE001 - un hallazgo que falla no detiene a los demás
                logger.warning("No se pudo guardar un hallazgo del agente: %s", type(exc).__name__)
        run.update(status="ok" if saved else "sin_hallazgos", findings_saved=saved)
    except GeminiCallError as exc:
        run.update(status="error", error_code=exc.code, error_message_sanitized=str(exc)[:300])
    except Exception as exc:  # noqa: BLE001 - la ejecución se registra aunque falle el resumen
        run.update(status="error", error_code=type(exc).__name__, error_message_sanitized="No se pudo armar el resumen del periodo.")

    duration_ms = int((time.monotonic() - t0) * 1000)
    run.update(
        finished_at=datetime.now(timezone.utc).isoformat(),
        prompt_tokens=usage["prompt_tokens"], completion_tokens=usage["completion_tokens"],
        snapshot=snapshot,
    )
    try:
        await asyncio.wait_for(gateway.rest_insert("monitoring_agent_runs", run), timeout=10.0)
    except Exception as exc:  # noqa: BLE001
        logger.warning("No se pudo registrar la ejecución del agente: %s", type(exc).__name__)
    await log_audit_event(
        gateway, component="gemini", direction="outbound", operation="agente de monitoreo · Gemini",
        level="error" if run["status"] == "error" else "info", duration_ms=duration_ms, actor="monitoring_agent",
        payload_in={"modelo": settings.model, "resumen": snapshot},
        payload_out={"hallazgos": cleaned, "estado": run["status"], "error": run.get("error_code")},
        metadata={"origin": "monitoring_agent", "prompt_tokens": usage["prompt_tokens"],
                  "completion_tokens": usage["completion_tokens"],
                  "total_tokens": usage["prompt_tokens"] + usage["completion_tokens"]},
    )
    return {
        "estado": run["status"], "propuestos": run["findings_proposed"], "guardados": run["findings_saved"],
        "error": run.get("error_code"), "duracion_ms": duration_ms,
    }
