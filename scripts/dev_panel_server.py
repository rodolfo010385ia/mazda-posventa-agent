#!/usr/bin/env python3
"""Servidor local de desarrollo integrado para el Panel del Asesor (Alternativa C).

Sirve los archivos estáticos de `frontend/` en 127.0.0.1:4173 y expone
exclusivamente `POST /api/v1/approval` hacia el endpoint local fijo de Workflow 02.
Sin dependencias externas, sin `service_role`, sin almacenamiento de tokens en disco
y sin reintentos automáticos (el frontend conserva el control de idempotencia).
"""

from __future__ import annotations

import datetime as dt
import http.server
import json
import os
import re
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = REPO_ROOT / "frontend"

BIND_HOST = "127.0.0.1"
DEFAULT_PORT = 4173
ALLOWED_PROXY_PATH = "/api/v1/approval"
ALLOWED_DECISION_PATH = "/api/v1/approvals/decision"
ALLOWED_OUTBOX_PATH = "/api/v1/appointments/outbox/process"
ALLOWED_CHAT_PATH = "/api/v1/chat"
ALLOWED_DRAFT_PATH = "/api/v1/requests/draft"
ALLOWED_HOLD_PATH = "/api/v1/availability/holds"
ALLOWED_APPOINTMENT_PATH = "/api/v1/appointments"
CSP_REPORT_PATH = "/api/v1/csp-report"
CSP_REPORT_MAX_BYTES = 16 * 1024
CSP_REPORT_CONTENT_TYPES = ("application/csp-report", "application/json", "application/reports+json")
ALLOWED_CLIENT_ERROR_PATH = "/api/v1/client-errors"
DEFAULT_TARGET_URL = "http://127.0.0.1:5678/webhook/v1/mazda-posventa/approval"
DEFAULT_CHAT_TARGET_URL = "http://127.0.0.1:5678/webhook/v1/mazda-posventa/chat"
DEFAULT_DRAFT_TARGET_URL = "http://127.0.0.1:5678/webhook/v1/mazda-posventa/request-draft"
DEFAULT_HOLD_TARGET_URL = "http://127.0.0.1:5678/webhook/v1/mazda-posventa/availability-hold"
DEFAULT_APPOINTMENT_TARGET_URL = "http://127.0.0.1:5678/webhook/v1/mazda-posventa/appointment-confirm"
DEFAULT_AVAILABILITY_API_BASE = "http://127.0.0.1:8000"
DEFAULT_TIMEOUT_SEC = 8.0
MAX_BODY_BYTES = 32 * 1024

ALLOWED_PUBLIC_GET_PATTERNS = (
    re.compile(r"^/api/v1/branches$"),
    re.compile(r"^/api/v1/branches/[A-Za-z0-9_-]{1,64}$"),
    re.compile(r"^/api/v1/branches/[A-Za-z0-9_-]{1,64}/services$"),
    re.compile(r"^/api/v1/branches/[A-Za-z0-9_-]{1,64}/availability$"),
    re.compile(r"^/api/v1/services$"),
)

FORBIDDEN_TARGET_HEADERS = (
    "x-target-url",
    "x-forwarded-host",
    "x-original-url",
    "x-rewrite-url",
)
FORBIDDEN_TARGET_FIELDS = ("target_url", "targetUrl", "webhook_url", "destination")

CONTENT_SECURITY_POLICY = (
    "default-src 'none'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "connect-src 'self' http://127.0.0.1:54321; "
    # Teselas de OpenStreetMap para el mapa de distribuidores (Leaflet se sirve desde frontend/vendor);
    # data: solo para la imagen transparente de 1×1 que Leaflet usa como relleno de teselas.
    "img-src 'self' data: https://*.tile.openstreetmap.org; "
    "font-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'; "
    f"report-uri {CSP_REPORT_PATH}"
)

