# Contrato Candidato V2.7 — Orden Canónico de Locks y Cancelación de Outbox por Expiración

- **Versión:** `V2.7-candidato` (AREA 8.7.71; **pendiente de auditoría independiente de Codex — no aprobada**)
- **Fecha:** 2026-11-24
- **Rama candidata:** `fix/approval-confirmation-v27` (worktree `/tmp/mazda-posventa-approval-v27`, derivada de `7a680167cf65c7a7e4dd76f0412f40fdae1e94d1` con snapshot limpio de V2.6)
- **Migraciones acumuladas (forward-only):**
- `20261123001300_approval_confirmation_v2.sql` (013 — intacta, SHA-256 `ba2e7a1e19616fe4e80e563338f3a50a3e2a24d5f1a5360dfa4d762c9e7f3b5d`)
- `20261124001400_approval_confirmation_v25_hardening.sql` (014 — intacta, SHA-256 `ce0ac37d4e05eb31ad09bf724699135006f311fe5c74006236128d94aa1d1f49`)
- `20261124001500_approval_confirmation_v26_hardening.sql` (015 — intacta, SHA-256 `99e3b5b4e31ecb421321a2cd0a8476cd1332c51e02aaf2bcbc0dfcf5a059fa03`)
- `20261124001600_approval_confirmation_v27_locks_and_expiration.sql` (016 — corrección P1-01 y P1-02, SHA-256 `290ffe176768ee83554b94ef18c9d7b66c622c0cea11075e08bd3e696b89d9da`)

---

## 1. Corrección P1-01 — Orden canónico de adquisición de locks

### Orden global estricto

Todas las RPCs del flujo de aprobación, apartados, expiración y outbox adquieren bloqueos exclusivos (`FOR UPDATE` / `UPDATE`) siguiendo estrictamente el orden total:

$$\text{service\_requests} \prec \text{approval\_events} \prec \text{slot\_holds} \prec \text{availability\_slots} \prec \text{booking\_continuation\_outbox} \prec \text{appointments}$$

Cuando una función bloquea múltiples filas dentro de `slot_holds`, `availability_slots` o `booking_continuation_outbox`, las bloquea en orden determinista `ORDER BY id ASC`.

### Grafo de locks por función en V2.7

| Función | Ruta de locks en V2.7 | Cambio respecto a V2.6 |
|---|---|---|
| `process_advisor_decision` (`authorize`) | `service_requests` → `approval_events` → `slot_holds` → `booking_continuation_outbox` | Se difiere la actualización de `approval_events` (`superseded_at`) y la cancelación de `booking_continuation_outbox` hasta **después** de bloquear y validar `slot_holds` (`status = 'active'` y `expires_at > now()`) |
| `process_advisor_decision` (`reject` / `mark_parts_unavailable`) | `service_requests` → `slot_holds` → `availability_slots` → `booking_continuation_outbox` | Bloqueo explícito de `availability_slots` y `ORDER BY id FOR UPDATE` en `booking_continuation_outbox` |
| `process_advisor_decision` (`resume_after_info`) | `service_requests` → `slot_holds` | Sin cambios de orden |
| `release_slot_hold` | `slot_holds` → `availability_slots` → `booking_continuation_outbox` | Delega cancelación al helper `_cancel_booking_outbox_for_holds` (`ORDER BY id FOR UPDATE`) |
| `expire_stale_slot_holds` | `slot_holds` → `availability_slots` → `booking_continuation_outbox` | Bloqueos deterministas `ORDER BY id` y cancelación transaccional de outbox |
| `create_slot_hold` | `service_requests` → `slot_holds` → `availability_slots` → `booking_continuation_outbox` | Bloquea `slot_holds` vencidos (`ORDER BY id`), luego `availability_slots`, y cancela outbox vía `_cancel_booking_outbox_for_holds` |
| `confirm_appointment_from_slot` | `service_requests` → `approval_events` → `slot_holds` → `availability_slots` → `booking_continuation_outbox` → `appointments` | Intacta (015) |
| `requeue_failed_booking_continuation` | `service_requests` → `approval_events` → `slot_holds` → `booking_continuation_outbox` | Intacta (013) |
| `claim_booking_continuation` | `booking_continuation_outbox` (`FOR UPDATE SKIP LOCKED`) | Paso H-05 usa `ORDER BY id FOR UPDATE SKIP LOCKED` (nodo hoja) |
| `record_booking_continuation_result` | `booking_continuation_outbox` | Intacta (013, nodo hoja) |

### Eliminación del ciclo

En V2.6 existía la arista inversa `booking_continuation_outbox → slot_holds` dentro de `process_advisor_decision` (`authorize`), opuesta a `slot_holds → availability_slots → booking_continuation_outbox` en `release_slot_hold`. Al mover el bloqueo de `slot_holds` antes que cualquier bloqueo o mutación sobre `booking_continuation_outbox`, el grafo de espera resulta estrictamente acíclico. Adicionalmente, si `release_slot_hold` adquiere el lock de `slot_holds` primero, `process_advisor_decision` re-evalúa `status = 'active'` tras despertar, recibe 0 filas y retorna `409 HOLD_REQUIRED_OR_EXPIRED` sin mutar `approval_events` ni reactivar `booking_continuation_outbox`.

---

## 2. Corrección P1-02 — Cancelación de outbox por expiración de hold

Se incorpora el helper interno privado `public._cancel_booking_outbox_for_holds(uuid[], text, text)` (sin `EXECUTE` para ningún rol de aplicación) invocado dentro de la misma transacción en ambos caminos:

1. **Camino A (`expire_stale_slot_holds()`):** bloquea holds `status = 'active' AND expires_at <= now()` (`ORDER BY id`), bloquea sus `availability_slots` (`ORDER BY id`), los transiciona a `status = 'expired'`, decrementa `held_count` y cancela las filas de `booking_continuation_outbox` asociadas en `('pending', 'retry_pending', 'processing')` con `appointment_id IS NULL`.
2. **Camino B (`create_slot_hold(...)`):** al detectar holds vencidos sobre `p_slot_id`, aplica exactamente la misma transición y cancelación transaccional tras bloquear `slot_holds` y `availability_slots`.

### Reglas de cancelación

- Transiciona `status = 'cancelled'`, `claim_token = NULL`, `processing_expires_at = NULL`, `last_error_code = 'HOLD_EXPIRED'`, `last_error_message_sanitized = 'El apartado temporal venció antes de confirmar.'` y `updated_at = now()`.
- No introduce estados nuevos en la máquina de estados.
- Nunca modifica eventos en estado `'processed'` ni filas con `appointment_id IS NOT NULL`, ni holds ya `'converted'`.
- Es idempotente: reejecuciones posteriores de `expire_stale_slot_holds()` devuelven `0`.
- Resultados tardíos de workers (`record_booking_continuation_result` y `confirm_appointment_from_slot`) y reintentos (`requeue_failed_booking_continuation`) son rechazados con `P0001`.

---

## 3. Garantías de seguridad preservadas

- **Consumidores intactos:** sin cambios en FastAPI, Pydantic, n8n, Slack ni frontend.
- **Autoridad única:** `confirm_appointment_from_slot` permanece como única autoridad de confirmación de citas.
- **Privilegios mínimos:** las 10 tablas críticas conservan `0` grants para `PUBLIC` y `anon`, solo `SELECT` (RLS) para `authenticated` y solo `SELECT` para `service_role`. `_cancel_booking_outbox_for_holds` tiene `EXECUTE` revocado para `PUBLIC`, `anon`, `authenticated` y `service_role`.
