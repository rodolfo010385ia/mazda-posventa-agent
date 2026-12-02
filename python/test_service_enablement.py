"""Servicio ↔ agencia y respuesta sin «escalado» falso (hallazgos de la Consola de auditoría).

Caso real en DEV: SRV-CORR-ALIN está deshabilitado en SYN-065, Gemini lo ofreció y el borrador
falló con 409 AVAILABILITY_CONFLICT («Servicio no habilitado en la sucursal»); el Adapter respondió
outcome=escalated_to_human sin folio ni alerta de seguridad. Datos 100 % sintéticos.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from api.auth import ActorContext, get_gateway
from api.routers.availability import router as availability_router
from api.routers.requests import create_draft_request
from api.schemas import CreateDraftRequestPayload
from api.supabase_client import SupabaseAPIError, map_postgrest_error

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json"
ORCH = ROOT / "n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json"

D065 = {"id": "bbbbbbbb-1111-4111-8111-111111111065", "code": "SYN-065", "name": "Concesionaria ficticia 065",
        "state": "Querétaro", "city": "San Juan del Río", "timezone": "America/Mexico_City", "is_active": True}
ALIN = {"id": "cccccccc-1111-4111-8111-11111111a11e", "code": "SRV-CORR-ALIN", "name": "Alineación y balanceo",
        "service_category": "corrective", "is_active": True}


def fake_rest_get(enabled: bool, existing: list | None = None):
    """Simula PostgREST por tabla: catálogo, habilitación por agencia y alternativas."""

    async def rest_get(table, params=None):
        p = dict(params) if isinstance(params, list) else dict(params or {})
        if table == "service_requests":
            return existing or []
        if table == "services":
            return [ALIN]
        if table == "dealer_services":
            if p.get("service_id") and p.get("dealer_id"):
                return [{"is_active": enabled}]
            if p.get("service_id"):
                return [
                    {"dealer_id": D065["id"], "dealers": {**D065}},
                    {"dealer_id": "x-019", "dealers": {"code": "SYN-019", "name": "Concesionaria ficticia 019",
                                                       "city": "Monterrey", "state": "Nuevo León", "is_active": True}},
                    {"dealer_id": "x-064", "dealers": {"code": "SYN-064", "name": "Concesionaria ficticia 064",
                                                       "city": "Querétaro", "state": "Querétaro", "is_active": True}},
                    {"dealer_id": "x-099", "dealers": {"code": "SYN-099", "name": "Inactiva", "city": "X",
                                                       "state": "Querétaro", "is_active": False}},
                ]
            return [
                {"service_id": "s1", "services": {"code": "SRV-CORR-DIAG", "name": "Diagnóstico general",
                                                  "service_category": "corrective", "is_active": True}},
                {"service_id": "s2", "services": {"code": "SRV-PREV-10K", "name": "Servicio 10,000 km",
                                                  "service_category": "preventive", "is_active": True}},
            ]
        if table == "v_branch_availability":
            start = datetime.now(timezone.utc) + timedelta(days=1)
            return [{
                "slot_id": "dddddddd-1111-4111-8111-111111111065", "dealer_id": D065["id"], "dealer_code": "SYN-065",
                "dealer_name": D065["name"], "dealer_timezone": D065["timezone"], "service_type": "corrective",
                "service_id": None, "service_code": None, "service_name": None,
                "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=1)).isoformat(),
                "local_date": start.date().isoformat(), "local_starts_at": "09:00:00", "local_ends_at": "10:00:00",
                "capacity": 2, "reserved_count": 0, "held_count": 0, "available_capacity": 2,
                "slot_is_active": True, "exception_is_closed": False, "exception_reason": None, "is_bookable": True,
            }]
        raise AssertionError("tabla inesperada " + table)

    return rest_get


def draft_body(service_code="SRV-CORR-ALIN"):
    return CreateDraftRequestPayload(
        idempotency_key="synthetic-alin-065", dealer_code="SYN-065", channel="telegram",
        privacy_notice_accepted=True, privacy_notice_version="v2.5-syn", service_code=service_code,
        customer={"first_name": "Ana", "last_name": "Prueba", "phone": "+12025550165",
                  "email": "ana.prueba@example.invalid"},
        vehicle={"model": "Mazda 3", "model_year": 2021, "odometer_km": 30000, "vin_demo": "SYNDEV20261201065"},
    )


class MapeoErrorRpcTests(unittest.TestCase):
    def _map(self, message):
        return map_postgrest_error(httpx.Response(400, json={"code": "P0001", "message": message}))

    def test_servicio_no_habilitado_tiene_codigo_propio(self):
        err = self._map("Servicio no habilitado en la sucursal")
        self.assertEqual(err.status_code, 409)
        self.assertEqual(err.detail["error_code"], "SERVICE_NOT_ENABLED")

    def test_conflictos_de_horario_conservan_availability_conflict(self):
        for msg in ("Capacidad agotada para el horario", "El servicio solicitado no está habilitado o no coincide con la categoría del horario en esta sucursal"):
            with self.subTest(msg=msg):
                self.assertEqual(self._map(msg).detail["error_code"], "AVAILABILITY_CONFLICT")


class DraftServicioHabilitadoTests(unittest.IsolatedAsyncioTestCase):
    async def _call(self, enabled, existing=None):
        gateway = SimpleNamespace(rest_get=AsyncMock(side_effect=fake_rest_get(enabled, existing)),
                                  rpc=AsyncMock(return_value={"request_id": "eeeeeeee-1111-4111-8111-111111111065",
                                                              "request_number": "REQ-DRF-SYN065", "status": "draft", "dealer_id": D065["id"],
                                                              "idempotent_replay": bool(existing)}))
        with patch("api.routers.requests.resolve_branch", AsyncMock(return_value=D065)):
            result = await create_draft_request(draft_body(), Response(), ActorContext("service"), gateway)
        return gateway, result

    async def test_servicio_deshabilitado_responde_409_con_alternativas_sin_rpc(self):
        with self.assertRaises(SupabaseAPIError) as ctx:
            await self._call(enabled=False)
        detail = ctx.exception.detail
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(detail["error_code"], "SERVICE_NOT_ENABLED")
        msg = detail["message"]
        self.assertIn("Alineación y balanceo no está habilitado en Concesionaria ficticia 065", msg)
        # Misma entidad primero; nunca claves internas SYN-* en el texto para el cliente.
        self.assertLess(msg.index("ficticia 064"), msg.index("ficticia 019"))
        self.assertIn("Diagnóstico general", msg)
        self.assertNotIn("SYN-", msg)
        self.assertNotIn("Inactiva", msg)
        alt = json.loads(detail["detail"])
        self.assertEqual([b["dealer_code"] for b in alt["other_branches"]], ["SYN-064", "SYN-019"])
        self.assertEqual([s["service_code"] for s in alt["same_branch_services"]], ["SRV-CORR-DIAG"])

    async def test_servicio_deshabilitado_no_consulta_vin_ni_crea_borrador(self):
        gateway = SimpleNamespace(rest_get=AsyncMock(side_effect=fake_rest_get(False)), rpc=AsyncMock())
        with patch("api.routers.requests.resolve_branch", AsyncMock(return_value=D065)):
            with self.assertRaises(SupabaseAPIError):
                await create_draft_request(draft_body(), Response(), ActorContext("service"), gateway)
        gateway.rpc.assert_not_awaited()

    async def test_servicio_habilitado_llega_a_la_rpc(self):
        gateway, result = await self._call(enabled=True)
        names = [c.args[0] for c in gateway.rpc.await_args_list]
        self.assertEqual(names, ["check_active_booking_by_vin", "create_draft_service_request"])

    async def test_replay_de_folio_existente_no_se_revalida(self):
        gateway, result = await self._call(enabled=False, existing=[{"id": "eeeeeeee-1111-4111-8111-111111111065"}])
        tables = [c.args[0] for c in gateway.rest_get.await_args_list]
        self.assertNotIn("dealer_services", tables)
        self.assertEqual(result.request_number, "REQ-DRF-SYN065")


class DisponibilidadServicioTests(unittest.TestCase):
    def _get(self, enabled, query):
        gateway = SimpleNamespace(rest_get=AsyncMock(side_effect=fake_rest_get(enabled)))
        app = FastAPI()
        app.include_router(availability_router, prefix="/api/v1")
        app.dependency_overrides[get_gateway] = lambda: gateway
        with patch("api.routers.availability.resolve_branch", AsyncMock(return_value=D065)):
            with TestClient(app) as client:
                return client.get("/api/v1/branches/SYN-065/availability" + query)

    def test_servicio_deshabilitado_no_ofrece_horarios_y_explica(self):
        res = self._get(False, "?date=2026-12-02&only_bookable=true&service_code=SRV-CORR-ALIN")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertFalse(body["service_enabled"])
        self.assertEqual(body["total_slots"], 0)
        self.assertIn("no está habilitado", body["service_notice_es"])
        self.assertEqual(body["service_alternatives"]["other_branches"][0]["dealer_code"], "SYN-064")

    def test_servicio_habilitado_lista_horarios(self):
        body = self._get(True, "?date=2026-12-02&only_bookable=true&service_code=SRV-CORR-ALIN").json()
        self.assertTrue(body["service_enabled"])
        self.assertEqual(body["total_slots"], 1)
        self.assertIsNone(body["service_notice_es"])

    def test_sin_servicio_no_informa_habilitacion(self):
        body = self._get(True, "?date=2026-12-02&only_bookable=true&service_type=corrective").json()
        self.assertIsNone(body["service_enabled"])
        self.assertEqual(body["total_slots"], 1)


DRIVER = r"""
const nodes = JSON.parse(process.argv[1]);
function run(code, input, refs, store) {
  const $ = (name) => {
    if (!(name in refs)) throw new Error('Nodo no ejecutado: ' + name);
    return { first: () => ({ json: refs[name] }), all: () => [{ json: refs[name] }] };
  };
  const fn = new Function('$input', '$getWorkflowStaticData', '$', '$execution', code);
  return fn({ first: () => ({ json: input }) }, () => store, $, { id: '1' })[0].json;
}
const tgNorm = { normalized: { channel: 'telegram', tg_session_key: 'tg:650', session_id: 'tg_650', chat_id: 650,
  correlation_id: 'corr_syn', idempotency_key: 'idem_syn' } };
