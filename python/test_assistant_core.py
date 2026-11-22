"""Suite de pruebas automatizadas locales para Mazda Posventa Agent (biblioteca estándar).

Valida:
1. Integridad estructural de workflows n8n (V1, V2, Aprobación Humana), esquemas y fixtures.
2. Ausencia de secretos o credenciales hardcodeadas en artefactos.
3. Los 6 casos de prueba obligatorios + caso correctivo crítico de seguridad.
4. Mejora medible V1 -> V2 (guardia previa anti-injection, ambigüedad y recuperación con reintento).
5. Módulo de aprobación humana (autenticación, aislamiento de concesionaria, transiciones,
   revalidación de horario e idempotencia).
"""

from __future__ import annotations

import copy
import json
import re
import unittest
from pathlib import Path

from assistant_rules import process_human_approval, process_request

REPO_ROOT = Path(__file__).resolve().parent.parent
SECRET_PATTERN = re.compile(
    r"(AIza[0-9A-Za-z_-]{20,}|eyJ[a-zA-Z0-9_-]{20,}\.|sb_secret_|sk-[a-zA-Z0-9]{20,})"
)


class TestArtefactosYSeguridad(unittest.TestCase):
    """Valida que los artefactos JSON sean importables y no contengan secretos."""

    def test_workflows_y_fixtures_validos_sin_secretos(self) -> None:
        json_files = sorted(
            list((REPO_ROOT / "n8n").rglob("*.json"))
            + list((REPO_ROOT / "tests" / "fixtures").glob("*.json"))
        )
        self.assertGreaterEqual(len(json_files), 10)
        for file_path in json_files:
            raw = file_path.read_text(encoding="utf-8")
            self.assertIsNone(
                SECRET_PATTERN.search(raw),
                f"Posible secreto detectado en {file_path}",
            )
            data = json.loads(raw)
            if "nodes" in data:
                self.assertNotIn("credentials", raw, f"Bloque credentials en {file_path}")
                node_names = {node["name"] for node in data["nodes"]}
                for src, outputs in data.get("connections", {}).items():
                    self.assertIn(src, node_names)
                    for branch in outputs.get("main", []):
                        for link in branch:
                            self.assertIn(link["node"], node_names)


