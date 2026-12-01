"""Sesión Telegram: los datos de una conversación anterior no se adjuntan en silencio a una solicitud nueva.

Caso observado en DEV: REQ-DRF-E7E36BA4 se guardó con la identidad de pruebas previas
(«Prueba Telegram») porque la sesión del chat nunca expiraba. Ejecuta el nodo real
`Normalizar Contrato Multicanal` con Node y datos sintéticos.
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
const code = process.argv[1];
const HOUR = 3600 * 1000;
let updateId = 5000;
function staleState(hoursAgo) {
  const s = {
    privacy_notice_accepted: true, email: 'previo@yahoo.com.mx', phone: '+12025550100',
    vehicle: { make: 'Mazda', model: 'MAZDA 3', model_year: 2021, odometer_km: 50000, vin_demo: 'SYNDEV20261130008' },
    dealer_code: 'SYN-064', service_code: 'SRV-CORR-DIAG', request_id: null, request_number: null,
    first_name: 'Prueba', last_name: 'Telegram',
  };
  if (hoursAgo !== null) s.last_activity_at = new Date(Date.now() - hoursAgo * HOUR).toISOString();
  return s;
}
function run(store, text, chat) {
  updateId += 1;
  const incoming = { _from_telegram_webhook: true, body: { update_id: updateId, message: {
    message_id: updateId, chat: { id: chat, type: 'private' }, from: { id: chat, first_name: 'Perfil' }, text } } };
  return new Function('$input', '$getWorkflowStaticData', code)({ first: () => ({ json: incoming }) }, () => store)[0].json;
}
function withSession(chat, state) {
  const store = { telegramSessions: {} };
  if (state) store.telegramSessions[chat + ':' + chat] = state;
  return store;
}
const view = (r, store, chat) => ({
  first: r.customer_obj.first_name, last: r.customer_obj.last_name || null, phone: r.customer_obj.phone || null,
  consent: r.customer_obj.privacy_notice_accepted, vehicle: r.vehicle_obj || null,
  skip: r.skip_orchestrator, message: (r.skip_response && r.skip_response.body && r.skip_response.body.message_es) || '',
  stamp: Boolean(store.telegramSessions[chat + ':' + chat].last_activity_at),
});
const out = {};
let s;
s = withSession(701, staleState(13)); out.expired = view(run(s, 'Hola, quiero una cita', 701), s, 701);
s = withSession(702, staleState(null)); out.legacy = view(run(s, 'Hola, quiero una cita', 702), s, 702);
s = withSession(703, staleState(1)); out.recent = view(run(s, 'Hola, quiero una cita', 703), s, 703);
s = withSession(704, staleState(1)); out.cmdNueva = view(run(s, '/nueva', 704), s, 704);
s = withSession(705, staleState(1)); out.textNueva = view(run(s, 'Nueva consulta', 705), s, 705);
s = withSession(706, staleState(1)); out.start = view(run(s, '/start', 706), s, 706);
s = withSession(707, staleState(1)); out.otherFirst = view(run(s, 'Mi nombre es Ana', 707), s, 707);
s = withSession(708, staleState(1)); out.sameFirst = view(run(s, 'Mi nombre es Prueba', 708), s, 708);
s = withSession(709, staleState(1)); out.soyFull = view(run(s, 'Soy Ana Prueba y quiero una cita', 709), s, 709);
s = withSession(710, staleState(1)); out.soyGeneric = view(run(s, 'Soy Cliente Prueba', 710), s, 710);
s = withSession(711, staleState(1)); out.soyPlace = view(run(s, 'soy de Querétaro', 711), s, 711);
s = withSession(712, null); out.fresh = view(run(s, 'Mi nombre es Ana y mi apellido es Prueba', 712), s, 712);
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js no disponible")
class TelegramSessionIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workflow = json.loads(ADAPTER.read_text(encoding="utf-8"))
        code = next(n["parameters"]["jsCode"] for n in workflow["nodes"] if n["name"] == "Normalizar Contrato Multicanal")
        result = subprocess.run(["node", "-e", DRIVER, code], capture_output=True, text=True, timeout=30)
        if result.returncode != 0:
            raise AssertionError(result.stderr)
        cls.out = json.loads(result.stdout)

    def assert_reset(self, case):
        self.assertEqual(case["first"], "Perfil", "debe usar el perfil, no la identidad previa")
        self.assertIsNone(case["last"])
        self.assertIsNone(case["phone"])
        self.assertFalse(case["consent"])
        self.assertIsNone(case["vehicle"])
        self.assertTrue(case["stamp"])

    def test_sesion_vencida_o_sin_marca_se_reinicia(self):
        for key in ("expired", "legacy"):
            with self.subTest(case=key):
                self.assert_reset(self.out[key])

    def test_sesion_reciente_conserva_datos(self):
        case = self.out["recent"]
        self.assertEqual((case["first"], case["last"], case["phone"]), ("Prueba", "Telegram", "+12025550100"))
        self.assertTrue(case["consent"])
        self.assertEqual(case["vehicle"]["vin_demo"], "SYNDEV20261130008")

    def test_comandos_de_conversacion_nueva_reinician(self):
        for key in ("cmdNueva", "textNueva", "start"):
            with self.subTest(case=key):
                self.assert_reset(self.out[key])
                self.assertTrue(self.out[key]["skip"])
        self.assertIn("consulta nueva", self.out["cmdNueva"]["message"])
        self.assertIn("consulta nueva", self.out["textNueva"]["message"])

    def test_nombre_distinto_no_hereda_apellido_previo(self):
        self.assertEqual(self.out["otherFirst"]["first"], "Ana")
        self.assertIsNone(self.out["otherFirst"]["last"])
        self.assertEqual((self.out["sameFirst"]["first"], self.out["sameFirst"]["last"]), ("Prueba", "Telegram"))

    def test_soy_con_nombre_propio_y_exclusiones(self):
        self.assertEqual((self.out["soyFull"]["first"], self.out["soyFull"]["last"]), ("Ana", "Prueba"))
        for key in ("soyGeneric", "soyPlace"):
            with self.subTest(case=key):
                self.assertEqual((self.out[key]["first"], self.out[key]["last"]), ("Prueba", "Telegram"))

    def test_identidad_explicita_en_sesion_nueva(self):
        self.assertEqual((self.out["fresh"]["first"], self.out["fresh"]["last"]), ("Ana", "Prueba"))


if __name__ == "__main__":
    unittest.main()
