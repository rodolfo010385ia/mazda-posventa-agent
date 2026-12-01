"""Comando ejecutable para expirar apartados temporales vencidos vía expire_stale_slot_holds()."""

from __future__ import annotations

import asyncio
import json
import logging
import sys

from api.config import get_settings
from api.observability import log_error_event, purge_expired_audit, run_burned_detection
from api.supabase_client import SupabaseAPIError, SupabaseGateway

logger = logging.getLogger("api.jobs.expire_holds")


async def run_expire_holds() -> int:
    settings = get_settings()
    gateway = SupabaseGateway(settings)
    try:
        expired_count = await gateway.rpc("expire_stale_slot_holds", payload={})
    except Exception as exc:
        await log_error_event(
            gateway, component="expire_holds_job", stage="expire_stale_slot_holds",
            error_code=type(exc).__name__, message="Fallo al expirar apartados vencidos.", retryable=True,
        )
        raise
    # Tras expirar apartados se registran las citas quemadas (idempotente).
    await run_burned_detection(gateway)
    # Retención de 30 días de la Consola de auditoría (migración 027).
    await purge_expired_audit(gateway)
    return int(expired_count or 0)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    try:
        expired = asyncio.run(run_expire_holds())
    except (RuntimeError, SupabaseAPIError) as exc:
        logger.error("Error al expirar holds vencidos: %s", getattr(exc, "detail", str(exc)))
        return 1

    logger.info("Limpieza de holds completada: expired_count=%d", expired)
    print(json.dumps({"status": "ok", "expired_holds": expired}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