const corrective = { outcome: 'escalated_to_human', intent: 'corrective_triage', source: 'ia_agent_tools', safety_alert: false,
  internal_status: 'pending_parts_verification', visible_status_es: 'Pendiente de verificar refacciones',
  requires_human_approval: true, message_es: 'Con gusto agendo tu alineación para mañana a las 09:00.' };
const evalBase = { should_persist: true, orch: corrective, is_preventive_flow: false, missing_fields_es: [],
  extracted_context: null, effective_dealer_code: 'SYN-065' };
const draftErr = (code, message) => ({ error: { message: '409 - ' + JSON.stringify(JSON.stringify({ error_code: code, message, detail: null })) } });
const out = {};

const store1 = { telegramSessions: { 'tg:650': { service_code: 'SRV-CORR-ALIN', dealer_code: 'SYN-065' } } };
const notEnabled = draftErr('SERVICE_NOT_ENABLED', 'Alineación y balanceo no está habilitado en Concesionaria ficticia 065 (San Juan del Río, Querétaro), por eso no podemos apartar ese horario. Puedes agendarlo en otra agencia que sí lo ofrece: Concesionaria ficticia 064 (Querétaro, Querétaro).');
out.notEnabled = run(nodes.fmt, notEnabled, { 'Normalizar Contrato Multicanal': tgNorm, 'Evaluar Persistencia': evalBase,
  'Llamar FastAPI Draft V2.7': notEnabled }, store1).body;
