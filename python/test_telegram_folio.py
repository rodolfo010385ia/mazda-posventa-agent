"""Folio de Telegram entre turnos (prueba en vivo DEV 2026-12-02).

Incidente: cada mensaje del caso crítico creó un folio nuevo (REQ-DRF-619DD888 y REQ-DRF-155CD3B2 para el mismo
auto). La sesión de Telegram nunca guardaba el folio: «Formatear Respuesta Canal» solo lo guardaba si podía leer
el nodo del borrador, y en el task runner esa lectura llega vacía. En web sí se guardaba porque usa el folio de
cualquier fuente. Además no existía un camino para apartar un horario sobre un folio ya creado.

Reglas comprobadas aquí:
- Telegram guarda el folio de cualquier fuente y si el caso ya tiene horario apartado.
- Un folio abierto (sin horario) recibe el horario que el cliente elige; no se crea otro folio.
- Un caso nuevo en el mismo chat (otro VIN o síntoma crítico después de una cita apartada) empieza sin folio.
Datos 100 % sintéticos.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]

# Las etiquetas de horario usan el día de «mañana» en America/Mexico_City: el Adapter valida que el horario
# sea del día pedido (2026-12-03), así que una fecha fija deja de coincidir con «mañana» al cambiar el día.
MANANA = (datetime.now(ZoneInfo("America/Mexico_City")).date() + timedelta(days=1)).isoformat()
ADAPTER = ROOT / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json"

REQ = "dddddddd-4444-4444-8444-000000000444"
SLOT_12 = "bbbbbbbb-1212-4012-8012-000000000012"
SLOT_13 = "cccccccc-1313-4013-8013-000000000013"


def _adapter() -> dict:
    return json.loads(ADAPTER.read_text(encoding="utf-8"))


def _codes() -> dict[str, str]:
    nodes = {n["name"]: n for n in _adapter()["nodes"]}
    return {
        "norm": nodes["Normalizar Contrato Multicanal"]["parameters"]["jsCode"],
        "eval": nodes["Evaluar Persistencia"]["parameters"]["jsCode"],
        "fmt": nodes["Formatear Respuesta Canal"]["parameters"]["jsCode"],
        "prep": nodes["Preparar Apartado Folio Existente"]["parameters"]["jsCode"],
    }


DRIVER = r"""
const codes = JSON.parse(process.argv[1]);
const scenario = process.argv[2];
const REQ = '""" + REQ + r"""';
const S12 = '""" + SLOT_12 + r"""';
const S13 = '""" + SLOT_13 + r"""';
function runNode(code, inputJson, staticStore = {}, refs = {}) {
  const $input = { first: () => ({ json: inputJson }) };
  const $getWorkflowStaticData = () => staticStore;
  const $ = (name) => ({ first: () => ({ json: refs[name] }), all: () => (refs[name] ? [{ json: refs[name] }] : []) });
  return new Function('$input', '$env', '$getWorkflowStaticData', '$', code)($input, {}, $getWorkflowStaticData, $)[0].json;
}
let n = 300;
const tg = (store, text) => runNode(codes.norm, {
  _from_telegram_webhook: true,
  body: { update_id: ++n, message: { message_id: n, date: Math.floor(Date.now() / 1000), chat: { id: 6262, type: 'private' }, from: { id: 6262, first_name: 'Ana' }, text } },
}, store);
const ses = (store) => store.telegramSessions['6262:6262'];
const ready = (store) => {
  tg(store, 'ACEPTO');
  tg(store, '5500000123 Mazda 3 2022, mi apellido es Prueba');
  tg(store, 'mi correo es ana.prueba@example.invalid, 45000 km, VIN JM1SYNH1PRUEBA002 en SYN-065');
};
const corrective = (extracted) => ({ outcome: 'ok', intent: 'corrective_triage', data: { extracted: { dealer_code: 'SYN-065', service_code: 'SRV-CORR-DIAG', ...extracted } } });
const holdError = (detail) => ({ request_id: REQ, request_number: 'REQ-DRF-DDDDDDDD', error: { message: '409 - ' + JSON.stringify({ error_code: 'AVAILABILITY_CONFLICT', message_es: detail }) } });
const out = {};

