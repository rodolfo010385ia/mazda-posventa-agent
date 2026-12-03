"""Agente de monitoreo (migración 032) con Gemini simulado. Datos 100 % sintéticos."""

import json
import unittest
from dataclasses import replace
from datetime import datetime, timezone

import httpx

from api.monitoring_agent import (
    SYSTEM_PROMPT,
    AgentSettings,
    agent_settings,
    metric_exists,
    run_monitoring_agent,
    scrub,
    validate_findings,
)

KEY = "llave-gemini-sintetica-NO-REAL-123"
NOW = datetime(2030, 1, 15, 12, 0, tzinfo=timezone.utc)
SETTINGS = AgentSettings(enabled=True, api_key=KEY, model="gemini-prueba", base_url="https://gemini.example.invalid/v1beta",
                         window_hours=24, every_hours=5)

KPIS = {
    "embudo": {"conversaciones": 3, "turnos": 4, "solicitudes": 1, "citas_confirmadas": 0},
    "respuesta": {"flujo_canal_ms": {"n": 2, "p50": 3000, "p95": 9000}},
    "ia": {"turnos": 4, "errores": 2, "tokens": 2000, "alertas_criticas": 1},
    "asesor": {"solicitudes_correctivas": 10, "criticas": 0, "minutos_a_decision": {"n": 10, "p50": 2.8, "p95": 108}},
}


class FakeGateway:
    def __init__(self, error_rows=None):
        self.rpc_calls: list[tuple[str, dict]] = []
        self.inserts: list[tuple[str, dict]] = []
        self.error_rows = error_rows or []
        self.agent_findings: list[dict] = []

    async def rpc(self, name, payload=None):
        self.rpc_calls.append((name, payload or {}))
        if name == "monitoring_kpis":
            return KPIS
        if name == "monitoring_timeseries":
            return [{"desde": "2030-01-15T10:00:00+00:00", "mensajes_web": 2, "mensajes_telegram": 0, "errores": 1, "solicitudes": 0},
                    {"desde": "2030-01-15T11:00:00+00:00", "mensajes_web": 0, "mensajes_telegram": 0, "errores": 0, "solicitudes": 0}]
        if name == "audit_agent_upsert_finding":
            return {"id": "f1", "origin": "agente"}
        raise AssertionError(name)

    async def rest_get(self, table, params=None):
        if table == "audit_events":
            return self.error_rows
        if table == "audit_findings" and (params or {}).get("origin") == "eq.agente":
            return self.agent_findings
        if table == "audit_findings" and (params or {}).get("status", "").startswith("in."):
            return [{"title": "Slack rechazó el envío (invalid_auth)", "status": "revisado",
                     "status_note": "Token sintético; ya se sincronizó.", "status_changed_at": "2030-01-14T00:00:00+00:00"}]
        if table == "audit_findings":
            return [{"rule_code": "GEMINI_SLOW", "title": "Gemini lento", "severity": "media", "occurrences": 3, "origin": "regla"}]
        raise AssertionError(table)

    async def rest_insert(self, table, payload):
        self.inserts.append((table, payload))
        return [payload]


def gemini_transport(status=200, hallazgos=None, text=None, seen=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "quota"}})
        payload_text = text if text is not None else json.dumps({"hallazgos": hallazgos or []}, ensure_ascii=False)
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": payload_text}]}}],
            "usageMetadata": {"promptTokenCount": 900, "candidatesTokenCount": 120},
        })
    return httpx.MockTransport(handler)


GOOD = {"titulo": "Errores en la mitad de los turnos", "detalle": "2 de 4 turnos con error.", "recomendacion": "Revisar el flujo.",
        "severidad": "alta", "metricas": ["kpis.ia.errores", "kpis.ia.turnos"]}


class ScrubTest(unittest.TestCase):
    def test_quita_datos_personales_y_credenciales(self):
        out = json.dumps(scrub({
            "texto": "Cliente ana.prueba@example.invalid tel +52 55 1234 5678 VIN 3MZBP00L7MM212728",
            "id": "a2c1f0e4-1111-4111-8111-111111111111",
            "authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.e30.abc",
            "numero": 4340,
        }), ensure_ascii=False)
        for leaked in ("ana.prueba@", "1234 5678", "3MZBP00L7MM212728", "a2c1f0e4", "eyJhbGci"):
            self.assertNotIn(leaked, out)
        self.assertIn("4340", out, "los números de métricas se conservan")