SECURITY_HEADERS: dict[str, str] = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def validate_local_target_url(url: str) -> str:
    """Garantiza que el destino del proxy sea exclusivamente local (127.0.0.1 o localhost)."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http",) or parsed.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("El destino del proxy solo puede apuntar a http://127.0.0.1 o http://localhost.")
    return url


def json_error_envelope(
    http_status: int,
    error_code: str,
    outcome: str,
    message_es: str,
    *,
    retryable: bool = False,
    next_action: str = "fix_input_and_retry",
    correlation_id: str = "unknown",
) -> bytes:
    payload = {
        "contract_version": "1.0",
        "correlation_id": correlation_id,
        "ok": False,
        "outcome": outcome,
        "http_status": http_status,
        "error_code": error_code,
        "retryable": retryable,
        "next_action": next_action,
        "response": None,
        "error": {
            "code": error_code,
            "message_es": message_es,
        },
    }
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _clean_report_uri(value: Any) -> str:
    """Reduce una URI reportada a esquema/host/ruta, sin query ni fragmento, y la acota."""
    text = str(value or "")[:300]
    if "://" not in text:
        return text[:80]
    parts = urllib.parse.urlsplit(text)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))[:200]


def summarize_csp_reports(raw_body: bytes) -> list[str]:
    """Convierte un reporte CSP (formato report-uri o Reporting API) en líneas de registro.

    Solo conserva directiva, recurso bloqueado, documento y posición; descarta `sample`,
    query strings y cualquier otro campo para no registrar datos del usuario.
    """
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return []
    if isinstance(payload, dict) and isinstance(payload.get("csp-report"), dict):
        entries = [payload["csp-report"]]
    elif isinstance(payload, list):
        entries = [item.get("body") for item in payload if isinstance(item, dict)]
    else:
        return []
    lines: list[str] = []
    for entry in entries[:20]:
        if not isinstance(entry, dict):
            continue
        directive = entry.get("effective-directive") or entry.get("effectiveDirective") or entry.get("violated-directive") or "-"
        blocked = entry.get("blocked-uri") or entry.get("blockedURL") or "-"
        document = entry.get("document-uri") or entry.get("documentURL") or "-"
        line_no = entry.get("line-number") or entry.get("lineNumber") or "-"
        col_no = entry.get("column-number") or entry.get("columnNumber") or "-"
        lines.append(
            f"directiva={str(directive)[:60]} bloqueado={_clean_report_uri(blocked)} "
            f"documento={_clean_report_uri(document)} linea={str(line_no)[:10]} columna={str(col_no)[:10]}"
        )
    return lines


def create_handler_class(
    *,
    frontend_dir: Path = FRONTEND_DIR,
    target_url: str = DEFAULT_TARGET_URL,
    chat_target_url: str = DEFAULT_CHAT_TARGET_URL,
    draft_target_url: str = DEFAULT_DRAFT_TARGET_URL,
    hold_target_url: str = DEFAULT_HOLD_TARGET_URL,
    appointment_target_url: str = DEFAULT_APPOINTMENT_TARGET_URL,
    availability_api_base: str = DEFAULT_AVAILABILITY_API_BASE,
    timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    max_body_bytes: int = MAX_BODY_BYTES,
    quiet_logs: bool = False,
) -> type[http.server.SimpleHTTPRequestHandler]:
    validated_target = validate_local_target_url(target_url)
    validated_chat_target = validate_local_target_url(chat_target_url)
    validated_draft_target = validate_local_target_url(draft_target_url)
    validated_hold_target = validate_local_target_url(hold_target_url)
    validated_appointment_target = validate_local_target_url(appointment_target_url)
    validated_api_base = validate_local_target_url(availability_api_base).rstrip("/")

    class DevPanelRequestHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(frontend_dir), **kwargs)

        def end_headers(self) -> None:
            existing = {
                line.split(b":", 1)[0].decode("latin-1").lower()
                for line in getattr(self, "_headers_buffer", [])
                if b":" in line
            }
            for key, value in SECURITY_HEADERS.items():
                if key.lower() not in existing:
                    self.send_header(key, value)
            super().end_headers()

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            if quiet_logs:
                return
            # Registrar únicamente ruta, método y estado sin tokens, headers ni payloads.
            ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            clean_path = urllib.parse.urlsplit(getattr(self, "path", "")).path
            status = args[1] if len(args) > 1 else "-"
            sys.stderr.write(f"[{ts}] {self.command} {clean_path} -> {status}\n")

        def _send_json(self, status_code: int, body_bytes: bytes, extra_headers: dict[str, str] | None = None) -> None:
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body_bytes)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body_bytes)

        def _reject_method_or_path(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            if parsed.path in (
                ALLOWED_PROXY_PATH,
                ALLOWED_DECISION_PATH,
                ALLOWED_OUTBOX_PATH,
                ALLOWED_CHAT_PATH,
                ALLOWED_DRAFT_PATH,
                ALLOWED_HOLD_PATH,
                ALLOWED_APPOINTMENT_PATH,
                CSP_REPORT_PATH,
                ALLOWED_CLIENT_ERROR_PATH,
            ):
                self._send_json(
                    405,
                    json_error_envelope(
                        405,
                        "METHOD_NOT_ALLOWED",
                        "validation_error",
                        f"Método no permitido en {parsed.path}. Usa POST.",
                    ),
                    extra_headers={"Allow": "POST"},
                )
            else:
                self._send_json(
                    404,
                    json_error_envelope(
                        404,
                        "RESOURCE_NOT_FOUND",
                        "resource_not_found",
                        "Ruta no permitida en el servidor local.",
                    ),
                )

        def _is_allowed_public_get(self, path: str) -> bool:
            return any(pattern.match(path) for pattern in ALLOWED_PUBLIC_GET_PATTERNS)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlsplit(self.path)
            if self._is_allowed_public_get(parsed.path):
                for hdr in FORBIDDEN_TARGET_HEADERS:
                    if self.headers.get(hdr):
                        self._send_json(
                            400,
                            json_error_envelope(
                                400,
                                "VALIDATION_ERROR",
                                "validation_error",
                                "Encabezado de destino externo no permitido.",
                            ),
                        )
                        return
                query_params = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)
                for bad_param in ("target", "target_url", "targetUrl", "webhook_url", "destination"):
                    if bad_param in query_params:
                        self._send_json(
                            400,
                            json_error_envelope(
                                400,
                                "VALIDATION_ERROR",
                                "validation_error",
                                f"Parámetro no permitido en consulta: {bad_param}.",
                            ),
                        )
                        return
                upstream_url = f"{validated_api_base}{parsed.path}"
                if parsed.query:
                    upstream_url = f"{upstream_url}?{parsed.query}"
                req = urllib.request.Request(upstream_url, method="GET", headers={"Accept": "application/json"})
                try:
                    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                        self._send_json(resp.status, resp.read())
                except urllib.error.HTTPError as err:
                    err_bytes = err.read() or json_error_envelope(
                        err.code,
                        "UPSTREAM_HTTP_ERROR",
                        "upstream_unavailable" if err.code >= 500 else "validation_error",
                        f"Error HTTP {err.code} desde API de disponibilidad.",
                    )
                    self._send_json(err.code, err_bytes)
                except (TimeoutError, socket.timeout, urllib.error.URLError, OSError):
                    self._send_json(
                        503,
                        json_error_envelope(
                            503,
                            "UPSTREAM_UNAVAILABLE",
                            "upstream_unavailable",
                            "API de disponibilidad FastAPI no disponible en local.",
                            retryable=True,
                        ),
                    )
                return

            if parsed.path == ALLOWED_PROXY_PATH or parsed.path.startswith("/api/"):
                self._reject_method_or_path()
                return
            super().do_GET()

        def do_HEAD(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlsplit(self.path)
            if parsed.path == ALLOWED_PROXY_PATH or parsed.path.startswith("/api/"):
                self._reject_method_or_path()
                return
            super().do_HEAD()

        def do_PUT(self) -> None:  # noqa: N802
            self._reject_method_or_path()

        def do_DELETE(self) -> None:  # noqa: N802
            self._reject_method_or_path()

        def do_PATCH(self) -> None:  # noqa: N802
            self._reject_method_or_path()

        def do_OPTIONS(self) -> None:  # noqa: N802
            self._reject_method_or_path()

        def _handle_csp_report(self) -> None:
            """Registra violaciones CSP en stderr y responde 204; nunca reenvía el reporte."""
            content_type = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if content_type not in CSP_REPORT_CONTENT_TYPES:
                self._send_json(
                    415,
                    json_error_envelope(415, "UNSUPPORTED_MEDIA_TYPE", "validation_error", "Tipo de reporte CSP no admitido."),
                )
                return
            try:
                content_length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                content_length = -1
            if content_length <= 0 or content_length > CSP_REPORT_MAX_BYTES:
                self._send_json(
                    413 if content_length > CSP_REPORT_MAX_BYTES else 400,
                    json_error_envelope(
                        413 if content_length > CSP_REPORT_MAX_BYTES else 400,
                        "INVALID_CSP_REPORT",
                        "validation_error",
                        "Reporte CSP vacío o demasiado grande.",
                    ),
                )
                return
            lines = summarize_csp_reports(self.rfile.read(content_length))
            ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            for line in [] if quiet_logs else lines:
                sys.stderr.write(f"[{ts}] CSP_VIOLATION {line}\n")
            self.send_response(204)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        def do_POST(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlsplit(self.path)
            if parsed.path == CSP_REPORT_PATH:
                if parsed.query:
                    self._send_json(
                        400,
                        json_error_envelope(400, "VALIDATION_ERROR", "validation_error", "Parámetros no permitidos."),
                    )
                    return
                self._handle_csp_report()
                return
            post_targets = {
                ALLOWED_PROXY_PATH: validated_target,
                ALLOWED_DECISION_PATH: f"{validated_api_base}{ALLOWED_DECISION_PATH}",
                ALLOWED_OUTBOX_PATH: f"{validated_api_base}{ALLOWED_OUTBOX_PATH}",
                ALLOWED_CHAT_PATH: validated_chat_target,
                ALLOWED_DRAFT_PATH: validated_draft_target,
                ALLOWED_HOLD_PATH: validated_hold_target,
                ALLOWED_APPOINTMENT_PATH: validated_appointment_target,
                # Errores de JavaScript del navegador hacia la Consola de auditoría (sin JWT).
                ALLOWED_CLIENT_ERROR_PATH: f"{validated_api_base}{ALLOWED_CLIENT_ERROR_PATH}",
            }
            if parsed.path not in post_targets:
                self._send_json(
                    404,
                    json_error_envelope(
                        404,
                        "RESOURCE_NOT_FOUND",
                        "resource_not_found",
                        "Ruta POST no permitida en el proxy local.",
                    ),
                )
                return

            requires_advisor_auth = parsed.path in (ALLOWED_PROXY_PATH, ALLOWED_DECISION_PATH, ALLOWED_OUTBOX_PATH)
            active_target = post_targets[parsed.path]

            if parsed.query:
                self._send_json(
                    400,
                    json_error_envelope(
                        400,
                        "VALIDATION_ERROR",
                        "validation_error",
                        f"Parámetros de consulta no permitidos en {parsed.path}.",
                    ),
                )
                return

            for hdr in FORBIDDEN_TARGET_HEADERS:
                if self.headers.get(hdr):
                    self._send_json(
                        400,
                        json_error_envelope(
                            400,
                            "VALIDATION_ERROR",
                            "validation_error",
                            "Encabezado de destino externo no permitido.",
                        ),
                    )
                    return

            auth_header = (self.headers.get("Authorization") or "").strip()
            if requires_advisor_auth:
                if not auth_header.startswith("Bearer ") or len(auth_header[7:].strip()) <= 10:
                    self._send_json(
                        401,
                        json_error_envelope(
                            401,
                            "AUTH_REQUIRED",
                            "auth_required",
                            "Token Bearer de Supabase Auth requerido.",
                            next_action="authenticate_advisor",
                        ),
                    )
                    return

            content_type = (self.headers.get("Content-Type") or "").lower()
            if "application/json" not in content_type:
                self._send_json(
                    400,
                    json_error_envelope(
                        400,
                        "VALIDATION_ERROR",
                        "validation_error",
                        "Content-Type application/json requerido.",
                    ),
                )
                return

            try:
                content_length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                content_length = -1

            if content_length <= 0:
                self._send_json(
                    400,
                    json_error_envelope(
                        400,
                        "VALIDATION_ERROR",
                        "validation_error",
                        "Cuerpo JSON requerido.",
                    ),
                )
                return

            if content_length > max_body_bytes:
                self._send_json(
                    413,
                    json_error_envelope(
                        413,
                        "PAYLOAD_TOO_LARGE",
                        "validation_error",
                        f"El cuerpo excede el límite permitido de {max_body_bytes} bytes.",
                    ),
                )
                return

            raw_body = self.rfile.read(content_length)
            if len(raw_body) > max_body_bytes:
                self._send_json(
                    413,
                    json_error_envelope(
                        413,
                        "PAYLOAD_TOO_LARGE",
                        "validation_error",
                        f"El cuerpo excede el límite permitido de {max_body_bytes} bytes.",
                    ),
                )
                return

            try:
                parsed_body = json.loads(raw_body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(
                    400,
                    json_error_envelope(
                        400,
                        "VALIDATION_ERROR",
                        "validation_error",
                        "Cuerpo JSON malformado.",
                    ),
                )
                return

            if not isinstance(parsed_body, dict):
                self._send_json(
                    400,
                    json_error_envelope(
                        400,
                        "VALIDATION_ERROR",
                        "validation_error",
                        "El cuerpo debe ser un objeto JSON.",
                    ),
                )
                return

            for field in FORBIDDEN_TARGET_FIELDS:
                if field in parsed_body:
                    self._send_json(
                        400,
                        json_error_envelope(
                            400,
                            "VALIDATION_ERROR",
                            "validation_error",
                            f"Campo de destino externo no permitido: {field}.",
                        ),
                    )
                    return

            corr_id = parsed_body.get("correlation_id")
            safe_corr = corr_id.strip() if isinstance(corr_id, str) and corr_id.strip() else "unknown"

            forward_headers = {"Content-Type": "application/json"}
            if requires_advisor_auth:
                forward_headers["Authorization"] = auth_header

            req = urllib.request.Request(
                active_target,
                data=raw_body,
                headers=forward_headers,
                method="POST",
            )

            try:
                with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                    resp_bytes = resp.read()
                    self._send_json(resp.status, resp_bytes)
            except urllib.error.HTTPError as err:
                err_bytes = err.read()
                if not err_bytes:
                    err_bytes = json_error_envelope(
                        err.code,
                        "UPSTREAM_HTTP_ERROR",
                        "upstream_unavailable" if err.code >= 500 else "validation_error",
                        f"Error HTTP {err.code} desde Workflow 02.",
                        retryable=err.code in (429, 503),
                        correlation_id=safe_corr,
                    )
                self._send_json(err.code, err_bytes)
            except (TimeoutError, socket.timeout, urllib.error.URLError, OSError):
                self._send_json(
                    503,
                    json_error_envelope(
                        503,
                        "UPSTREAM_UNAVAILABLE",
                        "upstream_unavailable",
                        "Workflow 02 no disponible temporalmente en n8n local.",
                        retryable=True,
                        next_action="retry_with_same_key",
                        correlation_id=safe_corr,
                    ),
                )

    return DevPanelRequestHandler


def main() -> None:
    port = int(os.environ.get("PANEL_PORT", str(DEFAULT_PORT)))
    target_url = os.environ.get("N8N_APPROVAL_TARGET", DEFAULT_TARGET_URL)
    chat_target_url = os.environ.get("N8N_CHAT_TARGET", DEFAULT_CHAT_TARGET_URL)
    draft_target_url = os.environ.get("N8N_DRAFT_TARGET", DEFAULT_DRAFT_TARGET_URL)
    hold_target_url = os.environ.get("N8N_HOLD_TARGET", DEFAULT_HOLD_TARGET_URL)
    appointment_target_url = os.environ.get("N8N_APPOINTMENT_TARGET", DEFAULT_APPOINTMENT_TARGET_URL)
    availability_api_base = os.environ.get("FASTAPI_AVAILABILITY_BASE", DEFAULT_AVAILABILITY_API_BASE)
    timeout_sec = float(os.environ.get("PROXY_TIMEOUT_SEC", str(DEFAULT_TIMEOUT_SEC)))

    handler_cls = create_handler_class(
        frontend_dir=FRONTEND_DIR,
        target_url=target_url,
        chat_target_url=chat_target_url,
        draft_target_url=draft_target_url,
        hold_target_url=hold_target_url,
        appointment_target_url=appointment_target_url,
        availability_api_base=availability_api_base,
        timeout_sec=timeout_sec,
    )
    server = http.server.ThreadingHTTPServer((BIND_HOST, port), handler_cls)
    sys.stderr.write(
        f"Mazda Posventa — Panel del Asesor escuchando en http://{BIND_HOST}:{port} "
        f"(proxy {ALLOWED_PROXY_PATH} -> {target_url})\n"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        sys.stderr.write("\nServidor local detenido.\n")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
