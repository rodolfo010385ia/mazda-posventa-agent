"""Caso crítico con fecha y hora en el mismo mensaje (DEV 2026-12-02).

Antes: la guardia del orquestador responde el caso crítico sin pasar por el agente, así que no consultaba horarios.
Si el cliente escribía «el pedal se va hasta el fondo, quiero una cita mañana a las 12:00», el bot le volvía a
pedir la fecha y hora en el siguiente mensaje.

Ahora el nodo «Buscar Horario Pedido Critico» consulta la API y toma solo el horario de ese día que empieza a esa
hora. Si no existe, no aparta ningún otro. Solo aplica si el cliente pide cita de forma explícita, para no confundir
la hora en que empezó el síntoma con la de la cita. Datos 100 % sintéticos.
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
ADAPTER = ROOT / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json"
ORCH = ROOT / "n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json"

SLOT_10 = "aaaaaaaa-1010-4010-8010-000000000010"
SLOT_12 = "bbbbbbbb-1212-4012-8012-000000000012"


def _nodes(path: Path) -> dict[str, dict]:
    return {n["name"]: n for n in json.loads(path.read_text(encoding="utf-8"))["nodes"]}


def _codes() -> dict[str, str]:
    adapter, orch = _nodes(ADAPTER), _nodes(ORCH)
    return {
        "buscar": orch["Buscar Horario Pedido Critico"]["parameters"]["jsCode"],
        "guardia": orch["Validar Contrato y Guardia Previa"]["parameters"]["jsCode"],
        "responder": orch["Responder Escalamiento Critico"]["parameters"]["responseBody"][3:-2],
        "norm": adapter["Normalizar Contrato Multicanal"]["parameters"]["jsCode"],
        "eval": adapter["Evaluar Persistencia"]["parameters"]["jsCode"],
    }


DRIVER = r"""
const codes = JSON.parse(process.argv[1]);
const scenario = process.argv[2];
const tomorrow = process.argv[3];
const S10 = '""" + SLOT_10 + r"""';
const S12 = '""" + SLOT_12 + r"""';
const AsyncFn = Object.getPrototypeOf(async function () {}).constructor;
const slot = (id, hh, svc = 'SRV-CORR-DIAG') => ({ slot_id: id, service_type: 'corrective', service_code: svc, local_date: tomorrow,
  local_starts_at: hh + ':00:00', local_ends_at: String(Number(hh) + 1).padStart(2, '0') + ':00:00', available_capacity: 1, is_bookable: true });
const calls = [];
const api = { ok: async (req) => { calls.push(req.url); return { slots: [slot(S10, '10'), slot(S12, '12')] }; },
              fail: async (req) => { calls.push(req.url); throw new Error('timeout'); } };
function guard(payload) {
  return new Function('$input', codes.guardia)({ first: () => ({ json: { body: payload } }) })[0].json;
}
async function buscar(payload, mode = 'ok') {
  const g = guard(payload);
  return (await new AsyncFn('$input', codes.buscar).call({ helpers: { httpRequest: api[mode] } }, { first: () => ({ json: g }) }))[0].json;
}
const responder = (json) => JSON.parse(new Function('$json', 'return (' + codes.responder + ');')(json));
const base = (message, extra = {}) => ({ correlation_id: 'corr_critico_0001', idempotency_key: 'telegram:8181:1', channel: 'telegram',
  message, dealer_code: 'SYN-065', customer: { first_name: 'Ana' }, ...extra });
