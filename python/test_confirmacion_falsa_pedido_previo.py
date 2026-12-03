"""Confirmaciones falsas con otras palabras y pedido escrito antes de completar los datos (TEST 2026-12-03).

Caso real en el bot de TEST (ejecuciones n8n-test 473–479):
- El cliente escribió «Hace un ruido en la suspensión al pasar topes, quiero cita en SYN-064 mañana a las 11:00»
  cuando aún faltaban teléfono y modelo. El Adapter respondió solo y no guardó el texto, así que Gemini nunca vio
  el síntoma y, al recibir «59 mil km», lo trató como preventivo S6.
- En DEV, al llegar el síntoma, Gemini devolvió año y km 0 y se guardaron porque el texto tenía un «0»; y un
  VIN de 15 caracteres seguido de «y teléfono» se completaba como «…YT».
- Sin lugar «mañana a las 11», Gemini propuso el sábado a las 11 y se guardó como elección del cliente.
- Sin folio ni apartado, Gemini respondió «… queda confirmada. Te enviamos la confirmación a …». El filtro de
  confirmaciones falsas solo reconocía frases fijas («quedó confirmada», «te enviamos un correo») y la dejó pasar.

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
SLOT = "9d017c55-826f-4f99-beda-b8cfa24265d1"

DRIVER = r"""
const nodes = JSON.parse(process.argv[1]);
const SLOT = process.argv[2];
// Fechas en America/Mexico_City: el Adapter compara el día del horario con «mañana», «el lunes», etc.
const nowMx = new Date(new Date().toLocaleString('en-US', { timeZone: 'America/Mexico_City' }));
const dia = (n) => { const x = new Date(nowMx.getFullYear(), nowMx.getMonth(), nowMx.getDate() + n);
  return x.getFullYear() + '-' + String(x.getMonth() + 1).padStart(2, '0') + '-' + String(x.getDate()).padStart(2, '0'); };
const store = {};
let updateId = 4700;
function runCode(code, input, refs = {}) {
  const $ = (name) => {
    if (!(name in refs)) throw new Error('Nodo no ejecutado: ' + name);
    return { first: () => ({ json: refs[name] }), all: () => [{ json: refs[name] }] };
  };
  const fn = new Function('$input', '$getWorkflowStaticData', '$', '$execution', code);
  return fn({ first: () => ({ json: input }) }, () => store, $, { id: '1' })[0].json;
}
function tg(text, chat = 8301) {
  updateId += 1;
  const incoming = { _from_telegram_webhook: true, body: { update_id: updateId, message: {
    message_id: updateId, date: Math.floor(Date.now() / 1000), chat: { id: chat, type: 'private' },
    from: { id: chat, first_name: 'Perfil' }, text } } };
  return runCode(nodes.norm, incoming);
}
const out = {};
const brief = (n) => ({ skip: n.skip_orchestrator, msg: n.orchestrator_payload.message, text: n.normalized.message_text,
  service: n.orchestrator_payload.service_code || null });

// Recorrido real del caso 2.
tg('/nueva');
out.acepto = brief(tg('Acepto'));
out.sintoma = brief(tg('Hace un ruido en la suspensión al pasar topes, quiero cita en SYN-064 mañana a las 11:00'));
out.vin = brief(tg('VIN JM1SYNTEST0000002 y teléfono 5500000202'));
const modelo = tg('es un mazda 3');
out.modelo = brief(modelo);
out.siguiente = brief(tg('tiene 59 mil km'));
// Con el pedido previo en el texto, la hora pedida antes cuenta como elección del cliente.
const ev = runCode(nodes.eval, { outcome: 'ok', intent: 'corrective_triage', source: 'ia_agent_tools', safety_alert: false,
  message_es: '¿Me confirmas tu correo?', data: { extracted: { dealer_code: 'SYN-064', service_code: 'SRV-CORR-DIAG',
    slot_id: SLOT, slot_label: dia(1) + ' 11:00–12:00', customer: { first_name: 'Ana' }, vehicle: { model: 'Mazda 3' } } } },
  { 'Normalizar Contrato Multicanal': modelo });
out.evalSlot = ev.effective_slot_id || (ev.extracted_context && ev.extracted_context.slot_id) || null;
out.evalStored = (store.telegramSessions['8301:8301'] || {}).preferred_slot || null;

