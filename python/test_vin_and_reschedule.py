"""Pruebas unitarias para validación de VIN (17 alfanuméricos), citas duplicadas y reagendamiento verificado."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import ValidationError

from api.auth import get_gateway
from api.config import get_settings
from api.main import app
from api.schemas import DraftCustomerInput
from python.test_preventive_email_confirmation import SmtpQaMockServer

ROOT = Path(__file__).resolve().parent.parent


class _FakeVinRescheduleGateway:
    def __init__(self) -> None:
        self.req_id = str(uuid4())
        self.appt_id = str(uuid4())
        self.dealer_id = str(uuid4())
        self.service_id = str(uuid4())
        self.cust_id = str(uuid4())
        self.veh_id = str(uuid4())
        self.old_slot_id = str(uuid4())
        self.new_slot_id = str(uuid4())
        self.new_hold_id = str(uuid4())
        self.inserted_confirmations: list[dict] = []
        self.active_vin = "3MZBPAML8MM200001"

    async def rpc(self, fn_name: str, payload: dict | None = None):
        payload = payload or {}
        if fn_name == "check_active_booking_by_vin":
            vin = str(payload.get("p_vin") or "").upper()
            if vin == self.active_vin:
                return {
                    "has_active_booking": True,
                    "booking_type": "appointment",
                    "request_id": self.req_id,
                    "request_number": "REQ-DRF-TEST0001",
                    "status": "confirmed",
                    "confirmation_code": "CONF-SYN020-ABCD1234",
                    "dealer_code": "SYN-020",
                    "dealer_name": "Concesionaria ficticia 020",
                    "starts_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
                }
            return {"has_active_booking": False}

        if fn_name in ("create_slot_hold", "create_reschedule_slot_hold"):
            return {
                "hold_id": self.new_hold_id,
                "slot_id": payload.get("p_slot_id"),
                "dealer_id": self.dealer_id,
                "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=60)).isoformat(),
            }

        raise AssertionError(f"RPC inesperado en fake: {fn_name}")

    async def rest_get(self, table: str, params: dict | None = None):
        params = params or {}
        if table == "service_requests":
            req_num = str(params.get("request_number") or "")
            if req_num == "eq.REQ-DRF-TEST0001" or params.get("id") == f"eq.{self.req_id}":
                return [{
                    "id": self.req_id,
                    "request_number": "REQ-DRF-TEST0001",
                    "dealer_id": self.dealer_id,
                    "service_id": self.service_id,
                    "service_type": "preventive",
                    "status": "confirmed",
                    "customer_id": self.cust_id,
                    "vehicle_id": self.veh_id,
                    "is_safety_critical": False,
                }]
            return []

        if table == "appointments":
            return [{
                "id": self.appt_id,
                "request_id": self.req_id,
                "slot_id": self.old_slot_id,
                "dealer_id": self.dealer_id,
                "service_id": self.service_id,
                "hold_id": str(uuid4()),
                "status": "confirmed",
                "confirmation_code": "CONF-SYN020-ABCD1234",
                "confirmed_at": datetime.now(timezone.utc).isoformat(),
            }]

        if table == "customers":
            return [{
                "id": self.cust_id,
                "first_name": "Ana",
                "last_name": "Prueba",
                "email": "cliente.syn064@example.com",
                "phone": "+525500000964",
            }]

        if table == "vehicles":
            return [{"id": self.veh_id, "vin_demo": self.active_vin, "plate_demo": "ABC123D"}]

        if table == "dealers":
            return [{
                "id": self.dealer_id,
                "code": "SYN-020",
                "name": "Concesionaria ficticia 020",
                "address": "Av. Demo 20",
                "city": "CDMX",
                "state": "Ciudad de México",
                "timezone": "America/Mexico_City",
            }]

        if table == "availability_slots":
            slot_eq = str(params.get("id") or "")
            base_dt = datetime.now(timezone.utc) + timedelta(days=1)
            if slot_eq == f"eq.{self.new_slot_id}":
                base_dt = base_dt.replace(hour=22, minute=0, second=0, microsecond=0)
            else:
                base_dt = base_dt.replace(hour=15, minute=0, second=0, microsecond=0)
            return [{
                "id": self.new_slot_id if slot_eq == f"eq.{self.new_slot_id}" else self.old_slot_id,
                "dealer_id": self.dealer_id,
                "starts_at": base_dt.isoformat(),
                "ends_at": (base_dt + timedelta(hours=1)).isoformat(),
            }]

        if table == "services":
            return [{"code": "SRV-PREV-20K", "name": "S2 · Mantenimiento Preventivo 20,000 km"}]

        return []

    async def rest_insert(self, table: str, payload: dict):
        if table == "customer_email_confirmations":
            row = {"id": str(uuid4()), **payload}
            self.inserted_confirmations.append(row)
            return [row]
        return [payload]

    async def rest_patch(self, table: str, params: dict, payload: dict):
        if table == "customer_email_confirmations" and self.inserted_confirmations:
            self.inserted_confirmations[-1].update(payload)
            return [self.inserted_confirmations[-1]]
        return [payload]


class VinAndRescheduleTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.gateway = _FakeVinRescheduleGateway()
        app.dependency_overrides[get_gateway] = lambda: self.gateway
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()

    def test_draft_requires_nonblank_surname(self) -> None:
        # Desde 2026-12-01 la obligatoriedad vive en api/booking_requirements.py (un solo 422 en español).
        from api.booking_requirements import missing_booking_fields
        from api.schemas import CreateDraftRequestPayload

        base = {
            "idempotency_key": "synthetic-surname", "dealer_code": "SYN-064", "service_code": "SRV-PREV-10K",
            "privacy_notice_accepted": True,
            "vehicle": {"model": "Mazda 3", "model_year": 2021, "odometer_km": 30000, "vin_demo": "SYNDEV20261201064"},
        }
        customer = {"first_name": "Cliente Sintético", "phone": "+12025550164", "email": "cliente.sintetico@example.invalid"}
        for value in (None, "", "   ", "\t\n"):
            with self.subTest(surname=value):
                body = CreateDraftRequestPayload(**base, customer={**customer, "last_name": value})
                self.assertIn("customer.last_name", missing_booking_fields(body))
        body = CreateDraftRequestPayload(**base, customer=customer)
        self.assertIn("customer.last_name", missing_booking_fields(body))
        self.assertEqual(
            DraftCustomerInput(**customer, last_name=" Prueba ").last_name,
            "Prueba",
        )
    def test_check_vin_rejects_invalid_length(self) -> None:
        res = self.client.get("/api/v1/requests/check-vin/ABC123")
        self.assertEqual(res.status_code, 422)

    def test_check_vin_detects_active_and_free(self) -> None:
        res_busy = self.client.get(f"/api/v1/requests/check-vin/{self.gateway.active_vin.lower()}")
        self.assertEqual(res_busy.status_code, 200)
        body_busy = res_busy.json()
        self.assertTrue(body_busy["has_active_booking"])
        self.assertEqual(body_busy["request_number"], "REQ-DRF-TEST0001")

        res_free = self.client.get("/api/v1/requests/check-vin/3MZBPAML8MM299999")
        self.assertEqual(res_free.status_code, 200)
        self.assertFalse(res_free.json()["has_active_booking"])

    def test_reschedule_requires_folio_and_ownership(self) -> None:
        res_missing_id = self.client.post("/api/v1/appointments/reschedule", json={"email": "cliente.syn064@example.com"})
        self.assertEqual(res_missing_id.status_code, 422)

        res_missing_owner = self.client.post("/api/v1/appointments/reschedule", json={"request_number": "REQ-DRF-TEST0001"})
        self.assertEqual(res_missing_owner.status_code, 422)

        res_wrong_owner = self.client.post(
            "/api/v1/appointments/reschedule",
            json={"request_number": "REQ-DRF-TEST0001", "email": "intruso@correo.com"},
        )
        self.assertEqual(res_wrong_owner.status_code, 403)

    def test_reschedule_lookup_and_smtp_dispatch(self) -> None:
        res_lookup = self.client.post(
            "/api/v1/appointments/reschedule",
            json={"request_number": "REQ-DRF-TEST0001", "vin": self.gateway.active_vin},
        )
        self.assertEqual(res_lookup.status_code, 200)
        self.assertEqual(res_lookup.json()["action"], "lookup")
        self.assertTrue(res_lookup.json()["verified"])

        srv = SmtpQaMockServer(host="127.0.0.1", port=0, mode="accept_250")
        port = srv.start()
        try:
            cfg = replace(
                get_settings(),
                smtp_host="127.0.0.1",
                smtp_port=port,
                smtp_use_ssl=False,
                smtp_use_tls=False,
                smtp_user="",
                smtp_password="",
            )
            with patch("api.routers.appointments.get_settings", return_value=cfg):
                res_resched = self.client.post(
                    "/api/v1/appointments/reschedule",
                    json={
                        "request_number": "REQ-DRF-TEST0001",
                        "email": "cliente.syn064@example.com",
                        "new_slot_id": self.gateway.new_slot_id,
                        "channel": "web",
                    },
                )
                self.assertEqual(res_resched.status_code, 200)
                body = res_resched.json()
                self.assertEqual(body["action"], "reschedule_pending_confirmation")
                self.assertEqual(body["confirmation_window_minutes"], 60)
                self.assertEqual(body["email_delivery_status"], "sent")
                self.assertEqual(len(self.gateway.inserted_confirmations), 1)
                self.assertEqual(self.gateway.inserted_confirmations[0]["delivery_status"], "sent")
                self.assertEqual(
                    self.gateway.inserted_confirmations[0]["replaces_appointment_id"],
                    self.gateway.appt_id,
                )
        finally:
            srv.stop()

    def test_reschedule_rejects_slot_not_at_requested_hour(self) -> None:
        # Consentimiento (2026-12-02): el nuevo horario debe empezar a la hora que pidió el cliente.
        calls: list[str] = []
        original_rpc = self.gateway.rpc

        async def tracking_rpc(fn_name: str, payload: dict | None = None):
            calls.append(fn_name)
            return await original_rpc(fn_name, payload)

        self.gateway.rpc = tracking_rpc
        res = self.client.post(
            "/api/v1/appointments/reschedule",
            json={
                "request_number": "REQ-DRF-TEST0001",
                "email": "cliente.syn064@example.com",
                "new_slot_id": self.gateway.new_slot_id,
                "requested_hour": 10,
                "channel": "telegram",
            },
        )
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()["error_code"], "SLOT_HOUR_MISMATCH")
        self.assertNotIn("create_reschedule_slot_hold", calls)
        self.assertEqual(self.gateway.inserted_confirmations, [])

        # El horario falso empieza a las 22:00 UTC, 16:00 en America/Mexico_City.
        srv = SmtpQaMockServer(host="127.0.0.1", port=0, mode="accept_250")
        port = srv.start()
        try:
            cfg = replace(get_settings(), smtp_host="127.0.0.1", smtp_port=port, smtp_use_ssl=False,
                          smtp_use_tls=False, smtp_user="", smtp_password="")
            with patch("api.routers.appointments.get_settings", return_value=cfg):
                ok = self.client.post(
                    "/api/v1/appointments/reschedule",
                    json={
                        "request_number": "REQ-DRF-TEST0001",
                        "email": "cliente.syn064@example.com",
                        "new_slot_id": self.gateway.new_slot_id,
                        "requested_hour": 16,
                        "channel": "telegram",
                    },
                )
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.json()["action"], "reschedule_pending_confirmation")
            self.assertIn("create_reschedule_slot_hold", calls)
        finally:
            srv.stop()

        bad = self.client.post(
            "/api/v1/appointments/reschedule",
            json={"request_number": "REQ-DRF-TEST0001", "email": "cliente.syn064@example.com", "requested_hour": 24},
        )
        self.assertEqual(bad.status_code, 422)

    def test_reschedule_rejects_slot_not_on_requested_date(self) -> None:
        # El horario falso es de mañana (UTC) a las 22:00 UTC: 16:00 del mismo día en America/Mexico_City.
        slot_day = (datetime.now(timezone.utc) + timedelta(days=1)).date()
        calls: list[str] = []
        original_rpc = self.gateway.rpc

        async def tracking_rpc(fn_name: str, payload: dict | None = None):
            calls.append(fn_name)
            return await original_rpc(fn_name, payload)

        self.gateway.rpc = tracking_rpc
        base = {"request_number": "REQ-DRF-TEST0001", "email": "cliente.syn064@example.com",
                "new_slot_id": self.gateway.new_slot_id, "requested_hour": 16, "channel": "telegram"}
        res = self.client.post("/api/v1/appointments/reschedule",
                               json={**base, "requested_date": (slot_day + timedelta(days=1)).isoformat()})
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()["error_code"], "SLOT_DATE_MISMATCH")
        self.assertNotIn("create_reschedule_slot_hold", calls)

        srv = SmtpQaMockServer(host="127.0.0.1", port=0, mode="accept_250")
        port = srv.start()
        try:
            cfg = replace(get_settings(), smtp_host="127.0.0.1", smtp_port=port, smtp_use_ssl=False,
                          smtp_use_tls=False, smtp_user="", smtp_password="")
            with patch("api.routers.appointments.get_settings", return_value=cfg):
                ok = self.client.post("/api/v1/appointments/reschedule",
                                      json={**base, "requested_date": slot_day.isoformat()})
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.json()["action"], "reschedule_pending_confirmation")
        finally:
            srv.stop()

        bad = self.client.post("/api/v1/appointments/reschedule", json={**base, "requested_date": "2026-02-31"})
        self.assertEqual(bad.status_code, 422)

    def test_frontend_and_n8n_contract_checks(self) -> None:
        html_txt = (ROOT / "frontend/chat.html").read_text(encoding="utf-8")
        self.assertIn('id="veh-vin"', html_txt)
        self.assertIn('id="veh-plate"', html_txt)
        self.assertIn("Seleccione el estado", html_txt)
        self.assertIn("Seleccione el distribuidor", html_txt)
        self.assertIn("Seleccione el servicio", html_txt)

        ia_wf = json.loads((ROOT / "n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json").read_text(encoding="utf-8"))
        self.assertTrue(any(n["name"] == "Consultar o Reagendar Cita" for n in ia_wf["nodes"]))

    def test_all_n8n_expressions_compile_as_valid_js(self) -> None:
        import subprocess
        exprs: list[tuple[str, str]] = []

        def collect(obj, path=""):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    collect(v, f"{path}.{k}")
            elif isinstance(obj, list):
                for idx, v in enumerate(obj):
                    collect(v, f"{path}[{idx}]")
            elif isinstance(obj, str) and obj.startswith("={{") and obj.endswith("}}"):
                exprs.append((path, obj[3:-2].strip()))

        for wf_name in (
            "mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json",
            "mazda-posventa-multichannel-adapter-dev-sanitized.json",
            "mazda-posventa-orchestrator-dev-sanitized.json",
        ):
            wf = json.loads((ROOT / "n8n/workflows" / wf_name).read_text(encoding="utf-8"))
            collect(wf, wf_name)

        self.assertGreater(len(exprs), 5)
        js_check = (
            "const items = " + json.dumps(exprs) + ";\n"
            "for (const [loc, code] of items) {\n"
            "  try { new Function('$json', '$now', '$fromAI', '$env', '$', 'return (' + code + ');'); }\n"
            "  catch (e) { console.error('SYNTAX_ERR:', loc, e.message); process.exit(1); }\n"
            "}\n"
        )
        proc = subprocess.run(["node", "-e", js_check], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)

    def test_confirmation_email_includes_vehicle_and_google_maps_link(self) -> None:
        from api.email_service import build_google_maps_url, build_preventive_confirmation_email, format_vehicle_summary
        veh_summary, veh_vin = format_vehicle_summary({
            "make": "Mazda",
            "model": "Mazda 3",
            "model_year": 2021,
            "vin_demo": "3MZBPCCL7MM212728",
        })
        self.assertEqual(veh_summary, "Mazda 3 - 2021")
        self.assertEqual(veh_vin, "3MZBPCCL7MM212728")
        maps_url = build_google_maps_url(
            address="Blvd. Bernardo Quintana Ficticio 400, Col. Álamos Demo",
            city="Santiago de Querétaro",
            state="Querétaro",
            postal_code="76020",
        )
        self.assertIn("https://www.google.com/maps/dir/?api=1&destination=", maps_url)
        self.assertNotIn("Ficticio", maps_url)
        msg = build_preventive_confirmation_email(
            to_email="ana.prueba@example.invalid",
            from_email="Mazda Posventa <no-reply@mazda.local>",
            customer_name="Ana Prueba",
            request_number="REQ-DRF-E919B299",
            dealer_name="Concesionaria ficticia 064",
            dealer_address="Blvd. Bernardo Quintana 400, Querétaro",
            service_name="S2 · Mantenimiento Preventivo 20,000 km",
            slot_date="2026-11-27",
            slot_time="11:00",
            expires_at_label="12:00 hrs",
            confirm_url="https://example.org/confirm?token=abc",
            vehicle_summary=veh_summary,
            vehicle_vin=veh_vin,
            vehicle_plate="UKP-942-A",
            google_maps_url=maps_url,
        )
        raw_mime = msg.as_string()
        self.assertIn("Mazda 3 - 2021", raw_mime)
        self.assertIn("3MZBPCCL7MM212728", raw_mime)
        self.assertIn("UKP-942-A", raw_mime)
        self.assertIn("google.com/maps/dir", raw_mime)

        bridge_wf = json.loads((ROOT / "n8n/workflows/mazda-posventa-availability-bridge-dev-sanitized.json").read_text(encoding="utf-8"))
        draft_val = next(n for n in bridge_wf["nodes"] if n["name"] == "Validar Payload Draft")
        self.assertIn("vin_demo", draft_val["parameters"]["jsCode"])
        self.assertIn("plate_demo", draft_val["parameters"]["jsCode"])

    def test_manual_outbox_trigger_requires_auth_and_processes_batch(self) -> None:
        from api.auth import ActorContext, require_authenticated_actor

        panel_html = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
        self.assertIn('id="btn-process-outbox"', panel_html)

        res_unauth = self.client.post("/api/v1/appointments/outbox/process")
        self.assertEqual(res_unauth.status_code, 401)

        async def _fake_batch(**kwargs):
            return {"claimed": 1, "processed": 1, "retry_or_failed": 0, "claim_errors": 0}

        app.dependency_overrides[require_authenticated_actor] = lambda: ActorContext(
            actor_type="advisor",
            role="advisor",
            user_id=uuid4(),
            dealer_id=uuid4(),
        )
        try:
            with patch("api.jobs.process_booking_outbox.process_booking_outbox_batch", side_effect=_fake_batch):
                res_ok = self.client.post("/api/v1/appointments/outbox/process")
                self.assertEqual(res_ok.status_code, 200)
                body = res_ok.json()
                self.assertTrue(body["ok"])
                self.assertEqual(body["processed"], 1)
                self.assertIn("1 cita(s) confirmada(s)", body["message_es"])
        finally:
            app.dependency_overrides.pop(require_authenticated_actor, None)

    def test_corrective_flow_safety_memory_draft_fingerprint_and_error_unwrapping(self) -> None:
        import subprocess

        chat_js = (ROOT / "frontend/js/chat.js").read_text(encoding="utf-8")
        self.assertIn("computeDraftFingerprint", chat_js)
        self.assertIn("invalidateDraftIfContextChanged", chat_js)
        self.assertIn("unwrapEmbeddedError", chat_js)
        self.assertIn("params.set('service_type', state.selectedCategory)", chat_js)

        ia_wf = json.loads((ROOT / "n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json").read_text(encoding="utf-8"))
        guard_code = next(n for n in ia_wf["nodes"] if n["name"] == "Validar Contrato y Guardia Previa")["parameters"]["jsCode"]
        decision_code = next(n for n in ia_wf["nodes"] if n["name"] == "Validar Decision y Reglas Negocio")["parameters"]["jsCode"]
        ab_wf = json.loads((ROOT / "n8n/workflows/mazda-posventa-availability-bridge-dev-sanitized.json").read_text(encoding="utf-8"))
        hold_fmt_code = next(n for n in ab_wf["nodes"] if n["name"] == "Formatear Respuesta Hold")["parameters"]["jsCode"]

        # Verificar en Node.js:
        # 1) "testigo y vibra" o preguntas de seguimiento no se quedan trabadas con safety_alert aunque Gemini arrastre safety_signals de memoria
        # 2) "pedal esponjoso" sí activa safety_alert
        # 3) Formatear Respuesta Hold desempaca '409 - "{\"error_code\":...}"' sin filtrar JSON crudo
        node_script = f"""
