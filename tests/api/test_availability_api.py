"""Pruebas de integración reales de la API REST (/api/v1) contra Supabase local.

Cubre los 15 escenarios de la TAREA 8.7.45 usando datos 100% sintéticos y
limpieza automática al finalizar.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

# Configurar entorno antes de importar api.main
SUPABASE_URL = os.environ.get("SUPABASE_URL", "http://127.0.0.1:54321").strip()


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


def _create_temp_advisor(client: httpx.Client, dealer_id: str, suffix: str) -> tuple[str, str]:
    email = f"pytest.advisor.{suffix}.{uuid.uuid4().hex[:8]}@example.invalid"
    password = f"TempPass!{uuid.uuid4().hex[:10]}"
    create_resp = client.post(
        f"{SUPABASE_URL}/auth/v1/admin/users",
        headers=_sb_headers(),
        json={"email": email, "password": password, "email_confirm": True},
    )
    create_resp.raise_for_status()
    user_id = create_resp.json()["id"]

    prof_resp = client.post(
        f"{SUPABASE_URL}/rest/v1/advisor_profiles",
        headers=_sb_headers(),
        json={
            "user_id": user_id,
            "dealer_id": dealer_id,
            "role": "advisor",
            "display_name": f"Asesor Pytest {suffix}",
            "is_active": True,
        },
    )
    prof_resp.raise_for_status()

    tok_resp = client.post(
        f"{SUPABASE_URL}/auth/v1/token?grant_type=password",
        headers={"apikey": LOCAL_ANON_KEY, "Content-Type": "application/json"},
        json={"email": email, "password": password},
    )
    tok_resp.raise_for_status()
    return user_id, tok_resp.json()["access_token"]


@pytest.fixture(scope="module")
def env_ctx():
    app = create_app()
    tc = TestClient(app)
    sb = httpx.Client(timeout=10.0)

    # Obtener sucursales SYN-064 y SYN-065
    d064 = sb.get(f"{SUPABASE_URL}/rest/v1/dealers?code=eq.SYN-064", headers=_sb_headers()).json()[0]
    d065 = sb.get(f"{SUPABASE_URL}/rest/v1/dealers?code=eq.SYN-065", headers=_sb_headers()).json()[0]
    srv_prev = sb.get(f"{SUPABASE_URL}/rest/v1/services?code=eq.SRV-PREV-10K", headers=_sb_headers()).json()[0]

    # Crear dos asesores reales en Auth local
    user_064, jwt_064 = _create_temp_advisor(sb, d064["id"], "064")
    user_065, jwt_065 = _create_temp_advisor(sb, d065["id"], "065")

    # Crear cliente, vehículo y solicitudes sintéticas de prueba
    cust_id = str(uuid.uuid4())
    veh_id = str(uuid.uuid4())
    req_064_a = str(uuid.uuid4())
    req_064_b = str(uuid.uuid4())
    req_065_a = str(uuid.uuid4())

    sb.post(
        f"{SUPABASE_URL}/rest/v1/customers",
        headers=_sb_headers(),
        json={
            "id": cust_id,
            "first_name": "Cliente",
            "last_name": "Pytest",
            "email": f"cli.{uuid.uuid4().hex[:6]}@example.invalid",
            "phone": f"+52442{str(uuid.uuid4().int % 10000000).zfill(7)}",
        },
    ).raise_for_status()
    sb.post(
        f"{SUPABASE_URL}/rest/v1/vehicles",
        headers=_sb_headers(),
        json={"id": veh_id, "customer_id": cust_id, "make": "Mazda", "model": "Mazda3", "model_year": 2024, "plate_demo": "PYT064"},
    ).raise_for_status()

    for req_id, dealer_id, num in [
        (req_064_a, d064["id"], f"REQ-PYT-{uuid.uuid4().hex[:6]}"),
        (req_064_b, d064["id"], f"REQ-PYT-{uuid.uuid4().hex[:6]}"),
        (req_065_a, d065["id"], f"REQ-PYT-{uuid.uuid4().hex[:6]}"),
    ]:
        sb.post(
            f"{SUPABASE_URL}/rest/v1/service_requests",
            headers=_sb_headers(),
            json={
                "id": req_id,
                "request_number": num,
                "customer_id": cust_id,
                "vehicle_id": veh_id,
                "dealer_id": dealer_id,
                "service_type": "preventive",
                "status": "draft",
                "channel": "web",
            },
        ).raise_for_status()

    # Crear slots dedicados de prueba en fecha futura fija (2027-02-15 y 2027-02-16)
    slot_a = str(uuid.uuid4())
    slot_b = str(uuid.uuid4())
    slot_conc = str(uuid.uuid4())
    slot_065 = str(uuid.uuid4())

    for sid, did, start_iso, end_iso in [
        (slot_a, d064["id"], "2027-02-15T16:00:00+00:00", "2027-02-15T17:00:00+00:00"),
        (slot_b, d064["id"], "2027-02-15T17:00:00+00:00", "2027-02-15T18:00:00+00:00"),
        (slot_conc, d064["id"], "2027-02-16T16:00:00+00:00", "2027-02-16T17:00:00+00:00"),
        (slot_065, d065["id"], "2027-02-15T16:00:00+00:00", "2027-02-15T17:00:00+00:00"),
    ]:
        sb.post(
            f"{SUPABASE_URL}/rest/v1/availability_slots",
            headers=_sb_headers(),
            json={
                "id": sid,
                "dealer_id": did,
                "service_type": "preventive",
                "service_id": srv_prev["id"],
                "starts_at": start_iso,
                "ends_at": end_iso,
                "capacity": 1,
                "reserved_count": 0,
                "held_count": 0,
                "is_active": True,
            },
        ).raise_for_status()

    yield {
        "app": app,
        "client": tc,
        "sb": sb,
        "d064": d064,
        "d065": d065,
        "srv_prev": srv_prev,
        "jwt_064": jwt_064,
        "jwt_065": jwt_065,
        "req_064_a": req_064_a,
        "req_064_b": req_064_b,
        "req_065_a": req_065_a,
        "slot_a": slot_a,
        "slot_b": slot_b,
        "slot_conc": slot_conc,
        "slot_065": slot_065,
    }

    # Limpieza ordenada respetando llaves foráneas
    for req_id in (req_064_a, req_064_b, req_065_a):
        sb.delete(f"{SUPABASE_URL}/rest/v1/appointments?request_id=eq.{req_id}", headers=_sb_headers())
        sb.delete(f"{SUPABASE_URL}/rest/v1/slot_holds?request_id=eq.{req_id}", headers=_sb_headers())
        sb.delete(f"{SUPABASE_URL}/rest/v1/service_requests?id=eq.{req_id}", headers=_sb_headers())

    for sid in (slot_a, slot_b, slot_conc, slot_065):
        sb.delete(f"{SUPABASE_URL}/rest/v1/slot_holds?slot_id=eq.{sid}", headers=_sb_headers())
        sb.delete(f"{SUPABASE_URL}/rest/v1/availability_slots?id=eq.{sid}", headers=_sb_headers())

    sb.delete(f"{SUPABASE_URL}/rest/v1/vehicles?id=eq.{veh_id}", headers=_sb_headers())
    sb.delete(f"{SUPABASE_URL}/rest/v1/customers?id=eq.{cust_id}", headers=_sb_headers())
    sb.delete(f"{SUPABASE_URL}/auth/v1/admin/users/{user_064}", headers=_sb_headers())
    sb.delete(f"{SUPABASE_URL}/auth/v1/admin/users/{user_065}", headers=_sb_headers())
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
    assert "SRV-CORR-ALIN" not in codes_065  # Deshabilitado en seed para SYN-065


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
    sb = env_ctx["sb"]
    client = env_ctx["client"]
    expired_token = f"HOLD-EXP-{uuid.uuid4().hex[:8]}"

    # Insertar un hold ya vencido en el pasado usando service_role en entorno local
    past_created = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
    past_expires = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    sb.post(
        f"{SUPABASE_URL}/rest/v1/slot_holds",
        headers=_sb_headers(),
        json={
            "slot_id": env_ctx["slot_b"],
            "dealer_id": env_ctx["d064"]["id"],
            "service_id": env_ctx["srv_prev"]["id"],
            "channel": "api",
            "hold_token": expired_token,
            "status": "active",
            "created_at": past_created,
            "expires_at": past_expires,
        },
    ).raise_for_status()
    sb.patch(
        f"{SUPABASE_URL}/rest/v1/availability_slots?id=eq.{env_ctx['slot_b']}",
        headers=_sb_headers(),
        json={"held_count": 1},
    ).raise_for_status()

    # Intentar confirmar cita con el hold vencido -> debe rechazarse (409)
    resp = client.post(
        "/api/v1/appointments",
        headers={"X-API-Key": INTERNAL_TOKEN},
        json={
            "request_id": env_ctx["req_064_b"],
            "slot_id": env_ctx["slot_b"],
            "confirmation_code": f"CONF-EXP-{uuid.uuid4().hex[:6]}",
            "hold_token": expired_token,
        },
    )
    assert resp.status_code == 409

    # Ejecutar job de expiración
    import asyncio
    expired_count = asyncio.run(run_expire_holds())
    assert expired_count >= 1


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

    conf_code = f"CONF-PYT-{uuid.uuid4().hex[:6]}"
    appt_resp = client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
        json={
            "request_id": env_ctx["req_064_a"],
            "slot_id": env_ctx["slot_a"],
            "confirmation_code": conf_code,
            "service_id": env_ctx["srv_prev"]["id"],
            "hold_token": token,
        },
    )
    assert appt_resp.status_code == 201
    appt = appt_resp.json()
    assert appt["status"] == "confirmed"
    assert appt["confirmation_code"] == conf_code
    env_ctx["appt_064_id"] = appt["id"]
    env_ctx["used_hold_token"] = token

    get_resp = client.get(
        f"/api/v1/appointments/{appt['id']}",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
    )
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == appt["id"]


def test_10_reject_double_confirmation(env_ctx):
    client = env_ctx["client"]
    resp = client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
        json={
            "request_id": env_ctx["req_064_a"],
            "slot_id": env_ctx["slot_a"],
            "confirmation_code": f"CONF-DUP-{uuid.uuid4().hex[:6]}",
            "hold_token": env_ctx["used_hold_token"],
        },
    )
    assert resp.status_code == 409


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
    # Asesor SYN-065 intenta leer cita de SYN-064 -> 403
    r_get = client.get(
        f"/api/v1/appointments/{env_ctx['appt_064_id']}",
        headers={"Authorization": f"Bearer {env_ctx['jwt_065']}"},
    )
    assert r_get.status_code == 403

    # Asesor SYN-064 intenta apartar slot de SYN-065 -> 403
    r_hold = client.post(
        "/api/v1/availability/holds",
        headers={"Authorization": f"Bearer {env_ctx['jwt_064']}"},
        json={"slot_id": env_ctx["slot_065"], "channel": "web", "hold_token": f"HOLD-CROSS-{uuid.uuid4().hex[:6]}"},
    )
    assert r_hold.status_code == 403


def test_13_invalid_parameters_validation(env_ctx):
    client = env_ctx["client"]
    assert client.get("/api/v1/branches/SYN-064/availability?date_from=2027-02-20&date_to=2027-02-10").status_code == 422
    assert client.get("/api/v1/branches/SYN-064/availability?timezone=Invalid/Zone").status_code == 422
    r_ttl = client.post(
        "/api/v1/availability/holds",
        headers={"X-API-Key": INTERNAL_TOKEN},
        json={"slot_id": env_ctx["slot_b"], "channel": "api", "hold_token": "TTL-BAD", "ttl_minutes": 999},
    )
    assert r_ttl.status_code == 422


def test_14_retry_idempotency(env_ctx):
    client = env_ctx["client"]
    idem_token = f"HOLD-IDEM-{uuid.uuid4().hex[:8]}"
    payload = {
        "slot_id": env_ctx["slot_b"],
        "channel": "api",
        "hold_token": idem_token,
        "service_id": env_ctx["srv_prev"]["id"],
        "ttl_minutes": 15,
    }
    r1 = client.post("/api/v1/availability/holds", headers={"X-API-Key": INTERNAL_TOKEN}, json=payload)
    r2 = client.post("/api/v1/availability/holds", headers={"X-API-Key": INTERNAL_TOKEN}, json=payload)
    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r1.json()["hold_id"] == r2.json()["hold_id"]

    # Limpiar el hold de prueba
    client.delete(f"/api/v1/availability/holds/{idem_token}", headers={"X-API-Key": INTERNAL_TOKEN})


def test_15_concurrency_last_available_slot(env_ctx):
    app = env_ctx["app"]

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
                    "ttl_minutes": 10,
                },
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(attempt_hold, [1, 2]))

    assert sorted(statuses) == [201, 409]
