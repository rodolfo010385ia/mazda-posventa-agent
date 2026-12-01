"""Consola de auditoría (migración 027): contenido completo, credenciales ocultas y registro de entradas/salidas."""

import json
import os
import unittest
from email.message import EmailMessage
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.auth import get_gateway
from api.config import Settings, get_settings
from api.main import create_app
from api.observability import (
    CORRELATION_HEADER,
    email_audit_payload,
    log_delivery,
    parse_body,
    prepare_audit_payload,
    redact_credentials,
)

INTERNAL = "internal-synthetic-token"
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkw.abcdefghijk"


class RecordingGateway:
    def __init__(self):
        self.inserts = []

    async def rest_insert(self, table, payload):
        self.inserts.append((table, payload))
        return [payload]

    def audit(self):
        return [p for t, p in self.inserts if t == "audit_events"]


def _settings():
    return Settings(
        supabase_url="http://supabase.test", supabase_anon_key="anon", supabase_service_role_key="service",
        api_internal_token=INTERNAL, rate_limit_per_minute=0, supabase_timeout_seconds=1.0, log_level="ERROR",
    )


class RedactionTests(unittest.TestCase):
    def test_oculta_credenciales_en_cualquier_nivel_y_conserva_contenido(self):
        clean = redact_credentials({
            "Authorization": f"Bearer {JWT}", "X-API-Key": INTERNAL, "idempotency_key": "idem-1",
            "hold_token": "HT-1", "nested": {"confirm_url": "https://api/c?token=abc123&x=1", "secret_token": "s"},
            "message": "Hola, soy Cliente Prueba065, tel +52 55 0000 0065, VIN SYNDEV20261130010",
            "list": [{"password": "p"}, f"llave {JWT}"],
        })
        dumped = json.dumps(clean, ensure_ascii=False)
        for leaked in [JWT, INTERNAL, "HT-1", "abc123", '"p"']:
            self.assertNotIn(leaked, dumped)
        self.assertEqual(clean["idempotency_key"], "idem-1")
        self.assertIn("SYNDEV20261130010", clean["message"], "modo full conserva el contenido del cliente")
        self.assertIn("+52 55 0000 0065", clean["message"])

    def test_numeros_con_nombre_token_no_se_ocultan(self):
        clean = redact_credentials({"total_tokens": 4340, "tokenUsage": {"promptTokens": 4311}, "token": {"value": "abc"}, "max_tokens": None})
        self.assertEqual(clean["total_tokens"], 4340)
        self.assertEqual(clean["tokenUsage"]["promptTokens"], 4311)
        self.assertEqual(clean["token"], "[oculto]", "un objeto bajo una llave secreta exacta se oculta completo")

    def test_modo_masked_enmascara_datos_personales(self):
        clean = redact_credentials({"m": "correo cliente.prueba@yahoo.com.mx tel 5500000065 VIN SYNDEV20261130010"}, "masked")
        for leaked in ["cliente.prueba@", "5500000065", "SYNDEV20261130010"]:
            self.assertNotIn(leaked, clean["m"])

    def test_recorta_contenido_grande(self):
        payload, cut = prepare_audit_payload({"x": "a" * 80_000})
        self.assertTrue(cut)
        self.assertTrue(payload["_recortado"])
        self.assertLessEqual(len(payload["vista_previa"]), 64_000)

    def test_interpreta_formulario_de_slack(self):
        body = parse_body(b"payload=%7B%22type%22%3A%22block_actions%22%7D", "application/x-www-form-urlencoded")
        self.assertEqual(body["payload"]["type"], "block_actions")

    def test_resumen_de_correo(self):
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = "Mazda <no-reply@x.test>", "cliente@x.test", "Tu cita"
        msg.set_content("Tu cita quedó confirmada. Enlace: https://api/c?token=abc123")
        audit = email_audit_payload(msg)
        self.assertEqual(audit["subject"], "Tu cita")
        self.assertIn("confirmada", audit["text"])
        self.assertNotIn("abc123", json.dumps(redact_credentials(audit)))


class DeliveryAuditTests(unittest.IsolatedAsyncioTestCase):
    async def test_entrega_registra_salida_completa(self):
        gw = RecordingGateway()
        await log_delivery(gw, channel="email", kind="decision_notice", status="failed", recipient="c@x.test",
                           error_code="SMTP_FAILED", error_message="timeout",
                           audit_in={"subject": "Actualización", "text": "Tu solicitud fue rechazada"},
                           audit_out={"status": "failed", "error": "timeout"})
        audit = gw.audit()
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit[0]["component"], "email")
        self.assertEqual(audit[0]["direction"], "outbound")
        self.assertEqual(audit[0]["level"], "error")
        self.assertEqual(audit[0]["payload_in"]["text"], "Tu solicitud fue rechazada")
        self.assertEqual([t for t, _ in gw.inserts], ["audit_events", "delivery_logs"])

    async def test_sin_payload_no_duplica_en_auditoria(self):
        gw = RecordingGateway()
        await log_delivery(gw, channel="slack", kind="slack_update", status="sent")
        self.assertEqual(gw.audit(), [])


