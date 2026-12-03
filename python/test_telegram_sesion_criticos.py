"""Telegram: servicio recordado, teléfono de 10 dígitos, sesión que conserva apellido y horario, y casos
críticos registrados como solicitud correctiva prioritaria (2026-12-01).

Hallazgos de la prueba real por Telegram en DEV:
- Falla 2: el servicio pedido («alineación…») se perdía mientras la compuerta pedía datos.
- Falla 3: «5512345678» sin +52 no se reconocía como teléfono.
- Falla 4: el apellido y el horario solo valían en el mismo mensaje; el bot los pedía en bucle.
- Decisión del usuario: un síntoma crítico se registra como solicitud correctiva marcada como crítica
  para que un asesor la valore (requiere los mismos datos que una cita). Datos 100 % sintéticos.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import Response

from api.auth import ActorContext
from api.routers.requests import create_draft_request
from api.schemas import CreateDraftRequestPayload
from python.test_service_enablement import D065, fake_rest_get

ROOT = Path(__file__).resolve().parents[1]

# Las etiquetas de horario usan el día de «mañana» en America/Mexico_City: el Adapter valida que el horario
# sea del día pedido (2026-12-03), así que una fecha fija deja de coincidir con «mañana» al cambiar el día.
MANANA = (datetime.now(ZoneInfo("America/Mexico_City")).date() + timedelta(days=1)).isoformat()
ADAPTER = ROOT / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json"
ORCH = ROOT / "n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json"
MIGRATION = ROOT / "supabase/migrations/20261201003000_draft_safety_critical.sql"

SLOT = "dddddddd-2222-4222-8222-222222222065"


def _codes() -> dict[str, str]:
    adapter = {n["name"]: n for n in json.loads(ADAPTER.read_text(encoding="utf-8"))["nodes"]}
    orch = {n["name"]: n for n in json.loads(ORCH.read_text(encoding="utf-8"))["nodes"]}
    return {
        "norm": adapter["Normalizar Contrato Multicanal"]["parameters"]["jsCode"],
        "eval": adapter["Evaluar Persistencia"]["parameters"]["jsCode"],
        "fmt": adapter["Formatear Respuesta Canal"]["parameters"]["jsCode"],
        "guard": orch["Validar Contrato y Guardia Previa"]["parameters"]["jsCode"],
        "verify": orch["Verificar Servicio Solicitado"]["parameters"]["jsCode"],
    }


DRIVER = r"""
const codes = JSON.parse(process.argv[1]);
const scenario = process.argv[2];
function runNode(code, inputJson, staticStore = {}, refs = {}) {
  const $input = { first: () => ({ json: inputJson }) };
  const $getWorkflowStaticData = () => staticStore;
  const $ = (name) => ({ first: () => ({ json: refs[name] }), all: () => (refs[name] ? [{ json: refs[name] }] : []) });
  return new Function('$input', '$env', '$getWorkflowStaticData', '$', code)($input, {}, $getWorkflowStaticData, $)[0].json;
}
let n = 100;
const tg = (store, text) => runNode(codes.norm, {
  _from_telegram_webhook: true,
  body: { update_id: ++n, message: { message_id: n, date: Math.floor(Date.now() / 1000), chat: { id: 4242, type: 'private' }, from: { id: 4242, first_name: 'Ana' }, text } },
}, store);
const ses = (store) => store.telegramSessions['4242:4242'];
const out = {};

if (scenario === 'telefono') {
  const st = {};
  tg(st, 'ACEPTO');
  const a = tg(st, '5512345678 Mazda 3 2022');
  out.bare = a.customer_obj.phone || null;
  out.passes = !a.skip_orchestrator;
  const st2 = {}; tg(st2, 'ACEPTO');
  out.spaced = tg(st2, 'mi cel 55 1234 5678, tengo un CX-5 2021').customer_obj.phone || null;
  const st3 = {}; tg(st3, 'ACEPTO');
  const v = tg(st3, 'VIN 3MZBP00L7MM212728 Mazda 3 2022 50000 km para el 2026-12-02');
  out.vinNotPhone = v.customer_obj.phone || null;
  const st4 = {}; tg(st4, 'ACEPTO');
  out.withCountry = tg(st4, '+52 55 1234 5678 Mazda 2 2020').customer_obj.phone || null;
  const st5 = {}; tg(st5, 'ACEPTO');
  out.missingMsg = tg(st5, 'Mazda 3 2022').skip_response.body.message_es;
}

