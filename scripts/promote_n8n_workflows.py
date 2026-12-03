#!/usr/bin/env python3
"""Promueve workflows sanitizados de n8n/workflows/ hacia una instancia n8n (DEV, TEST o PROD).

Lee los archivos JSON del repositorio sin modificarlos, adapta la URL base de FastAPI
para el ambiente destino, asocia opcionalmente el ID de la credencial `httpHeaderAuth`
y los crea o actualiza mediante la API REST de n8n (`/api/v1/workflows`).
Nunca imprime claves ni tokens en consola.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.e2e_infra import parse_env_file

DEFAULT_WORKFLOWS = (
    "n8n/workflows/mazda-posventa-supabase-readonly-dev-sanitized.json",
    "n8n/workflows/mazda-posventa-request-persistence-dev-sanitized.json",
    "n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json",
    "n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json",
    "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json",
    "n8n/workflows/mazda-posventa-availability-bridge-dev-sanitized.json",
)

IA_AGENT_TOOLS_WORKFLOW = "n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json"
IA_AGENT_TOOLS_WEBHOOK_URL = "http://127.0.0.1:5678/webhook/dev/mazda-posventa/orchestrator-ia-agent-tools"
BACKUP_ORCHESTRATOR_WEBHOOK_URL = "http://127.0.0.1:5678/webhook/dev/mazda-posventa/orchestrator"
ORCHESTRATOR_CALL_NODE = "Llamar Orquestador Central"
ORCHESTRATOR_CRED_NAME = "Orquestador Interno"

SUBWORKFLOW_ID_TO_NAME = {
    "DpTKZWpjuEOapw1u": "Mazda Posventa - Supabase Read Only DEV",
    "ebP8p6MfX7NmVlef": "Mazda Posventa - Request Persistence DEV",
}

LOCAL_API_BASES = (
    "http://host.docker.internal:8000",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
)


# Cualquier referencia a la API de la Mac (host.docker.internal en cualquier puerto, o el puerto 8000 local).
# El orquestador en 127.0.0.1:5678 es el mismo contenedor de n8n y no cuenta.
LOCAL_API_PATTERN = re.compile(r"https?://(?:host\.docker\.internal(?::\d+)?|(?:127\.0\.0\.1|localhost):8\d{3})")


def _is_local_api(base: str) -> bool:
    return bool(LOCAL_API_PATTERN.match(base))


def _replace_local_api(value: Any, target_api: str) -> Any:
    if isinstance(value, str):
        for local_base in LOCAL_API_BASES:
            value = value.replace(local_base, target_api)
        return value
    if isinstance(value, dict):
        return {k: _replace_local_api(v, target_api) for k, v in value.items()}
    if isinstance(value, list):
        return [_replace_local_api(v, target_api) for v in value]
    return value


def _find_local_api(value: Any) -> str | None:
    if isinstance(value, str):
        m = LOCAL_API_PATTERN.search(value)
        return m.group(0) if m else None
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    for v in items:
        found = _find_local_api(v)
        if found:
            return found
    return None


def prepare_workflow_for_env(
    workflow: dict[str, Any],
    *,
    api_base_url: str,
    http_header_cred_id: str | None = None,
    http_header_cred_name: str = "X-API-Key",
    telegram_cred_id: str | None = None,
    telegram_cred_name: str = "Telegram Bot",
    gemini_cred_id: str | None = None,
    gemini_cred_name: str = "Google Gemini(PaLM) Api account",
    orchestrator_url: str | None = None,
    orchestrator_cred_id: str | None = None,
    orchestrator_cred_name: str = ORCHESTRATOR_CRED_NAME,
    workflow_ids_by_name: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Devuelve una copia del workflow adaptada al ambiente destino sin alterar el JSON fuente."""
    target_api = api_base_url.strip().rstrip("/")
    if not target_api.startswith(("http://", "https://")):
        raise ValueError(f"api_base_url inválida: {api_base_url}")

    cloned: dict[str, Any] = {
        "name": workflow["name"],
        "nodes": copy.deepcopy(workflow.get("nodes", [])),
        "connections": copy.deepcopy(workflow.get("connections", {})),
        "settings": copy.deepcopy(workflow.get("settings") or {"executionOrder": "v1"}),
    }

    target_is_local = _is_local_api(target_api)
    for node in cloned["nodes"]:
        params = node.get("parameters")
        if isinstance(params, dict):
            # La API local aparece en `url`, pero también dentro del jsCode de los nodos Code que llaman a la API
            # con this.helpers.httpRequest (p. ej. «Verificar Servicio Solicitado»): se adapta en todo el nodo.
            node["parameters"] = params = _replace_local_api(params, target_api)
            if not target_is_local:
                leftover = _find_local_api(params)
                if leftover:
                    raise ValueError(
                        f"El nodo '{node.get('name')}' conserva una API local ({leftover}) tras adaptar a {target_api}."
                    )

        # El orquestador IA usa su propia llave (H2): ni la llamada del Adapter ni su webhook deben recibir
        # la llave interna de FastAPI. Si falta la credencial, se detiene la promoción en vez de publicar
        # un Adapter que no podría hablar con el orquestador.
        is_orchestrator_auth = isinstance(params, dict) and (
            (node.get("name") == ORCHESTRATOR_CALL_NODE and params.get("genericAuthType") == "httpHeaderAuth")
            or (node.get("type") == "n8n-nodes-base.webhook" and params.get("authentication") == "headerAuth")
        )
        if is_orchestrator_auth:
            if not orchestrator_cred_id:
                raise ValueError(
                    f"El nodo '{node.get('name')}' requiere la credencial del orquestador: usa --orchestrator-cred-id."
                )
            creds = node.setdefault("credentials", {})
            creds["httpHeaderAuth"] = {"id": orchestrator_cred_id, "name": orchestrator_cred_name}

        if (
            http_header_cred_id
            and not is_orchestrator_auth
            and isinstance(params, dict)
            and params.get("genericAuthType") == "httpHeaderAuth"
        ):
            creds = node.setdefault("credentials", {})
            creds["httpHeaderAuth"] = {
                "id": http_header_cred_id,
                "name": http_header_cred_name,
            }

        if telegram_cred_id and node.get("type") == "n8n-nodes-base.telegram":
            creds = node.setdefault("credentials", {})
            creds["telegramApi"] = {
                "id": telegram_cred_id,
                "name": telegram_cred_name,
            }

        if gemini_cred_id and node.get("type") == "@n8n/n8n-nodes-langchain.lmChatGoogleGemini":
            creds = node.setdefault("credentials", {})
            creds["googlePalmApi"] = {
                "id": gemini_cred_id,
                "name": gemini_cred_name,
            }

        if (
            orchestrator_url
            and node.get("name") == "Llamar Orquestador Central"
            and isinstance(params, dict)
        ):
            params["url"] = orchestrator_url.strip()

        if workflow_ids_by_name and node.get("type") == "n8n-nodes-base.executeWorkflow" and isinstance(params, dict):
            wf_ref = params.get("workflowId")
            if isinstance(wf_ref, dict):
                target_name = wf_ref.get("cachedResultName") or SUBWORKFLOW_ID_TO_NAME.get(str(wf_ref.get("value") or ""))
                if target_name and target_name in workflow_ids_by_name:
                    wf_ref["value"] = workflow_ids_by_name[target_name]

    return cloned


