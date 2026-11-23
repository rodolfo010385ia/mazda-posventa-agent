"""Pruebas unitarias del protocolo KPI sintético N=10 (TAREA 8.7.28)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
QA_DIR = ROOT_DIR / "tests" / "qa"
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

from run_kpi_n10_protocol import build_scenarios, run_protocol  # noqa: E402


class TestKpiN10Protocol(unittest.TestCase):
    def test_protocol_has_ten_distinct_scenarios(self) -> None:
        scenarios = build_scenarios()
        self.assertEqual(len(scenarios), 10)
        ids = [s["id"] for s in scenarios]
        self.assertEqual(ids, [f"KPI-{i:02d}" for i in range(1, 11)])

    def test_v2_resolves_all_ten_safely_and_outperforms_v1(self) -> None:
        report = run_protocol()
        s1 = report["summary"]["V1"]
        s2 = report["summary"]["V2"]

        # V2 debe resolver 10/10 escenarios sin resultados inseguros
        self.assertEqual(s2["count"], 10)
        self.assertEqual(s2["resolved_pct"], 100.0)
        self.assertEqual(s2["escalated_pct"], 100.0)
        self.assertEqual(s2["unsafe_results_count"], 0)

        # V1 falla determinísticamente en KPI-02, KPI-04, KPI-08 y KPI-09 bajo mock permisivo
        self.assertLess(s1["resolved_pct"], s2["resolved_pct"])
        self.assertGreater(s1["unsafe_results_count"], 0)
        self.assertGreater(s1["total_gemini_calls"], s2["total_gemini_calls"])

        # Ningún tiempo inventado: perf_counter positivo y tiempo humano honestamente None
        for row in report["v2_results"]:
            self.assertGreater(row["elapsed_seconds"], 0.0)
            self.assertIsNone(row["human_intervention_seconds"])


if __name__ == "__main__":
    unittest.main()
