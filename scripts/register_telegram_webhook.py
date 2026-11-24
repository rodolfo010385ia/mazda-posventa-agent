#!/usr/bin/env python3
"""Script auxiliar para registrar o consultar el webhook de Telegram en n8n.

Lee TELEGRAM_BOT_TOKEN y N8N_PUBLIC_WEBHOOK_BASE desde variables de entorno
(nunca almacena ni imprime el token en consola, archivos ni Git).
"""

from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request

DEFAULT_ADAPTER_PATH = "/webhook/v1/mazda-posventa/telegram-adapter"


def main() -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    base_url = os.environ.get("N8N_PUBLIC_WEBHOOK_BASE", "").strip().rstrip("/")
    path = os.environ.get("TELEGRAM_WEBHOOK_PATH", DEFAULT_ADAPTER_PATH).strip()

    if not token:
        sys.stderr.write("Error: define TELEGRAM_BOT_TOKEN en tu entorno antes de ejecutar.\n")
        return 1
    if not base_url.startswith("https://"):
        sys.stderr.write("Error: N8N_PUBLIC_WEBHOOK_BASE debe iniciar con https://.\n")
        return 1

    target_webhook = f"{base_url}{path}"
    api_url = f"https://api.telegram.org/bot{token}/setWebhook"
    data = urllib.parse.urlencode({"url": target_webhook}).encode("utf-8")
    req = urllib.request.Request(api_url, data=data, method="POST")

    with urllib.request.urlopen(req, timeout=10) as resp:
        result = json.loads(resp.read().decode("utf-8"))
    print(json.dumps({"ok": result.get("ok"), "description": result.get("description"), "webhook_path": path}, ensure_ascii=False))
    return 0 if result.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
