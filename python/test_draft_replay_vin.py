"""El replay llega a la RPC sin eludir conflictos de VIN de otra solicitud."""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import Response

from api.auth import ActorContext
from api.routers.requests import create_draft_request, lookup_request_replay
from api.schemas import CreateDraftRequestPayload
from api.supabase_client import SupabaseAPIError

RID = "aaaaaaaa-1111-4111-8111-111111111064"
DID = "bbbbbbbb-1111-4111-8111-111111111064"


class DraftReplayVinTests(unittest.IsolatedAsyncioTestCase):
    async def test_consulta_replay_verifica_cita_y_no_devuelve_contacto(self):
        gateway = SimpleNamespace(rest_get=AsyncMock(side_effect=[
            [{"id": RID, "request_number": "REQ-SYN", "dealer_id": DID, "status": "confirmed"}], [{"id": RID}],
        ]))
        result = await lookup_request_replay("synthetic-replay", ActorContext("service"), gateway)
        self.assertTrue(result["appointment_confirmed"])
        self.assertNotIn("customer", result)
        self.assertNotIn("hold_token", result)

    async def test_consulta_replay_respeta_aislamiento_y_ausencia(self):
        from uuid import UUID
        gateway = SimpleNamespace(rest_get=AsyncMock(return_value=[]))
        self.assertEqual(await lookup_request_replay("synthetic-replay", ActorContext("service"), gateway), {"found": False})
        gateway.rest_get.return_value = [{"id": RID, "request_number": "REQ-SYN", "dealer_id": DID, "status": "rejected"}]
        actor = ActorContext("advisor", UUID(RID), UUID("cccccccc-1111-4111-8111-111111111064"), "advisor")
        with self.assertRaises(SupabaseAPIError) as ctx:
            await lookup_request_replay("synthetic-replay", actor, gateway)
        self.assertEqual(ctx.exception.status_code, 403)

    async def test_replay_excluye_solo_su_folio_y_devuelve_estado_persistido(self):
        await self._run(True)

    async def test_clave_nueva_no_excluye_el_vehiculo_ya_reservado(self):
        await self._run(False)

    async def _run(self, replay):
        body = CreateDraftRequestPayload(
            idempotency_key="synthetic-replay", dealer_code="SYN-064", channel="telegram",
            privacy_notice_accepted=True, privacy_notice_version="v2.5-syn",
            customer={"first_name": "Prueba", "last_name": "Replay", "phone": "+12025550164"},
            vehicle={"model": "Mazda 3", "model_year": 2021, "vin_demo": "SYNDEV20261130008"},
        )
        async def rpc(name, payload):
            if name == "check_active_booking_by_vin":
                self.assertEqual(payload["p_exclude_request_id"], RID if replay else None)
                return {"has_active_booking": not replay}
            return {"ok": True, "idempotent_replay": True, "request_id": RID, "request_number": "REQ-SYN",
                    "status": "confirmed", "dealer_id": DID}
        gateway = SimpleNamespace(rest_get=AsyncMock(return_value=[{"id": RID}] if replay else []), rpc=AsyncMock(side_effect=rpc))
        response = Response()
        with patch("api.routers.requests.resolve_branch", AsyncMock(return_value={"id": DID, "code": "SYN-064"})):
            if replay:
                result = await create_draft_request(body, response, ActorContext("service"), gateway)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(result.status, "confirmed")
                self.assertEqual(gateway.rest_get.call_args.kwargs["params"]["dealer_id"], "eq."+DID)
            else:
                with self.assertRaises(SupabaseAPIError) as ctx:
                    await create_draft_request(body, response, ActorContext("service"), gateway)
                self.assertEqual(ctx.exception.status_code, 409)
                self.assertEqual(gateway.rpc.await_count, 1)
