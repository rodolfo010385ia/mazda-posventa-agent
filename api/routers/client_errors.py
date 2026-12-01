"""Errores de JavaScript reportados por el navegador (portal Web, Panel del Asesor, consola).

Endpoint público con esquema cerrado y límites de tamaño; el limitador por minuto de la API
aplica igual que al resto. Cada reporte queda en audit_events (componente web, dirección error)
y alimenta la regla CLIENT_JS_ERROR de la Consola de auditoría (migración 029).
"""

from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from api.auth import get_gateway
from api.observability import current_correlation_id, log_audit_event
from api.supabase_client import SupabaseGateway

router = APIRouter(prefix="/client-errors", tags=["Errores del navegador"])

PAGES = Literal["index.html", "chat.html", "auditoria.html", "otra"]


class ClientErrorReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: PAGES = "otra"
    kind: Literal["error", "unhandledrejection", "csp", "manual"] = "error"
    message: str = Field(..., min_length=1, max_length=500)
    source: str | None = Field(default=None, max_length=300)
    line: int | None = Field(default=None, ge=0, le=1_000_000)
    column: int | None = Field(default=None, ge=0, le=1_000_000)
    stack: str | None = Field(default=None, max_length=4000)
    url_path: str | None = Field(default=None, max_length=300)
    action: str | None = Field(default=None, max_length=120)
    reference: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.:-]{8,128}$")
    user_agent: str | None = Field(default=None, max_length=200)

    @field_validator("url_path", "source")
    @classmethod
    def _sin_query(cls, value: str | None) -> str | None:
        # Las URL pueden traer tokens de confirmación en la consulta: solo se guarda la ruta.
        if not value:
            return value
        return re.split(r"[?#]", value, maxsplit=1)[0]

    @field_validator("stack")
    @classmethod
    def _stack_sin_query(cls, value: str | None) -> str | None:
        if not value:
            return value
        return re.sub(r"\?[^\s):]*", "", value)


class ClientErrorAccepted(BaseModel):
    ok: bool = True
    reference: str


@router.post("", response_model=ClientErrorAccepted, status_code=status.HTTP_202_ACCEPTED,
             summary="Registrar un error de JavaScript del navegador")
async def report_client_error(body: ClientErrorReport, gateway: SupabaseGateway = Depends(get_gateway)) -> ClientErrorAccepted:
    reference = body.reference or current_correlation_id() or "sin-referencia"
    await log_audit_event(
        gateway,
        component="web",
        direction="error",
        level="error",
        operation=f"error JS: {body.page}",
        payload_in=body.model_dump(mode="json"),
        metadata={"tipo": body.kind},
        correlation_id=reference,
    )
    return ClientErrorAccepted(reference=reference)
