"""Conversación Telegram de dos turnos: el VIN declarado se conserva y no hay confirmaciones falsas.

Reproduce el caso observado en DEV (ejecuciones n8n #352–#355): el cliente envió sus datos con VIN
en el primer mensaje y eligió horario en el segundo («a las 9 am»). El VIN se perdía, no se
persistía la solicitud y la IA respondió «Hemos registrado tu solicitud…» sin folio ni apartado.
Ejecuta los nodos JS reales del Adapter con Node y datos sintéticos.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json"
VIN = "SYNDEV20261201065"
SLOT = "9d9eec75-f19e-44e9-a347-f35287c73065"

DRIVER = r"""
const nodes = JSON.parse(process.argv[1]);
const VIN = process.argv[2], SLOT = process.argv[3];
const store = {};
let updateId = 1000;
function runCode(code, input, refs = {}) {
  const $ = (name) => {
    if (!(name in refs)) throw new Error('Nodo no ejecutado: ' + name);
    return { first: () => ({ json: refs[name] }), all: () => [{ json: refs[name] }] };
  };
  const fn = new Function('$input', '$getWorkflowStaticData', '$', '$execution', code);
  return fn({ first: () => ({ json: input }) }, () => store, $, { id: '1' })[0].json;
}
function tg(text, chat = 650) {
  updateId += 1;
  const incoming = { _from_telegram_webhook: true, body: { update_id: updateId, message: {
    message_id: updateId, chat: { id: chat, type: 'private' }, from: { id: chat, first_name: 'Perfil' }, text } } };
  return runCode(nodes.norm, incoming);
}
const out = {};

// Turno 1: datos completos con VIN; turno 2: solo el horario.
tg('ACEPTO');
const t1 = tg('Quiero un diagnóstico general en SYN-065. Mi nombre es Ana y mi apellido es Prueba, teléfono +12025550165, correo prueba065@yahoo.com.mx. Mazda 3 2021 con 50,000 km, VIN ' + VIN + '.');
const t2 = tg('a las 9 am');
out.t1Vin = (t1.vehicle_obj || {}).vin_demo || null;
out.t2Vin = (t2.vehicle_obj || {}).vin_demo || null;
out.t2Phone = t2.customer_obj.phone;

// Evaluador del turno 2 con la salida de la IA (sin VIN en su extracción).
const orch = { outcome: 'escalated_to_human', intent: 'corrective_triage', source: 'ia_agent_tools', safety_alert: false,
  internal_status: 'pending_parts_verification',
  message_es: 'Hemos registrado tu solicitud de diagnóstico general para hoy a las 09:00 hrs.',
  data: { extracted: { dealer_code: 'SYN-065', service_code: 'SRV-CORR-DIAG', slot_id: SLOT, slot_label: '09:00',
    customer: { first_name: 'Ana', last_name: 'Prueba' }, vehicle: { model: 'Mazda 3', model_year: 2021, odometer_km: 50000 } } } };
const ev2 = runCode(nodes.eval, orch, { 'Normalizar Contrato Multicanal': t2 });
out.evalMissing = ev2.missing_fields_es;
out.evalShouldPersist = ev2.should_persist;
out.evalVin = (ev2.extracted_context.vehicle || {}).vin_demo || null;

// Variaciones de memoria: cuestionar el VIN lo borra; otro modelo sin VIN nuevo lo invalida.
tg('Mazda 3 2021, VIN ' + VIN, 651);
out.questioned = (tg('ese VIN no es mío, no es mi vin', 651).vehicle_obj || {}).vin_demo || null;
tg('Mazda 3 2021, VIN ' + VIN, 652);
out.otherModel = (tg('En realidad es una CX-5 2022', 652).vehicle_obj || {}).vin_demo || null;
out.phoneOnly = (tg('Mi teléfono es +12025550199', 653).vehicle_obj || {}).vin_demo || null;

// Formateador sin folio ni apartado: la afirmación de registro se reescribe.
const noReq = { ...t2, existing_request_id: null, existing_request_number: null };
const evalNoPersist = { ...ev2, should_persist: false, orch,
  missing_fields_es: ['el VIN real de 17 caracteres alfanuméricos de tu vehículo'] };
