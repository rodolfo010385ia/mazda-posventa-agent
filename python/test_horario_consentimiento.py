"""Consentimiento del horario (prueba en vivo por Telegram, DEV 2026-12-02).

Incidente: tras una cita ya apartada a las 10:00, el cliente abrió un caso crítico en el mismo chat. El Adapter
reutilizó el horario guardado de la cita anterior e intentó apartarlo sin preguntar. Cuando el cliente pidió
«mañana a las 12:00», volvió a usar el de las 10:00, con la etiqueta «12:00». El mensaje de fallo tampoco
decía qué horario había intentado.

Regla del usuario: nunca se aparta un horario que el cliente no haya pedido explícitamente; el bot solo puede
proponer otro. Datos 100 % sintéticos.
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

SLOT_10 = "aaaaaaaa-1010-4010-8010-000000000010"
SLOT_12 = "bbbbbbbb-1212-4012-8012-000000000012"


def _codes() -> dict[str, str]:
    adapter = {n["name"]: n for n in json.loads(ADAPTER.read_text(encoding="utf-8"))["nodes"]}
    return {
        "norm": adapter["Normalizar Contrato Multicanal"]["parameters"]["jsCode"],
        "eval": adapter["Evaluar Persistencia"]["parameters"]["jsCode"],
        "fmt": adapter["Formatear Respuesta Canal"]["parameters"]["jsCode"],
    }


DRIVER = r"""
const codes = JSON.parse(process.argv[1]);
const scenario = process.argv[2];
const S10 = '""" + SLOT_10 + r"""';
const S12 = '""" + SLOT_12 + r"""';
function runNode(code, inputJson, staticStore = {}, refs = {}) {
  const $input = { first: () => ({ json: inputJson }) };
  const $getWorkflowStaticData = () => staticStore;
  const $ = (name) => ({ first: () => ({ json: refs[name] }), all: () => (refs[name] ? [{ json: refs[name] }] : []) });
  return new Function('$input', '$env', '$getWorkflowStaticData', '$', code)($input, {}, $getWorkflowStaticData, $)[0].json;
}
let n = 100;
const tg = (store, text) => runNode(codes.norm, {
  _from_telegram_webhook: true,
  body: { update_id: ++n, message: { message_id: n, date: Math.floor(Date.now() / 1000), chat: { id: 5151, type: 'private' }, from: { id: 5151, first_name: 'Ana' }, text } },
}, store);
const ses = (store) => store.telegramSessions['5151:5151'];
const evalTurn = (store, norm, orch) => runNode(codes.eval, orch, store, { 'Normalizar Contrato Multicanal': norm });
const ready = (store) => {
  tg(store, 'ACEPTO');
  tg(store, '5500000123 Mazda 3 2022, mi apellido es Prueba');
  tg(store, 'mi correo es ana.prueba@example.invalid, 45000 km, VIN JM1SYNH1PRUEBA001 en SYN-065');
};
const corrective = (extracted) => ({ outcome: 'ok', intent: 'corrective_triage', data: { extracted: { dealer_code: 'SYN-065', service_code: 'SRV-CORR-OTRO', ...extracted } } });
const out = {};

if (scenario === 'incidente') {
  const st = {};
  ready(st);
  // Cita 1: el cliente elige las 10:00 y se aparta.
  const n1 = tg(st, 'prefiero mañana a las 10:00');
  const e1 = evalTurn(st, n1, corrective({ slot_id: S10, slot_label: '__MANANA__ 10:00–11:00' }));
  out.c1Slot = e1.effective_slot_id;
  out.c1Persist = e1.should_persist;
  out.c1SlotAfter = ses(st).preferred_slot;
  // Caso crítico nuevo en el mismo chat: no hereda el horario de la cita anterior.
  const n2 = tg(st, 'Al frenar el pedal se va hasta el fondo y casi no frena');
  const e2 = evalTurn(st, n2, { outcome: 'escalated_to_human', intent: 'corrective_triage', safety_alert: true, data: { safety_signals: ['frenos'] } });
  out.c2Slot = e2.effective_slot_id;
  out.c2Persist = e2.should_persist;
  out.c2AsksSlot = e2.missing_fields_es.some((m) => m.includes('fecha y hora'));
  // El cliente pide las 12:00: se usa ese horario y su etiqueta, nunca el de las 10:00.
  const n3 = tg(st, 'Prefiero mañana a las 12:00');
  const e3 = evalTurn(st, n3, { outcome: 'escalated_to_human', intent: 'corrective_triage', data: { extracted: { slot_id: S12, slot_label: '__MANANA__ 12:00–13:00' } } });
  out.c3Slot = e3.effective_slot_id;
  out.c3Label = e3.effective_slot_label;
  out.c3Critical = Boolean(e3.draft_payload && e3.draft_payload.is_safety_critical);
}

