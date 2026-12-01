"""Telemetría de conversación del Multichannel Adapter (migración 026) ejecutando los nodos JS en Node.

Reproduce un turno donde la IA inventa VIN y horario y anuncia una falsa confirmación:
la telemetría debe contar los datos descartados, marcar la reescritura y no contener PII.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json"

DRIVER = r"""
const nodes = JSON.parse(process.argv[1]);
function runNode(code, inputJson, staticStore = {}, refs = {}) {
  const $input = { first: () => ({ json: inputJson }) };
  const $env = {};
  const $execution = { id: '4242' };
  const $getWorkflowStaticData = () => staticStore;
  const $ = (name) => {
    if (!(name in refs)) throw new Error('Nodo no ejecutado: ' + name);
    return { first: () => ({ json: refs[name] }), all: () => [{ json: refs[name] }] };
  };
  const fn = new Function('$input', '$env', '$execution', '$getWorkflowStaticData', '$', code);
  return fn($input, $env, $execution, $getWorkflowStaticData, $)[0].json;
}
const store = {};
const normOut = runNode(nodes.norm, {
  body: {
    session_id: 'web_telemetria_sintetica',
    message_id: 'm_1',
    message_text: 'mazda 3 2021, con 49999km, ACEPTO',
    dealer_code: 'SYN-064',
    customer: { first_name: 'Cliente', last_name: 'Sintetico', phone: '+525500000064', email: 'cliente.sintetico@yahoo.com.mx', privacy_notice_accepted: false },
  },
}, store);
const fakeOrch = {
  outcome: 'ok', intent: 'preventive_maintenance', source: 'ia_agent_tools', safety_alert: false,
  message_es: '¡Listo! Tu cita quedó apartada por 1 hora y te hemos enviado un correo.',
  data: { extracted: {
    dealer_code: 'SYN-064', service_code: 'SRV-PREV-50K',
    slot_id: '9d9eec75-f19e-44e9-a347-f35287c73975', slot_label: '2026-12-02 10:00–11:00',
    customer: { first_name: 'Cliente', last_name: 'Sintetico' },
    vehicle: { model: 'Mazda 3', model_year: 2021, odometer_km: 49999, vin_demo: '1YVHP83A3M5123456' },
  } },
};
const evalOut = runNode(nodes.eval, fakeOrch, store, { 'Normalizar Contrato Multicanal': normOut });
const fmtOut = runNode(nodes.fmt, {}, store, { 'Normalizar Contrato Multicanal': normOut, 'Evaluar Persistencia': evalOut });
const telemetry = runNode(nodes.prep, fmtOut, store, { 'Normalizar Contrato Multicanal': normOut, 'Evaluar Persistencia': evalOut });
const errOut = runNode(nodes.err, { error: { httpCode: 503 } }, store, { 'Normalizar Contrato Multicanal': normOut });
const errTelemetry = runNode(nodes.prep, errOut, store, { 'Normalizar Contrato Multicanal': normOut });
const telegramNorm = {normalized: {
  channel: 'telegram', session_id: 'tg_111000_222000', chat_id: '111000',
  correlation_id: 'corr_tg_111000_222000_333000', idempotency_key: 'telegram:tg_111000_222000:333000',
}};
const replayRefs = { 'Normalizar Contrato Multicanal': telegramNorm };
const saved = {
  request_id: 'aaaaaaaa-1111-4111-8111-111111111064', request_number: 'REQ-SYN',
  status: 'draft', appointment_confirmed: false,
};
const replayCritical = runNode(nodes.replay, { ...saved, safety_alert: true }, store, replayRefs);
const replayNormal = runNode(nodes.replay, { ...saved, safety_alert: false }, store, replayRefs);
const replayTelemetry = runNode(nodes.prep, replayCritical, store, replayRefs);
const replayCriticalClosed = Object.fromEntries(['confirmed', 'rejected', 'cancelled', 'expired', 'completed'].map((status) => [
  status,
  runNode(nodes.replay, { ...saved, status, safety_alert: true, appointment_confirmed: status === 'confirmed' }, store, replayRefs),
]));
process.stdout.write(JSON.stringify({ telemetry, errTelemetry, fmtBody: fmtOut.body, replayCritical, replayNormal, replayTelemetry, replayCriticalClosed }));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js no disponible")
class ConversationTelemetryN8nTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        workflow = json.loads(ADAPTER.read_text(encoding="utf-8"))
        code = {n["name"]: n["parameters"].get("jsCode") for n in workflow["nodes"]}
        cls.workflow = workflow
        nodes = {
            "norm": code["Normalizar Contrato Multicanal"],
            "eval": code["Evaluar Persistencia"],
            "fmt": code["Formatear Respuesta Canal"],
            "err": code["Formatear Error Orquestador"],
            "prep": code["Preparar Telemetria Turno"],
            "replay": code["Formatear Replay Persistido"],
        }
        out = subprocess.run(["node", "-e", DRIVER, json.dumps(nodes)], capture_output=True, text=True, timeout=30)
        if out.returncode != 0:
            raise AssertionError(out.stderr)
        cls.result = json.loads(out.stdout)

    def test_cuenta_descartes_y_reescritura(self) -> None:
        t = self.result["telemetry"]
        self.assertGreaterEqual(t["guard_fields_discarded"], 1, "el VIN inventado debió contarse como descartado")
        self.assertTrue(t["guard_false_confirmation_rewritten"])
        self.assertFalse(t["should_persist"])
        self.assertGreaterEqual(t["missing_fields_count"], 1)
        self.assertEqual(t["source"], "ia_agent_tools")
        self.assertEqual(t["n8n_execution_id"], "4242")
        self.assertEqual(t["channel"], "web")
        self.assertIsInstance(t["llm_latency_ms"], int)
        self.assertNotRegex(self.result["fmtBody"]["message_es"], r"quedó apartad|hemos enviado un correo")

    def test_rama_de_error_marca_codigo(self) -> None:
        t = self.result["errTelemetry"]
        self.assertIsNone(t["should_persist"])
        self.assertTrue(str(t["llm_error_code"]).startswith("ORCH_HTTP_"))

    def test_sin_pii_y_valido_para_la_api(self) -> None:
        from api.routers.telemetry import ConversationTurnTelemetry

        for t in (self.result["telemetry"], self.result["errTelemetry"]):
            dumped = json.dumps(t, ensure_ascii=False)
            for leaked in ["cliente.sintetico", "5500000064", "1YVHP83A3M5123456", "49999", "mazda 3 2021", "Sintetico"]:
                self.assertNotIn(leaked, dumped)
            ConversationTurnTelemetry(**t)

    def test_replay_conserva_alerta_y_orienta_a_atencion_humana(self) -> None:
        critical = self.result["replayCritical"]["body"]
        normal = self.result["replayNormal"]["body"]
        self.assertTrue(critical["safety_alert"])
        self.assertTrue(critical["requires_human_approval"])
        self.assertIn("atención humana", critical["message_es"])
        self.assertFalse(normal["safety_alert"])
        self.assertFalse(normal["requires_human_approval"])
        self.assertNotIn("atención humana", normal["message_es"])

    def test_replay_critico_cerrado_no_pide_otra_intervencion(self) -> None:
        closed = self.result["replayCriticalClosed"]
        self.assertEqual(set(closed), {"confirmed", "rejected", "cancelled", "expired", "completed"})
        for status, out in closed.items():
            with self.subTest(status=status):
                body = out["body"]
                self.assertTrue(body["safety_alert"], "la alerta se conserva para trazabilidad")
                self.assertFalse(body["requires_human_approval"])
                self.assertNotIn("atención humana", body["message_es"])
                self.assertEqual(body["internal_status"], status)
                self.assertEqual(body["appointment_confirmed"], status == "confirmed")

    def test_replay_critico_abierto_informa_escalamiento_sin_trasladarlo_al_cliente(self) -> None:
        message = self.result["replayCritical"]["body"]["message_es"]
        self.assertIn("escalado a atención humana prioritaria", message)
        self.assertNotIn("solicita atención humana", message)

    def test_replay_registra_marca_sin_llm_ni_pii(self) -> None:
        from api.routers.telemetry import ConversationTurnTelemetry

        self.assertIs(self.result["replayCritical"]["telemetry_flags"]["replay_short_circuit"], True)
        turn = self.result["replayTelemetry"]
        self.assertEqual(turn["outcome"], "replay_short_circuit")
        self.assertEqual(turn["channel"], "telegram")
        self.assertTrue(turn["safety_alert"])
        self.assertIsNone(turn["llm_error_code"])
        self.assertIsNone(turn["llm_latency_ms"])
        self.assertIsNone(turn["should_persist"])
        for identifier in ("111000", "222000", "333000", "idempotency_key"):
            self.assertNotIn(identifier, json.dumps(turn))
        ConversationTurnTelemetry(**turn)

    def test_rama_paralela_no_altera_respuesta(self) -> None:
        conn = self.workflow["connections"]
        for src in ("Formatear Respuesta Canal", "Formatear Error Orquestador", "Formatear Replay Persistido"):
            targets = [c["node"] for c in conn[src]["main"][0]]
            self.assertEqual(targets[0], "If Origen Telegram Bot", "la respuesta al cliente debe seguir primero")
            self.assertIn("Preparar Telemetria Turno", targets)
        reg = next(n for n in self.workflow["nodes"] if n["name"] == "Registrar Telemetria Turno")
        self.assertEqual(reg["onError"], "continueRegularOutput")
        self.assertLessEqual(reg["parameters"]["options"]["timeout"], 2000)
        self.assertNotIn("credentials", reg)


if __name__ == "__main__":
    unittest.main()