if (scenario === 'servicio') {
  const st = {};
  tg(st, 'ACEPTO');
  const gated = tg(st, 'Quiero agendar alineación y balanceo en SYN-065 para mañana');
  out.gatedSkip = gated.skip_orchestrator;
  out.remembered = ses(st).service_code;
  const ready = tg(st, '5512345678 Mazda 3 2022');
  out.payloadService = ready.orchestrator_payload.service_code || null;
  out.payloadDealer = ready.orchestrator_payload.dealer_code;
}

if (scenario === 'critico_compuerta') {
  const st = {};
  const r = tg(st, 'Se me fueron los frenos en la carretera');
  out.outcome = r.skip_response.body.outcome;
  out.msg = r.skip_response.body.message_es;
  out.case = ses(st).safety_case;
  out.service = ses(st).service_code;
  tg(st, 'ACEPTO');
  const ready = tg(st, '5512345678 Mazda 3 2022');
  out.readySafety = Boolean(ready.safety_case);
  out.readyService = ready.orchestrator_payload.service_code;
  const normal = {}; tg(normal, 'Quiero agendar revisión de frenos para el sábado');
  out.normalCase = ses(normal).safety_case;
}

if (scenario === 'sesion') {
  const st = {};
  tg(st, 'ACEPTO');
  tg(st, '5512345678 Mazda 3 2022');
  tg(st, 'mi correo es ana.prueba@example.invalid, 50000 km, VIN 3MZBP00L7MM212728');
  // Turno 1: elige horario; Gemini extrae el apellido pero el mensaje no lo trae.
  const n1 = tg(st, 'a las 10am por favor');
  const orch1 = { outcome: 'escalated_to_human', intent: 'preventive_maintenance', data: { extracted: { slot_id: '""" + SLOT + r"""', slot_label: '__MANANA__ 10:00', service_code: 'SRV-PREV-50K', dealer_code: 'SYN-065', customer: { last_name: 'Prueba' } } } };
  const e1 = runNode(codes.eval, orch1, st, { 'Normalizar Contrato Multicanal': n1 });
  out.t1Persist = e1.should_persist;
  out.t1Missing = e1.missing_fields_es;
  out.t1SlotSaved = ses(st).preferred_slot && ses(st).preferred_slot.slot_id;
  // Turno 2: da el apellido; el horario viene de la sesión.
  const n2 = tg(st, 'Prueba');
  out.t2PayloadSlot = n2.orchestrator_payload.preferred_slot && n2.orchestrator_payload.preferred_slot.slot_id;
  const orch2 = { outcome: 'ok', intent: 'preventive_maintenance', data: { extracted: { service_code: 'SRV-PREV-50K', customer: { last_name: 'Prueba' } } } };
  const e2 = runNode(codes.eval, orch2, st, { 'Normalizar Contrato Multicanal': n2 });
  out.t2Persist = e2.should_persist;
  out.t2Missing = e2.missing_fields_es;
  out.t2Draft = e2.draft_payload && { last: e2.draft_payload.customer.last_name, svc: e2.draft_payload.service_code, critical: Boolean(e2.draft_payload.is_safety_critical) };
  out.t2Slot = e2.effective_slot_id;
  out.lastSaved = ses(st).last_name;
}

