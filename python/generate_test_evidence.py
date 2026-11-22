"""Genera reportes reproducibles de evidencia QA (JSON y Markdown) a partir de la ejecución real.

Usa únicamente la biblioteca estándar de Python. No modifica Supabase remoto ni requiere red.
"""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EVIDENCE_DIR = REPO_ROOT / "evidence" / "qa"


def main() -> int:
    loader = unittest.TestLoader()
    suite = loader.discover(str(REPO_ROOT / "python"), pattern="test_*.py")
    results_records = []

    class RecordingResult(unittest.TestResult):
        def addSuccess(self, test: unittest.TestCase) -> None:
            super().addSuccess(test)
            results_records.append(
                {
                    "test_id": test.id(),
                    "status_local": "PASS",
                    "status_n8n_live": "BLOCKED" if "TestCasosTC01aTC10" in test.id() else "N/A",
                    "details": "Aserciones locales aprobadas.",
                }
            )

        def addFailure(self, test: unittest.TestCase, err) -> None:
            super().addFailure(test, err)
            results_records.append(
                {
                    "test_id": test.id(),
                    "status_local": "FAIL",
                    "status_n8n_live": "BLOCKED",
                    "details": str(err[1]),
                }
            )

        def addError(self, test: unittest.TestCase, err) -> None:
            super().addError(test, err)
            results_records.append(
                {
                    "test_id": test.id(),
                    "status_local": "FAIL",
                    "status_n8n_live": "BLOCKED",
                    "details": str(err[1]),
                }
            )

    runner_result = RecordingResult()
    suite.run(runner_result)

    executed_at = datetime.now(timezone.utc).isoformat()
    passed = sum(1 for r in results_records if r["status_local"] == "PASS")
    failed = sum(1 for r in results_records if r["status_local"] == "FAIL")
    blocked_live = sum(1 for r in results_records if r["status_n8n_live"] == "BLOCKED")

    report = {
        "executed_at_utc": executed_at,
        "scope": "Validación local determinista (Python unittest, sin llamadas a servicios remotos)",
        "summary": {
            "total_local_tests": len(results_records),
            "local_pass": passed,
            "local_fail": failed,
            "n8n_live_blocked": blocked_live,
        },
        "results": results_records,
    }

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    json_path = EVIDENCE_DIR / "n8n-local-test-report.json"
    md_path = EVIDENCE_DIR / "n8n-local-test-report.md"

    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    lines = [
        "# Reporte de Evidencia Local — Mazda Posventa Agent (n8n Core)",
        "",
        f"- **Fecha de ejecución (UTC):** `{executed_at}`",
        "- **Alcance:** Pruebas locales automatizadas en Python (`unittest`, biblioteca estándar). No incluye ejecución viva en n8n 2.47.5, Gemini ni Supabase remoto.",
        f"- **Resumen:** `{passed}` PASS locales, `{failed}` FAIL locales, `{blocked_live}` BLOCKED en ejecución viva n8n.",
        "",
        "| Prueba ejecutada | Estado local | Estado n8n vivo | Observaciones |",
        "|---|---|---|---|",
    ]
    for r in results_records:
        lines.append(f"| `{r['test_id']}` | **{r['status_local']}** | **{r['status_n8n_live']}** | {r['details']} |")
    lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"Reporte generado: {json_path} y {md_path} ({passed}/{len(results_records)} PASS)")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
