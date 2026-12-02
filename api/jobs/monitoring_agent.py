"""Ejecuta una vez el agente de monitoreo (Fase 4 de la Consola de auditoría).

Uso: `python -m api.jobs.monitoring_agent [--force] [--horas N]`.
Requiere `GEMINI_API_KEY`; sin `--force` también exige `MONITORING_AGENT_ENABLED=1`.
En modo continuo lo ejecuta el worker (`api.jobs.process_booking_outbox --loop`).
"""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import replace

from api.config import get_settings
from api.monitoring_agent import agent_settings, run_monitoring_agent
from api.supabase_client import SupabaseGateway


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Agente de monitoreo: analiza el periodo con Gemini y propone hallazgos.")
    parser.add_argument("--force", action="store_true", help="Ejecuta aunque MONITORING_AGENT_ENABLED no esté activo.")
    parser.add_argument("--horas", type=int, default=None, help="Ventana a analizar (1–168 h).")
    args = parser.parse_args(argv)
    settings = agent_settings()
    if args.horas:
        settings = replace(settings, window_hours=max(1, min(args.horas, 168)))
    result = asyncio.run(run_monitoring_agent(SupabaseGateway(get_settings()), settings, force=args.force))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("estado") in {"ok", "sin_hallazgos", "deshabilitado"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
