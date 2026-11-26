"""Endpoints de confirmación y consulta de citas (/api/v1/appointments)."""

from __future__ import annotations

from datetime import datetime
import html
from typing import Any
from urllib.parse import parse_qs
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import HTMLResponse, JSONResponse

from api.auth import ActorContext, enforce_dealer_isolation, get_gateway, require_authenticated_actor
from api.email_service import hash_confirmation_token
from api.schemas import AppointmentResponse, CreateAppointmentRequest
from api.supabase_client import SupabaseAPIError, SupabaseGateway

router = APIRouter(prefix="/appointments", tags=["Citas"])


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
        params={"select": "request_number,service_id", "id": f"eq.{conf['request_id']}", "limit": "1"},
    )
    sr = sr_rows[0] if sr_rows else {}
    dealer_rows = await gateway.rest_get(
        "dealers",
        params={"select": "name,address,city,state,timezone", "id": f"eq.{conf['dealer_id']}", "limit": "1"},
    )
    dealer = dealer_rows[0] if dealer_rows else {}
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
    summary_html = (
        f"<p><strong>Folio:</strong> {esc(str(sr.get('request_number') or ''))}<br>"
        f"<strong>Distribuidor:</strong> {esc(str(dealer.get('name') or ''))}<br>"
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
