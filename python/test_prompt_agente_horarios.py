"""Prompt del agente IA_agentTools: días de la semana, límite de consultas y agencias alternativas.

Hallazgos en DEV (2026-12-01):
- Ejecución #383: Gemini consultó horarios de 5 fechas aunque la primera ya tenía horarios y agotó
  maxIterations=6; el cliente recibió «servicio no disponible».
- Gemini llamó «viernes» al sábado 5 de diciembre: el prompt daba la fecha con el día en inglés y el
  modelo calculaba los demás días por su cuenta.
- Con un servicio no habilitado, el agente solo ofreció servicios de la misma agencia aunque la API
  devuelve agencias alternativas.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORCHESTRATOR = ROOT / "n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json"


class PromptAgenteHorariosTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        wf = json.loads(ORCHESTRATOR.read_text(encoding="utf-8"))
        cls.nodes = {n["name"]: n for n in wf["nodes"]}
        cls.prompt = cls.nodes["Mazda Posventa AI Agent"]["parameters"]["options"]["systemMessage"]

    def test_fecha_y_calendario_en_espanol(self) -> None:
        self.assertIn("setLocale('es')", self.prompt)
        self.assertNotIn("(cccc)')", self.prompt, "el día de la semana ya no debe salir en inglés")
        self.assertIn("Calendario de referencia", self.prompt)
        self.assertIn("Array.from({ length: 14 }", self.prompt)
        self.assertIn("nunca los calcules por tu cuenta", self.prompt)

    def test_limite_de_consultas_de_horarios(self) -> None:
        self.assertIn("LÍMITE DE CONSULTAS", self.prompt)
        self.assertIn("como máximo 2 veces por mensaje", self.prompt)
        self.assertIn("NO consultes otras fechas salvo que el cliente lo pida", self.prompt)
        # Matriz 2026-12-02: «siguiente día con atención» hizo que Gemini omitiera un sábado con horarios.
        self.assertNotIn("siguiente día con atención", self.prompt)
        self.assertIn("el sábado también puede tener horarios", self.prompt)
        tool = self.nodes["Consultar Horarios Disponibles"]["parameters"]["toolDescription"]
        self.assertIn("no descartes sábados", tool)
        max_iter = self.nodes["Mazda Posventa AI Agent"]["parameters"]["options"]["maxIterations"]
        self.assertGreaterEqual(max_iter, 6, "debe caber: servicios + 2 horarios + respuesta")

    def test_alternativas_de_otra_agencia(self) -> None:
        self.assertIn("service_alternatives.other_branches", self.prompt)
        self.assertIn("al menos una agencia alternativa", self.prompt)
        self.assertIn("nunca inventes agencias", self.prompt)
        # Caso vivo #387: Gemini usó SRV-CORR-OTRO para ofrecer horarios de alineación en SYN-065.
        self.assertIn("PROHIBIDO sustituir el servicio que pidió el cliente por otro código", self.prompt)

    def test_expresion_sigue_bien_formada(self) -> None:
        self.assertTrue(self.prompt.startswith('={{ "'))
        self.assertTrue(self.prompt.rstrip().endswith('parser." }}'))


class RespaldoRetiradoTest(unittest.TestCase):
    """El orquestador de respaldo (lógica del 2026-11-25, inactivo en DEV) se retiró el 2026-12-01."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.wf = json.loads(ORCHESTRATOR.read_text(encoding="utf-8"))
        cls.nodes = {n["name"]: n for n in cls.wf["nodes"]}
        adapter = json.loads((ROOT / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json").read_text(encoding="utf-8"))
        cls.adapter_nodes = {n["name"]: n for n in adapter["nodes"]}

    def test_sin_nodos_ni_llamadas_al_respaldo(self) -> None:
        self.assertNotIn("Consultar Orquestador Respaldo", self.nodes)
        self.assertNotIn("Envolver Respuesta Respaldo", self.nodes)
        self.assertNotIn("webhook/dev/mazda-posventa/orchestrator\"", json.dumps(self.wf))
        names = set(self.nodes)
        for source, outputs in self.wf["connections"].items():
            self.assertIn(source, names)
            for branch in outputs.values():
                for targets in branch:
                    for target in targets or []:
                        self.assertIn(target["node"], names)

    def test_falla_del_agente_va_al_error_manejado(self) -> None:
        error_branch = self.wf["connections"]["Mazda Posventa AI Agent"]["main"][1]
        self.assertEqual([t["node"] for t in error_branch], ["Registrar Error Sanitizado"])
        code = self.nodes["Registrar Error Sanitizado"]["parameters"]["jsCode"]
        self.assertIn("requires_human_approval: false", code)
        self.assertIn("indícame una fecha específica", code)

    def test_adapter_da_mensaje_accionable_ante_503(self) -> None:
        code = self.adapter_nodes["Formatear Error Orquestador"]["parameters"]["jsCode"]
        self.assertIn("Envía tu mensaje de nuevo", code)
        self.assertNotIn("El servicio de orquestación no está disponible temporalmente", code)


VERIFY_DRIVER = r"""
const code = process.argv[1];
const cases = JSON.parse(process.argv[2]);
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const $now = { setZone: () => ({ plus: () => ({ toFormat: () => '2026-12-02' }) }) };
(async () => {
  const out = [];
  for (const c of cases) {
    const calls = [];
    const ctx = { helpers: { httpRequest: async (opts) => {
      calls.push(opts.url);
      if (c.api === 'error') throw new Error('ECONNREFUSED');
      return c.api;
    } } };
    const $input = { first: () => ({ json: { gate_route: 'continue', session_key: 'web:s1', payload: c.payload } }) };
    const r = (await new AsyncFunction('$input', '$now', code).call(ctx, $input, $now))[0].json;
    out.push({ check: r.service_check, calls, message: r.response ? r.response.message_es : null, payload_kept: Boolean(r.payload), extracted: r.response ? r.response.data.extracted : null });
  }
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
"""

NOT_ENABLED = {"service_enabled": False, "total_slots": 0, "service_notice_es": "Alineación y balanceo no está habilitado en Concesionaria ficticia 065. Puedes agendarlo en Concesionaria ficticia 064 (Querétaro).", "service_alternatives": {"other_branches": [{"dealer_code": "SYN-064"}]}}


@unittest.skipUnless(shutil.which("node"), "Node.js no disponible")
class VerificarServicioSolicitadoTest(unittest.TestCase):
    """Verificación determinista antes del agente (casos vivos #395–#399)."""

    @classmethod
    def setUpClass(cls) -> None:
        wf = json.loads(ORCHESTRATOR.read_text(encoding="utf-8"))
        cls.wf = wf
        cls.code = next(n for n in wf["nodes"] if n["name"] == "Verificar Servicio Solicitado")["parameters"]["jsCode"]

    def _run(self, cases: list[dict]) -> list[dict]:
        proc = subprocess.run(["node", "-e", VERIFY_DRIVER, self.code, json.dumps(cases, ensure_ascii=False)],
                              capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        return json.loads(proc.stdout)

    def test_servicio_no_habilitado_responde_sin_gemini_con_alternativas(self) -> None:
        r = self._run([{"payload": {"message": "Quiero agendar alineación y balanceo para mañana", "dealer_code": "SYN-065", "correlation_id": "c1", "idempotency_key": "k1"}, "api": NOT_ENABLED}])[0]
        self.assertEqual(r["check"], "no_habilitado")
        self.assertIn("service_code=SRV-CORR-ALIN", r["calls"][0])
        self.assertIn("SYN-065/availability?date=2026-12-02", r["calls"][0])
        self.assertIn("Concesionaria ficticia 064", r["message"])
        self.assertIsNone(r["extracted"]["slot_id"])
        self.assertIsNone(r["extracted"]["service_code"])

    def test_servicio_habilitado_o_sin_agencia_sigue_al_agente(self) -> None:
        enabled = {"service_enabled": True, "total_slots": 5}
        res = self._run([
            {"payload": {"message": "Quiero revisión de frenos el sábado", "dealer_code": "SYN-064"}, "api": enabled},
            {"payload": {"message": "Quiero alineación", "dealer_code": ""}, "api": NOT_ENABLED},
            {"payload": {"message": "Quiero el servicio de 20,000 km", "dealer_code": "SYN-065"}, "api": NOT_ENABLED},
            {"payload": {"message": "Quiero alineación", "dealer_code": "SYN-065"}, "api": "error"},
        ])
        self.assertEqual([r["check"] for r in res], ["habilitado", "omitida", "omitida", "error_api"])
        self.assertEqual([len(r["calls"]) for r in res], [1, 0, 0, 1])
        self.assertTrue(all(r["payload_kept"] for r in res), "el agente debe recibir el mismo payload")

    def test_codigo_del_formulario_tiene_prioridad_salvo_otro(self) -> None:
        res = self._run([
            {"payload": {"message": "hola", "dealer_code": "SYN-065", "service_code": "SRV-CORR-AC"}, "api": {"service_enabled": True}},
            {"payload": {"message": "hola", "dealer_code": "SYN-065", "service_code": "SRV-CORR-OTRO"}, "api": NOT_ENABLED},
        ])
        self.assertIn("service_code=SRV-CORR-AC", res[0]["calls"][0])
        self.assertEqual(res[1]["check"], "omitida")

    def test_conexiones_switch_verificacion_agente(self) -> None:
        c = self.wf["connections"]
        self.assertEqual(c["Switch Guardia Previa"]["main"][3][0]["node"], "Verificar Servicio Solicitado")
        self.assertEqual(c["Verificar Servicio Solicitado"]["main"][0][0]["node"], "If Servicio No Habilitado")
        self.assertEqual(c["If Servicio No Habilitado"]["main"][0][0]["node"], "Responder Cliente")
        self.assertEqual(c["If Servicio No Habilitado"]["main"][1][0]["node"], "Mazda Posventa AI Agent")


if __name__ == "__main__":
    unittest.main()