const gFollow = (() => {{
  const $input = {{ first: () => ({{ json: {{ correlation_id: 'corr_test_1234', idempotency_key: 'web:sess1:msg2', channel: 'web', message: 'Entonces no puedo agendar la cita virtual para este servicio?', customer: {{ first_name: 'Ana' }} }} }}) }};
  return (() => {{ {guard_code} }})()[0].json;
}})();
if (gFollow.has_safety_critical !== false) throw new Error('Follow-up should not trigger guard');

const dFollow = (() => {{
  const $ = () => ({{ first: () => ({{ json: gFollow }}) }});
  const $input = {{ first: () => ({{ json: {{ intent: 'appointment_availability', safety_signals: ['testigo encendido en memoria'], summary_es: 'Para diagnósticos generales sí puedes apartar horario de 15 min con aprobación de asesor.' }} }}) }};
  return (() => {{ {decision_code} }})()[0].json.response;
}})();
if (dFollow.safety_alert !== false) throw new Error('Stale memory safety_signals must not lock follow-up');
if (!dFollow.message_es.includes('15 min')) throw new Error('summary_es was overwritten');

const gBrake = (() => {{
  const $input = {{ first: () => ({{ json: {{ correlation_id: 'corr_test_1235', idempotency_key: 'web:sess1:msg3', channel: 'web', message: 'Siento el pedal esponjoso y no frena bien', customer: {{ first_name: 'Ana' }} }} }}) }};
  return (() => {{ {guard_code} }})()[0].json;
}})();
if (gBrake.has_safety_critical !== true) throw new Error('Spongy brake pedal must trigger safety critical');