if (scenario === 'hora_distinta') {
  const st = {};
  ready(st);
  // El cliente pide las 12:00 pero el horario extraído empieza a las 10:00: no se aparta.
  const n1 = tg(st, 'mañana a las 12:00 por favor');
  const e1 = evalTurn(st, n1, corrective({ slot_id: S10, slot_label: '__MANANA__ 10:00–11:00' }));
  out.slot = e1.effective_slot_id;
  out.persist = e1.should_persist;
  out.rejected = e1.slot_choice_rejected;
  out.missing = e1.missing_fields_es;
  out.stored = ses(st).preferred_slot;
  // «a las 4 pm» se entiende como 16:00.
  const st2 = {};
  ready(st2);
  const n2 = tg(st2, 'a las 4 pm');
  out.pmSlot = evalTurn(st2, n2, corrective({ slot_id: S12, slot_label: '__MANANA__ 16:00–17:00' })).effective_slot_id;
}

if (scenario === 'eleccion_reemplaza_guardado') {
  const st = {};
  ready(st);
  ses(st).last_name = null;
  // Turno 1: elige las 10:00 pero falta el apellido; el horario se guarda como elección del cliente.
  const n1 = tg(st, 'a las 10:00');
  const e1 = evalTurn(st, n1, corrective({ slot_id: S10, slot_label: '__MANANA__ 10:00–11:00' }));
  out.t1Persist = e1.should_persist;
  out.t1Stored = ses(st).preferred_slot;
  // Turno 2: cambia de opinión a las 12:00; gana lo que pide ahora.
  const n2 = tg(st, 'mejor a las 12:00');
  const e2 = evalTurn(st, n2, corrective({ slot_id: S12, slot_label: '__MANANA__ 12:00–13:00' }));
  out.t2Slot = e2.effective_slot_id;
  out.t2Label = e2.effective_slot_label;
}

if (scenario === 'guardado_sin_marca') {
  const st = {};
  ready(st);
  // Sesión vieja (antes de esta regla): id de las 10:00 con etiqueta de las 12:00 y sin marca de elección.
  ses(st).preferred_slot = { slot_id: S10, label: '__MANANA__ 12:00–13:00' };
  const n1 = tg(st, 'listo, gracias');
  const e1 = evalTurn(st, n1, corrective({}));
  out.slot = e1.effective_slot_id;
  out.persist = e1.should_persist;
}

if (scenario === 'formulario_web') {
  const nw = runNode(codes.norm, { channel: 'web', session_id: 'web_sess_consent_1', message_text: 'Quiero mi cita',
    preferred_slot: { slot_id: S10, starts_at: '__MANANA__T16:00:00Z', ends_at: '__MANANA__T17:00:00Z' } }, {});
  out.flag = nw.preferred_slot && nw.preferred_slot.chosen_by_customer;
}

