"""Aviso mínimo de revisión humana; nunca registra una decisión ni confirma citas."""

from __future__ import annotations

import logging

import httpx

from api.config import Settings
from api.supabase_client import SupabaseGateway

logger = logging.getLogger("api.slack_notifications")


async def close_approval_message(settings: Settings, message_ts: str, request_id: str, decision: str, result: dict) -> None:
    """Retira botones tras una decisión persistida; un fallo visual no repite la RPC."""
    if not result.get("ok") or not settings.slack_bot_token or not message_ts:
        return
    folio = str((result.get("data") or {}).get("request_number") or request_id)[:64]
    label = "Autorización registrada" if decision == "authorize" else "Rechazo registrado"
    text = f"{label} — {folio}. Consulta el estado actualizado en el Panel del Asesor."
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            response = await client.post("https://slack.com/api/chat.update", headers={
                "Authorization": f"Bearer {settings.slack_bot_token}"}, json={
                "channel": settings.slack_approval_channel_id, "ts": message_ts,
                "text": text, "blocks": [{"type": "section", "text": {"type": "plain_text", "text": text}}],
                "attachments": [],
            })
        if response.status_code == 200 and response.json().get("ok") is True:
            return
    except Exception as exc:
        logger.warning("Actualización visual Slack falló (%s), solicitud %s", type(exc).__name__, request_id)
        return
    logger.warning("Slack rechazó actualización visual de solicitud %s", request_id)


async def notify_pending_approval(gateway: SupabaseGateway, settings: Settings, request_id: str) -> str:
    """Devuelve sent/skipped/failed sin revertir una transición humana ya registrada."""
    if not settings.slack_bot_token or not settings.slack_approval_channel_id:
        return "skipped"
    try:
        rows = await gateway.rest_get("service_requests", params={
            "select": "id,request_number,dealer_id,status,service_type,is_safety_critical",
            "id": f"eq.{request_id}", "limit": "1",
        })
        if not rows or rows[0].get("status") != "pending_approval":
            return "skipped"
        row = rows[0]
        # Los preventivos ordinarios esperan confirmación del cliente por correo.
        if row.get("service_type") == "preventive" and not row.get("is_safety_critical"):
            return "skipped"
        dealers = await gateway.rest_get("dealers", params={
            "select": "code", "id": f"eq.{row['dealer_id']}", "limit": "1",
        })
        folio = str(row.get("request_number") or request_id)[:64]
        branch = str(dealers[0].get("code") if dealers else "Sucursal asignada")[:40]
        critical = bool(row.get("is_safety_critical"))
        payload = {
            "channel": settings.slack_approval_channel_id,
            "text": f"Solicitud requiere revisión humana: {folio}",
            "unfurl_links": False, "unfurl_media": False,
            "blocks": [
                {"type": "header", "text": {"type": "plain_text", "text": "Mazda Posventa — revisión humana"}},
                {"type": "section", "text": {"type": "plain_text", "text":
                    f"Folio: {folio}\nSucursal: {branch}\nEstado: pendiente de aprobación\n"
                    + ("Prioridad crítica: requiere administrador" if critical else "Solicitud correctiva")}},
                {"type": "context", "elements": [{"type": "plain_text", "text":
                    "Revisa la solicitud en el Panel antes de decidir. La autorización permite al worker continuar; la confirmación depende de la disponibilidad."}]},
                {"type": "actions", "elements": [
                    {"type": "button", "action_id": "mazda_approve", "style": "primary",
                     "text": {"type": "plain_text", "text": "Aprobar"}, "value": request_id},
                    {"type": "button", "action_id": "mazda_reject", "style": "danger",
                     "text": {"type": "plain_text", "text": "Rechazar"}, "value": request_id},
                ]},
            ],
        }
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post("https://slack.com/api/chat.postMessage",
                headers={"Authorization": f"Bearer {settings.slack_bot_token}"}, json=payload)
        if response.status_code == 200 and response.json().get("ok") is True:
            return "sent"
    except Exception as exc:
        # No registrar cuerpo de Slack, secretos ni datos del cliente.
        logger.warning("Aviso Slack falló (%s), solicitud %s", type(exc).__name__, request_id)
        return "failed"
    logger.warning("Slack rechazó el aviso de solicitud %s", request_id)
    return "failed"