out.sessionService = store1.telegramSessions['tg:650'].service_code;

const vinErr = draftErr('VIN_ACTIVE_BOOKING', 'El vehículo con VIN SYNDEV20261201065 ya tiene una cita o apartado activo (folio REQ-DRF-SYN065 en Concesionaria ficticia 065). Si necesitas cambiar el horario, solicita reagendar con tu folio.');
out.vin = run(nodes.fmt, vinErr, { 'Normalizar Contrato Multicanal': tgNorm, 'Evaluar Persistencia': evalBase,
  'Llamar FastAPI Draft V2.7': vinErr }, {}).body;

// Turno informativo correctivo (aún faltan datos): sin folio no es «escalado».
out.info = run(nodes.fmt, {}, { 'Normalizar Contrato Multicanal': tgNorm,
  'Evaluar Persistencia': { ...evalBase, should_persist: false, missing_fields_es: ['el VIN real de 17 caracteres'],
    orch: { ...corrective, message_es: 'Tenemos disponibilidad para diagnóstico mañana de 09:00 a 18:00. ¿Qué horario prefieres?' } } }, {}).body;

// Alerta de seguridad: se conserva el escalamiento y la orientación aunque falle el registro.
const safetyOrch = { ...corrective, safety_alert: true, message_es: 'Por seguridad no circules; comunícate de inmediato con asistencia vial.' };
out.safety = run(nodes.fmt, vinErr, { 'Normalizar Contrato Multicanal': tgNorm,
  'Evaluar Persistencia': { ...evalBase, orch: safetyOrch }, 'Llamar FastAPI Draft V2.7': vinErr }, {}).body;

