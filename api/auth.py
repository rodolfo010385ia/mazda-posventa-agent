"""Autenticación y autorización por sucursal reutilizando Supabase Auth y token interno."""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from fastapi import Depends, Header, status

from api.config import Settings, get_settings
from api.supabase_client import SupabaseAPIError, SupabaseGateway


@dataclass(frozen=True)
class ActorContext:
    """Identidad verificada en backend (nunca proporcionada libremente por el cliente)."""

    actor_type: Literal["advisor", "service"]
    user_id: UUID | None = None
    dealer_id: UUID | None = None
    role: str = "service"
    # Agencias adicionales activas (migración 025). `dealer_id` sigue siendo la principal.
    extra_dealer_ids: frozenset[UUID] = frozenset()

    @property
    def allowed_dealer_ids(self) -> frozenset[UUID]:
        base = {self.dealer_id} if self.dealer_id else set()
        return frozenset(base) | self.extra_dealer_ids


def get_gateway(settings: Settings = Depends(get_settings)) -> SupabaseGateway:
    return SupabaseGateway(settings)


async def load_advisor_dealer_assignments(gateway: SupabaseGateway, user_id: str) -> frozenset[UUID]:
    """Agencias adicionales activas del asesor.

    Falla en modo cerrado: si la tabla aún no existe en el ambiente (sin migración 025)
    o la consulta falla, el asesor conserva solo su agencia principal.
    """
    try:
        rows = await gateway.rest_get(
            "advisor_dealer_assignments",
            params={
                "select": "dealer_id",
                "user_id": f"eq.{user_id}",
                "is_active": "eq.true",
            },
        )
    except SupabaseAPIError:
        return frozenset()
    dealer_ids: set[UUID] = set()
    for row in rows or []:
        try:
            dealer_ids.add(UUID(str(row.get("dealer_id"))))
        except (TypeError, ValueError, AttributeError):
            continue
    return frozenset(dealer_ids)


async def require_authenticated_actor(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> ActorContext:
    """
    Exige autenticación válida mediante:
    1) JWT de Supabase Auth (`Authorization: Bearer <jwt>`) asociado a un perfil activo en `advisor_profiles`, o
    2) Token interno de servicio (`X-API-Key`) para workflows n8n / backend de canales.
    """
    if x_api_key:
        if settings.api_internal_token and hmac.compare_digest(x_api_key, settings.api_internal_token):
            return ActorContext(actor_type="service", user_id=None, dealer_id=None, role="service")
        raise SupabaseAPIError(
            status.HTTP_401_UNAUTHORIZED,
            "INVALID_API_KEY",
            "Credencial interna inválida.",
        )

    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if not token:
            raise SupabaseAPIError(
                status.HTTP_401_UNAUTHORIZED,
                "MISSING_TOKEN",
                "Token Bearer vacío.",
            )
        user_data = await gateway.verify_auth_user(token)
        user_id = user_data.get("id")
        if not user_id:
            raise SupabaseAPIError(
                status.HTTP_401_UNAUTHORIZED,
                "INVALID_TOKEN",
                "El token no contiene un identificador de usuario válido.",
            )

        profiles = await gateway.rest_get(
            "advisor_profiles",
            params={
                "select": "user_id,dealer_id,role,is_active",
                "user_id": f"eq.{user_id}",
                "is_active": "eq.true",
                "limit": "1",
            },
        )
        if not profiles:
            raise SupabaseAPIError(
                status.HTTP_403_FORBIDDEN,
                "ADVISOR_PROFILE_NOT_FOUND",
                "El usuario autenticado no tiene un perfil de asesor activo.",
            )

        profile = profiles[0]
        if profile.get("role") not in ("advisor", "admin") or not profile.get("dealer_id"):
            raise SupabaseAPIError(
                status.HTTP_403_FORBIDDEN,
                "INSUFFICIENT_PERMISSIONS",
                "El perfil no tiene permisos operativos sobre una sucursal.",
            )

        extra_dealer_ids = await load_advisor_dealer_assignments(gateway, str(profile["user_id"]))
        return ActorContext(
            actor_type="advisor",
            user_id=UUID(str(profile["user_id"])),
            dealer_id=UUID(str(profile["dealer_id"])),
            role=str(profile["role"]),
            extra_dealer_ids=extra_dealer_ids,
        )

    raise SupabaseAPIError(
        status.HTTP_401_UNAUTHORIZED,
        "AUTHENTICATION_REQUIRED",
        "Se requiere autenticación Bearer (Supabase Auth) o X-API-Key interna.",
    )


def enforce_dealer_isolation(actor: ActorContext, target_dealer_id: UUID) -> None:
    """Impide que un asesor acceda o modifique recursos de otra sucursal."""
    if actor.actor_type == "advisor" and target_dealer_id not in actor.allowed_dealer_ids:
        raise SupabaseAPIError(
            status.HTTP_403_FORBIDDEN,
            "DEALER_ISOLATION_VIOLATION",
            "No tiene permisos para operar sobre otra sucursal.",
        )
