#!/usr/bin/env python3
"""Script auxiliar para registrar o consultar el webhook de Telegram en n8n.

Lee secrets/deploy.dev.env y admite variables de entorno explícitas.
El token se mantiene fuera de la consola y de Git.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
import urllib.parse
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.e2e_infra import environment_file, parse_env_file

DEFAULT_ADAPTER_PATH = "/webhook/v1/mazda-posventa/telegram-adapter"
SECRET_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,256}$")


def build_webhook_params(base_url: str, path: str, secret_token: str) -> dict[str, str]:
    """Construye los parámetros seguros para setWebhook incluyendo secret_token."""
    clean_base = base_url.strip().rstrip("/")
    clean_path = path.strip() or DEFAULT_ADAPTER_PATH
    clean_secret = secret_token.strip()
    if not clean_base.startswith("https://"):
        raise ValueError("N8N_PUBLIC_WEBHOOK_BASE debe iniciar con https://.")
    host = urllib.parse.urlsplit(clean_base).hostname or ""
    if re.search(r"(^|\.)(invalid|example|test|localhost)$", host) or host.startswith("example."):
        # setWebhook hacia un host que no existe deja al bot sin webhook: se rechaza antes de llamar.
        raise ValueError("N8N_PUBLIC_WEBHOOK_BASE usa un dominio reservado o de ejemplo; no se registra el webhook.")
    if not SECRET_TOKEN_PATTERN.fullmatch(clean_secret):
        raise ValueError("TELEGRAM_WEBHOOK_SECRET_TOKEN debe tener entre 16 y 256 caracteres [A-Za-z0-9_-].")
    return {
        "url": f"{clean_base}{clean_path}",
        "secret_token": clean_secret,
    }


def main() -> int:
    env = {**parse_env_file(environment_file(REPO_ROOT)), **os.environ}
    token = env.get("TELEGRAM_BOT_TOKEN", "").strip()
    base_url = env.get("N8N_PUBLIC_WEBHOOK_BASE", "").strip().rstrip("/")
    path = env.get("TELEGRAM_WEBHOOK_PATH", DEFAULT_ADAPTER_PATH).strip()
    secret_token = env.get("TELEGRAM_WEBHOOK_SECRET_TOKEN", "").strip()

    if not token:
        sys.stderr.write("Error: define TELEGRAM_BOT_TOKEN en tu entorno antes de ejecutar.\n")
        return 1
    try:
        webhook_params = build_webhook_params(base_url, path, secret_token)
    except ValueError as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 1

    api_url = f"https://api.telegram.org/bot{token}/setWebhook"
    data = urllib.parse.urlencode(webhook_params).encode("utf-8")
    req = urllib.request.Request(api_url, data=data, method="POST")

    with urllib.request.urlopen(req, timeout=10) as resp:
        result = json.loads(resp.read().decode("utf-8"))
    print(json.dumps({"ok": result.get("ok"), "description": result.get("description"), "webhook_path": path, "secret_token_configured": True}, ensure_ascii=False))
    return 0 if result.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
