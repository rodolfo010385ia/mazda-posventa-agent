"""Comando del colector de ejecuciones n8n para la Consola de auditoría (migración 028).

Uso:
    python -m api.jobs.collect_n8n_executions          # una pasada
    python -m api.jobs.collect_n8n_executions --loop   # cada 60 s

Requiere N8N_API_KEY (llave de solo lectura) y, opcionalmente, N8N_API_BASE.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys

from api.config import get_settings
from api.n8n_collector import collect_once
from api.supabase_client import SupabaseGateway

logger = logging.getLogger("api.jobs.collect_n8n_executions")


async def run(loop: bool, interval: int, max_executions: int) -> dict:
    gateway = SupabaseGateway(get_settings())
    while True:
        counts = await collect_once(gateway, max_executions=max_executions)
        if counts.get("leidas") or counts.get("error") or counts.get("sin_llave"):
            logger.info("Colector n8n: %s", counts)
        if not loop:
            return counts
        await asyncio.sleep(max(10, interval))


def main() -> int:
    parser = argparse.ArgumentParser(description="Colector de ejecuciones n8n → audit_events")
    parser.add_argument("--loop", action="store_true")
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--max", type=int, default=50, dest="max_executions")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    counts = asyncio.run(run(args.loop, args.interval, args.max_executions))
    print(json.dumps(counts, ensure_ascii=False))
    return 1 if counts.get("error") or counts.get("sin_llave") else 0


if __name__ == "__main__":
    sys.exit(main())