// Un síntoma crítico ya vive en safety_case: no se duplica como pedido previo.
tg('/nueva', 8302); tg('Acepto', 8302);
tg('El pedal del freno se va hasta el fondo y casi no frena', 8302);
out.critico = brief(tg('Mazda 3 2022, teléfono 5500000203', 8302));

// Un pedido muy largo no rompe el límite de 1000 caracteres del orquestador; el mensaje actual se conserva.
tg('/nueva', 8303); tg('Acepto', 8303);
tg('Quiero revisar un ruido ' + 'muy molesto '.repeat(120), 8303);
const largo = tg('Mazda 3 2022, teléfono 5500000204. Mi correo es ana.prueba@example.invalid', 8303);
out.largoLen = largo.orchestrator_payload.message.length;
out.largoInicio = largo.orchestrator_payload.message.startsWith('Mazda 3 2022, teléfono 5500000204.');

// Formateador sin folio ni apartado.
const base = tg('Mi correo es ana.prueba@example.invalid', 8301);
const noReq = { ...base, existing_request_id: null, existing_request_number: null };
const evalNoPersist = { ...ev, should_persist: false, missing_fields_es: ['tu correo electrónico', 'el año de tu vehículo'] };
const fmt = (m, extra = {}) => runCode(nodes.fmt, {}, {
  'Normalizar Contrato Multicanal': noReq,
  'Evaluar Persistencia': { ...evalNoPersist, orch: { outcome: 'ok', intent: 'preventive_maintenance', source: 'ia_agent_tools',
    safety_alert: false, message_es: m, ...extra } },
});
const falsas = [
  '¡Listo, Rodolfo Prueba! Hemos guardado tu apellido y tu cita para el mantenimiento preventivo S6 (60,000 km) de tu Mazda 3 en Concesionaria ficticia 064 en Querétaro para este jueves 3 de diciembre de 11:00 a 12:00 hrs queda confirmada. Te enviamos la confirmación a ana.prueba@example.invalid',
  'Tu cita está confirmada para mañana a las 11:00.',
  'Listo, apartamos tu horario de las 11:00 en SYN-064.',
  'Te mandamos la confirmación a tu correo.',
  'Hemos guardado tu cita para el jueves.',
  'Tu horario ya quedó reservado.',
  'Ya agendamos tu cita, revisa tu correo.',
  'Te he enviado el enlace de confirmación por correo.',
  // DEV 2026-12-03: elección o registro del horario sin apartado.
  'Hemos seleccionado tu cita para el sábado 5 de diciembre a las 11:00 hrs en Concesionaria ficticia 064 en Querétaro para revisar el ruido en la suspensión. Por favor indícanos el año de tu Mazda 3 para concluir el registro.',
  'Tenemos registrado el horario para el sábado 5 de diciembre a las 11:00 hrs en Concesionaria ficticia 064 en Querétaro. Solo nos falta el año modelo de tu vehículo.',
  'He registrado tu Mazda 3 con 59,000 km, tu correo ana.prueba@example.invalid y el horario del viernes 5 de diciembre de 11:00 a 12:00 hrs.',
  'Ya tengo tu Mazda 3 y la cita provisional el viernes 5 de diciembre de 11:00 a 12:00 hrs.',
];
out.falsas = falsas.map((m) => fmt(m));
const legitimas = [
  '¿Confirmamos el horario de las 11:00?',
  'Para confirmar tu cita necesito tu correo y el año de tu vehículo.',
  'Hemos guardado tu apellido. ¿Me compartes tu correo electrónico?',
  'Tenemos disponibilidad mañana de 09:00 a 17:00. ¿Qué horario prefieres?',
  'Registré tu Mazda 3, el VIN y tu teléfono. Para mañana no hay disponibilidad; el sábado tenemos de 09:00 a 14:00 hrs. ¿Qué horario prefieres?',
  'He registrado tu Mazda 3. ¿Qué horario prefieres para tu cita?',
  '¿Te parece bien que seleccionemos el horario de las 11:00?',
];
out.legitimas = legitimas.map((m) => fmt(m));
out.seguridad = fmt('Por seguridad no circules; un asesor Mazda valorará tu caso con prioridad.', { safety_alert: true });
// VIN con etiqueta: un VIN incompleto no se completa con las palabras siguientes.
const vinDe = (t, chat) => { tg('/nueva', chat); tg('Acepto', chat); return (tg(t, chat).vehicle_obj || {}).vin_demo || null; };
out.vinCorto = vinDe('VIN JM1SYNDEVPR0002 y teléfono 5500000302', 8310);
out.vinOk = vinDe('VIN JM1SYNTEST0000002 y teléfono 5500000302', 8311);
out.vinGrupos = vinDe('mi VIN es JM1 SYN TEST 0000002, teléfono 5500000302', 8312);

