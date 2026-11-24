"""Endpoints de confirmación y consulta de citas (/api/v1/appointments)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from api.auth import ActorContext, enforce_dealer_isolation, get_gateway, require_authenticated_actor
from api.schemas import AppointmentResponse, CreateAppointmentRequest
from api.supabase_client import SupabaseAPIError, SupabaseGateway

router = APIRouter(prefix="/appointments", tags=["Citas"])


@router.post(
    "",
    response_model=AppointmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Confirmar una cita de forma atómica con aprobación humana y hold activo (V2.7)",
)
async def confirm_appointment(
    body: CreateAppointmentRequest,
    response: Response,
    actor: ActorContext = Depends(require_authenticated_actor),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> AppointmentResponse:
    hold_token = body.hold_token.strip()
    hold_rows = await gateway.rest_get(
        "slot_holds",
        params={"select": "id,slot_id,dealer_id,request_id", "hold_token": f"eq.{hold_token}", "limit": "1"},
    )
    if hold_rows:
        hold_row = hold_rows[0]
        enforce_dealer_isolation(actor, UUID(str(hold_row["dealer_id"])))
        if body.slot_id is not None and str(body.slot_id) != str(hold_row["slot_id"]):
            raise SupabaseAPIError(
                status.HTTP_409_CONFLICT,
                "AVAILABILITY_CONFLICT",
                "El slot_id indicado no coincide con el apartado temporal.",
            )
    else:
        sr_rows = await gateway.rest_get(
            "service_requests",
            params={"select": "id,dealer_id", "id": f"eq.{body.request_id}", "limit": "1"},
        )
        if sr_rows:
            enforce_dealer_isolation(actor, UUID(str(sr_rows[0]["dealer_id"])))

    rpc_result = await gateway.rpc(
        "confirm_appointment_from_slot",
        payload={
            "p_request_id": str(body.request_id),
            "p_approval_event_id": str(body.approval_event_id),
            "p_hold_token": hold_token,
            "p_idempotency_key": body.idempotency_key.strip(),
        },
    )
    if not isinstance(rpc_result, dict) or not rpc_result.get("appointment_id"):
        raise SupabaseAPIError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "APPOINTMENT_CONFIRM_ERROR",
            "Respuesta inesperada al confirmar la cita.",
        )

    appointment_id = rpc_result["appointment_id"]
    appt_rows = await gateway.rest_get(
        "appointments",
        params={
            "select": "id,request_id,slot_id,dealer_id,service_id,hold_id,status,confirmation_code,confirmed_at,cancelled_at,created_at",
            "id": f"eq.{appointment_id}",
            "limit": "1",
        },
    )
    if not appt_rows:
        raise SupabaseAPIError(status.HTTP_500_INTERNAL_SERVER_ERROR, "APPOINTMENT_FETCH_ERROR", "No se pudo recuperar la cita creada.")

    is_replay = bool(rpc_result.get("idempotent_replay", False))
    response.status_code = status.HTTP_200_OK if is_replay else status.HTTP_201_CREATED
    return AppointmentResponse(**appt_rows[0], idempotent_replay=is_replay)


@router.get(
    "/{appointment_id}",
    response_model=AppointmentResponse,
    summary="Consultar el estado de una cita según permisos de sucursal",
)
async def get_appointment(
    appointment_id: UUID,
    actor: ActorContext = Depends(require_authenticated_actor),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> AppointmentResponse:
    rows = await gateway.rest_get(
        "appointments",
        params={
            "select": "id,request_id,slot_id,dealer_id,service_id,hold_id,status,confirmation_code,confirmed_at,cancelled_at,created_at,service_requests(dealer_id)",
            "id": f"eq.{appointment_id}",
            "limit": "1",
        },
    )
    if not rows:
        raise SupabaseAPIError(status.HTTP_404_NOT_FOUND, "APPOINTMENT_NOT_FOUND", "Cita no encontrada.")

    row = rows[0]
    effective_dealer_id = row.get("dealer_id") or (row.get("service_requests") or {}).get("dealer_id")
    if not effective_dealer_id:
        raise SupabaseAPIError(status.HTTP_403_FORBIDDEN, "DEALER_SCOPE_UNKNOWN", "No se pudo verificar la sucursal de la cita.")

    enforce_dealer_isolation(actor, UUID(str(effective_dealer_id)))

    row.pop("service_requests", None)
    return AppointmentResponse(**row)
