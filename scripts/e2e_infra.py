#!/usr/bin/env python3
"""Automatización de infraestructura E2E para Mazda Posventa (local, test y prod).

Subcomandos:
  - bootstrap-local: lee `supabase status` local, genera `secrets/deploy.dev.env` sin exponer secretos
    y ejecuta el bootstrap del asesor sintético si existe `.env.local-advisor`.
  - preflight: valida variables de entorno, ausencia de placeholders y conectividad
    de servicios según el entorno (`local`, `test`, `prod`).
  - up / down / status: gestiona FastAPI (:8000) y Proxy Web (:4173) en local.
  - run-outbox: ejecuta `api.jobs.process_booking_outbox` una vez o en bucle.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
PID_DIR = Path("/tmp/mazda-posventa-e2e")
PLACEHOLDER_PREFIXES = ("REEMPLAZAR", "T00000000", "C00000000")


def environment_file(repo_root: Path, target_env: str = "local") -> Path:
    """Selecciona configuración por ambiente; conserva compatibilidad con DEV anterior."""
    name = "dev" if target_env == "local" else target_env
    path = repo_root / "secrets" / f"deploy.{name}.env"
    if name == "dev" and not path.is_file() and (repo_root / ".env").is_file():
        return repo_root / ".env"
    return path


def parse_env_file(path: Path) -> dict[str, str]:
    """Lee un archivo KEY=VALUE preservando orden y sin mutar os.environ."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        clean_key = key.strip()
        clean_val = val.strip().strip('"').strip("'")
        if clean_key:
            values[clean_key] = clean_val
    return values


def is_placeholder(value: str) -> bool:
    clean = value.strip()
    if not clean or clean == "{}":
        return True
    return any(clean.startswith(prefix) for prefix in PLACEHOLDER_PREFIXES)


def render_env_from_template(
    template_text: str,
    existing: dict[str, str],
    updates: dict[str, str],
) -> str:
    """Actualiza valores sobre .env.example conservando comentarios y secretos previos."""
    merged = dict(existing)
    for key, val in updates.items():
        if key not in merged or is_placeholder(merged[key]):
            merged[key] = val

    out_lines: list[str] = []
    seen: set[str] = set()
    for raw_line in template_text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#") or "=" not in raw_line:
            out_lines.append(raw_line)
            continue
        key = raw_line.split("=", 1)[0].strip()
        seen.add(key)
        val = merged.get(key, raw_line.split("=", 1)[1].strip())
        out_lines.append(f"{key}={val}")

    for key, val in merged.items():
        if key not in seen:
            out_lines.append(f"{key}={val}")
    return "\n".join(out_lines) + "\n"