def _n8n_request(method: str, url: str, api_key: str, payload: dict[str, Any] | None = None) -> Any:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Accept": "application/json",
        "X-N8N-API-KEY": api_key,
    }
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"n8n API {method} {url} -> HTTP {exc.code}: {body[:300]}") from exc


def promote_workflows(
    *,
    n8n_url: str,
    n8n_api_key: str,
    api_base_url: str,
    workflow_paths: list[Path],
    http_header_cred_id: str | None = None,
    telegram_cred_id: str | None = None,
    gemini_cred_id: str | None = None,
    orchestrator_url: str | None = None,
    orchestrator_cred_id: str | None = None,
    activate: bool = False,
) -> list[dict[str, Any]]:
    base = n8n_url.strip().rstrip("/")
    existing_resp = _n8n_request("GET", f"{base}/api/v1/workflows?limit=200", n8n_api_key)
    existing_by_name = {
        item["name"]: item["id"]
        for item in existing_resp.get("data", [])
        if isinstance(item, dict) and item.get("name") and item.get("id")
    }

    results: list[dict[str, Any]] = []
    for wf_path in workflow_paths:
        raw_wf = json.loads(wf_path.read_text(encoding="utf-8"))
        prepared = prepare_workflow_for_env(
            raw_wf,
            api_base_url=api_base_url,
            http_header_cred_id=http_header_cred_id,
            telegram_cred_id=telegram_cred_id,
            gemini_cred_id=gemini_cred_id,
            orchestrator_url=orchestrator_url,
            orchestrator_cred_id=orchestrator_cred_id,
            workflow_ids_by_name=existing_by_name,
        )
        wf_name = prepared["name"]
        existing_id = existing_by_name.get(wf_name)
        if existing_id:
            resp = _n8n_request("PUT", f"{base}/api/v1/workflows/{existing_id}", n8n_api_key, prepared)
            action = "updated"
            wf_id = resp.get("id") or existing_id
        else:
            resp = _n8n_request("POST", f"{base}/api/v1/workflows", n8n_api_key, prepared)
            action = "created"
            wf_id = resp["id"]
        existing_by_name[wf_name] = wf_id

        active_state = False
        if activate:
            act_resp = _n8n_request("POST", f"{base}/api/v1/workflows/{wf_id}/activate", n8n_api_key, {})
            active_state = bool(act_resp.get("active", True))

        results.append({"name": wf_name, "id": wf_id, "action": action, "active": active_state})
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Promover workflows sanitizados a n8n (DEV/TEST/PROD).")
    parser.add_argument("--n8n-url", required=True, help="URL base de n8n (ej. http://127.0.0.1:5679)")
    parser.add_argument("--api-url", required=True, help="URL base de FastAPI del ambiente destino")
    parser.add_argument("--env-file", default="", help="Archivo .env opcional para leer N8N_API_KEY")
    parser.add_argument("--http-header-cred-id", default="", help="ID de la credencial httpHeaderAuth en n8n")
    parser.add_argument("--telegram-cred-id", default="", help="ID opcional de la credencial telegramApi en n8n")
    parser.add_argument("--gemini-cred-id", default="", help="ID opcional de la credencial googlePalmApi en n8n")
    parser.add_argument(
        "--orchestrator-cred-id",
        default="",
        help="ID de la credencial httpHeaderAuth propia del orquestador IA («Orquestador Interno»)",
    )
    parser.add_argument(
        "--use-ia-agent-tools",
        action="store_true",
        help="(Por defecto) Promueve IA_agentTools como orquestador oficial",
    )
    parser.add_argument(
        "--use-backup-orchestrator",
        action="store_true",
        help="Conmuta el adaptador multicanal al orquestador de respaldo determinista (/webhook/dev/mazda-posventa/orchestrator)",
    )
    parser.add_argument("--activate", action="store_true", help="Activar los workflows tras crearlos/actualizarlos")
    parser.add_argument("workflows", nargs="*", help="Rutas de workflows JSON (por defecto stack completo con IA_agentTools oficial y respaldo)")
    args = parser.parse_args()

    n8n_key = os.environ.get("N8N_API_KEY", "").strip()
    if not n8n_key and args.env_file:
        n8n_key = parse_env_file(Path(args.env_file)).get("N8N_API_KEY", "").strip()
    if not n8n_key:
        sys.stderr.write("Error: define N8N_API_KEY en tu entorno o en --env-file.\n")
        return 1

    if args.workflows:
        selected = args.workflows
    else:
        selected = list(DEFAULT_WORKFLOWS)

    target_orch_url = (
        BACKUP_ORCHESTRATOR_WEBHOOK_URL
        if args.use_backup_orchestrator
        else IA_AGENT_TOOLS_WEBHOOK_URL
    )

    paths = [REPO_ROOT / p for p in selected]
    results = promote_workflows(
        n8n_url=args.n8n_url,
        n8n_api_key=n8n_key,
        api_base_url=args.api_url,
        workflow_paths=paths,
        http_header_cred_id=args.http_header_cred_id.strip() or None,
        telegram_cred_id=args.telegram_cred_id.strip() or None,
        gemini_cred_id=args.gemini_cred_id.strip() or None,
        orchestrator_url=target_orch_url,
        orchestrator_cred_id=args.orchestrator_cred_id.strip() or None,
        activate=args.activate,
    )
    print(json.dumps({"ok": True, "promoted": results}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
