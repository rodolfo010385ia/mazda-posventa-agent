"""Folio inventado al reagendar (prueba en vivo por Telegram, DEV 2026-12-02).

Incidente: el cliente escribió sus datos y «prefiero mañana a las 10:00» para una cita nueva. Gemini lo tomó como
reagendamiento y llamó a «Consultar o Reagendar Cita» con un folio inventado (REQ-DRF-4567), sin datos del titular
y con canal «web» fijo. La API lo rechazó (422), pero el flujo dependía de esa defensa.

Regla: la herramienta solo envía un folio que el cliente escribió (en este mensaje o antes en la conversación) o el
folio real de la sesión; un folio inventado se envía vacío y la API pide el folio. Datos 100 % sintéticos.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json"
ORCH = ROOT / "n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json"


def _nodes(path: Path) -> dict[str, dict]:
    return {n["name"]: n for n in json.loads(path.read_text(encoding="utf-8"))["nodes"]}


def _codes() -> dict[str, str]:
    adapter, orch = _nodes(ADAPTER), _nodes(ORCH)
    body = orch["Consultar o Reagendar Cita"]["parameters"]["jsonBody"]
    assert body.startswith("={{") and body.endswith("}}")
    return {
        "norm": adapter["Normalizar Contrato Multicanal"]["parameters"]["jsCode"],
        "gate": orch["Validar Contrato y Guardia Previa"]["parameters"]["jsCode"],
        "tool": body[3:-2],
        "decision": orch["Validar Decision y Reglas Negocio"]["parameters"]["jsCode"],
        "fmt": adapter["Formatear Respuesta Canal"]["parameters"]["jsCode"],
    }


DRIVER = r"""
const codes = JSON.parse(process.argv[1]);
const scenario = process.argv[2];
function runNode(code, inputJson, staticStore = {}, refs = {}) {
  const $input = { first: () => ({ json: inputJson }) };
  const $getWorkflowStaticData = () => staticStore;
  const $ = (name) => ({ first: () => ({ json: refs[name] || {} }), all: () => (refs[name] ? [{ json: refs[name] }] : []) });
  return new Function('$input', '$env', '$getWorkflowStaticData', '$', code)($input, {}, $getWorkflowStaticData, $)[0].json;
}
// Evalúa el cuerpo de la herramienta como lo haría n8n: $fromAI devuelve lo que «decidió» el modelo.
function toolBody(payload, ai, viaNodeRef = false) {
  const $fromAI = (key) => (ai[key] === undefined ? '' : ai[key]);
  const $json = viaNodeRef ? {} : { payload };
  const $ = () => ({ first: () => ({ json: { payload } }) });
  return JSON.parse(new Function('$json', '$', '$fromAI', 'return (' + codes.tool + ');')($json, $, $fromAI));
}
let n = 300;
const tg = (store, text) => runNode(codes.norm, {
  _from_telegram_webhook: true,
  body: { update_id: ++n, message: { message_id: n, date: Math.floor(Date.now() / 1000), chat: { id: 6161, type: 'private' }, from: { id: 6161, first_name: 'Eva' }, text } },
}, store);
const ses = (store) => store.telegramSessions['6161:6161'];
const out = {};

if (scenario === 'incidente') {
  const payload = { channel: 'telegram', message: 'Me llamo Prueba Funnel. Mi correo es eva.prueba@example.invalid, VIN JM1SYNH1PRUEBA001, prefiero mañana a las 10:00',
    customer: { first_name: 'Prueba', email: 'eva.prueba@example.invalid' }, vehicle: { make: 'Mazda', vin_demo: 'JM1SYNH1PRUEBA001' } };
  out.body = toolBody(payload, { request_number: 'REQ-DRF-4567', new_slot_id: 'bc728c33-dbf2-49dd-b149-1799dcc1368d' });
  out.inventedConf = toolBody(payload, { confirmation_code: 'CONF-SYN065-ABCD1234' }).confirmation_code;
}

if (scenario === 'folios_reales') {
  const base = { channel: 'web', customer: { first_name: 'Eva', phone: '5500000123' } };
  out.typed = toolBody({ ...base, message: 'quiero cambiar mi cita req-drf-4f354b71 a otra hora' }, { request_number: 'REQ-DRF-4F354B71' }).request_number;
  out.known = toolBody({ ...base, message: 'mi correo es eva@example.invalid', known_folios: ['REQ-DRF-4F354B71'] }, { request_number: 'req-drf-4f354b71' }).request_number;
  out.conf = toolBody({ ...base, message: 'mi código es CONF-SYN065-6FA50290' }, { confirmation_code: 'CONF-SYN065-6FA50290' }).confirmation_code;
  const other = toolBody({ ...base, message: 'cambia mi cita', known_folios: ['REQ-DRF-4F354B71'] }, { request_number: 'REQ-DRF-99999999' });
  out.other = other.request_number;
  out.channel = other.channel;
  out.phone = other.phone;
  // Consentimiento: sin hora escrita por el cliente no se manda horario; con hora, se manda junto con esa hora.
  const SLOT = 'eeeeeeee-0000-4000-8000-00000000000e';
  out.sinHora = toolBody({ ...base, message: 'Quiero reagendar mi cita REQ-DRF-4F354B71 para otro horario' }, { request_number: 'REQ-DRF-4F354B71', new_slot_id: SLOT });
  out.conHora = toolBody({ ...base, message: 'el 4 de diciembre a las 15:00', known_folios: ['REQ-DRF-4F354B71'] }, { request_number: 'REQ-DRF-4F354B71', new_slot_id: SLOT });
  out.pm = toolBody({ ...base, message: 'mejor a las 4 pm', known_folios: ['REQ-DRF-4F354B71'] }, { request_number: 'REQ-DRF-4F354B71', new_slot_id: SLOT });
  out.viaRef = toolBody({ ...base, channel: 'telegram', message: 'mueve REQ-DRF-4F354B71' }, { request_number: 'REQ-DRF-4F354B71' }, true);
}

