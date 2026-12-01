"""Endpoints de disponibilidad por sucursal y apartados temporales (holds)."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
import logging
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Query, status

from api.auth import ActorContext, enforce_dealer_isolation, get_gateway, require_authenticated_actor
from api.email_service import (
    build_corrective_received_email,
    build_google_maps_url,
    build_preventive_confirmation_email,
    format_vehicle_plate,
    format_vehicle_summary,
    generate_confirmation_token,
    send_smtp_email_sync,
)
from api.observability import email_audit_payload, log_delivery, sanitize_text
from api.routers.branches import resolve_branch
from api.service_enablement import build_service_not_enabled_message, find_service_alternatives
from api.schemas import (
    AvailabilitySlotItem,
    BranchAvailabilityResponse,
    BranchSummary,
    CreateHoldRequest,
    ServiceAlternatives,
    HoldResponse,
    ReleaseHoldResponse,
)
from api.supabase_client import SupabaseAPIError, SupabaseGateway

router = APIRouter(tags=["Disponibilidad y Apartados"])
logger = logging.getLogger("api.routers.availability")


async def _dispatch_preventive_email_confirmation(
    gateway: SupabaseGateway,
    hold_row: dict[str, Any],
    ttl_minutes: int,
) -> tuple[bool, int | None, str | None]:
    """Genera token y envía correo de confirmación si el hold corresponde a mantenimiento preventivo."""
    req_id = hold_row.get("request_id")
    if not req_id:
        return False, None, None

    try:
        req_rows = await gateway.rest_get(
            "service_requests",
            params={
                "select": "id,request_number,service_type,is_safety_critical,dealer_id,service_id,customer_id,vehicle_id,customer_description",
                "id": f"eq.{req_id}",
                "limit": "1",
            },
        )
        if not req_rows:
            return False, None, None
        sr = req_rows[0]
        is_preventive_self_confirm = sr.get("service_type") == "preventive" and not bool(sr.get("is_safety_critical"))

        cust_rows = await gateway.rest_get(
            "customers",
            params={
                "select": "first_name,last_name,email",
                "id": f"eq.{sr['customer_id']}",
                "limit": "1",
            },
        )
        cust = cust_rows[0] if cust_rows else {}
        email_to = str(cust.get("email") or "").strip()
        if not email_to or "@" not in email_to or email_to.lower().endswith(".invalid"):
            return (True, ttl_minutes, "skipped") if is_preventive_self_confirm else (False, None, "skipped")

        conf_id = None
        raw_token = None
        if is_preventive_self_confirm:
            raw_token, token_hash = generate_confirmation_token()
            conf_rows = await gateway.rest_insert(
                "customer_email_confirmations",
                {
                    "request_id": str(sr["id"]),
                    "hold_id": str(hold_row["id"]),
                    "dealer_id": str(hold_row["dealer_id"]),
                    "email_to": email_to,
                    "token_hash": token_hash,
                    "expires_at": hold_row["expires_at"],
                    "delivery_status": "pending",
                },
            )
            conf_id = conf_rows[0]["id"] if conf_rows else None

        dealer_rows = await gateway.rest_get(
            "dealers",
            params={"select": "name,address,city,state,postal_code,timezone", "id": f"eq.{hold_row['dealer_id']}", "limit": "1"},
        )
        dealer = dealer_rows[0] if dealer_rows else {}
        veh: dict[str, Any] = {}
        if sr.get("vehicle_id"):
            veh_rows = await gateway.rest_get(
                "vehicles",
                params={"select": "make,model,model_year,vin_demo,plate_demo", "id": f"eq.{sr['vehicle_id']}", "limit": "1"},
            )
            if veh_rows:
                veh = veh_rows[0]
        veh_summary, veh_vin = format_vehicle_summary(veh)
        veh_plate = format_vehicle_plate(veh)
        maps_url = build_google_maps_url(
            address=dealer.get("address"),
            city=dealer.get("city"),
            state=dealer.get("state"),
            postal_code=dealer.get("postal_code"),
        )
        tz_name = str(dealer.get("timezone") or "America/Mexico_City")
        try:
            tz = ZoneInfo(tz_name)
        except ZoneInfoNotFoundError:
            tz = ZoneInfo("America/Mexico_City")

        slot_rows = await gateway.rest_get(
            "availability_slots",
            params={"select": "starts_at,ends_at", "id": f"eq.{hold_row['slot_id']}", "limit": "1"},
        )
        slot = slot_rows[0] if slot_rows else {}
        slot_date = "Fecha por confirmar"
        slot_time = "Horario apartado"
        if slot.get("starts_at"):
            start_local = datetime.fromisoformat(str(slot["starts_at"]).replace("Z", "+00:00")).astimezone(tz)
            slot_date = start_local.strftime("%Y-%m-%d")
            slot_time = start_local.strftime("%H:%M")

        exp_dt = datetime.fromisoformat(str(hold_row["expires_at"]).replace("Z", "+00:00")).astimezone(tz)
        exp_label = exp_dt.strftime("%H:%M hrs")

        svc_name = "Mantenimiento preventivo Mazda" if is_preventive_self_confirm else "Servicio General / Correctivo Mazda"
        svc_id = hold_row.get("service_id") or sr.get("service_id")
        if svc_id:
            svc_rows = await gateway.rest_get("services", params={"select": "name", "id": f"eq.{svc_id}", "limit": "1"})
            if svc_rows and svc_rows[0].get("name"):
                svc_name = str(svc_rows[0]["name"])

        customer_name = " ".join(p for p in [cust.get("first_name"), cust.get("last_name")] if p).strip() or "Cliente Mazda"
        dealer_addr = ", ".join(p for p in [dealer.get("address"), dealer.get("city"), dealer.get("state")] if p) or "Distribuidor autorizado"

        if is_preventive_self_confirm:
            base_public = (gateway.settings.api_public_url or gateway.settings.api_base_url).rstrip("/")
            confirm_url = f"{base_public}/api/v1/appointments/confirm-email?token={raw_token}"
            email_msg = build_preventive_confirmation_email(
                to_email=email_to,
                from_email=gateway.settings.smtp_from,
                customer_name=customer_name,
                request_number=str(sr.get("request_number") or req_id),
                dealer_name=str(dealer.get("name") or "Distribuidor Mazda"),
                dealer_address=dealer_addr,
                service_name=svc_name,
                slot_date=slot_date,
                slot_time=slot_time,
                expires_at_label=exp_label,
                confirm_url=confirm_url,
                vehicle_summary=veh_summary,
                vehicle_vin=veh_vin,
                vehicle_plate=veh_plate,
                google_maps_url=maps_url,
            )
            delivery_status, delivery_error = await asyncio.to_thread(send_smtp_email_sync, gateway.settings, email_msg)
            if conf_id:
                await gateway.rest_patch(
                    "customer_email_confirmations",
                    params={"id": f"eq.{conf_id}"},
                    payload={"delivery_status": delivery_status, "delivery_error": sanitize_text(delivery_error, 180) if delivery_error else None},
                )
            await log_delivery(
                gateway, channel="email", kind="preventive_confirmation", status=delivery_status,
                request_id=req_id, dealer_id=sr.get("dealer_id"), recipient=email_to,
                provider_ref=str(email_msg.get("Message-ID") or "") or None,
                error_code="SMTP_FAILED" if delivery_status == "failed" else None, error_message=delivery_error,
                audit_in=email_audit_payload(email_msg), audit_out={"status": delivery_status, "error": delivery_error},
            )
            return True, ttl_minutes, delivery_status

        corr_email_msg = build_corrective_received_email(
            to_email=email_to,
            from_email=gateway.settings.smtp_from,
            customer_name=customer_name,
            request_number=str(sr.get("request_number") or req_id),
            dealer_name=str(dealer.get("name") or "Distribuidor Mazda"),
            dealer_address=dealer_addr,
            service_name=svc_name,
            slot_date=slot_date,
            slot_time=slot_time,
            customer_description=str(sr.get("customer_description") or "").strip() or None,
            vehicle_summary=veh_summary,
            vehicle_vin=veh_vin,
            vehicle_plate=veh_plate,
            google_maps_url=maps_url,
        )
        delivery_status, corr_error = await asyncio.to_thread(send_smtp_email_sync, gateway.settings, corr_email_msg)
        await log_delivery(
            gateway, channel="email", kind="corrective_received", status=delivery_status,
            request_id=req_id, dealer_id=sr.get("dealer_id"), recipient=email_to,
            provider_ref=str(corr_email_msg.get("Message-ID") or "") or None,
            error_code="SMTP_FAILED" if delivery_status == "failed" else None, error_message=corr_error,
            audit_in=email_audit_payload(corr_email_msg), audit_out={"status": delivery_status, "error": corr_error},
        )
        return False, None, delivery_status
    except Exception as exc:
        logger.warning("No se pudo registrar/enviar correo de apartado: %s", type(exc).__name__)
        return False, None, "failed"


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

    # Un servicio deshabilitado en la agencia no debe ofrecerse: se informa explícitamente
    # (service_enabled=false) con la causa y alternativas reales, en vez de una lista vacía muda.
    service_notice_es: str | None = None
    service_alternatives: ServiceAlternatives | None = None
    if resolved_service is not None and not branch_service_enabled:
        alternatives = await find_service_alternatives(gateway, branch, resolved_service)
        service_notice_es = build_service_not_enabled_message(branch, resolved_service, alternatives)
        service_alternatives = ServiceAlternatives(**alternatives)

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
    min_bookable_utc = datetime.now(timezone.utc) + timedelta(minutes=30)

    slots: list[AvailabilitySlotItem] = []
    for row in rows:
        starts_raw = datetime.fromisoformat(str(row["starts_at"]).replace("Z", "+00:00"))
        if starts_raw.tzinfo is None:
            starts_raw = starts_raw.replace(tzinfo=timezone.utc)
        is_future_slot = starts_raw > min_bookable_utc
        is_bookable = bool(row["is_bookable"]) and branch_service_enabled and is_future_slot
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
        service_enabled=branch_service_enabled if resolved_service is not None else None,
        service_notice_es=service_notice_es,
        service_alternatives=service_alternatives,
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
        params={"select": "id,dealer_id,service_type,starts_at,ends_at", "id": f"eq.{body.slot_id}", "limit": "1"},
    )
    if not slot_rows:
        raise SupabaseAPIError(status.HTTP_404_NOT_FOUND, "SLOT_NOT_FOUND", "El horario solicitado no existe.")

    selected_slot = slot_rows[0]
    enforce_dealer_isolation(actor, UUID(str(selected_slot["dealer_id"])))

    if body.request_id is None:
        raise SupabaseAPIError(
            422,
            "VALIDATION_ERROR",
            "request_id es obligatorio para apartar horario.",
        )

    if selected_slot.get("starts_at"):
        slot_starts_utc = datetime.fromisoformat(str(selected_slot["starts_at"]).replace("Z", "+00:00"))
        if slot_starts_utc.tzinfo is None:
            slot_starts_utc = slot_starts_utc.replace(tzinfo=timezone.utc)
        if slot_starts_utc <= datetime.now(timezone.utc):
            raise SupabaseAPIError(
                status.HTTP_409_CONFLICT,
                "PAST_SLOT_NOT_ALLOWED",
                "El horario seleccionado ya pasó. Por favor elige una fecha u horario futuro.",
            )

    effective_slot_id = str(body.slot_id)
    effective_service_id = str(body.service_id) if body.service_id else None

    sr_rows = await gateway.rest_get(
        "service_requests",
        params={"select": "id,dealer_id,service_type,service_id", "id": f"eq.{body.request_id}", "limit": "1"},
    )
    if sr_rows:
        sr = sr_rows[0]
        if not effective_service_id and sr.get("service_id"):
            effective_service_id = str(sr["service_id"])
        req_stype = sr.get("service_type")
        slot_stype = selected_slot.get("service_type")
        if req_stype and slot_stype and req_stype != slot_stype and selected_slot.get("starts_at"):
            sibling_rows = await gateway.rest_get(
                "availability_slots",
                params={
                    "select": "id,capacity,reserved_count,held_count,is_active",
                    "dealer_id": f"eq.{selected_slot['dealer_id']}",
                    "starts_at": f"eq.{selected_slot['starts_at']}",
                    "service_type": f"eq.{req_stype}",
                    "is_active": "eq.true",
                    "limit": "1",
                },
            )
            if sibling_rows:
                effective_slot_id = str(sibling_rows[0]["id"])

    hold_id = await gateway.rpc(
        "create_slot_hold",
        payload={
            "p_slot_id": effective_slot_id,
            "p_channel": body.channel,
            "p_hold_token": body.hold_token.strip(),
            "p_service_id": effective_service_id,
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
    req_email_conf, conf_window, delivery_status = await _dispatch_preventive_email_confirmation(
        gateway,
        row,
        body.ttl_minutes,
    )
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
        requires_customer_email_confirmation=req_email_conf,
        confirmation_window_minutes=conf_window,
        email_delivery_status=delivery_status,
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
