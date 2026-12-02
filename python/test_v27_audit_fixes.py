"""Pruebas deterministas para las correcciones de auditoría V2.7 (Web, Panel y Telegram)."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from scripts.register_telegram_webhook import build_webhook_params

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_PATH = REPO_ROOT / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json"
MAIN_JS_PATH = REPO_ROOT / "frontend/js/main.js"
CHAT_JS_PATH = REPO_ROOT / "frontend/js/chat.js"


def _load_workflow() -> dict:
    return json.loads(WORKFLOW_PATH.read_text(encoding="utf-8"))


def _node_by_name(wf: dict, name: str) -> dict:
    for node in wf["nodes"]:
        if node.get("name") == name:
            return node
    raise AssertionError(f"No se encontró el nodo {name!r}")


class TestV27AuditFixes(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Se requiere Node.js para ejecutar jsCode")
    def test_bridge_requires_nonblank_surname_before_fastapi(self) -> None:
        path = REPO_ROOT / "n8n/workflows/mazda-posventa-availability-bridge-dev-sanitized.json"
        workflow = json.loads(path.read_text())
        code = _node_by_name(workflow, "Validar Payload Draft")["parameters"]["jsCode"]
        driver = r"""
const code = %s;
const run = (customer) => new Function('$input', code)({
  first: () => ({ json: { body: {
    idempotency_key: 'surname-test-001', dealer_code: 'SYN-064',
    privacy_notice_accepted: true,
    customer: { first_name: 'Cliente Sintético', phone: '+12025550164', ...customer },
    vehicle: { model: 'Mazda 3' }
  } } })
})[0].json;
for (const customer of [{}, { last_name: null }, { last_name: '' }, { last_name: '  ' }]) {
  const result = run(customer);
  if (result.valid || result.http_status !== 422 || result.payload !== null) {
    throw new Error('Debe rechazar apellido ausente o vacío antes de FastAPI');
  }
}
const valid = run({ last_name: ' Prueba ' });
if (!valid.valid || valid.payload.customer.last_name !== 'Prueba') {
  throw new Error('Debe aceptar y normalizar apellido proporcionado');
}
""" % json.dumps(code)
        proc = subprocess.run(["node", "-e", driver], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)

    def test_register_telegram_webhook_requires_and_sends_secret_token(self) -> None:
        with self.assertRaises(ValueError):
            build_webhook_params("http://inseguro.local", "/webhook/tg", "token_muy_largo_123456")
        with self.assertRaises(ValueError):
            build_webhook_params("https://n8n.posventa-demo.ts.net", "/webhook/tg", "corto")
        with self.assertRaises(ValueError):
            build_webhook_params("https://n8n.posventa-demo.ts.net", "/webhook/tg", "token con espacios no valido!")
        with self.assertRaises(ValueError):
            build_webhook_params("https://n8n.posventa-demo.ts.net", "/webhook/tg", "a" * 257)

        # Host sintético que no es dominio reservado: el script ahora rechaza .example/.invalid/.test.
        params = build_webhook_params("https://n8n.posventa-demo.ts.net/", "/webhook/v1/mazda-posventa/telegram-adapter", "secreto_sintetico_123456")
        self.assertEqual(params["url"], "https://n8n.posventa-demo.ts.net/webhook/v1/mazda-posventa/telegram-adapter")
        self.assertEqual(params["secret_token"], "secreto_sintetico_123456")

    def test_panel_uses_pending_confirmation_outcome(self) -> None:
        text = MAIN_JS_PATH.read_text(encoding="utf-8")
        self.assertIn("result.outcome === 'pending_confirmation'", text)
        self.assertNotIn("authorized_for_booking", text)

    def test_web_chat_preserves_existing_request_and_hold(self) -> None:
        text = CHAT_JS_PATH.read_text(encoding="utf-8")
        self.assertIn("payload.existing_request_id = state.lastRequestId", text)
        self.assertIn("payload.existing_hold =", text)
        self.assertIn("hasExistingHold", text)

    def test_multichannel_workflow_structure_and_security(self) -> None:
        wf = _load_workflow()
        self.assertFalse(wf.get("active", True))
        node_types = {node.get("type") for node in wf["nodes"]}
        self.assertNotIn("n8n-nodes-base.telegramTrigger", node_types)
        tg_webhooks = [n for n in wf["nodes"] if n.get("type") == "n8n-nodes-base.webhook" and "telegram" in n.get("name", "").lower()]
        self.assertEqual(len(tg_webhooks), 1)

        norm_js = _node_by_name(wf, "Normalizar Contrato Multicanal")["parameters"]["jsCode"]
        eval_js = _node_by_name(wf, "Evaluar Persistencia")["parameters"]["jsCode"]
        self.assertNotIn("qa_context", norm_js)
        self.assertNotIn("privacy_notice_accepted: true", eval_js)
        self.assertIn("privacy_notice_accepted: hasVerifiedConsent", eval_js)

        conns = wf["connections"]
        tg_next = [c["node"] for c in conns["Webhook Telegram Adapter DEV"]["main"][0]]
        self.assertEqual(tg_next, ["Validar Secret Token Telegram"])

    @unittest.skipUnless(shutil.which("node"), "Se requiere Node.js para ejecutar jsCode del workflow")
    def test_workflow_js_nodes_enforce_secret_consent_and_single_web_draft(self) -> None:
        wf = _load_workflow()
        auth_js = _node_by_name(wf, "Validar Secret Token Telegram")["parameters"]["jsCode"]
        norm_js = _node_by_name(wf, "Normalizar Contrato Multicanal")["parameters"]["jsCode"]
        eval_js = _node_by_name(wf, "Evaluar Persistencia")["parameters"]["jsCode"]
        fmt_js = _node_by_name(wf, "Formatear Respuesta Canal")["parameters"]["jsCode"]

        driver = r"""