class MiddlewareTests(unittest.TestCase):
    def setUp(self):
        self.gateway = RecordingGateway()
        app = create_app()
        app.state.audit_inline = True
        app.dependency_overrides[get_gateway] = lambda: self.gateway
        app.dependency_overrides[get_settings] = _settings
        self.client = TestClient(app)

    def _turn(self):
        return {"channel": "telegram", "intent": "corrective_triage", "outcome": "ok", "source": "ia_agent_tools",
                "session_ref": "tg:5500000065", "llm_latency_ms": 4012}

    def test_registra_entrada_y_salida_con_credenciales_ocultas(self):
        resp = self.client.post("/api/v1/telemetry/conversation-turns", json=self._turn(),
                                headers={"X-API-Key": INTERNAL, CORRELATION_HEADER: "corr_audit_test_01", "X-N8N-Execution-Id": "346"})
        self.assertEqual(resp.status_code, 202, resp.text)
        row = self.gateway.audit()[-1]
        self.assertEqual(row["operation"], "POST /api/v1/telemetry/conversation-turns")
        self.assertEqual(row["component"], "n8n")
        self.assertEqual(row["direction"], "inbound")
        self.assertEqual(row["http_status"], 202)
        self.assertEqual(row["actor"], "servicio (X-API-Key)")
        self.assertEqual(row["correlation_id"], "corr_audit_test_01")
        self.assertEqual(row["n8n_execution_id"], "346")
        self.assertEqual(row["payload_in"]["intent"], "corrective_triage")
        self.assertTrue(row["payload_out"]["ok"])
        self.assertIsInstance(row["duration_ms"], int)
        self.assertNotIn(INTERNAL, json.dumps(row, ensure_ascii=False))

    def test_errores_quedan_como_advertencia_con_su_respuesta(self):
        resp = self.client.post("/api/v1/telemetry/conversation-turns", json={"channel": "fax"}, headers={"X-API-Key": INTERNAL})
        self.assertEqual(resp.status_code, 422)
        row = self.gateway.audit()[-1]
        self.assertEqual(row["level"], "warning")
        self.assertEqual(row["payload_out"]["error_code"], "VALIDATION_ERROR")
        self.assertEqual(row["payload_in"]["channel"], "fax")

    def test_no_audita_salud_ni_documentacion(self):
        self.client.get("/health")
        self.client.get("/api/v1/openapi.json")
        self.assertEqual(self.gateway.audit(), [])

    def test_modo_off_desactiva_la_auditoria(self):
        with patch.dict(os.environ, {"AUDIT_PAYLOAD_MODE": "off"}):
            self.client.post("/api/v1/telemetry/conversation-turns", json=self._turn(), headers={"X-API-Key": INTERNAL})
        self.assertEqual(self.gateway.audit(), [])

    def test_la_respuesta_al_cliente_no_cambia(self):
        resp = self.client.post("/api/v1/telemetry/conversation-turns", json=self._turn(), headers={"X-API-Key": INTERNAL})
        self.assertEqual(resp.json(), {"ok": True, "logged": True})
        self.assertIn(CORRELATION_HEADER, resp.headers)


if __name__ == "__main__":
    unittest.main()


class ForeignKeyFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_referencia_inexistente_no_pierde_el_evento(self):
        from api.observability import log_audit_event

        class FkGateway(RecordingGateway):
            async def rest_insert(self, table, payload):
                if payload.get("request_id"):
                    raise RuntimeError("23503 foreign key")
                return await super().rest_insert(table, payload)

        gw = FkGateway()
        ok = await log_audit_event(gw, component="api", direction="inbound", operation="POST /x",
                                   request_id="00000000-0000-4000-8000-000000000000")
        self.assertTrue(ok)
        row = gw.audit()[-1]
        self.assertIsNone(row["request_id"])
        self.assertEqual(row["metadata"]["referencia_no_resuelta"]["request_id"], "00000000-0000-4000-8000-000000000000")


class ClientErrorTests(unittest.TestCase):
    def setUp(self):
        self.gateway = RecordingGateway()
        app = create_app()
        app.state.audit_inline = True
        app.dependency_overrides[get_gateway] = lambda: self.gateway
        app.dependency_overrides[get_settings] = _settings
        self.client = TestClient(app)

    def test_registra_error_del_navegador_sin_consulta_en_urls(self):
        resp = self.client.post("/api/v1/client-errors", json={
            "page": "chat.html", "kind": "error", "message": "TypeError: Cannot read properties of undefined (reading 'message_es')",
            "source": "http://localhost:4173/js/chat.js?v=1&token=abc", "line": 1412, "column": 9,
            "stack": "at render (http://localhost:4173/js/chat.js?token=abc:1412:9)", "url_path": "/chat.html?confirm=xyz",
            "reference": "corr_web_1796000000_abcd1234"})
        self.assertEqual(resp.status_code, 202, resp.text)
        self.assertEqual(resp.json()["reference"], "corr_web_1796000000_abcd1234")
        rows = self.gateway.audit()
        self.assertEqual(len(rows), 1, "no se duplica como entrada de API")
        row = rows[0]
        self.assertEqual((row["component"], row["direction"], row["level"]), ("web", "error", "error"))
        self.assertEqual(row["operation"], "error JS: chat.html")
        self.assertEqual(row["correlation_id"], "corr_web_1796000000_abcd1234")
        dumped = json.dumps(row)
        self.assertNotIn("abc", row["payload_in"]["source"])
        self.assertNotIn("xyz", dumped)
        self.assertNotIn("token=abc", dumped)

    def test_rechaza_campos_extra_y_mensajes_enormes(self):
        self.assertEqual(self.client.post("/api/v1/client-errors", json={"message": "x", "cookie": "s"}).status_code, 422)
        self.assertEqual(self.client.post("/api/v1/client-errors", json={"message": "x" * 600}).status_code, 422)
        self.assertEqual(self.client.post("/api/v1/client-errors", json={"message": "x", "page": "../../etc"}).status_code, 422)
