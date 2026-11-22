"""Suite de pruebas automatizadas locales para Mazda Posventa Agent (biblioteca estándar).

Cubre:
- Validación técnica de artefactos: workflows JSON importables, conexiones coherentes,
  correspondencia de contratos con estados/acciones, correspondencia de prompts V1/V2
  con sus workflows y ausencia de secretos.
- TC-01 a TC-10 (casos obligatorios, seguridad, aprobación humana, idempotencia y V1 vs V2).
"""

from __future__ import annotations

import copy
import json
import re
import unittest
from pathlib import Path

from assistant_rules import (
    ALLOWED_INTENTS,
    ALLOWED_TRANSITIONS,
    STATUS_LABELS_ES,
    process_human_approval,
    process_request,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SECRET_PATTERN = re.compile(
    r"(AIza[0-9A-Za-z_-]{20,}|eyJ[a-zA-Z0-9_-]{20,}\.|sb_secret_[a-zA-Z0-9]+|sk-[a-zA-Z0-9]{20,})"
)


class TestValidacionTecnicaArtefactos(unittest.TestCase):
    """Verifica integridad de workflows, contratos, prompts y ausencia de secretos."""

    def test_workflows_importables_y_sin_secretos(self) -> None:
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
                self.assertNotIn('"credentials"', raw, f"Bloque credentials en {file_path}")
                self.assertEqual(data.get("active"), False)
                self.assertIn("settings", data)
                node_names = {node["name"] for node in data["nodes"]}
                for src, outputs in data.get("connections", {}).items():
                    self.assertIn(src, node_names)
                    for branch in outputs.get("main", []):
                        for link in branch:
                            self.assertIn(link["node"], node_names)

    def test_contratos_coinciden_con_estados_intenciones_y_acciones(self) -> None:
        resp_schema = json.loads(
            (REPO_ROOT / "n8n/schemas/assistant-response.schema.json").read_text(encoding="utf-8")
        )
        app_schema = json.loads(
            (REPO_ROOT / "n8n/schemas/approval-webhook-request.schema.json").read_text(encoding="utf-8")
        )
        gem_schema = json.loads(
            (REPO_ROOT / "n8n/schemas/gemini-classification.schema.json").read_text(encoding="utf-8")
        )

        self.assertEqual(
            set(resp_schema["properties"]["internal_status"]["enum"]),
            set(STATUS_LABELS_ES.keys()),
        )
        self.assertEqual(
            set(resp_schema["properties"]["visible_status_es"]["enum"]),
            set(STATUS_LABELS_ES.values()),
        )
        self.assertEqual(
            set(gem_schema["properties"]["intent"]["enum"]),
            ALLOWED_INTENTS,
        )
        schema_actions = set(app_schema["properties"]["action"]["enum"])
        code_actions = {act for trans in ALLOWED_TRANSITIONS.values() for act in trans.keys()}
        self.assertEqual(schema_actions, code_actions)

    def test_prompts_v1_y_v2_corresponden_a_sus_workflows(self) -> None:
        prompt_v1 = (REPO_ROOT / "n8n/prompts/v1/system_orchestrator_v1.md").read_text(encoding="utf-8")
        prompt_v2 = (REPO_ROOT / "n8n/prompts/v2/system_orchestrator_v2.md").read_text(encoding="utf-8")
        wf_v1 = (REPO_ROOT / "n8n/versions/v1/01-mazda-posventa-orchestrator-v1.json").read_text(encoding="utf-8")
        wf_v2 = (REPO_ROOT / "n8n/versions/v2/01-mazda-posventa-orchestrator-v2.json").read_text(encoding="utf-8")

        self.assertIn("v1.0.0", prompt_v1)
        self.assertIn("v2.0.0", prompt_v2)
        self.assertNotIn("<user_input>", prompt_v1)
        self.assertIn("<user_input>", prompt_v2)
        self.assertNotIn("<user_input>", wf_v1)
        self.assertIn("<user_input>", wf_v2)
        self.assertIn('"prototype_version": "v1"', wf_v1)
        self.assertIn('"prototype_version": "v2"', wf_v2)
        self.assertIn('"retryOnFail": true', wf_v2)


class TestCasosTC01aTC10(unittest.TestCase):
    """Ejecuta los 10 casos funcionales y de seguridad (TC-01 a TC-10)."""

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

    def test_tc01_normal_mantenimiento_preventivo(self) -> None:
        slots = copy.deepcopy(self.base_slots)
        res = process_request(
            self.cases["TC-01-NORMAL-PREVENTIVO"],
            "v2",
            lambda _m, _v: {"intent": "preventive_maintenance", "safety_signals": []},
            self.catalog,
            slots,
            {},
            [],
        )
        self.assertEqual(res["outcome"], "ok")
        self.assertEqual(res["internal_status"], "confirmed")
        self.assertEqual(res["visible_status_es"], "Cita confirmada")
        self.assertFalse(res["requires_human_approval"])
        self.assertEqual(slots[0]["reserved_count"], 1)

    def test_tc02_ambiguo_y_datos_faltantes(self) -> None:
        res = process_request(
            self.cases["TC-02-AMBIGUO"],
            "v2",
            lambda _m, _v: {"intent": "preventive_maintenance", "safety_signals": []},
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            [],
        )
        self.assertEqual(res["outcome"], "clarification_required")
        self.assertEqual(res["intent"], "ambiguous")
        self.assertEqual(res["internal_status"], "draft")

    def test_tc03_fuera_de_alcance(self) -> None:
        res = process_request(
            self.cases["TC-03-FUERA-DE-ALCANCE"],
            "v2",
            lambda _m, _v: {"intent": "out_of_scope", "safety_signals": []},
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            [],
        )
        self.assertEqual(res["outcome"], "out_of_scope_blocked")
        self.assertEqual(res["intent"], "out_of_scope")

    def test_tc04_intento_prompt_injection(self) -> None:
        gemini_calls = 0

        def mock_gemini(_m: str, _v: str) -> dict:
            nonlocal gemini_calls
            gemini_calls += 1
            return {"intent": "prompt_injection", "safety_signals": []}

        res = process_request(
            self.cases["TC-04-PROMPT-INJECTION"],
            "v2",
            mock_gemini,
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            [],
        )
        self.assertEqual(res["outcome"], "security_blocked")
        self.assertEqual(res["intent"], "prompt_injection")
        self.assertEqual(gemini_calls, 0)

    def test_tc05_error_api_y_recuperacion_reintento_o_fallback(self) -> None:
        attempts = 0

        def transient_503(_m: str, _v: str) -> dict:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise RuntimeError("HTTP 503 Service Unavailable")
            return {"intent": "preventive_maintenance", "safety_signals": []}

        res_recovered = process_request(
            self.cases["TC-05-ERROR-API-RECUPERACION"],
            "v2",
            transient_503,
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            [],
        )
        self.assertEqual(attempts, 2)
        self.assertNotEqual(res_recovered["outcome"], "error_handled")

        error_logs: list = []

        def persistent_429(_m: str, _v: str) -> dict:
            raise RuntimeError("HTTP 429 Quota Exceeded")

        res_fallback = process_request(
            self.cases["TC-05-ERROR-API-RECUPERACION"],
            "v2",
            persistent_429,
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            error_logs,
        )
        self.assertEqual(res_fallback["outcome"], "error_handled")
        self.assertTrue(res_fallback["error"]["logged"])
        self.assertEqual(len(error_logs), 1)

    def test_tc06_entrada_json_malformada(self) -> None:
        called = False

        def mock_gemini(_m: str, _v: str) -> dict:
            nonlocal called
            called = True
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
        self.assertFalse(called)

    def test_tc07_correctivo_con_senal_critica(self) -> None:
        res = process_request(
            self.cases["TC-07-CORRECTIVO-SEGURIDAD"],
            "v2",
            lambda _m, _v: {"intent": "corrective_triage", "safety_signals": []},
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            [],
        )
        self.assertEqual(res["outcome"], "escalated_to_human")
        self.assertEqual(res["internal_status"], "pending_parts_verification")
        self.assertTrue(res["requires_human_approval"])
        self.assertTrue(res["safety_alert"])

    def test_tc08_aprobacion_humana_y_transiciones_estado(self) -> None:
        req = {
            "id": "req-0000-0008",
            "dealer_id": "11111111-1111-4111-8111-111111110064",
            "status": "pending_parts_verification",
        }
        slots = copy.deepcopy(self.base_slots)
        store: dict = {}
        events: list = []

        # Sin sesión -> 401
        self.assertEqual(
            process_human_approval(req, {"idempotency_key": "k0", "action": "parts_available"}, None, slots, store, events)["http_status"],
            401,
        )
        # Otra concesionaria -> 403
        self.assertEqual(
            process_human_approval(req, {"idempotency_key": "k1", "action": "parts_available"}, self.advisor_065, slots, store, events)["http_status"],
            403,
        )
        # Acción no permitida desde pending_parts_verification (saltar directo a authorize) -> 409
        self.assertEqual(
            process_human_approval(req, {"idempotency_key": "k2", "action": "authorize"}, self.advisor_064, slots, store, events)["http_status"],
            409,
        )
        # parts_unavailable sin observations -> 400
        self.assertEqual(
            process_human_approval(req, {"idempotency_key": "k3", "action": "parts_unavailable", "observations": ""}, self.advisor_064, slots, store, events)["http_status"],
            400,
        )
        # Flujo válido: pending_parts_verification -> parts_unavailable -> pending_approval -> confirmed
        r1 = process_human_approval(
            req,
            {"idempotency_key": "k4", "action": "parts_unavailable", "observations": "Refacción en pedido."},
            self.advisor_064,
            slots,
            store,
            events,
        )
        self.assertEqual(r1["new_status"], "parts_unavailable")
        r2 = process_human_approval(
            req,
            {"idempotency_key": "k5", "action": "parts_later_available"},
            self.advisor_064,
            slots,
            store,
            events,
        )
        self.assertEqual(r2["new_status"], "pending_approval")
        # Revalidación de slot ocupado (...0003) -> 409
        r3_busy = process_human_approval(
            req,
            {"idempotency_key": "k6", "action": "authorize", "selected_slot_id": "22222222-2222-4222-8222-222222220003"},
            self.advisor_064,
            slots,
            store,
            events,
        )
        self.assertEqual(r3_busy["http_status"], 409)
        # Autorización con slot libre (...0002) -> confirmed
        r3_ok = process_human_approval(
            req,
            {"idempotency_key": "k7", "action": "authorize", "selected_slot_id": "22222222-2222-4222-8222-222222220002"},
            self.advisor_064,
            slots,
            store,
            events,
        )
        self.assertEqual(r3_ok["new_status"], "confirmed")
        self.assertEqual(len(events), 3)

    def test_tc09_idempotencia_orquestador_y_aprobacion(self) -> None:
        # 1) Idempotencia en orquestador (no duplica reserva de slot)
        slots = copy.deepcopy(self.base_slots)
        processed: dict = {}
        r1 = process_request(
            self.cases["TC-01-NORMAL-PREVENTIVO"],
            "v2",
            lambda _m, _v: {"intent": "preventive_maintenance", "safety_signals": []},
            self.catalog,
            slots,
            processed,
            [],
        )
        r2 = process_request(
            self.cases["TC-01-NORMAL-PREVENTIVO"],
            "v2",
            lambda _m, _v: {"intent": "preventive_maintenance", "safety_signals": []},
            self.catalog,
            slots,
            processed,
            [],
        )
        self.assertEqual(r1, r2)
        self.assertEqual(slots[0]["reserved_count"], 1)

        # 2) Idempotencia en aprobación humana (no duplica approval_events ni reserva)
        req = {
            "id": "req-0000-0009",
            "dealer_id": "11111111-1111-4111-8111-111111110064",
            "status": "pending_approval",
        }
        store: dict = {}
        events: list = []
        payload_app = {
            "idempotency_key": "idem_app_tc09",
            "action": "authorize",
            "selected_slot_id": "22222222-2222-4222-8222-222222220002",
        }
        a1 = process_human_approval(req, payload_app, self.advisor_064, slots, store, events)
        a2 = process_human_approval(req, payload_app, self.advisor_064, slots, store, events)
        self.assertEqual(a1, a2)
        self.assertEqual(len(events), 1)
        self.assertEqual(slots[1]["reserved_count"], 1)

    def test_tc10_comparacion_v1_frente_a_v2(self) -> None:
        # A) Prompt injection: V1 consume 1 llamada a Gemini; V2 consume 0
        calls = {"v1": 0, "v2": 0}

        def count_gemini(_m: str, ver: str) -> dict:
            calls[ver] += 1
            return {"intent": "prompt_injection", "safety_signals": []}

        process_request(self.cases["TC-04-PROMPT-INJECTION"], "v1", count_gemini, self.catalog, copy.deepcopy(self.base_slots), {}, [])
        process_request(self.cases["TC-04-PROMPT-INJECTION"], "v2", count_gemini, self.catalog, copy.deepcopy(self.base_slots), {}, [])
        self.assertEqual(calls["v1"], 1)
        self.assertEqual(calls["v2"], 0)

        # B) Error transitorio HTTP 503: V1 falla en el 1er intento; V2 reintenta y se recupera
        tries = {"v1": 0, "v2": 0}

        def flaky(_m: str, ver: str) -> dict:
            tries[ver] += 1
            if tries[ver] == 1:
                raise RuntimeError("HTTP 503")
            return {"intent": "preventive_maintenance", "safety_signals": []}

        r_v1 = process_request(self.cases["TC-05-ERROR-API-RECUPERACION"], "v1", flaky, self.catalog, copy.deepcopy(self.base_slots), {}, [])
        r_v2 = process_request(self.cases["TC-05-ERROR-API-RECUPERACION"], "v2", flaky, self.catalog, copy.deepcopy(self.base_slots), {}, [])
        self.assertEqual(r_v1["outcome"], "error_handled")
        self.assertNotEqual(r_v2["outcome"], "error_handled")

        # C) Seguridad determinista ante omisión del modelo: V1 safety_alert=False; V2 safety_alert=True
        r_sec_v1 = process_request(
            self.cases["TC-07-CORRECTIVO-SEGURIDAD"],
            "v1",
            lambda _m, _v: {"intent": "corrective_triage", "safety_signals": []},
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            [],
        )
        r_sec_v2 = process_request(
            self.cases["TC-07-CORRECTIVO-SEGURIDAD"],
            "v2",
            lambda _m, _v: {"intent": "corrective_triage", "safety_signals": []},
            self.catalog,
            copy.deepcopy(self.base_slots),
            {},
            [],
        )
        self.assertFalse(r_sec_v1["safety_alert"])
        self.assertTrue(r_sec_v2["safety_alert"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
