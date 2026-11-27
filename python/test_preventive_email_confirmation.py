#!/usr/bin/env python3
"""Pruebas unitarias del flujo de confirmación preventiva por correo (ventana de 1 hora)."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "qa"))

os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-sintetico")

from api.config import Settings  # noqa: E402
from api.email_service import (  # noqa: E402
    build_preventive_confirmation_email,
    generate_confirmation_token,
    hash_confirmation_token,
    send_smtp_email_sync,
)
from smtp_qa_mock import SmtpQaMockServer  # noqa: E402


def _settings(**overrides) -> Settings:
    base = dict(
        supabase_url="http://127.0.0.1:54321",
        supabase_anon_key="anon",
        supabase_service_role_key="service",
        api_internal_token="token",
        rate_limit_per_minute=0,
        supabase_timeout_seconds=5.0,
        log_level="INFO",
    )
    base.update(overrides)
    return Settings(**base)


def _sample_message():
    return build_preventive_confirmation_email(
        to_email="qa.sintetico@example.invalid",
        from_email="citas@mazda-demo.invalid",
        customer_name="Laura Pérez",
        request_number="REQ-DRF-TEST0001",
        dealer_name="Concesionaria ficticia 064 — NO REAL",
        dealer_address="Blvd. Ficticio 400, Querétaro",
        service_name="S3 · Mantenimiento Preventivo 30,000 km",
        slot_date="2026-11-27",
        slot_time="14:00",
        expires_at_label="13:45 hrs",
        confirm_url="https://api.example.invalid/api/v1/appointments/confirm-email?token=abc",
    )


class TestPreventiveEmailConfirmation(unittest.TestCase):
    def test_token_hash_is_deterministic_and_not_raw(self) -> None:
        raw, token_hash = generate_confirmation_token()
        self.assertGreaterEqual(len(raw), 32)
        self.assertEqual(len(token_hash), 64)
        self.assertNotEqual(raw, token_hash)
        self.assertEqual(hash_confirmation_token(raw), token_hash)
        self.assertEqual(hash_confirmation_token(f"  {raw}  "), token_hash)

    def test_email_contains_one_hour_warning_link_and_detail(self) -> None:
        msg = _sample_message()
        self.assertIn("1 hora", msg["Subject"])
        plain = msg.get_body(preferencelist=("plain",)).get_content()
        html_part = msg.get_body(preferencelist=("html",)).get_content()
        for body in (plain, html_part):
            self.assertIn("1 hora", body)
            self.assertIn("REQ-DRF-TEST0001", body)
            self.assertIn("confirm-email?token=abc", body)
            self.assertIn("2026-11-27", body)
        self.assertIn("se liberará", plain)

    def test_send_is_skipped_without_smtp_host(self) -> None:
        status, err = send_smtp_email_sync(_settings(smtp_host=""), _sample_message())
        self.assertEqual(status, "skipped")
        self.assertIn("SMTP_HOST", err or "")

    def test_send_succeeds_against_local_mock_250(self) -> None:
        srv = SmtpQaMockServer(host="127.0.0.1", port=0, mode="accept_250")
        port = srv.start()
        try:
            cfg = _settings(smtp_host="127.0.0.1", smtp_port=port, smtp_use_tls=False, smtp_timeout_seconds=3.0)
            status, err = send_smtp_email_sync(cfg, _sample_message())
        finally:
            srv.stop()
        self.assertEqual(status, "sent", msg=err)

    def test_send_reports_failed_on_550_without_raising(self) -> None:
        srv = SmtpQaMockServer(host="127.0.0.1", port=0, mode="reject_550")
        port = srv.start()
        try:
            cfg = _settings(smtp_host="127.0.0.1", smtp_port=port, smtp_use_tls=False, smtp_timeout_seconds=3.0)
            status, err = send_smtp_email_sync(cfg, _sample_message())
        finally:
            srv.stop()
        self.assertEqual(status, "failed")
        self.assertTrue(err)

    def test_migration_019_is_additive_and_restricted(self) -> None:
        sql = (ROOT / "supabase/migrations/20261125001900_preventive_email_confirmation.sql").read_text(encoding="utf-8")
        self.assertIn("create table if not exists public.customer_email_confirmations", sql)
        self.assertIn("token_hash text not null unique", sql)
        self.assertIn("confirm_preventive_appointment_by_token", sql)
        self.assertIn("v_req.service_type <> 'preventive'", sql)
        self.assertIn("revoke all on function public.confirm_preventive_appointment_by_token(text, text) from public, anon, authenticated", sql)
        self.assertNotIn("create or replace function public.confirm_appointment_from_slot", sql)
        self.assertNotIn("create or replace function public.process_advisor_decision", sql)

    def test_workflows_use_60_minutes_for_preventive_and_require_email(self) -> None:
        adapt = json.loads((ROOT / "n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json").read_text(encoding="utf-8"))
        nodes = {n["name"]: n for n in adapt["nodes"]}
        eval_js = nodes["Evaluar Persistencia"]["parameters"]["jsCode"]
        self.assertIn("const effectiveTtlMinutes = isPreventiveFlow ? 60 : 15;", eval_js)
        self.assertIn("hasValidEmail", eval_js)
        self.assertIn("hasValidVin", eval_js)
        self.assertIn("effective_ttl_minutes", nodes["Llamar FastAPI Hold V2.7"]["parameters"]["jsonBody"])
        fmt_js = nodes["Formatear Respuesta Canal"]["parameters"]["jsCode"]
        self.assertIn("solo dispones de 1 hora", fmt_js)
        self.assertIn("pending_customer_confirmation", fmt_js)
        ia = json.loads((ROOT / "n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json").read_text(encoding="utf-8"))
        agent = next(n for n in ia["nodes"] if n["name"] == "Mazda Posventa AI Agent")
        self.assertIn("SOLO dispone de 1 hora", agent["parameters"]["options"]["systemMessage"])

    def test_frontend_minimize_icon_and_one_hour_copy(self) -> None:
        html_src = (ROOT / "frontend/chat.html").read_text(encoding="utf-8")
        self.assertIn('id="btn-close-chat"', html_src)
        self.assertIn("Minimizar asistente (conserva tu conversación)", html_src)
        self.assertNotIn('aria-label="Minimizar asistente">\n        ✕', html_src)
        js_src = (ROOT / "frontend/js/chat.js").read_text(encoding="utf-8")
        self.assertIn("const ttlMinutes = isPreventive ? 60 : 15;", js_src)
        self.assertIn("solo dispones de 1 hora", js_src)


if __name__ == "__main__":
    unittest.main()
