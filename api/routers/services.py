"""Endpoints del catálogo maestro de servicios, mantenimiento S1–S12 y servicios por sucursal."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query

from api.auth import get_gateway
from api.routers.branches import resolve_branch
from api.schemas import BranchServiceItem, MaintenanceCatalogItem, ServiceCatalogItem
from api.supabase_client import SupabaseAPIError, SupabaseGateway

router = APIRouter(tags=["Servicios"])

# Respaldo referencial sintético en caso de que la BD remota aún no aplique migración 018.
FALLBACK_SERVICE_METADATA: dict[str, dict[str, Any]] = {
    "SRV-PREV-10K": {"service_modality": "standard", "interval_km": 10000, "interval_months": 12, "estimated_price_mxn": 3050.0, "price_notes": "Referencia informativa (semi-sintético; aceite sintético aprox. $3,350 MXN)."},
    "SRV-PREV-20K": {"service_modality": "standard", "interval_km": 20000, "interval_months": 24, "estimated_price_mxn": 4950.0, "price_notes": "Referencia informativa (semi-sintético; aceite sintético aprox. $5,350 MXN)."},
    "SRV-PREV-30K": {"service_modality": "standard", "interval_km": 30000, "interval_months": 36, "estimated_price_mxn": 3050.0, "price_notes": "Referencia informativa (semi-sintético; aceite sintético aprox. $3,350 MXN)."},
    "SRV-PREV-40K": {"service_modality": "standard", "interval_km": 40000, "interval_months": 48, "estimated_price_mxn": 5650.0, "price_notes": "Referencia informativa (semi-sintético; aceite sintético aprox. $6,100 MXN)."},
    "SRV-PREV-EXPRESS": {"service_modality": "express", "interval_km": None, "interval_months": None, "estimated_price_mxn": 3050.0, "price_notes": "Servicio Express Mazda en 45 min; costo final varía según nivel S1–S12."},
    "SRV-CORR-ALIN": {"service_modality": "general", "interval_km": None, "interval_months": None, "estimated_price_mxn": 1450.0, "price_notes": "Precio de referencia informativo; no incluye piezas de suspensión."},
    "SRV-CORR-FRENOS": {"service_modality": "general", "interval_km": None, "interval_months": None, "estimated_price_mxn": 2890.0, "price_notes": "Precio orientativo sujeto a inspección presencial de pastillas y discos."},
    "SRV-CORR-DIAG": {"service_modality": "general", "interval_km": None, "interval_months": None, "estimated_price_mxn": 1250.0, "price_notes": "Cubre valoración inicial con escáner; reparaciones adicionales se cotizan aparte."},
}


def _enrich_service_fields(svc: dict[str, Any]) -> dict[str, Any]:
    """Completa modalidad, intervalos y precio estimado con respaldo si faltan columnas 018."""
    code = str(svc.get("code") or svc.get("service_code") or "").upper()
    fb = FALLBACK_SERVICE_METADATA.get(code, {})
    category = svc.get("service_category", "preventive")
    default_mod = "general" if category == "corrective" else "standard"
    modality = svc.get("service_modality") or fb.get("service_modality") or default_mod
    est_raw = svc.get("estimated_price_mxn")
    est_price = float(est_raw) if est_raw is not None else fb.get("estimated_price_mxn")
    return {
        "service_modality": modality,
        "interval_km": svc.get("interval_km") if svc.get("interval_km") is not None else fb.get("interval_km"),
        "interval_months": svc.get("interval_months") if svc.get("interval_months") is not None else fb.get("interval_months"),
        "estimated_price_mxn": est_price,
        "price_notes": svc.get("price_notes") or fb.get("price_notes"),
    }


@router.get("/services", response_model=list[ServiceCatalogItem], summary="Consultar catálogo de servicios")
async def list_services(
    category: Literal["preventive", "corrective"] | None = Query(default=None),
    only_active: bool = Query(default=True),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> list[ServiceCatalogItem]:
    base_filters: list[tuple[str, str]] = [("order", "code.asc")]
    if only_active:
        base_filters.append(("is_active", "eq.true"))
    if category:
        base_filters.append(("service_category", f"eq.{category}"))

    extended_select = (
        "id,code,name,service_category,service_modality,description,default_duration_minutes,"
        "interval_km,interval_months,estimated_price_mxn,price_notes,requires_parts_check,is_active"
    )
    fallback_select = "id,code,name,service_category,description,default_duration_minutes,requires_parts_check,is_active"

    try:
        rows = await gateway.rest_get("services", params=[("select", extended_select), *base_filters])
    except SupabaseAPIError:
        rows = await gateway.rest_get("services", params=[("select", fallback_select), *base_filters])

    items: list[ServiceCatalogItem] = []
    for row in rows:
        meta = _enrich_service_fields(row)
        items.append(
            ServiceCatalogItem(
                id=row["id"],
                code=row["code"],
                name=row["name"],
                service_category=row["service_category"],
                service_modality=meta["service_modality"],
                description=row.get("description"),
                default_duration_minutes=int(row["default_duration_minutes"]),
                interval_km=meta["interval_km"],
                interval_months=meta["interval_months"],
                estimated_price_mxn=meta["estimated_price_mxn"],
                price_notes=meta["price_notes"],
                requires_parts_check=bool(row["requires_parts_check"]),
                is_active=bool(row["is_active"]),
            )
        )
    return items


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
    base_filters: list[tuple[str, str]] = [("dealer_id", f"eq.{branch['id']}")]
    if not include_inactive:
        base_filters.append(("is_active", "eq.true"))

    extended_select = (
        "dealer_id,service_id,is_active,max_concurrent_capacity,duration_minutes_override,"
        "services(code,name,service_category,service_modality,description,default_duration_minutes,"
        "interval_km,interval_months,estimated_price_mxn,price_notes,requires_parts_check,is_active)"
    )
    fallback_select = (
        "dealer_id,service_id,is_active,max_concurrent_capacity,duration_minutes_override,"
        "services(code,name,service_category,description,default_duration_minutes,requires_parts_check,is_active)"
    )

    try:
        rows = await gateway.rest_get("dealer_services", params=[("select", extended_select), *base_filters])
    except SupabaseAPIError:
        rows = await gateway.rest_get("dealer_services", params=[("select", fallback_select), *base_filters])

    items: list[BranchServiceItem] = []
    for row in rows:
        svc = row.get("services") or {}
        if not include_inactive and not svc.get("is_active", True):
            continue
        if category and svc.get("service_category") != category:
            continue
        default_dur = int(svc["default_duration_minutes"])
        override_dur = row.get("duration_minutes_override")
        meta = _enrich_service_fields(svc)
        items.append(
            BranchServiceItem(
                dealer_id=row["dealer_id"],
                service_id=row["service_id"],
                service_code=svc["code"],
                service_name=svc["name"],
                service_category=svc["service_category"],
                service_modality=meta["service_modality"],
                description=svc.get("description"),
                default_duration_minutes=default_dur,
                duration_minutes_override=override_dur,
                effective_duration_minutes=int(override_dur or default_dur),
                interval_km=meta["interval_km"],
                interval_months=meta["interval_months"],
                estimated_price_mxn=meta["estimated_price_mxn"],
                price_notes=meta["price_notes"],
                requires_parts_check=bool(svc["requires_parts_check"]),
                max_concurrent_capacity=int(row["max_concurrent_capacity"]),
                is_active=bool(row["is_active"]) and bool(svc.get("is_active", True)),
            )
        )
    items.sort(key=lambda item: (item.interval_km or 999999, item.service_code))
    return items


@router.get(
    "/maintenance-catalog",
    response_model=list[MaintenanceCatalogItem],
    summary="Consultar catálogo de mantenimiento S1–S12 por modelo y kilometraje",
)
async def list_maintenance_catalog(
    model: str | None = Query(default=None, min_length=2, max_length=80),
    interval_km: int | None = Query(default=None, ge=1000, le=500000),
    gateway: SupabaseGateway = Depends(get_gateway),
) -> list[MaintenanceCatalogItem]:
    params: list[tuple[str, str]] = [
        (
            "select",
            "id,model,model_year_from,model_year_to,service_code,service_name,interval_km,"
            "interval_months,included_activities,displayed_price,currency,source_url,is_active",
        ),
        ("is_active", "eq.true"),
        ("order", "interval_km.asc,model.asc"),
        ("limit", "200"),
    ]
    if model:
        params.append(("model", f"ilike.*{model.strip()}*"))
    if interval_km is not None:
        params.append(("interval_km", f"eq.{interval_km}"))

    rows = await gateway.rest_get("maintenance_catalog", params=params)
    items: list[MaintenanceCatalogItem] = []
    for row in rows:
        activities = row.get("included_activities")
        if not isinstance(activities, list):
            activities = []
        price_raw = row.get("displayed_price")
        items.append(
            MaintenanceCatalogItem(
                id=row["id"],
                model=row["model"],
                model_year_from=row.get("model_year_from"),
                model_year_to=row.get("model_year_to"),
                service_code=row["service_code"],
                service_name=row["service_name"],
                interval_km=row.get("interval_km"),
                interval_months=row.get("interval_months"),
                included_activities=[str(x) for x in activities],
                displayed_price=float(price_raw) if price_raw is not None else None,
                currency=str(row.get("currency") or "MXN").strip(),
                source_url=row.get("source_url"),
                is_active=bool(row.get("is_active", True)),
            )
        )
    return items
