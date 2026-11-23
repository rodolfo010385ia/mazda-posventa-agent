"""Modelo determinista espejo de relaciones persona–vehículo e historial permanente.

Implementa en memoria (biblioteca estándar de Python) las reglas de negocio,
compatibilidad legacy, venta/transferencia, privacidad del historial,
idempotencia y aislamiento por concesionaria definidas en
`docs/DECISION-MODELO-PERSONA-VEHICULO-HISTORIAL.md`.
"""

from __future__ import annotations

import copy
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

ALLOWED_RELATIONSHIP_TYPES = {
    "owner",
    "regular_driver",
    "family_member",
    "contact",
    "legacy_association",
}

E164_PHONE_RE = re.compile(r"^\+[1-9][0-9]{7,14}$")


def normalize_phone_e164(raw_phone: str | None) -> str | None:
    """Normaliza un teléfono sintético a E.164 orientativo; nunca es PK ni único global."""
    if not raw_phone or not isinstance(raw_phone, str):
        return None
    digits = re.sub(r"[^0-9+]", "", raw_phone.strip())
    if digits.startswith("+") and E164_PHONE_RE.match(digits):
        return digits
    only_digits = re.sub(r"\D", "", digits)
    if len(only_digits) == 10:
        return f"+52{only_digits}"
    if 8 <= len(only_digits) <= 15:
        return f"+{only_digits}"
    return None


