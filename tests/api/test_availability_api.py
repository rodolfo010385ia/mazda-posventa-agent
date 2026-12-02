"""Pruebas de integración reales de la API REST (/api/v1) contra Supabase local V2.7.

Cubre los 15 escenarios de disponibilidad, borrador, hold, aprobación humana y confirmación
atómica V2.7 usando datos 100 % sintéticos y limpieza verificable al finalizar.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import re
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

SUPABASE_URL = os.environ.get("SUPABASE_URL", "http://127.0.0.1:54321").strip()
DB_CONTAINER = os.environ.get("SUPABASE_DB_CONTAINER", "supabase_db_mazda-posventa-agent").strip()


def _resolve_supabase_bin() -> str | None:
    explicit = os.environ.get("SUPABASE_BIN", "").strip()
    if explicit and Path(explicit).is_file():
        return explicit
    found = shutil.which("supabase")
    if found:
        return found
    repo_root = Path(__file__).resolve().parents[2]
    local_cli = repo_root / "node_modules" / ".bin" / "supabase"
    if local_cli.is_file():
        return str(local_cli)
    try:
        common_git = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--git-common-dir"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        main_cli = Path(common_git).resolve().parent / "node_modules" / ".bin" / "supabase"
        if main_cli.is_file():
            return str(main_cli)
    except Exception:
        pass
    return None


def _resolve_local_supabase_keys() -> tuple[str, str]:
    """Obtiene ANON_KEY y SERVICE_ROLE_KEY desde entorno o `supabase status` sin credenciales en Git."""
    anon = os.environ.get("SUPABASE_ANON_KEY", "").strip()
    service = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if anon and service:
        return anon, service

    supa_bin = _resolve_supabase_bin()
    workdir = os.environ.get("SUPABASE_WORKDIR", "").strip()
    candidate_dirs = [Path(workdir)] if workdir else [Path(__file__).resolve().parents[2], Path("/tmp/mazda-approval-v2-supabase")]
    if supa_bin:
        for wdir in candidate_dirs:
            if not (wdir / "supabase" / "config.toml").is_file():
                continue
            proc = subprocess.run(
                [supa_bin, "--workdir", str(wdir), "status", "-o", "json"],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode == 0:
                raw = proc.stdout
                start = raw.find("{")
                end = raw.rfind("}")
                if start != -1 and end > start:
                    parsed = json.loads(raw[start : end + 1])
                    if parsed.get("API_URL") == SUPABASE_URL:
                        anon = anon or str(parsed.get("ANON_KEY", "")).strip()
                        service = service or str(parsed.get("SERVICE_ROLE_KEY", "")).strip()
                        if anon and service:
                            return anon, service

    raise RuntimeError(
        "Faltan SUPABASE_ANON_KEY y/o SUPABASE_SERVICE_ROLE_KEY. Configúralas en variables de entorno "
        "o inicia el stack local de Supabase (`supabase status`)."
    )


LOCAL_ANON_KEY, LOCAL_SERVICE_ROLE_KEY = _resolve_local_supabase_keys()
INTERNAL_TOKEN = os.environ.get("API_INTERNAL_TOKEN", "test-internal-token-synthetic-8745")

os.environ["SUPABASE_URL"] = SUPABASE_URL
os.environ["SUPABASE_ANON_KEY"] = LOCAL_ANON_KEY
os.environ["SUPABASE_SERVICE_ROLE_KEY"] = LOCAL_SERVICE_ROLE_KEY
os.environ["API_INTERNAL_TOKEN"] = INTERNAL_TOKEN
os.environ["API_RATE_LIMIT_PER_MINUTE"] = "1000"

from api.config import get_settings  # noqa: E402
from api.jobs.expire_holds import run_expire_holds  # noqa: E402
from api.main import create_app  # noqa: E402

get_settings.cache_clear()


def _sb_headers() -> dict[str, str]:
    return {
        "apikey": LOCAL_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {LOCAL_SERVICE_ROLE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }


def db_sql(query: str) -> str:
    """Ejecuta SQL de fixture/limpieza exclusivamente en Postgres local de pruebas."""
    proc = subprocess.run(
        ["docker", "exec", DB_CONTAINER, "psql", "-U", "postgres", "-d", "postgres", "-tAc", query],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _assert_uuid_str(val: str) -> str:
    return str(uuid.UUID(str(val)))


def create_test_advisor(sb: httpx.Client, dealer_id: str, suffix: str) -> tuple[str, str]:
    """Crea un usuario Auth sintético y lo vincula en advisor_profiles para pruebas locales."""
    email = f"pytest.advisor.{suffix}.{uuid.uuid4().hex[:8]}@example.invalid"
    password = f"TempPass!{uuid.uuid4().hex[:10]}"
    create_resp = sb.post(
        f"{SUPABASE_URL}/auth/v1/admin/users",
        headers=_sb_headers(),
        json={"email": email, "password": password, "email_confirm": True},
    )
    create_resp.raise_for_status()
    user_id = _assert_uuid_str(create_resp.json()["id"])
    valid_dealer_id = _assert_uuid_str(dealer_id)

    db_sql(
        "INSERT INTO public.advisor_profiles (user_id, dealer_id, role, display_name, is_active) "
        f"VALUES ('{user_id}', '{valid_dealer_id}', 'advisor', 'Asesor Pytest {suffix[:16]}', true);"
    )

    tok_resp = sb.post(
        f"{SUPABASE_URL}/auth/v1/token?grant_type=password",
        headers={"apikey": LOCAL_ANON_KEY, "Content-Type": "application/json"},
        json={"email": email, "password": password},
    )
    tok_resp.raise_for_status()
    return user_id, tok_resp.json()["access_token"]


def create_test_slot(dealer_id: str, service_id: str, start_iso: str, end_iso: str) -> str:
    """Inserta un slot sintético futuro como fixture de prueba local."""
    sid = str(uuid.uuid4())
    valid_dealer = _assert_uuid_str(dealer_id)
    valid_service = _assert_uuid_str(service_id)
    db_sql(
        "INSERT INTO public.availability_slots "
        "(id, dealer_id, service_type, service_id, starts_at, ends_at, capacity, reserved_count, held_count, is_active) "
        f"VALUES ('{sid}', '{valid_dealer}', 'preventive', '{valid_service}', '{start_iso}', '{end_iso}', 1, 0, 0, true);"
    )
    return sid


def create_draft_via_api(
    client_or_base: TestClient | str,
    dealer_code: str,
    service_code: str,
    tag: str,
    channel: str = "web",
) -> str:
    """Crea una solicitud draft real vía POST /api/v1/requests/draft."""
    phone = f"+52442{str(uuid.uuid4().int % 10000000).zfill(7)}"
    payload = {
        "idempotency_key": f"idem-draft-{tag}-{uuid.uuid4().hex[:8]}",
        "correlation_id": f"corr-draft-{tag}",
        "dealer_code": dealer_code,
        "service_code": service_code,
        "channel": channel,
        "privacy_notice_accepted": True,
        "privacy_notice_version": "v2.5-syn",
        # Datos completos y sintéticos: la API exige la misma lista que el formulario y el Adapter.
        "customer": {"first_name": "Ana", "last_name": f"Pytest{tag}", "phone": phone,
                     "email": f"pytest.{re.sub(r'[^a-z0-9]', '', tag.lower())}@example.invalid"},
        "vehicle": {"model": "Mazda3", "model_year": 2024, "odometer_km": 10000,
                    "vin_demo": f"SYNPY{uuid.uuid4().hex[:12].upper()}"},
    }
    headers = {"X-API-Key": INTERNAL_TOKEN}
    if isinstance(client_or_base, str):
        resp = httpx.post(f"{client_or_base}/api/v1/requests/draft", headers=headers, json=payload, timeout=10.0)
    else:
        resp = client_or_base.post("/api/v1/requests/draft", headers=headers, json=payload)
    assert resp.status_code in (200, 201), f"Error creando draft: {resp.status_code} {resp.text}"
    return str(resp.json()["request_id"])


def cleanup_v27_test_entities(
    sb: httpx.Client,
    request_ids: list[str],
    slot_ids: list[str],
    user_ids: list[str] | None = None,
) -> None:
    """Limpia entidades sintéticas en orden de llaves foráneas en entorno local."""
    valid_reqs = [_assert_uuid_str(r) for r in request_ids]
    valid_slots = [_assert_uuid_str(s) for s in slot_ids]

    if valid_reqs:
        req_list = ", ".join(f"'{r}'" for r in valid_reqs)
        cv_raw = db_sql(
            f"SELECT DISTINCT customer_id || '|' || vehicle_id FROM public.service_requests WHERE id IN ({req_list});"
        )
        cust_ids: list[str] = []
        veh_ids: list[str] = []
        for line in cv_raw.splitlines():
            if "|" in line:
                c_id, v_id = line.split("|", 1)
                cust_ids.append(_assert_uuid_str(c_id))
                veh_ids.append(_assert_uuid_str(v_id))

        db_sql(f"DELETE FROM public.booking_continuation_outbox WHERE request_id IN ({req_list});")
        db_sql(f"DELETE FROM public.approval_events WHERE request_id IN ({req_list});")
        db_sql(f"DELETE FROM public.appointments WHERE request_id IN ({req_list});")
        db_sql(f"DELETE FROM public.slot_holds WHERE request_id IN ({req_list});")
        db_sql(f"DELETE FROM public.service_requests WHERE id IN ({req_list});")

        if veh_ids:
            veh_list = ", ".join(f"'{v}'" for v in veh_ids)
            db_sql(f"DELETE FROM public.vehicle_customer_relationships WHERE vehicle_id IN ({veh_list});")
            db_sql(f"DELETE FROM public.vehicles WHERE id IN ({veh_list});")
        if cust_ids:
            cust_list = ", ".join(f"'{c}'" for c in cust_ids)
            db_sql(f"DELETE FROM public.customer_phone_audit WHERE customer_id IN ({cust_list});")
            db_sql(f"DELETE FROM public.customers WHERE id IN ({cust_list});")

    if valid_slots:
        slot_list = ", ".join(f"'{s}'" for s in valid_slots)
        db_sql(f"DELETE FROM public.slot_holds WHERE slot_id IN ({slot_list});")
        db_sql(f"DELETE FROM public.availability_slots WHERE id IN ({slot_list});")

    for uid in user_ids or []:
        valid_uid = _assert_uuid_str(uid)
        db_sql(f"DELETE FROM public.advisor_profiles WHERE user_id = '{valid_uid}';")
        sb.delete(f"{SUPABASE_URL}/auth/v1/admin/users/{valid_uid}", headers=_sb_headers())


@pytest.fixture(scope="module")
def env_ctx():
    app = create_app()
    tc = TestClient(app)
    sb = httpx.Client(timeout=10.0)

    d064 = sb.get(f"{SUPABASE_URL}/rest/v1/dealers?code=eq.SYN-064", headers=_sb_headers()).json()[0]
    d065 = sb.get(f"{SUPABASE_URL}/rest/v1/dealers?code=eq.SYN-065", headers=_sb_headers()).json()[0]
    srv_prev = sb.get(f"{SUPABASE_URL}/rest/v1/services?code=eq.SRV-PREV-10K", headers=_sb_headers()).json()[0]

    user_064, jwt_064 = create_test_advisor(sb, d064["id"], "064")
    user_065, jwt_065 = create_test_advisor(sb, d065["id"], "065")

    req_064_a = create_draft_via_api(tc, "SYN-064", "SRV-PREV-10K", "064a")
    req_064_b = create_draft_via_api(tc, "SYN-064", "SRV-PREV-10K", "064b")
    req_064_c = create_draft_via_api(tc, "SYN-064", "SRV-PREV-10K", "064c")
    req_065_a = create_draft_via_api(tc, "SYN-065", "SRV-PREV-10K", "065a")

    slot_a = create_test_slot(d064["id"], srv_prev["id"], "2027-02-15T16:00:00+00:00", "2027-02-15T17:00:00+00:00")
    slot_b = create_test_slot(d064["id"], srv_prev["id"], "2027-02-15T17:00:00+00:00", "2027-02-15T18:00:00+00:00")
    slot_conc = create_test_slot(d064["id"], srv_prev["id"], "2027-02-16T16:00:00+00:00", "2027-02-16T17:00:00+00:00")
    slot_065 = create_test_slot(d065["id"], srv_prev["id"], "2027-02-15T16:00:00+00:00", "2027-02-15T17:00:00+00:00")

    yield {
        "app": app,
        "client": tc,
        "sb": sb,
        "d064": d064,
        "d065": d065,
        "srv_prev": srv_prev,
        "user_064": user_064,
        "jwt_064": jwt_064,
        "jwt_065": jwt_065,
        "req_064_a": req_064_a,
        "req_064_b": req_064_b,
        "req_064_c": req_064_c,
        "req_065_a": req_065_a,
        "slot_a": slot_a,
        "slot_b": slot_b,
        "slot_conc": slot_conc,
        "slot_065": slot_065,
    }

    cleanup_v27_test_entities(
        sb,
        [req_064_a, req_064_b, req_064_c, req_065_a],
        [slot_a, slot_b, slot_conc, slot_065],
        [user_064, user_065],
    )
    sb.close()


def test_01_list_and_get_branches(env_ctx):
    client = env_ctx["client"]
    resp = client.get("/api/v1/branches?state=Querétaro")
    assert resp.status_code == 200
    codes = [b["code"] for b in resp.json()]
    assert "SYN-064" in codes

    detail = client.get("/api/v1/branches/SYN-064")
    assert detail.status_code == 200
    assert detail.json()["code"] == "SYN-064"
    assert detail.json()["email"] == "posventa.syn064@example.invalid"


def test_02_services_by_branch(env_ctx):
    client = env_ctx["client"]
    cat_resp = client.get("/api/v1/services")
    assert cat_resp.status_code == 200
    assert any(s["code"] == "SRV-PREV-10K" for s in cat_resp.json())

    b065_resp = client.get("/api/v1/branches/SYN-065/services")
    assert b065_resp.status_code == 200
    codes_065 = {s["service_code"] for s in b065_resp.json()}
    assert "SRV-PREV-10K" in codes_065
    assert "SRV-CORR-ALIN" not in codes_065


def test_03_normal_availability_and_timezone(env_ctx):
    client = env_ctx["client"]
    resp = client.get(
        "/api/v1/branches/SYN-064/availability",
        params={"date": "2027-02-15", "service_code": "SRV-PREV-10K", "timezone": "America/Tijuana"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_slots"] >= 2
    first = data["slots"][0]
    assert first["is_bookable"] is True
    assert first["requested_timezone"] == "America/Tijuana"
    assert first["requested_local_starts_at"] is not None


def test_04_availability_on_calendar_exception_date(env_ctx):
    client = env_ctx["client"]
    sb = env_ctx["sb"]
    exc_rows = sb.get(
        f"{SUPABASE_URL}/rest/v1/dealer_calendar_exceptions",
        headers=_sb_headers(),
        params={"dealer_id": f"eq.{env_ctx['d064']['id']}", "is_closed": "eq.true", "limit": "1"},
    ).json()
    assert len(exc_rows) == 1
    exception_day = exc_rows[0]["exception_date"]
    resp = client.get(
        "/api/v1/branches/SYN-064/availability",
        params={"date": exception_day},
    )
    assert resp.status_code == 200
    slots = resp.json()["slots"]
    assert len(slots) > 0
    assert all(s["exception_is_closed"] is True and s["is_bookable"] is False for s in slots)


def test_05_create_valid_hold(env_ctx):
    client = env_ctx["client"]
    token = f"HOLD-PYT-{uuid.uuid4().hex[:8]}"
    resp = client.post(
        "/api/v1/availability/holds",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
        json={
            "slot_id": env_ctx["slot_a"],
            "channel": "web",
            "hold_token": token,
            "service_id": env_ctx["srv_prev"]["id"],
            "request_id": env_ctx["req_064_a"],
            "ttl_minutes": 15,
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "active"
    assert body["hold_token"] == token
    assert db_sql(f"SELECT status FROM public.service_requests WHERE id = '{env_ctx['req_064_a']}';") == "pending_approval"
    env_ctx["hold_token_a"] = token
    env_ctx["hold_id_a"] = body["hold_id"]


def test_06_reject_hold_without_capacity(env_ctx):
    client = env_ctx["client"]
    resp = client.post(
        "/api/v1/availability/holds",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
        json={
            "slot_id": env_ctx["slot_a"],
            "channel": "telegram",
            "hold_token": f"HOLD-FULL-{uuid.uuid4().hex[:8]}",
            "service_id": env_ctx["srv_prev"]["id"],
            "request_id": env_ctx["req_064_b"],
            "ttl_minutes": 15,
        },
    )
    assert resp.status_code == 409
    assert resp.json()["error_code"] == "AVAILABILITY_CONFLICT"


def test_07_release_hold(env_ctx):
    client = env_ctx["client"]
    resp = client.delete(
        f"/api/v1/availability/holds/{env_ctx['hold_id_a']}",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
    )
    assert resp.status_code == 200
    assert resp.json()["released"] is True
    assert resp.json()["status"] == "released"


def test_08_reject_expired_hold_and_run_expiration_job(env_ctx):
    client = env_ctx["client"]
    expired_token = f"HOLD-EXP-{uuid.uuid4().hex[:8]}"

    hold_resp = client.post(
        "/api/v1/availability/holds",
        headers={"X-API-Key": INTERNAL_TOKEN},
        json={
            "slot_id": env_ctx["slot_b"],
            "channel": "api",
            "hold_token": expired_token,
            "service_id": env_ctx["srv_prev"]["id"],
            "request_id": env_ctx["req_064_b"],
            "ttl_minutes": 15,
        },
    )
    assert hold_resp.status_code == 201
    hold_id = hold_resp.json()["hold_id"]

    dec_resp = client.post(
        "/api/v1/approvals/decision",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
        json={
            "request_id": env_ctx["req_064_b"],
            "action": "authorize",
            "idempotency_key": f"idem-auth-exp-{uuid.uuid4().hex[:8]}",
            "observations": "Autorizado antes de expirar hold en prueba 08",
        },
    )
    assert dec_resp.status_code == 200
    approval_event_id = dec_resp.json()["data"]["decision_event_id"]

    # Vencer el hold en DB local para verificar rechazo 409 y limpieza transaccional de outbox (P1-02)
    past_created = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
    past_expires = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    db_sql(
        f"UPDATE public.slot_holds SET created_at = '{past_created}'::timestamptz, "
        f"expires_at = '{past_expires}'::timestamptz WHERE id = '{hold_id}';"
    )

    resp = client.post(
        "/api/v1/appointments",
        headers={"X-API-Key": INTERNAL_TOKEN},
        json={
            "request_id": env_ctx["req_064_b"],
            "approval_event_id": approval_event_id,
            "hold_token": expired_token,
            "idempotency_key": f"idem-appt-exp-{uuid.uuid4().hex[:8]}",
            "slot_id": env_ctx["slot_b"],
        },
    )
    assert resp.status_code == 409
    assert resp.json()["error_code"] == "AVAILABILITY_CONFLICT"

    expired_count = asyncio.run(run_expire_holds())
    assert expired_count >= 1
    outbox_state = db_sql(
        f"SELECT status || '|' || coalesce(last_error_code, '') FROM public.booking_continuation_outbox WHERE approval_event_id = '{approval_event_id}';"
    )
    assert outbox_state == "cancelled|HOLD_EXPIRED"


def test_09_confirm_appointment_and_get(env_ctx):
    client = env_ctx["client"]
    token = f"HOLD-CONF-{uuid.uuid4().hex[:8]}"
    hold_resp = client.post(
        "/api/v1/availability/holds",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
        json={
            "slot_id": env_ctx["slot_a"],
            "channel": "web",
            "hold_token": token,
            "service_id": env_ctx["srv_prev"]["id"],
            "request_id": env_ctx["req_064_a"],
            "ttl_minutes": 15,
        },
    )
    assert hold_resp.status_code == 201

    dec_resp = client.post(
        "/api/v1/approvals/decision",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
        json={
            "request_id": env_ctx["req_064_a"],
            "action": "authorize",
            "idempotency_key": f"idem-auth-09-{uuid.uuid4().hex[:8]}",
            "observations": "Aprobación válida V2.7 para prueba 09",
        },
    )
    assert dec_resp.status_code == 200
    approval_event_id = dec_resp.json()["data"]["decision_event_id"]

    appt_idem = f"idem-appt-09-{uuid.uuid4().hex[:8]}"
    appt_payload = {
        "request_id": env_ctx["req_064_a"],
        "approval_event_id": approval_event_id,
        "hold_token": token,
        "idempotency_key": appt_idem,
        "slot_id": env_ctx["slot_a"],
    }
    appt_resp = client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
        json=appt_payload,
    )
    assert appt_resp.status_code == 201
    appt = appt_resp.json()
    assert appt["status"] == "confirmed"
    assert appt["confirmation_code"].startswith("CONF-")
    assert appt["idempotent_replay"] is False

    replay_resp = client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
        json=appt_payload,
    )
    assert replay_resp.status_code == 200
    assert replay_resp.json()["id"] == appt["id"]
    assert replay_resp.json()["idempotent_replay"] is True

    env_ctx["appt_064_id"] = appt["id"]
    env_ctx["used_hold_token"] = token
    env_ctx["used_approval_id"] = approval_event_id

    get_resp = client.get(
        f"/api/v1/appointments/{appt['id']}",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
    )
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == appt["id"]


def test_10_reject_double_confirmation(env_ctx):
    client = env_ctx["client"]
    # Mismo contexto (request_id, approval_event_id, hold_token) es replay idempotente seguro (200, 0 duplicados)
    r_replay = client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
        json={
            "request_id": env_ctx["req_064_a"],
            "approval_event_id": env_ctx["used_approval_id"],
            "hold_token": env_ctx["used_hold_token"],
            "idempotency_key": f"idem-dup-same-{uuid.uuid4().hex[:8]}",
            "slot_id": env_ctx["slot_a"],
        },
    )
    assert r_replay.status_code == 200
    assert r_replay.json()["id"] == env_ctx["appt_064_id"]
    assert r_replay.json()["idempotent_replay"] is True

    # Intentar reutilizar la aprobación consumida con otro hold distinto -> 409 AVAILABILITY_CONFLICT
    other_hold_token = f"HOLD-DUP-CTX-{uuid.uuid4().hex[:8]}"
    h_other = client.post(
        "/api/v1/availability/holds",
        headers={"X-API-Key": INTERNAL_TOKEN},
        json={
            "slot_id": env_ctx["slot_b"],
            "channel": "api",
            "hold_token": other_hold_token,
            "service_id": env_ctx["srv_prev"]["id"],
            "request_id": env_ctx["req_064_c"],
            "ttl_minutes": 10,
        },
    )
    assert h_other.status_code == 201
    try:
        resp = client.post(
            "/api/v1/appointments",
            headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
            json={
                "request_id": env_ctx["req_064_a"],
                "approval_event_id": env_ctx["used_approval_id"],
                "hold_token": other_hold_token,
                "idempotency_key": f"idem-dup-diff-{uuid.uuid4().hex[:8]}",
            },
        )
        assert resp.status_code == 409
        assert resp.json()["error_code"] == "AVAILABILITY_CONFLICT"
    finally:
        client.delete(f"/api/v1/availability/holds/{other_hold_token}", headers={"X-API-Key": INTERNAL_TOKEN})


def test_11_unauthorized_access_control(env_ctx):
    client = env_ctx["client"]
    r1 = client.post(
        "/api/v1/availability/holds",
        json={"slot_id": env_ctx["slot_b"], "channel": "web", "hold_token": "NO-AUTH-TOKEN"},
    )
    assert r1.status_code == 401

    r2 = client.get(f"/api/v1/appointments/{env_ctx['appt_064_id']}")
    assert r2.status_code == 401

    r3 = client.get(
        f"/api/v1/appointments/{env_ctx['appt_064_id']}",
        headers={"Authorization": "Bearer token-invalido-123"},
    )
    assert r3.status_code == 401


def test_12_branch_isolation(env_ctx):
    client = env_ctx["client"]
    r_get = client.get(
        f"/api/v1/appointments/{env_ctx['appt_064_id']}",
        headers={"Authorization": f"Bearer {env_ctx['jwt_065']}"},
    )
    assert r_get.status_code == 403

    r_hold = client.post(
        "/api/v1/availability/holds",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
        json={
            "slot_id": env_ctx["slot_065"],
            "channel": "web",
            "hold_token": f"HOLD-CROSS-{uuid.uuid4().hex[:6]}",
            "request_id": env_ctx["req_065_a"],
        },
    )
    assert r_hold.status_code == 403

    r_dec = client.post(
        "/api/v1/approvals/decision",
        headers={"Authorization": f"Bearer {env_ctx['jwt_065']}"},
        json={
            "request_id": env_ctx["req_064_a"],
            "action": "reject",
            "idempotency_key": f"idem-cross-{uuid.uuid4().hex[:8]}",
            "reason": "Intento cruzado entre sucursales",
        },
    )
    assert r_dec.status_code == 403


def test_13_invalid_parameters_validation(env_ctx):
    client = env_ctx["client"]
    assert client.get("/api/v1/branches/SYN-064/availability?date_from=2027-02-20&date_to=2027-02-10").status_code == 422
    assert client.get("/api/v1/branches/SYN-064/availability?timezone=Invalid/Zone").status_code == 422
    r_ttl = client.post(
        "/api/v1/availability/holds",
        headers={"X-API-Key": INTERNAL_TOKEN},
        json={
            "slot_id": env_ctx["slot_b"],
            "channel": "api",
            "hold_token": "TTL-BAD",
            "request_id": env_ctx["req_064_c"],
            "ttl_minutes": 999,
        },
    )
    assert r_ttl.status_code == 422

    r_no_req = client.post(
        "/api/v1/availability/holds",
        headers={"X-API-Key": INTERNAL_TOKEN},
        json={"slot_id": env_ctx["slot_b"], "channel": "api", "hold_token": "NO-REQ-01"},
    )
    assert r_no_req.status_code == 422


def test_14_retry_idempotency(env_ctx):
    client = env_ctx["client"]
    idem_token = f"HOLD-IDEM-{uuid.uuid4().hex[:8]}"
    payload = {
        "slot_id": env_ctx["slot_b"],
        "channel": "api",
        "hold_token": idem_token,
        "service_id": env_ctx["srv_prev"]["id"],
        "request_id": env_ctx["req_064_c"],
        "ttl_minutes": 15,
    }
    r1 = client.post("/api/v1/availability/holds", headers={"X-API-Key": INTERNAL_TOKEN}, json=payload)
    r2 = client.post("/api/v1/availability/holds", headers={"X-API-Key": INTERNAL_TOKEN}, json=payload)
    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r1.json()["hold_id"] == r2.json()["hold_id"]

    client.delete(f"/api/v1/availability/holds/{idem_token}", headers={"X-API-Key": INTERNAL_TOKEN})


def test_15_concurrency_last_available_slot(env_ctx):
    app = env_ctx["app"]
    client = env_ctx["client"]
    req_c1 = create_draft_via_api(client, "SYN-064", "SRV-PREV-10K", "conc1")
    req_c2 = create_draft_via_api(client, "SYN-064", "SRV-PREV-10K", "conc2")
    req_map = {1: req_c1, 2: req_c2}

    try:
        def attempt_hold(idx: int) -> int:
            with TestClient(app) as local_client:
                resp = local_client.post(
                    "/api/v1/availability/holds",
                    headers={"X-API-Key": INTERNAL_TOKEN},
                    json={
                        "slot_id": env_ctx["slot_conc"],
                        "channel": "api",
                        "hold_token": f"HOLD-CONC-{idx}-{uuid.uuid4().hex[:8]}",
                        "service_id": env_ctx["srv_prev"]["id"],
                        "request_id": req_map[idx],
                        "ttl_minutes": 10,
                    },
                )
                return resp.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(attempt_hold, [1, 2]))

        assert sorted(statuses) == [201, 409]
    finally:
        cleanup_v27_test_entities(env_ctx["sb"], [req_c1, req_c2], [])


def test_16_rejects_service_api_key_advisor_impersonation(env_ctx):
    client = env_ctx["client"]
    spoofed_actor_id = str(uuid.uuid4())
    r_service = client.post(
        "/api/v1/approvals/decision",
        headers={"X-API-Key": INTERNAL_TOKEN},
        json={
            "request_id": env_ctx["req_064_a"],
            "action": "authorize",
            "idempotency_key": f"idem-impersonate-{uuid.uuid4().hex[:8]}",
            "actor_user_id": spoofed_actor_id,
            "observations": "Intento de suplantación mediante X-API-Key",
        },
    )
    assert r_service.status_code == 403
    assert r_service.json()["error_code"] == "ADVISOR_AUTH_REQUIRED"

    r_mismatch = client.post(
        "/api/v1/approvals/decision",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
        json={
            "request_id": env_ctx["req_064_a"],
            "action": "authorize",
            "idempotency_key": f"idem-mismatch-{uuid.uuid4().hex[:8]}",
            "actor_user_id": spoofed_actor_id,
            "observations": "Intento de suplantación con JWT de otro asesor",
        },
    )
    assert r_mismatch.status_code == 403
    assert r_mismatch.json()["error_code"] == "ACTOR_MISMATCH"