def validate_preflight_env(
    env_map: dict[str, str],
    target_env: str,
    *,
    require_slack: bool = False,
    require_telegram: bool = False,
    require_smtp: bool = False,
) -> list[str]:
    """Valida variables requeridas y reglas de seguridad por entorno sin exponer valores."""
    errors: list[str] = []
    required = [
        "SUPABASE_URL",
        "SUPABASE_ANON_KEY",
        "SUPABASE_SERVICE_ROLE_KEY",
        "API_INTERNAL_TOKEN",
        "API_BASE_URL",
    ]
    if require_slack:
        required.extend(
            [
                "SLACK_SIGNING_SECRET",
                "SLACK_BOT_TOKEN",
                "SLACK_TEAM_ID",
                "SLACK_APPROVAL_CHANNEL_ID",
                "SLACK_ADVISOR_MAPPING",
            ]
        )
    if require_telegram:
        required.extend(["TELEGRAM_BOT_TOKEN", "N8N_PUBLIC_WEBHOOK_BASE", "TELEGRAM_WEBHOOK_SECRET_TOKEN"])
    if require_smtp:
        required.extend(["SMTP_HOST", "SMTP_FROM", "API_PUBLIC_URL"])

    for key in required:
        val = env_map.get(key, "")
        if is_placeholder(val):
            errors.append(f"Variable faltante o con placeholder: {key}")

    supa_url = env_map.get("SUPABASE_URL", "").strip()
    if supa_url:
        parsed = urllib.parse.urlparse(supa_url)
        host = (parsed.hostname or "").lower()
        if target_env in {"test", "prod"} and parsed.scheme != "https":
            errors.append(f"SUPABASE_URL debe usar https:// en entorno {target_env}.")
        if target_env in {"local", "dev"} and host not in {"127.0.0.1", "localhost", "supabase_kong_mazda-posventa-agent"}:
            errors.append(f"SUPABASE_URL en entorno local no puede apuntar a {host!r}.")

    if target_env in {"local", "dev"}:
        api_host = urllib.parse.urlsplit(env_map.get("API_BASE_URL", "")).hostname
        if api_host and api_host not in {"127.0.0.1", "localhost", "api-dev", "host.docker.internal"}:
            errors.append("API_BASE_URL de DEV debe apuntar a la API local.")

    if require_smtp:
        if bool(env_map.get("SMTP_USER", "").strip()) != bool(env_map.get("SMTP_PASSWORD", "").strip()):
            errors.append("SMTP_USER y SMTP_PASSWORD deben configurarse juntos para SMTP autenticado.")
        try:
            port = int(env_map.get("SMTP_PORT", "587"))
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            errors.append("SMTP_PORT debe ser un puerto válido entre 1 y 65535.")
        public_url = urllib.parse.urlsplit(env_map.get("API_PUBLIC_URL", ""))
        if public_url.scheme not in {"http", "https"} or not public_url.hostname:
            errors.append("API_PUBLIC_URL debe ser una URL HTTP válida para el enlace de correo.")
        if public_url.hostname in {"api-dev", "host.docker.internal"}:
            errors.append("API_PUBLIC_URL debe ser accesible desde el navegador del destinatario.")

    if require_slack:
        raw_mapping = env_map.get("SLACK_ADVISOR_MAPPING", "")
        try:
            mapping = json.loads(raw_mapping or "{}")
            if not isinstance(mapping, dict) or not mapping:
                errors.append("SLACK_ADVISOR_MAPPING debe ser un JSON objeto no vacío.")
        except json.JSONDecodeError:
            errors.append("SLACK_ADVISOR_MAPPING no es un JSON válido.")

    if require_telegram:
        tg_secret = env_map.get("TELEGRAM_WEBHOOK_SECRET_TOKEN", "").strip()
        if len(tg_secret) < 16:
            errors.append("TELEGRAM_WEBHOOK_SECRET_TOKEN debe tener al menos 16 caracteres.")
        tg_base = env_map.get("N8N_PUBLIC_WEBHOOK_BASE", "").strip()
        if tg_base and not tg_base.startswith("https://"):
            errors.append("N8N_PUBLIC_WEBHOOK_BASE debe iniciar con https://.")

    return errors


def _supabase_cli_bin(repo_root: Path) -> str:
    local_bin = repo_root / "node_modules/.bin/supabase"
    return str(local_bin) if local_bin.is_file() else "supabase"


def _python_bin(repo_root: Path) -> str:
    venv_py = repo_root / ".venv/bin/python"
    return str(venv_py) if venv_py.is_file() else sys.executable