class ValidacionTest(unittest.TestCase):
    snapshot = {"kpis": KPIS, "serie_horaria": [], "errores_principales": [], "hallazgos_abiertos": []}

    def test_metricas_deben_existir(self):
        self.assertTrue(metric_exists(self.snapshot, "kpis.respuesta.flujo_canal_ms.p95"))
        self.assertFalse(metric_exists(self.snapshot, "kpis.ia.inventada"))

    def test_descarta_hallazgos_sin_respaldo_o_mal_formados(self):
        raw = {"hallazgos": [
            GOOD,
            {**GOOD, "titulo": "Inventado", "metricas": ["kpis.ia.no_existe"]},
            {**GOOD, "titulo": "Severidad rara", "severidad": "critica"},
            {**GOOD, "titulo": "<b>HTML</b> fuera", "detalle": "<script>x</script>ok"},
        ] + [{**GOOD, "titulo": f"Extra {i}"} for i in range(6)]}
        cleaned = validate_findings(raw, self.snapshot)
        self.assertEqual(len(cleaned), 5)
        titles = [c["titulo"] for c in cleaned]
        self.assertNotIn("Inventado", titles)
        self.assertNotIn("Severidad rara", titles)
        self.assertIn("HTML fuera", titles)
        self.assertNotIn("<", json.dumps(cleaned))

    def test_respuesta_sin_lista_es_error(self):
        with self.assertRaises(ValueError):
            validate_findings({"otra": 1}, self.snapshot)


class EjecucionTest(unittest.IsolatedAsyncioTestCase):
    async def test_deshabilitado_sin_llave_no_llama_a_nada(self):
        gw = FakeGateway()
        result = await run_monitoring_agent(gw, replace(SETTINGS, api_key=""))
        self.assertEqual(result, {"estado": "deshabilitado"})
        result = await run_monitoring_agent(gw, replace(SETTINGS, enabled=False))
        self.assertEqual(result, {"estado": "deshabilitado"})
        self.assertEqual(gw.rpc_calls, [])

    async def test_exito_guarda_hallazgos_registra_ejecucion_y_no_filtra_la_llave(self):
        seen: list[httpx.Request] = []
        gw = FakeGateway(error_rows=[{"component": "api", "operation": "GET /api/v1/requests/check-vin/3MZBP00L7MM212728", "http_status": 500}])
        async with httpx.AsyncClient(transport=gemini_transport(hallazgos=[GOOD], seen=seen)) as client:
            result = await run_monitoring_agent(gw, SETTINGS, client=client, now=NOW)
        self.assertEqual(result["estado"], "ok")
        self.assertEqual(result["guardados"], 1)
        upserts = [p for n, p in gw.rpc_calls if n == "audit_agent_upsert_finding"]
        self.assertEqual(upserts[0]["p_severity"], "alta")
        self.assertEqual(upserts[0]["p_evidence"]["origen"], "agente_monitoreo")
        req = seen[0]
        self.assertEqual(req.headers["x-goog-api-key"], KEY)
        self.assertNotIn(KEY, str(req.url))
        sent = req.content.decode()
        self.assertNotIn("3MZBP00L7MM212728", sent, "el resumen enviado a Gemini no lleva VIN")
        self.assertIn("responseSchema", sent)
        self.assertIn("hallazgos_cerrados_recientes", sent, "el agente ve lo que una persona ya cerró")
        self.assertIn("Token sintético", sent)
        runs = [p for t, p in gw.inserts if t == "monitoring_agent_runs"]
        self.assertEqual(runs[0]["status"], "ok")
        self.assertEqual(runs[0]["prompt_tokens"], 900)
        self.assertNotIn(KEY, json.dumps(gw.inserts, default=str))
        audits = [p for t, p in gw.inserts if t == "audit_events"]
        self.assertEqual(audits[0]["operation"], "agente de monitoreo · Gemini")

    async def test_cuota_agotada_queda_registrada_como_error(self):
        gw = FakeGateway()
        async with httpx.AsyncClient(transport=gemini_transport(status=429)) as client:
            result = await run_monitoring_agent(gw, SETTINGS, client=client, now=NOW)
        self.assertEqual(result["estado"], "error")
        self.assertEqual(result["error"], "GEMINI_QUOTA")
        runs = [p for t, p in gw.inserts if t == "monitoring_agent_runs"]
        self.assertEqual(runs[0]["error_code"], "GEMINI_QUOTA")
        self.assertFalse([n for n, _ in gw.rpc_calls if n == "audit_agent_upsert_finding"])

    async def test_respuesta_malformada(self):
        gw = FakeGateway()
        async with httpx.AsyncClient(transport=gemini_transport(text="esto no es json")) as client:
            result = await run_monitoring_agent(gw, SETTINGS, client=client, now=NOW)
        self.assertEqual(result["error"], "GEMINI_MALFORMED")

    async def test_sin_hallazgos_validos(self):
        gw = FakeGateway()
        async with httpx.AsyncClient(transport=gemini_transport(hallazgos=[{**GOOD, "metricas": ["kpis.inventada"]}])) as client:
            result = await run_monitoring_agent(gw, SETTINGS, client=client, now=NOW)
        self.assertEqual(result["estado"], "sin_hallazgos")
        self.assertEqual(result["propuestos"], 1)
        self.assertEqual(result["guardados"], 0)


