"""Punto de entrada de la API REST de disponibilidad por sucursal (/api/v1)."""

from __future__ import annotations

import logging
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from api.auth import get_gateway
from api.config import get_settings
from api.observability import (
    CORRELATION_HEADER,
    extract_request_ref,
    log_audit_event,
    log_error_event,
    parse_body,
    set_correlation_id,
    spawn_audit,
)
from api.rate_limit import InMemoryRateLimiter, build_rate_limit_middleware
from api.routers import appointments, approvals, availability, branches, client_errors, requests, services, slack, telemetry
from api.schemas import ErrorResponse, HealthResponse
from api.supabase_client import SupabaseGateway

# Estados HTTP que se registran en error_logs. 404 se omite (sondeos y consultas sin resultado).
LOGGED_HTTP_STATUSES = {400, 401, 403, 409, 410, 413, 422, 429}
logger = logging.getLogger("api.main")


def _log_gateway(request: Request):
    """Gateway de bitácora; respeta la sustitución de dependencias usada en pruebas."""
    override = request.app.dependency_overrides.get(get_gateway)
    if override is not None:
        try:
            return override()
        except Exception:  # noqa: BLE001
            return None
    cached = getattr(request.app.state, "log_gateway", None)
    if cached is not None:
        return cached
    try:
        gateway = SupabaseGateway(get_settings())
    except Exception:  # noqa: BLE001 - sin service_role no hay bitácora persistente
        gateway = None
    request.app.state.log_gateway = gateway
    return gateway


# Rutas que no se auditan (documentación y salud).
# /client-errors se registra como evento web propio (no se duplica como entrada de API).
AUDIT_SKIP_PATHS = ("/health", "/api/v1/docs", "/api/v1/redoc", "/api/v1/openapi.json", "/api/v1/client-errors")
AUDIT_BODY_TYPES = ("json", "text", "x-www-form-urlencoded", "html")


def _audit_component(path: str) -> str:
    if path.startswith("/api/v1/slack"):
        return "slack"
    if path.startswith("/api/v1/telemetry"):
        return "n8n"
    return "api"


def _audit_actor(request: Request) -> str:
    if request.headers.get("x-api-key"):
        return "servicio (X-API-Key)"
    if request.headers.get("x-slack-signature"):
        return "slack (firmado)"
    if (request.headers.get("authorization") or "").lower().startswith("bearer "):
        return "asesor (JWT)"
    return "anónimo"