if (scenario === 'critico_registro') {
  const st = {};
  tg(st, 'ACEPTO');
  tg(st, '5512345678 Mazda 3 2022, apellido es Prueba');
  tg(st, 'mi correo es ana.prueba@example.invalid, 50000 km, VIN 3MZBP00L7MM212728');
  // Turno crítico: la guardia del orquestador responde con safety_alert y sin datos extraídos.
  const nc = tg(st, 'Se me fueron los frenos en la carretera');
  const orchC = { outcome: 'escalated_to_human', intent: 'corrective_triage', safety_alert: true, message_es: 'Detectamos una posible señal crítica…', data: { safety_signals: ['frenos_perdidos'] } };
  const ec = runNode(codes.eval, orchC, st, { 'Normalizar Contrato Multicanal': nc });
  out.cPersist = ec.should_persist;
  out.cSafety = ec.is_safety_case;
  out.cPreventive = ec.is_preventive_flow;
  const fc = runNode(codes.fmt, {}, st, { 'Normalizar Contrato Multicanal': nc, 'Evaluar Persistencia': ec });
  out.cMsg = fc.body.message_es;
  out.cAlert = fc.body.safety_alert;
  // Turno siguiente sin palabras críticas: elige horario de diagnóstico.
  const n2 = tg(st, 'mañana a las 10');
  out.n2Service = n2.orchestrator_payload.service_code;
  const orch2 = { outcome: 'escalated_to_human', intent: 'corrective_triage', data: { extracted: { slot_id: '""" + SLOT + r"""', slot_label: '__MANANA__ 10:00', service_code: 'SRV-CORR-DIAG' } } };
  const e2 = runNode(codes.eval, orch2, st, { 'Normalizar Contrato Multicanal': n2 });
  out.e2Persist = e2.should_persist;
  out.e2Draft = e2.draft_payload && { critical: e2.draft_payload.is_safety_critical, svc: e2.draft_payload.service_code, msg: e2.draft_payload.message };
  out.e2Preventive = e2.is_preventive_flow;
  out.e2Ttl = e2.effective_ttl_minutes;
}

if (scenario === 'servicio_rechazado') {
  const st = {};
  tg(st, 'ACEPTO');
  tg(st, '5512345678 Mazda 3 2022');
  const n1 = tg(st, 'Quiero alineación en SYN-065');
  out.before = ses(st).service_code;
  const orch = { outcome: 'clarification_required', intent: 'corrective_triage', data: { extracted: { dealer_code: 'SYN-065', service_code: null }, service_not_enabled: { service_code: 'SRV-CORR-ALIN' } } };
  runNode(codes.eval, orch, st, { 'Normalizar Contrato Multicanal': n1 });
  out.after = ses(st).service_code;
}

if (scenario === 'sincronia') {
  const msgs = JSON.parse(process.argv[3]);
  out.items = msgs.map((m) => {
    const g = runNode(codes.guard, { correlation_id: 'c', idempotency_key: 'web:s:m', channel: 'web', message: m, customer: { first_name: 'Ana' } });
    const st = {};
    tg(st, m);
    return { m, guard: g.has_safety_critical, adapter: Boolean(ses(st).safety_case) };
  });
}

if (scenario === 'contrato') {
  const ok = runNode(codes.guard, { correlation_id: 'corr_test_1234', idempotency_key: 'web:sess1:msg2', channel: 'web', message: 'hola', service_code: 'SRV-CORR-ALIN', customer: { first_name: 'Ana' } });
  const bad = runNode(codes.guard, { correlation_id: 'corr_test_1234', idempotency_key: 'web:sess1:msg2', channel: 'web', message: 'hola', service_code: 'drop table', customer: { first_name: 'Ana' } });
  out.ok = ok.gate_route; out.bad = bad.gate_route; out.badErrors = bad.validation_errors;
}

