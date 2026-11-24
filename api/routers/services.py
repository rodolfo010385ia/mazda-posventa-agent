"""Endpoints del catálogo maestro de servicios y servicios por sucursal."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query

from api.auth import get_gateway
from api.routers.branches import resolve_branch
from api.schemas import BranchServiceItem, ServiceCatalogItem
from api.supabase_client import SupabaseGateway

router = APIRouter(tags=["Servicios"])


@router.get("/services", response_model=list[ServiceCatalogItem], summary="Consultar catálogo de servicios")
async def list_services(
    category: Literal["preventive", "corrective"] | None = Query(default=None),
    only_active: bool = Query(default=True),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> list[ServiceCatalogItem]:
    params: list[tuple[str, str]] = [
        ("select", "id,code,name,service_category,description,default_duration_minutes,requires_parts_check,is_active"),
        ("order", "code.asc"),
    ]
    if only_active:
        params.append(("is_active", "eq.true"))
    if category:
        params.append(("service_category", f"eq.{category}"))

    rows = await gateway.rest_get("services", params=params)
    return [ServiceCatalogItem(**row) for row in rows]


@router.get(
    "/branches/{branch_id}/services",
    response_model=list[BranchServiceItem],
    summary="Consultar servicios habilitados en una sucursal",
)
async def list_branch_services(
    branch_id: str,
    category: Literal["preventive", "corrective"] | None = Query(default=None),
    include_inactive: bool = Query(default=False),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> list[BranchServiceItem]:
    branch = await resolve_branch(gateway, branch_id)
    params: list[tuple[str, str]] = [
        (
            "select",
            "dealer_id,service_id,is_active,max_concurrent_capacity,duration_minutes_override,"
            "services(code,name,service_category,description,default_duration_minutes,requires_parts_check,is_active)",
        ),
        ("dealer_id", f"eq.{branch['id']}"),
    ]
    if not include_inactive:
        params.append(("is_active", "eq.true"))

    rows = await gateway.rest_get("dealer_services", params=params)
    items: list[BranchServiceItem] = []
    for row in rows:
        svc = row.get("services") or {}
        if not include_inactive and not svc.get("is_active", True):
            continue
        if category and svc.get("service_category") != category:
            continue
        default_dur = int(svc["default_duration_minutes"])
        override_dur = row.get("duration_minutes_override")
        items.append(
            BranchServiceItem(
                dealer_id=row["dealer_id"],
                service_id=row["service_id"],
                service_code=svc["code"],
                service_name=svc["name"],
                service_category=svc["service_category"],
                description=svc.get("description"),
                default_duration_minutes=default_dur,
                duration_minutes_override=override_dur,
                effective_duration_minutes=int(override_dur or default_dur),
                requires_parts_check=bool(svc["requires_parts_check"]),
                max_concurrent_capacity=int(row["max_concurrent_capacity"]),
                is_active=bool(row["is_active"]) and bool(svc.get("is_active", True)),
            )
        )
    items.sort(key=lambda item: item.service_code)
    return items
