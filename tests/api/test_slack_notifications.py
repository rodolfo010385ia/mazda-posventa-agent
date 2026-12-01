"""Avisos Slack con transportes simulados: privacidad, fallos y replay de decisión."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import UUID

import httpx

from api.auth import ActorContext
from api.routers.approvals import submit_advisor_decision
from api.schemas import AdvisorDecisionRequest
from api.slack_notifications import close_approval_message, notify_pending_approval

RID = "aaaaaaaa-1111-4111-8111-111111111064"
AID = "bbbbbbbb-1111-4111-8111-111111111064"
DID = "cccccccc-1111-4111-8111-111111111064"


class SlackNotificationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = SimpleNamespace(slack_bot_token="synthetic", slack_approval_channel_id="C00000001")
        self.gateway = SimpleNamespace(rest_get=AsyncMock(side_effect=[
            [{"id": RID, "request_number": "REQ-SYN", "dealer_id": DID, "status": "pending_approval",
              "service_type": "corrective", "is_safety_critical": False,
              "email": "privado@example.invalid", "symptoms": "texto libre privado"}],
            [{"code": "SYN-064"}],
        ]))

    async def test_envia_solo_metadatos_y_botones_sin_decision(self):
        with patch("api.slack_notifications.httpx.AsyncClient") as client:
            post = client.return_value.__aenter__.return_value.post
            post.return_value = httpx.Response(200, json={"ok": True})
            self.assertEqual(await notify_pending_approval(self.gateway, self.settings, RID), "sent")
            payload = post.call_args.kwargs["json"]
            raw = json.dumps(payload)
            self.assertNotIn("privado", raw)
            self.assertEqual(payload["blocks"][-1]["elements"][0]["value"], RID)

    async def test_error_slack_no_revierte_decision(self):
        with patch("api.slack_notifications.httpx.AsyncClient") as client:
            client.return_value.__aenter__.return_value.post.return_value = httpx.Response(200, json={"ok": False, "error": "not_in_channel"})
            self.assertEqual(await notify_pending_approval(self.gateway, self.settings, RID), "failed")

    async def test_timeout_controlado(self):
        with patch("api.slack_notifications.httpx.AsyncClient") as client:
            client.return_value.__aenter__.return_value.post.side_effect = httpx.ReadTimeout("simulado")
            self.assertEqual(await notify_pending_approval(self.gateway, self.settings, RID), "failed")

    async def test_decision_persistida_retira_botones_en_aprobacion_rechazo_y_replay(self):
        with patch("api.slack_notifications.httpx.AsyncClient") as client:
            post = client.return_value.__aenter__.return_value.post
            post.return_value = httpx.Response(200, json={"ok": True})
            for decision in ["authorize", "reject"]:
                await close_approval_message(self.settings, "123.456", RID, decision, {"ok": True, "idempotent_replay": True})
                payload = post.call_args.kwargs["json"]
                self.assertEqual(payload["ts"], "123.456")
                self.assertNotIn('"actions"', json.dumps(payload))
            post.reset_mock()
            await close_approval_message(self.settings, "123.456", RID, "authorize", {"ok": False})
            post.assert_not_called()

    async def test_fallo_visual_no_propaga_error_ni_repite_decision(self):
        with patch("api.slack_notifications.httpx.AsyncClient") as client:
            post = client.return_value.__aenter__.return_value.post
            post.side_effect = httpx.ReadTimeout("simulado")
            await close_approval_message(self.settings, "123.456", RID, "authorize", {"ok": True})
            self.assertEqual(post.await_count, 1)

    async def test_preventivo_ordinario_y_estado_final_no_publican(self):
        with patch("api.slack_notifications.httpx.AsyncClient") as client:
            for row in [{"status": "confirmed"}, {"status": "pending_approval", "service_type": "preventive"}]:
                self.gateway.rest_get = AsyncMock(return_value=[row])
                self.assertEqual(await notify_pending_approval(self.gateway, self.settings, RID), "skipped")
            client.assert_not_called()

    async def test_solo_transicion_nueva_a_aprobacion_dispara_aviso(self):
        actor = ActorContext("advisor", UUID(AID), UUID(DID), "advisor")
        for replay, action, target in [(False, "mark_parts_available", "pending_approval"),
                                       (True, "mark_parts_available", "pending_approval"),
                                       (False, "authorize", "pending_approval"),
                                       (False, "mark_parts_available", "confirmed")]:
            result = {"ok": True, "idempotent_replay": replay, "outcome": target,
                      "correlation_id": "synthetic", "idempotency_key": "synthetic",
                      "data": {"request_id": RID, "decision_event_id": AID, "action": action,
                               "previous_status": "pending_parts_verification", "internal_status": target,
                               "visible_status_es": "Pendiente"}}
            gateway = SimpleNamespace(settings=self.settings, rest_get=AsyncMock(return_value=[{"id": RID, "dealer_id": DID}]), rpc=AsyncMock(return_value=result))
            with patch("api.routers.approvals.notify_pending_approval", new_callable=AsyncMock, return_value="sent") as notify:
                response = await submit_advisor_decision(AdvisorDecisionRequest(request_id=RID, action=action, idempotency_key="synthetic"), actor, gateway)
                expected = not replay and action == "mark_parts_available" and target == "pending_approval"
                self.assertEqual(notify.await_count, int(expected))
                self.assertEqual(response.slack_notification, "sent" if expected else None)
