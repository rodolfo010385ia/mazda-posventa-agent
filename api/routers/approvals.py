"""Endpoints de decisión humana (/api/v1/approvals) respaldados por process_advisor_decision V2.7."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, status

from api.auth import ActorContext, enforce_dealer_isolation, get_gateway, require_authenticated_actor
from api.schemas import AdvisorDecisionRequest, AdvisorDecisionResponse
from api.supabase_client import SupabaseAPIError, SupabaseGateway, map_rpc_error_payload

router = APIRouter(prefix="/approvals", tags=["Aprobación Humana"])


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
    return AdvisorDecisionResponse(**result)
