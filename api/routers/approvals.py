"""Endpoints de decisión humana (/api/v1/approvals) respaldados por process_advisor_decision V2.7."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, status
from fastapi.concurrency import run_in_threadpool

from api.auth import ActorContext, enforce_dealer_isolation, get_gateway, require_authenticated_actor
from api.config import get_settings
from api.email_service import (
    build_advisor_resolution_email,
    build_google_maps_url,
    format_vehicle_plate,
    format_vehicle_summary,
    send_smtp_email_sync,
)
from api.observability import email_audit_payload, log_delivery, log_error_event
from api.schemas import AdvisorDecisionRequest, AdvisorDecisionResponse
from api.slack_notifications import notify_pending_approval_detail
from api.supabase_client import SupabaseAPIError, SupabaseGateway, map_rpc_error_payload

router = APIRouter(prefix="/approvals", tags=["Aprobación Humana"])
logger = logging.getLogger("api.approvals")


@router.post(
    "/decision",
    response_model=AdvisorDecisionResponse,
    summary="Registrar decisión humana de asesor sobre una solicitud (V2.7)",
)
async def submit_advisor_decision(
    body: AdvisorDecisionRequest,
    actor: ActorContext = Depends(require_authenticated_actor),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> AdvisorDecisionResponse:
    sr_rows = await gateway.rest_get(
        "service_requests",
        params={"select": "id,dealer_id", "id": f"eq.{body.request_id}", "limit": "1"},
    )
    if not sr_rows:
        raise SupabaseAPIError(status.HTTP_404_NOT_FOUND, "RESOURCE_NOT_FOUND", "La solicitud de servicio no existe.")

    if actor.actor_type != "advisor" or actor.user_id is None:
        raise SupabaseAPIError(
            status.HTTP_403_FORBIDDEN,
            "ADVISOR_AUTH_REQUIRED",
            "Las decisiones humanas requieren sesión autenticada de asesor (JWT) o canal Slack verificado; X-API-Key no puede actuar en nombre de un asesor.",
        )

    enforce_dealer_isolation(actor, UUID(str(sr_rows[0]["dealer_id"])))

    if body.actor_user_id is not None and body.actor_user_id != actor.user_id:
        raise SupabaseAPIError(
            status.HTTP_403_FORBIDDEN,
            "ACTOR_MISMATCH",
            "No puede suplantar el actor_user_id de otro asesor.",
        )
    effective_actor_id = str(actor.user_id)

    rpc_payload: dict[str, Any] = {
        "request_id": str(body.request_id),
        "action": body.action,
        "idempotency_key": body.idempotency_key.strip(),
        "actor_user_id": effective_actor_id,
    }
    if body.correlation_id:
        rpc_payload["correlation_id"] = body.correlation_id.strip()
    if body.expected_status:
        rpc_payload["expected_status"] = body.expected_status.strip()
    if body.observations:
        rpc_payload["observations"] = body.observations.strip()
    if body.reason:
        rpc_payload["reason"] = body.reason.strip()

    result = await gateway.rpc("process_advisor_decision", payload={"p_payload": rpc_payload})
    rpc_err = map_rpc_error_payload(result)
    if rpc_err is not None:
        raise rpc_err
    if not isinstance(result, dict) or not result.get("ok"):
        raise SupabaseAPIError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "DECISION_RPC_ERROR",
            "Respuesta inesperada al procesar la decisión del asesor.",
        )
    if not result.get("idempotent_replay") and body.action in {
        "reject",
        "parts_unavailable",
        "mark_parts_unavailable",
        "request_more_info",
    }:
        await _notify_customer_advisor_status_update(
            gateway,
            request_id=str(body.request_id),
            action=body.action,
            observations=(body.observations or body.reason or "").strip() or None,
        )
    slack_notification = None
    slack_notification_error = None
    if (not result.get("idempotent_replay")
            and body.action in {"parts_available", "mark_parts_available"}
            and (result.get("data") or {}).get("internal_status") == "pending_approval"):
        detail = await notify_pending_approval_detail(
            gateway, getattr(gateway, "settings", None) or get_settings(), str(body.request_id),
        )
        slack_notification = detail.get("status")
        slack_notification_error = (str(detail["error_code"])[:60] if detail.get("error_code") else None)
    return AdvisorDecisionResponse(**result, slack_notification=slack_notification,
                                   slack_notification_error=slack_notification_error)


async def _notify_customer_advisor_status_update(
    gateway: SupabaseGateway,
    *,
    request_id: str,
    action: str,
    observations: str | None,
) -> None:
    """Envía correo informativo cuando el asesor rechaza, solicita más info o reporta falta de refacciones."""
    try:
        settings = getattr(gateway, "settings", None) or get_settings()
        sr_rows = await gateway.rest_get(
            "service_requests",
            params={"select": "id,request_number,customer_id,vehicle_id,dealer_id,service_id", "id": f"eq.{request_id}", "limit": "1"},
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
            params={"select": "name,address,city,state,postal_code", "id": f"eq.{sr['dealer_id']}", "limit": "1"},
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
        svc_name = "Servicio Mazda"
        if sr.get("service_id"):
            svc_rows = await gateway.rest_get("services", params={"select": "name", "id": f"eq.{sr['service_id']}", "limit": "1"})
            if svc_rows and svc_rows[0].get("name"):
                svc_name = str(svc_rows[0]["name"])

        kind_map = {
            "reject": "rejected",
            "parts_unavailable": "parts_unavailable",
            "mark_parts_unavailable": "parts_unavailable",
            "request_more_info": "request_more_info",
        }
        customer_name = " ".join(p for p in [cust.get("first_name"), cust.get("last_name")] if p).strip() or "Cliente Mazda"
        dealer_addr = ", ".join(p for p in [dealer.get("address"), dealer.get("city"), dealer.get("state")] if p) or "Distribuidor autorizado"
        msg = build_advisor_resolution_email(
            to_email=email_to,
            from_email=settings.smtp_from,
            customer_name=customer_name,
            request_number=str(sr.get("request_number") or request_id),
            status_kind=kind_map.get(action, "rejected"),
            dealer_name=str(dealer.get("name") or "Distribuidor Mazda"),
            dealer_address=dealer_addr,
            service_name=svc_name,
            observations=observations,
            vehicle_summary=veh_summary,
            vehicle_vin=veh_vin,
            vehicle_plate=veh_plate,
            google_maps_url=maps_url,
        )
        sent_status, sent_error = await run_in_threadpool(send_smtp_email_sync, settings, msg)
        await log_delivery(
            gateway, channel="email", kind="decision_notice", status=sent_status,
            request_id=request_id, dealer_id=sr.get("dealer_id"), recipient=email_to,
            provider_ref=str(msg.get("Message-ID") or "") or None,
            error_code="SMTP_FAILED" if sent_status == "failed" else None, error_message=sent_error,
            audit_in=email_audit_payload(msg), audit_out={"status": sent_status, "error": sent_error},
        )
    except Exception as exc:
        logger.warning("Fallo controlado enviando correo de actualización de asesor: %s", type(exc).__name__)
        await log_error_event(
            gateway, component="email", stage="decision_notice", error_code="EMAIL_PIPELINE_ERROR",
            message=f"{type(exc).__name__} al preparar o enviar el aviso de decisión ({action}).",
            request_id=request_id,
        )
