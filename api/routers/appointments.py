"""Endpoints de confirmación y consulta de citas (/api/v1/appointments)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
import html
import logging
import re
import secrets
from typing import Any
from urllib.parse import parse_qs
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse

from api.auth import ActorContext, enforce_dealer_isolation, get_gateway, require_authenticated_actor
from api.observability import email_audit_payload, log_delivery, log_error_event, sanitize_text
from api.config import get_settings
from api.email_service import (
    build_advisor_resolution_email,
    build_google_maps_url,
    build_preventive_confirmation_email,
    build_support_footer_html,
    format_vehicle_plate,
    format_vehicle_summary,
    generate_confirmation_token,
    hash_confirmation_token,
    send_smtp_email_sync,
)
from api.schemas import (
    AppointmentResponse,
    CreateAppointmentRequest,
    RescheduleAppointmentRequest,
    RescheduleAppointmentResponse,
)
from api.supabase_client import SupabaseAPIError, SupabaseGateway

router = APIRouter(prefix="/appointments", tags=["Citas"])
logger = logging.getLogger("api.appointments")


def _render_email_confirmation_page(
    *,
    title: str,
    badge: str,
    tone: str,
    summary_html: str,
    action_form_token: str | None = None,
) -> HTMLResponse:
    esc = html.escape
    colors = {
        "pending": ("#1e3a5f", "#edf2f8"),
        "confirmed": ("#065f46", "#ecfdf3"),
        "expired": ("#991b1b", "#fef2f2"),
    }.get(tone, ("#14181f", "#f8fafc"))

    form_html = ""
    if action_form_token:
        form_html = (
            '<form method="POST" action="/api/v1/appointments/confirm-email" style="margin-top:20px;">'
            f'<input type="hidden" name="token" value="{esc(action_form_token)}">'
            '<button type="submit" style="width:100%;background:#9e1b32;color:#ffffff;border:none;'
            'border-radius:8px;padding:13px 20px;font-size:15px;font-weight:700;cursor:pointer;">'
            'Confirmar mi cita definitivamente'
            "</button></form>"
        )

    page = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Mazda Posventa · Confirmación de Cita</title>
</head>
<body style="margin:0;padding:24px;background:#f4f5f7;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;color:#1c222b;">
  <main style="max-width:540px;margin:28px auto;background:#ffffff;border:1px solid #d8dde6;border-radius:12px;overflow:hidden;box-shadow:0 12px 32px rgba(20,24,31,0.08);">
    <header style="background:#14181f;color:#ffffff;padding:18px 22px;border-bottom:3px solid #9e1b32;">
      <div style="font-size:11px;letter-spacing:0.15em;color:#cbd5e1;font-weight:700;">MAZDA POSVENTA</div>
      <h1 style="margin:4px 0 0;font-size:18px;font-weight:600;">{esc(title)}</h1>
    </header>
    <div style="padding:22px;">
      <span style="display:inline-block;padding:4px 10px;border-radius:999px;font-size:12px;font-weight:700;color:{colors[0]};background:{colors[1]};margin-bottom:14px;">
        {esc(badge)}
      </span>
      <div style="font-size:14px;line-height:1.6;">{summary_html}</div>
      {form_html}
      {build_support_footer_html()}
    </div>
  </main>
</body>
</html>"""
    return HTMLResponse(content=page)