if (scenario === 'folio_abierto') {
  const st = {};
  ready(st);
  // Turno 1: elige las 12:00; se crea el borrador pero el apartado falla. El nodo del borrador no se puede leer
  // (como en el task runner): el folio llega solo en la salida del apartado.
  const n1 = tg(st, 'mañana a las 12:00');
  const e1 = runNode(codes.eval, corrective({ slot_id: S12, slot_label: '__MANANA__ 12:00–13:00' }), st, { 'Normalizar Contrato Multicanal': n1 });
  out.t1Persist = e1.should_persist;
  const f1 = runNode(codes.fmt, holdError('No hay capacidad disponible en este horario.'), st, { 'Normalizar Contrato Multicanal': n1, 'Evaluar Persistencia': e1 });
  out.t1Msg = f1.body.message_es;
  out.t1SesReq = ses(st).request_id;
  out.t1SesHold = ses(st).request_hold_active;
  // Turno 2: pide las 13:00; se aparta sobre el mismo folio, sin borrador nuevo.
  const n2 = tg(st, 'entonces a las 13:00');
  out.t2Existing = n2.existing_request_id;
  out.t2CanPersist = n2.can_persist;
  const e2 = runNode(codes.eval, corrective({ slot_id: S13, slot_label: '__MANANA__ 13:00–14:00' }), st, { 'Normalizar Contrato Multicanal': n2 });
  out.t2Persist = e2.should_persist;
  out.t2HoldExisting = e2.hold_existing_request;
  out.t2Slot = e2.effective_slot_id;
  out.t2SlotAfter = ses(st).preferred_slot;
  const prep = runNode(codes.prep, e2);
  out.prep = prep;
  const f2 = runNode(codes.fmt, { hold_id: 'h2', hold_token: 'hold_y', expires_at: '__MANANA__T19:15:00Z', request_id: REQ, email_delivery_status: 'sent' }, st,
    { 'Normalizar Contrato Multicanal': n2, 'Evaluar Persistencia': e2, 'If Tiene Slot Para Hold': prep });
  out.t2Msg = f2.body.message_es;
  out.t2Folio = f2.body.request_number;
  out.t2SesHold = ses(st).request_hold_active;
  // Turno 3: otro horario sobre un folio que ya tiene apartado: no se aparta un segundo horario.
  const n3 = tg(st, 'y también a las 12:00');
  const e3 = runNode(codes.eval, corrective({ slot_id: S12, slot_label: '__MANANA__ 12:00–13:00' }), st, { 'Normalizar Contrato Multicanal': n3 });
  out.t3HoldExisting = e3.hold_existing_request;
  out.t3Persist = e3.should_persist;
}

if (scenario === 'falla_sobre_folio') {
  const st = {};
  ready(st);
  ses(st).request_id = REQ; ses(st).request_number = 'REQ-DRF-DDDDDDDD'; ses(st).request_hold_active = false;
  const n1 = tg(st, 'a las 13:00');
  const e1 = runNode(codes.eval, corrective({ slot_id: S13, slot_label: '__MANANA__ 13:00–14:00' }), st, { 'Normalizar Contrato Multicanal': n1 });
  const f1 = runNode(codes.fmt, holdError('No hay capacidad disponible en este horario.'), st, { 'Normalizar Contrato Multicanal': n1, 'Evaluar Persistencia': e1 });
  out.msg = f1.body.message_es;
  out.folio = f1.body.request_number;
  out.sesReq = ses(st).request_id;
  out.sesHold = ses(st).request_hold_active;
}

if (scenario === 'caso_nuevo') {
  const base = () => { const st = {}; ready(st); ses(st).request_id = REQ; ses(st).request_number = 'REQ-DRF-DDDDDDDD'; return st; };
  // Caso terminado (con horario) + síntoma crítico: empieza sin folio.
  const a = base(); ses(a).request_hold_active = true;
  const na = tg(a, 'Al frenar el pedal se va hasta el fondo');
  out.criticoTerminado = { existing: na.existing_request_id, restarted: na.tg_case_restarted };
  // Caso terminado + otro VIN: empieza sin folio.
  const b = base(); ses(b).request_hold_active = true;
  out.otroVin = tg(b, 'es otro auto, VIN JM1SYNH1PRUEBA003').existing_request_id;
  // Caso abierto (sin horario) + síntoma crítico: sigue el mismo folio.
  const c = base(); ses(c).request_hold_active = false;
  out.criticoAbierto = tg(c, 'Al frenar el pedal se va hasta el fondo').existing_request_id;
  // Caso terminado + mensaje común: conserva el folio.
  const d = base(); ses(d).request_hold_active = true;
  out.mensajeComun = tg(d, 'gracias').existing_request_id;
}

