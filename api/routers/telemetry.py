"""Telemetría interna de conversación (n8n → FastAPI → conversation_turn_logs).

Solo acepta el token interno (X-API-Key) y un esquema cerrado sin texto libre:
nunca se reciben mensajes del cliente, nombres, correos, teléfonos ni VIN.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from api.auth import ActorContext, get_gateway, require_authenticated_actor
from api.config import Settings, get_settings
from api.observability import current_correlation_id, log_conversation_turn
from api.supabase_client import SupabaseAPIError, SupabaseGateway

router = APIRouter(prefix="/telemetry", tags=["Telemetría interna"])

_CODE_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


class ConversationTurnTelemetry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correlation_id: str | None = Field(default=None, max_length=128)
    channel: Literal["web", "telegram", "api"]
    session_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    # Identificador de sesión/chat tal como lo conoce n8n; se reemplaza por HMAC y nunca se guarda.
    session_ref: str | None = Field(default=None, max_length=128, pattern=r"^[A-Za-z0-9_.:-]{1,128}$")
    n8n_execution_id: str | None = Field(default=None, max_length=64)
    request_id: UUID | None = None
    dealer_id: UUID | None = None
    intent: str | None = Field(default=None, max_length=64)
    outcome: str | None = Field(default=None, max_length=64)
    source: Literal["ia_agent_tools", "deterministic_guard", "backup_orchestrator"] | None = None
    fallback_used: bool = False
    safety_alert: bool = False
    llm_model: str | None = Field(default=None, max_length=80)
    llm_latency_ms: int | None = Field(default=None, ge=0, le=600000)
    llm_error_code: str | None = Field(default=None, max_length=64)
    guard_fields_discarded: int = Field(default=0, ge=0, le=50)
    guard_false_confirmation_rewritten: bool = False
    missing_fields_count: int = Field(default=0, ge=0, le=50)
    should_persist: bool | None = None

    @field_validator("correlation_id", "n8n_execution_id", "intent", "outcome", "llm_error_code")
    @classmethod
    def _codes_only(cls, value: str | None) -> str | None:
        # Códigos técnicos cortos: impide que llegue texto libre del cliente por estos campos.
        if value is None or value == "":
            return None
        if not _CODE_RE.match(value):
            raise ValueError("Solo se aceptan códigos técnicos (letras, números, _ . : -).")
        return value

    @field_validator("llm_model")
    @classmethod
    def _model_name(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if not re.fullmatch(r"[A-Za-z0-9_./:-]{1,80}", value):
            raise ValueError("Nombre de modelo no válido.")
        return value


class TelemetryAccepted(BaseModel):
    ok: bool = True
    logged: bool


@router.post(
    "/conversation-turns",
    response_model=TelemetryAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Registrar telemetría de un turno de conversación (uso interno de n8n)",
)
async def record_conversation_turn(
    body: ConversationTurnTelemetry,
    actor: ActorContext = Depends(require_authenticated_actor),
    gateway: SupabaseGateway = Depends(get_gateway),
    settings: Settings = Depends(get_settings),
) -> TelemetryAccepted:
    if actor.actor_type != "service":
        raise SupabaseAPIError(
            status.HTTP_403_FORBIDDEN,
            "SERVICE_TOKEN_REQUIRED",
            "La telemetría solo se acepta desde servicios internos con X-API-Key.",
        )
    payload = body.model_dump(mode="json")
    session_ref = payload.pop("session_ref", None)
    if session_ref and not payload.get("session_hash"):
        payload["session_hash"] = hash_session_ref(session_ref, settings.api_internal_token or "")
    payload["correlation_id"] = payload.get("correlation_id") or current_correlation_id()
    logged = await log_conversation_turn(gateway, payload)
    return TelemetryAccepted(logged=logged)


def hash_session_ref(session_ref: str, key: str) -> str:
    """HMAC-SHA256 con llave del servidor: permite agrupar turnos de una sesión sin poder revertirla."""
    return hmac.new(key.encode("utf-8"), session_ref.encode("utf-8"), hashlib.sha256).hexdigest()
