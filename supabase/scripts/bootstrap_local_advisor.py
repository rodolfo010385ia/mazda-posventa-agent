#!/usr/bin/env python3
"""Bootstrap reproducible e idempotente de usuario asesor sintético en Supabase local.

Solo opera contra Supabase local (127.0.0.1 / localhost / supabase_kong_mazda-posventa-agent).
Nunca imprime contraseñas, claves ni JWT en stdout/stderr.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ALLOWED_LOCAL_HOSTS = {"127.0.0.1", "localhost", "supabase_kong_mazda-posventa-agent"}


def load_dotenv(path: Path) -> None:
    """Carga variables simples KEY=VALUE sin sobrescribir variables ya exportadas."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def assert_local_supabase_url(url: str) -> str:
    """Verifica estrictamente que el destino sea Supabase local."""
    parsed = urllib.parse.urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not host:
        raise ValueError(f"URL de Supabase inválida: {url}")
    if ".supabase.co" in host or host not in ALLOWED_LOCAL_HOSTS:
        raise ValueError(
            f"Destino rechazado ({host}): este bootstrap solo puede ejecutarse contra Supabase local."
        )
    return url.rstrip("/")


def http_json(
    method: str,
    url: str,
    headers: dict[str, str],
    body: dict[str, Any] | None = None,
) -> tuple[int, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Accept": "application/json", **headers}
    if data is not None:
        req_headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = {"raw_error": raw[:200]}
        return exc.code, parsed


def main() -> int:
    parser = argparse.ArgumentParser(description="Bootstrap idempotente de asesor sintético en Supabase local.")
    parser.add_argument("--env-file", default=".env.local-advisor", help="Archivo .env local opcional (ignorado por Git).")
    parser.add_argument(
        "--write-token-file",
        default="",
        help="Ruta local opcional (ej. .env.local-advisor.runtime) para guardar el JWT sin imprimirlo en consola.",
    )
    args = parser.parse_args()

    load_dotenv(Path(args.env_file))

    try:
        base_url = assert_local_supabase_url(os.environ.get("SUPABASE_LOCAL_URL", "http://127.0.0.1:54321"))
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    anon_key = os.environ.get("SUPABASE_LOCAL_ANON_KEY", "").strip()
    service_key = os.environ.get("SUPABASE_LOCAL_SERVICE_ROLE_KEY", "").strip()
    email = os.environ.get("DEV_ADVISOR_EMAIL", "asesor.local.syn064@example.invalid").strip().lower()
    password = os.environ.get("DEV_ADVISOR_PASSWORD", "").strip()
    dealer_code = os.environ.get("DEV_ADVISOR_DEALER_CODE", "SYN-064").strip()
    display_name = os.environ.get("DEV_ADVISOR_DISPLAY_NAME", f"Asesor Sintético Local {dealer_code}").strip()

    if not anon_key or not service_key or not password:
        print(
            "[ERROR] Faltan variables obligatorias: SUPABASE_LOCAL_ANON_KEY, SUPABASE_LOCAL_SERVICE_ROLE_KEY y DEV_ADVISOR_PASSWORD.",
            file=sys.stderr,
        )
        return 2

    admin_headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
    }

    # 1. Verificar concesionaria en Supabase local.
    dealer_url = f"{base_url}/rest/v1/dealers?code=eq.{urllib.parse.quote(dealer_code)}&select=id,code,name,is_active"
    st, dealers = http_json("GET", dealer_url, admin_headers)
    if st != 200 or not isinstance(dealers, list) or len(dealers) != 1:
        print(f"[ERROR] Concesionaria {dealer_code} no encontrada o ambigua en Supabase local (status={st}).", file=sys.stderr)
        return 1
    dealer = dealers[0]
    if not dealer.get("is_active"):
        print(f"[ERROR] Concesionaria {dealer_code} está inactiva en Supabase local.", file=sys.stderr)
        return 1
    dealer_id = dealer["id"]
    print(f"[OK] Concesionaria local verificada: {dealer_code} (id={dealer_id})")

    # 2. Buscar usuario existente en Auth Admin API (idempotente).
    user_id = None
    page = 1
    while True:
        st, users_resp = http_json("GET", f"{base_url}/auth/v1/admin/users?page={page}&per_page=100", admin_headers)
        if st != 200 or not isinstance(users_resp, dict):
            print(f"[ERROR] No se pudo consultar /auth/v1/admin/users (status={st}).", file=sys.stderr)
            return 1
        users = users_resp.get("users") or []
        for u in users:
            if str(u.get("email", "")).lower() == email:
                user_id = u.get("id")
                break
        if user_id or len(users) < 100:
            break
        page += 1

    if user_id:
        print(f"[OK] Usuario asesor ya existente en auth.users (idempotente): email={email}, user_id={user_id}")
    else:
        st, created = http_json(
            "POST",
            f"{base_url}/auth/v1/admin/users",
            admin_headers,
            {
                "email": email,
                "password": password,
                "email_confirm": True,
                "user_metadata": {"synthetic": True, "dealer_code": dealer_code},
            },
        )
        if st not in {200, 201} or not isinstance(created, dict) or not created.get("id"):
            print(f"[ERROR] Fallo al crear usuario en /auth/v1/admin/users (status={st}).", file=sys.stderr)
            return 1
        user_id = created["id"]
        print(f"[OK] Usuario asesor creado en auth.users: email={email}, user_id={user_id}")

    # 3. Verificar o crear perfil en public.advisor_profiles sin sobrescribir inconsistencias.
    prof_url = f"{base_url}/rest/v1/advisor_profiles?user_id=eq.{urllib.parse.quote(user_id)}&select=user_id,dealer_id,role,display_name,is_active"
    st, profiles = http_json("GET", prof_url, admin_headers)
    if st != 200 or not isinstance(profiles, list):
        print(f"[ERROR] No se pudo consultar public.advisor_profiles (status={st}).", file=sys.stderr)
        return 1

    if len(profiles) == 0:
        st, _ = http_json(
            "POST",
            f"{base_url}/rest/v1/advisor_profiles",
            {**admin_headers, "Prefer": "return=minimal"},
            {
                "user_id": user_id,
                "dealer_id": dealer_id,
                "role": "advisor",
                "display_name": display_name,
                "is_active": True,
            },
        )
        if st not in {200, 201}:
            print(f"[ERROR] No se pudo crear el perfil en advisor_profiles (status={st}).", file=sys.stderr)
            return 1
        print(f"[OK] Perfil creado en public.advisor_profiles vinculado a {dealer_code}.")
    else:
        prof = profiles[0]
        if prof.get("dealer_id") != dealer_id or prof.get("role") != "advisor" or not prof.get("is_active"):
            print(
                f"[INCONSISTENCIA] El perfil existente para user_id={user_id} no coincide con {dealer_code}/advisor/active "
                f"(dealer_id={prof.get('dealer_id')}, role={prof.get('role')}, is_active={prof.get('is_active')}). Abortado sin sobrescribir.",
                file=sys.stderr,
            )
            return 3
        print(f"[OK] Perfil existente verificado en public.advisor_profiles (idempotente): dealer={dealer_code}, role=advisor.")

    # 4. Obtener JWT de sesión local mediante password grant (sin imprimirlo).
    st, token_resp = http_json(
        "POST",
        f"{base_url}/auth/v1/token?grant_type=password",
        {"apikey": anon_key},
        {"email": email, "password": password},
    )
    access_token = token_resp.get("access_token") if isinstance(token_resp, dict) else None
    if st != 200 or not isinstance(access_token, str) or not access_token:
        print(f"[ERROR] Fallo al obtener JWT local mediante /auth/v1/token (status={st}).", file=sys.stderr)
        return 1

    print(f"[OK] JWT de sesión local obtenido correctamente (token oculto por seguridad, bytes={len(access_token)}).")

    if args.write_token_file:
        out_path = Path(args.write_token_file)
        if out_path.name in {".env.example", ".env.local-advisor.example"}:
            print("[ERROR] No se permite sobrescribir archivos .example.", file=sys.stderr)
            return 2
        out_path.write_text(
            f"# Archivo temporal local (ignorado por Git). No compartir.\n"
            f"SUPABASE_LOCAL_ANON_KEY={anon_key}\n"
            f"DEV_ADVISOR_ACCESS_TOKEN={access_token}\n",
            encoding="utf-8",
        )
        print(f"[OK] Credencial local escrita en archivo ignorado por Git: {out_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
