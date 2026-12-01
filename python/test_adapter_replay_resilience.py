"""Contrato del lookup de replay en el Multichannel Adapter.

Si la consulta de replay falla (API caída, timeout o credencial inválida), el mensaje
debe seguir la ruta normal del orquestador en vez de detener la ejecución y dejar
al cliente sin respuesta. La RPC de draft conserva la validación idempotente.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json"
LOOKUP = "Consultar Replay Persistido"
ORCHESTRATOR = "Llamar Orquestador Central"


class AdapterReplayResilienceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = json.loads(ADAPTER.read_text(encoding="utf-8"))
        cls.nodes = {n["name"]: n for n in cls.workflow["nodes"]}

    def test_lookup_envia_la_clave_solo_en_el_cuerpo_json(self):
        params = self.nodes[LOOKUP]["parameters"]
        self.assertEqual(params["method"], "POST")
        self.assertNotIn("idempotency_key", params["url"])
        self.assertNotIn("queryParameters", params)
        self.assertNotIn("sendQuery", params)
        self.assertTrue(params["sendBody"])
        self.assertEqual(params["specifyBody"], "json")
        self.assertIn("$('Normalizar Contrato Multicanal').first().json.normalized.idempotency_key", params["jsonBody"])
        self.assertEqual(params["authentication"], "genericCredentialType")
        self.assertEqual(params["genericAuthType"], "httpHeaderAuth")
        self.assertEqual(params["options"]["timeout"], 8000)

    def test_lookup_tiene_salida_de_error(self):
        self.assertEqual(self.nodes[LOOKUP].get("onError"), "continueErrorOutput")

    def test_salida_de_error_continua_al_orquestador(self):
        outputs = self.workflow["connections"][LOOKUP]["main"]
        self.assertEqual(len(outputs), 2)
        self.assertEqual([c["node"] for c in outputs[0]], ["If Replay Encontrado"])
        self.assertEqual([c["node"] for c in outputs[1]], [ORCHESTRATOR])

    def test_if_replay_tolera_respuesta_sin_found(self):
        cond = self.nodes["If Replay Encontrado"]["parameters"]["conditions"]["conditions"][0]
        self.assertEqual(cond["leftValue"], "={{ $json.found === true }}")

    def test_orquestador_no_depende_del_item_de_entrada(self):
        body = self.nodes[ORCHESTRATOR]["parameters"]["jsonBody"]
        self.assertIn("$('Normalizar Contrato Multicanal')", body)

    def test_lookup_no_incluye_credenciales_exportadas(self):
        self.assertNotIn("credentials", self.nodes[LOOKUP])


if __name__ == "__main__":
    unittest.main()
