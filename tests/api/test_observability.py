"""Bitácora persistente (migración 026): sanitización, tolerancia a fallos y endpoint de telemetría."""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from api.auth import get_gateway
from api.config import Settings, get_settings
from api.main import create_app
from api.observability import (
    CORRELATION_HEADER,
    log_delivery,
    log_error_event,
    mask_phone,
    mask_vin,
    run_burned_detection,
    sanitize_metadata,
    sanitize_text,
)

INTERNAL = "internal-synthetic-token"
SESSION_HASH = "a" * 64


class RecordingGateway:
    def __init__(self, fail=False):
        self.inserts = []
        self.fail = fail

    async def rest_insert(self, table, payload):
        if self.fail:
            raise RuntimeError("bd caída")
        self.inserts.append((table, payload))
        return [payload]


def _settings():
    return Settings(
        supabase_url="http://supabase.test", supabase_anon_key="anon", supabase_service_role_key="service",
        api_internal_token=INTERNAL, rate_limit_per_minute=0, supabase_timeout_seconds=1.0, log_level="ERROR",
    )


class SanitizationTests(unittest.TestCase):
    def test_sanitize_quita_correo_telefono_vin_y_tokens(self):
        raw = ("Fallo con cliente.real@yahoo.com.mx tel +52 55 1234 5678 VIN JM1BPACL3M1234567 "
               "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkw.abcdefghijk api_key=sk-abcdefghijklmnop")
        clean = sanitize_text(raw)
        for leaked in ["cliente.real@", "1234 5678", "JM1BPACL3M1234567", "eyJhbGci", "sk-abcdefghijklmnop"]:
            self.assertNotIn(leaked, clean)
        self.assertIn("cl***@yahoo.com.mx", clean)

    def test_mascaras(self):
        self.assertEqual(mask_phone("+52 55 1234 5678"), "********5678")
        self.assertEqual(mask_vin("JM1BPACL3M1234567"), "JM1***4567")
        self.assertIsNone(mask_phone(""))

    def test_metadata_limita_tipos_y_sanitiza(self):
        meta = sanitize_metadata({"correo": "x.y@z.com", "n": 3, "ok": True, "obj": {"a": 1}})
        self.assertEqual(meta["n"], 3)
        self.assertTrue(meta["ok"])
        self.assertNotIn("x.y@z.com", meta["correo"])
        self.assertIsInstance(meta["obj"], str)

    def test_textos_largos_se_recortan(self):
        self.assertLessEqual(len(sanitize_text("x" * 5000, 300)), 300)


class BestEffortTests(unittest.IsolatedAsyncioTestCase):
    async def test_error_log_no_lanza_si_bd_falla_o_no_hay_gateway(self):
        self.assertFalse(await log_error_event(RecordingGateway(fail=True), component="api", error_code="X", message="m"))
        self.assertFalse(await log_error_event(None, component="api", error_code="X", message="m"))
        self.assertFalse(await log_error_event(SimpleNamespace(), component="api", error_code="X", message="m"))

    async def test_error_log_timeout_no_bloquea(self):
        async def slow(_table, _payload):
            await asyncio.sleep(10)
        gateway = SimpleNamespace(rest_insert=slow)
        import api.observability as obs
        original = obs.LOG_TIMEOUT_SECONDS
        obs.LOG_TIMEOUT_SECONDS = 0.05
        try:
            self.assertFalse(await log_error_event(gateway, component="api", error_code="X", message="m"))
        finally:
            obs.LOG_TIMEOUT_SECONDS = original

    async def test_error_log_normaliza_campos(self):
        gw = RecordingGateway()
        self.assertTrue(await log_error_event(
            gw, component="api", error_code="E1", message="Correo a a.b@c.com", severity="desconocida",
            http_status=999, request_id="no-uuid", metadata={"email": "a.b@c.com"},
        ))
        table, payload = gw.inserts[0]
        self.assertEqual(table, "error_logs")
        self.assertEqual(payload["severity"], "error")
        self.assertIsNone(payload["http_status"])
        self.assertIsNone(payload["request_id"])
        self.assertNotIn("a.b@c.com", json.dumps(payload))

    async def test_delivery_enmascara_destinatario_y_valida_tipo(self):
        gw = RecordingGateway()
        self.assertTrue(await log_delivery(gw, channel="email", kind="reschedule", status="failed",
                                           recipient="cliente@example.invalid", error_message="SMTP rechazó cliente@example.invalid"))
        payload = gw.inserts[0][1]
        self.assertEqual(payload["recipient_masked"], "cl***@example.invalid")
        self.assertNotIn("cliente@example.invalid", json.dumps(payload))
        self.assertFalse(await log_delivery(gw, channel="fax", kind="reschedule", status="sent"))
        self.assertFalse(await log_delivery(gw, channel="email", kind="otro", status="sent"))

    async def test_deteccion_de_quemadas_tolerante(self):
        self.assertEqual(await run_burned_detection(SimpleNamespace(rpc=AsyncMock(return_value=3))), 3)
        self.assertIsNone(await run_burned_detection(SimpleNamespace(rpc=AsyncMock(side_effect=RuntimeError()))))
        self.assertIsNone(await run_burned_detection(None))


class ApiIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.gateway = RecordingGateway()
        app = create_app()
        app.dependency_overrides[get_gateway] = lambda: self.gateway
        app.dependency_overrides[get_settings] = _settings
        self.client = TestClient(app)

    def _turn(self, **overrides):
        body = {"channel": "telegram", "session_hash": SESSION_HASH, "intent": "appointment_booking",
                "outcome": "ok", "source": "ia_agent_tools", "llm_latency_ms": 1200,
                "guard_fields_discarded": 1, "should_persist": True}
        body.update(overrides)
        return body

    def test_correlation_id_se_genera_o_se_respeta(self):
        generated = self.client.get("/health")
        self.assertRegex(generated.headers[CORRELATION_HEADER], r"^corr_\d+_[0-9a-f]{8}$")
        kept = self.client.get("/health", headers={CORRELATION_HEADER: "corr_prueba_12345"})
        self.assertEqual(kept.headers[CORRELATION_HEADER], "corr_prueba_12345")
        replaced = self.client.get("/health", headers={CORRELATION_HEADER: "<script>"})
        self.assertNotEqual(replaced.headers[CORRELATION_HEADER], "<script>")

    def test_telemetria_acepta_servicio_interno(self):
        resp = self.client.post("/api/v1/telemetry/conversation-turns", json=self._turn(), headers={"X-API-Key": INTERNAL})
        self.assertEqual(resp.status_code, 202, resp.text)
        self.assertTrue(resp.json()["logged"])
        table, payload = [i for i in self.gateway.inserts if i[0] == "conversation_turn_logs"][-1]
        self.assertEqual(table, "conversation_turn_logs")
        self.assertEqual(payload["guard_fields_discarded"], 1)
        self.assertTrue(payload["correlation_id"].startswith("corr_"))

    def test_session_ref_se_guarda_solo_como_hmac(self):
        resp = self.client.post("/api/v1/telemetry/conversation-turns",
                                json=self._turn(session_hash=None, session_ref="tg:5512345678"),
                                headers={"X-API-Key": INTERNAL})
        self.assertEqual(resp.status_code, 202, resp.text)
        payload = [p for t, p in self.gateway.inserts if t == "conversation_turn_logs"][-1]
        self.assertNotIn("session_ref", payload)
        self.assertRegex(payload["session_hash"], r"^[0-9a-f]{64}$")
        self.assertNotIn("5512345678", json.dumps(payload))

    def test_telemetria_rechaza_sin_token_y_texto_libre(self):
        self.assertEqual(self.client.post("/api/v1/telemetry/conversation-turns", json=self._turn()).status_code, 401)
        for bad in [{"intent": "quiero cita mañana con juan@correo.com"}, {"mensaje": "hola"},
                    {"session_hash": "5512345678"}, {"channel": "whatsapp"}]:
            resp = self.client.post("/api/v1/telemetry/conversation-turns", json=self._turn(**bad), headers={"X-API-Key": INTERNAL})
            self.assertEqual(resp.status_code, 422, bad)

    def test_validacion_422_registra_campo_sin_valor(self):
        resp = self.client.post("/api/v1/telemetry/conversation-turns",
                                json=self._turn(intent="correo juan@correo.com"), headers={"X-API-Key": INTERNAL})
        self.assertEqual(resp.status_code, 422)
        logged = [p for t, p in self.gateway.inserts if t == "error_logs"]
        self.assertTrue(logged)
        self.assertEqual(logged[-1]["http_status"], 422)
        self.assertIn("intent", logged[-1]["message_sanitized"])
        self.assertNotIn("juan@correo.com", json.dumps(logged[-1]))
        self.assertEqual(logged[-1]["correlation_id"], resp.headers[CORRELATION_HEADER])


if __name__ == "__main__":
    unittest.main()
