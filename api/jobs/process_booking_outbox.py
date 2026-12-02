"""Worker de una pasada para continuar reservas desde booking_continuation_outbox V2.7."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from typing import Any
from uuid import UUID

import httpx

from api.config import Settings, get_settings
from api.monitoring_agent import agent_settings, run_monitoring_agent
from api.n8n_collector import collect_once, n8n_settings
from api.observability import log_error_event, purge_expired_audit, run_burned_detection, run_findings_detection
from api.supabase_client import SupabaseAPIError, SupabaseGateway

logger = logging.getLogger("api.jobs.booking_outbox")


def _rows(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [row for row in value if isinstance(row, dict)]
    if isinstance(value, dict):
        return [value]
    return []


def _result_error_code(exc: Exception) -> str:
    if isinstance(exc, SupabaseAPIError):
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        code = str(detail.get("error_code") or "")
        return {
            "SUPABASE_UNAVAILABLE": "UPSTREAM_503",
            "AVAILABILITY_CONFLICT": "SLOT_UNAVAILABLE",
            "RESOURCE_NOT_FOUND": "HOLD_EXPIRED",
        }.get(code, "UPSTREAM_5XX" if exc.status_code >= 500 else "VALIDATION_ERROR")
    if isinstance(exc, httpx.TimeoutException):
        return "UPSTREAM_TIMEOUT"
    if isinstance(exc, httpx.HTTPError):
        return "UPSTREAM_503"
    return "INTERNAL_ERROR"


async def _confirm_through_api(settings: Settings, row: dict[str, Any], hold_token: str) -> dict[str, Any]:
    payload = {
        "request_id": row["request_id"],
        "approval_event_id": row["approval_event_id"],
        "hold_token": hold_token,
        # La clave persistida hace idempotente la repetición tras caída o timeout.
        "idempotency_key": str(row["idempotency_key"]),
    }
    try:
        async with httpx.AsyncClient(timeout=settings.supabase_timeout_seconds) as client:
            response = await client.post(
                f"{settings.api_base_url}/api/v1/appointments",
                headers={"X-API-Key": settings.api_internal_token},
                json=payload,
            )
    except httpx.HTTPError:
        raise
    if response.status_code >= 400:
        try:
            detail = response.json()
            code = str(detail.get("error_code") or "") if isinstance(detail, dict) else ""
        except ValueError:
            code = ""
        if response.status_code < 500:
            exc = SupabaseAPIError(response.status_code, code or "VALIDATION_ERROR", "Falló la validación de confirmación.")
            raise exc
        raise SupabaseAPIError(response.status_code, "UPSTREAM_5XX", "Falló temporalmente la API de confirmación.")
    result = response.json()
    if not isinstance(result, dict) or not result.get("id"):
        raise SupabaseAPIError(502, "UPSTREAM_5XX", "La API devolvió una confirmación no válida.")
    return result


async def process_booking_outbox_batch(
    *, settings: Settings | None = None, gateway: SupabaseGateway | None = None, limit: int = 10, lease_seconds: int = 60
) -> dict[str, int]:
    """Reclama una tanda, valida el hold, confirma por FastAPI y registra cada resultado con su lease."""
    settings = settings or get_settings()
    gateway = gateway or SupabaseGateway(settings)
    claimed = _rows(await gateway.rpc("claim_booking_continuation", {"p_limit": limit, "p_lease_seconds": lease_seconds}))
    counts = {"claimed": len(claimed), "processed": 0, "retry_or_failed": 0, "claim_errors": 0}

    for row in claimed:
        outbox_id = str(row.get("id", ""))
        claim_token = str(row.get("claim_token", ""))
        try:
            UUID(outbox_id)
            UUID(claim_token)
            hold_id = str(row["hold_id"])
            holds = await gateway.rest_get(
                "slot_holds",
                params={"select": "id,hold_token,status,expires_at,request_id,dealer_id", "id": f"eq.{hold_id}", "limit": "1"},
            )
            if not holds:
                raise SupabaseAPIError(409, "RESOURCE_NOT_FOUND", "El apartado ya no está disponible.")
            hold = holds[0]
            if str(hold.get("request_id")) != str(row["request_id"]) or str(hold.get("dealer_id")) != str(row["dealer_id"]):
                raise SupabaseAPIError(409, "VALIDATION_ERROR", "El apartado no corresponde a la solicitud.")
            # converted también se admite: un intento anterior pudo confirmar y caer antes de
            # guardar el resultado del outbox. La misma clave reejecuta la confirmación idempotente.
            if hold.get("status") not in {"active", "converted"} or not hold.get("hold_token"):
                raise SupabaseAPIError(409, "AVAILABILITY_CONFLICT", "El apartado dejó de estar disponible.")

            appointment = await _confirm_through_api(settings, row, str(hold["hold_token"]))
            await gateway.rpc(
                "record_booking_continuation_result",
                {
                    "p_outbox_id": outbox_id,
                    "p_success": True,
                    "p_appointment_id": str(appointment["id"]),
                    "p_error_code": None,
                    "p_error_message": None,
                    "p_claim_token": claim_token,
                },
            )
            counts["processed"] += 1
        except Exception as exc:  # el mensaje crudo no se registra ni persiste
            counts["retry_or_failed"] += 1
            await log_error_event(
                gateway, component="outbox_worker", stage="booking_continuation",
                error_code=_result_error_code(exc), message="Fallo controlado durante la continuación de reserva.",
                severity="warning", retryable=True,
                request_id=row.get("request_id") if isinstance(row, dict) else None,
                dealer_id=row.get("dealer_id") if isinstance(row, dict) else None,
                correlation_id=str(row.get("correlation_id") or "") or None if isinstance(row, dict) else None,
            )
            if not outbox_id or not claim_token:
                counts["claim_errors"] += 1
                logger.error("Se omitió una fila reclamada malformada; revisar datos de outbox.")
                continue
            try:
                await gateway.rpc(
                    "record_booking_continuation_result",
                    {
                        "p_outbox_id": outbox_id,
                        "p_success": False,
                        "p_appointment_id": None,
                        "p_error_code": _result_error_code(exc),
                        "p_error_message": "Fallo controlado durante la continuación de reserva.",
                        "p_claim_token": claim_token,
                    },
                )
            except Exception:
                counts["claim_errors"] += 1
                logger.error("No se pudo registrar el resultado del worker; el lease permitirá recuperación.")
                await log_error_event(
                    gateway, component="outbox_worker", stage="record_result", error_code="OUTBOX_RESULT_NOT_RECORDED",
                    message="No se pudo registrar el resultado del worker; el lease permitirá recuperación.",
                    severity="error", retryable=True, request_id=row.get("request_id") if isinstance(row, dict) else None,
                )
    return counts


BURNED_DETECTION_EVERY_SECONDS = 60
AUDIT_PURGE_EVERY_SECONDS = 24 * 60 * 60
N8N_COLLECT_EVERY_SECONDS = 60
FINDINGS_EVERY_SECONDS = 5 * 60
# Agente de monitoreo (migración 032): primera ejecución 5 min después de arrancar el worker.
MONITORING_AGENT_FIRST_DELAY_SECONDS = 5 * 60


async def run_booking_outbox_worker(*, interval_seconds: int = 5, batch_size: int = 10) -> None:
    """Proceso de polling opcional; puede operarse como servicio interno independiente.

    Además, cada minuto registra citas quemadas (migración 026) para que el tablero use datos medidos.
    """
    last_burned_check = 0.0
    last_audit_purge = 0.0
    last_n8n_collect = 0.0
    last_findings = 0.0
    loop = asyncio.get_running_loop()
    agent_cfg = agent_settings()
    last_agent = loop.time() - agent_cfg.every_seconds + MONITORING_AGENT_FIRST_DELAY_SECONDS
    while True:
        gateway = None
        try:
            gateway = SupabaseGateway(get_settings())
            counts = await process_booking_outbox_batch(gateway=gateway, limit=batch_size)
            if counts["claimed"]:
                logger.info("Lote outbox completado: claimed=%d processed=%d retry_or_failed=%d", counts["claimed"], counts["processed"], counts["retry_or_failed"])
        except Exception as exc:
            logger.exception("No se pudo reclamar el lote outbox; se reintentará en el siguiente ciclo.")
            await log_error_event(
                gateway, component="outbox_worker", stage="claim_batch", error_code=type(exc).__name__,
                message="No se pudo reclamar el lote outbox; se reintentará en el siguiente ciclo.", retryable=True,
            )
        if gateway is not None and loop.time() - last_burned_check >= BURNED_DETECTION_EVERY_SECONDS:
            last_burned_check = loop.time()
            burned = await run_burned_detection(gateway)
            if burned:
                logger.info("Citas quemadas registradas: %d", burned)
        # Consola de auditoría (migración 028): solo si hay llave de lectura de n8n configurada.
        if gateway is not None and n8n_settings()[1] and loop.time() - last_n8n_collect >= N8N_COLLECT_EVERY_SECONDS:
            last_n8n_collect = loop.time()
            collected = await collect_once(gateway)
            if collected.get("leidas"):
                logger.info("Colector n8n: %s", collected)
        # Hallazgos por reglas (migración 029) sobre las últimas 24 h.
        if gateway is not None and loop.time() - last_findings >= FINDINGS_EVERY_SECONDS:
            last_findings = loop.time()
            findings = await run_findings_detection(gateway)
            logger.info("Reglas de hallazgos ejecutadas: %s hallazgo(s) actualizados.", findings)
        # Agente de monitoreo con Gemini: solo con MONITORING_AGENT_ENABLED=1 y GEMINI_API_KEY.
        if (gateway is not None and agent_cfg.enabled and agent_cfg.api_key
                and loop.time() - last_agent >= agent_cfg.every_seconds):
            last_agent = loop.time()
            agent_result = await run_monitoring_agent(gateway, agent_cfg)
            logger.info("Agente de monitoreo: %s", agent_result)
        if gateway is not None and loop.time() - last_audit_purge >= AUDIT_PURGE_EVERY_SECONDS:
            last_audit_purge = loop.time()
            purged = await purge_expired_audit(gateway)
            if purged:
                logger.info("Eventos de auditoría vencidos eliminados: %d", purged)
        await asyncio.sleep(max(1, interval_seconds))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Worker de booking_continuation_outbox (y tareas de auditoría en modo --loop).")
    parser.add_argument("--loop", action="store_true",
                        help="Proceso continuo: cola cada --interval s; quemadas y colector n8n cada 60 s; hallazgos cada 5 min; agente de monitoreo cada MONITORING_AGENT_EVERY_HOURS horas (5 por defecto) si está activo; purga diaria.")
    parser.add_argument("--interval", type=int, default=5, help="Segundos entre pasadas de la cola en modo --loop.")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if args.loop:
        logger.info("Worker en modo continuo (intervalo %d s).", max(1, args.interval))
        asyncio.run(run_booking_outbox_worker(interval_seconds=args.interval))
        return 0
    try:
        counts = asyncio.run(process_booking_outbox_batch())
    except (RuntimeError, SupabaseAPIError):
        logger.error("No se pudo ejecutar una pasada del worker outbox.")
        return 1
    print("booking_outbox_batch=" + ",".join(f"{key}:{value}" for key, value in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
