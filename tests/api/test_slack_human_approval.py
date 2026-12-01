"""Pruebas locales con mocks: no se conecta a Slack ni a Supabase."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from api.auth import get_gateway
from api.config import Settings, get_settings
from api.main import create_app
from api.supabase_client import SupabaseAPIError

ADVISOR_UUID = "aaaaaaaa-1111-4111-8111-111111111064"
REQUEST_UUID = "f1111111-1111-4111-8111-111111111064"


class FakeGateway:
    def __init__(self, result=None, error=None):
        self.calls = []
        self.result = result or {"ok": True, "http_status": 200, "idempotent_replay": False, "outcome": "approved_for_booking"}
        self.error = error

    async def rpc(self, name, payload):
        self.calls.append((name, payload))
        if self.error:
            raise self.error
        return self.result


def _settings(**overrides):
    values = dict(
        supabase_url="http://supabase.test", supabase_anon_key="anon", supabase_service_role_key="service",
        api_internal_token="internal", rate_limit_per_minute=0, supabase_timeout_seconds=1.0,
        log_level="ERROR", slack_signing_secret="synthetic-signing-secret", slack_bot_token="synthetic-bot-token",
        slack_team_id="T00000001", slack_approval_channel_id="C00000001",
        slack_advisor_mapping=json.dumps({"U00000001": ADVISOR_UUID}),
    )
    values.update(overrides)
    return Settings(**values)


def _client(monkeypatch, gateway=None, settings=None):
    from unittest.mock import AsyncMock
    monkeypatch.setattr("api.routers.slack.close_approval_message", AsyncMock())
    app = create_app()
    app.dependency_overrides[get_gateway] = lambda: gateway or FakeGateway()
    app.dependency_overrides[get_settings] = lambda: settings or _settings()
    return TestClient(app)


def _post(client, payload, *, signing_secret="synthetic-signing-secret", timestamp=None, signature_override=None):
    ts = str(timestamp or int(time.time()))
    raw = urlencode({"payload": json.dumps(payload, separators=(",", ":"))}).encode()
    base = b"v0:" + ts.encode() + b":" + raw
    signature = "v0=" + hmac.new(signing_secret.encode(), base, hashlib.sha256).hexdigest()
    return client.post(
        "/api/v1/slack/interactions", content=raw,
        headers={"content-type": "application/x-www-form-urlencoded", "x-slack-request-timestamp": ts,
                 "x-slack-signature": signature_override or signature},
    )


def _action_payload(action_id="mazda_approve", *, user="U00000001", channel="C00000001"):
    return {
        "type": "block_actions", "team": {"id": "T00000001"}, "user": {"id": user},
        "channel": {"id": channel}, "message": {"ts": "1700000000.000001"},
        "trigger_id": "synthetic-trigger", "actions": [{"action_id": action_id, "value": REQUEST_UUID}],
    }


def test_signature_accepts_valid_and_rejects_invalid_or_stale(monkeypatch):
    client = _client(monkeypatch)
    try:
        assert _post(client, _action_payload()).status_code == 200
        assert _post(client, _action_payload(), signature_override="v0=bad").status_code == 401
        assert _post(client, _action_payload(), timestamp=1).status_code == 401
    finally:
        client.close()


@pytest.mark.parametrize("payload,expected", [
    ({"type": "block_actions", "team": {"id": "T999"}, "user": {"id": "U00000001"}}, 403),
    (_action_payload(user="U99999999"), 403),
    (_action_payload(channel="C99999999"), 403),
    (_action_payload("unexpected_action"), 400),
])
def test_rejects_untrusted_workspace_user_channel_and_action(monkeypatch, payload, expected):
    client = _client(monkeypatch)
    try:
        assert _post(client, payload).status_code == expected
    finally:
        client.close()


def test_approve_uses_authorized_backend_rpc_and_does_not_confirm_appointment(monkeypatch):
    gateway = FakeGateway()
    client = _client(monkeypatch, gateway=gateway)
    try:
        response = _post(client, _action_payload())
        assert response.status_code == 200
        assert "no confirma la cita" in response.json()["text"]
        name, args = gateway.calls[0]
        assert name == "process_advisor_decision"
        payload = args["p_payload"]
        assert payload["action"] == "authorize"
        assert payload["actor_user_id"] == ADVISOR_UUID
        assert payload["expected_status"] == "pending_approval"
        assert "slot_id" not in payload
    finally:
        client.close()


def test_reject_opens_modal_without_recording_early(monkeypatch):
    gateway = FakeGateway()
    opened = []

    async def fake_open(settings, trigger_id, request_id, user_id, message_ts):
        opened.append((trigger_id, request_id, user_id, message_ts))

    monkeypatch.setattr("api.routers.slack._open_rejection_modal", fake_open)
    client = _client(monkeypatch, gateway=gateway)
    try:
        assert _post(client, _action_payload("mazda_reject")).status_code == 200
        assert opened == [("synthetic-trigger", REQUEST_UUID, "U00000001", "1700000000.000001")]
        assert gateway.calls == []
    finally:
        client.close()


def _modal_payload(*, user="U00000001", request_id=REQUEST_UUID, observations="Refacción no disponible"):
    return {
        "type": "view_submission", "team": {"id": "T00000001"}, "user": {"id": user},
        "view": {
            "callback_id": "mazda_posventa_rejection",
            "private_metadata": json.dumps({"request_id": request_id, "slack_user_id": "U00000001", "message_ts": "1700000000.000001"}),
            "state": {"values": {"observations_block": {"observations_input": {"value": observations}}}},
        },
    }


def test_reject_requires_observations_and_records_valid_reason(monkeypatch):
    gateway = FakeGateway(result={"ok": True, "http_status": 200, "outcome": "rejected"})
    client = _client(monkeypatch, gateway=gateway)
    try:
        missing = _post(client, _modal_payload(observations=""))
        assert missing.status_code == 200
        assert missing.json()["response_action"] == "errors"
        assert gateway.calls == []
        valid = _post(client, _modal_payload())
        assert valid.status_code == 200
        name, args = gateway.calls[0]
        assert name == "process_advisor_decision"
        assert args["p_payload"]["action"] == "reject"
        assert args["p_payload"]["observations"] == "Refacción no disponible"
    finally:
        client.close()


def test_modal_cannot_be_submitted_by_different_slack_user(monkeypatch):
    gateway = FakeGateway()
    client = _client(monkeypatch, gateway=gateway)
    try:
        assert _post(client, _modal_payload(user="U00000002")).status_code == 403
        assert gateway.calls == []
    finally:
        client.close()


@pytest.mark.parametrize("result,expected_text", [
    ({"ok": True, "idempotent_replay": True, "outcome": "approved_for_booking"}, "ya había sido registrada"),
    ({"ok": False, "http_status": 409, "outcome": "conflict", "error": {"message_es": "STATE_CONFLICT"}}, "STATE_CONFLICT"),
])
def test_duplicate_replay_and_resolved_request_are_reported(monkeypatch, result, expected_text):
    client = _client(monkeypatch, gateway=FakeGateway(result=result))
    try:
        response = _post(client, _action_payload())
        assert response.status_code == 200
        assert expected_text in response.json()["text"]
    finally:
        client.close()


def test_expired_request_is_rejected_by_database_result(monkeypatch):
    gateway = FakeGateway(result={"ok": False, "http_status": 410, "outcome": "expired"})
    client = _client(monkeypatch, gateway=gateway)
    try:
        response = _post(client, _action_payload())
        assert response.status_code == 200
        assert response.json()["response_type"] == "ephemeral"
        assert "venció" in response.json()["text"]
    finally:
        client.close()


@pytest.mark.parametrize(
    "error,expected_text",
    [
        (SupabaseAPIError(409, "STATE_CONFLICT", "detalle interno"), "ya fue procesada"),
        (SupabaseAPIError(410, "APPROVAL_EXPIRED", "detalle interno"), "venció"),
    ],
)
def test_database_decision_errors_are_acknowledged_as_slack_ephemeral_responses(monkeypatch, error, expected_text):
    gateway = FakeGateway(error=error)
    client = _client(monkeypatch, gateway=gateway)
    try:
        response = _post(client, _action_payload())
        assert response.status_code == 200
        assert response.json()["response_type"] == "ephemeral"
        assert expected_text in response.json()["text"]
        assert "detalle interno" not in response.text
    finally:
        client.close()


@pytest.mark.parametrize(
    "error,expected_text",
    [
        (SupabaseAPIError(409, "STATE_CONFLICT", "detalle interno"), "ya fue procesada"),
        (SupabaseAPIError(410, "APPROVAL_EXPIRED", "detalle interno"), "venció"),
    ],
)
def test_database_decision_errors_update_rejection_modal_without_http_error(monkeypatch, error, expected_text):
    gateway = FakeGateway(error=error)
    client = _client(monkeypatch, gateway=gateway)
    try:
        response = _post(client, _modal_payload())
        assert response.status_code == 200
        assert response.json()["response_action"] == "update"
        assert expected_text in response.json()["view"]["blocks"][0]["text"]["text"]
        assert "detalle interno" not in response.text
    finally:
        client.close()


def test_backend_persistence_error_returns_sanitized_503(monkeypatch):
    gateway = FakeGateway(error=SupabaseAPIError(503, "SUPABASE_UNAVAILABLE", "No fue posible conectar con Supabase."))
    client = _client(monkeypatch, gateway=gateway)
    try:
        response = _post(client, _action_payload())
        assert response.status_code == 503
        assert "service" not in response.text.lower()
        assert "synthetic-signing-secret" not in response.text
    finally:
        client.close()


def test_missing_signing_secret_fails_closed(monkeypatch):
    settings = _settings(slack_signing_secret="")
    client = _client(monkeypatch, settings=settings)
    try:
        assert _post(client, _action_payload()).status_code == 401
    finally:
        client.close()


def test_notification_workflow_is_inactive_and_has_no_credentials_or_real_secrets():
    from pathlib import Path

    workflow = json.loads(Path("n8n/workflows/mazda-posventa-slack-human-approval-dev-sanitized.json").read_text())
    assert workflow["active"] is False
    encoded = json.dumps(workflow)
    assert "credentials" not in encoded
    assert "SUPABASE_SERVICE_ROLE_KEY" not in encoded
    assert "appointment_confirmed: false" in encoded or "no confirma una cita" in encoded
