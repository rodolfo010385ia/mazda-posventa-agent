"""Pruebas unitarias deterministas para el modelo persona–vehículo e historial permanente."""

from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from assistant_rules import validate_assistant_request
from vehicle_relationships import VehiclePersistenceStore

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestModeloPersonaVehiculoHistorial(unittest.TestCase):
    """Cubre los 11 casos obligatorios del modelo temporal persona–vehículo."""

    def setUp(self) -> None:
        fixtures = json.loads(
            (REPO_ROOT / "tests/fixtures/vehicle_relationships_cases.json").read_text(encoding="utf-8")
        )
        self.dealers = fixtures["dealers"]
        self.c_data = fixtures["customers"]
        self.v_data = fixtures["vehicles"]
        self.store = VehiclePersistenceStore()

        self.padre = self.store.register_customer(**self.c_data["padre"])
        self.madre = self.store.register_customer(**self.c_data["madre"])
        self.compradora = self.store.register_customer(**self.c_data["compradora"])

        self.veh1 = self.store.register_vehicle(
            legacy_customer_id=self.padre["id"],
            **self.v_data["mazda3_familiar"],
        )
        self.veh2 = self.store.register_vehicle(
            legacy_customer_id=self.padre["id"],
            **self.v_data["cx30_familiar"],
        )

    def test_01_una_persona_con_dos_vehiculos(self) -> None:
        self.store.add_relationship(
            vehicle_id=self.veh1["id"],
            customer_id=self.padre["id"],
            relationship_type="owner",
            is_primary_contact=True,
        )
        self.store.add_relationship(
            vehicle_id=self.veh2["id"],
            customer_id=self.padre["id"],
            relationship_type="owner",
            is_primary_contact=True,
        )
        vehiculos_padre = {
            r["vehicle_id"]
            for r in self.store.relationships
            if r["customer_id"] == self.padre["id"] and r["valid_until"] is None
        }
        self.assertEqual(vehiculos_padre, {self.veh1["id"], self.veh2["id"]})

    def test_02_varias_personas_con_un_mismo_vehiculo_y_unicidad_telefono(self) -> None:
        self.store.add_relationship(
            vehicle_id=self.veh1["id"],
            customer_id=self.padre["id"],
            relationship_type="owner",
            is_primary_contact=True,
        )
        self.store.add_relationship(
            vehicle_id=self.veh1["id"],
            customer_id=self.madre["id"],
            relationship_type="family_member",
            is_primary_contact=False,
        )
        activas = [
            r for r in self.store.relationships if r["vehicle_id"] == self.veh1["id"] and r["valid_until"] is None
        ]
        self.assertEqual(len(activas), 2)
        # Teléfono ya registrado (incluso con mismo nombre y apellido) rechaza con PHONE_ALREADY_REGISTERED sin PII.
        with self.assertRaises(ValueError) as ctx:
            self.store.register_customer(
                first_name=self.padre["first_name"],
                last_name=self.padre["last_name"],
                phone="4421112233",
            )
        self.assertIn("PHONE_ALREADY_REGISTERED", str(ctx.exception))
        self.assertNotIn(self.padre["first_name"], str(ctx.exception))

    def test_03_solicitante_distinto_de_quien_lleva_vehiculo(self) -> None:
        req = self.store.create_service_request(
            idempotency_key="idem_vcr_03",
            dealer_id=self.dealers["syn_064"],
            requester_customer_id=self.padre["id"],
            vehicle_brought_by_customer_id=self.madre["id"],
            vehicle_id=self.veh1["id"],
            service_type="preventive",
            channel="web",
        )
        self.assertEqual(req["customer_id"], self.padre["id"])
        self.assertEqual(req["vehicle_brought_by_customer_id"], self.madre["id"])

    def test_04_solicitante_igual_a_quien_lleva_vehiculo(self) -> None:
        req = self.store.create_service_request(
            idempotency_key="idem_vcr_04",
            dealer_id=self.dealers["syn_064"],
            requester_customer_id=self.madre["id"],
            vehicle_brought_by_customer_id=self.madre["id"],
            vehicle_id=self.veh1["id"],
            service_type="preventive",
            channel="telegram",
        )
        self.assertEqual(req["customer_id"], self.madre["id"])
        self.assertEqual(req["vehicle_brought_by_customer_id"], self.madre["id"])

    def test_05_quien_lleva_vehiculo_desconocido_nulo(self) -> None:
        req = self.store.create_service_request(
            idempotency_key="idem_vcr_05",
            dealer_id=self.dealers["syn_064"],
            requester_customer_id=self.padre["id"],
            vehicle_brought_by_customer_id=None,
            vehicle_id=self.veh2["id"],
            service_type="corrective",
            channel="web",
        )
        self.assertIsNone(req["vehicle_brought_by_customer_id"])

    def test_06_y_07_venta_cierra_relaciones_e_historial_intacto(self) -> None:
        self.store.add_relationship(
            vehicle_id=self.veh1["id"],
            customer_id=self.padre["id"],
            relationship_type="owner",
            valid_from="2024-01-01T00:00:00Z",
            is_primary_contact=True,
        )
        self.store.add_relationship(
            vehicle_id=self.veh1["id"],
            customer_id=self.madre["id"],
            relationship_type="regular_driver",
            valid_from="2024-01-01T00:00:00Z",
        )
        req_2024 = self.store.create_service_request(
            idempotency_key="idem_hist_2024",
            dealer_id=self.dealers["syn_064"],
            requester_customer_id=self.padre["id"],
            vehicle_brought_by_customer_id=self.madre["id"],
            vehicle_id=self.veh1["id"],
            service_type="preventive",
            channel="web",
            created_at="2024-06-01T10:00:00Z",
            private_note="Nota privada del cliente anterior",
        )

        res_venta = self.store.transfer_vehicle_ownership(
            vehicle_id=self.veh1["id"],
            new_owner_customer_id=self.compradora["id"],
            transfer_at="2026-01-15T12:00:00Z",
        )
        self.assertEqual(res_venta["vehicle_id"], self.veh1["id"])
        self.assertEqual(res_venta["closed_relationships"], 2)

        activas = [
            r for r in self.store.relationships if r["vehicle_id"] == self.veh1["id"] and r["valid_until"] is None
        ]
        self.assertEqual(len(activas), 1)
        self.assertEqual(activas[0]["customer_id"], self.compradora["id"])
        self.assertEqual(activas[0]["relationship_type"], "owner")

        # Solicitud histórica conserva vehicle_id, solicitante y quien llevó el auto.
        stored_req = self.store.service_requests[req_2024["id"]]
        self.assertEqual(stored_req["vehicle_id"], self.veh1["id"])
        self.assertEqual(stored_req["customer_id"], self.padre["id"])
        self.assertEqual(stored_req["vehicle_brought_by_customer_id"], self.madre["id"])

    def test_08_no_transferencia_de_datos_personales_tras_venta(self) -> None:
        self.store.create_service_request(
            idempotency_key="idem_pii_2024",
            dealer_id=self.dealers["syn_064"],
            requester_customer_id=self.padre["id"],
            vehicle_brought_by_customer_id=self.madre["id"],
            vehicle_id=self.veh1["id"],
            service_type="preventive",
            channel="web",
            created_at="2024-06-01T10:00:00Z",
            private_note="Teléfono o conversación privada del dueño anterior",
        )
        self.store.transfer_vehicle_ownership(
            vehicle_id=self.veh1["id"],
            new_owner_customer_id=self.compradora["id"],
            transfer_at="2026-01-15T12:00:00Z",
        )
        historial = self.store.get_vehicle_technical_history(
            vehicle_id=self.veh1["id"],
            advisor_dealer_id=self.dealers["syn_064"],
        )
        self.assertEqual(len(historial), 1)
        item = historial[0]
        for forbidden_key in ("email", "phone", "first_name", "last_name", "private_note", "customer_id"):
            self.assertNotIn(forbidden_key, item)

    def test_09_aislamiento_por_concesionaria_y_backfill_conservador(self) -> None:
        inserted = self.store.backfill_legacy_associations()
        self.assertEqual(inserted, 2)
        self.assertTrue(all(r["relationship_type"] == "legacy_association" for r in self.store.relationships))
        # Idempotente si se vuelve a ejecutar backfill.
        self.assertEqual(self.store.backfill_legacy_associations(), 0)

        self.store.create_service_request(
            idempotency_key="idem_rls_064",
            dealer_id=self.dealers["syn_064"],
            requester_customer_id=self.padre["id"],
            vehicle_id=self.veh1["id"],
            service_type="preventive",
            channel="web",
        )
        self.assertEqual(
            len(self.store.get_vehicle_technical_history(vehicle_id=self.veh1["id"], advisor_dealer_id=self.dealers["syn_065"])),
            0,
        )

    def test_10_idempotencia_y_reintentos_sin_duplicados(self) -> None:
        r1 = self.store.create_service_request(
            idempotency_key="idem_retry_001",
            dealer_id=self.dealers["syn_064"],
            requester_customer_id=self.padre["id"],
            vehicle_brought_by_customer_id=self.madre["id"],
            vehicle_id=self.veh1["id"],
            service_type="preventive",
            channel="web",
        )
        r2 = self.store.create_service_request(
            idempotency_key="idem_retry_001",
            dealer_id=self.dealers["syn_064"],
            requester_customer_id=self.padre["id"],
            vehicle_brought_by_customer_id=self.madre["id"],
            vehicle_id=self.veh1["id"],
            service_type="preventive",
            channel="web",
        )
        self.assertEqual(r1["id"], r2["id"])
        self.assertEqual(len(self.store.service_requests), 1)
        self.assertEqual(len(self.store.customers), 3)
        self.assertEqual(len(self.store.vehicles), 2)

    def test_11_compatibilidad_payloads_anteriores_y_validacion_brought_by(self) -> None:
        cases = json.loads(
            (REPO_ROOT / "tests/fixtures/test_cases_input.json").read_text(encoding="utf-8")
        )["cases"]
        tc01_payload = copy.deepcopy(cases[0]["payload"])
        # Payload anterior sin vehicle_brought_by sigue siendo válido.
        self.assertEqual(validate_assistant_request(tc01_payload), [])

        # Payload nuevo con vehicle_brought_by válido.
        tc01_with_brought_by = copy.deepcopy(tc01_payload)
        tc01_with_brought_by["vehicle_brought_by"] = {
            "first_name": "Elena",
            "phone": "4421112233",
        }
        self.assertEqual(validate_assistant_request(tc01_with_brought_by), [])

        # Payload inválido con campo no permitido en vehicle_brought_by.
        bad_payload = copy.deepcopy(tc01_payload)
        bad_payload["vehicle_brought_by"] = {"unexpected": True}
        self.assertGreater(len(validate_assistant_request(bad_payload)), 0)

    def test_12_m01_rechaza_duplicado_activo_y_permite_tras_cierre(self) -> None:
        rel1 = self.store.add_relationship(
            vehicle_id=self.veh1["id"],
            customer_id=self.padre["id"],
            relationship_type="owner",
            valid_from="2024-01-01T00:00:00Z",
        )
        with self.assertRaises(ValueError):
            self.store.add_relationship(
                vehicle_id=self.veh1["id"],
                customer_id=self.padre["id"],
                relationship_type="owner",
                valid_from="2024-06-01T00:00:00Z",
            )
        self.store.close_relationship(relationship_id=rel1["id"], closed_at="2025-01-01T00:00:00Z")
        rel2 = self.store.add_relationship(
            vehicle_id=self.veh1["id"],
            customer_id=self.padre["id"],
            relationship_type="owner",
            valid_from="2025-02-01T00:00:00Z",
        )
        self.assertIsNone(rel2["valid_until"])

    def test_13_m02_un_solo_contacto_principal_activo_y_relevo(self) -> None:
        rel_padre = self.store.add_relationship(
            vehicle_id=self.veh1["id"],
            customer_id=self.padre["id"],
            relationship_type="owner",
            valid_from="2024-01-01T00:00:00Z",
            is_primary_contact=True,
        )
        with self.assertRaises(ValueError):
            self.store.add_relationship(
                vehicle_id=self.veh1["id"],
                customer_id=self.madre["id"],
                relationship_type="family_member",
                valid_from="2024-06-01T00:00:00Z",
                is_primary_contact=True,
            )
        self.store.close_relationship(relationship_id=rel_padre["id"], closed_at="2025-01-01T00:00:00Z")
        rel_madre = self.store.add_relationship(
            vehicle_id=self.veh1["id"],
            customer_id=self.madre["id"],
            relationship_type="family_member",
            valid_from="2025-02-01T00:00:00Z",
            is_primary_contact=True,
        )
        self.assertTrue(rel_madre["is_primary_contact"])

    def test_14_l02_paridad_uuid_correo_telefono_con_json_schema(self) -> None:
        schema = json.loads(
            (REPO_ROOT / "n8n/schemas/assistant-request.schema.json").read_text(encoding="utf-8")
        )
        cases = json.loads(
            (REPO_ROOT / "tests/fixtures/test_cases_input.json").read_text(encoding="utf-8")
        )["cases"]
        base = copy.deepcopy(cases[0]["payload"])

        # UUID inválido en vehicle.vehicle_id y vehicle_brought_by.customer_id
        bad_uuid = copy.deepcopy(base)
        bad_uuid["vehicle"]["vehicle_id"] = "not-a-uuid"
        self.assertGreater(len(validate_assistant_request(bad_uuid)), 0)
        self.assertIsNone(
            __import__("re").match(schema["properties"]["vehicle"]["properties"]["vehicle_id"]["pattern"], "not-a-uuid")
        )

        # Correo inválido en vehicle_brought_by
        bad_email = copy.deepcopy(base)
        bad_email["vehicle_brought_by"] = {"first_name": "Elena", "email": "correo-invalido"}
        self.assertGreater(len(validate_assistant_request(bad_email)), 0)

        # Teléfono inválido en vehicle_brought_by
        bad_phone = copy.deepcopy(base)
        bad_phone["vehicle_brought_by"] = {"first_name": "Elena", "phone": "abc"}
        self.assertGreater(len(validate_assistant_request(bad_phone)), 0)
        self.assertIsNone(
            __import__("re").match(schema["properties"]["vehicle_brought_by"]["properties"]["phone"]["pattern"], "abc")
        )

        # Valores válidos consistentes
        good = copy.deepcopy(base)
        good["vehicle"]["vehicle_id"] = "44444444-4444-4444-8444-444444441001"
        good["vehicle_brought_by"] = {
            "customer_id": "33333333-3333-4333-8333-333333331002",
            "first_name": "Elena",
            "email": "elena.sintetica@example.invalid",
            "phone": "+52 442 111 2233",
        }
        self.assertEqual(validate_assistant_request(good), [])


if __name__ == "__main__":
    unittest.main()
