"""El replay llega a la RPC sin eludir conflictos de VIN de otra solicitud."""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from api.auth import ActorContext, get_gateway
from api.config import get_settings
from api.routers.requests import create_draft_request, router
from api.schemas import CreateDraftRequestPayload
from api.supabase_client import SupabaseAPIError

RID = "aaaaaaaa-1111-4111-8111-111111111064"
DID = "bbbbbbbb-1111-4111-8111-111111111064"


class ReplayLookupTests(unittest.TestCase):
    path = "/api/v1/requests/replay"
    service_headers = {"X-API-Key": "synthetic-replay-token"}

    def setUp(self):
        self.gateway = SimpleNamespace(rest_get=AsyncMock(), verify_auth_user=AsyncMock())
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.dependency_overrides[get_gateway] = lambda: self.gateway
        app.dependency_overrides[get_settings] = lambda: SimpleNamespace(
            api_internal_token=self.service_headers["X-API-Key"],
        )
        self.client = self.enterContext(TestClient(app))

    def test_consulta_replay_verifica_cita_y_no_devuelve_datos_privados(self):
        self.gateway.rest_get.side_effect = [
            [{
                "id": RID, "request_number": "REQ-SYN", "status": "confirmed", "is_safety_critical": True,
                "customer": "sintético", "vin": "SYNDEV20261130008", "hold_token": "sintético",
            }],
            [{"id": RID}],
        ]
        response = self.client.post(self.path, json={"idempotency_key": "  synthetic-replay  "}, headers=self.service_headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "found": True, "request_id": RID, "request_number": "REQ-SYN", "status": "confirmed",
            "appointment_confirmed": True, "safety_alert": True,
        })
        self.assertEqual(self.gateway.rest_get.await_args_list[0].kwargs["params"]["idempotency_key"], "eq.synthetic-replay")

    def test_consulta_replay_service_sin_resultado(self):
        self.gateway.rest_get.return_value = []
        response = self.client.post(self.path, json={"idempotency_key": "synthetic-replay"}, headers=self.service_headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"found": False})
        self.gateway.rest_get.assert_awaited_once()

    def test_consulta_replay_rechaza_asesor_antes_de_autenticar_con_supabase(self):
        response = self.client.post(
            self.path, json={"idempotency_key": "synthetic-replay"},
            headers={"Authorization": "Bearer synthetic-advisor"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["detail"]["error_code"], "REPLAY_LOOKUP_FORBIDDEN")
        self.gateway.verify_auth_user.assert_not_called()
        self.gateway.rest_get.assert_not_called()

    def test_replay_rechaza_get_y_valida_longitud_despues_de_recortar(self):
        self.assertEqual(self.client.get(self.path, headers=self.service_headers).status_code, 405)
        for key in ("    ", " abc ", "a" * 129):
            with self.subTest(key=key):
                response = self.client.post(self.path, json={"idempotency_key": key}, headers=self.service_headers)
                self.assertEqual(response.status_code, 422)
        self.gateway.rest_get.assert_not_called()


class DraftReplayVinTests(unittest.IsolatedAsyncioTestCase):
    async def test_replay_excluye_solo_su_folio_y_devuelve_estado_persistido(self):
        await self._run(True)

    async def test_clave_nueva_no_excluye_el_vehiculo_ya_reservado(self):
        await self._run(False)

    async def _run(self, replay):
        body = CreateDraftRequestPayload(
            idempotency_key="synthetic-replay", dealer_code="SYN-064", channel="telegram", service_type="preventive",
            privacy_notice_accepted=True, privacy_notice_version="v2.5-syn",
            customer={"first_name": "Prueba", "last_name": "Replay", "phone": "+12025550164",
                      "email": "prueba.replay@example.invalid"},
            vehicle={"model": "Mazda 3", "model_year": 2021, "odometer_km": 30000, "vin_demo": "SYNDEV20261130008"},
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