const authCode = %s;
const normCode = %s;
const evalCode = %s;
const fmtCode = %s;

function runNode(code, inputJson, env = {}, staticStore = {}, refs = {}) {
  const $input = { first: () => ({ json: inputJson }) };
  const $env = env;
  const $getWorkflowStaticData = () => staticStore;
  const $ = (name) => ({ first: () => ({ json: refs[name] }) });
  const fn = new Function('$input', '$env', '$getWorkflowStaticData', '$', code);
  return fn($input, $env, $getWorkflowStaticData, $)[0].json;
}

// 1. Secret token fail-closed y válido
const unauth = runNode(authCode, { headers: {}, body: { update_id: 1 } }, { TELEGRAM_WEBHOOK_SECRET_TOKEN: 'secreto_sintetico_123456' });
if (unauth._telegram_authorized !== false) throw new Error('Debió rechazar header vacío');
const authOk = runNode(authCode, { headers: { 'X-Telegram-Bot-Api-Secret-Token': 'secreto_sintetico_123456' }, body: { update_id: 1 } }, { TELEGRAM_WEBHOOK_SECRET_TOKEN: 'secreto_sintetico_123456' });
if (authOk._telegram_authorized !== true) throw new Error('Debió aceptar secret_token válido');

// 2. Flujo conversacional real en Telegram: rechazar grupo o chat.type ausente (fail-closed), aislar por remitente y pedir ACEPTO en privado
const tgStatic = {};
for (const body of [{}, { update_id: 7, callback_query: { data: 'sin_mensaje' } }, { update_id: 7, message: { chat: { id: 0 } } }]) {
  const malformed = runNode(normCode, { _from_telegram_webhook: true, body }, {}, tgStatic);
  if (malformed.is_live_telegram || !malformed.skip_orchestrator || malformed.can_persist || tgStatic.telegramSessions) {
    throw new Error('Un update sin chat válido debe omitir persistencia y envío a Telegram');
  }
  const expectedStatus = body.update_id === undefined ? 422 : 200;
  if (malformed.skip_response.http_status !== expectedStatus) {
    throw new Error('Se debe rechazar la entrada vacía o reconocer el update no compatible');
  }
}
const tgMissingType = runNode(normCode, {
  _from_telegram_webhook: true,
  body: { update_id: 8, message: { message_id: 8, date: 1699999980, chat: { id: 777 }, from: { id: 777, first_name: 'SinTipo' }, text: 'ACEPTO' } },
}, {}, tgStatic);
if (!tgMissingType.skip_orchestrator || tgMissingType.skip_response.body.outcome !== 'private_chat_required' || tgMissingType.can_persist || tgStatic.telegramSessions) {
  throw new Error('Debió rechazar fail-closed cuando falta chat.type sin tocar telegramSessions');
}

const tgGroup = runNode(normCode, {
  _from_telegram_webhook: true,
  body: { update_id: 9, message: { message_id: 9, date: 1699999990, chat: { id: -1001, type: 'group' }, from: { id: 999, first_name: 'Ana' }, text: 'ACEPTO' } },
}, {}, tgStatic);
if (!tgGroup.skip_orchestrator || tgGroup.skip_response.body.outcome !== 'private_chat_required' || tgGroup.can_persist || tgStatic.telegramSessions) {
  throw new Error('Debió rechazar chats grupales en Telegram sin tocar telegramSessions');
}

const tgMsg1 = runNode(normCode, {
  _from_telegram_webhook: true,
  body: { update_id: 10, message: { message_id: 10, date: 1700000000, chat: { id: 999, type: 'private' }, from: { id: 999, first_name: 'Ana' }, text: 'Hola quiero cita' } },
}, {}, tgStatic);
if (!tgMsg1.skip_orchestrator || tgMsg1.skip_response.body.outcome !== 'privacy_consent_required' || tgMsg1.can_persist) {
  throw new Error('Debió pedir consentimiento explícito');
}