@dataclass
class VehiclePersistenceStore:
    """Almacén determinista en memoria para validar reglas de persistencia persona–vehículo."""

    customers: dict[str, dict[str, Any]] = field(default_factory=dict)
    vehicles: dict[str, dict[str, Any]] = field(default_factory=dict)
    relationships: list[dict[str, Any]] = field(default_factory=list)
    service_requests: dict[str, dict[str, Any]] = field(default_factory=dict)
    appointments: list[dict[str, Any]] = field(default_factory=list)
    approval_events: list[dict[str, Any]] = field(default_factory=list)
    notes_and_conversations: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    idempotency_index: dict[str, str] = field(default_factory=dict)

    def register_customer(
        self,
        *,
        customer_id: str | None = None,
        first_name: str,
        last_name: str | None = None,
        email: str | None = None,
        phone: str | None = None,
        preferred_contact_channel: str = "web",
    ) -> dict[str, Any]:
        """Registra una persona con teléfono E.164 único y sin fusiones ni coincidencia por nombre."""
        norm_phone = normalize_phone_e164(phone)
        if not norm_phone:
            raise ValueError("El teléfono E.164 válido es obligatorio para registrar al cliente.")
        cid = customer_id or str(uuid.uuid4())
        if cid in self.customers:
            return self.customers[cid]
        for existing in self.customers.values():
            if existing.get("phone_e164") == norm_phone:
                raise ValueError(
                    "PHONE_ALREADY_REGISTERED: Este número telefónico ya está registrado con otro nombre. Verifica los datos o solicita asistencia."
                )
        record = {
            "id": cid,
            "first_name": first_name,
            "last_name": last_name,
            "email": email,
            "phone": norm_phone,
            "phone_e164": norm_phone,
            "preferred_contact_channel": preferred_contact_channel,
        }
        self.customers[cid] = record
        return record

    def find_customers_by_phone(self, raw_phone: str) -> list[dict[str, Any]]:
        """Busca personas por teléfono E.164; puede devolver múltiples coincidencias sin fusionarlas."""
        normalized = normalize_phone_e164(raw_phone)
        if not normalized:
            return []
        return [
            copy.deepcopy(c)
            for c in self.customers.values()
            if c.get("phone_e164") == normalized
        ]

    def register_vehicle(
        self,
        *,
        vehicle_id: str | None = None,
        legacy_customer_id: str,
        model: str,
        model_year: int,
        plate_demo: str | None = None,
        vin_demo: str | None = None,
        created_at: str = "2024-01-01T00:00:00Z",
    ) -> dict[str, Any]:
        """Registra un vehículo con ID permanente sin fusionar automáticamente por placa/VIN."""
        if legacy_customer_id not in self.customers:
            raise ValueError("legacy_customer_id no existe en customers.")
        vid = vehicle_id or str(uuid.uuid4())
        if vid in self.vehicles:
            return self.vehicles[vid]
        record = {
            "id": vid,
            "customer_id": legacy_customer_id,
            "make": "Mazda",
            "model": model,
            "model_year": model_year,
            "plate_demo": plate_demo,
            "vin_demo": vin_demo,
            "created_at": created_at,
        }
        self.vehicles[vid] = record
        return record

    def backfill_legacy_associations(self) -> int:
        """Replica el backfill conservador: vehicles.customer_id -> legacy_association (nunca owner)."""
        inserted = 0
        for vid, veh in self.vehicles.items():
            cid = veh["customer_id"]
            exists = any(
                r["vehicle_id"] == vid and r["customer_id"] == cid
                for r in self.relationships
            )
            if not exists:
                self.relationships.append(
                    {
                        "id": str(uuid.uuid4()),
                        "vehicle_id": vid,
                        "customer_id": cid,
                        "relationship_type": "legacy_association",
                        "valid_from": veh["created_at"],
                        "valid_until": None,
                        "is_primary_contact": False,
                    }
                )
                inserted += 1
        return inserted

    def add_relationship(
        self,
        *,
        vehicle_id: str,
        customer_id: str,
        relationship_type: str,
        valid_from: str = "2024-01-01T00:00:00Z",
        valid_until: str | None = None,
        is_primary_contact: bool = False,
    ) -> dict[str, Any]:
        """Crea una relación temporal persona–vehículo validando catálogo y vigencia."""
        if vehicle_id not in self.vehicles:
            raise ValueError("vehicle_id no existe.")
        if customer_id not in self.customers:
            raise ValueError("customer_id no existe.")
        if relationship_type not in ALLOWED_RELATIONSHIP_TYPES:
            raise ValueError(f"relationship_type no permitido: {relationship_type}.")
        if valid_until is not None and valid_until <= valid_from:
            raise ValueError("valid_until debe ser posterior a valid_from.")

        if valid_until is None:
            dup_active = any(
                r["vehicle_id"] == vehicle_id
                and r["customer_id"] == customer_id
                and r["relationship_type"] == relationship_type
                and r["valid_until"] is None
                for r in self.relationships
            )
            if dup_active:
                raise ValueError("Ya existe una relación activa equivalente (M-01).")

            if is_primary_contact:
                dup_primary = any(
                    r["vehicle_id"] == vehicle_id
                    and r["is_primary_contact"] is True
                    and r["valid_until"] is None
                    for r in self.relationships
                )
                if dup_primary:
                    raise ValueError("El vehículo ya cuenta con un contacto principal activo (M-02).")

        rel = {
            "id": str(uuid.uuid4()),
            "vehicle_id": vehicle_id,
            "customer_id": customer_id,
            "relationship_type": relationship_type,
            "valid_from": valid_from,
            "valid_until": valid_until,
            "is_primary_contact": is_primary_contact,
        }
        self.relationships.append(rel)
        return rel

    def close_relationship(self, *, relationship_id: str, closed_at: str) -> dict[str, Any]:
        """Cierra una relación activa estableciendo valid_until y retirando is_primary_contact."""
        for rel in self.relationships:
            if rel["id"] == relationship_id:
                if closed_at <= rel["valid_from"]:
                    raise ValueError("closed_at debe ser posterior a valid_from.")
                rel["valid_until"] = closed_at
                rel["is_primary_contact"] = False
                return rel
        raise ValueError("relationship_id no existe.")

    def create_service_request(
        self,
        *,
        idempotency_key: str,
        dealer_id: str,
        requester_customer_id: str,
        vehicle_id: str,
        service_type: str,
        channel: str,
        vehicle_brought_by_customer_id: str | None = None,
        created_at: str = "2025-01-10T10:00:00Z",
        private_note: str | None = None,
    ) -> dict[str, Any]:
        """Crea una solicitud idempotente separando solicitante, quien lleva el vehículo e historial."""
        if idempotency_key in self.idempotency_index:
            existing_id = self.idempotency_index[idempotency_key]
            return copy.deepcopy(self.service_requests[existing_id])

        if requester_customer_id not in self.customers:
            raise ValueError("requester_customer_id no existe.")
        if vehicle_id not in self.vehicles:
            raise ValueError("vehicle_id no existe.")
        if (
            vehicle_brought_by_customer_id is not None
            and vehicle_brought_by_customer_id not in self.customers
        ):
            raise ValueError("vehicle_brought_by_customer_id no existe.")

        # Regla: cualquier persona registrada puede solicitar servicio sin autorización familiar.
        req_id = str(uuid.uuid4())
        req_num = f"REQ-SYN-{len(self.service_requests) + 1:04d}"
        record = {
            "id": req_id,
            "request_number": req_num,
            "customer_id": requester_customer_id,
            "vehicle_brought_by_customer_id": vehicle_brought_by_customer_id,
            "vehicle_id": vehicle_id,
            "dealer_id": dealer_id,
            "service_type": service_type,
            "status": "confirmed" if service_type == "preventive" else "pending_approval",
            "channel": channel,
            "idempotency_key": idempotency_key,
            "created_at": created_at,
        }
        self.service_requests[req_id] = record
        self.idempotency_index[idempotency_key] = req_id
        if private_note:
            self.notes_and_conversations.setdefault(req_id, []).append(
                {
                    "customer_id": requester_customer_id,
                    "private_note": private_note,
                    "created_at": created_at,
                }
            )
        return copy.deepcopy(record)

    def transfer_vehicle_ownership(
        self,
        *,
        vehicle_id: str,
        new_owner_customer_id: str,
        transfer_at: str,
        keep_relationship_ids: set[str] | None = None,
    ) -> dict[str, Any]:
        """Registra venta/cambio de propietario sin alterar vehicle_id ni registros históricos."""
        if vehicle_id not in self.vehicles:
            raise ValueError("vehicle_id no existe.")
        if new_owner_customer_id not in self.customers:
            raise ValueError("new_owner_customer_id no existe.")

        keep_ids = keep_relationship_ids or set()
        closed_count = 0
        for rel in self.relationships:
            if rel["vehicle_id"] == vehicle_id and rel["valid_until"] is None:
                if rel["id"] not in keep_ids:
                    rel["valid_until"] = transfer_at
                    rel["is_primary_contact"] = False
                    closed_count += 1

        new_rel = self.add_relationship(
            vehicle_id=vehicle_id,
            customer_id=new_owner_customer_id,
            relationship_type="owner",
            valid_from=transfer_at,
            valid_until=None,
            is_primary_contact=True,
        )
        return {
            "vehicle_id": vehicle_id,
            "closed_relationships": closed_count,
            "new_owner_relationship": new_rel,
        }

    def get_vehicle_technical_history(
        self,
        *,
        vehicle_id: str,
        advisor_dealer_id: str,
    ) -> list[dict[str, Any]]:
        """Consulta historial técnico por vehicle_id bajo aislamiento de concesionaria y sin PII previa."""
        history: list[dict[str, Any]] = []
        for req in self.service_requests.values():
            if req["vehicle_id"] == vehicle_id and req["dealer_id"] == advisor_dealer_id:
                history.append(
                    {
                        "request_id": req["id"],
                        "request_number": req["request_number"],
                        "vehicle_id": req["vehicle_id"],
                        "dealer_id": req["dealer_id"],
                        "service_type": req["service_type"],
                        "status": req["status"],
                        "created_at": req["created_at"],
                    }
                )
        history.sort(key=lambda item: item["created_at"])
        return history