const holdErr = (() => {{
  const $input = {{ first: () => ({{ json: {{ error: {{ message: '409 - \"{{\\\\\"error_code\\\\\":\\\\\"AVAILABILITY_CONFLICT\\\\\",\\\\\"message\\\\\":\\\\\"El tipo de servicio de la solicitud no coincide con el horario\\\\\",\\\\\"detail\\\\\":null}}\"', status: 409 }} }} }}) }};
  return (() => {{ {hold_fmt_code} }})()[0].json;
}})();
if (holdErr.http_status !== 409 || holdErr.error_code !== 'AVAILABILITY_CONFLICT') throw new Error('Bad error code: ' + JSON.stringify(holdErr));
if (holdErr.message_es !== 'El tipo de servicio de la solicitud no coincide con el horario') throw new Error('Raw JSON leaked: ' + holdErr.message_es);
console.log('NODE_VERIFICATION_OK');
"""
        proc = subprocess.run(["node", "-e", node_script], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
        self.assertIn("NODE_VERIFICATION_OK", proc.stdout)

    def test_other_corrective_service_migration_and_ui_wiring(self) -> None:
        mig_sql = (ROOT / "supabase/migrations/20261127002300_add_other_corrective_service.sql").read_text(encoding="utf-8")
        self.assertIn("'SRV-CORR-OTRO'", mig_sql)
        self.assertIn("Otro (especificar falla o síntoma)", mig_sql)

        chat_html = (ROOT / "frontend/chat.html").read_text(encoding="utf-8")
        self.assertIn('id="other-problem-wrap"', chat_html)
        self.assertIn('id="custom-problem-desc"', chat_html)

        chat_js = (ROOT / "frontend/js/chat.js").read_text(encoding="utf-8")
        self.assertIn("SRV-CORR-OTRO", chat_js)
        self.assertIn("updateOtherProblemVisibility", chat_js)
        self.assertIn("describir brevemente el problema o síntoma", chat_js)

        panel_api = (ROOT / "frontend/js/api.js").read_text(encoding="utf-8")
        panel_ui = (ROOT / "frontend/js/ui.js").read_text(encoding="utf-8")
        self.assertIn("services?select=id,code,name,service_category,default_duration_minutes&is_active=eq.true", panel_api)
        self.assertIn("Servicio solicitado", panel_ui)
        self.assertIn("vin_demo", panel_ui)

    def test_past_slots_filtered_and_sibling_slot_resolved_on_hold(self) -> None:
        from datetime import timedelta, timezone
        from api.auth import ActorContext, require_authenticated_actor
        from api.config import get_settings

        dealer_id = str(uuid4())
        req_id = str(uuid4())
        prev_slot_id = str(uuid4())
        corr_slot_id = str(uuid4())
        past_slot_id = str(uuid4())
        hold_id = str(uuid4())

        now_utc = datetime.now(timezone.utc)
        past_iso = (now_utc - timedelta(hours=3)).isoformat().replace("+00:00", "Z")
        future_iso = (now_utc + timedelta(hours=18)).isoformat().replace("+00:00", "Z")
        future_end_iso = (now_utc + timedelta(hours=19)).isoformat().replace("+00:00", "Z")
        future_date = (now_utc + timedelta(hours=18)).date().isoformat()

        recorded_rpc_slot: list[str] = []

        class _HoldAvailGateway:
            settings = get_settings()

            async def rest_get(self, table: str, params=None):
                p = dict(params) if isinstance(params, list) else (params or {})
                if table == "dealers":
                    return [{
                        "id": dealer_id,
                        "code": "SYN-064",
                        "name": "Concesionaria ficticia 064 — NO REAL",
                        "city": "Querétaro",
                        "state": "Querétaro",
                        "timezone": "America/Mexico_City",
                        "is_active": True,
                    }]
                if table == "v_branch_availability":
                    return [
                        {
                            "slot_id": past_slot_id,
                            "dealer_id": dealer_id,
                            "dealer_code": "SYN-064",
                            "dealer_name": "Concesionaria ficticia 064 — NO REAL",
                            "dealer_timezone": "America/Mexico_City",
                            "service_type": "corrective",
                            "service_id": None,
                            "service_code": None,
                            "service_name": None,
                            "starts_at": past_iso,
                            "ends_at": past_iso,
                            "local_date": now_utc.date().isoformat(),
                            "local_starts_at": "09:00:00",
                            "local_ends_at": "10:00:00",
                            "capacity": 1,
                            "reserved_count": 0,
                            "held_count": 0,
                            "available_capacity": 1,
                            "slot_is_active": True,
                            "exception_is_closed": False,
                            "exception_reason": None,
                            "is_bookable": True,
                        },
                        {
                            "slot_id": corr_slot_id,
                            "dealer_id": dealer_id,
                            "dealer_code": "SYN-064",
                            "dealer_name": "Concesionaria ficticia 064 — NO REAL",
                            "dealer_timezone": "America/Mexico_City",
                            "service_type": "corrective",
                            "service_id": None,
                            "service_code": None,
                            "service_name": None,
                            "starts_at": future_iso,
                            "ends_at": future_end_iso,
                            "local_date": future_date,
                            "local_starts_at": "12:00:00",
                            "local_ends_at": "13:00:00",
                            "capacity": 1,
                            "reserved_count": 0,
                            "held_count": 0,
                            "available_capacity": 1,
                            "slot_is_active": True,
                            "exception_is_closed": False,
                            "exception_reason": None,
                            "is_bookable": True,
                        },
                    ]
                if table == "availability_slots":
                    if p.get("id") == f"eq.{past_slot_id}":
                        return [{"id": past_slot_id, "dealer_id": dealer_id, "service_type": "corrective", "starts_at": past_iso, "ends_at": past_iso}]
                    if p.get("id") == f"eq.{prev_slot_id}":
                        return [{"id": prev_slot_id, "dealer_id": dealer_id, "service_type": "preventive", "starts_at": future_iso, "ends_at": future_end_iso}]
                    if p.get("service_type") == "eq.corrective" and p.get("starts_at") == f"eq.{future_iso}":
                        return [{"id": corr_slot_id, "capacity": 1, "reserved_count": 0, "held_count": 0, "is_active": True}]
                if table == "service_requests":
                    return [{"id": req_id, "dealer_id": dealer_id, "service_type": "corrective", "service_id": None, "is_safety_critical": False}]
                if table == "slot_holds":
                    return [{
                        "id": hold_id,
                        "slot_id": corr_slot_id,
                        "dealer_id": dealer_id,
                        "service_id": None,
                        "request_id": req_id,
                        "channel": "web",
                        "hold_token": "hold_test_sibling",
                        "status": "active",
                        "expires_at": future_end_iso,
                        "released_at": None,
                        "converted_at": None,
                        "created_at": now_utc.isoformat(),
                    }]
                return []

            async def rpc(self, fn: str, payload=None):
                if fn == "create_slot_hold":
                    recorded_rpc_slot.append(payload["p_slot_id"])
                    return hold_id
                return {}

        app.dependency_overrides[get_gateway] = lambda: _HoldAvailGateway()
        app.dependency_overrides[require_authenticated_actor] = lambda: ActorContext(actor_type="internal", role="internal")
        try:
            # 1) only_bookable=true excluye slots pasados de hoy
            r_av = self.client.get(f"/api/v1/branches/SYN-064/availability?date={future_date}&only_bookable=true")
            self.assertEqual(r_av.status_code, 200)
            returned_ids = [s["slot_id"] for s in r_av.json()["slots"]]
            self.assertEqual(returned_ids, [corr_slot_id])

            # 2) intentar apartar un slot pasado devuelve 409 PAST_SLOT_NOT_ALLOWED
            r_past = self.client.post("/api/v1/availability/holds", json={
                "slot_id": past_slot_id,
                "channel": "web",
                "hold_token": "hold_past_1234",
                "request_id": req_id,
                "ttl_minutes": 15,
            })
            self.assertEqual(r_past.status_code, 409)
            self.assertEqual(r_past.json()["error_code"], "PAST_SLOT_NOT_ALLOWED")

            # 3) si el chat extrajo el slot preventive de las 12:00 pero la solicitud es corrective, resuelve automáticamente al slot corrective hermano de las 12:00
            r_sib = self.client.post("/api/v1/availability/holds", json={
                "slot_id": prev_slot_id,
                "channel": "web",
                "hold_token": "hold_test_sibling",
                "request_id": req_id,
                "ttl_minutes": 15,
            })
            self.assertEqual(r_sib.status_code, 201)
            self.assertEqual(recorded_rpc_slot, [corr_slot_id])
        finally:
            app.dependency_overrides[get_gateway] = lambda: self.gateway
            app.dependency_overrides.pop(require_authenticated_actor, None)

    def test_corrective_email_support_footer_and_non_expiring_hold_migration(self) -> None:
        from api.email_service import (
            MAZDA_SUPPORT_EMAIL,
            MAZDA_SUPPORT_PHONE,
            MAZDA_SUPPORT_WHATSAPP,
            build_advisor_resolution_email,
            build_corrective_received_email,
            build_preventive_confirmation_email,
        )
        from api.schemas import AdvisorDecisionRequest

        # 1) Todas las plantillas de correo incluyen teléfono, WhatsApp y soporte.posventa@prototipo-mazda.invalid
        prev_msg = build_preventive_confirmation_email(
            to_email="cliente@test.mx",
            from_email="Mazda <no-reply@test.mx>",
            customer_name="Ana Prueba",
            request_number="REQ-DRF-0001",
            dealer_name="Mazda Querétaro",
            dealer_address="Blvd. Bernardo Quintana 400",
            service_name="S1 · 10,000 km",
            slot_date="2026-11-28",
            slot_time="10:00",
            expires_at_label="11:00 hrs",
            confirm_url="https://test.mx/confirm?token=abc",
            vehicle_summary="Mazda 3 - 2021",
            vehicle_vin="3MZBPCCL7MM212726",
        )
        corr_msg = build_corrective_received_email(
            to_email="cliente@test.mx",
            from_email="Mazda <no-reply@test.mx>",
            customer_name="Ana Prueba",
            request_number="REQ-DRF-0002",
            dealer_name="Mazda Querétaro",
            dealer_address="Blvd. Bernardo Quintana 400",
            service_name="Diagnóstico general de taller",
            slot_date="2026-11-28",
            slot_time="12:00",
            customer_description="Vibración leve en el arranque",
            vehicle_summary="Mazda 3 - 2021",
            vehicle_vin="3MZBPCCL7MM212726",
        )
        res_msg = build_advisor_resolution_email(
            to_email="cliente@test.mx",
            from_email="Mazda <no-reply@test.mx>",
            customer_name="Ana Prueba",
            request_number="REQ-DRF-0002",
            status_kind="confirmed",
            dealer_name="Mazda Querétaro",
            dealer_address="Blvd. Bernardo Quintana 400",
            service_name="Diagnóstico general de taller",
            slot_date="2026-11-28",
            slot_time="12:00",
            confirmation_code="CONF-TEST-002",
            vehicle_summary="Mazda 3 - 2021",
            vehicle_vin="3MZBPCCL7MM212726",
        )
        for m in (prev_msg, corr_msg, res_msg):
            raw = m.as_string()
            for part in m.walk():
                if part.get_content_type() in {"text/plain", "text/html"}:
                    payload = part.get_payload(decode=True).decode("utf-8", errors="ignore")
                    self.assertIn(MAZDA_SUPPORT_PHONE, payload)
                    self.assertIn(MAZDA_SUPPORT_WHATSAPP, payload)
                    self.assertIn(MAZDA_SUPPORT_EMAIL, payload)
            self.assertTrue(raw)

        # 2) IA_agentTools contiene contacto oficial de soporte y cero invención
        ia_wf = (ROOT / "n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json").read_text(encoding="utf-8")
        self.assertIn(MAZDA_SUPPORT_EMAIL, ia_wf)
        self.assertIn(MAZDA_SUPPORT_PHONE, ia_wf)
        self.assertIn(MAZDA_SUPPORT_WHATSAPP, ia_wf)

        # 3) Migración 024 mantiene apartado correctivo sin expirar a los 15 minutos
        mig_024 = (ROOT / "supabase/migrations/20261127002400_corrective_hold_until_advisor_review.sql").read_text(encoding="utf-8")
        self.assertIn("if v_req.service_type = 'corrective' then", mig_024)
        self.assertIn("interval '30 days'", mig_024)

        # 4) AdvisorDecisionRequest acepta todas las acciones del Panel del Asesor
        for act in ("mark_parts_available", "request_more_info", "escalate_safety", "authorize", "reject"):
            req_model = AdvisorDecisionRequest(request_id=uuid4(), action=act, idempotency_key="idem_test_1234")
            self.assertEqual(req_model.action, act)

    def test_ux_audit_4_points_portal_and_advisor_panel(self) -> None:
        chat_html = (ROOT / "frontend/chat.html").read_text(encoding="utf-8")
        chat_css = (ROOT / "frontend/css/chat.css").read_text(encoding="utf-8")
        chat_js = (ROOT / "frontend/js/chat.js").read_text(encoding="utf-8")
        index_html = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
        styles_css = (ROOT / "frontend/css/styles.css").read_text(encoding="utf-8")
        requests_js = (ROOT / "frontend/js/requests.js").read_text(encoding="utf-8")
        ui_js = (ROOT / "frontend/js/ui.js").read_text(encoding="utf-8")
        main_js = (ROOT / "frontend/js/main.js").read_text(encoding="utf-8")

        # Punto 1: Desacoplar rojo de marca (#9e1b32) de estados de foco/selección activa
        self.assertIn("--mz-focus: #1e3a5f;", chat_css)
        self.assertIn("--mz-select-border: #14181f;", chat_css)
        self.assertNotIn("outline: 2px solid var(--mz-crimson);", chat_css)
        self.assertIn('content: "✓ ";', chat_css)
        self.assertIn("border-color: #1e3a5f;", styles_css)
        self.assertIn(".btn-approve", styles_css)
        self.assertIn("btn btn-approve", main_js)

        # Punto 2: Filtro de C.P. del CLIENTE con etiqueta clara + ciudad primero en distribuidores
        self.assertIn('id="customer-cp"', chat_html)
        self.assertIn("Tu código postal", chat_html)
        self.assertIn("no el de la concesionaria", chat_html)
        self.assertIn("resolveStateFromPostalCode", chat_js)
        self.assertIn("applyCustomerPostalCodeFilter", chat_js)
        self.assertIn("formatBranchOptionLabel", chat_js)

        # Punto 3: Stepper interactivo 1-2-3, asteriscos obligatorios, validación temprana y atajo VIN
        self.assertIn('class="req-star"', chat_html)
        self.assertIn('id="btn-vin-reschedule"', chat_html)
        self.assertIn("updateHeroStepProgress", chat_js)
        self.assertIn("validateEmailOrPhoneField", chat_js)
        self.assertIn("scrollIntoView", chat_js)

        # Punto 4: Ergonomía B2B en Panel del Asesor (apartado visible, stepper y auto-procesamiento outbox)
        self.assertIn('id="detail-workflow-stepper"', index_html)
        self.assertIn('id="detail-hold-box"', index_html)
        self.assertIn("getActiveHoldForRequest", requests_js)
        self.assertIn("getSlotById", requests_js)
        self.assertIn("renderWorkflowStepper", ui_js)
        self.assertIn("Horario apartado por el cliente", index_html)
        self.assertIn("await triggerBookingOutboxWorker(config, accessToken);", main_js)
        self.assertIn('<select id="dash-modality" aria-describedby="dash-modality-note">', index_html)
        self.assertIn(
            '<p id="dash-modality-note" class="muted hotl-note">'
            'Filtra la cola; los indicadores muestran todas las modalidades.</p>',
            index_html,
        )

    def test_anti_hallucination_vin_slot_and_email_rfc_headers(self) -> None:
        import subprocess
        from api.email_service import build_corrective_received_email, build_preventive_confirmation_email

        # 1) Encabezados RFC 5322 (Date y Message-ID alineado al dominio del remitente)
        msg = build_preventive_confirmation_email(
            to_email="ana.prueba@example.invalid",
            from_email="Mazda Posventa <cliente.syn064@example.com>",
            customer_name="Ana Prueba",
            request_number="REQ-DRF-TEST99",
            dealer_name="Mazda CDMX",
            dealer_address="Av. Insurgentes Sur 100",
            service_name="S5 · 50,000 km",
            slot_date="2026-11-30",
            slot_time="13:00",
            expires_at_label="14:00 hrs",
            confirm_url="https://test.mx/confirm?token=xyz",
        )
        self.assertIsNotNone(msg["Date"])
        self.assertIsNotNone(msg["Message-ID"])
        self.assertIn("@example.com>", msg["Message-ID"])

        # 1b) El correo correctivo usa recuadro amarillo pastel degradado para espera de asesor
        corr_msg = build_corrective_received_email(
            to_email="ana.prueba@example.invalid",
            from_email="Mazda Posventa <cliente.syn064@example.com>",
            customer_name="Ana Prueba",
            request_number="REQ-DRF-TEST99",
            dealer_name="Mazda CDMX",
            dealer_address="Av. Insurgentes Sur 100",
            service_name="Alineación y balanceo",
            slot_date="2026-11-30",
            slot_time="13:00",
        )
        corr_html = corr_msg.get_body(preferencelist=("html",)).get_content()
        self.assertIn("linear-gradient(135deg,#fefce8 0%,#fef3c7 100%)", corr_html)
        self.assertIn("#78350f", corr_html)
        self.assertNotIn("#eff6ff", corr_html)

        # 2) Reproducción exacta del caso REQ-DRF-E595FBFF en nodos JS de Multichannel Adapter:
        #    - Si el usuario escribe "mazda 3 2021, con 49999km, ACEPTO" (SIN VIN y SIN elegir hora)
        #    - Y el LLM inventa vin_demo="1YVHP83A3M5123456" y slot_id="9d9eec75-f19e-44e9-a347-f35287c73975"
        #    - Y el formulario tenía SRV-CORR-ALIN en segundo plano mientras el chat extrajo SRV-PREV-50K
        #    => Evaluar Persistencia DEBE descartar el VIN inventado, descartar el slot no elegido,
        #       priorizar SRV-PREV-50K (preventive) y poner should_persist=false.
        adapt = json.loads((ROOT / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json").read_text(encoding="utf-8"))
        nodes = {n["name"]: n["parameters"]["jsCode"] for n in adapt["nodes"] if "jsCode" in n.get("parameters", {})}
        driver = """
