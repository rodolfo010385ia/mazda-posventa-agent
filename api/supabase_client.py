"""Cliente HTTP hacia Supabase local (PostgREST y Auth) con manejo uniforme de errores."""

from __future__ import annotations

from typing import Any

import httpx
from fastapi import HTTPException, status

from api.config import Settings


class SupabaseAPIError(HTTPException):
    """Error HTTP mapeado desde Supabase/PostgREST."""

    def __init__(self, status_code: int, error_code: str, message: str, detail: str | None = None):
        super().__init__(
            status_code=status_code,
            detail={"error_code": error_code, "message": message, "detail": detail},
        )


def map_postgrest_error(response: httpx.Response) -> SupabaseAPIError:
    """Traduce códigos SQLSTATE/PostgREST a errores HTTP coherentes sin filtrar secretos."""
    try:
        payload = response.json()
    except ValueError:
        payload = {"message": response.text[:300]}

    pg_code = str(payload.get("code") or "")
    pg_msg = str(payload.get("message") or "Error en operación de base de datos")

    if pg_code == "P0002":
        return SupabaseAPIError(status.HTTP_404_NOT_FOUND, "RESOURCE_NOT_FOUND", pg_msg)
    if pg_code == "23505":
        return SupabaseAPIError(status.HTTP_409_CONFLICT, "DUPLICATE_CONFLICT", pg_msg)
    if pg_code in {"23503", "23514", "22023", "22P02"}:
        return SupabaseAPIError(422, "VALIDATION_ERROR", pg_msg)
    if pg_code == "P0001":
        lowered = pg_msg.lower()
        if any(word in lowered for word in ("capacidad", "expirado", "cierre", "deshabilitado", "no coincide")):
            return SupabaseAPIError(status.HTTP_409_CONFLICT, "AVAILABILITY_CONFLICT", pg_msg)
        return SupabaseAPIError(status.HTTP_400_BAD_REQUEST, "BUSINESS_RULE_ERROR", pg_msg)
    if pg_code == "42501" or response.status_code in (401, 403):
        return SupabaseAPIError(status.HTTP_403_FORBIDDEN, "FORBIDDEN", "Acceso denegado por Supabase.")

    if response.status_code == 404:
        return SupabaseAPIError(status.HTTP_404_NOT_FOUND, "RESOURCE_NOT_FOUND", pg_msg)
    if response.status_code == 400:
        return SupabaseAPIError(status.HTTP_400_BAD_REQUEST, "BAD_REQUEST", pg_msg)

    return SupabaseAPIError(
        status.HTTP_502_BAD_GATEWAY,
        "UPSTREAM_DB_ERROR",
        "Error al comunicarse con Supabase.",
    )


class SupabaseGateway:
    """Encapsula llamadas REST y RPC hacia Supabase usando service_role exclusivamente en backend."""

    def __init__(self, settings: Settings):
        self.settings = settings
        if not settings.supabase_service_role_key:
            raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY no está configurada en el entorno.")

    def _service_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "apikey": self.settings.supabase_service_role_key,
            "Authorization": f"Bearer {self.settings.supabase_service_role_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if extra:
            headers.update(extra)
        return headers

    async def rest_get(
        self,
        resource: str,
        params: list[tuple[str, str]] | dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        url = f"{self.settings.rest_url}/{resource.lstrip('/')}"
        try:
            async with httpx.AsyncClient(timeout=self.settings.supabase_timeout_seconds) as client:
                resp = await client.get(url, headers=self._service_headers(), params=params)
        except httpx.HTTPError as exc:
            raise SupabaseAPIError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "SUPABASE_UNAVAILABLE",
                "No fue posible conectar con Supabase.",
            ) from exc

        if resp.status_code >= 400:
            raise map_postgrest_error(resp)
        data = resp.json()
        return data if isinstance(data, list) else [data]

    async def rpc(self, function_name: str, payload: dict[str, Any] | None = None) -> Any:
        url = f"{self.settings.rest_url}/rpc/{function_name}"
        try:
            async with httpx.AsyncClient(timeout=self.settings.supabase_timeout_seconds) as client:
                resp = await client.post(url, headers=self._service_headers(), json=payload or {})
        except httpx.HTTPError as exc:
            raise SupabaseAPIError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "SUPABASE_UNAVAILABLE",
                "No fue posible conectar con Supabase.",
            ) from exc

        if resp.status_code >= 400:
            raise map_postgrest_error(resp)
        return resp.json()

    async def verify_auth_user(self, bearer_token: str) -> dict[str, Any]:
        """Valida un JWT contra Supabase Auth (/auth/v1/user) usando ANON_KEY."""
        if not self.settings.supabase_anon_key:
            raise SupabaseAPIError(
                status.HTTP_500_INTERNAL_SERVER_ERROR,
                "AUTH_NOT_CONFIGURED",
                "SUPABASE_ANON_KEY no está configurada.",
            )
        url = f"{self.settings.auth_url}/user"
        headers = {
            "apikey": self.settings.supabase_anon_key,
            "Authorization": f"Bearer {bearer_token}",
        }
        try:
            async with httpx.AsyncClient(timeout=self.settings.supabase_timeout_seconds) as client:
                resp = await client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            raise SupabaseAPIError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "AUTH_UNAVAILABLE",
                "No fue posible validar la sesión con Supabase Auth.",
            ) from exc

        if resp.status_code != 200:
            raise SupabaseAPIError(
                status.HTTP_401_UNAUTHORIZED,
                "INVALID_TOKEN",
                "Token de sesión inválido o expirado.",
            )
        return resp.json()