if (scenario === 'contrato') {
  const ok = { correlation_id: 'corr_folio_0001', idempotency_key: 'telegram:6161:1', channel: 'telegram', message: 'hola', customer: { first_name: 'Eva' } };
  out.valid = runNode(codes.gate, { ...ok, known_folios: ['REQ-DRF-4F354B71', 'CONF-SYN065-6FA50290'] }).is_valid;
  out.badFormat = runNode(codes.gate, { ...ok, known_folios: ['REQ-DRF-4567; DROP'] }).validation_errors;
  out.tooMany = runNode(codes.gate, { ...ok, known_folios: Array(6).fill('REQ-DRF-4F354B71') }).is_valid;
}

if (scenario === 'adapter') {
  const st = {};
  tg(st, 'ACEPTO');
  out.t0 = tg(st, 'Hola, me llamo Eva Prueba').orchestrator_payload.known_folios || null;
  // El cliente escribe su folio en un turno y su correo en el siguiente: el folio sigue siendo «conocido».
  out.t1 = tg(st, 'quiero reagendar mi cita REQ-DRF-ABCD1234').orchestrator_payload.known_folios;
  out.t2 = tg(st, 'mi correo es eva.prueba@example.invalid').orchestrator_payload.known_folios;
  // El folio real de la sesión también se comparte.
  ses(st).request_id = 'dddddddd-0000-4000-8000-00000000000d';
  ses(st).request_number = 'REQ-DRF-DDDDDDDD';
  out.t3 = tg(st, 'gracias').orchestrator_payload.known_folios;
  // /nueva empieza sin folios.
  tg(st, '/nueva');
  out.t4 = tg(st, 'Hola de nuevo').orchestrator_payload.known_folios || null;
}

if (scenario === 'reagendado') {
  const SLOT = 'eeeeeeee-0000-4000-8000-00000000000e';
  const guard = { payload: { correlation_id: 'corr_folio_0002', idempotency_key: 'telegram:6161:2', channel: 'telegram', message: 'el 4 de diciembre a las 11:00',
    customer: { first_name: 'Eva' }, vehicle: { model: 'MAZDA 3', model_year: 2022, odometer_km: 45000 } }, has_safety_critical: false, safety_signals: [] };
  const apiOk = { ok: true, verified: true, action: 'reschedule_pending_confirmation', request_number: 'REQ-DRF-9A6CA76B',
    new_slot_label: '2026-12-04 11:00–12:00', email_delivery_status: 'skipped', message_es: 'Apartamos temporalmente el nuevo horario 2026-12-04 11:00–12:00 para tu folio REQ-DRF-9A6CA76B.' };
  const agent = (steps) => ({ output: { intent: 'preventive_maintenance', summary_es: 'Hemos reagendado con éxito tu cita y te hemos enviado un correo.',
    extracted_slot_id: SLOT, extracted_slot_label: '2026-12-04 11:00–12:00' }, intermediateSteps: steps });
  const decide = (steps) => runNode(codes.decision, agent(steps), {}, { 'Validar Contrato y Guardia Previa': guard }).response;
  const ok = decide([{ action: { tool: 'Consultar_o_Reagendar_Cita' }, observation: JSON.stringify(apiOk) }]);
  out.okData = ok.data.reschedule;
  out.okMsg = ok.message_es;
  out.okSlot = ok.data.extracted.slot_id;
  const fail = decide([{ action: { tool: 'Consultar_o_Reagendar_Cita' }, observation: JSON.stringify({ error_code: 'VERIFICATION_REQUIRED', message: 'indica tu folio' }) }]);
  out.failData = fail.data.reschedule || null;
  out.failSlot = fail.data.extracted.slot_id;
  out.noSteps = decide([]).data.reschedule || null;
  // Adapter: con reagendamiento verificado se respeta el mensaje; sin él, la guardia contra confirmaciones falsas lo reescribe.
  const st = { telegramSessions: { '6161:6161': { request_id: 'ffffffff-0000-4000-8000-00000000000f', request_number: 'REQ-DRF-9A6CA76B', request_hold_active: true } } };
  const normItem = { normalized: { channel: 'telegram', tg_session_key: '6161:6161' }, existing_request_id: 'ffffffff-0000-4000-8000-00000000000f', existing_request_number: 'REQ-DRF-9A6CA76B' };
  const fmt = (orch) => {
    const ev = { orch, should_persist: false, hold_existing_request: false, missing_fields_es: [], is_preventive_flow: true };
    return runNode(codes.fmt, ev, st, { 'Normalizar Contrato Multicanal': normItem, 'Evaluar Persistencia': ev }).body.message_es;
  };
  out.fmtOk = fmt(ok);
  out.fmtClaim = fmt(decide([]));
}

