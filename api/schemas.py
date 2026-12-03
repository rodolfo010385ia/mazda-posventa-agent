"""Modelos Pydantic para contratos de entrada, salida y errores HTTP."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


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
    address: str | None = None
    postal_code: str | None = None
    timezone: str
    is_active: bool


class BranchDetail(BranchSummary):
    phone: str | None = None
    email: str | None = None
    created_at: datetime


class ServiceCatalogItem(BaseModel):
    id: UUID
    code: str
    name: str
    service_category: Literal["preventive", "corrective"]
    service_modality: Literal["standard", "express", "general"] = "standard"
    description: str | None = None
    default_duration_minutes: int
    interval_km: int | None = None
    interval_months: int | None = None
    estimated_price_mxn: float | None = None
    price_notes: str | None = None
    requires_parts_check: bool
    is_active: bool


class BranchServiceItem(BaseModel):
    dealer_id: UUID
    service_id: UUID
    service_code: str
    service_name: str
    service_category: Literal["preventive", "corrective"]
    service_modality: Literal["standard", "express", "general"] = "standard"
    description: str | None = None
    default_duration_minutes: int
    duration_minutes_override: int | None = None
    effective_duration_minutes: int
    interval_km: int | None = None
    interval_months: int | None = None
    estimated_price_mxn: float | None = None
    price_notes: str | None = None
    requires_parts_check: bool
    max_concurrent_capacity: int
    is_active: bool


class MaintenanceCatalogItem(BaseModel):
    id: UUID
    model: str
    model_year_from: int | None = None
    model_year_to: int | None = None
    service_code: str
    service_name: str
    interval_km: int | None = None
    interval_months: int | None = None
    included_activities: list[str] = Field(default_factory=list)
    displayed_price: float | None = None
    currency: str = "MXN"
    source_url: str | None = None
    is_active: bool = True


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


class ServiceAlternatives(BaseModel):
    """Alternativas reales cuando el servicio no está habilitado en la agencia."""

    same_branch_services: list[dict[str, Any]] = Field(default_factory=list)
    other_branches: list[dict[str, Any]] = Field(default_factory=list)


class BranchAvailabilityResponse(BaseModel):
    branch: BranchSummary
    total_slots: int
    slots: list[AvailabilitySlotItem]
    # Solo se informan cuando la consulta indicó un servicio (service_id o service_code).
    service_enabled: bool | None = None
    service_notice_es: str | None = None
    service_alternatives: ServiceAlternatives | None = None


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
    requires_customer_email_confirmation: bool = False
    confirmation_window_minutes: int | None = None
    email_delivery_status: Literal["pending", "sent", "failed", "skipped"] | None = None


class ReleaseHoldResponse(BaseModel):
    released: bool
    hold_id: UUID
    hold_token: str
    status: Literal["active", "converted", "released", "expired"]


class DraftCustomerInput(BaseModel):
    """Datos del solicitante para crear borrador V2.7.

    Los campos se declaran opcionales para que la falta de cualquiera se responda con un solo
    422 MISSING_REQUIRED_FIELDS en español; la obligatoriedad vive en `api/booking_requirements.py`.
    """

    first_name: str | None = Field(default=None, max_length=120)
    last_name: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=32)

    @field_validator("last_name", mode="before")
    @classmethod
    def normalize_last_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class DraftVehicleInput(BaseModel):
    """Datos del vehículo para crear borrador V2.7 (obligatoriedad en `api/booking_requirements.py`).

    Sin año por defecto: antes se registraba 2024 cuando faltaba, lo que inventaba un dato.
    """

    model: str | None = Field(default=None, max_length=120)
    model_year: int | None = Field(default=None, ge=1990, le=2035)
    odometer_km: int | None = Field(default=None, ge=0, le=2000000)
    vin: str | None = Field(default=None, max_length=32)
    vin_demo: str | None = Field(default=None, max_length=32)
    plate: str | None = Field(default=None, max_length=24)
    plate_demo: str | None = Field(default=None, max_length=24)


class RequestReplayPayload(BaseModel):
    idempotency_key: Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=128)]


class CreateDraftRequestPayload(BaseModel):
    """Payload para crear una solicitud en estado draft con consentimiento de privacidad."""

    idempotency_key: str = Field(..., min_length=4, max_length=128)
    correlation_id: str | None = Field(default=None, max_length=128)
    dealer_code: str | None = Field(default=None, min_length=2, max_length=32)
    dealer_id: UUID | None = None
    service_code: str | None = Field(default=None, min_length=2, max_length=64)
    service_id: UUID | None = None
    service_type: Literal["preventive", "corrective"] | None = None
    channel: Literal["web", "telegram", "api"] = "web"
    message: str | None = Field(default=None, max_length=2000)
    # Síntoma crítico: la solicitud se registra como correctiva marcada para valoración prioritaria (migración 030).
    is_safety_critical: bool = False
    privacy_notice_accepted: bool = False
    privacy_notice_version: str = Field(default="v2.5-syn", min_length=2, max_length=64)
    customer: DraftCustomerInput
    vehicle: DraftVehicleInput


class DraftRequestResponse(BaseModel):
    """Respuesta al crear o reproducir idempotentemente una solicitud draft."""

    ok: bool = True
    idempotent_replay: bool = False
    request_id: UUID
    request_number: str
    status: str
    dealer_id: UUID
    service_id: UUID | None = None
    privacy_notice_version: str | None = None
    correlation_id: str | None = None


class AdvisorDecisionRequest(BaseModel):
    """Solicitud de decisión humana sobre una solicitud de servicio (V2.7)."""

    request_id: UUID
    action: Literal[
        "authorize",
        "approve",
        "reject",
        "parts_unavailable",
        "mark_parts_unavailable",
        "parts_available",
        "mark_parts_available",
        "request_more_info",
        "resume_after_info",
        "escalate_safety",
    ]
    idempotency_key: str = Field(..., min_length=4, max_length=128)
    correlation_id: str | None = Field(default=None, max_length=128)
    expected_status: str | None = Field(default=None, max_length=64)
    observations: str | None = Field(default=None, max_length=1000)
    reason: str | None = Field(default=None, max_length=500)
    actor_user_id: UUID | None = None


class AdvisorDecisionData(BaseModel):
    """Detalle estructurado de la transición generada por process_advisor_decision."""

    request_id: UUID
    request_number: str | None = None
    decision_event_id: UUID
    outbox_event_id: UUID | None = None
    action: str
    previous_status: str
    internal_status: str
    visible_status_es: str
    valid_until: datetime | None = None
    released_hold_id: UUID | None = None
    appointment_confirmed: bool = False


class AdvisorDecisionResponse(BaseModel):
    """Respuesta estándar de aprobación o rechazo humano V2.7."""

    ok: bool = True
    http_status: int = 200
    idempotent_replay: bool = False
    outcome: str
    correlation_id: str
    idempotency_key: str
    data: AdvisorDecisionData
    slack_notification: Literal["sent", "skipped", "failed"] | None = None
    # Código de la causa cuando el aviso no se envió (SLACK_NOT_CONFIGURED, channel_not_found, invalid_auth…).
    slack_notification_error: str | None = Field(default=None, max_length=60)


class CreateAppointmentRequest(BaseModel):
    """Payload V2.7 para confirmar una cita tras aprobación humana y hold activo."""

    request_id: UUID
    approval_event_id: UUID
    hold_token: str = Field(..., min_length=4, max_length=128)
    idempotency_key: str = Field(..., min_length=4, max_length=128)
    slot_id: UUID | None = None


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
    idempotent_replay: bool = False


class VinCheckResponse(BaseModel):
    """Resultado de validación de citas o apartados activos para un VIN."""

    vin: str
    has_active_booking: bool = False
    booking_type: Literal["appointment", "hold"] | None = None
    request_id: UUID | None = None
    request_number: str | None = None
    status: str | None = None
    confirmation_code: str | None = None
    dealer_code: str | None = None
    dealer_name: str | None = None
    starts_at: datetime | None = None
    expires_at: datetime | None = None
    message_es: str | None = None


class RescheduleAppointmentRequest(BaseModel):
    """Solicitud de consulta o reagendamiento de cita preventiva verificando titularidad."""

    request_number: str | None = Field(default=None, max_length=64)
    confirmation_code: str | None = Field(default=None, max_length=64)
    email: str | None = Field(default=None, max_length=254)
    vin: str | None = Field(default=None, max_length=32)
    phone: str | None = Field(default=None, max_length=32)
    new_slot_id: UUID | None = None
    # Hora local (0–23) que pidió el cliente; si viene, el nuevo horario debe empezar a esa hora.
    requested_hour: int | None = Field(default=None, ge=0, le=23)
    # Fecha local que pidió el cliente; si viene, el nuevo horario debe ser de ese día.
    requested_date: date | None = None
    channel: Literal["web", "telegram", "api"] = "api"


class RescheduleAppointmentResponse(BaseModel):
    """Respuesta de consulta o reagendamiento con envío de confirmación por correo (1 hora)."""

    ok: bool = True
    verified: bool = True
    action: Literal["lookup", "reschedule_pending_confirmation"]
    request_id: UUID
    request_number: str
    appointment_id: UUID | None = None
    confirmation_code: str | None = None
    dealer_code: str | None = None
    dealer_name: str | None = None
    service_code: str | None = None
    service_name: str | None = None
    current_slot_label: str | None = None
    new_hold_id: UUID | None = None
    new_hold_token: str | None = None
    new_slot_label: str | None = None
    expires_at: datetime | None = None
    confirmation_window_minutes: int | None = None
    email_delivery_status: Literal["pending", "sent", "failed", "skipped"] | None = None
    message_es: str
