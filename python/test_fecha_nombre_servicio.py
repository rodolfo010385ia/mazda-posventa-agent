"""Fecha al reagendar, nombre escrito y servicio del caso crítico (DEV 2026-12-02).

- Reagendar: además de la hora, el nuevo horario debe ser del día que pidió el cliente («el 4 de diciembre»,
  «mañana», «4/12», «el viernes»…). «En la mañana» es la franja del día, no una fecha.
- Nombre: «Me llamo Ana Prueba» no se reconocía y quedaba el nombre del perfil de Telegram.
- Servicio: un caso crítico conservaba cualquier correctivo guardado (p. ej. SRV-CORR-OTRO de un caso anterior)
  en lugar de registrarse como diagnóstico general.

Datos 100 % sintéticos.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json"
ORCH = ROOT / "n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json"


def _nodes(path: Path) -> dict[str, dict]:
    return {n["name"]: n for n in json.loads(path.read_text(encoding="utf-8"))["nodes"]}


def _codes() -> dict[str, str]:
    adapter, orch = _nodes(ADAPTER), _nodes(ORCH)
    body = orch["Consultar o Reagendar Cita"]["parameters"]["jsonBody"]
    return {
        "norm": adapter["Normalizar Contrato Multicanal"]["parameters"]["jsCode"],
        "eval": adapter["Evaluar Persistencia"]["parameters"]["jsCode"],
        "tool": body[3:-2],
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
function toolBody(message) {
  const payload = { channel: 'telegram', message, known_folios: ['REQ-DRF-4F354B71'], customer: { first_name: 'Eva' } };
  const ai = { request_number: 'REQ-DRF-4F354B71', new_slot_id: 'eeeeeeee-0000-4000-8000-00000000000e' };
  const $fromAI = (key) => (ai[key] === undefined ? '' : ai[key]);
  return JSON.parse(new Function('$json', '$', '$fromAI', 'return (' + codes.tool + ');')({ payload }, () => ({ first: () => ({ json: { payload } }) }), $fromAI));
}
let n = 500;
const tg = (store, text, firstName = 'Sintetico') => runNode(codes.norm, {
  _from_telegram_webhook: true,
  body: { update_id: ++n, message: { message_id: n, date: Math.floor(Date.now() / 1000), chat: { id: 7171, type: 'private' }, from: { id: 7171, first_name: firstName }, text } },
}, store);
const ses = (store) => store.telegramSessions['7171:7171'];
const out = {};

if (scenario === 'fechas') {
  const msgs = ['el 4 de diciembre a las 16:00', 'el 10 de enero de 2027 a las 9:00', '2026-12-10 a las 9:00', 'mañana a las 10:00',
    'pasado mañana a las 11:00', 'en la mañana a las 10', '4/12 a las 16:00', 'el viernes a las 10:00', 'el sábado a las 10:00',
    'el 31 de febrero a las 10:00', 'para otro horario', 'el 4 de diciembre'];
  for (const m of msgs) { const b = toolBody(m); out[m] = { date: b.requested_date, hour: b.requested_hour, slot: b.new_slot_id }; }
}

if (scenario === 'nombre') {
  const st = {};
  tg(st, 'ACEPTO');
  out.perfil = tg(st, '5500000177 Mazda 3 2022').orchestrator_payload.customer;
  out.llamo = tg(st, 'Me llamo Luis Prueba, mi correo es luis.prueba@example.invalid').orchestrator_payload.customer;
  const st2 = {};
  tg(st2, 'ACEPTO');
  out.minus = tg(st2, 'me llamo ana y mi correo es ana@example.invalid').orchestrator_payload.customer;
  const st3 = {};
  tg(st3, 'ACEPTO');
  out.nombreEs = tg(st3, 'Me llamo Ana. Mi nombre es Sara y mi apellido es Prueba').orchestrator_payload.customer;
}

if (scenario === 'servicio_critico') {
  const st = {};
  tg(st, 'ACEPTO');
  tg(st, '5500000177 Mazda 3 2022, quiero SRV-CORR-OTRO por un ruido');
  out.antes = ses(st).service_code;
  const crit = tg(st, 'Al frenar el pedal se va hasta el fondo y casi no frena');
  out.despues = ses(st).service_code;
  out.payload = crit.orchestrator_payload.service_code || null;
  // Evaluar: aunque Gemini proponga SRV-CORR-OTRO, un caso crítico queda como diagnóstico.
  const ev = runNode(codes.eval, { outcome: 'escalated_to_human', intent: 'corrective_triage', safety_alert: true,
    data: { safety_signals: ['frenos'], extracted: { dealer_code: 'SYN-065', service_code: 'SRV-CORR-OTRO' } } }, st, { 'Normalizar Contrato Multicanal': crit });
  out.evalOtro = ev.effective_service_code;
  // Un correctivo específico pedido en el mismo mensaje crítico se respeta.
  const st2 = {};
  tg(st2, 'ACEPTO');
  tg(st2, '5500000177 Mazda 3 2022');
  tg(st2, 'necesito SRV-CORR-FRENOS, el pedal se va hasta el fondo');
  out.especifico = ses(st2).service_code;
}

console.log(JSON.stringify(out));
"""


