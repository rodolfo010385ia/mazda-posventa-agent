"""Colector n8n de la Consola de auditoría (migración 028) con ejecuciones sintéticas."""

import json
import os
import unittest
from unittest.mock import patch

import httpx

from api.n8n_collector import collect_once, node_path, parse_execution

SECRET = "SECRETO-TELEGRAM-SINTETICO-123456"
MS = 1796108244366


def run(start, ms, data=None, input_override=None, error=None, source=None):
    r = {"startTime": start, "executionTime": ms, "executionStatus": "error" if error else "success", "data": data or {}}
    if input_override is not None:
        r["inputOverride"] = input_override
    if error:
        r["error"] = {"message": error}
    if source is not None:
        r["source"] = source
    return r


def main(json_obj):
    return {"main": [[{"json": json_obj}]]}


def adapter_execution(exec_id=501):
    body = {"update_id": 1, "message": {"message_id": 7, "from": {"id": 111, "first_name": "Cliente"}, "text": "Quiero cita mañana"}}
    return {
        "id": str(exec_id), "status": "success", "mode": "webhook",
        "startedAt": "2026-12-01T06:57:24.300Z", "stoppedAt": "2026-12-01T06:57:29.800Z",
        "workflowData": {"name": "Mazda Posventa - Multichannel Adapter DEV", "nodes": [
            {"name": "Webhook Telegram Adapter DEV", "type": "n8n-nodes-base.webhook"},
            {"name": "Normalizar Contrato Multicanal", "type": "n8n-nodes-base.code"},
            {"name": "Llamar FastAPI Draft V2.7", "type": "n8n-nodes-base.httpRequest"},
            {"name": "Formatear Respuesta Canal", "type": "n8n-nodes-base.code"},
            {"name": "Enviar Respuesta Telegram", "type": "n8n-nodes-base.telegram"},
        ]},
        "data": {"resultData": {"runData": {
            "Webhook Telegram Adapter DEV": [run(MS, 1, main({"headers": {"x-telegram-bot-api-secret-token": SECRET}, "body": body}), source=[])],
            "Normalizar Contrato Multicanal": [run(MS, 20, main({"normalized": {
                "channel": "telegram", "session_id": "tg_111", "message_id": "7", "message_text": "Quiero cita mañana",
                "received_at": "2026-12-01T06:57:24.000Z", "correlation_id": "corr_tg_111_7"}}))],
            "Llamar FastAPI Draft V2.7": [run(MS + 100, 120, main({"request_number": "REQ-DRF-ABCDEF12"}))],
            "Formatear Respuesta Canal": [run(MS + 300, 15, main({"telemetry_flags": {"false_confirmation_rewritten": False}, "http_status": 200,
                "body": {"ok": True, "message_es": "Listo, tu folio es REQ-DRF-ABCDEF12", "request_number": "REQ-DRF-ABCDEF12", "hold_token": "HT-SECRETO"}}))],
            "Enviar Respuesta Telegram": [run(MS + 400, 600, main({"ok": True}))],
        }}},
    }


