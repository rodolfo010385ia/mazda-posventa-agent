#!/usr/bin/env python3
"""Pruebas unitarias locales del mock SMTP QA (modos 4xx, 5xx y ambiguo)."""

from __future__ import annotations

import smtplib
import socket
import sys
import unittest
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "qa"))

from smtp_qa_mock import SmtpQaMockServer  # noqa: E402


def build_synthetic_message() -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = "citas-posventa@mazda-demo.invalid"
    msg["To"] = "qa.sintetico@example.invalid"
    msg["Subject"] = "Confirmación de cita Mazda - CONF-MOCK-QA"
    msg.set_content("Solicitud: REQ-MOCK-QA\nSucursal: Mazda Test 064")
    return msg


class TestSmtpQaMock(unittest.TestCase):
    def test_reject_450_after_data(self) -> None:
        srv = SmtpQaMockServer(host="127.0.0.1", port=0, mode="reject_450")
        port = srv.start()
        try:
            with self.assertRaises(smtplib.SMTPDataError) as ctx:
                with smtplib.SMTP("127.0.0.1", port, timeout=5) as client:
                    client.send_message(build_synthetic_message())
            self.assertEqual(ctx.exception.smtp_code, 450)
            self.assertEqual(len(srv.events), 1)
            self.assertFalse(srv.events[0]["accepted_by_provider"])
        finally:
            srv.stop()

    def test_reject_451_after_data(self) -> None:
        srv = SmtpQaMockServer(host="127.0.0.1", port=0, mode="reject_451")
        port = srv.start()
        try:
            with self.assertRaises(smtplib.SMTPDataError) as ctx:
                with smtplib.SMTP("127.0.0.1", port, timeout=5) as client:
                    client.send_message(build_synthetic_message())
            self.assertEqual(ctx.exception.smtp_code, 451)
            self.assertEqual(len(srv.events), 1)
            self.assertFalse(srv.events[0]["accepted_by_provider"])
        finally:
            srv.stop()

    def test_reject_550_after_data(self) -> None:
        srv = SmtpQaMockServer(host="127.0.0.1", port=0, mode="reject_550")
        port = srv.start()
        try:
            with self.assertRaises(smtplib.SMTPDataError) as ctx:
                with smtplib.SMTP("127.0.0.1", port, timeout=5) as client:
                    client.send_message(build_synthetic_message())
            self.assertEqual(ctx.exception.smtp_code, 550)
            self.assertEqual(len(srv.events), 1)
            self.assertFalse(srv.events[0]["accepted_by_provider"])
        finally:
            srv.stop()

    def test_reject_554_after_data(self) -> None:
        srv = SmtpQaMockServer(host="127.0.0.1", port=0, mode="reject_554")
        port = srv.start()
        try:
            with self.assertRaises(smtplib.SMTPDataError) as ctx:
                with smtplib.SMTP("127.0.0.1", port, timeout=5) as client:
                    client.send_message(build_synthetic_message())
            self.assertEqual(ctx.exception.smtp_code, 554)
            self.assertEqual(len(srv.events), 1)
            self.assertFalse(srv.events[0]["accepted_by_provider"])
        finally:
            srv.stop()

    def test_ambiguous_disconnect_stores_before_drop(self) -> None:
        srv = SmtpQaMockServer(host="127.0.0.1", port=0, mode="ambiguous_disconnect")
        port = srv.start()
        try:
            with self.assertRaises(smtplib.SMTPServerDisconnected):
                with smtplib.SMTP("127.0.0.1", port, timeout=5) as client:
                    client.send_message(build_synthetic_message())
            self.assertEqual(len(srv.events), 1)
            self.assertTrue(srv.events[0]["accepted_by_provider"])
            self.assertGreater(srv.events[0]["bytes_received"], 0)
            self.assertEqual(srv.events[0]["outcome"], "accepted_then_disconnected_without_250")
        finally:
            srv.stop()

    def test_ambiguous_timeout_stores_before_timeout(self) -> None:
        srv = SmtpQaMockServer(host="127.0.0.1", port=0, mode="ambiguous_timeout", hang_seconds=3.0)
        port = srv.start()
        try:
            with self.assertRaises((smtplib.SMTPServerDisconnected, socket.timeout, TimeoutError)) as ctx:
                with smtplib.SMTP("127.0.0.1", port, timeout=0.5) as client:
                    client.send_message(build_synthetic_message())
            self.assertIn("timed out", str(ctx.exception).lower())
            self.assertEqual(len(srv.events), 1)
            self.assertTrue(srv.events[0]["accepted_by_provider"])
            self.assertGreater(srv.events[0]["bytes_received"], 0)
            self.assertEqual(srv.events[0]["outcome"], "accepted_then_silent_timeout_without_250")
        finally:
            srv.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
