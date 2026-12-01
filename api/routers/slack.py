"""Interacciones de Slack validadas en backend para aprobación humana."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any
from urllib.parse import parse_qs
from uuid import UUID

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status

from api.config import Settings, get_settings
from api.supabase_client import SupabaseAPIError, SupabaseGateway
from api.auth import get_gateway
from api.observability import log_error_event
from api.slack_notifications import close_approval_message

router = APIRouter(prefix="/slack", tags=["Aprobación Slack"])
SLACK_SIGNATURE_VERSION = "v0"
SLACK_MAX_REQUEST_AGE_SECONDS = 300
APPROVAL_TTL_SECONDS = 30 * 60


def verify_slack_signature(raw_body: bytes, timestamp: str, signature: str, signing_secret: str, *, now: int | None = None) -> bool:
    """Valida firma v0 de Slack y rechaza timestamps antiguos o futuros."""
    if not signing_secret or not timestamp or not signature:
        return False
    try:
        request_time = int(timestamp)
    except (TypeError, ValueError):
        return False
    current_time = int(time.time()) if now is None else now
    if abs(current_time - request_time) > SLACK_MAX_REQUEST_AGE_SECONDS:
        return False
    try:
        timestamp_bytes = timestamp.encode("ascii", "strict")
    except UnicodeEncodeError:
        return False
    base = b"v0:" + timestamp_bytes + b":" + raw_body
    expected = "v0=" + hmac.new(signing_secret.encode(), base, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def _advisor_mapping(settings: Settings) -> dict[str, str]:
    try:
        mapping = json.loads(settings.slack_advisor_mapping)
    except (TypeError, json.JSONDecodeError):
        return {}
    if not isinstance(mapping, dict):
        return {}
    return {str(slack_id): str(user_id) for slack_id, user_id in mapping.items() if slack_id and user_id}


def _signed_interaction(raw_body: bytes) -> dict[str, Any]:
    try:
        form = parse_qs(raw_body.decode("utf-8"), strict_parsing=True)
        payload_values = form.get("payload", [])
        if len(payload_values) != 1:
            return {}
        value = json.loads(payload_values[0])
        return value if isinstance(value, dict) else {}
    except (UnicodeDecodeError, ValueError, json.JSONDecodeError):
        return {}


def _correlation_id(request_id: str, slack_user_id: str, message_ts: str) -> str:
    digest = hashlib.sha256(f"{request_id}|{slack_user_id}|{message_ts}".encode()).hexdigest()[:20]
    return f"slack_{digest}"


def _idempotency_key(request_id: str, slack_user_id: str, message_ts: str, action: str) -> str:
    digest = hashlib.sha256(f"{request_id}|{slack_user_id}|{message_ts}|{action}".encode()).hexdigest()[:32]
    return f"slack:{digest}"


async def _open_rejection_modal(settings: Settings, trigger_id: str, request_id: str, user_id: str, message_ts: str) -> None:
    if not settings.slack_bot_token:
        raise SupabaseAPIError(503, "SLACK_NOT_CONFIGURED", "La credencial de Slack no está configurada en el backend.")
    view = {
        "type": "modal",
        "callback_id": "mazda_posventa_rejection",
        "private_metadata": json.dumps({"request_id": request_id, "slack_user_id": user_id, "message_ts": message_ts}, separators=(",", ":")),
        "title": {"type": "plain_text", "text": "Rechazar solicitud"},
        "submit": {"type": "plain_text", "text": "Registrar rechazo"},
        "close": {"type": "plain_text", "text": "Cancelar"},
        "blocks": [{
            "type": "input",
            "block_id": "observations_block",
            "label": {"type": "plain_text", "text": "Motivo del rechazo"},
            "element": {
                "type": "plain_text_input",
                "action_id": "observations_input",
                "multiline": True,
                "min_length": 3,
                "max_length": 1000,
                "placeholder": {"type": "plain_text", "text": "Describe por qué no debe continuar la solicitud."},
            },
        }],
    }
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(
                "https://slack.com/api/views.open",
                headers={"Authorization": f"Bearer {settings.slack_bot_token}"},
                json={"trigger_id": trigger_id, "view": view},
            )
    except httpx.HTTPError as exc:
        raise SupabaseAPIError(503, "SLACK_UNAVAILABLE", "No fue posible abrir el formulario de rechazo.") from exc
    try:
        result = response.json()
    except ValueError as exc:
        raise SupabaseAPIError(502, "SLACK_BAD_RESPONSE", "Slack devolvió una respuesta no válida.") from exc
    if response.status_code >= 400 or not result.get("ok"):
        raise SupabaseAPIError(502, "SLACK_MODAL_ERROR", "Slack no pudo abrir el formulario de rechazo.")


async def _process_decision(
    *,
    gateway: SupabaseGateway,
    request_id: str,
    actor_user_id: str,
    slack_user_id: str,
    message_ts: str,
    action: str,
    observations: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "request_id": request_id,
        "action": "authorize" if action == "approve" else "reject",
        "actor_user_id": actor_user_id,
        "expected_status": "pending_approval",
        "idempotency_key": _idempotency_key(request_id, slack_user_id, message_ts, action),
        "correlation_id": _correlation_id(request_id, slack_user_id, message_ts),
    }
    if observations:
        payload["observations"] = observations
    try:
        result = await gateway.rpc("process_advisor_decision", {"p_payload": payload})
    except SupabaseAPIError as exc:
        if exc.status_code >= 500:
            raise
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        # Slack recibe HTTP 200 con mensaje efímero; sin este registro el rechazo no quedaría en BD.
        await log_error_event(
            gateway, component="slack", stage=f"decision:{action}", severity="warning",
            http_status=exc.status_code, error_code=str(detail.get("error_code") or "DECISION_REJECTED"),
            message=str(detail.get("message") or "Decisión rechazada por la base de datos."),
            request_id=request_id, correlation_id=payload.get("correlation_id"),
        )
        return _decision_error_result(exc)
    if not isinstance(result, dict):
        raise SupabaseAPIError(502, "APPROVAL_BAD_RESPONSE", "La autorización devolvió una respuesta no válida.")
    if result.get("outcome") == "expired":
        return _decision_error_result(
            SupabaseAPIError(410, "APPROVAL_EXPIRED", "La solicitud superó la vigencia de aprobación de 30 minutos.")
        )
    return result


def _decision_error_result(exc: SupabaseAPIError) -> dict[str, Any]:
    """Convierte errores de negocio 4xx en resultados que Slack pueda confirmar con HTTP 200."""
    detail = exc.detail if isinstance(exc.detail, dict) else {}
    error_code = str(detail.get("error_code") or "DECISION_REJECTED")
    if exc.status_code == 410 or error_code in {"APPROVAL_EXPIRED", "REQUEST_EXPIRED"}:
        message = "La solicitud venció y ya no puede aprobarse ni rechazarse."
        outcome = "expired"
    elif exc.status_code == 409:
        message = "La solicitud ya fue procesada o cambió de estado. Actualiza la solicitud antes de volver a intentarlo."
        outcome = "conflict"
    elif exc.status_code == 404:
        message = "La solicitud ya no está disponible para tomar una decisión."
        outcome = "not_found"
    else:
        message = "No fue posible registrar la decisión porque la solicitud o la autorización no son válidas."
        outcome = "rejected"
    return {
        "ok": False,
        "outcome": outcome,
        "error": {"code": error_code, "message_es": message},
    }


@router.post("/interactions", include_in_schema=False)
async def slack_interactions(
    request: Request,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> Response:
    """Recibe callbacks interactivos firmados; la decisión se valida en la RPC existente."""
    raw_body = await request.body()
    timestamp = request.headers.get("x-slack-request-timestamp", "")
    signature = request.headers.get("x-slack-signature", "")
    if not verify_slack_signature(raw_body, timestamp, signature, settings.slack_signing_secret):
        raise SupabaseAPIError(status.HTTP_401_UNAUTHORIZED, "SLACK_SIGNATURE_INVALID", "Firma de Slack inválida o vencida.")

    payload = _signed_interaction(raw_body)
    if not payload:
        raise SupabaseAPIError(status.HTTP_400_BAD_REQUEST, "SLACK_PAYLOAD_INVALID", "El payload de interacción no es válido.")
    team_id = str((payload.get("team") or {}).get("id") or "")
    if not settings.slack_team_id or team_id != settings.slack_team_id:
        raise SupabaseAPIError(status.HTTP_403_FORBIDDEN, "SLACK_WORKSPACE_NOT_ALLOWED", "Workspace de Slack no autorizado.")

    slack_user_id = str((payload.get("user") or {}).get("id") or "")
    actor_user_id = _advisor_mapping(settings).get(slack_user_id)
    if not actor_user_id:
        raise SupabaseAPIError(status.HTTP_403_FORBIDDEN, "SLACK_ADVISOR_NOT_ALLOWED", "El usuario de Slack no está vinculado a un asesor autorizado.")
    try:
        UUID(actor_user_id)
    except ValueError as exc:
        raise SupabaseAPIError(status.HTTP_503_SERVICE_UNAVAILABLE, "SLACK_ADVISOR_MAPPING_INVALID", "La correspondencia local de asesores no es válida.") from exc

    if payload.get("type") == "block_actions":
        actions = payload.get("actions") or []
        action_item = actions[0] if actions and isinstance(actions[0], dict) else {}
        action_id = action_item.get("action_id")
        try:
            request_id = str(UUID(str(action_item.get("value", ""))))
        except ValueError as exc:
            raise SupabaseAPIError(status.HTTP_400_BAD_REQUEST, "REQUEST_ID_INVALID", "La acción no contiene un identificador válido de solicitud.") from exc
        message_ts = str((payload.get("message") or {}).get("ts") or "")
        channel = payload.get("channel") or {}
        if not message_ts or channel.get("id") != settings.slack_approval_channel_id:
            raise SupabaseAPIError(status.HTTP_403_FORBIDDEN, "SLACK_CHANNEL_NOT_ALLOWED", "Canal de aprobación no autorizado.")
        if action_id == "mazda_approve":
            result = await _process_decision(
                gateway=gateway, request_id=request_id, actor_user_id=actor_user_id,
                slack_user_id=slack_user_id, message_ts=message_ts, action="approve",
            )
            if result.get("ok"):
                background_tasks.add_task(close_approval_message, settings, message_ts, request_id, "authorize", result, gateway)
            return Response(content=json.dumps({"text": _decision_message(result), "response_type": "ephemeral"}), media_type="application/json")
        if action_id == "mazda_reject":
            trigger_id = str(payload.get("trigger_id") or "")
            if not trigger_id:
                raise SupabaseAPIError(status.HTTP_400_BAD_REQUEST, "SLACK_TRIGGER_MISSING", "Slack no proporcionó trigger_id para abrir el formulario.")
            await _open_rejection_modal(settings, trigger_id, request_id, slack_user_id, message_ts)
            return Response(status_code=200)
        raise SupabaseAPIError(status.HTTP_400_BAD_REQUEST, "SLACK_ACTION_UNSUPPORTED", "Acción interactiva no soportada.")

    if payload.get("type") == "view_submission" and (payload.get("view") or {}).get("callback_id") == "mazda_posventa_rejection":
        view = payload["view"]
        try:
            metadata = json.loads(view.get("private_metadata") or "{}")
            request_id = str(UUID(str(metadata.get("request_id", ""))))
        except (ValueError, json.JSONDecodeError, TypeError) as exc:
            raise SupabaseAPIError(status.HTTP_400_BAD_REQUEST, "SLACK_MODAL_CONTEXT_INVALID", "El formulario no tiene contexto de solicitud válido.") from exc
        if metadata.get("slack_user_id") != slack_user_id:
            raise SupabaseAPIError(status.HTTP_403_FORBIDDEN, "SLACK_MODAL_ACTOR_MISMATCH", "El formulario pertenece a otro usuario.")
        try:
            observations = str(view["state"]["values"]["observations_block"]["observations_input"].get("value") or "").strip()
        except (KeyError, TypeError):
            observations = ""
        if not 3 <= len(observations) <= 1000:
            return Response(content=json.dumps({"response_action": "errors", "errors": {"observations_block": "Escribe observaciones de 3 a 1000 caracteres."}}), media_type="application/json")
        result = await _process_decision(
            gateway=gateway, request_id=request_id, actor_user_id=actor_user_id,
            slack_user_id=slack_user_id, message_ts=str(metadata.get("message_ts") or ""),
            action="reject", observations=observations,
        )
        if result.get("ok"):
            background_tasks.add_task(close_approval_message, settings, str(metadata.get("message_ts") or ""), request_id, "reject", result, gateway)
        return Response(content=json.dumps({"response_action": "update", "view": _modal_result_view(_decision_message(result))}), media_type="application/json")

    raise SupabaseAPIError(status.HTTP_400_BAD_REQUEST, "SLACK_CALLBACK_UNSUPPORTED", "Tipo de interacción Slack no soportado.")


def _decision_message(result: dict[str, Any]) -> str:
    if result.get("idempotent_replay"):
        return "Esta decisión ya había sido registrada."
    if result.get("ok"):
        return "Decisión registrada. El worker continuará la validación de disponibilidad; este aviso no confirma la cita."
    error = result.get("error") or {}
    return str(error.get("message_es") or "No se pudo registrar la decisión.")


def _modal_result_view(message: str) -> dict[str, Any]:
    return {
        "type": "modal",
        "title": {"type": "plain_text", "text": "Decisión registrada"},
        "close": {"type": "plain_text", "text": "Cerrar"},
        "blocks": [{"type": "section", "text": {"type": "mrkdwn", "text": message}}],
    }
