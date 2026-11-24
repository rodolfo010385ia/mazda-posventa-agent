"""Harness reproducible de concurrencia multi-sesión V2.7 contra Supabase aislado (puerto 56321).

Cubre la regresión completa de V2.6 + los escenarios obligatorios de AREA 8.7.71 (P1-01 y P1-02):
- [0] Privilegios efectivos ACL, revocación de _cancel_booking_outbox_for_holds y bloqueo PostgREST.
- [1] 5 solicitudes concurrentes por 1 unidad de capacidad (Barrier(5)).
- [2] 5 workers reclamando outbox (Barrier(5)).
- [3] 5 confirmaciones simultáneas (Barrier(5)).
- [4] Replay post-commit.
- [5] Rechazo vs confirmación (Barrier(2)) + conflicto 23505.
- [6] Liberación del hold vs confirmación (10x Barrier(2)).
- [7] P1-01: Reautorización concurrente vs liberación de hold (10x Barrier(2) + cobertura de ambos órdenes).
- [8] P1-01: Reautorización contra expiración del hold (5x Barrier(2)).
- [9] P1-01: Reautorización contra requeue (5x Barrier(2)).
- [10] P1-02 Camino A: expire_stale_slot_holds sobre pending, retry_pending, processing (lease activo)
     + worker tardío + requeue + confirmación previa intacta + idempotencia.
- [11] P1-02 Camino B: create_slot_hold detectando hold vencido con outbox processing
     + worker tardío + requeue + reautorización sin nuevo hold.
- [12] Confirmación completada antes de liberación o expiración posterior.
- [13] Recuperación de worker post-commit.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
import uuid
import httpx

API_URL = os.environ.get("SUPABASE_ISOLATED_API_URL", "http://127.0.0.1:56321").strip()
DB_CONTAINER = os.environ.get("SUPABASE_ISOLATED_DB_CONTAINER", "supabase_db_mazda-approval-v2-isolated").strip()
ISOLATED_WORKDIR = Path(os.environ.get("SUPABASE_ISOLATED_WORKDIR", "/tmp/mazda-approval-v2-supabase"))
ACTIVE_PRIVACY_VERSION = "v2.5-syn"
_PHONE_LOCK = threading.Lock()
_PHONE_SEQ = 0
_PHONE_PREFIX = f"{(uuid.uuid4().int % 900) + 100}"
_HEADERS_CACHE: dict[str, str] | None = None


def _read_key_from_env_file(env_path: Path) -> str | None:
    if not env_path.is_file():
        return None
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == "SUPABASE_SERVICE_ROLE_KEY":
            cleaned = v.strip().strip('"').strip("'")
            if cleaned:
                return cleaned
    return None


def _resolve_supabase_bin() -> str | None:
    explicit = os.environ.get("SUPABASE_BIN", "").strip()
    if explicit and Path(explicit).is_file():
        return explicit
    found = shutil.which("supabase")
    if found:
        return found
    repo_root = Path(__file__).resolve().parents[3]
    local_cli = repo_root / "node_modules" / ".bin" / "supabase"
    if local_cli.is_file():
        return str(local_cli)
    # En worktrees, node_modules/.bin/supabase vive en el repo principal (.git/commondir)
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


def resolve_service_role_key() -> str:
    """Obtiene la clave service_role del entorno local aislado sin almacenarla en Git."""
    env_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if env_key:
        return env_key

    env_file = os.environ.get("SUPABASE_ENV_FILE", "").strip()
    if env_file:
        from_file = _read_key_from_env_file(Path(env_file))
        if from_file:
            return from_file

    repo_root = Path(__file__).resolve().parents[3]
    for candidate in (repo_root / ".env.isolated.local", ISOLATED_WORKDIR / ".env.local"):
        from_file = _read_key_from_env_file(candidate)
        if from_file:
            return from_file

    supa_bin = _resolve_supabase_bin()
    if supa_bin and ISOLATED_WORKDIR.is_dir():
        proc = subprocess.run(
            [supa_bin, "--workdir", str(ISOLATED_WORKDIR), "status", "-o", "json"],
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
                if parsed.get("API_URL") != API_URL:
                    raise RuntimeError(
                        f"Aislamiento inválido: status reporta API_URL={parsed.get('API_URL')!r}, esperado {API_URL!r}"
                    )
                key = str(parsed.get("SERVICE_ROLE_KEY", "")).strip()
                if key:
                    return key

    raise RuntimeError(
        "Falta SUPABASE_SERVICE_ROLE_KEY. Configúrala en variable de entorno, en SUPABASE_ENV_FILE "
        "o asegúrate de que el stack aislado esté activo (`supabase --workdir /tmp/mazda-approval-v2-supabase status`)."
    )


def get_headers() -> dict[str, str]:
    global _HEADERS_CACHE
    if _HEADERS_CACHE is None:
        key = resolve_service_role_key()
        _HEADERS_CACHE = {
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
    return _HEADERS_CACHE


def next_synthetic_phone() -> str:
    """Genera un teléfono E.164 sintético numérico único (+52 442 XXX XXXX)."""
    global _PHONE_SEQ
    with _PHONE_LOCK:
        _PHONE_SEQ += 1
        seq = _PHONE_SEQ
    return f"+52442{_PHONE_PREFIX}{seq:04d}"


def db_sql(query: str) -> str:
    proc = subprocess.run(
        ["docker", "exec", DB_CONTAINER, "psql", "-U", "postgres", "-d", "postgres", "-tAc", query],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def rest_post(path: str, payload: dict) -> tuple[int, object]:
    with httpx.Client(timeout=15.0) as client:
        resp = client.post(f"{API_URL}{path}", headers=get_headers(), json=payload)
        try:
            body = resp.json()
        except Exception:
            body = resp.text
        return resp.status_code, body


def rest_patch(path: str, payload: dict) -> tuple[int, object]:
    with httpx.Client(timeout=15.0) as client:
        resp = client.patch(f"{API_URL}{path}", headers=get_headers(), json=payload)
        try:
            body = resp.json()
        except Exception:
            body = resp.text
        return resp.status_code, body


def assert_no_deadlock(results: list[tuple], label: str) -> None:
    for item in results:
        raw = json.dumps(item, default=str)
        assert "40P01" not in raw and "deadlock" not in raw.lower(), f"Deadlock en {label}: {raw}"


def create_slot(
    dealer_id: str,
    service_id: str,
    starts_at: datetime,
    slot_ids: list[str],
    capacity: int = 1,
) -> str:
    sid = str(uuid.uuid4())
    slot_ids.append(sid)
    s_at = starts_at.isoformat()
    e_at = (starts_at + timedelta(hours=1)).isoformat()
    db_sql(
        f"INSERT INTO public.availability_slots (id, dealer_id, service_type, service_id, starts_at, ends_at, capacity, reserved_count, held_count, is_active) "
        f"VALUES ('{sid}', '{dealer_id}', 'preventive', '{service_id}', '{s_at}', '{e_at}', {capacity}, 0, 0, true);"
    )
    return sid


def create_draft_with_hold(
    service_id: str,
    slot_id: str,
    run_id: str,
    suffix: str,
    created_requests: list[str],
    created_customers: list[str],
    created_vehicles: list[str],
) -> tuple[str, str]:
    hold_token = f"V27-{suffix}-HOLD-{run_id}"
    st, draft = rest_post(
        "/rest/v1/rpc/create_draft_service_request",
        {
            "p_payload": {
                "idempotency_key": f"idem-v27-{suffix}-{run_id}",
                "correlation_id": f"corr-v27-{suffix}-{run_id}",
                "dealer_code": "SYN-064",
                "service_code": "SRV-PREV-10K",
                "channel": "web",
                "privacy_notice_accepted": True,
                "privacy_notice_version": ACTIVE_PRIVACY_VERSION,
                "customer": {"first_name": f"V27{suffix}", "phone": next_synthetic_phone()},
                "vehicle": {"model": "CX-30", "model_year": 2024, "odometer_km": 10000},
            }
        },
    )
    assert st == 200 and draft["ok"], f"Error draft {suffix}: {st} {draft}"
    req_id = draft["request_id"]
    created_requests.append(req_id)
    row_ids = db_sql(f"SELECT customer_id || '|' || vehicle_id FROM public.service_requests WHERE id = '{req_id}';")
    c_id, v_id = row_ids.split("|")
    created_customers.append(c_id)
    created_vehicles.append(v_id)

    st_h, body_h = rest_post(
        "/rest/v1/rpc/create_slot_hold",
        {
            "p_slot_id": slot_id,
            "p_channel": "web",
            "p_hold_token": hold_token,
            "p_service_id": service_id,
            "p_request_id": req_id,
            "p_ttl_minutes": 15,
        },
    )
    assert st_h == 200, f"Error hold {suffix}: {st_h} {body_h}"
    return req_id, hold_token


def run_reauth_vs_release_case(
    rep_label: str,
    dealer_id: str,
    service_id: str,
    advisor_uid: str,
    base_dt: datetime,
    slot_offset_hours: int,
    run_id: str,
    slot_ids: list[str],
    created_requests: list[str],
    created_customers: list[str],
    created_vehicles: list[str],
    release_delay_s: float = 0.0,
    reauth_delay_s: float = 0.0,
) -> str:
    slot_id = create_slot(dealer_id, service_id, base_dt + timedelta(hours=slot_offset_hours), slot_ids)
    req_id, hold_token = create_draft_with_hold(
        service_id, slot_id, run_id, f"S7R-{rep_label}", created_requests, created_customers, created_vehicles
    )
    st_a, dec_a = rest_post(
        "/rest/v1/rpc/process_advisor_decision",
        {
            "p_payload": {
                "request_id": req_id,
                "actor_user_id": advisor_uid,
                "action": "authorize",
                "observations": f"Auth {rep_label}",
                "idempotency_key": f"idem-v27-s7-{rep_label}-a1-{run_id}",
            }
        },
    )
    assert st_a == 200 and dec_a["ok"], f"Error auth inicial {rep_label}: {st_a} {dec_a}"
    ev1_id = dec_a["data"]["decision_event_id"]
    out1_id = dec_a["data"]["outbox_event_id"]

    # Expirar valid_until de E1 mientras el hold sigue activo (permite reautorización)
    db_sql(f"UPDATE public.approval_events SET valid_until = now() - interval '2 minutes' WHERE id = '{ev1_id}';")

    b = threading.Barrier(2)

    def do_release() -> tuple[str, int, object]:
        b.wait()
        if release_delay_s > 0:
            time.sleep(release_delay_s)
        return ("release", *rest_post("/rest/v1/rpc/release_slot_hold", {"p_hold_token": hold_token}))

    def do_reauth() -> tuple[str, int, object]:
        b.wait()
        if reauth_delay_s > 0:
            time.sleep(reauth_delay_s)
        return (
            "reauthorize",
            *rest_post(
                "/rest/v1/rpc/process_advisor_decision",
                {
                    "p_payload": {
                        "request_id": req_id,
                        "actor_user_id": advisor_uid,
                        "action": "authorize",
                        "observations": f"Reauth {rep_label}",
                        "idempotency_key": f"idem-v27-s7-{rep_label}-a2-{run_id}",
                    }
                },
            ),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_rel = pool.submit(do_release)
        f_rea = pool.submit(do_reauth)
        res = [f_rel.result(), f_rea.result()]

    assert_no_deadlock(res, f"ReauthVsRelease-{rep_label}")

    rel_res = res[0]
    rea_res = res[1]

    hold_st = db_sql(f"SELECT status FROM public.slot_holds WHERE hold_token = '{hold_token}';")
    slot_cnts = db_sql(f"SELECT held_count || '|' || reserved_count FROM public.availability_slots WHERE id = '{slot_id}';")
    req_st = db_sql(f"SELECT status FROM public.service_requests WHERE id = '{req_id}';")
    appt_cnt = int(db_sql(f"SELECT count(*) FROM public.appointments WHERE request_id = '{req_id}';"))
    auth_cnt = int(db_sql(f"SELECT count(*) FROM public.approval_events WHERE request_id = '{req_id}' AND action = 'authorize';"))
    active_outbox = int(
        db_sql(
            f"SELECT count(*) FROM public.booking_continuation_outbox "
            f"WHERE request_id = '{req_id}' AND status IN ('pending', 'retry_pending', 'processing');"
        )
    )
    out1_state = db_sql(
        f"SELECT status || '|' || coalesce(claim_token::text, 'NULL') || '|' || coalesce(last_error_code, '') "
        f"FROM public.booking_continuation_outbox WHERE id = '{out1_id}';"
    )

    assert hold_st == "released", f"Hold debe quedar released en {rep_label}: {hold_st}"
    assert slot_cnts == "0|0", f"Slot debe quedar 0|0 en {rep_label}: {slot_cnts}"
    assert req_st == "pending_approval", f"Request inesperado en {rep_label}: {req_st}"
    assert appt_cnt == 0, f"Citas deben ser 0 en {rep_label}: {appt_cnt}"
    assert active_outbox == 0, f"No debe quedar outbox activa tras liberar hold en {rep_label}: {active_outbox}"
    assert rel_res[1] == 200 and rel_res[2] is True, f"Release falló en {rep_label}: {rel_res}"

    if rea_res[1] == 409:
        # Release ganó lock sobre slot_holds primero -> reauthorize rechazado sin mutar E1 ni crear E2/O2
        assert auth_cnt == 1, f"No debe crearse segunda autorización si release ganó primero: {auth_cnt}"
        assert out1_state == "cancelled|NULL|HOLD_RELEASED", f"O1 inesperado en release-first: {out1_state}"
        assert isinstance(rea_res[2], dict) and rea_res[2]["error"]["code"] == "HOLD_REQUIRED_OR_EXPIRED"
        return "A:release_first"
    else:
        # Reauthorize ganó lock sobre slot_holds primero -> creó E2/O2 y luego release canceló O2 con HOLD_RELEASED
        assert rea_res[1] == 200 and rea_res[2]["ok"], f"Reauthorize inesperado en {rep_label}: {rea_res}"
        assert auth_cnt == 2, f"Debe haber 2 autorizaciones en reauth-first: {auth_cnt}"
        out2_id = rea_res[2]["data"]["outbox_event_id"]
        out2_state = db_sql(
            f"SELECT status || '|' || coalesce(claim_token::text, 'NULL') || '|' || coalesce(last_error_code, '') "
            f"FROM public.booking_continuation_outbox WHERE id = '{out2_id}';"
        )
        assert out1_state.startswith("cancelled|NULL|"), f"O1 no quedó cancelada: {out1_state}"
        assert out2_state == "cancelled|NULL|HOLD_RELEASED", f"O2 debe quedar cancelada por release posterior: {out2_state}"
        return "B:reauth_first"


def main() -> None:
    run_id = str(uuid.uuid4())
    print(f"[INFO] Iniciando harness de concurrencia V2.7 (run_id={run_id})")

    created_advisors: list[str] = []
    slot_ids: list[str] = []
    created_requests: list[str] = []
    created_customers: list[str] = []
    created_vehicles: list[str] = []

    try:
        dealer_id = db_sql("SELECT id FROM public.dealers WHERE code = 'SYN-064';")
        service_id = db_sql("SELECT id FROM public.services WHERE code = 'SRV-PREV-10K';")
        advisor_uid = str(uuid.uuid4())
        created_advisors.append(advisor_uid)

        db_sql(
            f"INSERT INTO auth.users (id, email, aud, role, created_at, updated_at) "
            f"VALUES ('{advisor_uid}', 'conc27-{run_id}@synthetic.local', 'authenticated', 'authenticated', now(), now()); "
            f"INSERT INTO public.advisor_profiles (user_id, dealer_id, display_name, role, is_active) "
            f"VALUES ('{advisor_uid}', '{dealer_id}', 'Asesor V27 {run_id[:8]}', 'advisor', true);"
        )

        day_offset = 200 + (int(run_id[:4], 16) % 120)
        base_dt = (datetime.now(timezone.utc) + timedelta(days=day_offset)).replace(hour=8, minute=0, second=0, microsecond=0)
        slot_cursor = 0

        def next_slot(capacity: int = 1) -> str:
            nonlocal slot_cursor
            sid = create_slot(dealer_id, service_id, base_dt + timedelta(hours=slot_cursor), slot_ids, capacity=capacity)
            slot_cursor += 1
            return sid

        # [0] Privilegios efectivos ACL, helper interno revocado y bloqueo PostgREST
        bad_acl = int(
            db_sql(
                "SELECT count(*) FROM information_schema.role_table_grants "
                "WHERE table_schema = 'public' AND grantee IN ('service_role', 'authenticated', 'anon', 'PUBLIC') "
                "AND table_name IN ('appointments','service_requests','booking_continuation_outbox','approval_events','slot_holds','availability_slots','customers','vehicles','vehicle_customer_relationships','privacy_notice_versions') "
                "AND (privilege_type IN ('INSERT','UPDATE','DELETE','TRUNCATE','TRIGGER','REFERENCES') OR grantee = 'PUBLIC');"
            )
        )
        assert bad_acl == 0, f"ACL prohibido detectado en BD: {bad_acl}"
        helper_exec = db_sql(
            "SELECT (has_function_privilege('public','public._cancel_booking_outbox_for_holds(uuid[], text, text)','EXECUTE') "
            "OR has_function_privilege('anon','public._cancel_booking_outbox_for_holds(uuid[], text, text)','EXECUTE') "
            "OR has_function_privilege('authenticated','public._cancel_booking_outbox_for_holds(uuid[], text, text)','EXECUTE') "
            "OR has_function_privilege('service_role','public._cancel_booking_outbox_for_holds(uuid[], text, text)','EXECUTE'))::text;"
        )
        assert helper_exec == "false", f"Helper interno expuesto: {helper_exec}"
        s0_slot = next_slot()
        st_p0_ins, body_p0_ins = rest_post("/rest/v1/appointments", {"id": str(uuid.uuid4()), "request_id": str(uuid.uuid4()), "slot_id": s0_slot, "status": "confirmed", "confirmation_code": f"BYP-{run_id[:8]}"})
        st_p0_upd, body_p0_upd = rest_patch("/rest/v1/service_requests?status=eq.draft", {"status": "confirmed"})
        st_v_ins, body_v_ins = rest_post("/rest/v1/vehicles", {"customer_id": str(uuid.uuid4()), "make": "Mazda", "model": "Mazda3", "model_year": 2024})
        assert st_p0_ins in (401, 403) and "42501" in str(body_p0_ins)
        assert st_p0_upd in (401, 403) and "42501" in str(body_p0_upd)
        assert st_v_ins in (401, 403) and "42501" in str(body_v_ins)
        print("[0] PASS ACL=0 prohibidos, helper interno privado y PostgREST=403/42501")

        # [1] 5 solicitudes concurrentes por 1 unidad de capacidad (Barrier(5))
        s1_slot = next_slot()
        reqs_1 = []
        for i in range(5):
            st, d = rest_post(
                "/rest/v1/rpc/create_draft_service_request",
                {
                    "p_payload": {
                        "idempotency_key": f"idem-v27-s1-{i}-{run_id}",
                        "correlation_id": f"corr-v27-s1-{i}-{run_id}",
                        "dealer_code": "SYN-064",
                        "service_code": "SRV-PREV-10K",
                        "channel": "web",
                        "privacy_notice_accepted": True,
                        "privacy_notice_version": ACTIVE_PRIVACY_VERSION,
                        "customer": {"first_name": f"V27Cap{i}", "phone": next_synthetic_phone()},
                        "vehicle": {"model": "Mazda2", "model_year": 2024, "odometer_km": 5000},
                    }
                },
            )
            assert st == 200 and d["ok"]
            rid = d["request_id"]
            reqs_1.append(rid)
            created_requests.append(rid)
            c_id, v_id = db_sql(f"SELECT customer_id || '|' || vehicle_id FROM public.service_requests WHERE id = '{rid}';").split("|")
            created_customers.append(c_id)
            created_vehicles.append(v_id)

        b1 = threading.Barrier(5)
        with ThreadPoolExecutor(max_workers=5) as pool:
            res_1 = list(pool.map(lambda i: (b1.wait(), rest_post("/rest/v1/rpc/create_slot_hold", {"p_slot_id": s1_slot, "p_channel": "web", "p_hold_token": f"V27-S1-{run_id}-{i}", "p_service_id": service_id, "p_request_id": reqs_1[i], "p_ttl_minutes": 15}))[1], range(5)))
        assert_no_deadlock(res_1, "S1")
        assert sum(1 for r in res_1 if r[0] == 200) == 1
        assert db_sql(f"SELECT held_count || '|' || reserved_count FROM public.availability_slots WHERE id = '{s1_slot}';") == "1|0"
        print("[1] PASS 5 solicitudes concurrentes por 1 unidad: ok=1, slot=1|0, deadlocks=0")

        # [2] 5 workers reclamando outbox + [3] 5 confirmaciones simultáneas + [4] Replay post-commit
        s2_slot = next_slot()
        req_2_id, hold_2 = create_draft_with_hold(service_id, s2_slot, run_id, "S2", created_requests, created_customers, created_vehicles)
        _, dec_2 = rest_post("/rest/v1/rpc/process_advisor_decision", {"p_payload": {"request_id": req_2_id, "actor_user_id": advisor_uid, "action": "authorize", "observations": "Auth S2", "idempotency_key": f"idem-v27-s2-auth-{run_id}"}})
        ev_2_id = dec_2["data"]["decision_event_id"]

        b2 = threading.Barrier(5)
        with ThreadPoolExecutor(max_workers=5) as pool:
            res_2 = list(pool.map(lambda _: (b2.wait(), rest_post("/rest/v1/rpc/claim_booking_continuation", {"p_limit": 5, "p_lease_seconds": 60}))[1], range(5)))
        assert_no_deadlock(res_2, "S2")
        claimed_2 = [row for _, body in res_2 if isinstance(body, list) for row in body if row.get("request_id") == req_2_id]
        assert len(claimed_2) == 1 and claimed_2[0]["attempt_count"] == 1
        outbox_2_id, claim_token_2 = claimed_2[0]["id"], claimed_2[0]["claim_token"]
        print("[2] PASS 5 workers reclamando outbox (Barrier): 1 claim, attempt_count=1")

        b3 = threading.Barrier(5)
        with ThreadPoolExecutor(max_workers=5) as pool:
            res_3 = list(pool.map(lambda _: (b3.wait(), rest_post("/rest/v1/rpc/confirm_appointment_from_slot", {"p_request_id": req_2_id, "p_approval_event_id": ev_2_id, "p_hold_token": hold_2, "p_idempotency_key": f"booking-continuation:{ev_2_id}"}))[1], range(5)))
        assert_no_deadlock(res_3, "S3")
        assert sum(1 for r in res_3 if r[0] == 200 and r[1].get("idempotent_replay") is False) == 1
        assert sum(1 for r in res_3 if r[0] == 200 and r[1].get("idempotent_replay") is True) == 4
        appt_2_id = db_sql(f"SELECT id FROM public.appointments WHERE request_id = '{req_2_id}';")
        st_rec2, body_rec2 = rest_post("/rest/v1/rpc/record_booking_continuation_result", {"p_outbox_id": outbox_2_id, "p_success": True, "p_appointment_id": appt_2_id, "p_claim_token": claim_token_2})
        assert st_rec2 == 200 and body_rec2["status"] == "processed"
        print("[3] PASS 5 confirmaciones simultáneas (Barrier): 1 nueva + 4 replays, citas=1, deadlocks=0")

        st_rep, body_rep = rest_post("/rest/v1/rpc/confirm_appointment_from_slot", {"p_request_id": req_2_id, "p_approval_event_id": ev_2_id, "p_hold_token": hold_2, "p_idempotency_key": f"booking-continuation:{ev_2_id}"})
        assert st_rep == 200 and body_rep["idempotent_replay"] is True and body_rep["appointment_id"] == appt_2_id
        print("[4] PASS Replay post-commit: replay=True, cita conservada")

        # [5] Rechazo vs confirmación (Barrier(2)) + conflicto 23505
        s5_slot = next_slot()
        req_5_id, hold_5 = create_draft_with_hold(service_id, s5_slot, run_id, "S5", created_requests, created_customers, created_vehicles)
        _, dec_5 = rest_post("/rest/v1/rpc/process_advisor_decision", {"p_payload": {"request_id": req_5_id, "actor_user_id": advisor_uid, "action": "authorize", "observations": "Auth S5", "idempotency_key": f"idem-v27-s5-auth-{run_id}"}})
        ev_5_id = dec_5["data"]["decision_event_id"]
        st_conf_bad, body_conf_bad = rest_post("/rest/v1/rpc/confirm_appointment_from_slot", {"p_request_id": req_5_id, "p_approval_event_id": ev_5_id, "p_hold_token": hold_5, "p_idempotency_key": f"booking-continuation:{ev_2_id}"})
        assert st_conf_bad != 200 and "23505" in str(body_conf_bad)
        b5 = threading.Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            f5_rej = pool.submit(lambda: (b5.wait(), ("reject", *rest_post("/rest/v1/rpc/process_advisor_decision", {"p_payload": {"request_id": req_5_id, "actor_user_id": advisor_uid, "action": "reject", "observations": "Rechazo S5", "idempotency_key": f"idem-v27-s5-rej-{run_id}"}})))[1])
            f5_cnf = pool.submit(lambda: (b5.wait(), ("confirm", *rest_post("/rest/v1/rpc/confirm_appointment_from_slot", {"p_request_id": req_5_id, "p_approval_event_id": ev_5_id, "p_hold_token": hold_5, "p_idempotency_key": f"idem-v27-s5-cnf-{run_id}"})))[1])
            res_5 = [f5_rej.result(), f5_cnf.result()]
        assert_no_deadlock(res_5, "S5")
        st_s5_db = db_sql(f"SELECT status FROM public.service_requests WHERE id = '{req_5_id}';")
        cnt_s5_ap = int(db_sql(f"SELECT count(*) FROM public.appointments WHERE request_id = '{req_5_id}';"))
        assert (st_s5_db == "confirmed" and cnt_s5_ap == 1) or (st_s5_db == "rejected" and cnt_s5_ap == 0)
        print(f"[5] PASS Rechazo vs confirmación (Barrier): request={st_s5_db}, citas={cnt_s5_ap}, conflicto_23505=OK, deadlocks=0")

        # [6] Liberación del hold vs confirmación (10x Barrier(2))
        s6_outcomes = []
        for rep in range(10):
            slot_rep_id = next_slot()
            req_6_id, hold_6 = create_draft_with_hold(service_id, slot_rep_id, run_id, f"S6R{rep}", created_requests, created_customers, created_vehicles)
            _, dec_6 = rest_post("/rest/v1/rpc/process_advisor_decision", {"p_payload": {"request_id": req_6_id, "actor_user_id": advisor_uid, "action": "authorize", "observations": f"Auth S6 {rep}", "idempotency_key": f"idem-v27-s6-{rep}-auth-{run_id}"}})
            ev_6_id = dec_6["data"]["decision_event_id"]
            b6 = threading.Barrier(2)
            with ThreadPoolExecutor(max_workers=2) as pool:
                f6_rel = pool.submit(lambda h=hold_6: (b6.wait(), ("release", *rest_post("/rest/v1/rpc/release_slot_hold", {"p_hold_token": h})))[1])
                f6_cnf = pool.submit(lambda r=req_6_id, e=ev_6_id, h=hold_6, idx=rep: (b6.wait(), ("confirm", *rest_post("/rest/v1/rpc/confirm_appointment_from_slot", {"p_request_id": r, "p_approval_event_id": e, "p_hold_token": h, "p_idempotency_key": f"idem-v27-s6-{idx}-cnf-{run_id}"})))[1])
                res_6 = [f6_rel.result(), f6_cnf.result()]
            assert_no_deadlock(res_6, f"S6-{rep}")

            hold_st = db_sql(f"SELECT status FROM public.slot_holds WHERE hold_token = '{hold_6}';")
            appt_cnt = int(db_sql(f"SELECT count(*) FROM public.appointments WHERE request_id = '{req_6_id}';"))
            req_st = db_sql(f"SELECT status FROM public.service_requests WHERE id = '{req_6_id}';")
            slot_cnts = db_sql(f"SELECT held_count || '|' || reserved_count FROM public.availability_slots WHERE id = '{slot_rep_id}';")
            consumed_flag = db_sql(f"SELECT (consumed_at IS NOT NULL)::text FROM public.approval_events WHERE id = '{ev_6_id}';")
            outbox_st = db_sql(f"SELECT status FROM public.booking_continuation_outbox WHERE approval_event_id = '{ev_6_id}';")

            state_a = (
                hold_st == "released" and appt_cnt == 0 and req_st == "pending_approval"
                and slot_cnts == "0|0" and consumed_flag == "false" and outbox_st == "cancelled"
                and res_6[0][1] == 200 and res_6[0][2] is True and res_6[1][1] != 200
            )
            state_b = (
                hold_st == "converted" and appt_cnt == 1 and req_st == "confirmed"
                and slot_cnts == "0|1" and consumed_flag == "true" and outbox_st in ("pending", "processing", "processed")
                and res_6[0][1] == 200 and res_6[0][2] is False and res_6[1][1] == 200
            )
            assert state_a or state_b, f"Estado incoherente en S6-{rep}: {hold_st}, {appt_cnt}, {req_st}, {slot_cnts}, {outbox_st}, {res_6}"
            s6_outcomes.append("A:release" if state_a else "B:confirm")
        print(f"[6] PASS Liberación vs confirmación (10x Barrier): {s6_outcomes}, deadlocks=0")

        # [7] P1-01: Reautorización concurrente vs liberación de hold (10x Barrier(2) + ambos órdenes garantizados)
        s7_outcomes = []
        for rep in range(10):
            outcome = run_reauth_vs_release_case(
                f"B{rep}", dealer_id, service_id, advisor_uid, base_dt, slot_cursor, run_id,
                slot_ids, created_requests, created_customers, created_vehicles
            )
            slot_cursor += 1
            s7_outcomes.append(outcome)
        # Asegurar cobertura explícita de ambos órdenes si el barrier puro solo produjo uno
        if "A:release_first" not in s7_outcomes:
            s7_outcomes.append(
                run_reauth_vs_release_case(
                    "ForceA", dealer_id, service_id, advisor_uid, base_dt, slot_cursor, run_id,
                    slot_ids, created_requests, created_customers, created_vehicles, reauth_delay_s=0.02
                )
            )
            slot_cursor += 1
        if "B:reauth_first" not in s7_outcomes:
            s7_outcomes.append(
                run_reauth_vs_release_case(
                    "ForceB", dealer_id, service_id, advisor_uid, base_dt, slot_cursor, run_id,
                    slot_ids, created_requests, created_customers, created_vehicles, release_delay_s=0.02
                )
            )
            slot_cursor += 1
        assert "A:release_first" in s7_outcomes and "B:reauth_first" in s7_outcomes
        print(f"[7] PASS P1-01 Reautorización vs liberación ({len(s7_outcomes)} carreras): {s7_outcomes}, deadlocks=0")

        # [8] P1-01: Reautorización contra expiración del hold (5x Barrier(2))
        s8_outcomes = []
        for rep in range(5):
            s8_slot = next_slot()
            req_8_id, hold_8 = create_draft_with_hold(service_id, s8_slot, run_id, f"S8R{rep}", created_requests, created_customers, created_vehicles)
            _, dec_8 = rest_post("/rest/v1/rpc/process_advisor_decision", {"p_payload": {"request_id": req_8_id, "actor_user_id": advisor_uid, "action": "authorize", "observations": f"Auth S8 {rep}", "idempotency_key": f"idem-v27-s8-{rep}-a1-{run_id}"}})
            ev_8_id, out_8_id = dec_8["data"]["decision_event_id"], dec_8["data"]["outbox_event_id"]
            db_sql(f"UPDATE public.approval_events SET valid_until = now() - interval '2 minutes' WHERE id = '{ev_8_id}';")
            db_sql(f"UPDATE public.slot_holds SET created_at = now() - interval '20 minutes', expires_at = now() - interval '1 second' WHERE hold_token = '{hold_8}';")
            b8 = threading.Barrier(2)
            with ThreadPoolExecutor(max_workers=2) as pool:
                f8_exp = pool.submit(lambda: (b8.wait(), ("expire", *rest_post("/rest/v1/rpc/expire_stale_slot_holds", {})))[1])
                f8_rea = pool.submit(lambda r=req_8_id, idx=rep: (b8.wait(), ("reauthorize", *rest_post("/rest/v1/rpc/process_advisor_decision", {"p_payload": {"request_id": r, "actor_user_id": advisor_uid, "action": "authorize", "observations": f"Reauth S8 {idx}", "idempotency_key": f"idem-v27-s8-{idx}-a2-{run_id}"}})))[1])
                res_8 = [f8_exp.result(), f8_rea.result()]
            assert_no_deadlock(res_8, f"S8-{rep}")
            assert res_8[1][1] == 409 and res_8[1][2]["error"]["code"] == "HOLD_REQUIRED_OR_EXPIRED"
            assert db_sql(f"SELECT status FROM public.slot_holds WHERE hold_token = '{hold_8}';") == "expired"
            assert db_sql(f"SELECT held_count || '|' || reserved_count FROM public.availability_slots WHERE id = '{s8_slot}';") == "0|0"
            assert db_sql(f"SELECT status || '|' || coalesce(last_error_code, '') FROM public.booking_continuation_outbox WHERE id = '{out_8_id}';") == "cancelled|HOLD_EXPIRED"
            assert db_sql(f"SELECT count(*) FROM public.appointments WHERE request_id = '{req_8_id}';") == "0"
            s8_outcomes.append("rejected+expired+cancelled")
        print(f"[8] PASS P1-01 Reautorización vs expiración (5x Barrier): {len(s8_outcomes)}/5 consistentes, deadlocks=0")

        # [9] P1-01: Reautorización contra requeue (5x Barrier(2))
        s9_outcomes = []
        for rep in range(5):
            s9_slot = next_slot()
            req_9_id, _ = create_draft_with_hold(service_id, s9_slot, run_id, f"S9R{rep}", created_requests, created_customers, created_vehicles)
            _, dec_9 = rest_post("/rest/v1/rpc/process_advisor_decision", {"p_payload": {"request_id": req_9_id, "actor_user_id": advisor_uid, "action": "authorize", "observations": f"Auth S9 {rep}", "idempotency_key": f"idem-v27-s9-{rep}-a1-{run_id}"}})
            ev_9_id, out_9_id = dec_9["data"]["decision_event_id"], dec_9["data"]["outbox_event_id"]
            db_sql(f"UPDATE public.approval_events SET valid_until = now() - interval '2 minutes' WHERE id = '{ev_9_id}';")
            db_sql(f"UPDATE public.booking_continuation_outbox SET status = 'failed', attempt_count = 6 WHERE id = '{out_9_id}';")
            b9 = threading.Barrier(2)
            with ThreadPoolExecutor(max_workers=2) as pool:
                f9_req = pool.submit(lambda oid=out_9_id: (b9.wait(), ("requeue", *rest_post("/rest/v1/rpc/requeue_failed_booking_continuation", {"p_outbox_id": oid})))[1])
                f9_rea = pool.submit(lambda r=req_9_id, idx=rep: (b9.wait(), ("reauthorize", *rest_post("/rest/v1/rpc/process_advisor_decision", {"p_payload": {"request_id": r, "actor_user_id": advisor_uid, "action": "authorize", "observations": f"Reauth S9 {idx}", "idempotency_key": f"idem-v27-s9-{idx}-a2-{run_id}"}})))[1])
                res_9 = [f9_req.result(), f9_rea.result()]
            assert_no_deadlock(res_9, f"S9-{rep}")
            assert res_9[0][1] != 200 and res_9[1][1] == 200
            assert db_sql(f"SELECT count(*) FROM public.approval_events WHERE request_id = '{req_9_id}' AND action = 'authorize' AND superseded_at IS NULL;") == "1"
            assert db_sql(f"SELECT status FROM public.booking_continuation_outbox WHERE id = '{out_9_id}';") == "cancelled"
            s9_outcomes.append((res_9[0][1], res_9[1][1]))
        print(f"[9] PASS P1-01 Reautorización vs requeue (5x Barrier): {s9_outcomes}, deadlocks=0")

        # [10] P1-02 Camino A: expire_stale_slot_holds sobre pending, retry_pending, processing + worker tardío + requeue
        s10_p_slot, s10_r_slot, s10_w_slot, s10_ok_slot = next_slot(), next_slot(), next_slot(), next_slot()
        req_p, hold_p = create_draft_with_hold(service_id, s10_p_slot, run_id, "S10P", created_requests, created_customers, created_vehicles)
        req_r, hold_r = create_draft_with_hold(service_id, s10_r_slot, run_id, "S10R", created_requests, created_customers, created_vehicles)
        req_w, hold_w = create_draft_with_hold(service_id, s10_w_slot, run_id, "S10W", created_requests, created_customers, created_vehicles)
        req_ok, hold_ok = create_draft_with_hold(service_id, s10_ok_slot, run_id, "S10OK", created_requests, created_customers, created_vehicles)

        _, dec_p = rest_post("/rest/v1/rpc/process_advisor_decision", {"p_payload": {"request_id": req_p, "actor_user_id": advisor_uid, "action": "authorize", "observations": "P", "idempotency_key": f"idem-v27-s10-p-{run_id}"}})
        _, dec_r = rest_post("/rest/v1/rpc/process_advisor_decision", {"p_payload": {"request_id": req_r, "actor_user_id": advisor_uid, "action": "authorize", "observations": "R", "idempotency_key": f"idem-v27-s10-r-{run_id}"}})
        _, dec_w = rest_post("/rest/v1/rpc/process_advisor_decision", {"p_payload": {"request_id": req_w, "actor_user_id": advisor_uid, "action": "authorize", "observations": "W", "idempotency_key": f"idem-v27-s10-w-{run_id}"}})
        _, dec_ok = rest_post("/rest/v1/rpc/process_advisor_decision", {"p_payload": {"request_id": req_ok, "actor_user_id": advisor_uid, "action": "authorize", "observations": "OK", "idempotency_key": f"idem-v27-s10-ok-{run_id}"}})

        out_p = dec_p["data"]["outbox_event_id"]
        out_r = dec_r["data"]["outbox_event_id"]
        ev_w, out_w = dec_w["data"]["decision_event_id"], dec_w["data"]["outbox_event_id"]
        ev_ok, out_ok = dec_ok["data"]["decision_event_id"], dec_ok["data"]["outbox_event_id"]

        # Claim para ok -> confirm -> processed
        _, cl_all = rest_post("/rest/v1/rpc/claim_booking_continuation", {"p_limit": 50, "p_lease_seconds": 60})
        cl_by_id = {row["id"]: row["claim_token"] for row in cl_all}
        st_c_ok, body_c_ok = rest_post("/rest/v1/rpc/confirm_appointment_from_slot", {"p_request_id": req_ok, "p_approval_event_id": ev_ok, "p_hold_token": hold_ok, "p_idempotency_key": f"idem-v27-s10-cok-{run_id}"})
        assert st_c_ok == 200
        rest_post("/rest/v1/rpc/record_booking_continuation_result", {"p_outbox_id": out_ok, "p_success": True, "p_appointment_id": body_c_ok["appointment_id"], "p_claim_token": cl_by_id[out_ok]})

        # Poner out_r en retry_pending y volver a liberar out_p a pending (dejando out_w en processing con lease activo)
        rest_post("/rest/v1/rpc/record_booking_continuation_result", {"p_outbox_id": out_r, "p_success": False, "p_error_code": "UPSTREAM_503", "p_error_message": "t", "p_claim_token": cl_by_id[out_r]})
        db_sql(f"UPDATE public.booking_continuation_outbox SET status = 'pending', claim_token = NULL, processing_expires_at = NULL, attempt_count = 0 WHERE id = '{out_p}';")
        old_w_token = cl_by_id[out_w]

        # Expirar los 3 holds (p, r, w) y simular timestamp vencido también sobre hold_ok (ya converted)
        for htok in (hold_p, hold_r, hold_w, hold_ok):
            db_sql(f"UPDATE public.slot_holds SET created_at = now() - interval '30 minutes', expires_at = now() - interval '2 minutes' WHERE hold_token = '{htok}';")

        st_exp1, cnt_exp1 = rest_post("/rest/v1/rpc/expire_stale_slot_holds", {})
        assert st_exp1 == 200 and cnt_exp1 == 3, f"Se esperaban 3 holds expirados: {st_exp1} {cnt_exp1}"
        st_exp2, cnt_exp2 = rest_post("/rest/v1/rpc/expire_stale_slot_holds", {})
        assert st_exp2 == 200 and cnt_exp2 == 0, f"Segunda expiración debía ser 0: {st_exp2} {cnt_exp2}"

        for oid in (out_p, out_r, out_w):
            st_o = db_sql(f"SELECT status || '|' || coalesce(claim_token::text,'NULL') || '|' || coalesce(processing_expires_at::text,'NULL') || '|' || coalesce(last_error_code,'') FROM public.booking_continuation_outbox WHERE id = '{oid}';")
            assert st_o == "cancelled|NULL|NULL|HOLD_EXPIRED", f"Outbox {oid} inesperado: {st_o}"

        assert db_sql(f"SELECT status FROM public.booking_continuation_outbox WHERE id = '{out_ok}';") == "processed"

        # Worker tardío y requeue sobre out_w cancelado deben fallar (P0001)
        st_lw_cnf, b_lw_cnf = rest_post("/rest/v1/rpc/confirm_appointment_from_slot", {"p_request_id": req_w, "p_approval_event_id": ev_w, "p_hold_token": hold_w, "p_idempotency_key": f"idem-v27-lw-cnf-{run_id}"})
        st_lw_res_f, b_lw_res_f = rest_post("/rest/v1/rpc/record_booking_continuation_result", {"p_outbox_id": out_w, "p_success": False, "p_error_code": "UPSTREAM_503", "p_error_message": "late", "p_claim_token": old_w_token})
        st_lw_res_t, b_lw_res_t = rest_post("/rest/v1/rpc/record_booking_continuation_result", {"p_outbox_id": out_w, "p_success": True, "p_appointment_id": body_c_ok["appointment_id"], "p_claim_token": old_w_token})
        st_lw_req, b_lw_req = rest_post("/rest/v1/rpc/requeue_failed_booking_continuation", {"p_outbox_id": out_w})
        for st_code, body_err, lbl in [
            (st_lw_cnf, b_lw_cnf, "late_confirm"),
            (st_lw_res_f, b_lw_res_f, "late_record_false"),
            (st_lw_res_t, b_lw_res_t, "late_record_true"),
            (st_lw_req, b_lw_req, "late_requeue"),
        ]:
            assert st_code != 200 and "P0001" in str(body_err), f"Fallo esperado P0001 en {lbl}: {st_code} {body_err}"
        assert db_sql(f"SELECT count(*) FROM public.appointments WHERE request_id = '{req_w}';") == "0"
        print("[10] PASS P1-02 Camino A: pending/retry_pending/processing -> cancelled, processed intacto, tardíos=P0001")

        # [11] P1-02 Camino B: create_slot_hold expira hold vencido con outbox processing
        s11_slot = next_slot()
        req_b_old, hold_b_old = create_draft_with_hold(service_id, s11_slot, run_id, "S11OLD", created_requests, created_customers, created_vehicles)
        _, dec_b_old = rest_post("/rest/v1/rpc/process_advisor_decision", {"p_payload": {"request_id": req_b_old, "actor_user_id": advisor_uid, "action": "authorize", "observations": "CamB", "idempotency_key": f"idem-v27-s11-a-{run_id}"}})
        out_b_old = dec_b_old["data"]["outbox_event_id"]
        _, cl_b = rest_post("/rest/v1/rpc/claim_booking_continuation", {"p_limit": 50, "p_lease_seconds": 60})
        old_b_token = [row["claim_token"] for row in cl_b if row["id"] == out_b_old][0]
        db_sql(f"UPDATE public.slot_holds SET created_at = now() - interval '30 minutes', expires_at = now() - interval '2 minutes' WHERE hold_token = '{hold_b_old}';")

        # Nueva solicitud ocupa el mismo slot via create_slot_hold (Camino B)
        req_b_new, hold_b_new = create_draft_with_hold(service_id, s11_slot, run_id, "S11NEW", created_requests, created_customers, created_vehicles)
        assert db_sql(f"SELECT status FROM public.slot_holds WHERE hold_token = '{hold_b_old}';") == "expired"
        assert db_sql(f"SELECT status FROM public.slot_holds WHERE hold_token = '{hold_b_new}';") == "active"
        assert db_sql(f"SELECT held_count || '|' || reserved_count FROM public.availability_slots WHERE id = '{s11_slot}';") == "1|0"
        assert db_sql(f"SELECT status || '|' || coalesce(claim_token::text,'NULL') || '|' || coalesce(last_error_code,'') FROM public.booking_continuation_outbox WHERE id = '{out_b_old}';") == "cancelled|NULL|HOLD_EXPIRED"

        st_lb_res, b_lb_res = rest_post("/rest/v1/rpc/record_booking_continuation_result", {"p_outbox_id": out_b_old, "p_success": False, "p_error_code": "UPSTREAM_503", "p_error_message": "tardioB", "p_claim_token": old_b_token})
        st_lb_req, b_lb_req = rest_post("/rest/v1/rpc/requeue_failed_booking_continuation", {"p_outbox_id": out_b_old})
        assert st_lb_res != 200 and "P0001" in str(b_lb_res)
        assert st_lb_req != 200 and "P0001" in str(b_lb_req)
        print("[11] PASS P1-02 Camino B: create_slot_hold cancela outbox de hold vencido y rechaza tardíos/requeue")

        # [12] Confirmación completada antes de liberación o expiración posterior
        s12_slot = next_slot()
        req_12, hold_12 = create_draft_with_hold(service_id, s12_slot, run_id, "S12", created_requests, created_customers, created_vehicles)
        _, dec_12 = rest_post("/rest/v1/rpc/process_advisor_decision", {"p_payload": {"request_id": req_12, "actor_user_id": advisor_uid, "action": "authorize", "observations": "S12", "idempotency_key": f"idem-v27-s12-a-{run_id}"}})
        ev_12, out_12 = dec_12["data"]["decision_event_id"], dec_12["data"]["outbox_event_id"]
        _, cl_12 = rest_post("/rest/v1/rpc/claim_booking_continuation", {"p_limit": 50, "p_lease_seconds": 60})
        tok_12 = [row["claim_token"] for row in cl_12 if row["id"] == out_12][0]
        st_c12, b_c12 = rest_post("/rest/v1/rpc/confirm_appointment_from_slot", {"p_request_id": req_12, "p_approval_event_id": ev_12, "p_hold_token": hold_12, "p_idempotency_key": f"idem-v27-s12-c-{run_id}"})
        assert st_c12 == 200
        # Simular release posterior y expiración posterior antes de record_result(true)
        st_r12, b_r12 = rest_post("/rest/v1/rpc/release_slot_hold", {"p_hold_token": hold_12})
        db_sql(f"UPDATE public.slot_holds SET created_at = now() - interval '30 minutes', expires_at = now() - interval '1 minute' WHERE hold_token = '{hold_12}';")
        st_e12, b_e12 = rest_post("/rest/v1/rpc/expire_stale_slot_holds", {})
        assert st_r12 == 200 and b_r12 is False
        assert st_e12 == 200 and b_e12 == 0
        st_rec12, b_rec12 = rest_post("/rest/v1/rpc/record_booking_continuation_result", {"p_outbox_id": out_12, "p_success": True, "p_appointment_id": b_c12["appointment_id"], "p_claim_token": tok_12})
        assert st_rec12 == 200 and b_rec12["status"] == "processed"
        assert db_sql(f"SELECT status FROM public.slot_holds WHERE hold_token = '{hold_12}';") == "converted"
        assert db_sql(f"SELECT held_count || '|' || reserved_count FROM public.availability_slots WHERE id = '{s12_slot}';") == "0|1"
        print("[12] PASS Confirmación completada previa a release/expire posterior intacta y outbox=processed")

        # [13] Recuperación de worker post-commit
        s13_slot = next_slot()
        req_13, hold_13 = create_draft_with_hold(service_id, s13_slot, run_id, "S13", created_requests, created_customers, created_vehicles)
        _, dec_13 = rest_post("/rest/v1/rpc/process_advisor_decision", {"p_payload": {"request_id": req_13, "actor_user_id": advisor_uid, "action": "authorize", "observations": "Auth S13", "idempotency_key": f"idem-v27-s13-auth-{run_id}"}})
        ev_13_id, outbox_13_id = dec_13["data"]["decision_event_id"], dec_13["data"]["outbox_event_id"]
        rest_post("/rest/v1/rpc/claim_booking_continuation", {"p_limit": 50, "p_lease_seconds": 60})
        st_c13a, body_c13a = rest_post("/rest/v1/rpc/confirm_appointment_from_slot", {"p_request_id": req_13, "p_approval_event_id": ev_13_id, "p_hold_token": hold_13, "p_idempotency_key": f"booking-continuation:{ev_13_id}"})
        assert st_c13a == 200 and body_c13a["idempotent_replay"] is False
        db_sql(f"UPDATE public.booking_continuation_outbox SET processing_expires_at = now() - interval '5 seconds' WHERE id = '{outbox_13_id}';")
        _, rec_claims = rest_post("/rest/v1/rpc/claim_booking_continuation", {"p_limit": 50, "p_lease_seconds": 60})
        claim_13 = [c for c in rec_claims if c["id"] == outbox_13_id][0]
        st_c13b, body_c13b = rest_post("/rest/v1/rpc/confirm_appointment_from_slot", {"p_request_id": req_13, "p_approval_event_id": ev_13_id, "p_hold_token": hold_13, "p_idempotency_key": f"retry-worker-{run_id}"})
        assert st_c13b == 200 and body_c13b["idempotent_replay"] is True and body_c13b["appointment_id"] == body_c13a["appointment_id"]
        st_r13, body_r13 = rest_post("/rest/v1/rpc/record_booking_continuation_result", {"p_outbox_id": outbox_13_id, "p_success": True, "p_appointment_id": body_c13b["appointment_id"], "p_claim_token": claim_13["claim_token"]})
        assert st_r13 == 200 and body_r13["status"] == "processed"
        print("[13] PASS Recuperación worker post-commit: replay=True, citas=1, outbox=processed")

    finally:
        req_csv = ",".join(f"'{r}'" for r in created_requests)
        veh_csv = ",".join(f"'{v}'" for v in created_vehicles)
        cust_csv = ",".join(f"'{c}'" for c in created_customers)
        slot_csv = ",".join(f"'{s}'" for s in slot_ids)
        adv_csv = ",".join(f"'{a}'" for a in created_advisors)

        if created_requests:
            db_sql(
                f"DELETE FROM public.booking_continuation_outbox WHERE request_id IN ({req_csv}); "
                f"DELETE FROM public.approval_events WHERE request_id IN ({req_csv}); "
                f"DELETE FROM public.appointments WHERE request_id IN ({req_csv}); "
                f"DELETE FROM public.slot_holds WHERE request_id IN ({req_csv}); "
                f"DELETE FROM public.service_requests WHERE id IN ({req_csv});"
            )
        if created_vehicles:
            db_sql(f"DELETE FROM public.vehicles WHERE id IN ({veh_csv});")
        if created_customers:
            db_sql(f"DELETE FROM public.customers WHERE id IN ({cust_csv});")
        if slot_ids:
            db_sql(
                f"DELETE FROM public.slot_holds WHERE slot_id IN ({slot_csv}); "
                f"DELETE FROM public.availability_slots WHERE id IN ({slot_csv});"
            )
        if created_advisors:
            db_sql(
                f"DELETE FROM public.advisor_profiles WHERE user_id IN ({adv_csv}); "
                f"DELETE FROM auth.users WHERE id IN ({adv_csv});"
            )

        residuals = {}
        if created_requests:
            residuals["service_requests"] = db_sql(f"SELECT count(*) FROM public.service_requests WHERE id IN ({req_csv});")
            residuals["slot_holds"] = db_sql(f"SELECT count(*) FROM public.slot_holds WHERE request_id IN ({req_csv});")
            residuals["appointments"] = db_sql(f"SELECT count(*) FROM public.appointments WHERE request_id IN ({req_csv});")
            residuals["approval_events"] = db_sql(f"SELECT count(*) FROM public.approval_events WHERE request_id IN ({req_csv});")
            residuals["outbox"] = db_sql(f"SELECT count(*) FROM public.booking_continuation_outbox WHERE request_id IN ({req_csv});")
        if created_vehicles:
            residuals["vehicles"] = db_sql(f"SELECT count(*) FROM public.vehicles WHERE id IN ({veh_csv});")
        if created_customers:
            residuals["customers"] = db_sql(f"SELECT count(*) FROM public.customers WHERE id IN ({cust_csv});")
        if slot_ids:
            residuals["slots"] = db_sql(f"SELECT count(*) FROM public.availability_slots WHERE id IN ({slot_csv});")
        if created_advisors:
            residuals["advisor_profiles"] = db_sql(f"SELECT count(*) FROM public.advisor_profiles WHERE user_id IN ({adv_csv});")
            residuals["auth_users"] = db_sql(f"SELECT count(*) FROM auth.users WHERE id IN ({adv_csv});")

        non_zero = {k: v for k, v in residuals.items() if v != "0"}
        assert not non_zero, f"Residuos detectados tras limpieza en run_id={run_id}: {non_zero}"
        print(f"[CLEANUP] Verificación post-limpieza OK (0 residuos para run_id={run_id}): {residuals}")

    print("[PASS] Harness V2.7 completado (14/14 bloques en verde, 0 deadlocks, limpieza 100% verificada).")


if __name__ == "__main__":
    main()