function runNode(code, inputJson, staticStore = {}, refs = {}) {
  const $input = { first: () => ({ json: inputJson }) };
  const $ = (name) => ({ first: () => ({ json: refs[name] || {} }), all: () => (refs[name] ? [{ json: refs[name] }] : []) });
  return new Function('$input', '$env', '$getWorkflowStaticData', '$', code)($input, {}, () => staticStore, $)[0].json;
}
let n = 700;
const tg = (store, text) => runNode(codes.norm, {
  _from_telegram_webhook: true,
  body: { update_id: ++n, message: { message_id: n, date: Math.floor(Date.now() / 1000), chat: { id: 8181, type: 'private' }, from: { id: 8181, first_name: 'Ana' }, text } },
}, store);
const ses = (store) => store.telegramSessions['8181:8181'];
// Turno completo: Adapter normaliza, el orquestador (guardia + búsqueda + respuesta) responde y el Adapter evalúa.
async function turno(store, text) {
  const nm = tg(store, text);
  const g = guard(nm.orchestrator_payload);
  let orch;
  if (g.gate_route === 'safety_critical') {
    const b = (await new AsyncFn('$input', codes.buscar).call({ helpers: { httpRequest: api.ok } }, { first: () => ({ json: g }) }))[0].json;
    orch = responder(b);
  } else {
    orch = { outcome: 'ok', intent: 'corrective_triage', data: { extracted: {} } };
  }
  return { nm, orch, ev: runNode(codes.eval, orch, store, { 'Normalizar Contrato Multicanal': nm }) };
}