def orchestrator_execution(exec_id=500, fail_tool=False):
    llm_in = {"ai_languageModel": [[{"json": {"messages": ["System: Eres el asistente…", "Human: Quiero cita mañana"]}}]]}
    llm_out = {"ai_languageModel": [[{"json": {"response": {"generations": [[{"text": "¿En qué agencia?", "generationInfo": {"finishReason": "STOP"}}]]},
                                              "tokenUsage": {"promptTokens": 4311, "completionTokens": 29, "totalTokens": 4340}}}]]}
    return {
        "id": str(exec_id), "status": "error" if fail_tool else "success", "mode": "webhook",
        "startedAt": "2026-12-01T06:57:24.400Z", "stoppedAt": "2026-12-01T06:57:28.600Z",
        "workflowData": {"name": "Mazda Posventa - IA_agentTools Orchestrator DEV", "nodes": [
            {"name": "Webhook Entrada", "type": "n8n-nodes-base.webhook"},
            {"name": "Validar Contrato y Guardia Previa", "type": "n8n-nodes-base.code"},
            {"name": "Mazda Posventa AI Agent", "type": "@n8n/n8n-nodes-langchain.agent"},
            {"name": "Google Gemini Chat Model", "type": "@n8n/n8n-nodes-langchain.lmChatGoogleGemini", "parameters": {"modelName": "models/gemini-flash-lite-latest"}},
            {"name": "Consultar Horarios Disponibles", "type": "@n8n/n8n-nodes-langchain.httpRequestTool"},
        ]},
        "data": {"resultData": {"runData": {
            "Validar Contrato y Guardia Previa": [run(MS, 14, main({"ok": True}))],
            "Webhook Entrada": [run(MS, 0, main({"body": {"correlation_id": "corr_tg_111_7", "message": "Quiero cita mañana"}, "headers": {"x-api-key": "LLAVE-INTERNA"}}), source=[])],
            "Google Gemini Chat Model": [run(MS + 200, 693, llm_out, llm_in)],
            "Consultar Horarios Disponibles": [run(MS + 900, 98, {"ai_tool": [[{"json": {"total_slots": 7}}]]},
                                                  {"ai_tool": [[{"json": {"date": "2026-12-02", "branch_code": "SYN-065"}}]]},
                                                  error="API no disponible" if fail_tool else None)],
            "Mazda Posventa AI Agent": [run(MS + 150, 1361, main({"output": {"intent": "appointment_availability"}}))],
        }}},
    }


class ParseTests(unittest.TestCase):
    def test_adapter_registra_flujo_mensaje_y_respuesta(self):
        evs = parse_execution(adapter_execution())
        ops = [(e["component"], e["direction"], e["operation"]) for e in evs]
        self.assertEqual(ops[0], ("n8n", "inbound", "flujo: Mazda Posventa - Multichannel Adapter DEV"))
        self.assertIn(("telegram", "inbound", "mensaje recibido"), ops)
        self.assertIn(("telegram", "outbound", "respuesta enviada"), ops)
        self.assertTrue(all(e["correlation_id"] == "corr_tg_111_7" for e in evs))
        self.assertTrue(all(e["request_number"] == "REQ-DRF-ABCDEF12" for e in evs))
        self.assertEqual(evs[0]["duration_ms"], 5500)
        inbound = next(e for e in evs if e["operation"] == "mensaje recibido")
        self.assertEqual(inbound["payload_in"]["text"], "Quiero cita mañana")
        self.assertEqual(len({e["event_key"] for e in evs}), len(evs), "cada evento tiene llave única")

    def test_orquestador_registra_gemini_tokens_herramientas_y_agente(self):
        evs = parse_execution(orchestrator_execution())
        gem = next(e for e in evs if e["operation"].startswith("gemini.generate"))
        self.assertEqual(gem["metadata"]["total_tokens"], 4340)
        self.assertEqual(gem["metadata"]["modelo"], "models/gemini-flash-lite-latest")
        self.assertEqual(gem["payload_out"]["text"], "¿En qué agencia?")
        self.assertEqual(gem["payload_in"]["messages"][1], "Human: Quiero cita mañana")
        self.assertEqual(gem["duration_ms"], 693)
        tool = next(e for e in evs if e["operation"].startswith("herramienta:"))
        self.assertEqual(tool["payload_in"]["branch_code"], "SYN-065")
        self.assertTrue(any(e["operation"].startswith("agente:") for e in evs))
        self.assertEqual(evs[0]["correlation_id"], "corr_tg_111_7")

    def test_recorrido_pone_el_disparador_primero_y_marca_errores(self):
        path = node_path(orchestrator_execution(fail_tool=True))
        self.assertEqual(path[0]["nodo"], "Webhook Entrada")
        failed = [s for s in path if s["estado"] == "error"]
        self.assertEqual(failed[0]["nodo"], "Consultar Horarios Disponibles")
        evs = parse_execution(orchestrator_execution(fail_tool=True))
        self.assertEqual(evs[0]["level"], "error")
        self.assertEqual(next(e for e in evs if e["operation"].startswith("herramienta:"))["level"], "error")


