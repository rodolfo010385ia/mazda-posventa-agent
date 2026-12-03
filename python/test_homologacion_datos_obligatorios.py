"""Homologación de los datos obligatorios para registrar una cita en todas las capas (2026-12-01).

La lista única vive en `api/booking_requirements.py`. Estas pruebas fallan si:
- la API acepta un borrador al que le falta cualquier dato de la lista;
- el Adapter de n8n (chat web y Telegram) registraría una solicitud sin alguno de esos datos, o envía
  a la API un borrador que la API rechazaría;
- el formulario web deja de pedir alguno;
- se agrega un dato a la lista de la API sin reflejarlo en las otras capas.
Datos 100 % sintéticos.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import Response

from api.auth import ActorContext
from api.booking_requirements import (
    EMAIL_PATTERN,
    GENERIC_NAMES,
    OTHER_DESCRIPTION_FIELD,
    REQUIRED_BOOKING_FIELDS,
    REQUIRED_LABELS,
    missing_booking_fields,
)
from api.routers.requests import create_draft_request
from api.schemas import CreateDraftRequestPayload
from api.supabase_client import SupabaseAPIError
from python.test_service_enablement import D065, fake_rest_get

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json"
CHAT_JS = ROOT / "frontend/js/chat.js"
SLOT = "dddddddd-3333-4333-8333-333333333065"

API_KEYS = [key for key, _ in REQUIRED_BOOKING_FIELDS]


def complete_payload() -> dict:
    return {
        "idempotency_key": "synthetic-homologacion", "dealer_code": "SYN-065", "service_code": "SRV-CORR-DIAG",
        "channel": "web", "message": "Ruido al frenar", "privacy_notice_accepted": True,
        "privacy_notice_version": "v2.5-syn",
        "customer": {"first_name": "Ana", "last_name": "Prueba", "phone": "+525500000965",
                     "email": "ana.prueba@example.invalid"},
        "vehicle": {"model": "Mazda 3", "model_year": 2021, "odometer_km": 30000, "vin_demo": "SYNDEV20261201965"},
    }


# Cómo quitar (o invalidar) cada dato en el payload de la API.
def _without(key: str) -> dict:
    p = complete_payload()
    if key.startswith("customer."):
        p["customer"].pop(key.split(".")[1])
    elif key == "vehicle.vin":
        p["vehicle"].pop("vin_demo")
    elif key.startswith("vehicle."):
        p["vehicle"].pop(key.split(".")[1])
    elif key == "dealer":
        p.pop("dealer_code")
    elif key == "service":
        p.pop("service_code")
    elif key == "privacy_notice_accepted":
        p["privacy_notice_accepted"] = False
    return p


INVALID_VALUES = {
    "customer.first_name": ("first_name", "Cliente"),
    "customer.phone": ("phone", "+52 55 1234"),
    "customer.email": ("email", "ana.prueba@"),
    "vehicle.vin": ("vin_demo", "VIN-CORTO-123"),
}

# Qué texto muestra cada capa cuando falta el dato (None: la capa siempre lo envía y se verifica aparte).
ADAPTER_LABELS = {
    "customer.first_name": "tu nombre",
    "customer.last_name": "tu apellido",
    "customer.phone": "tu teléfono de 10 dígitos",
    "customer.email": "tu correo electrónico",
    "vehicle.model": "el modelo de tu Mazda",
    "vehicle.model_year": "el año y kilometraje de tu vehículo",
    "vehicle.odometer_km": "el año y kilometraje de tu vehículo",
    "vehicle.vin": "el VIN real de 17 caracteres alfanuméricos de tu vehículo",
    "dealer": "el distribuidor Mazda donde deseas atenderte",
    "service": None,  # el Adapter siempre envía service_code o service_type
    "privacy_notice_accepted": "confirmar el aviso de privacidad escribiendo ACEPTO",
}
FRONT_LABELS = {
    "customer.first_name": "tu nombre",
    "customer.last_name": "tu apellido",
    "customer.phone": "un teléfono válido de 10 dígitos",
    "customer.email": "un correo electrónico válido",
    "vehicle.model": "el modelo de tu Mazda",
    "vehicle.model_year": "el año de tu vehículo",
    "vehicle.odometer_km": "el rango de kilometraje",
    "vehicle.vin": "el VIN de 17 caracteres alfanuméricos",
    "dealer": "el distribuidor autorizado",
    "service": "el servicio requerido",
    "privacy_notice_accepted": "aceptar el aviso de privacidad",
    "message": "describir brevemente el problema o síntoma",
}


class ListaUnicaTest(unittest.TestCase):
    def test_todas_las_capas_cubren_la_misma_lista(self) -> None:
        self.assertEqual(set(API_KEYS), set(ADAPTER_LABELS), "dato nuevo en la API sin reflejar en el Adapter")
        self.assertEqual(set(API_KEYS) | {OTHER_DESCRIPTION_FIELD[0]}, set(FRONT_LABELS),
                         "dato nuevo en la API sin reflejar en el formulario")

    def test_misma_regla_de_correo_nombres_y_vin_en_las_tres_capas(self) -> None:
        adapter = json.loads(ADAPTER.read_text(encoding="utf-8"))
        evaluar = next(n for n in adapter["nodes"] if n["name"] == "Evaluar Persistencia")["parameters"]["jsCode"]
        chat = CHAT_JS.read_text(encoding="utf-8")
        email_js = "/" + EMAIL_PATTERN.pattern + "/"
        self.assertIn(email_js, evaluar)
        self.assertIn(email_js, chat)
        names = re.search(r"const genericNames = new Set\(\[([^\]]*)\]\)", evaluar).group(1)
        self.assertEqual({n.strip().strip("'") for n in names.split(",")}, set(GENERIC_NAMES))
        self.assertIn("/^[A-Z0-9]{17}$/", evaluar)
        self.assertIn("/^[A-Z0-9]{17}$/", chat)


class ApiMatrizTest(unittest.IsolatedAsyncioTestCase):
    def test_payload_completo_no_tiene_faltantes(self) -> None:
        self.assertEqual(missing_booking_fields(CreateDraftRequestPayload(**complete_payload())), [])

    def test_cada_dato_ausente_se_reporta_solo(self) -> None:
        for key in API_KEYS:
            with self.subTest(dato=key):
                body = CreateDraftRequestPayload(**_without(key))
                self.assertEqual(missing_booking_fields(body), [key])

    def test_valores_invalidos_cuentan_como_faltantes(self) -> None:
        for key, (field, value) in INVALID_VALUES.items():
            with self.subTest(dato=key):
                p = complete_payload()
                section = "vehicle" if key.startswith("vehicle.") else "customer"
                p[section][field] = value
                self.assertEqual(missing_booking_fields(CreateDraftRequestPayload(**p)), [key])

    def test_servicio_otro_exige_descripcion(self) -> None:
        p = complete_payload()
        p["service_code"] = "SRV-CORR-OTRO"
        p["message"] = "  "
        self.assertEqual(missing_booking_fields(CreateDraftRequestPayload(**p)), ["message"])

    def test_tipo_de_servicio_basta_como_servicio(self) -> None:
        p = complete_payload()
        p.pop("service_code")
        p["service_type"] = "corrective"
        self.assertEqual(missing_booking_fields(CreateDraftRequestPayload(**p)), [])

    async def test_endpoint_responde_422_en_espanol_sin_llamar_a_la_base(self) -> None:
        for key in API_KEYS:
            with self.subTest(dato=key):
                gateway = SimpleNamespace(rest_get=AsyncMock(side_effect=fake_rest_get(True)), rpc=AsyncMock())
                with patch("api.routers.requests.resolve_branch", AsyncMock(return_value=D065)):
                    with self.assertRaises(SupabaseAPIError) as ctx:
                        await create_draft_request(CreateDraftRequestPayload(**_without(key)), Response(),
                                                   ActorContext("service"), gateway)
                detail = ctx.exception.detail
                self.assertEqual(ctx.exception.status_code, 422)
                self.assertEqual(detail["error_code"], "MISSING_REQUIRED_FIELDS")
                self.assertIn(REQUIRED_LABELS[key], detail["message"])
                self.assertEqual(json.loads(detail["detail"]), [key])
                gateway.rpc.assert_not_awaited()
                gateway.rest_get.assert_not_awaited()

    async def test_sin_anio_no_se_inventa_2024(self) -> None:
        p = _without("vehicle.model_year")
        self.assertIsNone(CreateDraftRequestPayload(**p).vehicle.model_year)


ADAPTER_DRIVER = r"""
const code = process.argv[1];
const cases = JSON.parse(process.argv[2]);
const out = cases.map((c) => {
  const normItem = {
    normalized: { channel: 'web', session_id: 'sess_homologacion_' + c.name.replace(/\W/g, '_'), message_text: 'Quiero mi cita a las 10',
                  idempotency_key: 'web:sess:m1', correlation_id: 'corr_homologacion_1' },
    customer_obj: c.customer, vehicle_obj: c.vehicle, dealer_code: c.dealer, service_code: c.service,
    // Horario elegido con clic en el formulario: Normalizar lo marca como elección explícita del cliente.
    preferred_slot: { slot_id: '""" + SLOT + r"""', label: '2026-12-02 10:00', chosen_by_customer: true },
    privacy_notice_version: 'v2.5-syn', existing_request_id: null, can_persist: false, safety_case: null,
  };
  const orch = { outcome: 'ok', intent: c.service && c.service.startsWith('SRV-PREV-') ? 'preventive_maintenance' : 'corrective_triage', data: { extracted: {} } };
  const $input = { first: () => ({ json: orch }) };
  const $ = (n) => ({ first: () => ({ json: normItem }) });
  const r = new Function('$input', '$getWorkflowStaticData', '$', code)($input, () => ({}), $)[0].json;
  return { name: c.name, persist: r.should_persist, missing: r.missing_fields_es, draft: r.draft_payload };
});
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js no disponible")
class AdapterMatrizTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        adapter = json.loads(ADAPTER.read_text(encoding="utf-8"))
        cls.code = next(n for n in adapter["nodes"] if n["name"] == "Evaluar Persistencia")["parameters"]["jsCode"]

    @staticmethod
    def _base() -> dict:
        return {
            "customer": {"first_name": "Ana", "last_name": "Prueba", "phone": "+525500000965",
                         "email": "ana.prueba@example.invalid", "preferred_contact_channel": "web",
                         "privacy_notice_accepted": True},
            "vehicle": {"make": "Mazda", "model": "MAZDA 3", "model_year": 2021, "odometer_km": 30000,
                        "vin_demo": "SYNDEV20261201965"},
            "dealer": "SYN-065",
            "service": "SRV-CORR-DIAG",
        }

    def _case(self, key: str | None) -> dict:
        c = self._base()
        c["name"] = key or "completo"
        if key is None:
            return c
        if key == "customer.first_name":
            c["customer"]["first_name"] = "Cliente"
        elif key.startswith("customer."):
            c["customer"].pop(key.split(".")[1])
        elif key == "vehicle.vin":
            c["vehicle"].pop("vin_demo")
        elif key.startswith("vehicle."):
            c["vehicle"].pop(key.split(".")[1])
        elif key == "dealer":
            c["dealer"] = None
        elif key == "privacy_notice_accepted":
            c["customer"]["privacy_notice_accepted"] = False
        return c

    def _run(self, cases: list[dict]) -> list[dict]:
        proc = subprocess.run(["node", "-e", ADAPTER_DRIVER, self.code, json.dumps(cases, ensure_ascii=False)],
                              capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        return json.loads(proc.stdout)

    def test_completo_se_registra_y_la_api_lo_acepta(self) -> None:
        for service in ("SRV-CORR-DIAG", "SRV-PREV-10K"):
            with self.subTest(servicio=service):
                c = self._case(None)
                c["service"] = service
                r = self._run([c])[0]
                self.assertTrue(r["persist"], r["missing"])
                # Lo que el Adapter envía cumple la lista de la API.
                self.assertEqual(missing_booking_fields(CreateDraftRequestPayload(**r["draft"])), [])

    def test_sin_servicio_explicito_envia_tipo_y_la_api_lo_acepta(self) -> None:
        c = self._case(None)
        c["service"] = None
        r = self._run([c])[0]
        self.assertTrue(r["persist"])
        self.assertTrue(r["draft"].get("service_code") or r["draft"].get("service_type"))
        self.assertTrue(r["draft"]["message"].strip(), "el Adapter siempre envía la descripción del chat")
        self.assertEqual(missing_booking_fields(CreateDraftRequestPayload(**r["draft"])), [])

    def test_cada_dato_ausente_impide_registrar(self) -> None:
        keys = [k for k, label in ADAPTER_LABELS.items() if label]
        results = {r["name"]: r for r in self._run([self._case(k) for k in keys])}
        for key in keys:
            with self.subTest(dato=key):
                r = results[key]
                self.assertFalse(r["persist"])
                self.assertIsNone(r["draft"])
                self.assertIn(ADAPTER_LABELS[key], r["missing"])


class FormularioTest(unittest.TestCase):
    def test_el_formulario_pide_cada_dato(self) -> None:
        chat = CHAT_JS.read_text(encoding="utf-8")
        for key, label in FRONT_LABELS.items():
            with self.subTest(dato=key):
                self.assertIn(f"noteMissing('{label}", chat)

    def test_el_formulario_envia_cada_dato_a_la_api(self) -> None:
        chat = CHAT_JS.read_text(encoding="utf-8")
        draft = chat[chat.index("const draftPayload = {"):]
        draft = draft[: draft.index("};") + 2]
        for field in ("dealer_code:", "service_code:", "privacy_notice_accepted: true", "first_name:", "email,",
                      "phone,", "last_name:", "model,", "model_year:", "odometer_km:", "vin,"):
            with self.subTest(campo=field):
                self.assertIn(field, draft)


if __name__ == "__main__":
    unittest.main()