@router.get(
    "/confirm-email",
    response_class=HTMLResponse,
    summary="Pantalla de revisión previa al clic de confirmación por correo (anti-prefetch)",
)
async def preview_email_confirmation(
    token: str = Query(..., min_length=16, max_length=256),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> HTMLResponse:
    token_hash = hash_confirmation_token(token)
    rows = await gateway.rest_get(
        "customer_email_confirmations",
        params={
            "select": "id,request_id,hold_id,dealer_id,email_to,expires_at,confirmed_at,appointment_id",
            "token_hash": f"eq.{token_hash}",
            "limit": "1",
        },
    )
    if not rows:
        return HTMLResponse(
            content=_render_email_confirmation_page(
                title="Enlace no válido",
                badge="Token desconocido",
                tone="expired",
                summary_html="<p>El enlace de confirmación no existe o ya no es válido. Por favor genera una nueva solicitud desde el portal o asistente.</p>",
            ).body,
            status_code=404,
        )

    conf = rows[0]
    if conf.get("confirmed_at") and conf.get("appointment_id"):
        appt_rows = await gateway.rest_get(
            "appointments",
            params={"select": "confirmation_code,confirmed_at", "id": f"eq.{conf['appointment_id']}", "limit": "1"},
        )
        code = html.escape(str((appt_rows[0] if appt_rows else {}).get("confirmation_code") or "CONFIRMADA"))
        return _render_email_confirmation_page(
            title="Tu cita ya estaba confirmada",
            badge="Cita confirmada",
            tone="confirmed",
            summary_html=f"<p>Esta cita preventiva ya fue confirmada anteriormente.</p><p><strong>Código de confirmación:</strong> {code}</p>",
        )

    hold_rows = await gateway.rest_get(
        "slot_holds",
        params={"select": "id,slot_id,service_id,status,expires_at", "id": f"eq.{conf['hold_id']}", "limit": "1"},
    )
    hold = hold_rows[0] if hold_rows else {}
    exp_iso = str(hold.get("expires_at") or conf["expires_at"])
    exp_dt = datetime.fromisoformat(exp_iso.replace("Z", "+00:00"))
    now_dt = datetime.now(exp_dt.tzinfo)
    if hold.get("status") != "active" or exp_dt <= now_dt:
        return HTMLResponse(
            content=_render_email_confirmation_page(
                title="Plazo de confirmación vencido",
                badge="Tiempo agotado (1 hora)",
                tone="expired",
                summary_html="<p>El plazo límite de <strong>1 hora</strong> para confirmar tu cita venció y el horario fue liberado automáticamente. Por favor vuelve a generar tu cita en el portal o asistente.</p>",
            ).body,
            status_code=410,
        )

    sr_rows = await gateway.rest_get(
        "service_requests",
        params={"select": "request_number,service_id,vehicle_id", "id": f"eq.{conf['request_id']}", "limit": "1"},
    )
    sr = sr_rows[0] if sr_rows else {}
    dealer_rows = await gateway.rest_get(
        "dealers",
        params={"select": "name,address,city,state,postal_code,timezone", "id": f"eq.{conf['dealer_id']}", "limit": "1"},
    )
    dealer = dealer_rows[0] if dealer_rows else {}
    veh_preview: dict[str, Any] = {}
    if sr.get("vehicle_id"):
        vp_rows = await gateway.rest_get(
            "vehicles",
            params={"select": "make,model,model_year,vin_demo,plate_demo", "id": f"eq.{sr['vehicle_id']}", "limit": "1"},
        )
        if vp_rows:
            veh_preview = vp_rows[0]
    vp_summary, vp_vin = format_vehicle_summary(veh_preview)
    vp_plate = format_vehicle_plate(veh_preview)
    vp_maps_url = build_google_maps_url(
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
        params={"select": "starts_at,ends_at", "id": f"eq.{hold['slot_id']}", "limit": "1"},
    )
    slot_txt = "Horario seleccionado"
    if slot_rows and slot_rows[0].get("starts_at"):
        st = datetime.fromisoformat(str(slot_rows[0]["starts_at"]).replace("Z", "+00:00")).astimezone(tz)
        slot_txt = st.strftime("%Y-%m-%d · %H:%M hrs")

    svc_name = "Mantenimiento preventivo Mazda"
    svc_id = hold.get("service_id") or sr.get("service_id")
    if svc_id:
        svc_rows = await gateway.rest_get("services", params={"select": "name", "id": f"eq.{svc_id}", "limit": "1"})
        if svc_rows and svc_rows[0].get("name"):
            svc_name = str(svc_rows[0]["name"])

    esc = html.escape
    exp_local = exp_dt.astimezone(tz).strftime("%H:%M hrs")
    veh_lines = ""
    if vp_summary:
        veh_lines += f"<strong>Vehículo:</strong> {esc(vp_summary)}<br>"
    if vp_vin:
        veh_lines += f"<strong>VIN:</strong> <code>{esc(vp_vin)}</code><br>"
    if vp_plate:
        veh_lines += f"<strong>Placa:</strong> <code>{esc(vp_plate)}</code><br>"
    maps_line = (
        f"<a href='{esc(vp_maps_url)}' target='_blank' rel='noopener noreferrer' style='color:#9e1b32;font-weight:600;'>"
        "📍 Ver ubicación y cómo llegar en Google Maps →</a><br>"
        if vp_maps_url
        else ""
    )
    summary_html = (
        f"<p><strong>Folio:</strong> {esc(str(sr.get('request_number') or ''))}<br>"
        f"{veh_lines}"
        f"<strong>Distribuidor:</strong> {esc(str(dealer.get('name') or ''))}<br>"
        f"{maps_line}"
        f"<strong>Servicio:</strong> {esc(svc_name)}<br>"
        f"<strong>Fecha y horario:</strong> {esc(slot_txt)}</p>"
        f"<p style='background:#fffbeb;border:1px solid #d97706;border-radius:8px;padding:10px 12px;color:#78350f;font-size:13px;'>"
        f"Pulsa el botón antes de las <strong>{esc(exp_local)}</strong> (ventana de 1 hora) para bloquear definitivamente tu horario."
        "</p>"
    )
    return _render_email_confirmation_page(
        title="Confirma tu cita preventiva",
        badge="Pendiente de confirmar (1 hora)",
        tone="pending",
        summary_html=summary_html,
        action_form_token=token,
    )


@router.post(
    "/confirm-email",
    summary="Confirmar cita de mantenimiento preventivo mediante token de correo (sin asesor)",
)
async def submit_email_confirmation(
    request: Request,
    gateway: SupabaseGateway = Depends(get_gateway),
) -> Response:
    content_type = (request.headers.get("content-type") or "").lower()
    raw_token = ""
    if "application/json" in content_type:
        body_json = await request.json()
        if isinstance(body_json, dict):
            raw_token = str(body_json.get("token") or "").strip()
    else:
        raw_bytes = await request.body()
        parsed_form = parse_qs(raw_bytes.decode("utf-8", errors="ignore"))
        raw_token = str((parsed_form.get("token") or [""])[0]).strip()

    wants_html = "text/html" in (request.headers.get("accept") or "").lower() or "application/x-www-form-urlencoded" in content_type
    if len(raw_token) < 16:
        if wants_html:
            return HTMLResponse(
                content=_render_email_confirmation_page(
                    title="Token inválido",
                    badge="Error de validación",
                    tone="expired",
                    summary_html="<p>Falta un token de confirmación válido.</p>",
                ).body,
                status_code=422,
            )
        raise SupabaseAPIError(422, "VALIDATION_ERROR", "Token de confirmación inválido.")

    token_hash = hash_confirmation_token(raw_token)
    try:
        rpc_result: Any = await gateway.rpc(
            "confirm_preventive_appointment_by_token",
            payload={"p_token_hash": token_hash, "p_idempotency_key": None},
        )
    except SupabaseAPIError as exc:
        if wants_html:
            msg = exc.detail.get("message") if isinstance(exc.detail, dict) else "No fue posible confirmar la cita."
            return HTMLResponse(
                content=_render_email_confirmation_page(
                    title="No fue posible confirmar tu cita",
                    badge="Espacio liberado o no vigente",
                    tone="expired",
                    summary_html=f"<p>{html.escape(str(msg))}</p>",
                ).body,
                status_code=exc.status_code,
            )
        raise

    if wants_html:
        conf_code = html.escape(str(rpc_result.get("confirmation_code") or ""))
        return _render_email_confirmation_page(
            title="¡Tu cita está confirmada!",
            badge="Horario bloqueado y confirmado",
            tone="confirmed",
            summary_html=(
                "<p>Confirmamos tu cita de mantenimiento preventivo y bloqueamos tu horario en agenda.</p>"
                f"<p><strong>Código de confirmación:</strong> {conf_code}</p>"
                "<p style='font-size:13px;color:#556070;'>Puedes cerrar esta ventana. Te esperamos en el distribuidor seleccionado.</p>"
            ),
        )

    return JSONResponse(status_code=200, content=rpc_result)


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
    if not is_replay:
        await _notify_customer_appointment_confirmed_by_advisor(gateway, appt_rows[0])
    response.status_code = status.HTTP_200_OK if is_replay else status.HTTP_201_CREATED
    return AppointmentResponse(**appt_rows[0], idempotent_replay=is_replay)


async def _notify_customer_appointment_confirmed_by_advisor(
    gateway: SupabaseGateway,
    appt_row: dict[str, Any],
) -> None:
    """Envía correo informativo al cliente cuando una cita autorizada por asesor queda confirmada."""
    try:
        settings = getattr(gateway, "settings", None) or get_settings()
        sr_rows = await gateway.rest_get(
            "service_requests",
            params={"select": "id,request_number,customer_id,vehicle_id,dealer_id,service_id", "id": f"eq.{appt_row['request_id']}", "limit": "1"},
        )
        if not sr_rows:
            return
        sr = sr_rows[0]
        cust_rows = await gateway.rest_get(
            "customers",
            params={"select": "first_name,last_name,email", "id": f"eq.{sr['customer_id']}", "limit": "1"},
        )
        cust = cust_rows[0] if cust_rows else {}
        email_to = str(cust.get("email") or "").strip()
        if not email_to or "@" not in email_to or email_to.lower().endswith(".invalid"):
            return

        dealer_rows = await gateway.rest_get(
            "dealers",
            params={"select": "name,address,city,state,postal_code,timezone", "id": f"eq.{appt_row['dealer_id']}", "limit": "1"},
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

        slot_date = None
        slot_time = None
        slot_rows = await gateway.rest_get(
            "availability_slots",
            params={"select": "starts_at", "id": f"eq.{appt_row['slot_id']}", "limit": "1"},
        )
        if slot_rows and slot_rows[0].get("starts_at"):
            start_local = datetime.fromisoformat(str(slot_rows[0]["starts_at"]).replace("Z", "+00:00")).astimezone(tz)
            slot_date = start_local.strftime("%Y-%m-%d")
            slot_time = start_local.strftime("%H:%M")

        svc_name = "Servicio Mazda"
        svc_id = appt_row.get("service_id") or sr.get("service_id")
        if svc_id:
            svc_rows = await gateway.rest_get("services", params={"select": "name", "id": f"eq.{svc_id}", "limit": "1"})
            if svc_rows and svc_rows[0].get("name"):
                svc_name = str(svc_rows[0]["name"])

        customer_name = " ".join(p for p in [cust.get("first_name"), cust.get("last_name")] if p).strip() or "Cliente Mazda"
        dealer_addr = ", ".join(p for p in [dealer.get("address"), dealer.get("city"), dealer.get("state")] if p) or "Distribuidor autorizado"
        msg = build_advisor_resolution_email(
            to_email=email_to,
            from_email=settings.smtp_from,
            customer_name=customer_name,
            request_number=str(sr.get("request_number") or appt_row["request_id"]),
            status_kind="confirmed",
            dealer_name=str(dealer.get("name") or "Distribuidor Mazda"),
            dealer_address=dealer_addr,
            service_name=svc_name,
            slot_date=slot_date,
            slot_time=slot_time,
            confirmation_code=str(appt_row.get("confirmation_code") or ""),
            vehicle_summary=veh_summary,
            vehicle_vin=veh_vin,
            vehicle_plate=veh_plate,
            google_maps_url=maps_url,
        )
        sent_status, sent_error = await run_in_threadpool(send_smtp_email_sync, settings, msg)
        await log_delivery(
            gateway, channel="email", kind="advisor_confirmed", status=sent_status,
            request_id=appt_row.get("request_id"), dealer_id=sr.get("dealer_id"), recipient=email_to,
            provider_ref=str(msg.get("Message-ID") or "") or None,
            error_code="SMTP_FAILED" if sent_status == "failed" else None, error_message=sent_error,
            audit_in=email_audit_payload(msg), audit_out={"status": sent_status, "error": sent_error},
        )
    except Exception as exc:
        logger.warning("Fallo controlado enviando correo de cita confirmada por asesor: %s", type(exc).__name__)
        await log_error_event(
            gateway, component="email", stage="advisor_confirmed", error_code="EMAIL_PIPELINE_ERROR",
            message=f"{type(exc).__name__} al preparar o enviar el correo de cita confirmada.",
            request_id=appt_row.get("request_id"),
        )


@router.post(
    "/outbox/process",
    summary="Ejecutar manualmente una pasada del worker de booking_continuation_outbox desde el Panel del Asesor",
)
async def trigger_booking_outbox_processing(
    actor: ActorContext = Depends(require_authenticated_actor),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> dict[str, Any]:
    from api.jobs.process_booking_outbox import process_booking_outbox_batch

    settings = getattr(gateway, "settings", None) or get_settings()
    effective_api_base = (settings.api_public_url or settings.api_base_url).rstrip("/")
    worker_settings = replace(settings, api_base_url=effective_api_base)
    counts = await process_booking_outbox_batch(
        settings=worker_settings,
        gateway=gateway,
        limit=10,
        lease_seconds=60,
    )
    processed = int(counts.get("processed", 0))
    claimed = int(counts.get("claimed", 0))
    failed = int(counts.get("retry_or_failed", 0)) + int(counts.get("claim_errors", 0))
    if claimed == 0:
        msg = "Cola revisada: no había confirmaciones pendientes por procesar."
    elif failed == 0:
        msg = f"Cola procesada: {processed} cita(s) confirmada(s) correctamente."
    else:
        msg = f"Cola procesada: {processed} confirmada(s), {failed} con reintento o fallo."
    # Lote global (trabajo de sistema idempotente): se deja constancia de quién lo disparó.
    await log_error_event(
        gateway, component="outbox_manual_trigger", stage="POST /api/v1/appointments/outbox/process",
        severity="info", error_code="OUTBOX_MANUAL_TRIGGER", message=msg,
        metadata={"actor_type": actor.actor_type, "actor_role": actor.role,
                  "actor_user_id": str(actor.user_id) if actor.user_id else None,
                  "claimed": claimed, "processed": processed, "failed": failed},
    )
    return {
        "ok": True,
        "triggered_by": actor.role,
        **counts,
        "message_es": msg,
    }


def _digits_tail(raw_phone: str | None) -> str:
    digits = re.sub(r"\D", "", str(raw_phone or ""))
    return digits[-10:] if len(digits) >= 10 else digits


@router.post(
    "/reschedule",
    response_model=RescheduleAppointmentResponse,
    summary="Verificar titularidad y reagendar cita preventiva con nuevo correo de confirmación (1 hora)",
)
async def lookup_or_reschedule_appointment(
    body: RescheduleAppointmentRequest,
    gateway: SupabaseGateway = Depends(get_gateway),
) -> RescheduleAppointmentResponse:
    req_num = (body.request_number or "").strip().upper()
    conf_code = (body.confirmation_code or "").strip().upper()
    email_in = (body.email or "").strip().lower()
    vin_in = (body.vin or "").strip().upper()
    phone_in = _digits_tail(body.phone)

    if not req_num and not conf_code:
        raise SupabaseAPIError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "VERIFICATION_REQUIRED",
            "Para consultar o reagendar tu cita, indica tu folio (ej. REQ-DRF-...) o código de confirmación.",
        )
    if not email_in and not vin_in and not phone_in:
        raise SupabaseAPIError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "VERIFICATION_REQUIRED",
            "Por seguridad, proporciona también el correo electrónico, VIN o teléfono registrado en tu cita para validar que eres el titular.",
        )

    appt: dict[str, Any] | None = None
    active_hold: dict[str, Any] | None = None
    sr: dict[str, Any] | None = None

    if req_num:
        sr_rows = await gateway.rest_get(
            "service_requests",
            params={
                "select": "id,request_number,dealer_id,service_id,service_type,status,customer_id,vehicle_id,is_safety_critical",
                "request_number": f"eq.{req_num}",
                "limit": "1",
            },
        )
        if sr_rows:
            sr = sr_rows[0]
            appt_rows = await gateway.rest_get(
                "appointments",
                params={
                    "select": "id,request_id,slot_id,dealer_id,service_id,hold_id,status,confirmation_code,confirmed_at",
                    "request_id": f"eq.{sr['id']}",
                    "status": "eq.confirmed",
                    "limit": "1",
                },
            )
            if appt_rows:
                appt = appt_rows[0]
            else:
                hold_rows = await gateway.rest_get(
                    "slot_holds",
                    params={
                        "select": "id,slot_id,dealer_id,service_id,status,expires_at",
                        "request_id": f"eq.{sr['id']}",
                        "status": "eq.active",
                        "limit": "1",
                    },
                )
                if hold_rows:
                    active_hold = hold_rows[0]
    elif conf_code:
        appt_rows = await gateway.rest_get(
            "appointments",
            params={
                "select": "id,request_id,slot_id,dealer_id,service_id,hold_id,status,confirmation_code,confirmed_at",
                "confirmation_code": f"eq.{conf_code}",
                "limit": "1",
            },
        )
        if appt_rows:
            appt = appt_rows[0]
            sr_rows = await gateway.rest_get(
                "service_requests",
                params={
                    "select": "id,request_number,dealer_id,service_id,service_type,status,customer_id,vehicle_id,is_safety_critical",
                    "id": f"eq.{appt['request_id']}",
                    "limit": "1",
                },
            )
            if sr_rows:
                sr = sr_rows[0]

    if not sr or (not appt and not active_hold):
        if sr and not appt and not active_hold:
            raise SupabaseAPIError(
                status.HTTP_409_CONFLICT,
                "APPOINTMENT_EXPIRED_OR_INACTIVE",
                f"La solicitud {sr.get('request_number') or req_num} ya no tiene una cita confirmada ni un apartado vigente (el plazo de 1 hora expiró). Por favor genera una nueva cita.",
            )
        raise SupabaseAPIError(
            status.HTTP_404_NOT_FOUND,
            "APPOINTMENT_NOT_FOUND",
            "No encontramos una cita vigente con ese folio o código de confirmación.",
        )

    cust_rows = await gateway.rest_get(
        "customers",
        params={"select": "id,first_name,last_name,email,phone", "id": f"eq.{sr['customer_id']}", "limit": "1"},
    )
    cust = cust_rows[0] if cust_rows else {}

    veh: dict[str, Any] = {}
    if sr.get("vehicle_id"):
        veh_rows = await gateway.rest_get(
            "vehicles",
            params={"select": "id,make,model,model_year,vin_demo,plate_demo", "id": f"eq.{sr['vehicle_id']}", "limit": "1"},
        )
        if veh_rows:
            veh = veh_rows[0]

    email_ok = bool(email_in and str(cust.get("email") or "").strip().lower() == email_in)
    vin_ok = bool(vin_in and str(veh.get("vin_demo") or "").strip().upper() == vin_in)
    phone_ok = bool(phone_in and _digits_tail(cust.get("phone")) == phone_in)

    if not (email_ok or vin_ok or phone_ok):
        raise SupabaseAPIError(
            status.HTTP_403_FORBIDDEN,
            "OWNERSHIP_MISMATCH",
            "Los datos proporcionados (correo, VIN o teléfono) no coinciden con el titular de la cita.",
        )

    if sr.get("service_type") != "preventive" or sr.get("is_safety_critical"):
        raise SupabaseAPIError(
            status.HTTP_409_CONFLICT,
            "REQUIRES_ADVISOR_RESCHEDULE",
            "Esta solicitud es de tipo correctivo o prioritario; un asesor humano debe gestionar el cambio de horario.",
        )

    cur_dealer_id = (appt or active_hold or {}).get("dealer_id") or sr["dealer_id"]
    cur_slot_id = (appt or active_hold or {}).get("slot_id")

    dealer_rows = await gateway.rest_get(
        "dealers",
        params={"select": "id,code,name,address,city,state,postal_code,timezone", "id": f"eq.{cur_dealer_id}", "limit": "1"},
    )
    dealer = dealer_rows[0] if dealer_rows else {}
    tz_name = str(dealer.get("timezone") or "America/Mexico_City")
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("America/Mexico_City")

    cur_slot_rows = await gateway.rest_get(
        "availability_slots",
        params={"select": "id,starts_at,ends_at", "id": f"eq.{cur_slot_id}", "limit": "1"},
    )
    current_slot_label = "Horario actual"
    if cur_slot_rows and cur_slot_rows[0].get("starts_at"):
        cur_dt = datetime.fromisoformat(str(cur_slot_rows[0]["starts_at"]).replace("Z", "+00:00")).astimezone(tz)
        current_slot_label = cur_dt.strftime("%Y-%m-%d %H:%M hrs")

    eff_service_id = (appt or active_hold or {}).get("service_id") or sr.get("service_id")
    svc_code = None
    svc_name = "Mantenimiento preventivo Mazda"
    if eff_service_id:
        svc_rows = await gateway.rest_get(
            "services",
            params={"select": "code,name", "id": f"eq.{eff_service_id}", "limit": "1"},
        )
        if svc_rows:
            svc_code = svc_rows[0].get("code")
            svc_name = str(svc_rows[0].get("name") or svc_name)

    if body.new_slot_id is None:
        state_label = (
            f"Cita confirmada ({sr['request_number']} · {appt['confirmation_code']})"
            if appt
            else f"Apartado pendiente de confirmar por correo ({sr['request_number']})"
        )
        return RescheduleAppointmentResponse(
            action="lookup",
            request_id=UUID(str(sr["id"])),
            request_number=str(sr["request_number"]),
            appointment_id=UUID(str(appt["id"])) if appt else None,
            confirmation_code=str(appt["confirmation_code"]) if appt else None,
            dealer_code=dealer.get("code"),
            dealer_name=dealer.get("name"),
            service_code=svc_code,
            service_name=svc_name,
            current_slot_label=current_slot_label,
            message_es=(
                f"{state_label} en {dealer.get('name') or dealer.get('code')} para {svc_name} el {current_slot_label}. "
                "Indica el nuevo horario disponible que deseas."
            ),
        )

    if str(body.new_slot_id) == str(cur_slot_id):
        raise SupabaseAPIError(
            status.HTTP_409_CONFLICT,
            "SAME_SLOT_SELECTED",
            "El nuevo horario seleccionado es el mismo que ya tienes asignado.",
        )

    # Consentimiento (2026-12-02): si el canal indica la fecha y la hora que pidió el cliente, solo se aparta un
    # horario de ese día que empiece a esa hora; nunca uno que elija el modelo por su cuenta.
    if body.requested_hour is not None or body.requested_date is not None:
        new_slot_rows = await gateway.rest_get(
            "availability_slots",
            params={"select": "id,starts_at", "id": f"eq.{body.new_slot_id}", "limit": "1"},
        )
        new_start = new_slot_rows[0].get("starts_at") if new_slot_rows else None
        new_local = datetime.fromisoformat(str(new_start).replace("Z", "+00:00")).astimezone(tz) if new_start else None
        if body.requested_date is not None and (new_local is None or new_local.date() != body.requested_date):
            raise SupabaseAPIError(
                status.HTTP_409_CONFLICT,
                "SLOT_DATE_MISMATCH",
                f"El horario elegido no es del {body.requested_date.isoformat()} que pidió el cliente; no se apartó. "
                "Consulta los horarios disponibles de ese día.",
            )
        if body.requested_hour is not None and (new_local is None or new_local.hour != body.requested_hour):
            raise SupabaseAPIError(
                status.HTTP_409_CONFLICT,
                "SLOT_HOUR_MISMATCH",
                f"El horario elegido no empieza a las {body.requested_hour:02d}:00 que pidió el cliente; no se apartó. "
                "Consulta los horarios disponibles a esa hora.",
            )

    cust_email = str(cust.get("email") or "").strip()
    if not cust_email or "@" not in cust_email:
        raise SupabaseAPIError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "CUSTOMER_EMAIL_REQUIRED",
            "La cita no tiene un correo electrónico válido registrado para enviar la confirmación del cambio.",
        )

    hold_token = f"resched_{str(sr['id'])[:8]}_{secrets.token_hex(4)}"
    hold_res = await gateway.rpc(
        "create_reschedule_slot_hold",
        payload={
            "p_slot_id": str(body.new_slot_id),
            "p_channel": body.channel,
            "p_hold_token": hold_token,
            "p_service_id": str(eff_service_id) if eff_service_id else None,
            "p_request_id": str(sr["id"]),
            "p_ttl_minutes": 60,
        },
    )
    if not isinstance(hold_res, dict) or not hold_res.get("hold_id"):
        raise SupabaseAPIError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "HOLD_CREATE_ERROR",
            "No fue posible apartar temporalmente el nuevo horario.",
        )

    new_slot_rows = await gateway.rest_get(
        "availability_slots",
        params={"select": "id,dealer_id,starts_at,ends_at", "id": f"eq.{body.new_slot_id}", "limit": "1"},
    )
    new_slot = new_slot_rows[0] if new_slot_rows else {}
    new_dealer_rows = await gateway.rest_get(
        "dealers",
        params={"select": "id,code,name,address,city,state,postal_code,timezone", "id": f"eq.{new_slot.get('dealer_id', cur_dealer_id)}", "limit": "1"},
    )
    new_dealer = new_dealer_rows[0] if new_dealer_rows else dealer
    new_tz_name = str(new_dealer.get("timezone") or tz_name)
    try:
        new_tz = ZoneInfo(new_tz_name)
    except ZoneInfoNotFoundError:
        new_tz = tz

    slot_date_label = "Fecha seleccionada"
    slot_time_label = "Horario seleccionado"
    if new_slot.get("starts_at"):
        new_dt = datetime.fromisoformat(str(new_slot["starts_at"]).replace("Z", "+00:00")).astimezone(new_tz)
        slot_date_label = new_dt.strftime("%Y-%m-%d")
        slot_time_label = new_dt.strftime("%H:%M")

    exp_dt = datetime.fromisoformat(str(hold_res["expires_at"]).replace("Z", "+00:00"))
    expires_at_label = exp_dt.astimezone(new_tz).strftime("%H:%M hrs")

    raw_token, token_hash = generate_confirmation_token()
    settings = get_settings()
    base_url = settings.api_public_url.rstrip("/")
    confirm_url = f"{base_url}/api/v1/appointments/confirm-email?token={raw_token}"

    full_name = " ".join(part for part in [cust.get("first_name"), cust.get("last_name")] if part).strip() or "Cliente Mazda"
    dealer_addr = ", ".join(p for p in [new_dealer.get("address"), new_dealer.get("city"), new_dealer.get("state")] if p)
    veh_summary, veh_vin = format_vehicle_summary(veh)
    veh_plate = format_vehicle_plate(veh)
    resched_maps_url = build_google_maps_url(
        address=new_dealer.get("address"),
        city=new_dealer.get("city"),
        state=new_dealer.get("state"),
        postal_code=new_dealer.get("postal_code"),
    )

    msg = build_preventive_confirmation_email(
        to_email=cust_email,
        from_email=settings.smtp_from or settings.smtp_user or "Mazda Posventa <no-reply@mazda-posventa.local>",
        customer_name=full_name,
        request_number=str(sr["request_number"]),
        dealer_name=str(new_dealer.get("name") or new_dealer.get("code") or "Distribuidor Mazda"),
        dealer_address=dealer_addr or "Sucursal seleccionada",
        service_name=svc_name,
        slot_date=slot_date_label,
        slot_time=slot_time_label,
        expires_at_label=expires_at_label,
        confirm_url=confirm_url,
        is_reschedule=True,
        previous_slot_label=current_slot_label,
        vehicle_summary=veh_summary,
        vehicle_vin=veh_vin,
        vehicle_plate=veh_plate,
        google_maps_url=resched_maps_url,
    )

    conf_rows = await gateway.rest_insert(
        "customer_email_confirmations",
        payload={
            "request_id": str(sr["id"]),
            "hold_id": str(hold_res["hold_id"]),
            "dealer_id": str(new_dealer.get("id") or cur_dealer_id),
            "email_to": cust_email,
            "token_hash": token_hash,
            "expires_at": str(hold_res["expires_at"]),
            "delivery_status": "pending",
            "replaces_appointment_id": str(appt["id"]) if appt else None,
            "previous_slot_id": str(cur_slot_id) if cur_slot_id else None,
        },
    )
    conf_id = conf_rows[0]["id"] if conf_rows and isinstance(conf_rows[0], dict) and conf_rows[0].get("id") else None

    delivery_status, delivery_err = await run_in_threadpool(send_smtp_email_sync, settings, msg)
    if delivery_status == "failed":
        logger.warning("Fallo envío SMTP de reagendamiento (%s): %s", sr["request_number"], sanitize_text(delivery_err, 160))
    await log_delivery(
        gateway, channel="email", kind="reschedule", status=delivery_status,
        request_id=sr.get("id"), dealer_id=new_dealer.get("id") or cur_dealer_id, recipient=cust_email,
        provider_ref=str(msg.get("Message-ID") or "") or None,
        error_code="SMTP_FAILED" if delivery_status == "failed" else None, error_message=delivery_err,
        audit_in=email_audit_payload(msg), audit_out={"status": delivery_status, "error": delivery_err},
    )

    if conf_id:
        await gateway.rest_patch(
            "customer_email_confirmations",
            params={"id": f"eq.{conf_id}"},
            payload={"delivery_status": delivery_status, "delivery_error": sanitize_text(delivery_err, 180) if delivery_err else None},
        )

    tail_note = (
        "si no lo confirmas dentro de ese plazo, se mantendrá tu horario anterior."
        if appt
        else "si no lo confirmas dentro de ese plazo, el espacio se liberará automáticamente."
    )
    return RescheduleAppointmentResponse(
        action="reschedule_pending_confirmation",
        request_id=UUID(str(sr["id"])),
        request_number=str(sr["request_number"]),
        appointment_id=UUID(str(appt["id"])) if appt else None,
        confirmation_code=str(appt["confirmation_code"]) if appt else None,
        dealer_code=new_dealer.get("code"),
        dealer_name=new_dealer.get("name"),
        service_code=svc_code,
        service_name=svc_name,
        current_slot_label=current_slot_label,
        new_hold_id=UUID(str(hold_res["hold_id"])),
        new_hold_token=hold_token,
        new_slot_label=f"{slot_date_label} {slot_time_label} hrs",
        expires_at=exp_dt,
        confirmation_window_minutes=60,
        email_delivery_status=delivery_status,
        message_es=(
            f"Apartamos temporalmente tu nuevo horario ({slot_date_label} a las {slot_time_label} hrs) para el folio {sr['request_number']}. "
            f"Enviamos un correo a {cust_email} con un enlace válido por 1 hora para confirmar el cambio; {tail_note}"
        ),
    )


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
