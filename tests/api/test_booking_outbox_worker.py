"""Pruebas unitarias del worker outbox sin Slack ni Supabase externos."""

from __future__ import annotations

import uuid

import pytest

from api.config import Settings
from api.jobs import process_booking_outbox as worker


def _settings() -> Settings:
    return Settings(
        supabase_url="http://supabase.test", supabase_anon_key="anon", supabase_service_role_key="service",
        api_internal_token="internal", rate_limit_per_minute=0, supabase_timeout_seconds=1.0, log_level="ERROR",
        api_base_url="http://api.test",
    )


class FakeGateway:
    def __init__(self, status="active"):
        self.calls = []
        self.status = status
        self.outbox_id = str(uuid.uuid4())
        self.claim_token = str(uuid.uuid4())
        self.request_id = str(uuid.uuid4())
        self.approval_id = str(uuid.uuid4())
        self.dealer_id = str(uuid.uuid4())
        self.hold_id = str(uuid.uuid4())

    async def rpc(self, name, payload):
        self.calls.append((name, payload))
        if name == "claim_booking_continuation":
            return [{
                "id": self.outbox_id, "claim_token": self.claim_token, "request_id": self.request_id,
                "approval_event_id": self.approval_id, "dealer_id": self.dealer_id, "hold_id": self.hold_id,
                "idempotency_key": "booking-continuation:" + self.approval_id,
            }]
        return {"ok": True}

    async def rest_get(self, resource, params=None):
        assert resource == "slot_holds"
        return [{
            "id": self.hold_id, "hold_token": "synthetic-hold-token", "status": self.status,
            "request_id": self.request_id, "dealer_id": self.dealer_id,
        }]


@pytest.mark.parametrize("hold_status", ["active", "converted"])
def test_worker_confirms_via_api_and_records_success_once(monkeypatch, hold_status):
    gateway = FakeGateway(status=hold_status)
    confirmations = []

    async def confirm(settings, row, token):
        confirmations.append((row["idempotency_key"], token))
        return {"id": str(uuid.uuid4())}

    monkeypatch.setattr(worker, "_confirm_through_api", confirm)
    result = pytest.importorskip("asyncio").run(worker.process_booking_outbox_batch(settings=_settings(), gateway=gateway))

    assert result == {"claimed": 1, "processed": 1, "retry_or_failed": 0, "claim_errors": 0}
    assert confirmations[0][0] == "booking-continuation:" + gateway.approval_id
    assert confirmations[0][1] == "synthetic-hold-token"
    record = [call for call in gateway.calls if call[0] == "record_booking_continuation_result"]
    assert len(record) == 1
    assert record[0][1]["p_success"] is True
    assert record[0][1]["p_claim_token"] == gateway.claim_token


def test_worker_records_sanitized_failure_without_leaking_exception(monkeypatch):
    gateway = FakeGateway()

    async def fail(settings, row, token):
        raise RuntimeError("sensitive-token-must-not-be-stored")

    monkeypatch.setattr(worker, "_confirm_through_api", fail)
    result = pytest.importorskip("asyncio").run(worker.process_booking_outbox_batch(settings=_settings(), gateway=gateway))

    assert result["retry_or_failed"] == 1
    record = [call for call in gateway.calls if call[0] == "record_booking_continuation_result"]
    assert record[0][1]["p_success"] is False
    assert record[0][1]["p_error_code"] == "INTERNAL_ERROR"
    assert "sensitive-token" not in record[0][1]["p_error_message"]
