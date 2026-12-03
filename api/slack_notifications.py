"""Aviso mínimo de revisión humana; nunca registra una decisión ni confirma citas."""

from __future__ import annotations

import logging

import httpx

from api.config import Settings
from api.observability import log_delivery
from api.supabase_client import SupabaseGateway

logger = logging.getLogger("api.slack_notifications")


async def close_approval_message(
    settings: Settings, message_ts: str, request_id: str, decision: str, result: dict, gateway: SupabaseGateway | None = None,
) -> None:
    """Retira botones tras una decisión persistida; un fallo visual no repite la RPC."""
    if not result.get("ok") or not settings.slack_bot_token or not message_ts:
        return
    status, error_code, sent, body = await _update_approval_message(settings, message_ts, request_id, decision, result)
    await log_delivery(
        gateway, channel="slack", kind="slack_update", status=status, request_id=request_id,
        provider_ref=f"{settings.slack_approval_channel_id}:{message_ts}", error_code=error_code,
        audit_in={"method": "chat.update", **sent}, audit_out=body,
    )


async def _update_approval_message(
    settings: Settings, message_ts: str, request_id: str, decision: str, result: dict,
) -> tuple[str, str | None, dict, dict]:
    folio = str((result.get("data") or {}).get("request_number") or request_id)[:64]
    label = "Autorización registrada" if decision == "authorize" else "Rechazo registrado"
    text = f"{label} — {folio}. Consulta el estado actualizado en el Panel del Asesor."
    sent = {
        "channel": settings.slack_approval_channel_id, "ts": message_ts,
        "text": text, "blocks": [{"type": "section", "text": {"type": "plain_text", "text": text}}],
        "attachments": [],
    }
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            response = await client.post("https://slack.com/api/chat.update", headers={
                "Authorization": f"Bearer {settings.slack_bot_token}"}, json=sent)
        body = response.json() if response.status_code == 200 else {"http_status": response.status_code}
        if body.get("ok") is True:
            return "sent", None, sent, body
        error_code = str(body.get("error") or f"HTTP_{response.status_code}")[:60]
    except Exception as exc:
        logger.warning("Actualización visual Slack falló (%s), solicitud %s", type(exc).__name__, request_id)
        return "failed", type(exc).__name__, sent, {"exception": type(exc).__name__}
    logger.warning("Slack rechazó actualización visual de solicitud %s", request_id)
    return "failed", error_code, sent, body


async def notify_pending_approval(gateway: SupabaseGateway, settings: Settings, request_id: str) -> str:
    """Devuelve sent/skipped/failed sin revertir una transición humana ya registrada."""
    return (await notify_pending_approval_detail(gateway, settings, request_id))["status"]


async def notify_pending_approval_detail(gateway: SupabaseGateway, settings: Settings, request_id: str) -> dict:
    """Como notify_pending_approval, pero también devuelve el código de error para explicar la causa en el Panel.

    error_code es None si se envió o si se omitió por regla de negocio (preventivo o estado distinto);
    SLACK_NOT_CONFIGURED si el ambiente no tiene Slack; o el código que devolvió Slack (p. ej. channel_not_found).
    """
    outcome = await _post_pending_approval(gateway, settings, request_id)
    # Los omitidos por regla de negocio (preventivo o estado distinto) no son entregas.
    if outcome["status"] != "skipped" or outcome.get("error_code") == "SLACK_NOT_CONFIGURED":
        await log_delivery(
            gateway, channel="slack", kind="slack_pending_approval", status=outcome["status"],
            request_id=request_id, dealer_id=outcome.get("dealer_id"), provider_ref=outcome.get("provider_ref"),
            error_code=outcome.get("error_code"),
            audit_in={"method": "chat.postMessage", **outcome["sent"]} if outcome.get("sent") else None,
            audit_out=outcome.get("body"),
        )
    return {"status": outcome["status"], "error_code": outcome.get("error_code")}


async def _post_pending_approval(gateway: SupabaseGateway, settings: Settings, request_id: str) -> dict:
    if not settings.slack_bot_token or not settings.slack_approval_channel_id:
        return {"status": "skipped", "error_code": "SLACK_NOT_CONFIGURED"}
    dealer_id = None
    try:
        rows = await gateway.rest_get("service_requests", params={
            "select": "id,request_number,dealer_id,status,service_type,is_safety_critical",
            "id": f"eq.{request_id}", "limit": "1",
        })
        if not rows or rows[0].get("status") != "pending_approval":
            return {"status": "skipped"}
        row = rows[0]
        dealer_id = row.get("dealer_id")
        # Los preventivos ordinarios esperan confirmación del cliente por correo.
        if row.get("service_type") == "preventive" and not row.get("is_safety_critical"):
            return {"status": "skipped"}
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
        body = response.json() if response.status_code == 200 else {"http_status": response.status_code}
        if body.get("ok") is True:
            ts = str(body.get("ts") or "")
            return {"status": "sent", "dealer_id": dealer_id, "sent": payload, "body": body,
                    "provider_ref": f"{settings.slack_approval_channel_id}:{ts}" if ts else None}
        error_code = str(body.get("error") or f"HTTP_{response.status_code}")[:60]
    except Exception as exc:
        # El registro de auditoría guarda el mensaje enviado; las credenciales nunca forman parte de él.
        logger.warning("Aviso Slack falló (%s), solicitud %s", type(exc).__name__, request_id)
        return {"status": "failed", "dealer_id": dealer_id, "error_code": type(exc).__name__,
                "sent": locals().get("payload"), "body": {"exception": type(exc).__name__}}
    logger.warning("Slack rechazó el aviso de solicitud %s", request_id)
    return {"status": "failed", "dealer_id": dealer_id, "error_code": error_code, "sent": payload, "body": body}