// Año y kilometraje de Gemini: un 0 no se acepta aunque el mensaje tenga ceros; un año escrito sí.
const evVeh = (vehicle, text, chat) => {
  tg('/nueva', chat); tg('Acepto', chat);
  const n = tg(text, chat);
  const r = runCode(nodes.eval, { outcome: 'escalated_to_human', intent: 'corrective_triage', source: 'ia_agent_tools',
    safety_alert: false, message_es: '¿Qué año es tu Mazda?', data: { extracted: { dealer_code: 'SYN-064',
      vehicle: { model: 'Mazda 3', ...vehicle } } } }, { 'Normalizar Contrato Multicanal': n });
  return (store.telegramSessions[chat + ':' + chat] || {}).vehicle || null;
};
out.vehCero = evVeh({ model_year: 0, odometer_km: 0 }, 'es un mazda 3, teléfono 5500000302, a las 11:00', 8320);
out.vehOk = evVeh({ model_year: 2022, odometer_km: 59000 }, 'Mazda 3 modelo 2022 con 59 mil km, teléfono 5500000302', 8321);
// Fecha pedida: «mañana a las 11» no acepta un horario de otro día aunque empiece a las 11.
const slotPara = (text, label, chat) => {
  tg('/nueva', chat); tg('Acepto', chat); tg('Mazda 3 2022, teléfono 5500000302', chat);
  const n = tg(text, chat);
  runCode(nodes.eval, { outcome: 'ok', intent: 'corrective_triage', source: 'ia_agent_tools', safety_alert: false,
    message_es: '¿Me confirmas tu correo?', data: { extracted: { dealer_code: 'SYN-064', service_code: 'SRV-CORR-DIAG',
      slot_id: SLOT, slot_label: label, vehicle: { model: 'Mazda 3' } } } }, { 'Normalizar Contrato Multicanal': n });
  return ((store.telegramSessions[chat + ':' + chat] || {}).preferred_slot || {}).label || null;
};
out.fechaOtroDia = slotPara('cita mañana a las 11am', dia(2) + ' 11:00–12:00', 8330);
out.fechaMismoDia = slotPara('cita mañana a las 11am', dia(1) + ' 11:00–12:00', 8331);
out.fechaPasado = slotPara('mejor pasado mañana a las 11', dia(2) + ' 11:00–12:00', 8332);
out.diaEsperado = { manana: dia(1), pasado: dia(2) };
// Servicio de la sesión (TEST ejecución 487): un correctivo no pasa a preventivo porque el cliente dio el kilometraje.
const servicioTras = (segundo, chat) => {
  tg('/nueva', chat); tg('Acepto', chat);
  const orch = (intent, code) => ({ outcome: 'escalated_to_human', intent, source: 'ia_agent_tools', safety_alert: false,
    message_es: '¿Cuál es tu correo?', data: { extracted: { dealer_code: 'SYN-064', service_code: code, vehicle: { model: 'Mazda 3' } } } });
  const n1 = tg('Hace un ruido en la suspensión al pasar topes, es un Mazda 3, teléfono 5500000302', chat);
  runCode(nodes.eval, orch('corrective_triage', 'SRV-CORR-OTRO'), { 'Normalizar Contrato Multicanal': n1 });
  const n2 = tg(segundo, chat);
  const r = runCode(nodes.eval, orch('preventive_maintenance', 'SRV-PREV-60K'), { 'Normalizar Contrato Multicanal': n2 });
  return { efectivo: r.effective_service_code, sesion: (store.telegramSessions[chat + ':' + chat] || {}).service_code };
};
out.servicioKm = servicioTras('cita mañana a las 11am, tiene 59 mil km, correo ana.prueba#example.invalid', 8340);
out.servicioPedido = servicioTras('mejor quiero el mantenimiento de 60 mil km', 8341);
// Web: el correctivo de la conversación (chat_service_code) tampoco cambia por el kilometraje.
const web = (text, id) => runCode(nodes.norm, { body: { session_id: 'web_servicio_8342', message_id: id, message_text: text, dealer_code: 'SYN-064' } });
const orchWeb = (intent, code) => ({ outcome: 'escalated_to_human', intent, source: 'ia_agent_tools', safety_alert: false,
  message_es: '¿Cuál es tu correo?', data: { extracted: { dealer_code: 'SYN-064', service_code: code } } });
