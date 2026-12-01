"""Regresiones del normalizador: datos declarados frente a perfil, VIN y fecha."""

import json
from pathlib import Path
import subprocess
import unittest


class TelegramExplicitIdentityTests(unittest.TestCase):
    def test_replay_terminal_conserva_estado_y_no_ofrece_otra_reserva(self):
        root = Path(__file__).resolve().parent.parent
        workflow = json.loads((root / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json").read_text())
        code = next(n["parameters"]["jsCode"] for n in workflow["nodes"] if n["name"] == "Formatear Respuesta Canal")
        driver = r'''
const code = CODE;
for (const status of ['confirmed','rejected','cancelled','expired','completed']) {
  const refs = {
    'Normalizar Contrato Multicanal': {normalized:{channel:'telegram'},customer_obj:{}},
    'Evaluar Persistencia': {should_persist:true,orch:{internal_status:'pending_parts_verification',requires_human_approval:true}},
    'Llamar FastAPI Draft V2.7': {request_id:'synthetic-request',request_number:'REQ-SYN',idempotent_replay:true,status},
  };
  const $ = name=>({first:()=>({json:refs[name]}),all:()=>refs[name]?[{json:refs[name]}]:[]});
  const result=new Function('$input','$','$getWorkflowStaticData',code)({first:()=>({json:{}})},$,()=>({}))[0].json.body;
  if(result.internal_status!==status || result.requires_human_approval || !result.idempotent_replay)throw Error('Estado terminal perdido');
  if(result.appointment_confirmed!==(status==='confirmed'))throw Error('Confirmación falsa');
  if(!result.message_es.includes('no creó otro apartado'))throw Error('Mensaje ambiguo');
}
'''.replace("CODE", json.dumps(code), 1)
        result = subprocess.run(["node", "-e", driver], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_datos_declarados_prevalecen_y_no_se_extraen_de_fecha_o_vin(self):
        root = Path(__file__).resolve().parent.parent
        workflow = json.loads((root / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json").read_text())
        code = next(n["parameters"]["jsCode"] for n in workflow["nodes"] if n["name"] == "Normalizar Contrato Multicanal")
        driver = r'''
const code = CODE;
const store = {};
function run(text, chat=164) {
  const incoming = {_from_telegram_webhook:true, body:{update_id:1, message:{message_id:1, chat:{id:chat,type:'private'}, from:{id:chat,first_name:'Perfil'}, text}}};
  return new Function('$input','$getWorkflowStaticData',code)({first:()=>({json:incoming})},()=>store)[0].json;
}
const actual = run('Mi VIN es SYNDEV20261130007. Prefiero el 2 de diciembre de 2026 de 15:00 a 16:00. Mi nombre es Prueba y mi apellido es Telegram, mi teléfono es +12025550167 y el vehículo es un Mazda 3 modelo 2021, con 50,000 km.');
const cust = actual.customer_obj, veh = actual.vehicle_obj;
if (cust.first_name !== 'Prueba' || cust.last_name !== 'Telegram') throw Error('Se ignoró identidad explícita');
if (cust.phone !== '+12025550167') throw Error('Se tomó VIN como teléfono');
if (veh.model_year !== 2021 || veh.odometer_km !== 50000) throw Error('Se tomó fecha o fracción de kilometraje');
const again = run('Gracias');
if (again.customer_obj.first_name !== 'Prueba' || again.vehicle_obj.model_year !== 2021) throw Error('No conservó datos explícitos');
const other = run('Quiero Mazda 3 para el 2 de diciembre de 2026. VIN SYNDEV20261130008',165);
if (other.vehicle_obj.model_year !== undefined || other.customer_obj.phone) throw Error('Fecha/VIN suplió dato faltante');
const separate = run('El año es 2020 y tiene 45.000 kilómetros',165);
if (separate.vehicle_obj.model_year !== 2020 || separate.vehicle_obj.odometer_km !== 45000) throw Error('No admite corrección por turno');
'''.replace("CODE", json.dumps(code), 1)
        result = subprocess.run(["node", "-e", driver], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