const tgMsg2 = runNode(normCode, {
  _from_telegram_webhook: true,
  body: { update_id: 11, message: { message_id: 11, date: 1700000010, chat: { id: 999, type: 'private' }, from: { id: 999, first_name: 'Ana' }, text: 'ACEPTO' } },
}, {}, tgStatic);
if (!tgMsg2.skip_orchestrator || tgMsg2.can_persist || !tgMsg2.customer_obj.privacy_notice_accepted) {
  throw new Error('Debió registrar consentimiento y pedir teléfono/vehículo');
}

const tgOtherUser = runNode(normCode, {
  _from_telegram_webhook: true,
  body: { update_id: 110, message: { message_id: 110, date: 1700000015, chat: { id: 999, type: 'private' }, from: { id: 888, first_name: 'Beto' }, text: 'Mi teléfono es 5599998888 Mazda 3' } },
}, {}, tgStatic);
if (!tgOtherUser.skip_orchestrator || tgOtherUser.skip_response.body.outcome !== 'privacy_consent_required' || tgOtherUser.can_persist) {
  throw new Error('El consentimiento no debe compartirse entre remitentes distintos');
}

const tgMsg3 = runNode(normCode, {
  _from_telegram_webhook: true,
  body: { update_id: 12, message: { message_id: 12, date: 1700000020, chat: { id: 999, type: 'private' }, from: { id: 999, first_name: 'Ana' }, text: 'Mi teléfono es 5512345678 y tengo un Mazda 3 2022 con ruido al frenar' } },
}, {}, tgStatic);
if (tgMsg3.skip_orchestrator || !tgMsg3.can_persist || tgMsg3.customer_obj.phone !== '+525512345678' || tgMsg3.vehicle_obj.model !== 'MAZDA 3') {
  throw new Error('Debió habilitar persistencia con datos capturados en Telegram');
}

// 3. Flujo Web con existing_request_id y existing_hold no duplica borrador ni hold, y descarta holds de otra solicitud
const webMismatchedHold = runNode(normCode, {
  body: {
    session_id: 'web_1',
    message_id: 'm_0',
    message_text: 'Consulta',
    dealer_code: 'SYN-064',
    existing_request_id: '11111111-1111-4111-8111-111111111111',
    existing_hold: { hold_id: '22222222-2222-4222-8222-222222222222', hold_token: 'hold_otro', request_id: '99999999-9999-4999-8999-999999999999' },
    customer: { first_name: 'Luis', phone: '+525511112222', privacy_notice_accepted: true },
    vehicle: { model: 'CX-5' },
  },
}, {}, {});
if (webMismatchedHold.existing_hold !== null) throw new Error('Debió descartar existing_hold que no corresponde a existing_request_id');

const webNorm = runNode(normCode, {
  body: {
    session_id: 'web_1',
    message_id: 'm_1',
    message_text: 'Confirmo detalles de servicio',
    dealer_code: 'SYN-064',
    existing_request_id: '11111111-1111-4111-8111-111111111111',
    existing_request_number: 'REQ-SYN-001',
    existing_hold: { hold_id: '22222222-2222-4222-8222-222222222222', hold_token: 'hold_web_1', request_id: '11111111-1111-4111-8111-111111111111', expires_at: '2026-11-24T19:00:00Z' },
    customer: { first_name: 'Luis', phone: '+525511112222', privacy_notice_accepted: true },
    vehicle: { model: 'CX-5' },
  },
}, {}, {});
if (webNorm.can_persist !== false) throw new Error('Web con existing_request_id no debe crear segundo borrador');

const evalRes = runNode(evalCode, { outcome: 'ok', message_es: 'Listo' }, {}, {}, { 'Normalizar Contrato Multicanal': webNorm });
if (evalRes.should_persist !== false) throw new Error('Evaluar Persistencia debe ser false cuando ya existe request_id');

const fmtRes = runNode(fmtCode, {}, {}, {}, { 'Normalizar Contrato Multicanal': webNorm, 'Evaluar Persistencia': evalRes });
if (fmtRes.body.request_id !== '11111111-1111-4111-8111-111111111111' || fmtRes.body.hold_token !== 'hold_web_1') {
  throw new Error('Formatear Respuesta Canal debe conservar el request_id y hold_token existentes');
}
console.log('NODE_WORKFLOW_JS_OK');
""" % (
            json.dumps(auth_js),
            json.dumps(norm_js),
            json.dumps(eval_js),
            json.dumps(fmt_js),
        )

        proc = subprocess.run(["node", "-e", driver], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, msg=f"stderr={proc.stderr}\nstdout={proc.stdout}")
        self.assertIn("NODE_WORKFLOW_JS_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
