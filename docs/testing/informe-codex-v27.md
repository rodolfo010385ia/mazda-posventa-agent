# Informe Técnico para Auditoría Independiente de Codex — Candidato V2.7 (AREA 8.7.71)

- **Destinatario:** Auditoría independiente Codex
- **Origen:** Antigravity (`fix/approval-confirmation-v27`)
- **Estado:** Versión candidata **pendiente de auditoría independiente y aprobación por Codex** (no declarada aprobada)
- **Entorno de validación:** Supabase aislado `mazda-approval-v2-isolated` (`127.0.0.1:56321` / PostgreSQL `127.0.0.1:56322`)
- **Worktree V2.6 original:** `/private/tmp/mazda-posventa-approval-v2` (`feature/approval-confirmation-v2`, `HEAD: 7a680167cf65c7a7e4dd76f0412f40fdae1e94d1`) — **intacto**
- **Worktree V2.7:** `/private/tmp/mazda-posventa-approval-v27` (`fix/approval-confirmation-v27`)

---

## 1. Hallazgos originales atendidos (AREA 8.7.70)

1. **P1-01 — Inversión de locks:** en V2.6 (`20261123001300`, líneas 934–956), `process_advisor_decision` (`action = 'authorize'`) actualizaba `approval_events` y bloqueaba/cancelaba `booking_continuation_outbox` **antes** de bloquear `slot_holds`, en sentido inverso a `release_slot_hold` (`slot_holds → availability_slots → booking_continuation_outbox`), permitiendo un deadlock `40P01` en carreras de reautorización vs liberación.
2. **P1-02 — Outbox sin cancelar al expirar:** ni `expire_stale_slot_holds` (Camino A) ni `create_slot_hold` (Camino B) cancelaban las filas activas/reclamadas (`pending`, `retry_pending`, `processing`) de `booking_continuation_outbox` al expirar `slot_holds`, permitiendo que workers siguieran reclamando o consumiendo reintentos sobre holds vencidos.

---

## 2. Correcciones implementadas

### P1-01: Orden canónico global y no reactivación

- **Orden canónico aplicado:**
  `service_requests` $\prec$ `approval_events` $\prec$ `slot_holds` $\prec$ `availability_slots` $\prec$ `booking_continuation_outbox` $\prec$ `appointments` (con `ORDER BY id ASC` al bloquear múltiples filas).
- En `process_advisor_decision` (`action = 'authorize'`):
  1. Bloquea `service_requests` (`FOR UPDATE`).
  2. Bloquea y valida `approval_events` (`v_prev_auth`, `ALREADY_CONSUMED` / `AUTHORIZATION_ALREADY_ACTIVE`) **sin mutar ni tocar outbox**.
  3. Bloquea `slot_holds` (`status = 'active' FOR UPDATE`) y valida vigencia (`expires_at > now()`) y contexto (`dealer_id`, `service_id`). Si falta o expiró, retorna `409 HOLD_REQUIRED_OR_EXPIRED` sin haber mutado `approval_events` ni `booking_continuation_outbox`.
  4. Solo tras validar el hold vigente, marca `v_prev_auth.superseded_at = now()` y cancela en `ORDER BY id FOR UPDATE` las filas no terminales de `booking_continuation_outbox` (`status IN ('pending', 'retry_pending', 'processing', 'failed') AND appointment_id IS NULL`), preservando intactas filas ya `'cancelled'` o `'processed'`.
- En `process_advisor_decision` (`reject` / `mark_parts_unavailable`): bloquea `service_requests` → `slot_holds` → `availability_slots` (`FOR UPDATE` explícito) → `booking_continuation_outbox` (`ORDER BY id FOR UPDATE`).
- En `claim_booking_continuation`: la limpieza H-05 usa `ORDER BY id FOR UPDATE SKIP LOCKED` para evitar contención con cancelaciones concurrentes.

### P1-02: Cancelación de outbox en ambos caminos de expiración

- Se creó el helper interno `public._cancel_booking_outbox_for_holds(p_hold_ids uuid[], p_error_code text, p_error_message text)` (`SECURITY DEFINER`, `SET search_path = ''`, `EXECUTE` revocado a `PUBLIC`, `anon`, `authenticated` y `service_role`):
  - Bloquea `booking_continuation_outbox` (`ORDER BY id FOR UPDATE`) donde `hold_id = ANY(p_hold_ids)`, `status IN ('pending', 'retry_pending', 'processing')` y `appointment_id IS NULL`.
  - Transiciona a `status = 'cancelled'`, `claim_token = NULL`, `processing_expires_at = NULL`, `last_error_code = 'HOLD_EXPIRED'`, `last_error_message_sanitized = 'El apartado temporal venció antes de confirmar.'`, `updated_at = now()`.
  - Respeta confirmaciones completadas (`appointment_id IS NOT NULL` / `processed` / holds `converted`).
