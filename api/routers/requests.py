"""Endpoints de solicitudes borrador (/api/v1/requests) sobre el contrato V2.7."""

from __future__ import annotations

import json
import re
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Response, status

from api.auth import ActorContext, enforce_dealer_isolation, get_gateway, require_authenticated_actor
from api.booking_requirements import missing_booking_fields, missing_fields_message
from api.config import Settings, get_settings
from api.routers.branches import resolve_branch
from api.schemas import CreateDraftRequestPayload, DraftRequestResponse, RequestReplayPayload, VinCheckResponse
from api.service_enablement import raise_if_service_not_enabled
from api.supabase_client import SupabaseAPIError, SupabaseGateway

router = APIRouter(prefix="/requests", tags=["Solicitudes"])

_VIN_PATTERN = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")
_VIN_ALNUM_PATTERN = re.compile(r"^[A-Z0-9]{17}$")


async def require_replay_service(
    x_api_key: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> None:
    actor = None
    if x_api_key:
        actor = await require_authenticated_actor(
            authorization=None, x_api_key=x_api_key, settings=settings, gateway=gateway,
        )
    if actor is None or actor.actor_type != "service":
        raise SupabaseAPIError(
            status.HTTP_403_FORBIDDEN,
            "REPLAY_LOOKUP_FORBIDDEN",
            "La consulta de replay solo está disponible para servicios internos.",
        )


@router.post(
    "/replay",
    summary="Consultar estado de una solicitud por su clave idempotente",
    dependencies=[Depends(require_replay_service)],
)
async def lookup_request_replay(
    body: RequestReplayPayload,
    gateway: SupabaseGateway = Depends(get_gateway),
) -> dict[str, Any]:
    rows = await gateway.rest_get("service_requests", params={
        "select": "id,request_number,status,is_safety_critical",
        "idempotency_key": f"eq.{body.idempotency_key}",
        "limit": "1",
    })
    if not rows:
        return {"found": False}
    row = rows[0]
    confirmed = False
    if row["status"] == "confirmed":
        appointments = await gateway.rest_get("appointments", params={
            "select": "id", "request_id": f"eq.{row['id']}", "status": "eq.confirmed", "limit": "1",
        })
        confirmed = bool(appointments)
    return {
        "found": True,
        "request_id": row["id"],
        "request_number": row["request_number"],
        "status": row["status"],
        "appointment_confirmed": confirmed,
        "safety_alert": row.get("is_safety_critical") is True,
    }


def _normalize_and_validate_vin(raw_vin: str) -> str:
    vin = raw_vin.strip().upper()
    if not _VIN_ALNUM_PATTERN.match(vin):
        raise SupabaseAPIError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "VALIDATION_ERROR",
            "El VIN debe tener exactamente 17 caracteres alfanuméricos.",
        )
    return vin


@router.get(
    "/check-vin/{vin}",
    response_model=VinCheckResponse,
    summary="Verificar si un VIN tiene una cita confirmada o apartado activo vigente",
)
async def check_vin_active_booking(
    vin: str,
    gateway: SupabaseGateway = Depends(get_gateway),
) -> VinCheckResponse:
    vin_norm = _normalize_and_validate_vin(vin)
    rpc_res = await gateway.rpc("check_active_booking_by_vin", payload={"p_vin": vin_norm, "p_exclude_request_id": None})
    if not isinstance(rpc_res, dict) or not rpc_res.get("has_active_booking"):
        return VinCheckResponse(vin=vin_norm, has_active_booking=False)

    req_num = rpc_res.get("request_number")
    dealer_name = rpc_res.get("dealer_name") or rpc_res.get("dealer_code") or "el distribuidor"
    msg = (
        f"Este VIN ({vin_norm}) ya cuenta con una solicitud/cita activa ({req_num}) en {dealer_name}. "
        "Si deseas cambiar el horario, utiliza la opción de reagendar con tu folio y correo."
    )
    return VinCheckResponse(
        vin=vin_norm,
        has_active_booking=True,
        booking_type=rpc_res.get("booking_type"),
        request_id=rpc_res.get("request_id"),
        request_number=req_num,
        status=rpc_res.get("status"),
        confirmation_code=rpc_res.get("confirmation_code"),
        dealer_code=rpc_res.get("dealer_code"),
        dealer_name=rpc_res.get("dealer_name"),
        starts_at=rpc_res.get("starts_at"),
        expires_at=rpc_res.get("expires_at"),
        message_es=msg,
    )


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
    # Misma lista de datos obligatorios para todos los canales (formulario, chat, Telegram o uno nuevo).
    missing = missing_booking_fields(body)
    if missing:
        raise SupabaseAPIError(
            422,
            "MISSING_REQUIRED_FIELDS",
            missing_fields_message(missing),
            json.dumps(missing),
        )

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
        "last_name": body.customer.last_name.strip(),
        "phone": body.customer.phone.strip(),
    }
    if body.customer.email:
        customer_payload["email"] = body.customer.email.strip()

    vehicle_payload: dict[str, Any] = {
        "model": body.vehicle.model.strip(),
        "model_year": body.vehicle.model_year,
    }
    if body.vehicle.odometer_km is not None:
        vehicle_payload["odometer_km"] = body.vehicle.odometer_km

    # El mismo borrador debe poder llegar a la validación de hash de la RPC (replay idempotente).
    existing = await gateway.rest_get("service_requests", params={
        "select": "id", "idempotency_key": f"eq.{body.idempotency_key.strip()}",
        "dealer_id": f"eq.{branch['id']}", "limit": "1",
    })

    # Servicio ↔ agencia antes del VIN y de la RPC: un servicio deshabilitado responde
    # 409 SERVICE_NOT_ENABLED con alternativas. El replay de un folio ya creado no se revalida.
    if not existing:
        await raise_if_service_not_enabled(
            gateway,
            branch,
            service_id=str(body.service_id) if body.service_id else None,
            service_code=body.service_code,
        )

    raw_vin = (body.vehicle.vin or body.vehicle.vin_demo or "").strip()
    if raw_vin:
        vin_norm = _normalize_and_validate_vin(raw_vin)
        # Solo excluimos su propio folio; otra clave conserva el bloqueo por VIN.
        vin_check = await gateway.rpc(
            "check_active_booking_by_vin",
            payload={"p_vin": vin_norm, "p_exclude_request_id": existing[0]["id"] if existing else None},
        )
        if isinstance(vin_check, dict) and vin_check.get("has_active_booking"):
            req_num = vin_check.get("request_number") or "activa"
            dealer_name = vin_check.get("dealer_name") or vin_check.get("dealer_code") or "el distribuidor"
            raise SupabaseAPIError(
                status.HTTP_409_CONFLICT,
                "VIN_ACTIVE_BOOKING",
                f"El vehículo con VIN {vin_norm} ya tiene una cita o apartado activo (folio {req_num} en {dealer_name}). Si necesitas cambiar el horario, solicita reagendar con tu folio.",
            )
        vehicle_payload["vin_demo"] = vin_norm

    raw_plate = (body.vehicle.plate or body.vehicle.plate_demo or "").strip()
    if raw_plate:
        vehicle_payload["plate_demo"] = raw_plate.upper()[:24]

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
    if body.is_safety_critical:
        # Solo se envía cuando es verdadero para no alterar el hash de idempotencia de solicitudes ordinarias.
        rpc_payload["is_safety_critical"] = True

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