const normCode = %s;
const evalCode = %s;
const fmtCode = %s;

function runNode(code, inputJson, staticStore = {}, refs = {}) {
  const $input = { first: () => ({ json: inputJson }) };
  const $env = {};
  const $getWorkflowStaticData = () => staticStore;
  const $ = (name) => ({ first: () => ({ json: refs[name] }), all: () => (refs[name] ? [{ json: refs[name] }] : []) });
  const fn = new Function('$input', '$env', '$getWorkflowStaticData', '$', code);
  return fn($input, $env, $getWorkflowStaticData, $)[0].json;
}

const store = {};
// Turno previo dejó cliente real en sesión y formulario tenía SRV-CORR-ALIN en segundo plano
const normOut = runNode(normCode, {
  body: {
    session_id: 'web_repro_e595',
    message_id: 'm_3',
    message_text: 'mazda 3 2021, con 49999km, ACEPTO',
    dealer_code: 'SYN-019',
    service_code: 'SRV-CORR-ALIN',
    customer: { first_name: 'Ana', last_name: 'Prueba', phone: '+525500000964', email: 'ana.prueba@example.invalid', privacy_notice_accepted: false },
  }
}, store);

const fakeOrch = {
  outcome: 'ok',
  intent: 'preventive_maintenance',
  source: 'ia_agent_tools',
  safety_alert: false,
  message_es: '¡Listo! Tu cita quedó apartada por 1 hora y te hemos enviado un correo.',
  data: {
    extracted: {
      dealer_code: 'SYN-019',
      service_code: 'SRV-PREV-50K',
      slot_id: '9d9eec75-f19e-44e9-a347-f35287c73975',
      slot_label: '2026-11-30 19:00–20:00',
      customer: { first_name: 'Ana', last_name: 'Prueba', phone: '5500000964', email: 'ana.prueba@example.invalid', privacy_notice_accepted: true },
      vehicle: { model: 'Mazda 3', model_year: 2021, odometer_km: 49999, vin_demo: '1YVHP83A3M5123456' }
    }
  }
};

