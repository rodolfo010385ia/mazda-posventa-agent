"""Pruebas de integración del flujo Telegram -> FastAPI V2.7 -> Supabase local (001-016).

Valida:
1. Estructura, ramas de error y sanitización del adaptador multicanal n8n.
2. Consulta de disponibilidad y flujo completo Telegram (draft + hold + replay idempotente)
   sobre FastAPI /api/v1 y Supabase local V2.7 con limpieza automática.
3. Validación de entorno de scripts/register_telegram_webhook.py sin exponer tokens.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ADAPTER_PATH = REPO_ROOT / "n8n" / "workflows" / "mazda-posventa-multichannel-adapter-dev-sanitized.json"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_availability_api import (  # noqa: E402
    INTERNAL_TOKEN,
    LOCAL_SERVICE_ROLE_KEY,
    SUPABASE_URL,
    cleanup_v27_test_entities,
    create_test_slot,
    db_sql,
)
from api.main import create_app  # noqa: E402


def _sb_headers() -> dict[str, str]:
    return {
        "apikey": LOCAL_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {LOCAL_SERVICE_ROLE_KEY}",
        "Content-Type": "application/json",
    }


def test_01_multichannel_adapter_json_v27_sanitized_and_wired():
    data = json.loads(ADAPTER_PATH.read_text(encoding="utf-8"))
    assert data["active"] is False
    assert data["meta"]["sanitized"] is True

    nodes_by_name = {n["name"]: n for n in data["nodes"]}
    assert "credentials" not in json.dumps(data)
    assert "Telegram Trigger" not in nodes_by_name
    for required in (
        "Webhook Telegram Adapter DEV",
        "Validar Secret Token Telegram",
        "If Telegram Autenticado",
        "Consultar Disponibilidad FastAPI",
        "Llamar FastAPI Draft V2.7",
        "Llamar FastAPI Hold V2.7",
        "Enviar Respuesta Telegram",
        "Responder Canal Origen",
    ):
        assert required in nodes_by_name

    # Todos los nodos HTTP deben tener continueErrorOutput y rama de error cableada
    for http_name in (
        "Consultar Disponibilidad FastAPI",
        "Llamar Orquestador Central",
        "Llamar FastAPI Draft V2.7",
        "Llamar FastAPI Hold V2.7",
    ):
        node = nodes_by_name[http_name]
        assert node.get("onError") == "continueErrorOutput"
        assert len(data["connections"][http_name]["main"]) == 2

    assert "/api/v1/requests/draft" in nodes_by_name["Llamar FastAPI Draft V2.7"]["parameters"]["url"]
    assert "/api/v1/availability/holds" in nodes_by_name["Llamar FastAPI Hold V2.7"]["parameters"]["url"]


def test_02_telegram_availability_draft_hold_and_idempotency_v27():
    app = create_app()
    client = TestClient(app)
    sb = httpx.Client(timeout=10.0)

    d064 = sb.get(f"{SUPABASE_URL}/rest/v1/dealers?code=eq.SYN-064", headers=_sb_headers()).json()[0]
    srv_prev = sb.get(f"{SUPABASE_URL}/rest/v1/services?code=eq.SRV-PREV-10K", headers=_sb_headers()).json()[0]
    slot_id = create_test_slot(d064["id"], srv_prev["id"], "2027-04-12T16:00:00+00:00", "2027-04-12T17:00:00+00:00")
    created_req_ids: list[str] = []

    try:
        # 1. Consulta pública de disponibilidad como lo hace /disponibilidad en Telegram
        r_avail = client.get(
            "/api/v1/branches/SYN-064/availability",
            params={"date": "2027-04-12", "service_code": "SRV-PREV-10K", "only_bookable": "true"},
        )
        assert r_avail.status_code == 200
        assert any(s["slot_id"] == slot_id and s["is_bookable"] for s in r_avail.json()["slots"])

        # 2. Creación de borrador V2.7 para canal telegram + replay idempotente por update_id/message_id
        tg_chat_id = "9901001"
        tg_msg_id = uuid.uuid4().hex[:8]
        idem_key = f"telegram:tg_{tg_chat_id}:{tg_msg_id}"
        phone = f"+52442{str(uuid.uuid4().int % 10000000).zfill(7)}"
        draft_payload = {
            "idempotency_key": idem_key,
            "correlation_id": f"corr_tg_{tg_msg_id}",
            "dealer_code": "SYN-064",
            "service_code": "SRV-PREV-10K",
            "channel": "telegram",
            "message": "Necesito mantenimiento preventivo de 10,000 km",
            "privacy_notice_accepted": True,
            "privacy_notice_version": "v2.5-syn",
            "customer": {"first_name": "Ana", "last_name": "Prueba", "phone": phone,
                         "email": "pytest.telegram@example.invalid"},
            "vehicle": {"model": "Mazda3", "model_year": 2024, "odometer_km": 10000,
                        "vin_demo": f"SYNPY{uuid.uuid4().hex[:12].upper()}"},
        }
        r_draft_1 = client.post("/api/v1/requests/draft", headers={"X-API-Key": INTERNAL_TOKEN}, json=draft_payload)
        assert r_draft_1.status_code == 201
        req_id = r_draft_1.json()["request_id"]
        created_req_ids.append(req_id)

        r_draft_2 = client.post("/api/v1/requests/draft", headers={"X-API-Key": INTERNAL_TOKEN}, json=draft_payload)
        assert r_draft_2.status_code == 200
        assert r_draft_2.json()["idempotent_replay"] is True
        assert r_draft_2.json()["request_id"] == req_id

        # 3. Apartado temporal V2.7 con channel='telegram' sin confirmar cita aún
        hold_payload = {
            "slot_id": slot_id,
            "channel": "telegram",
            "hold_token": f"hold_{idem_key}",
            "service_id": srv_prev["id"],
            "request_id": req_id,
            "ttl_minutes": 15,
        }
        r_hold = client.post("/api/v1/availability/holds", headers={"X-API-Key": INTERNAL_TOKEN}, json=hold_payload)
        assert r_hold.status_code == 201
        assert r_hold.json()["channel"] == "telegram"
        assert r_hold.json()["status"] == "active"

        assert db_sql(f"SELECT status FROM public.service_requests WHERE id = '{req_id}';") == "pending_approval"
        assert db_sql(f"SELECT count(*) FROM public.appointments WHERE request_id = '{req_id}';") == "0"
    finally:
        cleanup_v27_test_entities(sb, created_req_ids, [slot_id])
        sb.close()


def test_03_register_telegram_webhook_validates_env_without_network():
    # El script combina secrets/deploy.dev.env con el entorno: quitar la variable no basta, porque
    # tomaba el token real del archivo y llamaba setWebhook con example.invalid, lo que dejaba sin
    # webhook al bot DEV cada vez que corría esta suite (hallazgo 2026-12-01). Se fuerza vacío y,
    # por si acaso, cualquier salida HTTPS va a un proxy inexistente.
    env = os.environ.copy()
    env["TELEGRAM_BOT_TOKEN"] = ""
    env["N8N_PUBLIC_WEBHOOK_BASE"] = "https://example.invalid"
    env["HTTPS_PROXY"] = env["https_proxy"] = "http://127.0.0.1:9"
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "register_telegram_webhook.py")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "TELEGRAM_BOT_TOKEN" in proc.stderr


def test_03b_register_telegram_webhook_rejects_reserved_host_before_network():
    """Con token presente, un dominio reservado (.invalid/.example/.test) se rechaza sin llamar a Telegram."""
    env = os.environ.copy()
    env["TELEGRAM_BOT_TOKEN"] = "000000:token-sintetico-no-real"
    env["N8N_PUBLIC_WEBHOOK_BASE"] = "https://example.invalid"
    env["TELEGRAM_WEBHOOK_SECRET_TOKEN"] = "secreto_sintetico_1234567890"
    env["HTTPS_PROXY"] = env["https_proxy"] = "http://127.0.0.1:9"
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "register_telegram_webhook.py")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "dominio reservado" in proc.stderr

