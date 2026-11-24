"""Modelos Pydantic para contratos de entrada, salida y errores HTTP."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ErrorResponse(BaseModel):
    """Estructura uniforme de error HTTP."""

    error_code: str = Field(..., examples=["VALIDATION_ERROR"])
    message: str = Field(..., examples=["Parámetros inválidos en la solicitud."])
    detail: str | None = Field(default=None)


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "mazda-posventa-availability-api"
    version: str = "v1"


class BranchSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    state: str
    city: str
    timezone: str
    is_active: bool


class BranchDetail(BranchSummary):
    address: str | None = None
    postal_code: str | None = None
    phone: str | None = None
    email: str | None = None
    created_at: datetime


class ServiceCatalogItem(BaseModel):
    id: UUID
    code: str
    name: str
    service_category: Literal["preventive", "corrective"]
    description: str | None = None
    default_duration_minutes: int
    requires_parts_check: bool
    is_active: bool


class BranchServiceItem(BaseModel):
    dealer_id: UUID
    service_id: UUID
    service_code: str
    service_name: str
    service_category: Literal["preventive", "corrective"]
    description: str | None = None
    default_duration_minutes: int
    duration_minutes_override: int | None = None
    effective_duration_minutes: int
    requires_parts_check: bool
    max_concurrent_capacity: int
    is_active: bool


class AvailabilitySlotItem(BaseModel):
    slot_id: UUID
    dealer_id: UUID
    dealer_code: str
    dealer_name: str
    dealer_timezone: str
    service_type: Literal["preventive", "corrective"]
    service_id: UUID | None = None
    service_code: str | None = None
    service_name: str | None = None
    starts_at: datetime
    ends_at: datetime
    local_date: date
    local_starts_at: time
    local_ends_at: time
    requested_timezone: str | None = None
    requested_local_date: date | None = None
    requested_local_starts_at: time | None = None
    requested_local_ends_at: time | None = None
    capacity: int
    reserved_count: int
    held_count: int
    available_capacity: int
    slot_is_active: bool
    exception_is_closed: bool
    exception_reason: str | None = None
    is_bookable: bool


class BranchAvailabilityResponse(BaseModel):
    branch: BranchSummary
    total_slots: int
    slots: list[AvailabilitySlotItem]


class CreateHoldRequest(BaseModel):
    slot_id: UUID
    channel: Literal["web", "telegram", "api"] = "api"
    hold_token: str = Field(..., min_length=4, max_length=128)
    service_id: UUID | None = None
    request_id: UUID | None = None
    ttl_minutes: int = Field(default=15, ge=1, le=120)


class HoldResponse(BaseModel):
    hold_id: UUID
    slot_id: UUID
    dealer_id: UUID
    service_id: UUID | None = None
    request_id: UUID | None = None
    channel: Literal["web", "telegram", "api"]
    hold_token: str
    status: Literal["active", "converted", "released", "expired"]
    expires_at: datetime
    released_at: datetime | None = None
    converted_at: datetime | None = None
    created_at: datetime


class ReleaseHoldResponse(BaseModel):
    released: bool
    hold_id: UUID
    hold_token: str
    status: Literal["active", "converted", "released", "expired"]


class CreateAppointmentRequest(BaseModel):
    request_id: UUID
    slot_id: UUID
    confirmation_code: str = Field(..., min_length=4, max_length=64)
    service_id: UUID | None = None
    hold_token: str | None = Field(default=None, min_length=4, max_length=128)


class AppointmentResponse(BaseModel):
    id: UUID
    request_id: UUID
    slot_id: UUID
    dealer_id: UUID | None = None
    service_id: UUID | None = None
    hold_id: UUID | None = None
    status: Literal["confirmed", "cancelled", "completed"]
    confirmation_code: str
    confirmed_at: datetime | None = None
    cancelled_at: datetime | None = None
    created_at: datetime
