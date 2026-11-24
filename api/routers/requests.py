"""Endpoints de solicitudes borrador (/api/v1/requests) sobre el contrato V2.7."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from api.auth import ActorContext, enforce_dealer_isolation, get_gateway, require_authenticated_actor
from api.routers.branches import resolve_branch
from api.schemas import CreateDraftRequestPayload, DraftRequestResponse
from api.supabase_client import SupabaseAPIError, SupabaseGateway

router = APIRouter(prefix="/requests", tags=["Solicitudes"])


@router.post(
    "/draft",
    response_model=DraftRequestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una solicitud borrador V2.7 vía create_draft_service_request",
)
async def create_draft_request(
    body: CreateDraftRequestPayload,
    response: Response,
    actor: ActorContext = Depends(require_authenticated_actor),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> DraftRequestResponse:
    branch_ref = str(body.dealer_id) if body.dealer_id else (body.dealer_code or "").strip()
    if not branch_ref:
        raise SupabaseAPIError(
            422,
            "VALIDATION_ERROR",
            "Debe indicar dealer_id o dealer_code.",
        )

    branch = await resolve_branch(gateway, branch_ref)
    enforce_dealer_isolation(actor, UUID(str(branch["id"])))

    customer_payload: dict[str, Any] = {
        "first_name": body.customer.first_name.strip(),
        "phone": body.customer.phone.strip(),
    }
    if body.customer.last_name:
        customer_payload["last_name"] = body.customer.last_name.strip()
    if body.customer.email:
        customer_payload["email"] = body.customer.email.strip()

    vehicle_payload: dict[str, Any] = {
        "model": body.vehicle.model.strip(),
        "model_year": body.vehicle.model_year,
    }
    if body.vehicle.odometer_km is not None:
        vehicle_payload["odometer_km"] = body.vehicle.odometer_km

    rpc_payload: dict[str, Any] = {
        "idempotency_key": body.idempotency_key.strip(),
        "dealer_id": str(branch["id"]),
        "dealer_code": branch["code"],
        "channel": body.channel,
        "privacy_notice_accepted": body.privacy_notice_accepted,
        "privacy_notice_version": body.privacy_notice_version.strip(),
        "customer": customer_payload,
        "vehicle": vehicle_payload,
    }
    if body.correlation_id:
        rpc_payload["correlation_id"] = body.correlation_id.strip()
    if body.service_id:
        rpc_payload["service_id"] = str(body.service_id)
    if body.service_code:
        rpc_payload["service_code"] = body.service_code.strip().upper()
    if body.service_type:
        rpc_payload["service_type"] = body.service_type
    if body.message:
        rpc_payload["message"] = body.message.strip()

    result = await gateway.rpc("create_draft_service_request", payload={"p_payload": rpc_payload})
    if not isinstance(result, dict) or not result.get("request_id"):
        raise SupabaseAPIError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "DRAFT_CREATE_ERROR",
            "Respuesta inesperada al crear la solicitud borrador.",
        )

    is_replay = bool(result.get("idempotent_replay", False))
    response.status_code = status.HTTP_200_OK if is_replay else status.HTTP_201_CREATED
    return DraftRequestResponse(**result)