- **Camino A (`expire_stale_slot_holds()`):** bloquea `slot_holds` vencidos (`ORDER BY id`), bloquea `availability_slots` afectados (`ORDER BY id`), actualiza `slot_holds.status = 'expired'` y `held_count`, invoca `_cancel_booking_outbox_for_holds(...)` y devuelve el conteo exacto de holds transicionados en esa ejecución.
- **Camino B (`create_slot_hold(...)`):** bloquea `service_requests`, bloquea holds vencidos del slot (`ORDER BY id`), bloquea `availability_slots`, transiciona holds vencidos y `held_count`, e invoca `_cancel_booking_outbox_for_holds(...)` dentro de la misma transacción.
- **`release_slot_hold(...)`:** reutiliza `_cancel_booking_outbox_for_holds(...)` con `HOLD_RELEASED`.

---

## 3. Migración nueva, archivos y hashes SHA-256

- **Nueva migración (forward-only):** `supabase/migrations/20261124001600_approval_confirmation_v27_locks_and_expiration.sql`
  - **SHA-256:** `290ffe176768ee83554b94ef18c9d7b66c622c0cea11075e08bd3e696b89d9da`
- **Migraciones históricas preservadas intactas:**
  - `013`: `ba2e7a1e19616fe4e80e563338f3a50a3e2a24d5f1a5360dfa4d762c9e7f3b5d`
  - `014`: `ce0ac37d4e05eb31ad09bf724699135006f311fe5c74006236128d94aa1d1f49`
  - `015`: `99e3b5b4e31ecb421321a2cd0a8476cd1332c51e02aaf2bcbc0dfcf5a059fa03`
- **Archivos nuevos / modificados respecto al snapshot base V2.6 en `fix/approval-confirmation-v27`:**
  - `supabase/migrations/20261124001600_approval_confirmation_v27_locks_and_expiration.sql` (nuevo)
  - `supabase/tests/database/approval_confirmation_v2.test.sql` (ampliado a 110 aserciones)
  - `supabase/tests/concurrency/test_concurrency_v27.py` (harness único de 14 bloques sin JWT literales; retirados `test_concurrency_v23.py`–`v26.py`)
  - `tests/api/test_availability_api.py` (retirados fallbacks JWT literales; resolución vía entorno / `supabase status`)
  - `docs/arquitectura/contrato-aprobacion-confirmacion-v2.7-candidato.md` (nuevo)
  - `docs/testing/pgtap-v27-output.txt` (nuevo)
  - `docs/testing/concurrency-v27-output.txt` (nuevo)
  - `docs/testing/informe-codex-v27.md` (este documento)

---

## 4. Pruebas ejecutadas y resultados observados

### 4.1 Suite pgTAP (`supabase test db --local` en `127.0.0.1:56322`)
- **Resultado:** `Files=8, Tests=312, Result: PASS` (290 existentes + 22 aserciones nuevas en `approval_confirmation_v2.test.sql` sección `6E`).
- Evidencia: `docs/testing/pgtap-v27-output.txt`.