console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js no disponible")
class FolioReprogramacionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.codes = json.dumps(_codes())

    def _run(self, scenario: str) -> dict:
        proc = subprocess.run(["node", "-e", DRIVER, self.codes, scenario],
                              capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        return json.loads(proc.stdout)

    def test_folio_inventado_no_llega_a_la_api(self) -> None:
        r = self._run("incidente")
        self.assertEqual(r["body"]["request_number"], "")
        self.assertEqual(r["inventedConf"], "")
        # Canal real y datos del titular que el cliente ya escribió.
        self.assertEqual(r["body"]["channel"], "telegram")
        self.assertEqual(r["body"]["email"], "eva.prueba@example.invalid")
        self.assertEqual(r["body"]["vin"], "JM1SYNH1PRUEBA001")

    def test_folios_reales_si_se_envian(self) -> None:
        r = self._run("folios_reales")
        self.assertEqual(r["typed"], "REQ-DRF-4F354B71")
        self.assertEqual(r["known"], "REQ-DRF-4F354B71")
        self.assertEqual(r["conf"], "CONF-SYN065-6FA50290")
        # Un folio distinto al conocido no se envía.
        self.assertEqual(r["other"], "")
        self.assertEqual(r["channel"], "web")
        self.assertEqual(r["phone"], "5500000123")
        # Sin hora escrita no se aparta nada; con hora, la API valida que el horario empiece a esa hora.
        self.assertIsNone(r["sinHora"]["new_slot_id"])
        self.assertIsNone(r["sinHora"]["requested_hour"])
        self.assertEqual(r["sinHora"]["request_number"], "REQ-DRF-4F354B71")
        self.assertEqual(r["conHora"]["new_slot_id"], "eeeeeeee-0000-4000-8000-00000000000e")
        self.assertEqual(r["conHora"]["requested_hour"], 15)
        self.assertEqual(r["pm"]["requested_hour"], 16)
        # Si $json no trae el payload, se lee del nodo de validación.
        self.assertEqual(r["viaRef"]["request_number"], "REQ-DRF-4F354B71")
        self.assertEqual(r["viaRef"]["channel"], "telegram")

    def test_contrato_valida_known_folios(self) -> None:
        r = self._run("contrato")
        self.assertTrue(r["valid"])
        self.assertIn("known_folios invalido.", r["badFormat"])
        self.assertFalse(r["tooMany"])

    def test_adapter_comparte_folios_reales_entre_turnos(self) -> None:
        r = self._run("adapter")
        self.assertIsNone(r["t0"])
        self.assertEqual(r["t1"], ["REQ-DRF-ABCD1234"])
        self.assertEqual(r["t2"], ["REQ-DRF-ABCD1234"])
        self.assertEqual(r["t3"], ["REQ-DRF-DDDDDDDD", "REQ-DRF-ABCD1234"])
        self.assertIsNone(r["t4"])

    def test_reagendamiento_verificado_llega_al_cliente(self) -> None:
        r = self._run("reagendado")
        self.assertEqual(r["okData"]["action"], "reschedule_pending_confirmation")
        self.assertEqual(r["okData"]["request_number"], "REQ-DRF-9A6CA76B")
        self.assertTrue(r["okMsg"].startswith("Apartamos temporalmente el nuevo horario"))
        # El horario reagendado no se reporta como elección de una cita nueva.
        self.assertIsNone(r["okSlot"])
        # Sin respuesta verificada de la API no hay reagendamiento.
        self.assertIsNone(r["failData"])
        self.assertIsNone(r["noSteps"])
        self.assertEqual(r["failSlot"], "eeeeeeee-0000-4000-8000-00000000000e")
        self.assertTrue(r["fmtOk"].startswith("Apartamos temporalmente el nuevo horario"))
        self.assertNotIn("hemos enviado un correo", r["fmtClaim"])

    def test_prompt_y_herramienta_prohiben_inventar_folios(self) -> None:
        agent = _nodes(ORCH)["Mazda Posventa AI Agent"]["parameters"]
        self.assertIn("PROHIBIDO inventar folios REQ-DRF-", agent["options"]["systemMessage"])
        self.assertIn("es una cita NUEVA, no un reagendamiento", agent["options"]["systemMessage"])
        self.assertIn("Folios conocidos del cliente", agent["text"])
        tool = _nodes(ORCH)["Consultar o Reagendar Cita"]["parameters"]
        self.assertIn("nunca para una cita nueva", tool["toolDescription"])
        self.assertNotIn("channel: 'web'", tool["jsonBody"])
        self.assertTrue(agent["options"]["returnIntermediateSteps"])


if __name__ == "__main__":
    unittest.main()