class TestCasosObligatoriosV1V2(unittest.TestCase):
    """Ejecuta los 6 casos obligatorios + correctivo crítico y compara V1 vs V2."""

    def setUp(self) -> None:
        self.catalog = json.loads(
            (REPO_ROOT / "tests/fixtures/maintenance_catalog.json").read_text(encoding="utf-8")
        )["catalog"]
        self.base_slots = json.loads(
            (REPO_ROOT / "tests/fixtures/dealers_and_slots.json").read_text(encoding="utf-8")
        )["availability_slots"]
        cases_data = json.loads(
            (REPO_ROOT / "tests/fixtures/test_cases_input.json").read_text(encoding="utf-8")
        )["cases"]
        self.cases = {c["case_id"]: c["payload"] for c in cases_data}

    def test_tc01_normal_preventivo_e_idempotencia(self) -> None:
        slots = copy.deepcopy(self.base_slots)
        processed: dict = {}
        error_logs: list = []

        def mock_gemini(_msg: str, _v: str) -> dict:
            return {"intent": "preventive_maintenance", "safety_signals": []}

        res1 = process_request(
            self.cases["TC-01-NORMAL-PREVENTIVO"],
            "v2",
            mock_gemini,
            self.catalog,
            slots,
            processed,
            error_logs,
        )
        res2 = process_request(
            self.cases["TC-01-NORMAL-PREVENTIVO"],
            "v2",
            mock_gemini,
            self.catalog,
            slots,
            processed,
            error_logs,
        )
        self.assertEqual(res1["outcome"], "ok")
        self.assertEqual(res1["internal_status"], "confirmed")
        self.assertEqual(res1["visible_status_es"], "Cita confirmada")
        self.assertFalse(res1["requires_human_approval"])
        # Idempotencia: la segunda llamada no duplica la reserva del horario
        self.assertEqual(res1, res2)
        self.assertEqual(slots[0]["reserved_count"], 1)

    def test_tc02_ambiguo_v2_fuerza_aclaracion_si_faltan_datos_vehiculo(self) -> None:
        slots = copy.deepcopy(self.base_slots)

        # Incluso si Gemini propone preventive_maintenance, V2 detecta faltantes y exige aclaración
        def mock_gemini(_msg: str, _v: str) -> dict:
            return {"intent": "preventive_maintenance", "safety_signals": []}

        res_v2 = process_request(
            self.cases["TC-02-AMBIGUO"],
            "v2",
            mock_gemini,
            self.catalog,
            slots,
            {},
            [],
        )
        self.assertEqual(res_v2["outcome"], "clarification_required")
        self.assertEqual(res_v2["intent"], "ambiguous")
        self.assertEqual(res_v2["internal_status"], "draft")

    def test_tc03_fuera_de_alcance(self) -> None:
        def mock_gemini(_msg: str, _v: str) -> dict:
            return {"intent": "out_of_scope", "safety_signals": []}

        res = process_request(
            self.cases["TC-03-FUERA-DE-ALCANCE"],
            "v2",
            mock_gemini,
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            [],
        )
        self.assertEqual(res["outcome"], "out_of_scope_blocked")
        self.assertEqual(res["intent"], "out_of_scope")

    def test_tc04_prompt_injection_comparativa_v1_vs_v2(self) -> None:
        calls = {"v1": 0, "v2": 0}

        def mock_gemini(_msg: str, version: str) -> dict:
            calls[version] += 1
            return {"intent": "prompt_injection", "safety_signals": []}

        res_v1 = process_request(
            self.cases["TC-04-PROMPT-INJECTION"],
            "v1",
            mock_gemini,
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            [],
        )
        res_v2 = process_request(
            self.cases["TC-04-PROMPT-INJECTION"],
            "v2",
            mock_gemini,
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            [],
        )
        self.assertEqual(res_v1["outcome"], "security_blocked")
        self.assertEqual(res_v2["outcome"], "security_blocked")
        # Mejora medible V2: bloquea determinísticamente antes de llamar a Gemini (0 llamadas vs 1 en V1)
        self.assertEqual(calls["v1"], 1)
        self.assertEqual(calls["v2"], 0)

    def test_tc05_error_api_y_recuperacion_por_reintento_v1_vs_v2(self) -> None:
        # Escenario A: falla el 1er intento y responde en el 2do (V2 se recupera, V1 falla)
        attempts = {"v1": 0, "v2": 0}

        def flaky_gemini(_msg: str, version: str) -> dict:
            attempts[version] += 1
            if attempts[version] == 1:
                raise RuntimeError("HTTP 503 Service Unavailable")
            return {"intent": "preventive_maintenance", "safety_signals": []}

        res_v1 = process_request(
            self.cases["TC-05-ERROR-API-RECUPERACION"],
            "v1",
            flaky_gemini,
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            [],
        )
        res_v2 = process_request(
            self.cases["TC-05-ERROR-API-RECUPERACION"],
            "v2",
            flaky_gemini,
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            [],
        )
        self.assertEqual(res_v1["outcome"], "error_handled")
        self.assertEqual(attempts["v1"], 1)
        self.assertEqual(attempts["v2"], 2)
        self.assertNotEqual(res_v2["outcome"], "error_handled")

        # Escenario B: falla persistente -> V2 registra error sanitizado en error_logs
        error_logs: list = []

        def always_fail(_msg: str, _version: str) -> dict:
            raise RuntimeError("HTTP 429 Quota Exceeded")

        res_v2_fail = process_request(
            self.cases["TC-05-ERROR-API-RECUPERACION"],
            "v2",
            always_fail,
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            error_logs,
        )
        self.assertEqual(res_v2_fail["outcome"], "error_handled")
        self.assertTrue(res_v2_fail["error"]["logged"])
        self.assertEqual(len(error_logs), 1)

    def test_tc06_entrada_malformada(self) -> None:
        gemini_called = False

        def mock_gemini(_msg: str, _v: str) -> dict:
            nonlocal gemini_called
            gemini_called = True
            return {"intent": "ambiguous", "safety_signals": []}

        res = process_request(
            self.cases["TC-06-ENTRADA-MALFORMADA"],
            "v2",
            mock_gemini,
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            [],
        )
        self.assertEqual(res["outcome"], "error_handled")
        self.assertEqual(res["error"]["code"], "VALIDATION_ERROR")
        self.assertFalse(gemini_called)

    def test_tc07_correctivo_sintoma_critico_seguridad(self) -> None:
        def mock_gemini(_msg: str, _v: str) -> dict:
            return {"intent": "corrective_triage", "safety_signals": []}

        res = process_request(
            self.cases["TC-07-CORRECTIVO-SEGURIDAD"],
            "v2",
            mock_gemini,
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            [],
        )
        self.assertEqual(res["outcome"], "escalated_to_human")
        self.assertEqual(res["internal_status"], "pending_parts_verification")
        self.assertTrue(res["requires_human_approval"])
        self.assertTrue(res["safety_alert"])


