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


def map_rpc_error_payload(payload: Any, fallback_status: int = status.HTTP_400_BAD_REQUEST) -> SupabaseAPIError | None:
    """Extrae un error HTTP estructurado cuando un RPC retorna {ok: false, error: {...}}."""
    if not (isinstance(payload, dict) and payload.get("ok") is False and isinstance(payload.get("error"), dict)):
        return None
    err_obj = payload["error"]
    raw_status = payload.get("http_status") or fallback_status
    try:
        mapped_status = int(raw_status)
    except (TypeError, ValueError):
        mapped_status = fallback_status
    if mapped_status < 400 or mapped_status >= 500:
        mapped_status = status.HTTP_400_BAD_REQUEST
    return SupabaseAPIError(
        mapped_status,
        str(err_obj.get("code") or "BUSINESS_RULE_ERROR"),
        str(err_obj.get("message_es") or err_obj.get("message") or "Error en operación de base de datos"),
    )


def map_postgrest_error(response: httpx.Response) -> SupabaseAPIError:
    """Traduce códigos SQLSTATE/PostgREST a errores HTTP coherentes sin filtrar secretos."""
    try:
        payload = response.json()
    except ValueError:
        payload = {"message": response.text[:300]}

    pg_code = str(payload.get("code") or "")
    pg_msg = str(payload.get("message") or "Error en operación de base de datos")

    rpc_err = map_rpc_error_payload(payload, response.status_code)
    if rpc_err is not None:
        return rpc_err

    if pg_code == "P0002":
        return SupabaseAPIError(status.HTTP_404_NOT_FOUND, "RESOURCE_NOT_FOUND", pg_msg)
    if pg_code == "23505":
        return SupabaseAPIError(status.HTTP_409_CONFLICT, "DUPLICATE_CONFLICT", pg_msg)
    if pg_code in {"23503", "23514", "22023", "22P02"}:
        return SupabaseAPIError(422, "VALIDATION_ERROR", pg_msg)
    if pg_code == "P0001":
        lowered = pg_msg.lower()
        # Rechazo de create_draft_service_request: el servicio no está habilitado en la agencia.
        # No es un conflicto de horario; se distingue para responder con causa y alternativas.
        if lowered.strip().rstrip(".") == "servicio no habilitado en la sucursal":
            return SupabaseAPIError(status.HTTP_409_CONFLICT, "SERVICE_NOT_ENABLED", pg_msg)
        conflict_terms = (
            "capacidad",
            "expirado",
            "cierre",
            "deshabilitado",
            "habilitado",
            "no coincide",
            "inactiv",
            "consumida",
            "reemplazada",
            "cancelada",
            "liberado",
            "no es válido",
            "no está en estado",
            "pending_approval",
            "agotada",
            "hold_token ya fue",
        )
        if any(word in lowered for word in conflict_terms):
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
        key = self.settings.supabase_service_role_key
        headers = {
            "apikey": key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        # Las claves nuevas `sb_secret_*` no son JWT y se autentican solo mediante `apikey`.
        if not key.startswith("sb_secret_"):
            headers["Authorization"] = f"Bearer {key}"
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

    async def rest_insert(self, resource: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
        url = f"{self.settings.rest_url}/{resource.lstrip('/')}"
        try:
            async with httpx.AsyncClient(timeout=self.settings.supabase_timeout_seconds) as client:
                resp = await client.post(
                    url,
                    headers=self._service_headers({"Prefer": "return=representation"}),
                    json=payload,
                )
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

    async def rest_patch(
        self,
        resource: str,
        params: list[tuple[str, str]] | dict[str, str],
        payload: dict[str, Any],
    ) -> list[dict[str, Any]]:
        url = f"{self.settings.rest_url}/{resource.lstrip('/')}"
        try:
            async with httpx.AsyncClient(timeout=self.settings.supabase_timeout_seconds) as client:
                resp = await client.patch(
                    url,
                    headers=self._service_headers({"Prefer": "return=representation"}),
                    params=params,
                    json=payload,
                )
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