class FakeGateway:
    def __init__(self, last=0):
        self.last = last
        self.inserts = []
        self.keys = set()
        self.checkpoints = []

    async def rest_get(self, resource, params=None):
        return [{"last_execution_id": self.last}]

    async def rest_insert(self, table, payload):
        key = payload.get("event_key")
        if key and key in self.keys:
            raise RuntimeError("23505")
        self.keys.add(key)
        self.inserts.append((table, payload))
        return [payload]

    async def rpc(self, name, payload):
        self.checkpoints.append(payload)
        if payload.get("p_last_execution_id"):
            self.last = max(self.last, payload["p_last_execution_id"])
        return None


def n8n_transport():
    executions = {500: orchestrator_execution(500), 501: adapter_execution(501)}

    def handler(request):
        if request.headers.get("X-N8N-API-KEY") != "llave-lectura":
            return httpx.Response(401, json={"message": "unauthorized"})
        path = request.url.path
        if path.endswith("/executions"):
            return httpx.Response(200, json={"data": [{"id": "502", "status": "running"}, {"id": "501", "status": "success"}, {"id": "500", "status": "success"}], "nextCursor": None})
        exec_id = int(path.rsplit("/", 1)[-1])
        return httpx.Response(200, json=executions[exec_id])
    return httpx.MockTransport(handler)


class CollectTests(unittest.IsolatedAsyncioTestCase):
    async def test_recolecta_oculta_secretos_y_es_idempotente(self):
        gw = FakeGateway()
        with patch.dict(os.environ, {"N8N_API_KEY": "llave-lectura", "N8N_API_BASE": "http://n8n.test", "AUDIT_PAYLOAD_MODE": "full"}):
            async with httpx.AsyncClient(transport=n8n_transport()) as client:
                first = await collect_once(gw, client=client)
                second = await collect_once(gw, client=client)
        self.assertEqual(first["leidas"], 2, "omite la ejecución en curso (502)")
        self.assertGreater(first["eventos"], 5)
        self.assertEqual(second["leidas"], 0, "el punto de control evita releer")
        self.assertEqual(gw.last, 501)
        dumped = json.dumps([p for _, p in gw.inserts], ensure_ascii=False)
        for leaked in [SECRET, "HT-SECRETO", "LLAVE-INTERNA"]:
            self.assertNotIn(leaked, dumped)
        self.assertIn("Quiero cita mañana", dumped, "el contenido del cliente se conserva")
        gem = next(p for _, p in gw.inserts if p["operation"].startswith("gemini.generate"))
        self.assertEqual(gem["metadata"]["total_tokens"], 4340, "los contadores de tokens no se ocultan")

    async def test_sin_llave_no_hace_nada(self):
        gw = FakeGateway()
        with patch.dict(os.environ, {"N8N_API_KEY": ""}):
            counts = await collect_once(gw)
        self.assertEqual(counts.get("sin_llave"), 1)
        self.assertEqual(gw.inserts, [])

    async def test_falla_de_n8n_no_rompe_y_deja_error(self):
        gw = FakeGateway()
        with patch.dict(os.environ, {"N8N_API_KEY": "otra-llave", "N8N_API_BASE": "http://n8n.test"}):
            async with httpx.AsyncClient(transport=n8n_transport()) as client:
                counts = await collect_once(gw, client=client)
        self.assertEqual(counts.get("error"), 1)
        self.assertEqual(gw.checkpoints[-1]["p_error"], "HTTPStatusError")


if __name__ == "__main__":
    unittest.main()
