"""Endpoints de confirmación y consulta de citas (/api/v1/appointments)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status

from api.auth import ActorContext, enforce_dealer_isolation, get_gateway, require_authenticated_actor
from api.schemas import AppointmentResponse, CreateAppointmentRequest
from api.supabase_client import SupabaseAPIError, SupabaseGateway

router = APIRouter(prefix="/appointments", tags=["Citas"])


@router.post(
    "",
    response_model=AppointmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Confirmar una cita de forma atómica a partir de un horario o apartado",
)
async def confirm_appointment(
    body: CreateAppointmentRequest,
    actor: ActorContext = Depends(require_authenticated_actor),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> AppointmentResponse:
    slot_rows = await gateway.rest_get(
        "availability_slots",
        params={"select": "id,dealer_id", "id": f"eq.{body.slot_id}", "limit": "1"},
    )
    if not slot_rows:
        raise SupabaseAPIError(status.HTTP_404_NOT_FOUND, "SLOT_NOT_FOUND", "El horario no existe.")

    enforce_dealer_isolation(actor, UUID(str(slot_rows[0]["dealer_id"])))

    appointment_id = await gateway.rpc(
        "confirm_appointment_from_slot",
        payload={
            "p_request_id": str(body.request_id),
            "p_slot_id": str(body.slot_id),
            "p_confirmation_code": body.confirmation_code.strip(),
            "p_service_id": str(body.service_id) if body.service_id else None,
            "p_hold_token": body.hold_token.strip() if body.hold_token else None,
        },
    )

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
    return AppointmentResponse(**appt_rows[0])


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