async def _log_http_error(request: Request, status_code: int, error_code: str, message: str) -> None:
    if status_code not in LOGGED_HTTP_STATUSES and status_code < 500:
        return
    await log_error_event(
        _log_gateway(request),
        component="api",
        stage=f"{request.method} {request.url.path}",
        http_status=status_code,
        error_code=error_code,
        message=message,
        severity="error" if status_code >= 500 else "warning",
        retryable=status_code >= 500 or status_code == 429,
    )


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=getattr(logging, settings.log_level, logging.INFO))

    app = FastAPI(
        title="Mazda Posventa Agent — API de Disponibilidad por Sucursal",
        version="1.0.0",
        description=(
            "API REST centralizada (prototipo académico con datos sintéticos) para consultar "
            "sucursales, servicios, disponibilidad horaria, apartados temporales y citas en Supabase local."
        ),
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/v1/docs",
        redoc_url="/api/v1/redoc",
    )

    if settings.cors_allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_allowed_origins),
            allow_credentials=False,
            allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-API-Key", CORRELATION_HEADER],
            expose_headers=[CORRELATION_HEADER],
        )

    limiter = InMemoryRateLimiter(settings.rate_limit_per_minute)
    app.state.rate_limiter = limiter
    app.middleware("http")(build_rate_limit_middleware(limiter))

    # Auditoría (migración 027): entrada y salida completas de cada petición, sin bloquear la respuesta.
    # Queda dentro del middleware de correlación para heredar su X-Correlation-ID.
    @app.middleware("http")
    async def audit_middleware(request: Request, call_next):
        path = request.url.path
        if not path.startswith("/api/") or path.startswith(AUDIT_SKIP_PATHS):
            return await call_next(request)
        started = time.perf_counter()
        raw_in = await request.body()
        response = await call_next(request)
        ctype = (response.headers.get("content-type") or "").lower()
        raw_out = b""
        if any(t in ctype for t in AUDIT_BODY_TYPES):
            raw_out = b"".join([chunk async for chunk in response.body_iterator])
            response = Response(
                content=raw_out, status_code=response.status_code,
                headers=dict(response.headers), background=response.background,
            )
        duration = int((time.perf_counter() - started) * 1000)
        body_in = parse_body(raw_in, request.headers.get("content-type"))
        body_out = parse_body(raw_out, ctype) if raw_out else None
        request_id, request_number = extract_request_ref(body_in, body_out)
        status_code = response.status_code
        query = dict(request.query_params)
        coro = log_audit_event(
            _log_gateway(request),
            component=_audit_component(path),
            direction="inbound",
            operation=f"{request.method} {path}",
            level="error" if status_code >= 500 else ("warning" if status_code >= 400 else "info"),
            http_status=status_code,
            duration_ms=duration,
            request_id=request_id,
            request_number=request_number,
            actor=_audit_actor(request),
            n8n_execution_id=request.headers.get("x-n8n-execution-id"),
            payload_in={"query": query, "body": body_in} if query else body_in,
            payload_out=body_out,
            metadata={"user_agent": request.headers.get("user-agent", "")[:120], "content_type": ctype[:60]},
        )
        if getattr(request.app.state, "audit_inline", False):
            await coro
        else:
            spawn_audit(coro)
        return response

    # Externo al limitador: asigna X-Correlation-ID a toda respuesta y registra los 429.
    @app.middleware("http")
    async def correlation_middleware(request: Request, call_next):
        cid = set_correlation_id(request.headers.get(CORRELATION_HEADER))
        response = await call_next(request)
        response.headers[CORRELATION_HEADER] = cid
        if response.status_code == 429:
            await _log_http_error(request, 429, "RATE_LIMITED", "Límite de solicitudes por minuto excedido.")
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and "error_code" in exc.detail:
            payload = ErrorResponse(**exc.detail).model_dump()
        else:
            payload = ErrorResponse(
                error_code="HTTP_ERROR",
                message=str(exc.detail),
                detail=None,
            ).model_dump()
        await _log_http_error(request, exc.status_code, str(payload.get("error_code")), str(payload.get("message")))
        return JSONResponse(status_code=exc.status_code, content=payload)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        payload = ErrorResponse(
            error_code="VALIDATION_ERROR",
            message="Parámetros o cuerpo de solicitud inválidos.",
            detail=str(exc.errors()[:3]),
        ).model_dump()
        # Solo se registran ubicación y tipo del error de validación, nunca los valores enviados.
        fields = ", ".join(
            f"{'.'.join(str(p) for p in err.get('loc', ())[1:])}:{err.get('type', '')}" for err in exc.errors()[:5]
        )
        await _log_http_error(request, 422, "VALIDATION_ERROR", f"Validación rechazada en {fields or 'cuerpo'}")
        return JSONResponse(status_code=422, content=payload)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Error no controlado en %s %s", request.method, request.url.path)
        await _log_http_error(request, 500, "UNHANDLED_ERROR", f"{type(exc).__name__} no controlado.")
        payload = ErrorResponse(
            error_code="INTERNAL_ERROR",
            message="Error interno. Comparte el código de referencia con soporte.",
            detail=None,
        ).model_dump()
        return JSONResponse(status_code=500, content=payload)

    @app.get("/health", response_model=HealthResponse, tags=["Salud"])
    async def health_check() -> HealthResponse:
        return HealthResponse()

    api_v1_prefix = "/api/v1"
    app.include_router(branches.router, prefix=api_v1_prefix)
    app.include_router(services.router, prefix=api_v1_prefix)
    app.include_router(requests.router, prefix=api_v1_prefix)
    app.include_router(availability.router, prefix=api_v1_prefix)
    app.include_router(approvals.router, prefix=api_v1_prefix)
    app.include_router(slack.router, prefix=api_v1_prefix)
    app.include_router(appointments.router, prefix=api_v1_prefix)
    app.include_router(telemetry.router, prefix=api_v1_prefix)
    app.include_router(client_errors.router, prefix=api_v1_prefix)

    return app


app = create_app()
