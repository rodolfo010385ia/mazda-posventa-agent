"""Limitador de tasa en memoria por IP para protección básica contra abuso."""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse


class InMemoryRateLimiter:
    """Ventana deslizante de 60 segundos por dirección IP."""

    def __init__(self, limit_per_minute: int):
        self.limit_per_minute = limit_per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def is_allowed(self, client_key: str) -> tuple[bool, int]:
        if self.limit_per_minute <= 0:
            return True, 0

        now = time.monotonic()
        cutoff = now - 60.0
        bucket = self._hits[client_key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()

        if len(bucket) >= self.limit_per_minute:
            retry_after = max(1, int(60 - (now - bucket[0])))
            return False, retry_after

        bucket.append(now)
        return True, 0

    def reset(self) -> None:
        self._hits.clear()


def build_rate_limit_middleware(limiter: InMemoryRateLimiter):
    async def rate_limit_middleware(request: Request, call_next):
        if request.url.path in ("/health", "/docs", "/openapi.json", "/redoc"):
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"
        allowed, retry_after = limiter.is_allowed(client_ip)
        if not allowed:
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": str(retry_after)},
                content={
                    "error_code": "RATE_LIMIT_EXCEEDED",
                    "message": "Demasiadas solicitudes en un minuto. Intente nuevamente más tarde.",
                    "detail": None,
                },
            )
        return await call_next(request)

    return rate_limit_middleware