class FusionPorMetricaTest(unittest.IsolatedAsyncioTestCase):
    async def test_reutiliza_el_titulo_existente_y_une_duplicados(self):
        gw = FakeGateway()
        gw.agent_findings = [{"title": "Errores en la mitad de los turnos", "status": "descartado",
                              "evidence": {"metricas": ["kpis.ia.errores"]}}]
        reworded = {**GOOD, "titulo": "Muchos turnos fallan"}
        same_metric_again = {**GOOD, "titulo": "Otra redacción", "metricas": ["kpis.ia.errores"]}
        other = {**GOOD, "titulo": "Latencia", "severidad": "media", "metricas": ["kpis.respuesta.flujo_canal_ms.p95"]}
        async with httpx.AsyncClient(transport=gemini_transport(hallazgos=[reworded, same_metric_again, other])) as client:
            result = await run_monitoring_agent(gw, SETTINGS, client=client, now=NOW)
        titles = [p["p_title"] for n, p in gw.rpc_calls if n == "audit_agent_upsert_finding"]
        self.assertEqual(titles, ["Errores en la mitad de los turnos", "Latencia"])
        self.assertEqual(result["guardados"], 2)


class EtiquetaCriticaTest(unittest.IsolatedAsyncioTestCase):
    """Caso DEV 2026-12-02: «aprobaciones críticas» sobre todas las correctivas (ninguna era crítica)."""

    snapshot = {"kpis": KPIS}
    DEMORA = {"titulo": "Demora alta en aprobaciones críticas de asesores",
              "detalle": "El p95 de las decisiones críticas llegó a 108 minutos.",
              "recomendacion": "Revisar la cola de solicitudes críticas.", "severidad": "media",
              "metricas": ["kpis.asesor.minutos_a_decision"]}

    def test_prompt_aclara_que_asesor_no_son_solo_criticas(self):
        self.assertIn("'kpis.asesor' cubre TODAS las solicitudes correctivas", SYSTEM_PROMPT)
        self.assertIn("'kpis.asesor.criticas'", SYSTEM_PROMPT)

    def test_quita_critica_si_la_metrica_no_es_de_criticos(self):
        f = validate_findings({"hallazgos": [self.DEMORA]}, self.snapshot)[0]
        self.assertEqual(f["titulo"], "Demora alta en aprobaciones de asesores")
        self.assertEqual(f["detalle"], "El p95 de las decisiones llegó a 108 minutos.")
        self.assertEqual(f["recomendacion"], "Revisar la cola de solicitudes.")

    def test_conserva_critica_con_metrica_de_criticos(self):
        alerta = {**self.DEMORA, "titulo": "Alertas críticas sin seguimiento", "detalle": "Hubo 1 alerta crítica.",
                  "metricas": ["kpis.ia.alertas_criticas", "kpis.asesor.minutos_a_decision"]}
        f = validate_findings({"hallazgos": [alerta]}, self.snapshot)[0]
        self.assertEqual(f["titulo"], "Alertas críticas sin seguimiento")
        self.assertEqual(f["detalle"], "Hubo 1 alerta crítica.")

    async def test_no_reutiliza_un_titulo_existente_mal_etiquetado(self):
        gw = FakeGateway()
        gw.agent_findings = [{"title": "Demora alta en aprobaciones críticas de asesores", "status": "revisado",
                              "evidence": {"metricas": ["kpis.asesor.minutos_a_decision"]}}]
        async with httpx.AsyncClient(transport=gemini_transport(hallazgos=[self.DEMORA])) as client:
            await run_monitoring_agent(gw, SETTINGS, client=client, now=NOW)
        titles = [p["p_title"] for n, p in gw.rpc_calls if n == "audit_agent_upsert_finding"]
        self.assertEqual(titles, ["Demora alta en aprobaciones de asesores"])


