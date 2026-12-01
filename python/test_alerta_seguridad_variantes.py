"""Guardia previa del orquestador: variantes de redacción de síntomas críticos.

Caso real en DEV (2026-11-30, ejecuciones #296/#297): «Mi Mazda perdió los frenos y el pedal se va
hasta el fondo» no coincidía con la lista fija («sin frenos», «pedal al fondo»). La respuesta salió
con safety_alert=false y la señal que sí detectó Gemini se descartó. Datos 100 % sintéticos.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORCHESTRATOR = ROOT / "n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json"

DRIVER = r"""
const code = process.argv[1];
const messages = JSON.parse(process.argv[2]);
const out = messages.map((message) => {
  const $input = { first: () => ({ json: { correlation_id: 'corr_test_seg_1', idempotency_key: 'web:sess_seg:msg1', channel: 'web', message, customer: { first_name: 'Ana' } } }) };
  const r = (new Function('$input', code))($input)[0].json;
  return { message, critical: r.has_safety_critical, route: r.gate_route, signals: r.safety_signals };
});
console.log(JSON.stringify(out));
"""

CRITICOS = [
    "Mi Mazda perdió los frenos y el pedal se va hasta el fondo. ¿Qué debo hacer ahora?",
    "Se me fueron los frenos en la carretera",
    "Los frenos ya no responden",
    "No puedo frenar bien, el pedal se hunde",
    "Me quedé sin frenos bajando la pendiente",
    "El volante se trabó mientras manejaba",
    "Perdí la dirección del auto en la curva",
    "Huele a gasolina dentro de la cabina",
    "El cofre se está incendiando",
    "Fallaron los frenos y casi choco",
    # La lista fija original debe seguir funcionando.
    "Siento el pedal esponjoso y no frena bien",
    "Sale humo del motor",
]

NO_CRITICOS = [
    "Quiero agendar revisión de frenos para el sábado",
    "¿Cuánto cuesta el cambio de balatas de los frenos?",
    "No tengo problemas con los frenos, solo quiero el servicio de 20,000 km",
    "Perdí la dirección de la agencia, ¿me la compartes?",
    "¿Me llamas más tarde para confirmar?",
    "Quiero alineación y balanceo, el volante vibra un poco",
    "El pedal del clutch hace un ruido leve",
]


@unittest.skipUnless(shutil.which("node"), "Node.js no disponible")
class GuardiaPreviaVariantesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        wf = json.loads(ORCHESTRATOR.read_text(encoding="utf-8"))
        cls.code = next(n for n in wf["nodes"] if n["name"] == "Validar Contrato y Guardia Previa")["parameters"]["jsCode"]

    def _run(self, messages: list[str]) -> list[dict]:
        proc = subprocess.run(
            ["node", "-e", DRIVER, self.code, json.dumps(messages, ensure_ascii=False)],
            capture_output=True, text=True, timeout=30, check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        return json.loads(proc.stdout)

    def test_variantes_criticas_activan_la_guardia(self) -> None:
        for r in self._run(CRITICOS):
            with self.subTest(mensaje=r["message"]):
                self.assertTrue(r["critical"], r)
                self.assertEqual(r["route"], "safety_critical")
                self.assertTrue(r["signals"])

    def test_caso_real_registra_senales_de_frenos_y_pedal(self) -> None:
        r = self._run([CRITICOS[0]])[0]
        self.assertIn("frenos_perdidos", r["signals"])
        self.assertIn("pedal_al_fondo", r["signals"])

    def test_mensajes_ordinarios_no_se_escalan(self) -> None:
        for r in self._run(NO_CRITICOS):
            with self.subTest(mensaje=r["message"]):
                self.assertFalse(r["critical"], r)
                self.assertEqual(r["route"], "continue")
                self.assertEqual(r["signals"], [])


if __name__ == "__main__":
    unittest.main()