if (scenario === 'web_sin_cambio') {
  const nw = runNode(codes.norm, { channel: 'web', session_id: 'web_sess_folio_1', message_text: 'a las 13:00', existing_request_id: REQ,
    customer: { first_name: 'Ana', last_name: 'Prueba', privacy_notice_accepted: true } }, {});
  const ew = runNode(codes.eval, corrective({ slot_id: S13, slot_label: '__MANANA__ 13:00–14:00' }), {}, { 'Normalizar Contrato Multicanal': nw });
  out.holdExisting = ew.hold_existing_request;
}

console.log(JSON.stringify(out));
"""
DRIVER = DRIVER.replace("__MANANA__", MANANA)


@unittest.skipUnless(shutil.which("node"), "Node.js no disponible")
class TelegramFolioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.codes = json.dumps(_codes())

    def _run(self, scenario: str) -> dict:
        proc = subprocess.run(["node", "-e", DRIVER, self.codes, scenario],
                              capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        return json.loads(proc.stdout)

    def test_folio_se_guarda_y_recibe_el_siguiente_horario(self) -> None:
        r = self._run("folio_abierto")
        self.assertTrue(r["t1Persist"])
        self.assertIn(f"{MANANA} 12:00–13:00", r["t1Msg"])
        self.assertEqual(r["t1SesReq"], REQ)
        self.assertFalse(r["t1SesHold"])
        # El segundo turno no crea borrador: aparta sobre el mismo folio.
        self.assertEqual(r["t2Existing"], REQ)
        self.assertFalse(r["t2CanPersist"])
        self.assertFalse(r["t2Persist"])
        self.assertTrue(r["t2HoldExisting"])
        self.assertEqual(r["t2Slot"], SLOT_13)
        self.assertIsNone(r["t2SlotAfter"])
        self.assertEqual(r["prep"]["request_id"], REQ)
        self.assertIn(f"{MANANA} 13:00–14:00", r["t2Msg"])
        self.assertIn("REQ-DRF-DDDDDDDD", r["t2Msg"])
        self.assertEqual(r["t2Folio"], "REQ-DRF-DDDDDDDD")
        self.assertTrue(r["t2SesHold"])
        # Con horario ya apartado no se aparta un segundo horario ni se crea otro folio.
        self.assertFalse(r["t3HoldExisting"])
        self.assertFalse(r["t3Persist"])

    def test_falla_sobre_folio_existente_nombra_el_horario(self) -> None:
        r = self._run("falla_sobre_folio")
        self.assertIn("REQ-DRF-DDDDDDDD", r["msg"])
        self.assertIn(f"{MANANA} 13:00–14:00", r["msg"])
        self.assertIn("No apartamos ningún otro horario", r["msg"])
        self.assertEqual(r["folio"], "REQ-DRF-DDDDDDDD")
        self.assertEqual(r["sesReq"], REQ)
        self.assertFalse(r["sesHold"])

    def test_caso_nuevo_en_el_mismo_chat(self) -> None:
        r = self._run("caso_nuevo")
        self.assertIsNone(r["criticoTerminado"]["existing"])
        self.assertTrue(r["criticoTerminado"]["restarted"])
        self.assertIsNone(r["otroVin"])
        self.assertEqual(r["criticoAbierto"], REQ)
        self.assertEqual(r["mensajeComun"], REQ)

    def test_web_no_usa_el_camino_de_folio_existente(self) -> None:
        self.assertFalse(self._run("web_sin_cambio")["holdExisting"])

    def test_conexiones_del_camino_nuevo(self) -> None:
        con = _adapter()["connections"]
        destino = lambda nodo, salida: [t["node"] for t in con[nodo]["main"][salida]]
        self.assertEqual(destino("If Debe Persistir Solicitud", 1), ["If Apartar Folio Existente"])
        self.assertEqual(destino("If Apartar Folio Existente", 0), ["Preparar Apartado Folio Existente"])
        self.assertEqual(destino("If Apartar Folio Existente", 1), ["Formatear Respuesta Canal"])
        self.assertEqual(destino("Preparar Apartado Folio Existente", 0), ["If Tiene Slot Para Hold"])


if __name__ == "__main__":
    unittest.main()
