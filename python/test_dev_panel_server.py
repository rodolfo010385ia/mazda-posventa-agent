"""Pruebas automatizadas del servidor local integrado (`scripts/dev_panel_server.py`)."""

from __future__ import annotations

import http.server
import json
import socket
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from dev_panel_server import create_handler_class, summarize_csp_reports  # noqa: E402


class MockUpstreamState:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.calls: list[dict] = []
        self.next_status = 200
        self.next_body: dict = {"ok": True, "http_status": 200, "outcome": "confirmed"}
        self.delay_sec = 0.0


def start_mock_upstream(state: MockUpstreamState) -> tuple[http.server.ThreadingHTTPServer, int]:
    class MockHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            state.calls.append({
                "path": self.path,
                "authorization": self.headers.get("Authorization"),
                "raw_body": raw.decode("utf-8"),
                "body": json.loads(raw.decode("utf-8")),
            })
            if state.delay_sec > 0:
                time.sleep(state.delay_sec)
            body_bytes = json.dumps(state.next_body).encode("utf-8")
            self.send_response(state.next_status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body_bytes)))
            self.end_headers()
            self.wfile.write(body_bytes)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


class DevPanelServerTests(unittest.TestCase):
    upstream_srv: http.server.ThreadingHTTPServer
    upstream_port: int
    proxy_srv: http.server.ThreadingHTTPServer
    proxy_port: int
    state: MockUpstreamState

    @classmethod
    def setUpClass(cls) -> None:
        cls.state = MockUpstreamState()
        cls.upstream_srv, cls.upstream_port = start_mock_upstream(cls.state)
        handler_cls = create_handler_class(
            frontend_dir=REPO_ROOT / "frontend",
            target_url=f"http://127.0.0.1:{cls.upstream_port}/webhook/v1/mazda-posventa/approval",
            timeout_sec=0.3,
            max_body_bytes=1024,
            quiet_logs=True,
            availability_api_base=f"http://127.0.0.1:{cls.upstream_port}",
        )
        cls.proxy_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        cls.proxy_port = cls.proxy_srv.server_address[1]
        threading.Thread(target=cls.proxy_srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proxy_srv.shutdown()
        cls.proxy_srv.server_close()
        cls.upstream_srv.shutdown()
        cls.upstream_srv.server_close()

    def setUp(self) -> None:
        self.state.reset()

    def _req(
        self,
        path: str,
        *,
        method: str = "GET",
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, bytes]:
        url = f"http://127.0.0.1:{self.proxy_port}{path}"
        req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as err:
            return err.code, err.read()

    def test_01_serves_frontend_index_html(self) -> None:
        st, body = self._req("/index.html", method="GET")
        self.assertEqual(st, 200)
        self.assertIn(b"Mazda Posventa", body)

    def test_client_errors_forwards_without_jwt_and_rejects_get(self) -> None:
        path = "/api/v1/client-errors"
        status, _ = self._req(
            path, method="POST", body=b'{"page":"chat.html","message":"TypeError sintetico"}',
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.state.calls[-1]["path"], path)
        status, _ = self._req(path, method="GET")
        self.assertIn(status, (404, 405))

    def test_outbox_requires_jwt_and_forwards_to_fastapi(self) -> None:
        path = "/api/v1/appointments/outbox/process"
        status, _ = self._req(
            path, method="POST", body=b"{}", headers={"Content-Type": "application/json"}
        )
        self.assertEqual(status, 401)
        self.assertEqual(self.state.calls, [])
        status, _ = self._req(
            path,
            method="POST",
            body=b"{}",
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer synthetic_jwt_token_12345",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(self.state.calls), 1)
        self.assertEqual(self.state.calls[0]["path"], path)
        self.assertEqual(self.state.calls[0]["authorization"], "Bearer synthetic_jwt_token_12345")

    def test_02_accepts_allowed_post_route_and_preserves_jwt_and_keys(self) -> None:
        payload = {
            "contract_version": "1.0",
            "request_id": "86800000-0000-4000-8000-000000000201",
            "action": "approve",
            "correlation_id": "ui_868_corr_01",
            "idempotency_key": "ui:868:idem:01",
            "slot_id": "86800000-0000-4000-8000-000000000101",
        }
        st, resp = self._req(
            "/api/v1/approval",
            method="POST",
            body=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer synthetic_jwt_token_12345",
            },
        )
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(resp)["outcome"], "confirmed")
        self.assertEqual(len(self.state.calls), 1)
        call = self.state.calls[0]
        self.assertEqual(call["path"], "/webhook/v1/mazda-posventa/approval")
        self.assertEqual(call["authorization"], "Bearer synthetic_jwt_token_12345")
        self.assertEqual(call["body"]["idempotency_key"], "ui:868:idem:01")
        self.assertEqual(call["body"]["correlation_id"], "ui_868_corr_01")

    def test_03_rejects_disallowed_methods(self) -> None:
        for m in ("GET", "PUT", "DELETE", "OPTIONS"):
            st, _ = self._req("/api/v1/approval", method=m)
            self.assertEqual(st, 405, f"Metodo {m} debe devolver 405")
        self.assertEqual(len(self.state.calls), 0)

    def test_04_rejects_arbitrary_routes(self) -> None:
        for p, m in (("/api/v1/other", "POST"), ("/webhook/v1/mazda-posventa/approval", "POST"), ("/api/v1/other", "GET")):
            st, _ = self._req(p, method=m, body=b"{}" if m == "POST" else None)
            self.assertEqual(st, 404, f"{m} {p} debe devolver 404")
        self.assertEqual(len(self.state.calls), 0)

    def test_05_rejects_external_targets(self) -> None:
        st1, _ = self._req(
            "/api/v1/approval?target=https://evil.example",
            method="POST",
            body=b'{"correlation_id":"ui_868_123"}',
            headers={"Content-Type": "application/json", "Authorization": "Bearer synthetic_jwt_token_12345"},
        )
        self.assertEqual(st1, 400)

        st2, _ = self._req(
            "/api/v1/approval",
            method="POST",
            body=b'{"correlation_id":"ui_868_123"}',
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer synthetic_jwt_token_12345",
                "X-Target-Url": "https://evil.example/hook",
            },
        )
        self.assertEqual(st2, 400)

        st3, _ = self._req(
            "/api/v1/approval",
            method="POST",
            body=b'{"target_url":"https://evil.example/hook"}',
            headers={"Content-Type": "application/json", "Authorization": "Bearer synthetic_jwt_token_12345"},
        )
        self.assertEqual(st3, 400)
        self.assertEqual(len(self.state.calls), 0)

    def test_06_rejects_missing_jwt(self) -> None:
        st, body = self._req(
            "/api/v1/approval",
            method="POST",
            body=b'{"action":"approve"}',
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(st, 401)
        self.assertEqual(json.loads(body)["error_code"], "AUTH_REQUIRED")
        self.assertEqual(len(self.state.calls), 0)

    def test_07_rejects_oversized_body(self) -> None:
        big = json.dumps({"observations": "x" * 2048}).encode("utf-8")
        st, body = self._req(
            "/api/v1/approval",
            method="POST",
            body=big,
            headers={"Content-Type": "application/json", "Authorization": "Bearer synthetic_jwt_token_12345"},
        )
        self.assertEqual(st, 413)
        self.assertEqual(json.loads(body)["error_code"], "PAYLOAD_TOO_LARGE")
        self.assertEqual(len(self.state.calls), 0)

    def test_08_preserves_upstream_http_errors(self) -> None:
        self.state.next_status = 409
        self.state.next_body = {"ok": False, "http_status": 409, "outcome": "conflict", "error_code": "STATE_CONFLICT"}
        st, body = self._req(
            "/api/v1/approval",
            method="POST",
            body=b'{"correlation_id":"ui_868_corr_409"}',
            headers={"Content-Type": "application/json", "Authorization": "Bearer synthetic_jwt_token_12345"},
        )
        self.assertEqual(st, 409)
        self.assertEqual(json.loads(body)["error_code"], "STATE_CONFLICT")

    def test_09_handles_upstream_timeout_with_503(self) -> None:
        self.state.delay_sec = 0.6
        st, body = self._req(
            "/api/v1/approval",
            method="POST",
            body=b'{"correlation_id":"ui_868_corr_timeout"}',
            headers={"Content-Type": "application/json", "Authorization": "Bearer synthetic_jwt_token_12345"},
        )
        self.assertEqual(st, 503)
        parsed = json.loads(body)
        self.assertEqual(parsed["error_code"], "UPSTREAM_UNAVAILABLE")
        self.assertEqual(parsed["retryable"], True)

    def test_10_handles_connection_refused_with_503_no_retry(self) -> None:
        # Puerto cerrado local
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        closed_port = s.getsockname()[1]
        s.close()

        handler_cls = create_handler_class(
            frontend_dir=REPO_ROOT / "frontend",
            target_url=f"http://127.0.0.1:{closed_port}/webhook/v1/mazda-posventa/approval",
            timeout_sec=0.3,
            quiet_logs=True,
        )
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        p = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{p}/api/v1/approval",
                data=b'{"correlation_id":"ui_868_corr_conn"}',
                headers={"Content-Type": "application/json", "Authorization": "Bearer synthetic_jwt_token_12345"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req, timeout=2.0)
            self.assertEqual(ctx.exception.code, 503)
            parsed = json.loads(ctx.exception.read().decode("utf-8"))
            self.assertEqual(parsed["error_code"], "UPSTREAM_UNAVAILABLE")
            self.assertEqual(parsed["retryable"], True)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_11_rejects_external_target_url_in_config(self) -> None:
        with self.assertRaises(ValueError):
            create_handler_class(target_url="https://remote.example.com/hook")

    def test_12_accepts_draft_post_route_and_rejects_get(self) -> None:
        st_get, _ = self._req("/api/v1/requests/draft", method="GET")
        self.assertEqual(st_get, 405)

        handler_cls = create_handler_class(
            frontend_dir=REPO_ROOT / "frontend",
            draft_target_url=f"http://127.0.0.1:{self.upstream_port}/webhook/v1/mazda-posventa/request-draft",
            quiet_logs=True,
        )
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        p = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            payload = {"idempotency_key": "draft_test_12", "dealer_code": "SYN-064", "privacy_notice_accepted": True}
            req = urllib.request.Request(
                f"http://127.0.0.1:{p}/api/v1/requests/draft",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                self.assertEqual(resp.status, 200)
            self.assertEqual(self.state.calls[-1]["path"], "/webhook/v1/mazda-posventa/request-draft")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_13_forwards_advisor_decision_to_fastapi_with_jwt(self) -> None:
        st_unauth, _ = self._req(
            "/api/v1/approvals/decision",
            method="POST",
            body=b'{"request_id":"86800000-0000-4000-8000-000000000201","action":"authorize","idempotency_key":"idem_ui_01"}',
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(st_unauth, 401)

        handler_cls = create_handler_class(
            frontend_dir=REPO_ROOT / "frontend",
            availability_api_base=f"http://127.0.0.1:{self.upstream_port}",
            quiet_logs=True,
        )
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        p = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            payload = {
                "request_id": "86800000-0000-4000-8000-000000000201",
                "action": "authorize",
                "idempotency_key": "idem_ui_01",
            }
            req = urllib.request.Request(
                f"http://127.0.0.1:{p}/api/v1/approvals/decision",
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer synthetic_jwt_token_12345",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                self.assertEqual(resp.status, 200)
            self.assertEqual(self.state.calls[-1]["path"], "/api/v1/approvals/decision")
            self.assertEqual(self.state.calls[-1]["authorization"], "Bearer synthetic_jwt_token_12345")
        finally:
            srv.shutdown()
            srv.server_close()


    def test_14_csp_declares_report_uri_and_no_inline_styles(self) -> None:
        url = f"http://127.0.0.1:{self.proxy_port}/chat.html"
        with urllib.request.urlopen(url, timeout=2.0) as resp:
            csp = resp.headers.get("Content-Security-Policy", "")
            html = resp.read().decode("utf-8")
        self.assertIn("style-src 'self'", csp)
        self.assertIn("report-uri /api/v1/csp-report", csp)
        self.assertNotIn("style=", html, "chat.html no debe usar atributos style en línea (CSP style-src 'self')")
        # Leaflet se sirve desde el portal: la CSP no abre scripts ni estilos a terceros y solo admite
        # imágenes de OpenStreetMap (teselas) y data: (relleno de 1×1 de Leaflet).
        self.assertIn("script-src 'self';", csp)
        self.assertIn("img-src 'self' data: https://*.tile.openstreetmap.org;", csp)
        root = Path(__file__).resolve().parents[1]
        dealer_map = (root / "frontend" / "js" / "dealer-map.js").read_text(encoding="utf-8")
        self.assertNotIn("unpkg.com", dealer_map)
        self.assertIn("'vendor/leaflet/leaflet.js'", dealer_map)
        for asset in ("leaflet.js", "leaflet.css", "LICENSE", "images/marker-icon.png", "images/layers.png"):
            self.assertTrue((root / "frontend" / "vendor" / "leaflet" / asset).is_file(), asset)
        with urllib.request.urlopen(f"http://127.0.0.1:{self.proxy_port}/vendor/leaflet/leaflet.js", timeout=2.0) as resp:
            self.assertIn(b"Leaflet 1.9.4", resp.read(400))
        # El HTML que genera JavaScript también pasa por la CSP (p. ej. el ícono de agrupación del mapa).
        js_dir = Path(__file__).resolve().parents[1] / "frontend" / "js"
        for js in sorted(js_dir.glob("*.js")):
            self.assertNotIn('style="', js.read_text(encoding="utf-8"), f"{js.name} no debe generar atributos style en línea")

    def test_15_csp_report_endpoint_accepts_and_never_forwards(self) -> None:
        report = {
            "csp-report": {
                "document-uri": "http://127.0.0.1:4173/chat.html?vin=SECRETO",
                "effective-directive": "style-src-attr",
                "blocked-uri": "inline",
                "line-number": 117,
                "script-sample": "dato-sensible",
            }
        }
        st, body = self._req(
            "/api/v1/csp-report",
            method="POST",
            body=json.dumps(report).encode("utf-8"),
            headers={"Content-Type": "application/csp-report"},
        )
        self.assertEqual(st, 204)
        self.assertEqual(body, b"")
        st, _ = self._req("/api/v1/csp-report", method="POST", body=b"{}", headers={"Content-Type": "text/plain"})
        self.assertEqual(st, 415)
        st, _ = self._req("/api/v1/csp-report", method="GET")
        self.assertEqual(st, 405)
        self.assertEqual(len(self.state.calls), 0)

    def test_16_csp_report_summary_drops_query_and_samples(self) -> None:
        legacy = json.dumps(
            {
                "csp-report": {
                    "document-uri": "http://127.0.0.1:4173/chat.html?vin=SECRETO#x",
                    "effective-directive": "style-src-attr",
                    "blocked-uri": "inline",
                    "line-number": 117,
                    "column-number": 9,
                    "script-sample": "dato-sensible",
                }
            }
        ).encode("utf-8")
        lines = summarize_csp_reports(legacy)
        self.assertEqual(len(lines), 1)
        self.assertIn("directiva=style-src-attr", lines[0])
        self.assertIn("documento=http://127.0.0.1:4173/chat.html ", lines[0])
        self.assertNotIn("SECRETO", lines[0])
        self.assertNotIn("dato-sensible", lines[0])
        modern = json.dumps(
            [{"type": "csp-violation", "body": {"documentURL": "http://127.0.0.1:4173/chat.html", "effectiveDirective": "img-src", "blockedURL": "https://tiles.example.com/1.png?k=1"}}]
        ).encode("utf-8")
        lines = summarize_csp_reports(modern)
        self.assertEqual(len(lines), 1)
        self.assertIn("bloqueado=https://tiles.example.com/1.png ", lines[0])
        self.assertEqual(summarize_csp_reports(b"no-json"), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