const claims = [
  'Hemos registrado tu solicitud de diagnóstico general para hoy a las 09:00 hrs. Un asesor validará tu cita y te enviaremos la confirmación a tu correo.',
  'Registramos tu solicitud; un asesor revisará tu cita.',
  'Tu cita quedó agendada para mañana.',
  'Te enviaremos la confirmación por correo en breve.',
];
out.rewritten = claims.map((m) => runCode(nodes.fmt, {}, {
  'Normalizar Contrato Multicanal': noReq,
  'Evaluar Persistencia': { ...evalNoPersist, orch: { ...orch, message_es: m } },
}));
// Una respuesta legítima que solo pide datos no se toca.
out.question = runCode(nodes.fmt, {}, {
  'Normalizar Contrato Multicanal': noReq,
  'Evaluar Persistencia': { ...evalNoPersist, orch: { ...orch, message_es: '¿Qué horario prefieres para tu diagnóstico?' } },
});
// Alerta crítica: no se reescribe la orientación de seguridad.
out.safety = runCode(nodes.fmt, {}, {
  'Normalizar Contrato Multicanal': noReq,
  'Evaluar Persistencia': { ...evalNoPersist, orch: { ...orch, safety_alert: true,
    message_es: 'Por seguridad no circules; un asesor revisará tu solicitud de inmediato.' } },
});
// Con folio ya persistido, «registramos tu solicitud» es verdadero y no se reescribe.
out.persisted = runCode(nodes.fmt, {}, {
  'Normalizar Contrato Multicanal': { ...t2, existing_request_id: 'aaaaaaaa-1111-4111-8111-111111111065', existing_request_number: 'REQ-DRF-SYN065' },
  'Evaluar Persistencia': { ...evalNoPersist, orch: { ...orch, intent: 'appointment_availability', message_es: 'Registramos tu solicitud; te avisaremos.' } },
});
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js no disponible")
class TelegramTwoTurnBookingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workflow = json.loads(ADAPTER.read_text(encoding="utf-8"))
        code = {n["name"]: n["parameters"].get("jsCode") for n in workflow["nodes"]}
        nodes = {
            "norm": code["Normalizar Contrato Multicanal"],
            "eval": code["Evaluar Persistencia"],
            "fmt": code["Formatear Respuesta Canal"],
        }
        result = subprocess.run(
            ["node", "-e", DRIVER, json.dumps(nodes), VIN, SLOT],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode != 0:
            raise AssertionError(result.stderr)
        cls.out = json.loads(result.stdout)

    def test_vin_del_primer_turno_se_conserva_al_elegir_horario(self):
        self.assertEqual(self.out["t1Vin"], VIN)
        self.assertEqual(self.out["t2Vin"], VIN)
        self.assertEqual(self.out["t2Phone"], "+12025550165")

    def test_segundo_turno_ya_no_pide_vin_y_puede_persistir(self):
        self.assertEqual(self.out["evalVin"], VIN)
        self.assertNotIn("el VIN real de 17 caracteres alfanuméricos de tu vehículo", self.out["evalMissing"])
        self.assertEqual(self.out["evalMissing"], [])
        self.assertTrue(self.out["evalShouldPersist"])

    def test_memoria_de_vin_se_invalida_cuando_corresponde(self):
        self.assertIsNone(self.out["questioned"])
        self.assertIsNone(self.out["otherModel"])
        self.assertIsNone(self.out["phoneOnly"])

    def test_registro_sin_folio_se_reescribe_y_pide_lo_faltante(self):
        for item in self.out["rewritten"]:
            body = item["body"]
            with self.subTest(message=body["message_es"][:40]):
                self.assertTrue(item["telemetry_flags"]["false_confirmation_rewritten"])
                self.assertIn("todavía no está registrada", body["message_es"])
                self.assertIn("el VIN real de 17 caracteres", body["message_es"])
                self.assertNotIn("Hemos registrado", body["message_es"])
                self.assertEqual(body["internal_status"], "draft")
                self.assertFalse(body["requires_human_approval"])
                self.assertIsNone(body["request_number"])
                self.assertFalse(body["appointment_confirmed"])

    def test_pregunta_legitima_alerta_y_folio_real_no_se_reescriben(self):
        for key in ("question", "safety", "persisted"):
            with self.subTest(case=key):
                self.assertFalse(self.out[key]["telemetry_flags"]["false_confirmation_rewritten"])
        self.assertIn("Por seguridad", self.out["safety"]["body"]["message_es"])
        self.assertEqual(self.out["persisted"]["body"]["message_es"], "Registramos tu solicitud; te avisaremos.")
        self.assertEqual(self.out["persisted"]["body"]["request_number"], "REQ-DRF-SYN065")


if __name__ == "__main__":
    unittest.main()
