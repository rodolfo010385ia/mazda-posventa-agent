# Contrato Candidato V2.6 — Privilegios Mínimos, Consistencia Outbox y Autoridad Única

**Versión:** `V2.6-candidato` (AREA 8.7.69; **listo para auditoría independiente de Codex**, pendiente de aprobación)  
**Fecha:** 2026-11-24  
**Rama candidata:** `feature/approval-confirmation-v2` (worktree `/tmp/mazda-posventa-approval-v2`, `HEAD: 7a680167cf65c7a7e4dd76f0412f40fdae1e94d1`)  
**Migraciones acumuladas:**
- `20261123001300_approval_confirmation_v2.sql` (013 — intacta)
- `20261124001400_approval_confirmation_v25_hardening.sql` (014 — intacta)
- `20261124001500_approval_confirmation_v26_hardening.sql` (015 — endurecimiento V2.6)

---

## 1. Privilegios efectivos y principio de mínimo privilegio (P1)

- **Las 10 tablas auditadas** (`appointments`, `service_requests`, `booking_continuation_outbox`, `approval_events`, `slot_holds`, `availability_slots`, `customers`, `vehicles`, `vehicle_customer_relationships`, `privacy_notice_versions`):
  - `PUBLIC`: **0 grants**.
  - `anon`: **0 grants**.
  - `authenticated`: únicamente `SELECT` sujeto a RLS por sucursal/alcance.
  - `service_role`: únicamente `SELECT` (revocados `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `TRIGGER` y `REFERENCES`).
- **Triggers y esquema administrado `supabase_functions`:**
  - `supabase_functions.http_request()` es propiedad de `supabase_functions_admin` y no se modifica por pertenecer a extensión administrada de Supabase.
  - Al revocar `TRIGGER` sobre las 10 tablas para `PUBLIC`, `anon`, `authenticated` y `service_role` (ninguno propietario de tabla), ningún rol de aplicación puede adjuntar funciones trigger arbitrarias.
  - `public.enforce_appointment_before_request_confirm()` tiene `EXECUTE` revocado para `PUBLIC`, `anon`, `authenticated` y `service_role`, operando internamente como trigger `BEFORE INSERT OR UPDATE OF status`.

---

## 2. Consistencia transaccional de outbox al liberar hold (P2)

- **`release_slot_hold(p_hold_token text)`:**
  - Orden global de bloqueos: `slot_holds → availability_slots → booking_continuation_outbox`.
  - Si `hold.status <> 'active'` (ej. ya `'converted'` porque `confirm_appointment_from_slot` ganó la carrera), devuelve `false` sin modificar capacidad ni cancelar la outbox.
  - Si `hold.status = 'active'`, cambia `slot_holds.status = 'released'`, decrementa `held_count` y cancela (`status = 'cancelled'`, `claim_token = null`, `processing_expires_at = null`, `last_error_code = 'HOLD_RELEASED'`) toda continuación en `('pending', 'retry_pending', 'processing')` con `appointment_id is null`.
- **`confirm_appointment_from_slot(p_request_id, p_approval_event_id, p_hold_token, p_idempotency_key)`:**
  - Orden global: `service_requests → approval_events → slot_holds → availability_slots → booking_continuation_outbox → appointments`.
  - Bloquea la fila de `booking_continuation_outbox` (`FOR UPDATE`) después de `availability_slots` y rechaza confirmar (`P0001`) si su estado es `'cancelled'`.
- **`record_booking_continuation_result(...)`:**
  - Rechaza cualquier resultado (tardío, duplicado o con `claim_token` previo) cuando la outbox ya está `'cancelled'` (`<> 'processing'`), impidiendo reactivar continuaciones canceladas.

---

## 3. Matriz de compatibilidad para futuros consumidores (fuera de alcance en V2.6)

| Interfaz / Contrato | Parámetros y reglas V2.6 | Impacto en adaptación futura (FastAPI / n8n / Slack) |
|---|---|---|
| `create_draft_service_request(p_payload)` | Requiere `privacy_notice_accepted = true` + `privacy_notice_version` vigente en `privacy_notice_versions` (ej. `v2.5-syn`). Ignora timestamps de cliente. | Portal web y Telegram deben consultar/enviar versión activa del aviso; retirar escritura directa. |
| `create_service_request(p_payload)` | Wrapper `014` exige misma versión vigente y nunca asigna `confirmed`. | Workflow de persistencia debe migrar a `create_draft_service_request` + `create_slot_hold`. |
| `create_slot_hold(...)` | Exige `p_request_id` obligatorio y servicio habilitado en `services`/`dealer_services`. | n8n debe crear draft antes de apartar slot. |
| `release_slot_hold(p_hold_token)` | Cancela outbox pendiente/en lease del hold liberado (`HOLD_RELEASED`). | No requiere cambio de firma. |
| `process_advisor_decision(p_payload)` | Registra decisión, `valid_until` 30 min y outbox; no confirma cita; protege terminales (`TERMINAL_STATE`). | Workflow 02 y Slack deben llamar por `service_role` con `actor_user_id` sin esperar confirmación inmediata. |
| `claim_booking_continuation(p_limit, p_lease_seconds)` | Retorna `claim_token` por lease; recupera último intento vencido como `failed`. | Worker n8n debe propagar `claim_token`. |
| `confirm_appointment_from_slot(4 args)` | `(p_request_id, p_approval_event_id, p_hold_token, p_idempotency_key)`; genera `confirmation_code` en servidor; bloquea outbox `cancelled`. | FastAPI debe retirar firma 5-args y `confirmation_code` de entrada. |
| `record_booking_continuation_result(6 args)` | Exige `p_claim_token` exacto, lease vigente y cita verificada si `p_success = true`. | Worker n8n debe enviar `p_claim_token`. |