const evalOut = runNode(evalCode, fakeOrch, store, { 'Normalizar Contrato Multicanal': normOut });
if (evalOut.should_persist !== false) throw new Error('NO debe persistir cuando el VIN y el horario fueron inventados por el LLM');
if (evalOut.extracted_context.vehicle && evalOut.extracted_context.vehicle.vin_demo) throw new Error('Debió limpiar el VIN inventado');
if (evalOut.effective_slot_id !== null) throw new Error('Debió limpiar el slot_id no elegido por el cliente');
if (evalOut.effective_service_code !== 'SRV-PREV-50K' || evalOut.is_preventive_flow !== true) {
  throw new Error('Debió priorizar SRV-PREV-50K preventivo sobre SRV-CORR-ALIN residual del formulario');
}

const fmtOut = runNode(fmtCode, {}, store, { 'Normalizar Contrato Multicanal': normOut, 'Evaluar Persistencia': evalOut });
if (/quedó apartad|hemos enviado un correo/i.test(fmtOut.body.message_es)) {
  throw new Error('Formatear Respuesta Canal debió bloquear la falsa confirmación del LLM: ' + fmtOut.body.message_es);
}
if (!/VIN real de 17 caracteres/i.test(fmtOut.body.message_es) || !/fecha y hora exacta/i.test(fmtOut.body.message_es)) {
  throw new Error('Debió solicitar explícitamente el VIN real y elegir fecha/hora: ' + fmtOut.body.message_es);
}