class SoloMetricasMedidasTest(unittest.IsolatedAsyncioTestCase):
    """Caso DEV 2026-12-02: Gemini citó 'hallazgos_abiertos' y la unión reabrió un hallazgo ajeno."""

    snapshot = {"kpis": KPIS, "serie_horaria": [], "errores_principales": [{"componente": "gemini"}],
                "hallazgos_abiertos": [{"titulo": "Falla en el nodo"}], "hallazgos_cerrados_recientes": []}
    REPETIDO = {"titulo": "Error en la herramienta de horarios", "detalle": "Hubo 1 error.", "recomendacion": "Revisar.",
                "severidad": "media", "metricas": ["hallazgos_abiertos"]}

    def test_prompt_dice_que_los_hallazgos_son_contexto(self):
        self.assertIn("'hallazgos_abiertos' y 'hallazgos_cerrados_recientes' son contexto, no métricas", SYSTEM_PROMPT)

    def test_descarta_hallazgo_que_solo_cita_contexto(self):
        self.assertEqual(validate_findings({"hallazgos": [self.REPETIDO]}, self.snapshot), [])

    def test_quita_el_contexto_y_conserva_metricas_medidas(self):
        mixto = {**self.REPETIDO, "metricas": ["hallazgos_abiertos.0", "kpis.ia.errores", "errores_principales.0"]}
        f = validate_findings({"hallazgos": [mixto]}, self.snapshot)[0]
        self.assertEqual(f["metricas"], ["kpis.ia.errores", "errores_principales.0"])

    async def test_no_reabre_un_hallazgo_ajeno_que_citaba_contexto(self):
        gw = FakeGateway()
        gw.agent_findings = [{"title": "Errores de JavaScript en chat.html", "status": "revisado",
                              "evidence": {"metricas": ["hallazgos_abiertos"]}}]
        nuevo = {**self.REPETIDO, "metricas": ["hallazgos_abiertos", "kpis.ia.errores"]}
        async with httpx.AsyncClient(transport=gemini_transport(hallazgos=[self.REPETIDO, nuevo])) as client:
            await run_monitoring_agent(gw, SETTINGS, client=client, now=NOW)
        titles = [p["p_title"] for n, p in gw.rpc_calls if n == "audit_agent_upsert_finding"]
        self.assertEqual(titles, ["Error en la herramienta de horarios"])


class ConfiguracionTest(unittest.TestCase):
    def _cfg(self, **env):
        base = {"MONITORING_AGENT_ENABLED": "1", "GEMINI_API_KEY": KEY}
        with unittest.mock.patch.dict("os.environ", {**base, **env}, clear=False):
            for name in ("MONITORING_AGENT_EVERY_HOURS", "MONITORING_AGENT_WINDOW_HOURS"):
                if name not in env:
                    os.environ.pop(name, None)
            return agent_settings()

    def test_frecuencia_en_horas_por_defecto_5(self):
        cfg = self._cfg()
        self.assertTrue(cfg.enabled)
        self.assertEqual(cfg.every_hours, 5)
        self.assertEqual(cfg.every_seconds, 5 * 3600)
        self.assertEqual(cfg.window_hours, 24)

    def test_frecuencia_configurable_y_acotada(self):
        self.assertEqual(self._cfg(MONITORING_AGENT_EVERY_HOURS="12").every_hours, 12)
        self.assertEqual(self._cfg(MONITORING_AGENT_EVERY_HOURS="0").every_hours, 1, "mínimo 1 hora")
        self.assertEqual(self._cfg(MONITORING_AGENT_EVERY_HOURS="999").every_hours, 168, "máximo una semana")
        self.assertEqual(self._cfg(MONITORING_AGENT_EVERY_HOURS="cinco").every_hours, 5, "texto no numérico usa el valor por defecto")
        self.assertEqual(self._cfg(MONITORING_AGENT_WINDOW_HOURS="999").window_hours, 168)

    def test_compose_dev_arranca_con_5_horas(self):
        from pathlib import Path
        compose = (Path(__file__).resolve().parents[2] / "infra" / "docker-compose.dev.yml").read_text(encoding="utf-8")
        self.assertIn('MONITORING_AGENT_EVERY_HOURS: "${MONITORING_AGENT_EVERY_HOURS:-5}"', compose)


import os  # noqa: E402
import unittest.mock  # noqa: E402  (se usan en ConfiguracionTest)