// Con folio persistido, la revisión del asesor sí es un escalamiento real.
const draftOk = { request_id: 'eeeeeeee-1111-4111-8111-111111111065', request_number: 'REQ-DRF-SYN065', status: 'draft' };
out.persisted = run(nodes.fmt, draftOk, { 'Normalizar Contrato Multicanal': tgNorm, 'Evaluar Persistencia': evalBase,
  'Llamar FastAPI Draft V2.7': draftOk }, {}).body;

// Consulta rápida de disponibilidad con servicio deshabilitado.
out.disp = run(nodes.disp, { service_enabled: false, total_slots: 0, slots: [],
  service_notice_es: 'Alineación y balanceo no está habilitado en Concesionaria ficticia 065.',
  service_alternatives: { other_branches: [{ dealer_code: 'SYN-064' }], same_branch_services: [] } },
  { 'Normalizar Contrato Multicanal': { ...tgNorm, availability_query: { dealer_code: 'SYN-065', date: '2026-12-02' } } }, {}).body;
// Misma hora con espacio preventivo y correctivo: se agrupa por modalidad (DEV #309).
const slot = (type, h) => ({ service_type: type, local_starts_at: h + ':00:00', local_ends_at: (Number(h) + 1) + ':00:00', available_capacity: 1 });
out.dispMixed = run(nodes.disp, { service_enabled: null, slots: [slot('preventive', '09'), slot('corrective', '09'), slot('preventive', '10'), slot('corrective', '10')] },
  { 'Normalizar Contrato Multicanal': { ...tgNorm, availability_query: { dealer_code: 'SYN-064', date: '2026-12-02' } } }, {}).body;
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js no disponible")
class AdapterSinEscalamientoFalsoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workflow = json.loads(ADAPTER.read_text(encoding="utf-8"))
        code = {n["name"]: n["parameters"].get("jsCode") for n in workflow["nodes"]}
        nodes = {"fmt": code["Formatear Respuesta Canal"], "disp": code["Formatear Disponibilidad Canal"]}
        result = subprocess.run(["node", "-e", DRIVER, json.dumps(nodes)], capture_output=True, text=True, timeout=30)
        if result.returncode != 0:
            raise AssertionError(result.stderr)
        cls.out = json.loads(result.stdout)

    def test_servicio_no_habilitado_explica_causa_y_alternativa(self):
        body = self.out["notEnabled"]
        self.assertEqual(body["outcome"], "service_not_enabled")
        self.assertEqual(body["error_code"], "SERVICE_NOT_ENABLED")
        self.assertIsNone(body["request_id"])
        self.assertFalse(body["requires_human_approval"])
        self.assertEqual(body["internal_status"], "draft")
        self.assertEqual(body["visible_status_es"], "Solicitud no registrada")
        self.assertTrue(body["message_es"].startswith("Tu solicitud no se registró."))
        self.assertIn("otra agencia que sí lo ofrece", body["message_es"])
        self.assertNotIn("asesor", body["message_es"].lower())

    def test_servicio_rechazado_se_borra_de_la_sesion(self):
        self.assertIsNone(self.out["sessionService"])

    def test_otro_rechazo_del_borrador_no_es_escalado(self):
        body = self.out["vin"]
        self.assertEqual(body["outcome"], "draft_rejected")
        self.assertEqual(body["error_code"], "VIN_ACTIVE_BOOKING")
        self.assertIn("reagendar", body["message_es"])
        self.assertFalse(body["requires_human_approval"])

    def test_turno_informativo_sin_folio_no_es_escalado(self):
        body = self.out["info"]
        self.assertEqual(body["outcome"], "clarification_required")
        self.assertFalse(body["requires_human_approval"])
        self.assertEqual(body["internal_status"], "draft")
        self.assertIsNone(body["error_code"])

    def test_alerta_de_seguridad_conserva_escalamiento(self):
        body = self.out["safety"]
        self.assertEqual(body["outcome"], "escalated_to_human")
        self.assertTrue(body["safety_alert"])
        self.assertTrue(body["message_es"].startswith("Por seguridad no circules"))
        self.assertIn("No pudimos completar el registro", body["message_es"])

    def test_folio_real_conserva_escalamiento_a_asesor(self):
        body = self.out["persisted"]
        self.assertEqual(body["outcome"], "escalated_to_human")
        self.assertEqual(body["request_number"], "REQ-DRF-SYN065")
        self.assertTrue(body["requires_human_approval"])

    def test_disponibilidad_rapida_informa_servicio_no_habilitado(self):
        body = self.out["disp"]
        self.assertEqual(body["outcome"], "service_not_enabled")
        self.assertEqual(body["slots"], [])
        self.assertIn("no está habilitado", body["message_es"])
        self.assertEqual(body["service_alternatives"]["other_branches"][0]["dealer_code"], "SYN-064")

    def test_disponibilidad_rapida_distingue_modalidad(self):
        body = self.out["dispMixed"]
        self.assertEqual(body["outcome"], "availability_listed")
        lines = body["message_es"].split("\n")
        self.assertEqual(lines[1], "Preventivo: 09:00–10:00 (cupo 1), 10:00–11:00 (cupo 1)")
        self.assertEqual(lines[2], "Correctivo: 09:00–10:00 (cupo 1), 10:00–11:00 (cupo 1)")


class OrquestadorValidaServicioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nodes = {n["name"]: n for n in json.loads(ORCH.read_text(encoding="utf-8"))["nodes"]}

    def test_herramienta_de_horarios_exige_service_code_y_respeta_service_enabled(self):
        params = self.nodes["Consultar Horarios Disponibles"]["parameters"]
        self.assertIn("service_enabled=false", params["toolDescription"])
        self.assertIn("service_alternatives", params["toolDescription"])
        self.assertIn("&service_code=", params["url"])
        self.assertIn("obligatorio si ya se eligió", params["url"])

    def test_prompt_prohibe_ofrecer_servicio_no_habilitado(self):
        prompt = self.nodes["Mazda Posventa AI Agent"]["parameters"]["options"]["systemMessage"]
        self.assertIn("12. SERVICIO HABILITADO POR AGENCIA", prompt)
        self.assertTrue(prompt.rstrip().endswith('parser." }}'))

    def test_workflows_sin_credenciales_exportadas(self):
        for path in (ORCH, ADAPTER):
            wf = json.loads(path.read_text(encoding="utf-8"))
            for n in wf["nodes"]:
                self.assertNotIn("credentials", n, f"{path.name}:{n['name']}")


if __name__ == "__main__":
    unittest.main()
