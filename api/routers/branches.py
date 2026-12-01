"""Endpoints de sucursales (/api/v1/branches)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from api.auth import get_gateway
from api.schemas import BranchDetail, BranchSummary
from api.supabase_client import SupabaseAPIError, SupabaseGateway

router = APIRouter(prefix="/branches", tags=["Sucursales"])


async def resolve_branch(gateway: SupabaseGateway, branch_id: str) -> dict[str, Any]:
    """Resuelve una sucursal por UUID o por código (ej. SYN-064)."""
    cleaned = branch_id.strip()
    if not cleaned:
        raise SupabaseAPIError(status.HTTP_400_BAD_REQUEST, "INVALID_BRANCH_ID", "Identificador de sucursal vacío.")

    try:
        parsed_uuid = UUID(cleaned)
        filter_key = ("id", f"eq.{parsed_uuid}")
    except ValueError:
        filter_key = ("code", f"eq.{cleaned.upper()}")

    rows = await gateway.rest_get(
        "dealers",
        params={
            "select": "id,code,name,state,city,address,postal_code,phone,email,timezone,is_active,created_at",
            filter_key[0]: filter_key[1],
            "limit": "1",
        },
    )
    if not rows:
        raise SupabaseAPIError(status.HTTP_404_NOT_FOUND, "BRANCH_NOT_FOUND", "Sucursal no encontrada.")
    return rows[0]


@router.get("", response_model=list[BranchSummary], summary="Listar sucursales habilitadas")
async def list_branches(
    state: str | None = Query(default=None, min_length=2, max_length=80),
    city: str | None = Query(default=None, min_length=2, max_length=80),
    postal_code: str | None = Query(default=None, min_length=2, max_length=12),
    include_inactive: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> list[BranchSummary]:
    params: list[tuple[str, str]] = [
        ("select", "id,code,name,state,city,address,postal_code,timezone,is_active"),
        ("order", "code.asc"),
        ("limit", str(limit)),
        ("offset", str(offset)),
    ]
    if not include_inactive:
        params.append(("is_active", "eq.true"))
    if state:
        params.append(("state", f"ilike.*{state.strip()}*"))
    if city:
        params.append(("city", f"ilike.*{city.strip()}*"))
    if postal_code:
        params.append(("postal_code", f"ilike.*{postal_code.strip()}*"))

    rows = await gateway.rest_get("dealers", params=params)
    return [BranchSummary(**row) for row in rows]


@router.get("/{branch_id}", response_model=BranchDetail, summary="Consultar detalle de sucursal")
async def get_branch_detail(
    branch_id: str,
    gateway: SupabaseGateway = Depends(get_gateway),
) -> BranchDetail:
    row = await resolve_branch(gateway, branch_id)
    return BranchDetail(**row)