if (scenario === 'mensajes') {
  const st = {};
  ready(st);
  const n1 = tg(st, 'mañana a las 12:00');
  const e1 = evalTurn(st, n1, corrective({ slot_id: S12, slot_label: '__MANANA__ 12:00–13:00' }));
  const refs = { 'Normalizar Contrato Multicanal': n1, 'Evaluar Persistencia': e1,
                 'Llamar FastAPI Draft V2.7': { request_id: 'cccccccc-0000-4000-8000-00000000000c', request_number: 'REQ-DRF-CCCCCCCC' } };
  const fail = runNode(codes.fmt, { error: { message: '409 - ' + JSON.stringify({ error_code: 'AVAILABILITY_CONFLICT', message_es: 'No hay capacidad disponible en este horario.' }) } }, st, refs);
  out.fail = fail.body.message_es;
  const ok = runNode(codes.fmt, { hold_id: 'h1', hold_token: 'hold_x', expires_at: '__MANANA__T18:15:00Z', request_id: 'cccccccc-0000-4000-8000-00000000000c' }, st, refs);
  out.ok = ok.body.message_es;
}

console.log(JSON.stringify(out));
"""
DRIVER = DRIVER.replace("__MANANA__", MANANA)


@unittest.skipUnless(shutil.which("node"), "Node.js no disponible")
class HorarioConsentimientoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.codes = json.dumps(_codes())

    def _run(self, scenario: str) -> dict:
        proc = subprocess.run(["node", "-e", DRIVER, self.codes, scenario],
                              capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        return json.loads(proc.stdout)

    def test_incidente_no_hereda_ni_mezcla_horarios(self) -> None:
        r = self._run("incidente")
        # La cita 1 se aparta con el horario que pidió el cliente y luego se retira de la sesión.
        self.assertEqual(r["c1Slot"], SLOT_10)
        self.assertTrue(r["c1Persist"])
        self.assertIsNone(r["c1SlotAfter"])
        # El caso crítico nuevo no intenta apartar nada: pide elegir horario.
        self.assertIsNone(r["c2Slot"])
        self.assertFalse(r["c2Persist"])
        self.assertTrue(r["c2AsksSlot"])
        # Las 12:00 pedidas son las que se apartan, con su propia etiqueta.
        self.assertEqual(r["c3Slot"], SLOT_12)
        self.assertEqual(r["c3Label"], f"{MANANA} 12:00–13:00")
        self.assertTrue(r["c3Critical"])

    def test_hora_distinta_a_la_pedida_no_se_aparta(self) -> None:
        r = self._run("hora_distinta")
        self.assertIsNone(r["slot"])
        self.assertFalse(r["persist"])
        self.assertTrue(r["rejected"])
        self.assertTrue(any("/horarios" in m for m in r["missing"]))
        self.assertIsNone(r["stored"])
        self.assertEqual(r["pmSlot"], SLOT_12)

    def test_lo_que_pide_ahora_gana_sobre_lo_guardado(self) -> None:
        r = self._run("eleccion_reemplaza_guardado")
        self.assertFalse(r["t1Persist"])
        self.assertEqual(r["t1Stored"], {"slot_id": SLOT_10, "label": f"{MANANA} 10:00–11:00", "chosen_by_customer": True})
        self.assertEqual(r["t2Slot"], SLOT_12)
        self.assertEqual(r["t2Label"], f"{MANANA} 12:00–13:00")

    def test_horario_guardado_sin_marca_no_se_usa(self) -> None:
        r = self._run("guardado_sin_marca")
        self.assertIsNone(r["slot"])
        self.assertFalse(r["persist"])

    def test_clic_en_formulario_web_es_eleccion_explicita(self) -> None:
        self.assertTrue(self._run("formulario_web")["flag"])

    def test_mensajes_nombran_el_horario(self) -> None:
        r = self._run("mensajes")
        self.assertIn(f"{MANANA} 12:00–13:00", r["fail"])
        self.assertIn("No apartamos ningún otro horario", r["fail"])
        self.assertIn(f"/horarios SYN-065 {MANANA}", r["fail"])
        self.assertIn("No hay capacidad disponible en este horario", r["fail"])
        self.assertIn(f"{MANANA} 12:00–13:00", r["ok"])
        self.assertIn("quedó apartado", r["ok"])


if __name__ == "__main__":
    unittest.main()
