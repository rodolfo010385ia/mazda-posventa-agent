"""Pruebas unitarias deterministas para `scripts/codex_agy_orchestrator.py`."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import codex_agy_orchestrator as orch  # noqa: E402


class TestCodexAgyOrchestrator(unittest.TestCase):
    """Valida reglas de seguridad, parseo JSON, circuit breaker y flujo por rondas."""

    def _make_fake_runner(
        self,
        *,
        branch: str = "fix/approval-confirmation-v27",
        codex_turns: list[dict] | None = None,
        agy_turns: list[dict] | None = None,
        verify_rc: int = 0,
        timeout_on_codex: bool = False,
    ):
        codex_iter = iter(codex_turns or [])
        agy_iter = iter(agy_turns or [])
        calls: list[list[str]] = []

        def runner(cmd: list[str], cwd: Path, timeout_seconds: int) -> orch.CommandResult:
            calls.append(cmd)
            if cmd[:2] == ["git", "-C"] and "rev-parse" in cmd:
                if "--abbrev-ref" in cmd:
                    return orch.CommandResult(0, f"{branch}\n", "")
                return orch.CommandResult(0, "deadbeef1234\n", "")

            if "exec" in cmd:
                if timeout_on_codex:
                    return orch.CommandResult(124, "", "timeout", timed_out=True)
                payload = next(codex_iter)
                out_idx = cmd.index("--output-last-message") + 1
                Path(cmd[out_idx]).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                return orch.CommandResult(0, json.dumps(payload, ensure_ascii=False), "")

            if any(arg == "--print" or arg.startswith("--print=") for arg in cmd):
                payload = next(agy_iter)
                # Simula sobre JSON emitido por `agy --output-format json`
                envelope = {"structured_output": payload}
                return orch.CommandResult(0, json.dumps(envelope, ensure_ascii=False), "")

            if cmd[:2] == ["/bin/zsh", "-lc"]:
                return orch.CommandResult(verify_rc, "verify output", "" if verify_rc == 0 else "verify fail")

            raise AssertionError(f"Comando inesperado en prueba: {cmd}")

        return runner, calls

    def test_extract_json_handles_envelope_and_fences(self) -> None:
        direct = orch.extract_json_payload('{"status": "APPROVED", "summary_es": "ok"}')
        self.assertEqual(direct["status"], "APPROVED")

        fenced = orch.extract_json_payload(
            'Texto previo\n```json\n{"status": "NEEDS_FIX", "summary_es": "ajustar"}\n```\n'
        )
        self.assertEqual(fenced["status"], "NEEDS_FIX")

        wrapped = orch.extract_json_payload(
            json.dumps({"result": json.dumps({"status": "READY_FOR_REVIEW", "summary_es": "listo"})})
        )
        self.assertEqual(wrapped["status"], "READY_FOR_REVIEW")

        agy_success_envelope = orch.extract_json_payload(
            json.dumps(
                {
                    "status": "SUCCESS",
                    "response": json.dumps({"status": "READY_FOR_REVIEW", "summary_es": "listo agy"}),
                }
            )
        )
        self.assertEqual(agy_success_envelope["status"], "READY_FOR_REVIEW")

    def test_protected_branch_main_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp) / "repo"
            workdir.mkdir()
            state_dir = Path(tmp) / "state"
            runner, _ = self._make_fake_runner(branch="main")
            cfg = orch.OrchestratorConfig(
                workdir=workdir,
                goal="Probar bloqueo",
                state_dir=state_dir,
                codex_bin="/bin/echo",
                agy_bin="/bin/echo",
            )
            rc, state = orch.run_orchestration(cfg, runner=runner)
            self.assertEqual(rc, orch.EXIT_ERROR)
            self.assertEqual(state["final_status"], "ERROR")
            self.assertIn("main", state["final_reason_es"])

    def test_needs_fix_then_agy_then_approved_converges(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp) / "wt"
            workdir.mkdir()
            state_dir = Path(tmp) / "state"
            codex_turns = [
                {
                    "status": "NEEDS_FIX",
                    "summary_es": "Falta cancelar outbox en Camino B",
                    "blocking_reason_es": None,
                    "findings": [
                        {
                            "id": "P1-02",
                            "severity": "P1",
                            "title": "Outbox activa tras expiración",
                            "details": "create_slot_hold debe cancelar outbox",
                            "files": ["supabase/migrations/20261124001600.sql"],
                            "verification_criteria": "pgTAP y concurrencia en verde",
                        }
                    ],
                    "required_checks": ["pgtap", "concurrency"],
                },
                {
                    "status": "APPROVED",
                    "summary_es": "Hallazgos P1 resueltos y verificados.",
                    "blocking_reason_es": None,
                    "findings": [],
                    "required_checks": ["pgtap", "concurrency"],
                },
            ]
            agy_turns = [
                {
                    "status": "READY_FOR_REVIEW",
                    "summary_es": "Corregido Camino B y verificadas pruebas.",
                    "blocking_reason_es": None,
                    "commit_sha": "abc1234",
                    "migration_files": ["supabase/migrations/20261124001600.sql"],
                    "checks_executed": [
                        {"name": "pgtap", "command": "supabase test db", "passed": True, "summary": "312/312 PASS"}
                    ],
                    "addressed_findings": ["P1-02"],
                    "residual_risks": [],
                }
            ]
            runner, calls = self._make_fake_runner(codex_turns=codex_turns, agy_turns=agy_turns, verify_rc=0)
            cfg = orch.OrchestratorConfig(
                workdir=workdir,
                goal="Resolver P1",
                state_dir=state_dir,
                max_rounds=4,
                codex_bin="/bin/echo",
                agy_bin="/bin/echo",
                verify_cmd="echo ok",
            )
            rc, state = orch.run_orchestration(cfg, runner=runner)
            self.assertEqual(rc, orch.EXIT_APPROVED)
            self.assertEqual(state["final_status"], "APPROVED")
            self.assertEqual([r["actor"] for r in state["rounds"]], ["codex", "agy", "codex"])
            self.assertTrue((state_dir / "FINAL_REPORT.md").is_file())
            self.assertTrue((state_dir / "round-00-verify.log").is_file())
            self.assertTrue((state_dir / "round-02-verify.log").is_file())
            # Verifica que Codex siempre corrió en sandbox read-only
            codex_cmds = [c for c in calls if "exec" in c]
            self.assertEqual(len(codex_cmds), 2)
            for c in codex_cmds:
                self.assertIn("read-only", c)

    def test_p0_finding_triggers_blocked_circuit_breaker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp) / "wt"
            workdir.mkdir()
            state_dir = Path(tmp) / "state"
            codex_turns = [
                {
                    "status": "NEEDS_FIX",
                    "summary_es": "Bypass de privilegios detectado",
                    "blocking_reason_es": None,
                    "findings": [
                        {
                            "id": "P0-01",
                            "severity": "P0",
                            "title": "DML expuesto a anon",
                            "details": "Se requiere decisión urgente",
                            "files": ["supabase/migrations/016.sql"],
                            "verification_criteria": "0 grants",
                        }
                    ],
                    "required_checks": ["pgtap"],
                }
            ]
            runner, _ = self._make_fake_runner(codex_turns=codex_turns)
            cfg = orch.OrchestratorConfig(
                workdir=workdir,
                goal="Auditar V2.7",
                state_dir=state_dir,
                codex_bin="/bin/echo",
                agy_bin="/bin/echo",
            )
            rc, state = orch.run_orchestration(cfg, runner=runner)
            self.assertEqual(rc, orch.EXIT_BLOCKED)
            self.assertEqual(state["final_status"], "BLOCKED")
            self.assertEqual(len(state["rounds"]), 1)

    def test_verify_command_failure_stops_before_codex(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp) / "wt"
            workdir.mkdir()
            state_dir = Path(tmp) / "state"
            agy_turns = [
                {
                    "status": "READY_FOR_REVIEW",
                    "summary_es": "Cambio aplicado",
                    "blocking_reason_es": None,
                    "commit_sha": "abc1234",
                    "migration_files": [],
                    "checks_executed": [],
                    "addressed_findings": [],
                    "residual_risks": [],
                }
            ]
            runner, calls = self._make_fake_runner(agy_turns=agy_turns, verify_rc=1)
            cfg = orch.OrchestratorConfig(
                workdir=workdir,
                goal="Probar fallo verificador",
                state_dir=state_dir,
                start_with="agy",
                codex_bin="/bin/echo",
                agy_bin="/bin/echo",
                verify_cmd="false",
            )
            rc, state = orch.run_orchestration(cfg, runner=runner)
            self.assertEqual(rc, orch.EXIT_BLOCKED)
            self.assertFalse(any("exec" in c for c in calls))

    def test_max_rounds_reached(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp) / "wt"
            workdir.mkdir()
            state_dir = Path(tmp) / "state"
            codex_turns = [
                {
                    "status": "NEEDS_FIX",
                    "summary_es": "Sigue pendiente P1",
                    "blocking_reason_es": None,
                    "findings": [
                        {
                            "id": "P1-99",
                            "severity": "P1",
                            "title": "Pendiente",
                            "details": "Detalle",
                            "files": [],
                            "verification_criteria": "Check",
                        }
                    ],
                    "required_checks": [],
                }
            ]
            agy_turns = [
                {
                    "status": "READY_FOR_REVIEW",
                    "summary_es": "Intento 1",
                    "blocking_reason_es": None,
                    "commit_sha": "abc1234",
                    "migration_files": [],
                    "checks_executed": [],
                    "addressed_findings": [],
                    "residual_risks": [],
                }
            ]
            runner, _ = self._make_fake_runner(codex_turns=codex_turns, agy_turns=agy_turns)
            cfg = orch.OrchestratorConfig(
                workdir=workdir,
                goal="Limite rondas",
                state_dir=state_dir,
                max_rounds=2,
                codex_bin="/bin/echo",
                agy_bin="/bin/echo",
            )
            rc, state = orch.run_orchestration(cfg, runner=runner)
            self.assertEqual(rc, orch.EXIT_MAX_ROUNDS)
            self.assertEqual(state["final_status"], "MAX_ROUNDS_REACHED")
            self.assertEqual(len(state["rounds"]), 2)

    def test_timeout_returns_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp) / "wt"
            workdir.mkdir()
            state_dir = Path(tmp) / "state"
            runner, _ = self._make_fake_runner(timeout_on_codex=True)
            cfg = orch.OrchestratorConfig(
                workdir=workdir,
                goal="Timeout",
                state_dir=state_dir,
                codex_bin="/bin/echo",
                agy_bin="/bin/echo",
            )
            rc, state = orch.run_orchestration(cfg, runner=runner)
            self.assertEqual(rc, orch.EXIT_ERROR)
            self.assertEqual(state["final_status"], "ERROR")


if __name__ == "__main__":
    unittest.main()
