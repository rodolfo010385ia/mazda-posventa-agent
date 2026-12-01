"""Bitácora persistente best-effort (migración 026) sin PII ni secretos.

Reglas:
- Ninguna función de este módulo lanza excepciones: un fallo al registrar nunca debe
  romper la operación del cliente ni del asesor.
- Todo texto libre pasa por `sanitize_text` (correos, teléfonos, VIN, tokens y llaves).
- Los destinatarios se guardan enmascarados; no se guardan mensajes de clientes.
"""

from __future__ import annotations

import asyncio
import logging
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
) -> bool:
    if channel not in ALLOWED_DELIVERY_CHANNELS or kind not in ALLOWED_DELIVERY_KINDS:
        return False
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
