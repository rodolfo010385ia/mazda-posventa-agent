#!/usr/bin/env python3
"""Simulador local de callbacks de Slack firmados con HMAC-SHA256 para entorno DEV.

Slack no ofrece servidor self-hosted; este script construye un payload real de
`block_actions` (aprobar) o `view_submission` (rechazar con observaciones),
lo firma con el `SLACK_SIGNING_SECRET` del entorno local y lo envía a
`POST {API_BASE_URL}/api/v1/slack/interactions` para probar el backend real
y el outbox contra Supabase local sin suposiciones ni mocks.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.e2e_infra import environment_file, parse_env_file


def build_signed_slack_request(
    payload: dict[str, Any],
    signing_secret: str,
    timestamp: int | None = None,
) -> tuple[bytes, dict[str, str]]:
    """Genera el cuerpo URL-encoded y encabezados firmados v0=<hmac-sha256>."""
    ts = str(timestamp if timestamp is not None else int(time.time()))
    raw_body = urllib.parse.urlencode(
        {"payload": json.dumps(payload, separators=(",", ":"), ensure_ascii=False)}
    ).encode("utf-8")
    base = b"v0:" + ts.encode("utf-8") + b":" + raw_body
    signature = "v0=" + hmac.new(signing_secret.encode("utf-8"), base, hashlib.sha256).hexdigest()
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Slack-Request-Timestamp": ts,
        "X-Slack-Signature": signature,
    }
    return raw_body, headers


def build_slack_payload(
    *,
    action: str,
    request_id: str,
    team_id: str,
    channel_id: str,
    slack_user_id: str,
    message_ts: str,
    observations: str = "",
) -> dict[str, Any]:
    if action == "approve":
        return {
            "type": "block_actions",
            "team": {"id": team_id},
            "user": {"id": slack_user_id},
            "channel": {"id": channel_id},
            "message": {"ts": message_ts},
            "trigger_id": f"local-dev-trigger-{int(time.time())}",
            "actions": [{"action_id": "mazda_approve", "value": request_id}],
        }
    if action == "reject":
        return {
            "type": "view_submission",
            "team": {"id": team_id},
            "user": {"id": slack_user_id},
            "view": {
                "callback_id": "mazda_posventa_rejection",
                "private_metadata": json.dumps(
                    {
                        "request_id": request_id,
                        "slack_user_id": slack_user_id,
                        "message_ts": message_ts,
                    },
                    separators=(",", ":"),
                ),
                "state": {
                    "values": {
                        "observations_block": {
                            "observations_input": {"value": observations}
                        }
                    }
                },
            },
        }
    raise ValueError(f"Acción no soportada: {action}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Simulador local firmado de Slack para DEV.")
    parser.add_argument("--action", choices=["approve", "reject"], required=True)
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--observations", default="Rechazo de prueba local DEV.")
    parser.add_argument("--message-ts", default=f"{int(time.time())}.000100")
    parser.add_argument("--env-file", default=str(environment_file(REPO_ROOT)))
    args = parser.parse_args()

    env = parse_env_file(Path(args.env_file))
    secret = env.get("SLACK_SIGNING_SECRET", "").strip()
    team_id = env.get("SLACK_TEAM_ID", "").strip()
    channel_id = env.get("SLACK_APPROVAL_CHANNEL_ID", "").strip()
    api_base = env.get("API_BASE_URL", "http://127.0.0.1:8000").strip().rstrip("/")
    mapping = json.loads(env.get("SLACK_ADVISOR_MAPPING", "{}") or "{}")
    if not secret or not team_id or not channel_id or not mapping:
        sys.stderr.write("Error: configura SLACK_SIGNING_SECRET, SLACK_TEAM_ID, SLACK_APPROVAL_CHANNEL_ID y SLACK_ADVISOR_MAPPING en el archivo DEV seleccionado.\n")
        return 1

    slack_user_id = next(iter(mapping.keys()))
    payload = build_slack_payload(
        action=args.action,
        request_id=args.request_id,
        team_id=team_id,
        channel_id=channel_id,
        slack_user_id=slack_user_id,
        message_ts=args.message_ts,
        observations=args.observations,
    )
    raw_body, headers = build_signed_slack_request(payload, secret)
    url = f"{api_base}/api/v1/slack/interactions"
    req = urllib.request.Request(url, data=raw_body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body_text = resp.read().decode("utf-8")
            print(json.dumps({"http_status": resp.status, "response": json.loads(body_text) if body_text else {}}, ensure_ascii=False))
            return 0
    except urllib.error.HTTPError as exc:
        body_text = exc.read().decode("utf-8")
        print(json.dumps({"http_status": exc.code, "error_body": body_text}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
