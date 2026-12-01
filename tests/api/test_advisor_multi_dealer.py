"""Alcance multiagencia del asesor en la API (migración 025) con gateway simulado."""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

from fastapi import status

from api.auth import (
    ActorContext,
    enforce_dealer_isolation,
    load_advisor_dealer_assignments,
    require_authenticated_actor,
)
from api.routers.approvals import submit_advisor_decision
from api.schemas import AdvisorDecisionRequest
from api.supabase_client import SupabaseAPIError

UID = "aaaaaaaa-0000-4000-8000-0000000000a1"
D1 = UUID("dddddddd-0000-4000-8000-000000000001")
D2 = UUID("dddddddd-0000-4000-8000-000000000002")
D3 = UUID("dddddddd-0000-4000-8000-000000000003")


def make_gateway(assignments):
    profile = [{"user_id": UID, "dealer_id": str(D1), "role": "advisor", "is_active": True}]

    async def rest_get(resource, params=None):
        if resource == "advisor_profiles":
            return profile
        if resource == "advisor_dealer_assignments":
            if isinstance(assignments, Exception):
                raise assignments
            return assignments
        raise AssertionError(f"recurso inesperado: {resource}")

    return SimpleNamespace(
        verify_auth_user=AsyncMock(return_value={"id": UID}),
        rest_get=AsyncMock(side_effect=rest_get),
    )


class AdvisorMultiDealerTests(unittest.IsolatedAsyncioTestCase):
    async def test_actor_incluye_agencias_asignadas_activas(self):
        gateway = make_gateway([{"dealer_id": str(D1)}, {"dealer_id": str(D2)}])
        actor = await require_authenticated_actor(
            authorization="Bearer token-sintetico", x_api_key=None,
            settings=SimpleNamespace(api_internal_token=""), gateway=gateway,
        )
        self.assertEqual(actor.dealer_id, D1)
        self.assertEqual(actor.allowed_dealer_ids, frozenset({D1, D2}))
        call = [c for c in gateway.rest_get.await_args_list if c.args[0] == "advisor_dealer_assignments"][0]
        self.assertEqual(call.kwargs["params"]["user_id"], f"eq.{UID}")
        self.assertEqual(call.kwargs["params"]["is_active"], "eq.true")

    async def test_falla_cerrada_si_la_tabla_no_existe(self):
        missing = SupabaseAPIError(status.HTTP_404_NOT_FOUND, "PGRST205", "tabla no encontrada")
        extra = await load_advisor_dealer_assignments(make_gateway(missing), UID)
        self.assertEqual(extra, frozenset())

    async def test_ignora_filas_malformadas(self):
        extra = await load_advisor_dealer_assignments(
            make_gateway([{"dealer_id": "no-uuid"}, {}, {"dealer_id": str(D2)}]), UID
        )
        self.assertEqual(extra, frozenset({D2}))

    def test_aislamiento_permite_principal_y_asignadas(self):
        actor = ActorContext("advisor", UUID(UID), D1, "advisor", frozenset({D2}))
        enforce_dealer_isolation(actor, D1)
        enforce_dealer_isolation(actor, D2)
        with self.assertRaises(SupabaseAPIError) as ctx:
            enforce_dealer_isolation(actor, D3)
        self.assertEqual(ctx.exception.status_code, status.HTTP_403_FORBIDDEN)

    def test_compatibilidad_con_actor_de_una_agencia(self):
        actor = ActorContext("advisor", UUID(UID), D1, "advisor")
        self.assertEqual(actor.allowed_dealer_ids, frozenset({D1}))
        enforce_dealer_isolation(actor, D1)
        with self.assertRaises(SupabaseAPIError):
            enforce_dealer_isolation(actor, D2)

    def test_servicio_interno_no_se_limita_por_agencia(self):
        enforce_dealer_isolation(ActorContext("service"), D3)

    async def test_inactiva_no_llega_porque_la_consulta_filtra_activas(self):
        gateway = make_gateway([{"dealer_id": str(D1)}])
        actor = await require_authenticated_actor(
            authorization="Bearer token-sintetico", x_api_key=None,
            settings=SimpleNamespace(api_internal_token=""), gateway=gateway,
        )
        self.assertEqual(actor.allowed_dealer_ids, frozenset({D1}))

    async def _decide(self, actor, dealer_id):
        rid = "eeeeeeee-0000-4000-8000-000000000001"
        result = {"ok": True, "idempotent_replay": False, "outcome": "awaiting_customer_info",
                  "correlation_id": "synthetic", "idempotency_key": "synthetic-key",
                  "data": {"request_id": rid, "decision_event_id": rid, "action": "request_more_info",
                           "previous_status": "pending_approval", "internal_status": "awaiting_customer_info",
                           "visible_status_es": "Esperando información"}}
        gateway = SimpleNamespace(
            settings=SimpleNamespace(slack_bot_token="", slack_approval_channel_id=""),
            rest_get=AsyncMock(return_value=[{"id": rid, "dealer_id": str(dealer_id)}]),
            rpc=AsyncMock(return_value=result),
        )
        body = AdvisorDecisionRequest(request_id=rid, action="request_more_info",
                                      idempotency_key="synthetic-key", observations="Falta kilometraje")
        from unittest.mock import patch
        with patch("api.routers.approvals._notify_customer_advisor_status_update", new_callable=AsyncMock):
            response = await submit_advisor_decision(body, actor, gateway)
        return response, gateway

    async def test_decision_en_agencia_asignada_llega_al_rpc(self):
        actor = ActorContext("advisor", UUID(UID), D1, "advisor", frozenset({D2}))
        response, gateway = await self._decide(actor, D2)
        self.assertTrue(response.ok)
        gateway.rpc.assert_awaited_once()
        self.assertEqual(gateway.rpc.await_args.kwargs["payload"]["p_payload"]["actor_user_id"], UID)

    async def test_decision_en_agencia_no_asignada_se_bloquea_antes_del_rpc(self):
        actor = ActorContext("advisor", UUID(UID), D1, "advisor", frozenset({D2}))
        with self.assertRaises(SupabaseAPIError) as ctx:
            await self._decide(actor, D3)
        self.assertEqual(ctx.exception.status_code, status.HTTP_403_FORBIDDEN)


if __name__ == "__main__":
    unittest.main()