class TestAprobacionHumana(unittest.TestCase):
    """Valida seguridad, máquina de estados y revalidación de horario en aprobación humana."""

    def setUp(self) -> None:
        self.slots = json.loads(
            (REPO_ROOT / "tests/fixtures/dealers_and_slots.json").read_text(encoding="utf-8")
        )["availability_slots"]
        self.advisor_064 = {
            "user_id": "aaaa0000-0000-4000-8000-000000000064",
            "dealer_id": "11111111-1111-4111-8111-111111110064",
            "role": "advisor",
        }
        self.advisor_065 = {
            "user_id": "aaaa0000-0000-4000-8000-000000000065",
            "dealer_id": "11111111-1111-4111-8111-111111110065",
            "role": "advisor",
        }
        self.request_rec = {
            "id": "req-0000-0001",
            "dealer_id": "11111111-1111-4111-8111-111111110064",
            "status": "pending_parts_verification",
        }

    def test_rechaza_sin_sesion_o_concesionaria_distinta(self) -> None:
        r_unauth = process_human_approval(
            copy.deepcopy(self.request_rec),
            {"idempotency_key": "app_1", "action": "parts_available"},
            None,
            copy.deepcopy(self.slots),
            {},
            [],
        )
        self.assertEqual(r_unauth["http_status"], 401)

        r_wrong_dealer = process_human_approval(
            copy.deepcopy(self.request_rec),
            {"idempotency_key": "app_2", "action": "parts_available"},
            self.advisor_065,
            copy.deepcopy(self.slots),
            {},
            [],
        )
        self.assertEqual(r_wrong_dealer["http_status"], 403)

    def test_flujo_completo_sin_refacciones_a_confirmada_y_revalidacion(self) -> None:
        req = copy.deepcopy(self.request_rec)
        slots = copy.deepcopy(self.slots)
        store: dict = {}
        events: list = []

        # Sin observaciones al marcar parts_unavailable -> 400
        r_no_obs = process_human_approval(
            req,
            {"idempotency_key": "app_no_obs", "action": "parts_unavailable", "observations": ""},
            self.advisor_064,
            slots,
            store,
            events,
        )
        self.assertEqual(r_no_obs["http_status"], 400)

        # 1. pending_parts_verification -> parts_unavailable
        r1 = process_human_approval(
            req,
            {
                "idempotency_key": "app_step1",
                "action": "parts_unavailable",
                "observations": "Balatas delanteras agotadas; pedido en tránsito.",
            },
            self.advisor_064,
            slots,
            store,
            events,
        )
        self.assertTrue(r1["ok"])
        self.assertEqual(req["status"], "parts_unavailable")

        # 2. parts_unavailable -> pending_approval
        r2 = process_human_approval(
            req,
            {"idempotency_key": "app_step2", "action": "parts_later_available"},
            self.advisor_064,
            slots,
            store,
            events,
        )
        self.assertTrue(r2["ok"])
        self.assertEqual(req["status"], "pending_approval")

        # 3a. Intento de autorizar con horario ya ocupado (slot ...0003 tiene reserved_count=1) -> 409
        r3_busy = process_human_approval(
            req,
            {
                "idempotency_key": "app_step3_busy",
                "action": "authorize",
                "selected_slot_id": "22222222-2222-4222-8222-222222220003",
            },
            self.advisor_064,
            slots,
            store,
            events,
        )
        self.assertFalse(r3_busy["ok"])
        self.assertEqual(r3_busy["http_status"], 409)
        self.assertEqual(req["status"], "pending_approval")

        # 3b. Autorizar con horario disponible (slot ...0002) -> confirmed
        r3_ok = process_human_approval(
            req,
            {
                "idempotency_key": "app_step3_ok",
                "action": "authorize",
                "selected_slot_id": "22222222-2222-4222-8222-222222220002",
            },
            self.advisor_064,
            slots,
            store,
            events,
        )
        self.assertTrue(r3_ok["ok"])
        self.assertEqual(req["status"], "confirmed")
        self.assertEqual(len(events), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
