"""Bitácora persistente best-effort (migración 026) sin PII ni secretos.

Reglas:
- Ninguna función de este módulo lanza excepciones: un fallo al registrar nunca debe
  romper la operación del cliente ni del asesor.
- Todo texto libre pasa por `sanitize_text` (correos, teléfonos, VIN, tokens y llaves).
- Los destinatarios se guardan enmascarados en delivery_logs.
- Auditoría (migración 027): `audit_events` guarda el contenido completo de entradas y
  salidas según AUDIT_PAYLOAD_MODE (full | masked | off); las credenciales se ocultan siempre.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import time
from contextvars import ContextVar
from typing import Any

from api.email_service import _mask_email

logger = logging.getLogger("api.observability")

CORRELATION_HEADER = "X-Correlation-ID"
CORRELATION_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{8,128}$")
LOG_TIMEOUT_SECONDS = 2.0

_correlation_ctx: ContextVar[str | None] = ContextVar("correlation_id", default=None)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")
_SECRET_RE = re.compile(r"\b(?:sk|pk|xox[abpr]|sb_secret|sb_publishable|ghp|gho)[-_][A-Za-z0-9_-]{8,}\b")
_BEARER_RE = re.compile(r"(?i)\b(bearer|api[-_ ]?key|token|password|secret)\b\s*[:=]?\s*\S+")
_VIN_RE = re.compile(r"\b[A-HJ-NPR-Z0-9]{17}\b")
_PHONE_RE = re.compile(r"(?<![\w-])\+?\d[\d\s().-]{8,}\d(?![\w-])")

ALLOWED_SEVERITIES = {"info", "warning", "error", "critical"}
ALLOWED_DELIVERY_CHANNELS = {"email", "slack"}
ALLOWED_DELIVERY_KINDS = {
    "preventive_confirmation", "corrective_received", "advisor_confirmed", "decision_notice",
    "reschedule", "slack_pending_approval", "slack_update",
}
ALLOWED_DELIVERY_STATUS = {"sent", "failed", "skipped"}


# ---------------------------------------------------------------------------
# correlation_id
# ---------------------------------------------------------------------------
def new_correlation_id() -> str:
    return f"corr_{int(time.time())}_{secrets.token_hex(4)}"


def normalize_correlation_id(value: str | None) -> str:
    candidate = str(value or "").strip()
    return candidate if CORRELATION_ID_RE.match(candidate) else new_correlation_id()


def set_correlation_id(value: str | None) -> str:
    cid = normalize_correlation_id(value)
    _correlation_ctx.set(cid)
    return cid


def current_correlation_id() -> str | None:
    return _correlation_ctx.get()


# ---------------------------------------------------------------------------
# Enmascarado y sanitización
# ---------------------------------------------------------------------------
def mask_email(value: str | None) -> str | None:
    if not value:
        return None
    return _mask_email(str(value))


def mask_phone(value: str | None) -> str | None:
    digits = re.sub(r"\D", "", str(value or ""))
    if not digits:
        return None
    return f"{'*' * max(len(digits) - 4, 0)}{digits[-4:]}"


def mask_vin(value: str | None) -> str | None:
    clean = str(value or "").strip().upper()
    if len(clean) < 8:
        return "***" if clean else None
    return f"{clean[:3]}***{clean[-4:]}"


def sanitize_text(value: Any, max_len: int = 300) -> str:
    text = str(value if value is not None else "")
    text = _JWT_RE.sub("[token]", text)
    text = _SECRET_RE.sub("[secreto]", text)
    text = _BEARER_RE.sub(lambda m: f"{m.group(1)} [oculto]", text)
    text = _EMAIL_RE.sub(lambda m: mask_email(m.group(0)) or "***", text)
    text = _VIN_RE.sub(lambda m: mask_vin(m.group(0)) or "***", text)
    text = _PHONE_RE.sub(lambda m: mask_phone(m.group(0)) or "***", text)
    text = " ".join(text.split())
    return text[:max_len]


def sanitize_metadata(metadata: dict[str, Any] | None, max_keys: int = 20) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, val in list((metadata or {}).items())[:max_keys]:
        k = sanitize_text(key, 60)
        if val is None or isinstance(val, (bool, int, float)):
            clean[k] = val
        else:
            clean[k] = sanitize_text(val, 200)
    return clean


def _uuid_or_none(value: Any) -> str | None:
    text = str(value or "").strip()
    return text if re.fullmatch(r"[0-9a-fA-F-]{36}", text) else None


# ---------------------------------------------------------------------------
# Escritura best-effort
# ---------------------------------------------------------------------------
async def _safe_insert(gateway: Any, table: str, payload: dict[str, Any]) -> bool:
    insert = getattr(gateway, "rest_insert", None)
    if gateway is None or insert is None:
        return False
    try:
        await asyncio.wait_for(insert(table, payload), timeout=LOG_TIMEOUT_SECONDS)
        return True
    except Exception as exc:  # noqa: BLE001 - la bitácora nunca debe propagar errores
        logger.warning("No se pudo registrar en %s: %s", table, type(exc).__name__)
        return False


async def log_error_event(
    gateway: Any,
    *,
    component: str,
    error_code: str | None,
    message: str,
    severity: str = "error",
    stage: str | None = None,
    http_status: int | None = None,
    request_id: Any = None,
    dealer_id: Any = None,
    correlation_id: str | None = None,
    retryable: bool = False,
    fallback_used: bool = False,
    n8n_execution_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> bool:
    try:
        payload = {
            "component": sanitize_text(component, 60) or "api",
            "error_code": sanitize_text(error_code, 80) if error_code else None,
            "message_sanitized": sanitize_text(message, 500) or "(sin mensaje)",
            "severity": severity if severity in ALLOWED_SEVERITIES else "error",
            "stage": sanitize_text(stage, 120) if stage else None,
            "http_status": http_status if isinstance(http_status, int) and 100 <= http_status <= 599 else None,
            "request_id": _uuid_or_none(request_id),
            "dealer_id": _uuid_or_none(dealer_id),
            "correlation_id": correlation_id or current_correlation_id(),
            "retryable": bool(retryable),
            "fallback_used": bool(fallback_used),
            "n8n_execution_id": sanitize_text(n8n_execution_id, 60) if n8n_execution_id else None,
            "metadata_sanitized": sanitize_metadata(metadata),
        }
    except Exception:  # noqa: BLE001
        return False
    return await _safe_insert(gateway, "error_logs", payload)


async def log_delivery(
    gateway: Any,
    *,
    channel: str,
    kind: str,
    status: str,
    request_id: Any = None,
    dealer_id: Any = None,
    provider_ref: str | None = None,
    recipient: str | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
    correlation_id: str | None = None,
    audit_in: Any = None,
    audit_out: Any = None,
    duration_ms: int | None = None,
) -> bool:
    if channel not in ALLOWED_DELIVERY_CHANNELS or kind not in ALLOWED_DELIVERY_KINDS:
        return False
    if audit_in is not None or audit_out is not None:
        await log_audit_event(
            gateway, component=channel, direction="outbound", operation=kind,
            level="error" if status == "failed" else ("warning" if status == "skipped" else "info"),
            duration_ms=duration_ms, request_id=request_id, dealer_id=dealer_id,
            payload_in=audit_in,
            payload_out=audit_out if audit_out is not None else {"status": status, "error_code": error_code, "error": error_message, "provider_ref": provider_ref},
            correlation_id=correlation_id,
        )
    try:
        payload = {
            "channel": channel,
            "kind": kind,
            "status": status if status in ALLOWED_DELIVERY_STATUS else "failed",
            "request_id": _uuid_or_none(request_id),
            "dealer_id": _uuid_or_none(dealer_id),
            "provider_ref": sanitize_text(provider_ref, 200) if provider_ref else None,
            "recipient_masked": mask_email(recipient) if recipient and "@" in str(recipient) else (sanitize_text(recipient, 60) if recipient else None),
            "error_code": sanitize_text(error_code, 80) if error_code else None,
            "error_message_sanitized": sanitize_text(error_message, 300) if error_message else None,
            "correlation_id": correlation_id or current_correlation_id(),
        }
    except Exception:  # noqa: BLE001
        return False
    return await _safe_insert(gateway, "delivery_logs", payload)


# ---------------------------------------------------------------------------
# Auditoría de entradas y salidas (migración 027)
# ---------------------------------------------------------------------------
AUDIT_MAX_BYTES = 64_000
REDACTED = "[oculto]"
ALLOWED_AUDIT_COMPONENTS = {"api", "web", "telegram", "n8n", "gemini", "slack", "email", "db", "worker"}
ALLOWED_AUDIT_DIRECTIONS = {"inbound", "outbound", "error"}
_SECRET_KEYS = {
    "authorization", "proxy_authorization", "cookie", "set_cookie", "x_api_key", "api_key", "apikey",
    "access_token", "refresh_token", "id_token", "token", "bot_token", "secret_token", "hold_token",
    "token_hash", "confirm_token", "password", "passwd", "smtp_password", "secret", "client_secret",
    "signing_secret", "signature", "x_slack_signature", "service_role_key", "anon_key",
}
_SECRET_KEY_PARTS = ("token", "secret", "password", "signature", "apikey", "api_key")
_URL_SECRET_RE = re.compile(r"(?i)\b(token|signature|sig|key|secret)=([^&\s\"']+)")
_AUDIT_TASKS: set[asyncio.Task] = set()


def audit_payload_mode() -> str:
    mode = os.getenv("AUDIT_PAYLOAD_MODE", "full").strip().lower()
    return mode if mode in {"full", "masked", "off"} else "full"


def _is_secret_key(key: Any) -> bool:
    k = str(key or "").strip().lower().replace("-", "_")
    if k in _SECRET_KEYS:
        return True
    return any(part in k for part in _SECRET_KEY_PARTS) and k not in {"idempotency_key", "token_type"}


def _redact_string(value: str, mode: str) -> str:
    text = _JWT_RE.sub(REDACTED, value)
    text = _SECRET_RE.sub(REDACTED, text)
    text = re.sub(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+", "Bearer " + REDACTED, text)
    text = _URL_SECRET_RE.sub(lambda m: f"{m.group(1)}={REDACTED}", text)
    if mode == "masked":
        text = _EMAIL_RE.sub(lambda m: mask_email(m.group(0)) or "***", text)
        text = _VIN_RE.sub(lambda m: mask_vin(m.group(0)) or "***", text)
        text = _PHONE_RE.sub(lambda m: mask_phone(m.group(0)) or "***", text)
    return text


def redact_credentials(value: Any, mode: str = "full", _depth: int = 0) -> Any:
    """Copia el valor ocultando credenciales en cualquier nivel. En modo masked también enmascara PII."""
    if _depth > 12:
        return "[profundidad máxima]"
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if not _is_secret_key(k) or v is None or v == "" or isinstance(v, (bool, int, float)):
                # Un número nunca es una credencial (p. ej. total_tokens, promptTokens).
                out[str(k)] = redact_credentials(v, mode, _depth + 1)
            elif isinstance(v, str) or str(k).strip().lower().replace("-", "_") in _SECRET_KEYS:
                out[str(k)] = REDACTED
            else:
                out[str(k)] = redact_credentials(v, mode, _depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [redact_credentials(v, mode, _depth + 1) for v in value]
    if isinstance(value, str):
        return _redact_string(value, mode)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return _redact_string(str(value), mode)


def prepare_audit_payload(value: Any, mode: str = "full") -> tuple[Any, bool]:
    """Oculta credenciales y recorta a AUDIT_MAX_BYTES. Devuelve (payload, recortado)."""
    if value is None:
        return None, False
    clean = redact_credentials(value, mode)
    try:
        raw = json.dumps(clean, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        raw = json.dumps(str(clean), ensure_ascii=False)
        clean = str(clean)
    if len(raw.encode("utf-8")) <= AUDIT_MAX_BYTES:
        return clean, False
    return {"_recortado": True, "_bytes": len(raw.encode("utf-8")), "vista_previa": raw[:AUDIT_MAX_BYTES]}, True


def parse_body(raw: bytes | str | None, content_type: str | None = "") -> Any:
    """Interpreta un cuerpo HTTP como JSON, formulario (incluido el payload de Slack) o texto."""
    if raw in (None, b"", ""):
        return None
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
    ctype = (content_type or "").lower()
    if "json" in ctype or text[:1] in "{[":
        try:
            return json.loads(text)
        except ValueError:
            pass
    if "x-www-form-urlencoded" in ctype:
        from urllib.parse import parse_qs
        form = {k: (v[0] if len(v) == 1 else v) for k, v in parse_qs(text, keep_blank_values=True).items()}
        if isinstance(form.get("payload"), str):
            try:
                form["payload"] = json.loads(form["payload"])
            except ValueError:
                pass
        return form
    return text


def extract_request_ref(*bodies: Any) -> tuple[str | None, str | None]:
    """Busca request_id y request_number en cuerpos de entrada/salida (incluye data.*)."""
    rid, rnum = None, None
    for body in bodies:
        if not isinstance(body, dict):
            continue
        for candidate in (body, body.get("data") if isinstance(body.get("data"), dict) else None):
            if not isinstance(candidate, dict):
                continue
            rid = rid or _uuid_or_none(candidate.get("request_id"))
            num = candidate.get("request_number")
            if not rnum and isinstance(num, str) and re.fullmatch(r"REQ-[A-Z0-9-]{4,40}", num):
                rnum = num
    return rid, rnum


async def log_audit_event(
    gateway: Any,
    *,
    component: str,
    direction: str,
    operation: str,
    level: str = "info",
    http_status: int | None = None,
    duration_ms: int | None = None,
    request_id: Any = None,
    request_number: str | None = None,
    dealer_id: Any = None,
    actor: str | None = None,
    n8n_execution_id: str | None = None,
    payload_in: Any = None,
    payload_out: Any = None,
    metadata: dict[str, Any] | None = None,
    correlation_id: str | None = None,
    occurred_at: str | None = None,
    event_key: str | None = None,
) -> bool:
    mode = audit_payload_mode()
    if mode == "off":
        return False
    try:
        pin, cut_in = prepare_audit_payload(payload_in, mode)
        pout, cut_out = prepare_audit_payload(payload_out, mode)
        row = {
            "component": component if component in ALLOWED_AUDIT_COMPONENTS else "api",
            "direction": direction if direction in ALLOWED_AUDIT_DIRECTIONS else "inbound",
            "level": level if level in {"info", "warning", "error"} else "info",
            "operation": str(operation or "operación")[:200],
            "http_status": http_status if isinstance(http_status, int) and 100 <= http_status <= 599 else None,
            "duration_ms": max(0, min(int(duration_ms), 3_600_000)) if isinstance(duration_ms, (int, float)) else None,
            "correlation_id": correlation_id or current_correlation_id(),
            "request_id": _uuid_or_none(request_id),
            "request_number": request_number if isinstance(request_number, str) and len(request_number) <= 60 else None,
            "dealer_id": _uuid_or_none(dealer_id),
            "actor": str(actor)[:80] if actor else None,
            "n8n_execution_id": str(n8n_execution_id)[:60] if n8n_execution_id else None,
            "payload_in": pin,
            "payload_out": pout,
            "metadata": redact_credentials(metadata or {}, mode),
            "payload_mode": "masked" if mode == "masked" else "full",
            "truncated": bool(cut_in or cut_out),
        }
        if occurred_at:
            row["occurred_at"] = str(occurred_at)
        if event_key:
            row["event_key"] = str(event_key)[:200]
    except Exception:  # noqa: BLE001
        return False
    if await _safe_insert(gateway, "audit_events", row):
        return True
    # Una referencia inexistente (p. ej. request_id inventado por el cliente) viola la FK:
    # se conserva el evento sin la referencia y el valor original queda en metadatos.
    if row["request_id"] or row["dealer_id"]:
        row["metadata"] = {**row["metadata"], "referencia_no_resuelta": {"request_id": row["request_id"], "dealer_id": row["dealer_id"]}}
        row["request_id"] = None
        row["dealer_id"] = None
        return await _safe_insert(gateway, "audit_events", row)
    return False


def spawn_audit(coro: Any) -> None:
    """Ejecuta el registro sin bloquear la respuesta; conserva referencia hasta terminar."""
    try:
        task = asyncio.get_running_loop().create_task(coro)
    except RuntimeError:
        coro.close()
        return
    _AUDIT_TASKS.add(task)
    task.add_done_callback(_AUDIT_TASKS.discard)


def email_audit_payload(message: Any) -> dict[str, Any]:
    """Resumen auditable de un correo: encabezados y cuerpo de texto (sin adjuntos ni HTML)."""
    try:
        body = message.get_body(preferencelist=("plain",))
        text = body.get_content() if body is not None else ""
    except Exception:  # noqa: BLE001
        text = ""
    return {
        "from": str(message.get("From") or ""),
        "to": str(message.get("To") or ""),
        "subject": str(message.get("Subject") or ""),
        "message_id": str(message.get("Message-ID") or ""),
        "text": text,
    }


async def purge_expired_audit(gateway: Any) -> int | None:
    rpc = getattr(gateway, "rpc", None)
    if rpc is None:
        return None
    try:
        return int(await asyncio.wait_for(rpc("purge_expired_audit_events", payload={}), timeout=30.0) or 0)
    except Exception as exc:  # noqa: BLE001
        logger.warning("purge_expired_audit_events no disponible: %s", type(exc).__name__)
        return None


async def run_findings_detection(gateway: Any, window_hours: int = 24) -> int | None:
    """Ejecuta las reglas de hallazgos (migración 029). Devuelve None si no está disponible."""
    rpc = getattr(gateway, "rpc", None)
    if rpc is None:
        return None
    try:
        result = await asyncio.wait_for(rpc("audit_detect_findings", payload={"p_window_hours": window_hours}), timeout=30.0)
        return int(result or 0)
    except Exception as exc:  # noqa: BLE001
        logger.warning("audit_detect_findings no disponible: %s", type(exc).__name__)
        return None


async def log_conversation_turn(gateway: Any, payload: dict[str, Any]) -> bool:
    return await _safe_insert(gateway, "conversation_turn_logs", payload)


async def run_burned_detection(gateway: Any) -> int | None:
    """Invoca detect_burned_requests() (migración 026). Devuelve None si no está disponible."""
    rpc = getattr(gateway, "rpc", None)
    if rpc is None:
        return None
    try:
        result = await asyncio.wait_for(rpc("detect_burned_requests", payload={}), timeout=10.0)
        return int(result or 0)
    except Exception as exc:  # noqa: BLE001
        logger.warning("detect_burned_requests no disponible: %s", type(exc).__name__)
        return None