console.log(JSON.stringify(out));
"""
DRIVER = DRIVER.replace("__MANANA__", MANANA)


@unittest.skipUnless(shutil.which("node"), "Node.js no disponible")
class TelegramSesionCriticosTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.codes = json.dumps(_codes())

    def _run(self, scenario: str, *extra: str) -> dict:
        proc = subprocess.run(["node", "-e", DRIVER, self.codes, scenario, *extra],
                              capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        return json.loads(proc.stdout)

    def test_falla3_telefono_de_10_digitos(self) -> None:
        r = self._run("telefono")
        self.assertEqual(r["bare"], "+525512345678")
        self.assertTrue(r["passes"], "con teléfono y modelo debe pasar al orquestador")
        self.assertEqual(r["spaced"], "+525512345678")
        self.assertIsNone(r["vinNotPhone"], "ni VIN, ni fecha, ni kilometraje cuentan como teléfono")
        self.assertEqual(r["withCountry"], "+525512345678")
        self.assertIn("10 dígitos", r["missingMsg"])

    def test_falla2_servicio_recordado_mientras_se_piden_datos(self) -> None:
        r = self._run("servicio")
        self.assertTrue(r["gatedSkip"])
        self.assertEqual(r["remembered"], "SRV-CORR-ALIN")
        self.assertEqual(r["payloadService"], "SRV-CORR-ALIN")
        self.assertEqual(r["payloadDealer"], "SYN-065")

    def test_falla4_apellido_y_horario_se_conservan_entre_turnos(self) -> None:
        r = self._run("sesion")
        self.assertFalse(r["t1Persist"])
        self.assertIn("tu apellido", r["t1Missing"])
        self.assertEqual(r["t1SlotSaved"], SLOT)
        self.assertEqual(r["t2PayloadSlot"], SLOT)
        self.assertTrue(r["t2Persist"], r["t2Missing"])
        self.assertEqual(r["t2Slot"], SLOT)
        self.assertEqual(r["t2Draft"], {"last": "Prueba", "svc": "SRV-PREV-50K", "critical": False})
        self.assertEqual(r["lastSaved"], "Prueba")

    def test_critico_en_la_compuerta_avisa_y_se_recuerda(self) -> None:
        r = self._run("critico_compuerta")
        self.assertEqual(r["outcome"], "privacy_consent_required")
        self.assertTrue(r["msg"].startswith("Por seguridad, no conduzcas el vehículo"))
        self.assertIn("frenos_perdidos", r["case"]["signals"])
        self.assertEqual(r["service"], "SRV-CORR-DIAG")
        self.assertTrue(r["readySafety"])
        self.assertEqual(r["readyService"], "SRV-CORR-DIAG")
        self.assertIsNone(r["normalCase"], "«revisión de frenos» no es un caso crítico")

    def test_critico_se_registra_como_correctivo_prioritario(self) -> None:
        r = self._run("critico_registro")
        self.assertFalse(r["cPersist"], "sin horario aún no hay solicitud")
        self.assertTrue(r["cSafety"])
        self.assertFalse(r["cPreventive"])
        self.assertTrue(r["cAlert"])
        self.assertIn("Para registrar tu caso como solicitud prioritaria necesito", r["cMsg"])
        self.assertIn("elegir la fecha y hora exacta de tu cita", r["cMsg"])
        self.assertEqual(r["n2Service"], "SRV-CORR-DIAG")
        self.assertTrue(r["e2Persist"])
        self.assertTrue(r["e2Draft"]["critical"])
        self.assertEqual(r["e2Draft"]["svc"], "SRV-CORR-DIAG")
        self.assertTrue(r["e2Draft"]["msg"].startswith("[Alerta crítica de seguridad] Se me fueron los frenos"))
        self.assertFalse(r["e2Preventive"])
        self.assertEqual(r["e2Ttl"], 15)

    def test_servicio_rechazado_se_borra_de_la_sesion(self) -> None:
        r = self._run("servicio_rechazado")
        self.assertEqual(r["before"], "SRV-CORR-ALIN")
        self.assertIsNone(r["after"])

    def test_adapter_y_orquestador_coinciden_en_sintomas_criticos(self) -> None:
        from python.test_alerta_seguridad_variantes import CRITICOS, NO_CRITICOS

        r = self._run("sincronia", json.dumps(CRITICOS + NO_CRITICOS, ensure_ascii=False))
        for item in r["items"]:
            with self.subTest(mensaje=item["m"]):
                self.assertEqual(item["guard"], item["adapter"])
        self.assertTrue(all(i["adapter"] for i in r["items"][: len(CRITICOS)]))

    def test_contrato_del_orquestador_acepta_service_code_valido(self) -> None:
        r = self._run("contrato")
        self.assertEqual(r["ok"], "continue")
        self.assertEqual(r["bad"], "invalid")
        self.assertEqual(r["badErrors"], ["service_code invalido."])

    def test_mismos_servicios_en_adapter_y_verificacion(self) -> None:
        codes = json.loads(self.codes)
        for code in ("SRV-CORR-ALIN", "SRV-CORR-AC", "SRV-CORR-FRENOS"):
            self.assertIn(f"code: '{code}'", codes["norm"])
            self.assertIn(f"code: '{code}'", codes["verify"])


class AgenteTextoServicioTest(unittest.TestCase):
    def test_agente_recibe_servicio_solicitado(self) -> None:
        nodes = {n["name"]: n for n in json.loads(ORCH.read_text(encoding="utf-8"))["nodes"]}
        agent = nodes["Mazda Posventa AI Agent"]["parameters"]
        self.assertIn("' | Servicio solicitado: ' + $json.payload.service_code", agent["text"])
        self.assertIn("SERVICIO SOLICITADO:", agent["options"]["systemMessage"])
        self.assertIn("valorará tu caso con prioridad como solicitud correctiva",
                      nodes["Responder Escalamiento Critico"]["parameters"]["responseBody"])


class BorradorCriticoApiTest(unittest.IsolatedAsyncioTestCase):
    async def _draft(self, critical: bool):
        gateway = SimpleNamespace(
            rest_get=AsyncMock(side_effect=fake_rest_get(True)),
            rpc=AsyncMock(return_value={"request_id": "eeeeeeee-1111-4111-8111-111111111066", "request_number": "REQ-DRF-CRIT",
                                        "status": "draft", "dealer_id": D065["id"], "idempotent_replay": False}),
        )
        body = CreateDraftRequestPayload(
            idempotency_key="synthetic-critico-065", dealer_code="SYN-065", channel="telegram",
            privacy_notice_accepted=True, privacy_notice_version="v2.5-syn", service_code="SRV-CORR-ALIN",
            message="[Alerta crítica de seguridad] Se me fueron los frenos", is_safety_critical=critical,
            customer={"first_name": "Ana", "last_name": "Prueba", "phone": "+12025550166",
                      "email": "ana.prueba@example.invalid"},
            vehicle={"model": "Mazda 3", "model_year": 2021, "odometer_km": 30000, "vin_demo": "SYNDEV20261201066"},
        )
        with patch("api.routers.requests.resolve_branch", AsyncMock(return_value=D065)):
            await create_draft_request(body, Response(), ActorContext("service"), gateway)
        call = next(c for c in gateway.rpc.await_args_list if c.args[0] == "create_draft_service_request")
        return call.kwargs["payload"]["p_payload"]

    async def test_bandera_critica_llega_a_la_rpc(self) -> None:
        self.assertIs((await self._draft(True))["is_safety_critical"], True)

    async def test_sin_bandera_no_cambia_el_payload(self) -> None:
        self.assertNotIn("is_safety_critical", await self._draft(False))

    def test_migracion_inserta_la_bandera_y_exige_correctivo(self) -> None:
        sql = MIGRATION.read_text(encoding="utf-8")
        self.assertIn("v_is_safety := coalesce((p_payload->>'is_safety_critical')::boolean, false);", sql)
        self.assertIn("SAFETY_REQUIRES_CORRECTIVE", sql)
        self.assertIn("customer_description, is_safety_critical, idempotency_key", sql)
        self.assertTrue((ROOT / "supabase/maintenance/rollback_030_draft_safety_critical.sql").is_file())


if __name__ == "__main__":
    unittest.main()