(async () => {
  const out = {};
  if (scenario === 'busqueda') {
    const pide = 'El pedal se va hasta el fondo, quiero una cita mañana a las 12:00';
    const a = await buscar(base(pide));
    out.encontrado = { lookup: a.critical_slot_lookup, slot: a.critical_slot, url: calls[calls.length - 1] };
    out.respuesta = responder(a);
    out.noDisp = (await buscar(base('El pedal se va hasta el fondo, quiero una cita mañana a las 16:00'))).critical_slot_lookup;
    out.noDispResp = responder(await buscar(base('El pedal se va hasta el fondo, quiero una cita mañana a las 16:00'))).message_es;
    const antes = calls.length;
    out.haceHoras = (await buscar(base('Hace 2 horas que el pedal se va hasta el fondo'))).critical_slot_lookup;
    out.sintomaConHora = (await buscar(base('Mañana a las 10 el pedal se fue al fondo y no frena'))).critical_slot_lookup;
    out.sinHttp = calls.length === antes;
    out.sinAgencia = (await buscar(base(pide, { dealer_code: undefined }))).critical_slot_lookup;
    out.agenciaEscrita = (await buscar(base('El pedal se va hasta el fondo, quiero cita en SYN-070 mañana a las 10:00', { dealer_code: undefined }))).critical_slot.dealer_code;
    out.errorApi = (await buscar(base(pide), 'fail')).critical_slot_lookup;
    await buscar(base(pide, { service_code: 'SRV-CORR-FRENOS' }));
    out.urlFrenos = calls[calls.length - 1];
    await buscar(base(pide, { service_code: 'SRV-CORR-OTRO' }));
    out.urlOtro = calls[calls.length - 1];
    out.sinBusqueda = responder(await buscar(base('El pedal se va hasta el fondo'))).data;
  }
  if (scenario === 'adapter') {
    // Con todos los datos: el horario pedido en el mensaje crítico se aparta en ese mismo turno.
    const st = {};
    tg(st, 'ACEPTO');
    tg(st, '5500000123 Mazda 3 2022, mi apellido es Prueba');
    tg(st, 'mi correo es ana.prueba@example.invalid, 45000 km, VIN JM1SYNH1PRUEBA001 en SYN-065');
    const t = await turno(st, 'El pedal se va hasta el fondo, quiero una cita mañana a las 12:00');
    out.completo = { slot: t.ev.effective_slot_id, label: t.ev.effective_slot_label, persist: t.ev.should_persist,
      critico: Boolean(t.ev.draft_payload && t.ev.draft_payload.is_safety_critical), servicio: t.ev.effective_service_code };
    // Faltan datos: no vuelve a pedir la fecha y hora, y el horario elegido se usa al completar los datos.
    const st2 = {};
    tg(st2, 'ACEPTO');
    tg(st2, '5500000123 Mazda 3 2022 en SYN-065');
    const t1 = await turno(st2, 'El pedal se va hasta el fondo, quiero una cita mañana a las 12:00');
    out.parcial = { slot: t1.ev.effective_slot_id, persist: t1.ev.should_persist, pideHorario: t1.ev.missing_fields_es.some((m) => m.includes('fecha y hora')),
      guardado: ses(st2).preferred_slot };
    const t2 = await turno(st2, 'mi apellido es Prueba, correo ana.prueba@example.invalid, 45000 km, VIN JM1SYNH1PRUEBA001');
    out.siguiente = { slot: t2.ev.effective_slot_id, persist: t2.ev.should_persist };
  }
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(shutil.which("node"), "Node.js no disponible")
class CriticoHorarioPedidoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.codes = json.dumps(_codes())
        cls.tomorrow = (datetime.now(ZoneInfo("America/Mexico_City")).date() + timedelta(days=1)).isoformat()

    def _run(self, scenario: str) -> dict:
        proc = subprocess.run(["node", "-e", DRIVER, self.codes, scenario, self.tomorrow],
                              capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        return json.loads(proc.stdout)

    def test_ruta_critica_pasa_por_la_busqueda(self) -> None:
        conns = json.loads(ORCH.read_text(encoding="utf-8"))["connections"]
        self.assertEqual(conns["Switch Guardia Previa"]["main"][2][0]["node"], "Buscar Horario Pedido Critico")
        self.assertEqual(conns["Buscar Horario Pedido Critico"]["main"][0][0]["node"], "Responder Escalamiento Critico")

    def test_busca_solo_el_horario_pedido(self) -> None:
        r = self._run("busqueda")
        self.assertEqual(r["encontrado"]["lookup"], "encontrado")
        self.assertEqual(r["encontrado"]["slot"], {"slot_id": SLOT_12, "slot_label": f"{self.tomorrow} 12:00–13:00",
                                                   "dealer_code": "SYN-065", "service_code": "SRV-CORR-DIAG"})
        self.assertIn(f"/branches/SYN-065/availability?date={self.tomorrow}&only_bookable=true&service_code=SRV-CORR-DIAG",
                      r["encontrado"]["url"])
        resp = r["respuesta"]
        self.assertTrue(resp["safety_alert"])
        self.assertEqual(resp["outcome"], "escalated_to_human")
        self.assertEqual(resp["data"]["extracted"]["slot_id"], SLOT_12)
        self.assertIn(f"Tomé el horario que pediste: {self.tomorrow} 12:00–13:00", resp["message_es"])
        self.assertIn("valorará tu caso con prioridad como solicitud correctiva", resp["message_es"])
        # Hora sin horario disponible: no se elige otro.
        self.assertEqual(r["noDisp"], "no_disponible")
        self.assertIn("no apartamos ningún otro", r["noDispResp"])
        # La hora del síntoma o «hace 2 horas» no son una cita pedida; ni siquiera se consulta la API.
        self.assertEqual(r["haceHoras"], "omitida")
        self.assertEqual(r["sintomaConHora"], "omitida")
        self.assertTrue(r["sinHttp"])
        self.assertEqual(r["sinAgencia"], "sin_agencia")
        self.assertEqual(r["agenciaEscrita"], "SYN-070")
        self.assertEqual(r["errorApi"], "error_api")
        self.assertIn("service_code=SRV-CORR-FRENOS", r["urlFrenos"])
        self.assertIn("service_code=SRV-CORR-DIAG", r["urlOtro"])
        self.assertNotIn("extracted", r["sinBusqueda"])
        self.assertEqual(r["sinBusqueda"]["critical_slot_lookup"], "omitida")

    def test_adapter_no_vuelve_a_pedir_el_horario(self) -> None:
        r = self._run("adapter")
        self.assertEqual(r["completo"], {"slot": SLOT_12, "label": f"{self.tomorrow} 12:00–13:00", "persist": True,
                                         "critico": True, "servicio": "SRV-CORR-DIAG"})
        self.assertEqual(r["parcial"]["slot"], SLOT_12)
        self.assertFalse(r["parcial"]["persist"])
        self.assertFalse(r["parcial"]["pideHorario"])
        self.assertEqual(r["parcial"]["guardado"], {"slot_id": SLOT_12, "label": f"{self.tomorrow} 12:00–13:00", "chosen_by_customer": True})
        self.assertEqual(r["siguiente"], {"slot": SLOT_12, "persist": True})


if __name__ == "__main__":
    unittest.main()