def _today_mx() -> date:
    return datetime.now(ZoneInfo("America/Mexico_City")).date()


def _next(month: int, day: int) -> str:
    today = _today_mx()
    d = date(today.year, month, day)
    if d < today:
        d = date(today.year + 1, month, day)
    return d.isoformat()


@unittest.skipUnless(shutil.which("node"), "Node.js no disponible")
class FechaNombreServicioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.codes = json.dumps(_codes())

    def _run(self, scenario: str) -> dict:
        proc = subprocess.run(["node", "-e", DRIVER, self.codes, scenario],
                              capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        return json.loads(proc.stdout)

    def test_fecha_pedida_al_reagendar(self) -> None:
        r = self._run("fechas")
        today = _today_mx()
        self.assertEqual(r["el 4 de diciembre a las 16:00"], {"date": _next(12, 4), "hour": 16, "slot": "eeeeeeee-0000-4000-8000-00000000000e"})
        self.assertEqual(r["el 10 de enero de 2027 a las 9:00"]["date"], "2027-01-10")
        self.assertEqual(r["2026-12-10 a las 9:00"]["date"], "2026-12-10")
        self.assertEqual(r["mañana a las 10:00"]["date"], (today + timedelta(days=1)).isoformat())
        self.assertEqual(r["pasado mañana a las 11:00"]["date"], (today + timedelta(days=2)).isoformat())
        self.assertEqual(r["4/12 a las 16:00"]["date"], _next(12, 4))
        friday = (4 - today.weekday()) % 7 or 7
        self.assertEqual(r["el viernes a las 10:00"]["date"], (today + timedelta(days=friday)).isoformat())
        saturday = (5 - today.weekday()) % 7 or 7
        self.assertEqual(r["el sábado a las 10:00"]["date"], (today + timedelta(days=saturday)).isoformat())
        # «En la mañana» es la franja del día: hay hora pero no fecha, y la API valida solo la hora.
        self.assertEqual(r["en la mañana a las 10"], {"date": None, "hour": 10, "slot": "eeeeeeee-0000-4000-8000-00000000000e"})
        self.assertIsNone(r["el 31 de febrero a las 10:00"]["date"])
        # Sin hora no se aparta nada, aunque haya fecha.
        self.assertEqual(r["para otro horario"], {"date": None, "hour": None, "slot": None})
        self.assertEqual(r["el 4 de diciembre"], {"date": None, "hour": None, "slot": None})

    def test_me_llamo_gana_al_perfil_de_telegram(self) -> None:
        r = self._run("nombre")
        self.assertEqual(r["perfil"]["first_name"], "Sintetico")
        self.assertEqual(r["llamo"]["first_name"], "Luis")
        self.assertEqual(r["llamo"]["last_name"], "Prueba")
        self.assertEqual(r["minus"]["first_name"], "Ana")
        self.assertNotIn("last_name", r["minus"])
        # «Mi nombre es» sigue teniendo prioridad.
        self.assertEqual(r["nombreEs"]["first_name"], "Sara")
        self.assertEqual(r["nombreEs"]["last_name"], "Prueba")

    def test_caso_critico_queda_como_diagnostico(self) -> None:
        r = self._run("servicio_critico")
        self.assertEqual(r["antes"], "SRV-CORR-OTRO")
        self.assertEqual(r["despues"], "SRV-CORR-DIAG")
        self.assertEqual(r["evalOtro"], "SRV-CORR-DIAG")
        self.assertEqual(r["especifico"], "SRV-CORR-FRENOS")


if __name__ == "__main__":
    unittest.main()