### 4.2 Harness de concurrencia y expiración (`test_concurrency_v27.py`, `run_id=3160c664-a0c9-4151-818a-9c4fe93c90f3`)
- **Resultado:** `14/14` bloques `PASS`, **`0` deadlocks (`40P01`)**, limpieza post-ejecución verificada (`0` residuos en todas las tablas):
  - `[0]` ACL efectivo (`0` grants prohibidos en las 10 tablas, `_cancel_booking_outbox_for_holds` sin `EXECUTE`, PostgREST `403/42501`).
  - `[1]`–`[5]` Regresión de capacidad, claim (`Barrier(5)`), confirmación (`Barrier(5)`), replay y `reject` vs `confirm`.
  - `[6]` `release_slot_hold` vs `confirm_appointment_from_slot` (`10x Barrier(2)`): `1x B:confirm`, `9x A:release`, `0` deadlocks.
  - `[7]` **P1-01 Reautorización vs Liberación (`11` carreras: `10x Barrier(2)` + cobertura forzada de ambos órdenes):** `10x A:release_first`, `1x B:reauth_first`, `0` deadlocks, `0` outbox activas tras liberación, `0` citas.
  - `[8]` **P1-01 Reautorización vs Expiración (`5x Barrier(2)`):** `5/5` consistentes (`reauthorize=409 HOLD_REQUIRED_OR_EXPIRED`, `hold=expired`, `slot=0|0`, `outbox=cancelled|HOLD_EXPIRED`, `0` deadlocks).
  - `[9]` **P1-01 Reautorización vs Requeue (`5x Barrier(2)`):** `5/5` consistentes (`requeue=400/P0001`, `reauthorize=200`, `1` autorización activa, `0` deadlocks).
  - `[10]` **P1-02 Camino A (`expire_stale_slot_holds`):** `pending`, `retry_pending` y `processing` (lease activo) → `cancelled|NULL|NULL|HOLD_EXPIRED`; evento `processed` previo intacto; segunda llamada devuelve `0`; trabajador tardío (`confirm`, `record_result(false)`, `record_result(true)`) y `requeue` rechazados con `P0001`.
  - `[11]` **P1-02 Camino B (`create_slot_hold`):** hold vencido en slot lleno expira a `expired`, su outbox `processing` pasa a `cancelled|NULL|HOLD_EXPIRED`, el nuevo hold ocupa el slot (`1|0`), y trabajador tardío / `requeue` fallan con `P0001`.
  - `[12]` **Confirmación previa a liberación/expiración posterior:** `release_slot_hold` devuelve `false`, `expire_stale_slot_holds` devuelve `0`, y el worker completa `processed` sobre la cita `confirmed` (`0|1`).
  - `[13]` Recuperación de worker post-commit.
- **Seguridad en pruebas (`V27-SEC-01` y pre-publicación):** `test_concurrency_v27.py` y `tests/api/test_availability_api.py` no contienen JWT ni credenciales literales; resuelven credenciales locales desde variables de entorno, archivo local no versionado o `supabase status -o json`, fallando explícitamente si faltan. Se retiraron los harnesses históricos `test_concurrency_v23.py`–`v26.py`.
- Evidencia: `docs/testing/concurrency-v27-output.txt`.

### 4.3 Verificación de privilegios efectivos posteriores a migración 016
- `information_schema.role_table_grants`: exclusivamente `SELECT` para `authenticated` y `service_role` en las 10 tablas; `0` grants para `PUBLIC` y `anon`; `0` `INSERT`/`UPDATE`/`DELETE`/`TRUNCATE`/`TRIGGER`/`REFERENCES`.
- `pg_proc`: todas las funciones de `016` con `prosecdef = true`, `owner = postgres`, `search_path = ""` y `EXECUTE` restringido según el contrato (`_cancel_booking_outbox_for_holds` y `enforce_appointment_before_request_confirm` con `f/f/f/f`).

---

## 5. Riesgos residuales conocidos

1. **Consumidores aún no adaptados (fuera de alcance en V2.7):** FastAPI (`/api/v1`), n8n y frontend siguen contra el contrato previo hasta aprobar V2.7.
2. **Ventana previa a limpieza de holds vencidos:** entre que `slot_holds.expires_at` vence y se ejecuta `expire_stale_slot_holds()` o `create_slot_hold()`, la outbox permanece en su último estado hasta la ejecución de alguno de los dos caminos; si un worker intenta confirmar en esa ventana, `confirm_appointment_from_slot` igual rechaza por `v_hold.expires_at <= now()` (`P0001`).

---

## 6. Criterios específicos para verificar resolución de P1-01 y P1-02 en auditoría Codex

1. Confirmar en `20261124001600_approval_confirmation_v27_locks_and_expiration.sql` que ninguna función adquiere `booking_continuation_outbox` antes que `slot_holds` o `availability_slots`, ni `slot_holds` antes que `approval_events` o `service_requests`, y que las capturas por lote usan `ORDER BY id FOR UPDATE`.
2. Confirmar que en `process_advisor_decision` (`authorize`) no se mutan `approval_events` ni `booking_continuation_outbox` cuando `slot_holds` está ausente, liberado o vencido, y que filas ya `'cancelled'` nunca pasan a activas.
3. Confirmar en ambos caminos (`expire_stale_slot_holds` y `create_slot_hold`) que la expiración cancela `('pending', 'retry_pending', 'processing')` con `appointment_id IS NULL` limpiando `claim_token` y `processing_expires_at`, sin afectar citas ya confirmadas ni outbox `'processed'`.
4. Confirmar que `013`, `014` y `015` permanecen sin cambios, los privilegios efectivos coinciden con V2.6 + `_cancel_booking_outbox_for_holds` privada, y `git diff 7a6c747..HEAD` no toca consumidores ni ramas protegidas.
