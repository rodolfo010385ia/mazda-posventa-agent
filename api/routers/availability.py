"""Endpoints de disponibilidad por sucursal y apartados temporales (holds)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Query, status

from api.auth import ActorContext, enforce_dealer_isolation, get_gateway, require_authenticated_actor
from api.routers.branches import resolve_branch
from api.schemas import (
    AvailabilitySlotItem,
    BranchAvailabilityResponse,
    BranchSummary,
    CreateHoldRequest,
    HoldResponse,
    ReleaseHoldResponse,
)
from api.supabase_client import SupabaseAPIError, SupabaseGateway

router = APIRouter(tags=["Disponibilidad y Apartados"])


@router.get(
    "/branches/{branch_id}/availability",
    response_model=BranchAvailabilityResponse,
    summary="Consultar disponibilidad de horarios por sucursal",
)
async def get_branch_availability(
    branch_id: str,
    target_date: date | None = Query(default=None, alias="date"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    service_id: UUID | None = Query(default=None),
    service_code: str | None = Query(default=None, min_length=2, max_length=64),
    service_type: Literal["preventive", "corrective"] | None = Query(default=None),
    timezone_name: str | None = Query(default=None, alias="timezone"),
    only_bookable: bool = Query(default=False),
    limit: int = Query(default=200, ge=1, le=500),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> BranchAvailabilityResponse:
    if date_from and date_to and date_to < date_from:
        raise SupabaseAPIError(
            422,
            "INVALID_DATE_RANGE",
            "date_to debe ser mayor o igual a date_from.",
        )

    target_tz: ZoneInfo | None = None
    if timezone_name:
        try:
            target_tz = ZoneInfo(timezone_name.strip())
        except ZoneInfoNotFoundError as exc:
            raise SupabaseAPIError(
                422,
                "INVALID_TIMEZONE",
                f"Zona horaria inválida: {timezone_name}",
            ) from exc

    branch = await resolve_branch(gateway, branch_id)
    resolved_service: dict[str, Any] | None = None
    branch_service_enabled = True

    if service_id or service_code:
        svc_params: dict[str, str] = {
            "select": "id,code,name,service_category,is_active",
            "limit": "1",
        }
        if service_id:
            svc_params["id"] = f"eq.{service_id}"
        else:
            svc_params["code"] = f"eq.{service_code.strip().upper()}"
        svc_rows = await gateway.rest_get("services", params=svc_params)
        if not svc_rows:
            raise SupabaseAPIError(status.HTTP_404_NOT_FOUND, "SERVICE_NOT_FOUND", "Servicio no encontrado.")
        resolved_service = svc_rows[0]

        if service_type and resolved_service["service_category"] != service_type:
            raise SupabaseAPIError(
                422,
                "SERVICE_TYPE_MISMATCH",
                "El servicio solicitado no corresponde al service_type indicado.",
            )

        ds_rows = await gateway.rest_get(
            "dealer_services",
            params={
                "select": "is_active",
                "dealer_id": f"eq.{branch['id']}",
                "service_id": f"eq.{resolved_service['id']}",
                "limit": "1",
            },
        )
        branch_service_enabled = bool(ds_rows and ds_rows[0].get("is_active") and resolved_service.get("is_active"))

    params: list[tuple[str, str]] = [
        (
            "select",
            "slot_id,dealer_id,dealer_code,dealer_name,dealer_timezone,service_type,service_id,"
            "service_code,service_name,starts_at,ends_at,local_date,local_starts_at,local_ends_at,"
            "capacity,reserved_count,held_count,available_capacity,slot_is_active,exception_is_closed,"
            "exception_reason,is_bookable",
        ),
        ("dealer_id", f"eq.{branch['id']}"),
        ("order", "starts_at.asc"),
        ("limit", str(limit)),
    ]

    if target_date:
        params.append(("local_date", f"eq.{target_date.isoformat()}"))
    else:
        if date_from:
            params.append(("local_date", f"gte.{date_from.isoformat()}"))
        if date_to:
            params.append(("local_date", f"lte.{date_to.isoformat()}"))

    effective_service_type = resolved_service["service_category"] if resolved_service else service_type
    if effective_service_type:
        params.append(("service_type", f"eq.{effective_service_type}"))

    if only_bookable:
        params.append(("is_bookable", "eq.true"))

    rows = await gateway.rest_get("v_branch_availability", params=params)

    slots: list[AvailabilitySlotItem] = []
    for row in rows:
        is_bookable = bool(row["is_bookable"]) and branch_service_enabled
        if only_bookable and not is_bookable:
            continue

        req_date = None
        req_start = None
        req_end = None
        if target_tz is not None:
            starts_dt = datetime.fromisoformat(str(row["starts_at"]).replace("Z", "+00:00")).astimezone(target_tz)
            ends_dt = datetime.fromisoformat(str(row["ends_at"]).replace("Z", "+00:00")).astimezone(target_tz)
            req_date = starts_dt.date()
            req_start = starts_dt.time().replace(tzinfo=None)
            req_end = ends_dt.time().replace(tzinfo=None)

        slots.append(
            AvailabilitySlotItem(
                slot_id=row["slot_id"],
                dealer_id=row["dealer_id"],
                dealer_code=row["dealer_code"],
                dealer_name=row["dealer_name"],
                dealer_timezone=row["dealer_timezone"],
                service_type=row["service_type"],
                service_id=row.get("service_id") or (resolved_service["id"] if resolved_service else None),
                service_code=row.get("service_code") or (resolved_service["code"] if resolved_service else None),
                service_name=row.get("service_name") or (resolved_service["name"] if resolved_service else None),
                starts_at=row["starts_at"],
                ends_at=row["ends_at"],
                local_date=row["local_date"],
                local_starts_at=row["local_starts_at"],
                local_ends_at=row["local_ends_at"],
                requested_timezone=timezone_name.strip() if timezone_name else None,
                requested_local_date=req_date,
                requested_local_starts_at=req_start,
                requested_local_ends_at=req_end,
                capacity=row["capacity"],
                reserved_count=row["reserved_count"],
                held_count=row["held_count"],
                available_capacity=row["available_capacity"],
                slot_is_active=row["slot_is_active"],
                exception_is_closed=row["exception_is_closed"],
                exception_reason=row.get("exception_reason"),
                is_bookable=is_bookable,
            )
        )

    return BranchAvailabilityResponse(
        branch=BranchSummary(**branch),
        total_slots=len(slots),
        slots=slots,
    )


@router.post(
    "/availability/holds",
    response_model=HoldResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Crear un apartado temporal de horario (hold)",
)
async def create_availability_hold(
    body: CreateHoldRequest,
    actor: ActorContext = Depends(require_authenticated_actor),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> HoldResponse:
    slot_rows = await gateway.rest_get(
        "availability_slots",
        params={"select": "id,dealer_id", "id": f"eq.{body.slot_id}", "limit": "1"},
    )
    if not slot_rows:
        raise SupabaseAPIError(status.HTTP_404_NOT_FOUND, "SLOT_NOT_FOUND", "El horario solicitado no existe.")

    enforce_dealer_isolation(actor, UUID(str(slot_rows[0]["dealer_id"])))

    if body.request_id is None:
        raise SupabaseAPIError(
            422,
            "VALIDATION_ERROR",
            "request_id es obligatorio para apartar horario.",
        )

    hold_id = await gateway.rpc(
        "create_slot_hold",
        payload={
            "p_slot_id": str(body.slot_id),
            "p_channel": body.channel,
            "p_hold_token": body.hold_token.strip(),
            "p_service_id": str(body.service_id) if body.service_id else None,
            "p_request_id": str(body.request_id) if body.request_id else None,
            "p_ttl_minutes": body.ttl_minutes,
        },
    )

    hold_rows = await gateway.rest_get(
        "slot_holds",
        params={
            "select": "id,slot_id,dealer_id,service_id,request_id,channel,hold_token,status,expires_at,released_at,converted_at,created_at",
            "id": f"eq.{hold_id}",
            "limit": "1",
        },
    )
    if not hold_rows:
        raise SupabaseAPIError(status.HTTP_500_INTERNAL_SERVER_ERROR, "HOLD_FETCH_ERROR", "No se pudo recuperar el hold creado.")

    row = hold_rows[0]
    return HoldResponse(
        hold_id=row["id"],
        slot_id=row["slot_id"],
        dealer_id=row["dealer_id"],
        service_id=row.get("service_id"),
        request_id=row.get("request_id"),
        channel=row["channel"],
        hold_token=row["hold_token"],
        status=row["status"],
        expires_at=row["expires_at"],
        released_at=row.get("released_at"),
        converted_at=row.get("converted_at"),
        created_at=row["created_at"],
    )


@router.delete(
    "/availability/holds/{hold_id}",
    response_model=ReleaseHoldResponse,
    summary="Liberar un apartado temporal de horario",
)
async def release_availability_hold(
    hold_id: str,
    actor: ActorContext = Depends(require_authenticated_actor),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> ReleaseHoldResponse:
    cleaned = hold_id.strip()
    try:
        parsed_uuid = UUID(cleaned)
        filter_key = ("id", f"eq.{parsed_uuid}")
    except ValueError:
        filter_key = ("hold_token", f"eq.{cleaned}")

    hold_rows = await gateway.rest_get(
        "slot_holds",
        params={
            "select": "id,dealer_id,hold_token,status",
            filter_key[0]: filter_key[1],
            "limit": "1",
        },
    )
    if not hold_rows:
        raise SupabaseAPIError(status.HTTP_404_NOT_FOUND, "HOLD_NOT_FOUND", "Apartado temporal no encontrado.")

    hold_row = hold_rows[0]
    enforce_dealer_isolation(actor, UUID(str(hold_row["dealer_id"])))

    released = await gateway.rpc(
        "release_slot_hold",
        payload={"p_hold_token": hold_row["hold_token"]},
    )
    updated_rows = await gateway.rest_get(
        "slot_holds",
        params={"select": "id,hold_token,status", "id": f"eq.{hold_row['id']}", "limit": "1"},
    )
    current = updated_rows[0] if updated_rows else hold_row
    return ReleaseHoldResponse(
        released=bool(released),
        hold_id=current["id"],
        hold_token=current["hold_token"],
        status=current["status"],
    )
