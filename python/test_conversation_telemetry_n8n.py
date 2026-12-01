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
process.stdout.write(JSON.stringify({ telemetry, errTelemetry, fmtBody: fmtOut.body }));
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

    def test_rama_paralela_no_altera_respuesta(self) -> None:
        conn = self.workflow["connections"]
        for src in ("Formatear Respuesta Canal", "Formatear Error Orquestador"):
            targets = [c["node"] for c in conn[src]["main"][0]]
            self.assertEqual(targets[0], "If Origen Telegram Bot", "la respuesta al cliente debe seguir primero")
            self.assertIn("Preparar Telemetria Turno", targets)
        reg = next(n for n in self.workflow["nodes"] if n["name"] == "Registrar Telemetria Turno")
        self.assertEqual(reg["onError"], "continueRegularOutput")
        self.assertLessEqual(reg["parameters"]["options"]["timeout"], 2000)
        self.assertNotIn("credentials", reg)


if __name__ == "__main__":
    unittest.main()
