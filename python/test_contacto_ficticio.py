"""El contacto de soporte del prototipo debe ser claramente ficticio.

Hasta el 2026-12-01 los mensajes al cliente, el pie del chat y los correos mostraban un correo con
dominio real de Mazda y teléfonos inventados con formato de número real. El prototipo académico solo
usa datos sintéticos: teléfonos de relleno y el dominio reservado `.invalid` (RFC 2606).
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVOS_DE_CLIENTE = [
    "api/email_service.py",
    "frontend/chat.html",
    "frontend/js/chat.js",
    "n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json",
    "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json",
]
CONTACTO_ANTERIOR = ["soportePostventa@mazda.com.mx", "55 1234 5678", "55 8765 4321"]


class ContactoFicticioTest(unittest.TestCase):
    def test_sin_contacto_anterior_en_mensajes_al_cliente(self) -> None:
        for rel in ARCHIVOS_DE_CLIENTE:
            text = (ROOT / rel).read_text(encoding="utf-8")
            for old in CONTACTO_ANTERIOR:
                with self.subTest(archivo=rel, valor=old):
                    self.assertNotIn(old, text)

    def test_constantes_de_correo_son_ficticias(self) -> None:
        from api.email_service import MAZDA_SUPPORT_EMAIL, MAZDA_SUPPORT_LINE

        self.assertTrue(MAZDA_SUPPORT_EMAIL.endswith(".invalid"))
        self.assertIn("55 0000 0000", MAZDA_SUPPORT_LINE)
        self.assertIn(MAZDA_SUPPORT_EMAIL, MAZDA_SUPPORT_LINE)

    def test_workflows_usan_el_mismo_contacto(self) -> None:
        for rel in ARCHIVOS_DE_CLIENTE[3:]:
            text = json.dumps(json.loads((ROOT / rel).read_text(encoding="utf-8")), ensure_ascii=False)
            with self.subTest(archivo=rel):
                self.assertIn("soporte.posventa@prototipo-mazda.invalid", text)

    def test_el_adapter_no_acepta_el_contacto_como_correo_del_cliente(self) -> None:
        wf = json.loads((ROOT / ARCHIVOS_DE_CLIENTE[4]).read_text(encoding="utf-8"))
        code = next(n for n in wf["nodes"] if n["name"] == "Evaluar Persistencia")["parameters"]["jsCode"]
        # La regla de correos falsos rechaza el dominio reservado .invalid.
        self.assertIn(r"\.invalid$", code)


if __name__ == "__main__":
    unittest.main()
