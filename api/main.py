"""Punto de entrada de la API REST de disponibilidad por sucursal (/api/v1)."""

from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.config import get_settings
from api.rate_limit import InMemoryRateLimiter, build_rate_limit_middleware
from api.routers import appointments, approvals, availability, branches, requests, services, slack
from api.schemas import ErrorResponse, HealthResponse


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
            allow_headers=["Authorization", "Content-Type", "X-API-Key"],
        )

    limiter = InMemoryRateLimiter(settings.rate_limit_per_minute)
    app.state.rate_limiter = limiter
    app.middleware("http")(build_rate_limit_middleware(limiter))

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and "error_code" in exc.detail:
            payload = ErrorResponse(**exc.detail).model_dump()
        else:
            payload = ErrorResponse(
                error_code="HTTP_ERROR",
                message=str(exc.detail),
                detail=None,
            ).model_dump()
        return JSONResponse(status_code=exc.status_code, content=payload)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        payload = ErrorResponse(
            error_code="VALIDATION_ERROR",
            message="Parámetros o cuerpo de solicitud inválidos.",
            detail=str(exc.errors()[:3]),
        ).model_dump()
        return JSONResponse(status_code=422, content=payload)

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

    return app


app = create_app()