def fetch_local_supabase_status(repo_root: Path) -> dict[str, Any]:
    cli = _supabase_cli_bin(repo_root)
    proc = subprocess.run(
        [cli, "status", "-o", "json"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError("Supabase local no respondió. Ejecuta `npx supabase start` primero.")
    for line in proc.stdout.splitlines():
        candidate = line.strip()
        if candidate.startswith("{") and candidate.endswith("}"):
            return json.loads(candidate)
    return json.loads(proc.stdout)


def check_http_ok(url: str, timeout: float = 2.0) -> tuple[bool, int | None]:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 400, resp.status
    except urllib.error.HTTPError as exc:
        return False, exc.code
    except Exception:
        return False, None


def docker_container_running(name: str) -> bool:
    """Comprueba el estado de un contenedor sin mostrar configuración ni entorno."""
    try:
        proc = subprocess.run(
            ["docker", "inspect", "--format", "{{.State.Status}}", name],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0 and proc.stdout.strip() == "running"


def managed_process_running(pid: int, name: str) -> bool:
    """Evita tratar un PID reutilizado como proceso propio del script."""
    expected = {
        "fastapi": "uvicorn api.main:app",
        "panel_proxy": "scripts/dev_panel_server.py",
    }.get(name)
    if not expected:
        return False
    try:
        os.kill(pid, 0)
        proc = subprocess.run(
            ["ps", "-p", str(pid), "-o", "command="],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0 and expected in proc.stdout


def cmd_bootstrap_local(repo_root: Path) -> int:
    status_data = fetch_local_supabase_status(repo_root)
    env_path = repo_root / "secrets" / "deploy.dev.env"
    template_path = repo_root / ".env.example"
    if not template_path.is_file():
        raise FileNotFoundError(f"No se encontró {template_path}")

    existing = parse_env_file(environment_file(repo_root))
    updates = {
        "SUPABASE_URL": str(status_data.get("API_URL") or "http://127.0.0.1:54321"),
        "SUPABASE_ANON_KEY": str(status_data.get("ANON_KEY") or ""),
        "SUPABASE_SERVICE_ROLE_KEY": str(status_data.get("SERVICE_ROLE_KEY") or ""),
        "API_INTERNAL_TOKEN": existing.get("API_INTERNAL_TOKEN")
        if existing.get("API_INTERNAL_TOKEN") and not is_placeholder(existing["API_INTERNAL_TOKEN"])
        else f"local-{secrets.token_hex(24)}",
        "API_BASE_URL": existing.get("API_BASE_URL") or "http://127.0.0.1:8000",
    }
    rendered = render_env_from_template(template_path.read_text(encoding="utf-8"), existing, updates)
    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text(rendered, encoding="utf-8")
    os.chmod(env_path, 0o600)

    advisor_env = repo_root / ".env.local-advisor"
    advisor_bootstrapped = False
    if advisor_env.is_file():
        py_bin = _python_bin(repo_root)
        proc = subprocess.run(
            [py_bin, str(repo_root / "supabase/scripts/bootstrap_local_advisor.py"), "--env-file", str(advisor_env)],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            sys.stderr.write(f"Advertencia: bootstrap_local_advisor falló (rc={proc.returncode}).\n")
            return 1
        advisor_bootstrapped = True

    print(
        json.dumps(
            {
                "ok": True,
                "env_file": str(env_path),
                "supabase_url": updates["SUPABASE_URL"],
                "advisor_bootstrapped": advisor_bootstrapped,
                "note": "No se imprimen claves ni tokens por seguridad.",
            },
            ensure_ascii=False,
        )
    )
    return 0


def cmd_preflight(
    repo_root: Path,
    target_env: str,
    require_slack: bool,
    require_telegram: bool,
    check_services: bool,
    require_smtp: bool = False,
) -> int:
    env_path = environment_file(repo_root, target_env)
    merged = parse_env_file(env_path)

    errors = validate_preflight_env(
        merged,
        target_env,
        require_slack=require_slack,
        require_telegram=require_telegram,
        require_smtp=require_smtp,
    )
    if not env_path.is_file():
        errors.insert(0, f"No existe el archivo de configuración: {env_path}")

    services: dict[str, Any] = {}
    if check_services and target_env in {"local", "dev"}:
        checks = {
            "supabase_rest": f"{merged.get('SUPABASE_URL', 'http://127.0.0.1:54321').rstrip('/')}/rest/v1/",
            "fastapi_health": f"{merged.get('API_BASE_URL', 'http://127.0.0.1:8000').rstrip('/')}/health",
            "panel_proxy": f"http://127.0.0.1:{merged.get('PANEL_PORT', '4173')}/",
            "n8n_local": "http://127.0.0.1:5678/healthz",
        }
        for name, url in checks.items():
            ok, code = check_http_ok(url)
            services[name] = {"ok": ok or (name == "supabase_rest" and code == 401), "status": code}
            if not services[name]["ok"]:
                errors.append(f"Servicio local no disponible: {name} ({url}, status={code})")
        worker_ok = docker_container_running("mazda-posventa-worker-dev")
        services["worker_outbox"] = {"ok": worker_ok, "status": "running" if worker_ok else None}
        if not worker_ok:
            errors.append("Servicio local no disponible: worker_outbox (contenedor mazda-posventa-worker-dev)")

    print(json.dumps({"ok": not errors, "env": target_env, "env_file": str(env_path), "errors": errors, "services": services}, ensure_ascii=False))
    return 0 if not errors else 1


def _start_daemon(name: str, cmd: list[str], cwd: Path, env: dict[str, str]) -> int:
    PID_DIR.mkdir(parents=True, exist_ok=True)
    log_path = PID_DIR / f"{name}.log"
    pid_path = PID_DIR / f"{name}.pid"
    if pid_path.is_file():
        old_pid = int(pid_path.read_text(encoding="utf-8").strip())
        if managed_process_running(old_pid, name):
            return old_pid
        pid_path.unlink(missing_ok=True)

    with log_path.open("ab") as log_file:
        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    pid_path.write_text(str(proc.pid), encoding="utf-8")
    return proc.pid


def cmd_up(repo_root: Path) -> int:
    env_path = environment_file(repo_root)
    env_map = parse_env_file(env_path)
    errors = validate_preflight_env(env_map, "local")
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False))
        return 1

    compose_file = repo_root / "infra/docker-compose.dev.yml"
    compose_proc = subprocess.run(
        ["docker", "compose", "--env-file", str(env_path), "-f", str(compose_file), "up", "-d", "--build", "api-dev", "worker-dev", "n8n-dev"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **env_map, "MAZDA_DEV_ENV_FILE": str(env_path)},
    )
    if compose_proc.returncode != 0:
        print(json.dumps({"ok": False, "error": "No fue posible iniciar los servicios DEV con Docker Compose."}, ensure_ascii=False))
        return 1

    proc_env = {**os.environ, **env_map}
    py_bin = _python_bin(repo_root)
    fastapi_pid = None
    panel_port = proc_env.get("PANEL_PORT", "4173")
    panel_ok, _ = check_http_ok(f"http://127.0.0.1:{panel_port}/")
    panel_pid = None
    if not panel_ok:
        panel_pid = _start_daemon(
            "panel_proxy",
            [py_bin, str(repo_root / "scripts/dev_panel_server.py")],
            repo_root,
            proc_env,
        )

    api_ok = False
    panel_ok = False
    n8n_ok = False
    worker_ok = False
    for _ in range(20):
        api_ok, _ = check_http_ok("http://127.0.0.1:8000/health")
        panel_ok, _ = check_http_ok(f"http://127.0.0.1:{panel_port}/")
        n8n_ok, _ = check_http_ok("http://127.0.0.1:5678/healthz")
        worker_ok = docker_container_running("mazda-posventa-worker-dev")
        if api_ok and panel_ok and n8n_ok and worker_ok:
            break
        time.sleep(0.5)

    print(
        json.dumps(
            {
                "ok": api_ok and panel_ok and n8n_ok and worker_ok,
                "fastapi_pid": fastapi_pid,
                "fastapi_ready": api_ok,
                "panel_pid": panel_pid,
                "panel_ready": panel_ok,
                "n8n_ready": n8n_ok,
                "worker_ready": worker_ok,
                "urls": {
                    "chatbot_web": f"http://127.0.0.1:{panel_port}/chat.html",
                    "panel_asesor": f"http://127.0.0.1:{panel_port}/",
                    "fastapi_docs": "http://127.0.0.1:8000/docs",
                    "n8n": "http://127.0.0.1:5678",
                },
            },
            ensure_ascii=False,
        )
    )
    return 0 if (api_ok and panel_ok and n8n_ok and worker_ok) else 1


def cmd_down(repo_root: Path) -> int:
    compose_proc = subprocess.run(
        ["docker", "compose", "--env-file", str(environment_file(repo_root)), "-f", str(repo_root / "infra/docker-compose.dev.yml"), "stop", "api-dev", "worker-dev", "n8n-dev"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "MAZDA_DEV_ENV_FILE": str(environment_file(repo_root))},
    )
    stopped: dict[str, bool] = {}
    for name in ("fastapi", "panel_proxy"):
        pid_path = PID_DIR / f"{name}.pid"
        if not pid_path.is_file():
            stopped[name] = False
            continue
        pid = int(pid_path.read_text(encoding="utf-8").strip())
        if managed_process_running(pid, name):
            try:
                os.kill(pid, signal.SIGTERM)
                stopped[name] = True
            except OSError:
                stopped[name] = False
        else:
            stopped[name] = False
        pid_path.unlink(missing_ok=True)
    stopped["docker_compose_dev"] = compose_proc.returncode == 0
    print(json.dumps({"ok": compose_proc.returncode == 0, "stopped": stopped}, ensure_ascii=False))
    return 0 if compose_proc.returncode == 0 else 1


def cmd_run_outbox(repo_root: Path, loop: bool, interval: int) -> int:
    env_map = parse_env_file(environment_file(repo_root))
    errors = validate_preflight_env(env_map, "dev")
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False))
        return 1
    proc_env = {**os.environ, **env_map}
    py_bin = _python_bin(repo_root)
    while True:
        proc = subprocess.run(
            [py_bin, "-m", "api.jobs.process_booking_outbox"],
            cwd=str(repo_root),
            env=proc_env,
            check=False,
        )
        if not loop:
            return proc.returncode
        time.sleep(max(1, interval))


def main() -> int:
    parser = argparse.ArgumentParser(description="Infraestructura E2E Mazda Posventa")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("bootstrap-local", help="Genera secrets/deploy.dev.env y prepara asesor sintético.")

    pf = sub.add_parser("preflight", help="Valida configuración y salud según entorno.")
    pf.add_argument("--env", choices=["local", "dev", "test", "prod"], default="dev")
    pf.add_argument("--require-slack", action="store_true")
    pf.add_argument("--require-telegram", action="store_true")
    pf.add_argument("--require-smtp", action="store_true")
    pf.add_argument("--check-services", action="store_true")

    sub.add_parser("up", help="Levanta API, worker y n8n DEV con Docker Compose y el Proxy Web local.")
    sub.add_parser("down", help="Detiene API, worker y n8n DEV con Docker Compose y el Proxy Web propio.")
    sub.add_parser("status", help="Consulta salud de servicios locales sin modificar estado.")

    ob = sub.add_parser("run-outbox", help="Ejecuta el worker del outbox V2.7.")
    ob.add_argument("--loop", action="store_true")
    ob.add_argument("--interval", type=int, default=5)

    args = parser.parse_args()
    if args.command == "bootstrap-local":
        return cmd_bootstrap_local(REPO_ROOT)
    if args.command == "preflight":
        return cmd_preflight(REPO_ROOT, args.env, args.require_slack, args.require_telegram, args.check_services, args.require_smtp)
    if args.command == "up":
        return cmd_up(REPO_ROOT)
    if args.command == "down":
        return cmd_down(REPO_ROOT)
    if args.command == "status":
        return cmd_preflight(REPO_ROOT, "local", False, False, True)
    if args.command == "run-outbox":
        return cmd_run_outbox(REPO_ROOT, args.loop, args.interval)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
