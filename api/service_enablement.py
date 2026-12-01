"""Validación servicio ↔ agencia (dealer_services) y alternativas para el cliente.

La RPC `create_draft_service_request` ya rechaza un servicio deshabilitado con P0001, pero el
error llegaba al canal como `AVAILABILITY_CONFLICT` y la IA ya había ofrecido horarios. Este módulo
permite validar antes de ofrecer horarios y antes de crear el borrador, con un código propio
(`SERVICE_NOT_ENABLED`) y alternativas reales: otro servicio de la misma categoría en la agencia u
otra agencia activa que sí ofrece el servicio. Los mensajes usan nombres comerciales, nunca claves.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import status

from api.supabase_client import SupabaseAPIError, SupabaseGateway

SERVICE_NOT_ENABLED = "SERVICE_NOT_ENABLED"
MAX_ALTERNATIVES = 3


async def resolve_service(
    gateway: SupabaseGateway,
    service_id: str | None = None,
    service_code: str | None = None,
) -> dict[str, Any] | None:
    """Obtiene el servicio del catálogo por UUID o código; None si no existe."""
    params: dict[str, str] = {"select": "id,code,name,service_category,is_active", "limit": "1"}
    if service_id:
        params["id"] = f"eq.{service_id}"
    elif service_code and service_code.strip():
        params["code"] = f"eq.{service_code.strip().upper()}"
    else:
        return None
    rows = await gateway.rest_get("services", params=params)
    return rows[0] if rows else None


async def is_service_enabled(gateway: SupabaseGateway, dealer_id: str, service: dict[str, Any]) -> bool:
    """True solo si el servicio está activo en el catálogo y habilitado en la agencia."""
    if not service.get("is_active"):
        return False
    rows = await gateway.rest_get(
        "dealer_services",
        params={
            "select": "is_active",
            "dealer_id": f"eq.{dealer_id}",
            "service_id": f"eq.{service['id']}",
            "limit": "1",
        },
    )
    return bool(rows and rows[0].get("is_active"))


def _branch_label(dealer: dict[str, Any]) -> str:
    place = ", ".join(p for p in (dealer.get("city"), dealer.get("state")) if p)
    return f"{dealer.get('name')} ({place})" if place else str(dealer.get("name"))


async def find_service_alternatives(
    gateway: SupabaseGateway,
    branch: dict[str, Any],
    service: dict[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    """Alternativas reales: servicios de la misma categoría en la agencia y agencias que sí lo ofrecen.

    Si una consulta falla se devuelve la lista vacía: la causa del rechazo sigue siendo válida.
    """
    same_branch: list[dict[str, Any]] = []
    other_branches: list[dict[str, Any]] = []

    if service.get("is_active"):
        try:
            rows = await gateway.rest_get(
                "dealer_services",
                # Todas las agencias activas que lo habilitan (catálogo sintético < 200) para
                # priorizar las del mismo estado sin depender del orden de PostgREST.
                params={
                    "select": "dealer_id,dealers!inner(code,name,city,state,is_active)",
                    "service_id": f"eq.{service['id']}",
                    "is_active": "eq.true",
                    "dealers.is_active": "eq.true",
                    "limit": "200",
                },
            )
            dealers = [
                r["dealers"]
                for r in rows
                if isinstance(r.get("dealers"), dict)
                and r["dealers"].get("is_active")
                and str(r.get("dealer_id")) != str(branch["id"])
            ]
            dealers.sort(key=lambda d: (d.get("state") != branch.get("state"), str(d.get("code"))))
            other_branches = [
                {"dealer_code": d["code"], "dealer_name": d["name"], "city": d.get("city"), "state": d.get("state")}
                for d in dealers[:MAX_ALTERNATIVES]
            ]
        except SupabaseAPIError:
            other_branches = []

    try:
        rows = await gateway.rest_get(
            "dealer_services",
            params={
                "select": "service_id,services(code,name,service_category,is_active)",
                "dealer_id": f"eq.{branch['id']}",
                "is_active": "eq.true",
                "limit": "100",
            },
        )
        services = [
            r["services"]
            for r in rows
            if isinstance(r.get("services"), dict)
            and r["services"].get("is_active")
            and r["services"].get("service_category") == service.get("service_category")
            and r["services"].get("code") != service.get("code")
        ]
        services.sort(key=lambda s: str(s.get("code")))
        same_branch = [
            {"service_code": s["code"], "service_name": s["name"], "service_category": s["service_category"]}
            for s in services[:MAX_ALTERNATIVES]
        ]
    except SupabaseAPIError:
        same_branch = []

    return {"same_branch_services": same_branch, "other_branches": other_branches}


def build_service_not_enabled_message(
    branch: dict[str, Any],
    service: dict[str, Any] | None,
    alternatives: dict[str, list[dict[str, Any]]],
) -> str:
    """Mensaje al cliente con la causa real y alternativas (sin claves internas SYN-*)."""
    service_name = (service or {}).get("name") or "El servicio solicitado"
    msg = f"{service_name} no está habilitado en {_branch_label(branch)}, por eso no podemos apartar ese horario."
    options: list[str] = []
    others = alternatives.get("other_branches") or []
    if others:
        names = "; ".join(
            _branch_label({"name": o["dealer_name"], "city": o.get("city"), "state": o.get("state")}) for o in others
        )
        options.append(f"agendarlo en otra agencia que sí lo ofrece: {names}")
    same = alternatives.get("same_branch_services") or []
    if same:
        options.append("elegir otro servicio disponible en esta agencia: " + ", ".join(s["service_name"] for s in same))
    if options:
        msg += " Puedes " + " o ".join(options) + "."
    else:
        msg += " Indícame si deseas consultar otra agencia o comunícate con Soporte Servicio Mazda."
    return msg


async def raise_if_service_not_enabled(
    gateway: SupabaseGateway,
    branch: dict[str, Any],
    service_id: str | None = None,
    service_code: str | None = None,
) -> dict[str, Any] | None:
    """Valida servicio ↔ agencia antes del borrador; 409 SERVICE_NOT_ENABLED con alternativas.

    Devuelve el servicio resuelto (o None si no se indicó servicio). Un servicio inexistente se
    deja pasar para que la RPC conserve su validación y su mensaje.
    """
    if not service_id and not (service_code and service_code.strip()):
        return None
    service = await resolve_service(gateway, service_id=service_id, service_code=service_code)
    if service is None:
        return None
    if await is_service_enabled(gateway, str(branch["id"]), service):
        return service
    alternatives = await find_service_alternatives(gateway, branch, service)
    raise SupabaseAPIError(
        status.HTTP_409_CONFLICT,
        SERVICE_NOT_ENABLED,
        build_service_not_enabled_message(branch, service, alternatives),
        detail=json.dumps(
            {"dealer_code": branch.get("code"), "service_code": service.get("code"), **alternatives},
            ensure_ascii=False,
        ),
    )