// Ahora el cliente cuestiona el VIN inventado ("de donde salio este Vin? 1YVHP83A3M5123456"): tampoco debe aceptarse como su VIN
const normQuestion = runNode(normCode, {
  body: {
    session_id: 'web_repro_e595',
    message_id: 'm_4',
    message_text: 'de donde salio este Vin? 1YVHP83A3M5123456',
    dealer_code: 'SYN-019',
  }
}, store);
const evalQuestion = runNode(evalCode, fakeOrch, store, { 'Normalizar Contrato Multicanal': normQuestion });
if (evalQuestion.extracted_context.vehicle && evalQuestion.extracted_context.vehicle.vin_demo) {
  throw new Error('No debe tomar un VIN citado en una queja como VIN del cliente');
}

// Cuando el cliente SÍ proporciona su VIN real y elige hora ("Mi VIN es 3MZBPCCL7MM212726 y quiero a las 13:00"), SÍ persiste como preventivo 60 min
const normReal = runNode(normCode, {
  body: {
    session_id: 'web_repro_e595',
    message_id: 'm_5',
    message_text: 'Mi VIN es 3MZBPCCL7MM212726 y quiero el lunes a las 13:00',
    dealer_code: 'SYN-019',
  }
}, store);
const realOrch = {
  ...fakeOrch,
  data: {
    extracted: {
      ...fakeOrch.data.extracted,
      slot_id: '9d9eec75-f19e-44e9-a347-f35287c73975',
      // «el lunes»: el próximo lunes en America/Mexico_City (el Adapter valida el día pedido desde 2026-12-03).
      slot_label: (() => { const n = new Date(new Date().toLocaleString('en-US', { timeZone: 'America/Mexico_City' })); const k = (1 - n.getDay() + 7) %% 7 || 7; const x = new Date(n.getFullYear(), n.getMonth(), n.getDate() + k); return x.getFullYear() + '-' + String(x.getMonth() + 1).padStart(2, '0') + '-' + String(x.getDate()).padStart(2, '0'); })() + ' 13:00–14:00',
      vehicle: { model: 'Mazda 3', model_year: 2021, odometer_km: 49999, vin_demo: '3MZBPCCL7MM212726' }
    }
  }
};
const evalReal = runNode(evalCode, realOrch, store, { 'Normalizar Contrato Multicanal': normReal });
if (evalReal.should_persist !== true || evalReal.effective_ttl_minutes !== 60 || evalReal.is_preventive_flow !== true) {
  throw new Error('Debió permitir persistencia preventiva (60 min) cuando el cliente sí dio VIN real y eligió horario');
}

