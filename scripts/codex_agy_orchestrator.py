#!/usr/bin/env python3
"""Orquestador autónomo por rondas entre Codex CLI (`codex exec`) y Antigravity CLI (`agy --print`).

Permite iterar ciclos auditoría ↔ corrección sobre un worktree Git aislado (por ejemplo
`/tmp/mazda-posventa-approval-v27` en rama `fix/approval-confirmation-v27`) sin intervención
manual del usuario, deteniéndose únicamente cuando:
  - Codex aprueba (`status == "APPROVED"` sin hallazgos P0/P1),
  - Cualquiera de los agentes reporta un bloqueo (`status == "BLOCKED"` o hallazgo `P0`),
  - Falla la verificación determinista obligatoria (`--verify-cmd`), o
  - Se alcanza `--max-rounds` sin converger.

Solo utiliza biblioteca estándar de Python. No modifica ni hace push/merge a `main`.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import datetime as dt
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, Callable


REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = REPO_ROOT / "scripts" / "schemas"
CODEX_SCHEMA_PATH = SCHEMAS_DIR / "codex-review.schema.json"
AGY_SCHEMA_PATH = SCHEMAS_DIR / "agy-fix.schema.json"

PROTECTED_BRANCHES = frozenset({"main", "master"})
VALID_CODEX_STATUSES = frozenset({"APPROVED", "NEEDS_FIX", "BLOCKED"})
VALID_AGY_STATUSES = frozenset({"READY_FOR_REVIEW", "BLOCKED"})
VALID_SEVERITIES = frozenset({"P0", "P1", "P2", "INFO"})

EXIT_APPROVED = 0
EXIT_BLOCKED = 2
EXIT_ERROR = 3
EXIT_MAX_ROUNDS = 4


@dataclass
class CommandResult:
    """Resultado de ejecución de un subproceso."""

    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False


CommandRunner = Callable[[list[str], Path, int], CommandResult]


@dataclass
class OrchestratorConfig:
    """Configuración inmutable de una corrida del orquestador."""

    workdir: Path
    goal: str
    state_dir: Path
    start_with: str = "codex"
    max_rounds: int = 4
    timeout_seconds: int = 900
    codex_bin: str = "codex"
    agy_bin: str = "agy"
    codex_model: str | None = None
    codex_effort: str | None = None
    agy_model: str | None = None
    agy_mode: str = "accept-edits"
    agy_effort: str | None = None
    agy_skip_permissions: bool = False
    extra_dirs: list[Path] = field(default_factory=list)
    verify_cmd: str | None = None
    verify_cwd: Path | None = None
    stop_on_p0: bool = True
    require_clean_approval_without_p1: bool = True
    dry_run: bool = False


def default_command_runner(cmd: list[str], cwd: Path, timeout_seconds: int) -> CommandResult:
    """Ejecuta un subproceso capturando stdout/stderr con límite de tiempo."""
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        return CommandResult(returncode=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)
    except subprocess.TimeoutExpired as exc:
        return CommandResult(
            returncode=124,
            stdout=exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
            stderr=exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or ""),
            timed_out=True,
        )


def resolve_binary(name_or_path: str) -> str | None:
    """Resuelve la ruta ejecutable de un binario en PATH o ubicaciones estándar de usuario."""
    candidate = Path(name_or_path)
    if candidate.is_file():
        return str(candidate)
    found = shutil.which(name_or_path)
    if found:
        return found
    local_bin = Path.home() / ".local" / "bin" / name_or_path
    if local_bin.is_file():
        return str(local_bin)
    return None


def inspect_git_branch(workdir: Path, runner: CommandRunner = default_command_runner) -> tuple[str, str]:
    """Obtiene la rama actual y el HEAD SHA del workdir; rechaza ramas protegidas."""
    br = runner(["git", "-C", str(workdir), "rev-parse", "--abbrev-ref", "HEAD"], workdir, 15)
    if br.returncode != 0:
        raise RuntimeError(f"No se pudo consultar la rama Git en {workdir}: {br.stderr.strip()}")
    branch = br.stdout.strip()
    if branch in PROTECTED_BRANCHES:
        raise ValueError(
            f"Bloqueado por seguridad (AGENTS.md): no se permite ejecutar el orquestador sobre la rama protegida '{branch}'."
        )

    hd = runner(["git", "-C", str(workdir), "rev-parse", "HEAD"], workdir, 15)
    if hd.returncode != 0:
        raise RuntimeError(f"No se pudo consultar HEAD en {workdir}: {hd.stderr.strip()}")
    return branch, hd.stdout.strip()


def run_preflight(config: OrchestratorConfig, runner: CommandRunner = default_command_runner) -> dict[str, Any]:
    """Verifica prerequisitos antes de iniciar rondas entre Codex y Antigravity."""
    errors: list[str] = []
    if not config.workdir.is_dir():
        errors.append(f"El workdir no existe: {config.workdir}")

    if not CODEX_SCHEMA_PATH.is_file() or not AGY_SCHEMA_PATH.is_file():
        errors.append(f"Faltan esquemas JSON en {SCHEMAS_DIR}")

    codex_path = resolve_binary(config.codex_bin)
    agy_path = resolve_binary(config.agy_bin)
    if not codex_path:
        errors.append(
            "No se encontró el binario 'codex'. Instálalo con `npm install -g @openai/codex` y autentica con `codex login`."
        )
    if not agy_path:
        errors.append("No se encontró el binario 'agy'. Verifica que ~/.local/bin/agy esté disponible.")

    branch = ""
    head_sha = ""
    if config.workdir.is_dir():
        try:
            branch, head_sha = inspect_git_branch(config.workdir, runner=runner)
        except Exception as exc:
            errors.append(str(exc))

    return {
        "ok": len(errors) == 0,
        "codex_path": codex_path,
        "agy_path": agy_path,
        "branch": branch,
        "head_sha": head_sha,
        "errors": errors,
    }


def extract_json_payload(raw_text: str) -> dict[str, Any]:
    """Extrae un objeto JSON desde texto plano, bloques ```json o sobre de `agy --output-format json`."""
    cleaned = raw_text.strip()
    if not cleaned:
        raise ValueError("Salida vacía; no contiene JSON.")

    def _unwrap(obj: Any) -> dict[str, Any]:
        if isinstance(obj, dict):
            valid_agent_statuses = VALID_CODEX_STATUSES | VALID_AGY_STATUSES
            if obj.get("status") in valid_agent_statuses:
                return obj
            for key in ("structured_output", "output", "result", "response", "final_message"):
                if key in obj and obj[key] is not None:
                    inner = obj[key]
                    if isinstance(inner, dict):
                        try:
                            return _unwrap(inner)
                        except ValueError:
                            continue
                    if isinstance(inner, str) and inner.strip():
                        try:
                            return extract_json_payload(inner)
                        except ValueError:
                            continue
            if "status" in obj:
                if obj.get("status") == "SUCCESS" and not str(obj.get("response", "")).strip():
                    denied = obj.get("denied_actions")
                    if denied:
                        raise ValueError(
                            f"El agente devolvió response vacío con acciones denegadas: {denied}. "
                            "Usa --agy-mode auto o --agy-skip-permissions en worktrees aislados."
                        )
                    raise ValueError("El agente devolvió status='SUCCESS' pero response vacío.")
                return obj
        raise ValueError("El objeto JSON no contiene el campo esperado 'status'.")

    try:
        parsed = json.loads(cleaned)
        return _unwrap(parsed)
    except json.JSONDecodeError:
        pass

    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if fence_match:
        parsed = json.loads(fence_match.group(1))
        return _unwrap(parsed)

    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        parsed = json.loads(cleaned[first_brace : last_brace + 1])
        return _unwrap(parsed)

    raise ValueError("No se encontró un objeto JSON válido en la salida del agente.")


def validate_codex_review(data: dict[str, Any]) -> dict[str, Any]:
    """Valida el contrato mínimo del dictamen emitido por Codex."""
    status = data.get("status")
    if status not in VALID_CODEX_STATUSES:
        raise ValueError(f"Estado inválido en dictamen Codex: {status!r}")
    if not isinstance(data.get("summary_es"), str) or not data["summary_es"].strip():
        raise ValueError("Falta 'summary_es' en dictamen Codex.")
    findings = data.get("findings")
    if not isinstance(findings, list):
        raise ValueError("El campo 'findings' de Codex debe ser una lista.")
    for item in findings:
        if not isinstance(item, dict) or item.get("severity") not in VALID_SEVERITIES:
            raise ValueError(f"Hallazgo inválido en dictamen Codex: {item!r}")
    if not isinstance(data.get("required_checks"), list):
        raise ValueError("El campo 'required_checks' debe ser una lista.")
    return data


def validate_agy_report(data: dict[str, Any]) -> dict[str, Any]:
    """Valida el contrato mínimo del reporte emitido por Antigravity."""
    status = data.get("status")
    if status not in VALID_AGY_STATUSES:
        raise ValueError(f"Estado inválido en reporte Antigravity: {status!r}")
    if not isinstance(data.get("summary_es"), str) or not data["summary_es"].strip():
        raise ValueError("Falta 'summary_es' en reporte Antigravity.")
    for list_field in ("migration_files", "checks_executed", "addressed_findings", "residual_risks"):
        if not isinstance(data.get(list_field), list):
            raise ValueError(f"El campo '{list_field}' de Antigravity debe ser una lista.")
    return data


def build_codex_command(
    config: OrchestratorConfig,
    codex_bin: str,
    prompt: str,
    output_file: Path,
) -> list[str]:
    """Construye la invocación `codex exec` en modo solo lectura con esquema estructurado."""
    cmd = [
        codex_bin,
        "exec",
        "-C",
        str(config.workdir),
        "--sandbox",
        "read-only",
        "--ephemeral",
        "--output-schema",
        str(CODEX_SCHEMA_PATH),
        "--output-last-message",
        str(output_file),
    ]
    if config.codex_model:
        cmd.extend(["-m", config.codex_model])
    if config.codex_effort:
        cmd.extend(["-c", f'model_reasoning_effort="{config.codex_effort}"'])
    cmd.append(prompt)
    return cmd


def build_agy_command(
    config: OrchestratorConfig,
    agy_bin: str,
    prompt: str,
) -> list[str]:
    """Construye la invocación `agy --print` con esquema JSON estricto."""
    cmd = [
        agy_bin,
        "--output-format",
        "json",
        "--json-schema",
        str(AGY_SCHEMA_PATH),
        "--mode",
        config.agy_mode,
        "--disable-slash-commands",
    ]
    if config.agy_model:
        cmd.extend(["--model", config.agy_model])
    if config.agy_effort:
        cmd.extend(["--effort", config.agy_effort])
    if config.agy_skip_permissions:
        cmd.append("--dangerously-skip-permissions")
    for extra_dir in config.extra_dirs:
        cmd.extend(["--add-dir", str(extra_dir)])
    cmd.append(f"--print={prompt}")
    return cmd


def build_codex_prompt(
    config: OrchestratorConfig,
    round_num: int,
    branch: str,
    head_sha: str,
    last_agy_report: dict[str, Any] | None,
    verify_summary: str | None,
) -> str:
    """Genera el prompt autocontenido de auditoría para Codex."""
    prev_block = (
        json.dumps(last_agy_report, ensure_ascii=False, indent=2)
        if last_agy_report is not None
        else "Primera auditoría de esta corrida (sin turno previo de Antigravity)."
    )
    verify_block = verify_summary or "No se ejecutó comando verificador externo en esta ronda."
    return (
        f"Eres el auditor independiente (Codex) en la ronda {round_num}/{config.max_rounds}.\n"
        f"Worktree objetivo: {config.workdir}\n"
        f"Rama: {branch} (HEAD: {head_sha})\n\n"
        f"Objetivo de la iteración:\n{config.goal}\n\n"
        "Reglas estrictas:\n"
        "- Audita únicamente los archivos reales del worktree y las evidencias verificables; estás en modo solo lectura.\n"
        "- Si no hay hallazgos P0 ni P1 bloqueantes y las pruebas requeridas respaldan el contrato, responde status='APPROVED'.\n"
        "- Si hay defectos técnicos corregibles dentro del alcance autorizado, responde status='NEEDS_FIX' con findings accionables.\n"
        "- Si existe un riesgo P0, contradicción con AGENTS.md/DECISIONES_TECNICAS.md, necesidad de decisión humana de negocio o de tocar main/Supabase remoto, responde status='BLOCKED' explicando blocking_reason_es.\n"
        "- Responde en español dentro de los campos de texto y cumple estrictamente el JSON Schema.\n\n"
        f"Último reporte de Antigravity:\n{prev_block}\n\n"
        f"Salida real del verificador determinista del orquestador:\n{verify_block}\n"
    )


def build_agy_prompt(
    config: OrchestratorConfig,
    round_num: int,
    branch: str,
    head_sha: str,
    codex_review: dict[str, Any] | None,
) -> str:
    """Genera el prompt autocontenido de corrección y pruebas para Antigravity."""
    review_block = (
        json.dumps(codex_review, ensure_ascii=False, indent=2)
        if codex_review is not None
        else "Primera ejecución de corrección (sin dictamen previo de Codex en esta corrida)."
    )
    return (
        f"Eres el agente implementador/verificador (Antigravity) en la ronda {round_num}/{config.max_rounds}.\n"
        f"Worktree objetivo: {config.workdir}\n"
        f"Rama: {branch} (HEAD: {head_sha})\n\n"
        f"Objetivo de la iteración:\n{config.goal}\n\n"
        "Reglas estrictas (AGENTS.md):\n"
        "- Trabaja exclusivamente dentro del worktree indicado; prohibido tocar main, hacer push/PR/merge o modificar Supabase remoto.\n"
        "- Atiende los hallazgos P1/P2 del dictamen de Codex mediante migración forward-only (sin reescribir migraciones ya aplicadas si el flujo lo exige), actualiza pruebas y ejecuta las validaciones locales correspondientes.\n"
        "- Haz commit local en la rama de trabajo al terminar.\n"
        "- Si detectas un riesgo P0, pérdida de datos, incompatibilidad arquitectónica o necesidad de decisión del usuario, responde status='BLOCKED' detallando blocking_reason_es.\n"
        "- No declares aprobada la versión (solo Codex aprueba). Responde cumpliendo estrictamente el JSON Schema.\n\n"
        f"Dictamen de Codex a resolver:\n{review_block}\n"
    )


def evaluate_codex_decision(
    review: dict[str, Any],
    stop_on_p0: bool = True,
    require_clean_approval_without_p1: bool = True,
) -> tuple[str, str]:
    """Evalúa el dictamen de Codex aplicando las reglas deterministas de parada.

    Retorna `(decision, reason_es)` donde decision es `APPROVED`, `BLOCKED` o `CONTINUE`.
    """
    findings = review.get("findings", [])
    has_p0 = any(f.get("severity") == "P0" for f in findings)
    has_p1 = any(f.get("severity") == "P1" for f in findings)

    if review["status"] == "BLOCKED":
        return "BLOCKED", review.get("blocking_reason_es") or review["summary_es"]

    if stop_on_p0 and has_p0:
        p0_titles = ", ".join(f.get("id", "P0") for f in findings if f.get("severity") == "P0")
        return "BLOCKED", f"Hallazgo crítico P0 detectado por Codex ({p0_titles}): {review['summary_es']}"

    if review["status"] == "APPROVED":
        if require_clean_approval_without_p1 and (has_p0 or has_p1):
            return "CONTINUE", "Codex marcó APPROVED pero aún reporta hallazgos P0/P1; se requiere nueva ronda."
        return "APPROVED", review["summary_es"]

    return "CONTINUE", review["summary_es"]


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_final_report(state_dir: Path, state: dict[str, Any]) -> None:
    lines = [
        f"# Reporte Final del Orquestador Codex ↔ Antigravity",
        "",
        f"- **Estado final:** `{state['final_status']}` (código `{state['exit_code']}`)",
        f"- **Motivo:** {state['final_reason_es']}",
        f"- **Worktree:** `{state['workdir']}`",
        f"- **Rama:** `{state['branch']}` (HEAD final: `{state['final_head_sha']}`)",
        f"- **Rondas ejecutadas:** `{len(state['rounds'])}` / `{state['max_rounds']}`",
        "",
        "## Historial de rondas",
        "",
    ]
    for item in state["rounds"]:
        lines.append(
            f"- Ronda {item['round']} (`{item['actor']}`): `{item['status']}` — {item['summary_es']}"
        )
    (state_dir / "FINAL_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _format_verify_summary(cmd: str, vres: CommandResult, vlog: Path) -> str:
    """Formatea la salida real de --verify-cmd preservando stdout y stderr por separado."""
    stdout_tail = vres.stdout.strip()[-3500:]
    stderr_tail = vres.stderr.strip()[-1500:]
    return (
        f"Comando: {cmd}\n"
        f"Exit code: {vres.returncode} (timeout={vres.timed_out})\n"
        f"Log completo: {vlog}\n"
        f"--- STDOUT (últimos 3500 chars) ---\n{stdout_tail or '(vacío)'}\n"
        f"--- STDERR (últimos 1500 chars) ---\n{stderr_tail or '(vacío)'}"
    )


def run_orchestration(
    config: OrchestratorConfig,
    runner: CommandRunner = default_command_runner,
) -> tuple[int, dict[str, Any]]:
    """Ejecuta el bucle completo Codex ↔ Antigravity con parada determinista."""
    config.state_dir.mkdir(parents=True, exist_ok=True)
    preflight = run_preflight(config, runner=runner)
    if not preflight["ok"] and not config.dry_run:
        state = {
            "final_status": "ERROR",
            "exit_code": EXIT_ERROR,
            "final_reason_es": "; ".join(preflight["errors"]),
            "workdir": str(config.workdir),
            "branch": preflight["branch"],
            "final_head_sha": preflight["head_sha"],
            "max_rounds": config.max_rounds,
            "rounds": [],
            "preflight": preflight,
        }
        _write_json(config.state_dir / "run_state.json", state)
        _write_final_report(config.state_dir, state)
        return EXIT_ERROR, state

    branch = preflight["branch"] or "unknown"
    head_sha = preflight["head_sha"] or "unknown"
    if preflight["errors"] and config.dry_run:
        # En dry-run solo bloqueamos si falla la verificación de rama protegida o workdir inexistente
        for err in preflight["errors"]:
            if "rama protegida" in err or "workdir no existe" in err:
                return EXIT_ERROR, {"final_status": "ERROR", "exit_code": EXIT_ERROR, "final_reason_es": err, "rounds": []}

    codex_bin = preflight["codex_path"] or config.codex_bin
    agy_bin = preflight["agy_path"] or config.agy_bin

    state: dict[str, Any] = {
        "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "workdir": str(config.workdir),
        "branch": branch,
        "initial_head_sha": head_sha,
        "final_head_sha": head_sha,
        "max_rounds": config.max_rounds,
        "start_with": config.start_with,
        "rounds": [],
        "final_status": "RUNNING",
        "exit_code": EXIT_ERROR,
        "final_reason_es": "",
    }

    last_codex: dict[str, Any] | None = None
    last_agy: dict[str, Any] | None = None
    last_verify_summary: str | None = None
    turn_actor = config.start_with

    if config.dry_run:
        codex_prompt = build_codex_prompt(config, 1, branch, head_sha, None, None)
        agy_prompt = build_agy_prompt(config, 1, branch, head_sha, None)
        (config.state_dir / "dry-run-codex-prompt.txt").write_text(codex_prompt, encoding="utf-8")
        (config.state_dir / "dry-run-agy-prompt.txt").write_text(agy_prompt, encoding="utf-8")
        state["final_status"] = "DRY_RUN"
        state["exit_code"] = EXIT_APPROVED
        state["final_reason_es"] = "Dry-run completado: comandos y prompts generados sin invocar agentes."
        state["dry_run_commands"] = {
            "codex": build_codex_command(config, codex_bin, "<prompt>", config.state_dir / "round-01-codex.json"),
            "agy": build_agy_command(config, agy_bin, "<prompt>"),
        }
        _write_json(config.state_dir / "run_state.json", state)
        _write_final_report(config.state_dir, state)
        return EXIT_APPROVED, state

    for round_num in range(1, config.max_rounds + 1):
        _, head_sha = inspect_git_branch(config.workdir, runner=runner)
        state["final_head_sha"] = head_sha

        if turn_actor == "codex" and round_num == 1 and config.verify_cmd and last_verify_summary is None:
            vcwd = config.verify_cwd or config.workdir
            vres = runner(["/bin/zsh", "-lc", config.verify_cmd], vcwd, config.timeout_seconds)
            vlog = config.state_dir / "round-00-verify.log"
            vlog.write_text(
                f"$ {config.verify_cmd}\nrc={vres.returncode} timeout={vres.timed_out}\n--- STDOUT ---\n{vres.stdout}\n--- STDERR ---\n{vres.stderr}\n",
                encoding="utf-8",
            )
            last_verify_summary = _format_verify_summary(config.verify_cmd, vres, vlog)
            if vres.timed_out or vres.returncode != 0:
                state["final_status"] = "BLOCKED"
                state["exit_code"] = EXIT_BLOCKED
                state["final_reason_es"] = (
                    f"El verificador determinista inicial falló antes de la ronda 1 (rc={vres.returncode}). Revisa {vlog}."
                )
                break

        if turn_actor == "codex":
            prompt = build_codex_prompt(config, round_num, branch, head_sha, last_agy, last_verify_summary)
            prompt_path = config.state_dir / f"round-{round_num:02d}-codex-prompt.txt"
            out_path = config.state_dir / f"round-{round_num:02d}-codex.json"
            err_path = config.state_dir / f"round-{round_num:02d}-codex.stderr.log"
            prompt_path.write_text(prompt, encoding="utf-8")

            cmd = build_codex_command(config, codex_bin, prompt, out_path)
            res = runner(cmd, config.workdir, config.timeout_seconds)
            err_path.write_text(res.stderr, encoding="utf-8")

            if res.timed_out or res.returncode != 0:
                state["final_status"] = "ERROR"
                state["exit_code"] = EXIT_ERROR
                state["final_reason_es"] = (
                    f"Codex falló en ronda {round_num} (rc={res.returncode}, timeout={res.timed_out}). Revisa {err_path}."
                )
                break

            raw_codex = out_path.read_text(encoding="utf-8") if out_path.is_file() and out_path.read_text(encoding="utf-8").strip() else res.stdout
            try:
                last_codex = validate_codex_review(extract_json_payload(raw_codex))
                _write_json(out_path, last_codex)
            except Exception as exc:
                state["final_status"] = "ERROR"
                state["exit_code"] = EXIT_ERROR
                state["final_reason_es"] = f"Salida JSON inválida de Codex en ronda {round_num}: {exc}"
                break

            decision, reason_es = evaluate_codex_decision(
                last_codex,
                stop_on_p0=config.stop_on_p0,
                require_clean_approval_without_p1=config.require_clean_approval_without_p1,
            )
            state["rounds"].append(
                {
                    "round": round_num,
                    "actor": "codex",
                    "head_sha": head_sha,
                    "status": last_codex["status"],
                    "decision": decision,
                    "summary_es": last_codex["summary_es"],
                    "artifact": str(out_path),
                }
            )

            if decision == "APPROVED":
                state["final_status"] = "APPROVED"
                state["exit_code"] = EXIT_APPROVED
                state["final_reason_es"] = reason_es
                break
            if decision == "BLOCKED":
                state["final_status"] = "BLOCKED"
                state["exit_code"] = EXIT_BLOCKED
                state["final_reason_es"] = reason_es
                break

            turn_actor = "agy"

        else:
            prompt = build_agy_prompt(config, round_num, branch, head_sha, last_codex)
            prompt_path = config.state_dir / f"round-{round_num:02d}-agy-prompt.txt"
            out_path = config.state_dir / f"round-{round_num:02d}-agy.json"
            err_path = config.state_dir / f"round-{round_num:02d}-agy.stderr.log"
            prompt_path.write_text(prompt, encoding="utf-8")

            cmd = build_agy_command(config, agy_bin, prompt)
            res = runner(cmd, config.workdir, config.timeout_seconds)
            err_path.write_text(res.stderr, encoding="utf-8")
            (config.state_dir / f"round-{round_num:02d}-agy.raw.log").write_text(res.stdout, encoding="utf-8")

            if res.timed_out or res.returncode != 0:
                state["final_status"] = "ERROR"
                state["exit_code"] = EXIT_ERROR
                state["final_reason_es"] = (
                    f"Antigravity falló en ronda {round_num} (rc={res.returncode}, timeout={res.timed_out}). Revisa {err_path}."
                )
                break

            try:
                last_agy = validate_agy_report(extract_json_payload(res.stdout))
                _write_json(out_path, last_agy)
            except Exception as exc:
                state["final_status"] = "ERROR"
                state["exit_code"] = EXIT_ERROR
                state["final_reason_es"] = f"Salida JSON inválida de Antigravity en ronda {round_num}: {exc}"
                break

            _, head_sha = inspect_git_branch(config.workdir, runner=runner)
            state["final_head_sha"] = head_sha
            state["rounds"].append(
                {
                    "round": round_num,
                    "actor": "agy",
                    "head_sha": head_sha,
                    "status": last_agy["status"],
                    "summary_es": last_agy["summary_es"],
                    "artifact": str(out_path),
                }
            )

            if last_agy["status"] == "BLOCKED":
                state["final_status"] = "BLOCKED"
                state["exit_code"] = EXIT_BLOCKED
                state["final_reason_es"] = last_agy.get("blocking_reason_es") or last_agy["summary_es"]
                break

            # Verificador determinista opcional después del turno de Antigravity
            if config.verify_cmd:
                vcwd = config.verify_cwd or config.workdir
                vres = runner(["/bin/zsh", "-lc", config.verify_cmd], vcwd, config.timeout_seconds)
                vlog = config.state_dir / f"round-{round_num:02d}-verify.log"
                vlog.write_text(
                    f"$ {config.verify_cmd}\nrc={vres.returncode} timeout={vres.timed_out}\n--- STDOUT ---\n{vres.stdout}\n--- STDERR ---\n{vres.stderr}\n",
                    encoding="utf-8",
                )
                last_verify_summary = _format_verify_summary(config.verify_cmd, vres, vlog)
                if vres.timed_out or vres.returncode != 0:
                    state["final_status"] = "BLOCKED"
                    state["exit_code"] = EXIT_BLOCKED
                    state["final_reason_es"] = (
                        f"El verificador determinista falló tras la ronda {round_num} de Antigravity (rc={vres.returncode}). Revisa {vlog}."
                    )
                    break

            turn_actor = "codex"

    if state["final_status"] == "RUNNING":
        state["final_status"] = "MAX_ROUNDS_REACHED"
        state["exit_code"] = EXIT_MAX_ROUNDS
        state["final_reason_es"] = (
            f"Se alcanzó el límite máximo de {config.max_rounds} rondas sin aprobación final de Codex."
        )

    state["finished_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    _write_json(config.state_dir / "run_state.json", state)
    _write_final_report(config.state_dir, state)
    return int(state["exit_code"]), state


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parsea argumentos CLI del orquestador."""
    parser = argparse.ArgumentParser(
        description="Orquestador por rondas entre Codex CLI (`codex exec`) y Antigravity CLI (`agy --print`)."
    )
    parser.add_argument("--workdir", required=True, type=Path, help="Ruta al worktree Git de trabajo (nunca main).")
    parser.add_argument("--goal", required=True, help="Objetivo de la iteración que guía a ambos agentes.")
    parser.add_argument(
        "--state-dir",
        type=Path,
        default=None,
        help="Directorio de bitácora y artefactos por ronda (por defecto /tmp/codex-agy-orchestrator/<timestamp>).",
    )
    parser.add_argument("--start-with", choices=["codex", "agy"], default="codex", help="Agente que inicia la ronda 1.")
    parser.add_argument("--max-rounds", type=int, default=4, help="Máximo de turnos alternos antes de detenerse.")
    parser.add_argument("--timeout-seconds", type=int, default=900, help="Timeout por turno de agente.")
    parser.add_argument("--codex-bin", default="codex", help="Binario o ruta de Codex CLI.")
    parser.add_argument("--agy-bin", default="agy", help="Binario o ruta de Antigravity CLI.")
    parser.add_argument("--codex-model", default=None, help="Modelo opcional para `codex exec -m`.")
    parser.add_argument("--codex-effort", default=None, choices=["low", "medium", "high", "xhigh"], help="Esfuerzo de razonamiento para `codex exec` (`model_reasoning_effort`).")
    parser.add_argument("--agy-model", default=None, help="Modelo opcional para `agy --model`.")
    parser.add_argument("--agy-mode", default="accept-edits", choices=["accept-edits", "auto", "plan"], help="Modo de ejecución de `agy`.")
    parser.add_argument("--agy-effort", default=None, choices=["low", "medium", "high", "xhigh", "max"], help="Esfuerzo opcional para `agy --effort`.")
    parser.add_argument("--agy-skip-permissions", action="store_true", help="Agrega --dangerously-skip-permissions a `agy` (usar solo en worktrees aislados).")
    parser.add_argument("--add-dir", action="append", default=[], type=Path, help="Directorio adicional permitido para ambos agentes (ej. /tmp/mazda-approval-v2-supabase).")
    parser.add_argument("--verify-cmd", default=None, help="Comando determinista ejecutado tras cada turno de Antigravity (ej. pgTAP + concurrencia).")
    parser.add_argument("--verify-cwd", default=None, type=Path, help="Directorio de trabajo para --verify-cmd.")
    parser.add_argument("--allow-p0", action="store_true", help="No detener automáticamente ante hallazgo P0 (desaconsejado).")
    parser.add_argument("--dry-run", action="store_true", help="Valida preflight/rama y genera prompts sin invocar agentes.")
    parser.add_argument("--preflight-only", action="store_true", help="Solo valida binarios, esquemas y rama.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    state_dir = args.state_dir or Path("/tmp") / "codex-agy-orchestrator" / ts
    config = OrchestratorConfig(
        workdir=args.workdir.resolve(),
        goal=args.goal,
        state_dir=state_dir.resolve(),
        start_with=args.start_with,
        max_rounds=args.max_rounds,
        timeout_seconds=args.timeout_seconds,
        codex_bin=args.codex_bin,
        agy_bin=args.agy_bin,
        codex_model=args.codex_model,
        codex_effort=args.codex_effort,
        agy_model=args.agy_model,
        agy_mode=args.agy_mode,
        agy_effort=args.agy_effort,
        agy_skip_permissions=args.agy_skip_permissions,
        extra_dirs=[p.resolve() for p in args.add_dir],
        verify_cmd=args.verify_cmd,
        verify_cwd=args.verify_cwd.resolve() if args.verify_cwd else None,
        stop_on_p0=not args.allow_p0,
        dry_run=args.dry_run,
    )

    if args.preflight_only:
        res = run_preflight(config)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else EXIT_ERROR

    exit_code, state = run_orchestration(config)
    print(f"[{state['final_status']}] {state['final_reason_es']}")
    print(f"Bitácora y reporte: {config.state_dir / 'FINAL_REPORT.md'}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
