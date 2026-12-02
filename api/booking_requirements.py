"""Datos obligatorios para registrar una solicitud de cita (fuente única para todos los canales).

La API es la puerta común: el formulario web, el chat web y Telegram (vía n8n) la usan, y cualquier canal
nuevo también lo hará. Aquí vive la lista completa; el formulario (`frontend/js/chat.js`) y el Adapter de n8n
(`Evaluar Persistencia`) la repiten para guiar al cliente antes de llamar, y
`python/test_homologacion_datos_obligatorios.py` falla si alguna capa deja de coincidir.

El horario no está en esta lista: el borrador se crea primero y el apartado es un paso aparte
(`POST /api/v1/availability/holds`); una solicitud sin apartado no es una cita confirmada.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from api.schemas import CreateDraftRequestPayload

EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
VIN_PATTERN = re.compile(r"^[A-Z0-9]{17}$")
# Nombres genéricos que no identifican a una persona (mismo conjunto que el Adapter de n8n).
GENERIC_NAMES = frozenset({"cliente", "cliente web", "por confirmar", ""})
OTHER_SERVICE_CODE = "SRV-CORR-OTRO"
MIN_OTHER_DESCRIPTION = 5

# (clave, texto para el cliente) en el orden en que se piden.
REQUIRED_BOOKING_FIELDS: tuple[tuple[str, str], ...] = (
    ("customer.first_name", "tu nombre"),
    ("customer.last_name", "tu apellido"),
    ("customer.phone", "un teléfono de 10 dígitos"),
    ("customer.email", "un correo electrónico válido"),
    ("vehicle.model", "el modelo de tu Mazda"),
    ("vehicle.model_year", "el año de tu vehículo"),
    ("vehicle.odometer_km", "el kilometraje de tu vehículo"),
    ("vehicle.vin", "el VIN de 17 caracteres alfanuméricos"),
    ("dealer", "el distribuidor Mazda"),
    ("service", "el servicio requerido"),
    ("privacy_notice_accepted", "aceptar el aviso de privacidad"),
)
# Solo cuando el servicio es «Otro»: el asesor necesita la descripción de la falla.
OTHER_DESCRIPTION_FIELD: tuple[str, str] = ("message", "la descripción del problema o síntoma")

REQUIRED_LABELS = dict(REQUIRED_BOOKING_FIELDS + (OTHER_DESCRIPTION_FIELD,))


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def missing_booking_fields(body: "CreateDraftRequestPayload") -> list[str]:
    """Devuelve las claves obligatorias que faltan o son inválidas, en el orden de la lista."""
    customer = body.customer
    vehicle = body.vehicle
    missing: list[str] = []

    if _text(customer.first_name).lower() in GENERIC_NAMES:
        missing.append("customer.first_name")
    if not _text(customer.last_name):
        missing.append("customer.last_name")
    phone_digits = re.sub(r"\D", "", _text(customer.phone))
    if not 10 <= len(phone_digits) <= 15:
        missing.append("customer.phone")
    if not EMAIL_PATTERN.match(_text(customer.email)):
        missing.append("customer.email")

    if not _text(vehicle.model):
        missing.append("vehicle.model")
    if vehicle.model_year is None:
        missing.append("vehicle.model_year")
    if vehicle.odometer_km is None:
        missing.append("vehicle.odometer_km")
    vin = (_text(vehicle.vin) or _text(vehicle.vin_demo)).upper()
    if not VIN_PATTERN.match(vin):
        missing.append("vehicle.vin")

    if not (body.dealer_id or _text(body.dealer_code)):
        missing.append("dealer")
    if not (body.service_id or _text(body.service_code) or body.service_type):
        missing.append("service")
    if body.privacy_notice_accepted is not True:
        missing.append("privacy_notice_accepted")

    if _text(body.service_code).upper() == OTHER_SERVICE_CODE and len(_text(body.message)) < MIN_OTHER_DESCRIPTION:
        missing.append(OTHER_DESCRIPTION_FIELD[0])
    return missing


def missing_fields_message(missing: list[str]) -> str:
    """Mensaje en español que cualquier canal puede mostrar tal cual al cliente."""
    labels = [REQUIRED_LABELS[key] for key in missing]
    return "Para registrar tu solicitud falta: " + ", ".join(labels) + "."
