"""Pruebas deterministas para scripts/e2e_infra.py (sin modificar el entorno real)."""

from __future__ import annotations

import json
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from api.config import Settings, get_settings
from api.routers.slack import verify_slack_signature
from api.supabase_client import SupabaseGateway
from scripts.e2e_infra import (
    cmd_bootstrap_local,
    cmd_preflight,
    environment_file,
    is_placeholder,
    parse_env_file,
    render_env_from_template,
    validate_preflight_env,
)
from scripts.promote_n8n_workflows import DEFAULT_WORKFLOWS, LOCAL_API_BASES, prepare_workflow_for_env
from scripts.simulate_slack_callback import build_signed_slack_request, build_slack_payload


class TestE2EInfra(unittest.TestCase):
    def test_environment_file_keeps_dev_test_and_prod_separate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text("API_INTERNAL_TOKEN=legacy-dev\n")
            self.assertEqual(environment_file(root), root / ".env")
            for name in ("test", "prod"):
                self.assertEqual(environment_file(root, name), root / "secrets" / f"deploy.{name}.env")
            canonical = root / "secrets" / "deploy.dev.env"
            canonical.parent.mkdir()
            canonical.write_text("API_INTERNAL_TOKEN=canonical-dev\n")
            self.assertEqual(environment_file(root, "local"), canonical)
            self.assertEqual(environment_file(root, "dev"), canonical)

    def test_bootstrap_migrates_legacy_dev_without_overwriting_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = "API_INTERNAL_TOKEN=token-dev-existente\nSMTP_PASSWORD=clave-local\n"
            (root / ".env").write_text(legacy)
            (root / ".env.example").write_text(
                "SUPABASE_URL=http://127.0.0.1:54321\n"
                "SUPABASE_ANON_KEY=REEMPLAZAR\n"
                "SUPABASE_SERVICE_ROLE_KEY=REEMPLAZAR\n"
            )
            with patch("scripts.e2e_infra.fetch_local_supabase_status", return_value={
                "API_URL": "http://127.0.0.1:54321",
                "ANON_KEY": "anon-local",
                "SERVICE_ROLE_KEY": "service-local",
            }), redirect_stdout(io.StringIO()):
                self.assertEqual(cmd_bootstrap_local(root), 0)
            canonical = root / "secrets" / "deploy.dev.env"
            env = parse_env_file(canonical)
            self.assertEqual(env["API_INTERNAL_TOKEN"], "token-dev-existente")
            self.assertEqual(env["SMTP_PASSWORD"], "clave-local")
            self.assertEqual(canonical.stat().st_mode & 0o777, 0o600)
            self.assertEqual((root / ".env").read_text(), legacy)

    def test_preflight_uses_selected_file_despite_inherited_dev_environment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "secrets"
            folder.mkdir()
            (folder / "deploy.test.env").write_text(
                "SUPABASE_URL=https://test.example.invalid\n"
                "SUPABASE_ANON_KEY=anon-test\n"
                "SUPABASE_SERVICE_ROLE_KEY=service-test\n"
                "API_INTERNAL_TOKEN=internal-test\n"
                "API_BASE_URL=https://api.test.example.invalid\n"
            )
            output = io.StringIO()
            with patch.dict(os.environ, {"SUPABASE_URL": "http://localhost:54321"}), redirect_stdout(output):
                self.assertEqual(cmd_preflight(root, "test", False, False, False), 0)
            result = json.loads(output.getvalue())
            self.assertEqual(result["env_file"], str(folder / "deploy.test.env"))
            self.assertNotIn("internal-test", output.getvalue())

    def test_smtp_preflight_checks_credentials_and_browser_link(self) -> None:
        env = {
            "SUPABASE_URL": "http://127.0.0.1:54321",
            "SUPABASE_ANON_KEY": "anon-dev",
            "SUPABASE_SERVICE_ROLE_KEY": "service-dev",
            "API_INTERNAL_TOKEN": "internal-dev",
            "API_BASE_URL": "http://127.0.0.1:8000",
            "API_PUBLIC_URL": "http://127.0.0.1:8000",
            "SMTP_HOST": "smtp.example.invalid",
            "SMTP_USER": "qa@example.invalid",
            "SMTP_PASSWORD": "clave-sintetica",
            "SMTP_FROM": "qa@example.invalid",
            "SMTP_PORT": "587",
        }
        self.assertEqual(validate_preflight_env(env, "dev", require_smtp=True), [])
        self.assertEqual(validate_preflight_env(
            {**env, "SMTP_USER": "", "SMTP_PASSWORD": ""}, "dev", require_smtp=True,
        ), [])
        for key in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM"):
            self.assertTrue(validate_preflight_env({**env, key: ""}, "dev", require_smtp=True))
        for value in ("0", "65536", "abc"):
            self.assertTrue(validate_preflight_env({**env, "SMTP_PORT": value}, "dev", require_smtp=True))
        self.assertTrue(validate_preflight_env(
            {**env, "API_PUBLIC_URL": "http://api-dev:8000"}, "dev", require_smtp=True,
        ))

    def test_render_env_from_template_replaces_placeholders_and_preserves_custom_values(self) -> None:
        template = (
            "# Demo\n"
            "SUPABASE_URL=http://127.0.0.1:54321\n"
            "SUPABASE_ANON_KEY=REEMPLAZAR_CON_ANON_KEY_LOCAL\n"
            "API_INTERNAL_TOKEN=REEMPLAZAR_CON_TOKEN_INTERNO_ALEATORIO\n"
            "SLACK_TEAM_ID=T00000000\n"
        )
        existing = {
            "SUPABASE_ANON_KEY": "REEMPLAZAR_CON_ANON_KEY_LOCAL",
            "API_INTERNAL_TOKEN": "mi-token-ya-configurado-123456",
        }
        rendered = render_env_from_template(
            template,
            existing,
            {
                "SUPABASE_ANON_KEY": "anon-real-local",
                "API_INTERNAL_TOKEN": "otro-token-que-no-debe-sobrescribir",
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(rendered, encoding="utf-8")
            parsed = parse_env_file(env_file)

        self.assertEqual(parsed["SUPABASE_ANON_KEY"], "anon-real-local")
        self.assertEqual(parsed["API_INTERNAL_TOKEN"], "mi-token-ya-configurado-123456")
        self.assertTrue(is_placeholder(parsed["SLACK_TEAM_ID"]))

    def test_validate_preflight_env_enforces_https_in_prod_and_rejects_placeholders(self) -> None:
        bad_prod = {
            "SUPABASE_URL": "http://127.0.0.1:54321",
            "SUPABASE_ANON_KEY": "anon-ok",
            "SUPABASE_SERVICE_ROLE_KEY": "REEMPLAZAR_SECRET",
            "API_INTERNAL_TOKEN": "token-ok-1234567890",
            "API_BASE_URL": "https://api.internal",
        }
        errors = validate_preflight_env(bad_prod, "prod")
        self.assertTrue(any("SUPABASE_SERVICE_ROLE_KEY" in e for e in errors))
        self.assertTrue(any("https://" in e for e in errors))

    def test_validate_preflight_env_accepts_valid_local_and_channels(self) -> None:
        valid = {
            "SUPABASE_URL": "http://127.0.0.1:54321",
            "SUPABASE_ANON_KEY": "anon-local",
            "SUPABASE_SERVICE_ROLE_KEY": "srv-local",
            "API_INTERNAL_TOKEN": "internal-local-123456",
            "API_BASE_URL": "http://127.0.0.1:8000",
            "SLACK_SIGNING_SECRET": "signing-local",
            "SLACK_BOT_TOKEN": "bot-local",
            "SLACK_TEAM_ID": "T12345678",
            "SLACK_APPROVAL_CHANNEL_ID": "C12345678",
            "SLACK_ADVISOR_MAPPING": '{"U123":"00000000-0000-4000-8000-000000000001"}',
            "TELEGRAM_BOT_TOKEN": "tg-token-local",
            "N8N_PUBLIC_WEBHOOK_BASE": "https://tunnel.example.com",
            "TELEGRAM_WEBHOOK_SECRET_TOKEN": "secreto_sintetico_123456",
        }
        self.assertEqual(
            validate_preflight_env(valid, "local", require_slack=True, require_telegram=True),
            [],
        )

    def test_slack_simulator_signature_matches_backend_verifier(self) -> None:
        payload = build_slack_payload(
            action="approve",
            request_id="00000000-0000-4000-8000-000000000001",
            team_id="T12345678",
            channel_id="C12345678",
            slack_user_id="U12345678",
            message_ts="1700000000.000100",
        )
        raw, headers = build_signed_slack_request(payload, "dev-signing-secret-123", timestamp=1700000000)
        verify_slack_signature(
            signing_secret="dev-signing-secret-123",
            timestamp=headers["X-Slack-Request-Timestamp"],
            signature=headers["X-Slack-Signature"],
            raw_body=raw,
            now=1700000005,
        )

    def test_cors_allowed_origins_ignores_wildcard(self) -> None:
        prev = os.environ.get("CORS_ALLOWED_ORIGINS")
        try:
            os.environ["CORS_ALLOWED_ORIGINS"] = "https://test.mazda.pages.dev/, *, https://prod.mazda.pages.dev"
            get_settings.cache_clear()
            settings = get_settings()
            self.assertEqual(
                settings.cors_allowed_origins,
                ("https://test.mazda.pages.dev", "https://prod.mazda.pages.dev"),
            )
        finally:
            if prev is None:
                os.environ.pop("CORS_ALLOWED_ORIGINS", None)
            else:
                os.environ["CORS_ALLOWED_ORIGINS"] = prev
            get_settings.cache_clear()

    def test_supabase_gateway_supports_legacy_jwt_and_sb_secret_keys(self) -> None:
        base = dict(
            supabase_url="https://demo.supabase.co",
            supabase_anon_key="sb_publishable_demo",
            api_internal_token="tok",
            rate_limit_per_minute=0,
            supabase_timeout_seconds=5.0,
            log_level="INFO",
        )
        gw_new = SupabaseGateway(Settings(supabase_service_role_key="sb_secret_demo123", **base))
        headers_new = gw_new._service_headers()
        self.assertEqual(headers_new["apikey"], "sb_secret_demo123")
        self.assertNotIn("Authorization", headers_new)

        gw_legacy = SupabaseGateway(Settings(supabase_service_role_key="eyJlegacy.token", **base))
        headers_legacy = gw_legacy._service_headers()
        self.assertEqual(headers_legacy["Authorization"], "Bearer eyJlegacy.token")

    def test_promote_n8n_workflow_rewrites_api_urls_and_attaches_credential_id(self) -> None:
        raw_wf = {
            "name": "Demo Workflow",
            "nodes": [
                {
                    "name": "Llamar FastAPI",
                    "type": "n8n-nodes-base.httpRequest",
                    "parameters": {
                        "url": "http://host.docker.internal:8000/api/v1/requests/draft",
                        "genericAuthType": "httpHeaderAuth",
                    },
                },
                {
                    "name": "Llamar Orquestador",
                    "type": "n8n-nodes-base.httpRequest",
                    "parameters": {"url": "http://127.0.0.1:5678/webhook/dev/mazda-posventa/orchestrator"},
                },
                {
                    "name": "Ejecutar ReadOnly Subworkflow",
                    "type": "n8n-nodes-base.executeWorkflow",
                    "parameters": {"workflowId": {"__rl": True, "mode": "id", "value": "DpTKZWpjuEOapw1u"}},
                },
            ],
            "connections": {},
        }
        promoted = prepare_workflow_for_env(
            raw_wf,
            api_base_url="https://proyectoservicioposventa-api-test-6l4ulb74ja-uc.a.run.app/",
            http_header_cred_id="cred-test-123",
            workflow_ids_by_name={"Mazda Posventa - Supabase Read Only DEV": "new-sub-id-999"},
        )
        self.assertEqual(
            promoted["nodes"][0]["parameters"]["url"],
            "https://proyectoservicioposventa-api-test-6l4ulb74ja-uc.a.run.app/api/v1/requests/draft",
        )
        self.assertEqual(promoted["nodes"][0]["credentials"]["httpHeaderAuth"]["id"], "cred-test-123")
        self.assertEqual(
            promoted["nodes"][1]["parameters"]["url"],
            "http://127.0.0.1:5678/webhook/dev/mazda-posventa/orchestrator",
        )
        self.assertEqual(promoted["nodes"][2]["parameters"]["workflowId"]["value"], "new-sub-id-999")

    def test_prepare_ia_agent_tools_workflow_rewrites_expressions_and_gemini_cred(self) -> None:
        ia_path = Path(__file__).resolve().parent.parent / "n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json"
        raw_wf = json.loads(ia_path.read_text(encoding="utf-8"))
        promoted = prepare_workflow_for_env(
            raw_wf,
            api_base_url="https://proyectoservicioposventa-api-test-6l4ulb74ja-uc.a.run.app/",
            gemini_cred_id="gemini-cred-999",
            orchestrator_cred_id="orq-cred-999",
        )
        tool_nodes = [n for n in promoted["nodes"] if n.get("type") == "n8n-nodes-base.httpRequestTool"]
        self.assertEqual(len(tool_nodes), 4)
        for tn in tool_nodes:
            url = tn["parameters"]["url"]
            self.assertIn("https://proyectoservicioposventa-api-test-6l4ulb74ja-uc.a.run.app/api/v1/", url)
            self.assertNotIn("host.docker.internal", url)
        gemini_nodes = [n for n in promoted["nodes"] if n.get("type") == "@n8n/n8n-nodes-langchain.lmChatGoogleGemini"]
        self.assertEqual(len(gemini_nodes), 2)
        for gn in gemini_nodes:
            self.assertEqual(gn["credentials"]["googlePalmApi"]["id"], "gemini-cred-999")
            self.assertEqual(gn["parameters"]["modelName"], "models/gemini-flash-lite-latest")

        adapter_mock = {
            "name": "Adapter",
            "nodes": [
                {
                    "name": "Llamar Orquestador Central",
                    "type": "n8n-nodes-base.httpRequest",
                    "parameters": {"url": "http://127.0.0.1:5678/webhook/dev/mazda-posventa/orchestrator"},
                }
            ],
            "connections": {},
        }
        promoted_adapter = prepare_workflow_for_env(
            adapter_mock,
            api_base_url="https://proyectoservicioposventa-api-test-6l4ulb74ja-uc.a.run.app",
            orchestrator_url="http://127.0.0.1:5678/webhook/dev/mazda-posventa/orchestrator-ia-agent-tools",
        )
        self.assertEqual(
            promoted_adapter["nodes"][0]["parameters"]["url"],
            "http://127.0.0.1:5678/webhook/dev/mazda-posventa/orchestrator-ia-agent-tools",
        )

    def test_promocion_no_deja_la_api_local_dentro_del_codigo(self) -> None:
        # «Verificar Servicio Solicitado» y «Buscar Horario Pedido Critico» llaman a la API desde su jsCode;
        # promovidos sin adaptar, el orquestador de TEST consultaría la API de DEV.
        root = Path(__file__).resolve().parent.parent
        destino = "https://api-test.example.invalid"
        for ruta in DEFAULT_WORKFLOWS:
            wf = json.loads((root / ruta).read_text(encoding="utf-8"))
            original = json.dumps(wf, sort_keys=True)
            promovido = prepare_workflow_for_env(
                wf, api_base_url=destino + "/", http_header_cred_id="cred-api", orchestrator_cred_id="cred-orq"
            )
            texto = json.dumps(promovido["nodes"], ensure_ascii=False)
            for base in LOCAL_API_BASES:
                self.assertNotIn(base, texto, msg=f"{ruta} conserva {base}")
            self.assertNotIn("host.docker.internal", texto, msg=ruta)
            self.assertEqual(json.dumps(wf, sort_keys=True), original, msg=f"{ruta}: el JSON fuente cambió")

        orq = json.loads((root / DEFAULT_WORKFLOWS[2]).read_text(encoding="utf-8"))
        nodos = {
            n["name"]: n
            for n in prepare_workflow_for_env(orq, api_base_url=destino, orchestrator_cred_id="cred-orq")["nodes"]
        }
        for nombre in ("Verificar Servicio Solicitado", "Buscar Horario Pedido Critico"):
            self.assertIn(f"'{destino}/api/v1/branches/'", nodos[nombre]["parameters"]["jsCode"], msg=nombre)
        # El orquestador sigue llamándose dentro del mismo contenedor de n8n.
        adapter = json.loads((root / DEFAULT_WORKFLOWS[4]).read_text(encoding="utf-8"))
        llamar = {
            n["name"]: n
            for n in prepare_workflow_for_env(
                adapter, api_base_url=destino, http_header_cred_id="cred-api", orchestrator_cred_id="cred-orq"
            )["nodes"]
        }["Llamar Orquestador Central"]
        self.assertTrue(llamar["parameters"]["url"].startswith("http://127.0.0.1:5678/"))

    def test_promocion_se_detiene_si_queda_una_api_local_desconocida(self) -> None:
        wf = {
            "name": "Demo",
            "nodes": [
                {
                    "name": "Codigo",
                    "type": "n8n-nodes-base.code",
                    "parameters": {"jsCode": "await this.helpers.httpRequest({ url: 'http://host.docker.internal:8001/x' });"},
                }
            ],
            "connections": {},
        }
        with self.assertRaisesRegex(ValueError, "Codigo"):
            prepare_workflow_for_env(wf, api_base_url="https://api-test.example.invalid")
        # Hacia DEV (API local) se permite: es el mismo ambiente.
        prepare_workflow_for_env(wf, api_base_url="http://host.docker.internal:8000")

    def test_orquestador_usa_su_propia_credencial_al_promover(self) -> None:
        repo = Path(__file__).resolve().parent.parent / "n8n/workflows"
        adapter = json.loads((repo / "mazda-posventa-multichannel-adapter-dev-sanitized.json").read_text(encoding="utf-8"))
        orquestador = json.loads(
            (repo / "mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json").read_text(encoding="utf-8")
        )

        # Sin la credencial del orquestador la promoción se detiene en lugar de publicar un Adapter sin llave.
        with self.assertRaisesRegex(ValueError, "orchestrator-cred-id"):
            prepare_workflow_for_env(adapter, api_base_url="https://api.example.invalid", http_header_cred_id="cred-api")
        with self.assertRaisesRegex(ValueError, "orchestrator-cred-id"):
            prepare_workflow_for_env(orquestador, api_base_url="https://api.example.invalid")

        promovido = prepare_workflow_for_env(
            adapter,
            api_base_url="https://api.example.invalid",
            http_header_cred_id="cred-api",
            orchestrator_cred_id="cred-orq",
        )
        nodos = {n["name"]: n for n in promovido["nodes"]}
        self.assertEqual(nodos["Llamar Orquestador Central"]["credentials"]["httpHeaderAuth"]["id"], "cred-orq")
        self.assertEqual(
            nodos["Llamar Orquestador Central"]["credentials"]["httpHeaderAuth"]["name"], "Orquestador Interno"
        )
        # La llave interna de FastAPI sigue en sus nodos y nunca va al orquestador.
        self.assertEqual(nodos["Llamar FastAPI Draft V2.7"]["credentials"]["httpHeaderAuth"]["id"], "cred-api")

        webhook = {
            n["name"]: n
            for n in prepare_workflow_for_env(
                orquestador, api_base_url="https://api.example.invalid", orchestrator_cred_id="cred-orq"
            )["nodes"]
        }["Webhook Entrada"]
        self.assertEqual(webhook["parameters"]["authentication"], "headerAuth")
        self.assertEqual(webhook["credentials"]["httpHeaderAuth"]["id"], "cred-orq")

    def test_reset_transactional_data_sql_is_safe_and_atomic(self) -> None:
        reset_path = Path(__file__).resolve().parent.parent / "supabase/maintenance/reset_transactional_data.sql"
        self.assertTrue(reset_path.exists())
        sql = reset_path.read_text(encoding="utf-8")
        self.assertIn("DO $reset$", sql)
        self.assertIn("TRUNCATE TABLE", sql)
        for tx_table in ("public.appointments", "public.slot_holds", "public.service_requests", "public.customers", "public.vehicles"):
            self.assertIn(tx_table, sql)
        # Asegurar que NO trunca catálogos maestros ni perfiles de asesores
        truncate_section = sql.split("RESTART IDENTITY CASCADE")[0]
        for master_table in ("public.dealers", "public.services", "public.maintenance_catalog", "public.advisor_profiles"):
            self.assertNotIn(master_table, truncate_section)


if __name__ == "__main__":
    unittest.main()