runCode(nodes.eval, orchWeb('corrective_triage', 'SRV-CORR-OTRO'), { 'Normalizar Contrato Multicanal': web('Hace un ruido en la suspensión al pasar topes', 'w1') });
out.servicioWeb = runCode(nodes.eval, orchWeb('preventive_maintenance', 'SRV-PREV-60K'),
  { 'Normalizar Contrato Multicanal': web('tiene 59 mil km', 'w2') }).effective_service_code;
// Descripción del caso (TEST REQ-DRF-E95A0A62): el síntoma del primer mensaje llega al borrador aunque se registre después.
{
  const chat = 8350;
  tg('/nueva', chat); tg('Acepto', chat);
  tg('Hace un ruido en la suspensión al pasar topes, quiero cita en SYN-064 mañana a las 11:00', chat);
  tg('VIN JM1SYNTEST2026C02 y teléfono 5500000302', chat);
  tg('es un Mazda 3 2022', chat);
  tg('tiene 59 mil km, mi correo es ana.prueba@example.invalid', chat);
  // Último turno: el que completa los datos y registra la solicitud.
  const n = tg('Me llamo Ana Prueba, es 2022 con 59 mil km, mañana a las 11:00', chat);
  out.caseDescription = n.case_description;
  const r = runCode(nodes.eval, { outcome: 'ok', intent: 'corrective_triage', source: 'ia_agent_tools', safety_alert: false,
    message_es: 'Listo', data: { extracted: { dealer_code: 'SYN-064', service_code: 'SRV-CORR-OTRO', slot_id: SLOT, slot_label: dia(1) + ' 11:00–12:00',
      customer: { first_name: 'Ana', last_name: 'Prueba', phone: '5500000302', email: 'ana.prueba@example.invalid', privacy_notice_accepted: true },
      vehicle: { model: 'Mazda 3', model_year: 2022, odometer_km: 59000, vin_demo: 'JM1SYNTEST2026C02' } } } }, { 'Normalizar Contrato Multicanal': n });
  out.draftMessage = r.draft_payload ? r.draft_payload.message : ('sin borrador: ' + JSON.stringify(r.missing_fields_es || null));
}
// Kilometraje «45 mil km» en el turno crítico (TEST caso 3), que no pasa por Gemini.
{
  const chat = 8360;
  tg('/nueva', chat); tg('Acepto', chat);
  tg('El pedal del freno se va hasta el fondo y casi no frena, quiero cita mañana a las 12:00 en SYN-064', chat);
  const n = tg('Mazda 3 2021 con 45 mil km, teléfono 5500000303, VIN JM1SYNTEST2026C03', chat);
  out.kmCritico = n.vehicle_obj || null;
  out.kmFormatos = ['tiene 59 mil kilómetros', 'el kilometraje es de 30 mil', '45,000 km', '12000 kms', 'son las 11 de la mañana']
    .map((t, i) => { tg('/nueva', 8370 + i); tg('Acepto', 8370 + i); return ((tg('Mazda 3 2022, ' + t, 8370 + i).vehicle_obj) || {}).odometer_km ?? null; });
}
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js no disponible")
class ConfirmacionFalsaPedidoPrevioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workflow = json.loads(ADAPTER.read_text(encoding="utf-8"))
        code = {n["name"]: n["parameters"].get("jsCode") for n in workflow["nodes"]}
        nodes = {
            "norm": code["Normalizar Contrato Multicanal"],
            "eval": code["Evaluar Persistencia"],
            "fmt": code["Formatear Respuesta Canal"],
        }
        result = subprocess.run(["node", "-e", DRIVER, json.dumps(nodes), SLOT], capture_output=True, text=True, timeout=30)
        if result.returncode != 0:
            raise AssertionError(result.stderr)
        cls.out = json.loads(result.stdout)

    def test_pedido_previo_llega_al_orquestador_una_sola_vez(self):
        o = self.out
        self.assertTrue(o["sintoma"]["skip"])
        self.assertTrue(o["vin"]["skip"])
        self.assertFalse(o["modelo"]["skip"])
        for campo in ("msg", "text"):
            with self.subTest(campo=campo):
                self.assertTrue(o["modelo"][campo].startswith("es un mazda 3"))
                self.assertIn("ruido en la suspensión al pasar topes", o["modelo"][campo])
                self.assertIn("mañana a las 11:00", o["modelo"][campo])
        # «Acepto» no es un pedido; el turno siguiente ya no repite el contexto.
        self.assertNotIn("Acepto", o["modelo"]["msg"])
        self.assertEqual(o["siguiente"]["msg"], "tiene 59 mil km")

    def test_hora_pedida_antes_cuenta_como_eleccion_del_cliente(self):
        self.assertEqual((self.out["evalStored"] or {}).get("slot_id"), SLOT)
        self.assertTrue((self.out["evalStored"] or {}).get("chosen_by_customer"))

    def test_critico_no_se_duplica_y_el_limite_se_respeta(self):
        self.assertNotIn("Antes de completar", self.out["critico"]["msg"])
        self.assertLessEqual(self.out["largoLen"], 1000)
        self.assertTrue(self.out["largoInicio"])

    def test_confirmaciones_falsas_con_otras_palabras_se_reescriben(self):
        for item in self.out["falsas"]:
            body = item["body"]
            with self.subTest(mensaje=body["message_es"][:50]):
                self.assertTrue(item["telemetry_flags"]["false_confirmation_rewritten"])
                self.assertIn("todavía no está registrada", body["message_es"])
                self.assertIn("tu correo electrónico", body["message_es"])
                self.assertNotIn("confirmada", body["message_es"])
                self.assertIsNone(body["request_number"])
                self.assertFalse(body["appointment_confirmed"])

    def test_vin_con_etiqueta_no_se_completa_con_otras_palabras(self):
        self.assertIsNone(self.out["vinCorto"])
        self.assertEqual(self.out["vinOk"], "JM1SYNTEST0000002")
        self.assertEqual(self.out["vinGrupos"], "JM1SYNTEST0000002")

    def test_anio_y_km_cero_de_gemini_no_se_guardan(self):
        self.assertNotIn("model_year", self.out["vehCero"])
        self.assertNotIn("odometer_km", self.out["vehCero"])
        self.assertEqual(self.out["vehOk"]["model_year"], 2022)
        self.assertEqual(self.out["vehOk"]["odometer_km"], 59000)

    def test_horario_de_otro_dia_no_se_toma_como_eleccion(self):
        o = self.out
        self.assertIsNone(o["fechaOtroDia"])
        self.assertEqual(o["fechaMismoDia"], o["diaEsperado"]["manana"] + " 11:00–12:00")
        self.assertEqual(o["fechaPasado"], o["diaEsperado"]["pasado"] + " 11:00–12:00")

    def test_correctivo_de_la_sesion_no_pasa_a_preventivo_por_el_kilometraje(self):
        self.assertEqual(self.out["servicioKm"], {"efectivo": "SRV-CORR-OTRO", "sesion": "SRV-CORR-OTRO"})
        # Si el cliente pide mantenimiento en ese mensaje, sí cambia.
        self.assertEqual(self.out["servicioPedido"], {"efectivo": "SRV-PREV-60K", "sesion": "SRV-PREV-60K"})
        self.assertEqual(self.out["servicioWeb"], "SRV-CORR-OTRO")

    def test_descripcion_del_caso_conserva_el_sintoma(self):
        self.assertTrue(self.out["caseDescription"].startswith("Hace un ruido en la suspensión"), self.out["caseDescription"])
        self.assertNotIn("Acepto", self.out["caseDescription"])
        self.assertNotIn("/nueva", self.out["caseDescription"])
        self.assertTrue(self.out["draftMessage"].startswith("Hace un ruido en la suspensión"), self.out["draftMessage"])
        self.assertIn("Ana Prueba", self.out["draftMessage"])

    def test_kilometraje_en_miles_se_guarda_sin_gemini(self):
        self.assertEqual(self.out["kmCritico"]["odometer_km"], 45000, self.out["kmCritico"])
        self.assertEqual(self.out["kmCritico"]["model_year"], 2021)
        self.assertEqual(self.out["kmFormatos"], [59000, 30000, 45000, 12000, None])

    def test_preguntas_y_avisos_legitimos_no_se_reescriben(self):
        for item in self.out["legitimas"] + [self.out["seguridad"]]:
            with self.subTest(mensaje=item["body"]["message_es"][:50]):
                self.assertFalse(item["telemetry_flags"]["false_confirmation_rewritten"])


if __name__ == "__main__":
    unittest.main()