// El apellido es obligatorio en ambos canales y no puede rellenarse por el LLM.
for (const channel of ['web', 'telegram']) {
  const withoutSurname = JSON.parse(JSON.stringify(normReal));
  withoutSurname.normalized.channel = channel;
  withoutSurname.can_persist = true;
  delete withoutSurname.customer_obj.last_name;
  const optionalSurnameOrch = JSON.parse(JSON.stringify(realOrch));
  optionalSurnameOrch.data.extracted.customer.last_name = 'ApellidoInventado';
  const evaluated = runNode(evalCode, optionalSurnameOrch, {}, { 'Normalizar Contrato Multicanal': withoutSurname });
  if (evaluated.should_persist || !evaluated.missing_fields_es.includes('tu apellido')) {
    throw new Error('El apellido ausente debe bloquear la reserva en ' + channel);
  }
  if (evaluated.draft_payload !== null || evaluated.extracted_context.customer.last_name) {
    throw new Error('El apellido ausente no se debe rellenar con el propuesto por el LLM');
  }
  withoutSurname.customer_obj.last_name = 'Prueba';
  const complete = runNode(evalCode, optionalSurnameOrch, {}, { 'Normalizar Contrato Multicanal': withoutSurname });
  if (!complete.should_persist || complete.draft_payload.customer.last_name !== 'Prueba') {
    throw new Error('El apellido proporcionado debe permitir continuar en ' + channel);
  }
  withoutSurname.customer_obj.privacy_notice_accepted = false;
  const withoutConsent = runNode(evalCode, optionalSurnameOrch, {}, { 'Normalizar Contrato Multicanal': withoutSurname });
  if (withoutConsent.should_persist) throw new Error('El consentimiento debe seguir siendo obligatorio');
}
console.log('ANTI_HALLUCINATION_AND_PREVENTIVE_PRIORITY_OK');
""" % (
            json.dumps(nodes["Normalizar Contrato Multicanal"]),
            json.dumps(nodes["Evaluar Persistencia"]),
            json.dumps(nodes["Formatear Respuesta Canal"]),
        )
        proc = subprocess.run(["node", "-e", driver], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, msg=f"stderr={proc.stderr}\nstdout={proc.stdout}")
        self.assertIn("ANTI_HALLUCINATION_AND_PREVENTIVE_PRIORITY_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
