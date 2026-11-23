# Diseño Técnico de Persistencia de Notificaciones — Migración `010` (`TAREA 8.7.3`)

> Prototipo académico `mazda-posventa-agent`. Documento exclusivamente de análisis y diseño (`Etapa 1A`). **No crea archivos SQL, no aplica migraciones, no modifica RPCs existentes ni envía notificaciones reales.**

---

## 1. Objetivo y alcance

Definir el esquema propuesto de `public.notification_events`, las restricciones de integridad e idempotencia, la evaluación del patrón *Transactional Outbox*, las RPCs mínimas con su matriz de permisos y la matriz de pruebas `pgTAP` para una futura migración local `010`, alineado con [`notification-flow-design.md`](notification-flow-design.md) y las migraciones `001`–`009`.

---

## 2. Modelo de datos propuesto (`public.notification_events`)

### 2.1 Columnas propuestas

| Columna | Tipo PostgreSQL | Restricción / Default | Propósito |
|---|---|---|---|
| `id` | `uuid` | `PRIMARY KEY DEFAULT gen_random_uuid()` | Identificador único del evento de notificación |
| `event_type` | `text` | `NOT NULL CHECK (event_type IN ('appointment_confirmed'))` | Tipo de evento de negocio |
| `request_id` | `uuid` | `NOT NULL REFERENCES public.service_requests(id)` | Solicitud asociada |
| `appointment_id` | `uuid` | `NOT NULL REFERENCES public.appointments(id)` | Cita confirmada asociada |
| `dealer_id` | `uuid` | `NOT NULL REFERENCES public.dealers(id)` | Agencia (para aislamiento RLS de lectura) |
| `customer_id` | `uuid` | `NOT NULL REFERENCES public.customers(id)` | Referencia al destinatario (sin duplicar teléfono/correo) |
| `channel` | `text` | `NOT NULL CHECK (channel IN ('email', 'telegram', 'whatsapp', 'web_panel'))` | Canal autorizado |
| `recipient_reference` | `text` | `NOT NULL` | Referencia opaca (p. ej. `cust_ref:<customer_id>`), nunca PII cruda |
| `idempotency_key` | `text` | `NOT NULL` | Clave determinista `notif:<event_type>:<appointment_id>:<channel>:<template_version>` |
| `contract_version` | `text` | `NOT NULL DEFAULT '1.0'` | Versión del contrato de notificación |
| `template_version` | `text` | `NOT NULL DEFAULT 'confirm_v1'` | Versión de plantilla aplicada |
| `status` | `text` | `NOT NULL DEFAULT 'pending'` | Estado independiente (`pending`, `processing`, `retry_pending`, `sent`, `delivered`, `read`, `failed`, `cancelled`) |
| `attempt_count` | `integer` | `NOT NULL DEFAULT 0 CHECK (attempt_count >= 0)` | Número de intentos ejecutados |
| `max_attempts` | `integer` | `NOT NULL DEFAULT 3 CHECK (max_attempts BETWEEN 1 AND 10)` | Límite máximo de intentos |
| `next_retry_at` | `timestamptz` | `NULL` | Fecha programada del siguiente reintento (`retry_pending`) |
| `processing_started_at` | `timestamptz` | `NULL` | Inicio del lock actual (`processing`) |
| `processing_expires_at` | `timestamptz` | `NULL` | TTL del lock para recuperación de workers caídos |
| `provider_message_id` | `text` | `NULL` | ID devuelto por el proveedor al aceptar envío (`sent`) |
| `last_error_code` | `text` | `NULL` | Código controlado (`AMBIGUOUS_PROVIDER_RESPONSE`, `CONSENT_REQUIRED`, etc.) |
| `last_error_message_sanitized` | `text` | `NULL` | Mensaje sanitizado sin tokens, teléfonos ni correos |
| `correlation_id` | `text` | `NOT NULL` | Trazabilidad extremo a extremo |
| `sent_at` | `timestamptz` | `NULL` | Momento en que el proveedor aceptó el envío (`sent`) |
| `delivered_at` | `timestamptz` | `NULL` | Confirmación explícita de entrega (`delivered`, si el canal la soporta) |
| `read_at` | `timestamptz` | `NULL` | Confirmación explícita de lectura (`read`, si el canal la soporta) |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | Fecha de creación |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | Última actualización |

### 2.2 Índices y restricciones propuestas
- `uq_notification_events_idempotency_key`: `UNIQUE (idempotency_key)`.
- `idx_notification_events_pending_retry`: índice parcial sobre `(status, next_retry_at, created_at)` donde `status IN ('pending', 'retry_pending')`.
- `idx_notification_events_processing_ttl`: índice parcial sobre `(processing_expires_at)` donde `status = 'processing'`.
- `idx_notification_events_dealer_req`: índice sobre `(dealer_id, request_id, created_at DESC)` para consultas RLS del panel.

---

## 3. Estados y transiciones

- **`sent`:** el proveedor aceptó la petición (`2xx` + `provider_message_id`). **No implica entrega.**
- **`delivered`:** el proveedor confirmó entrega mediante webhook/callback (solo canales que lo soporten).
- **`read`:** el canal confirmó lectura (opcional según canal).

| Estado actual | Estados siguientes permitidos | Transiciones prohibidas |
|---|---|---|
| `pending` | `processing`, `cancelled` | Salto directo a `sent`/`delivered`/`read` |
| `processing` | `sent`, `retry_pending`, `failed`, `cancelled` | Regreso a `pending` sin pasar por recuperación |
| `retry_pending` | `processing`, `failed`, `cancelled` | Salto directo a `sent` sin adquirir `processing` |
| `sent` | `delivered`, `failed` *(rebote asíncrono)* | Regreso a `pending`/`retry_pending` |
| `delivered` | `read` | Cualquier retroceso |
| `read` | *(terminal)* | Cualquier transición |
| `failed` | `pending` *(solo reenvío manual explícito auditado)* | Reintento automático si `last_error_code = 'AMBIGUOUS_PROVIDER_RESPONSE'` |
| `cancelled` | *(terminal)* | Cualquier transición |

---

## 4. Secuencia de procesamiento, idempotencia y concurrencia

```mermaid
sequenceDiagram
    participant W03 as Worker n8n (service_role)
    participant DB as Supabase PostgreSQL (RPCs 010)
    participant PR as Proveedor (Inbucket / Mock)

    W03->>DB: enqueue_confirmation_notification(request_id, appointment_id, channel)
    DB-->>W03: notification_id (idempotente por uq_notification_events_idempotency_key)
    W03->>DB: claim_notification_for_processing(notification_id, ttl_sec)
    DB->>DB: SELECT ... FOR UPDATE + revalidar sr/appt='confirmed' + consentimiento
    DB-->>W03: claimed=true + datos mínimos (sin PII en logs)
    W03->>PR: Envío simulado
    PR-->>W03: 2xx (provider_message_id) / timeout / error
    W03->>DB: record_notification_result(notification_id, status, error_code)
    DB->>DB: Actualizar solo notification_events (nunca toca appointments ni service_requests)
```

- **Clave determinista:** `notif:<event_type>:<appointment_id>:<channel>:<template_version>`.
- **Concurrencia:** `SELECT ... FOR UPDATE` en `claim_notification_for_processing` serializa dos workers simultáneos; el segundo recibe `ALREADY_PROCESSING` o `ALREADY_SENT` sin duplicar.
- **Recuperación de locks caídos:** si `status = 'processing'` y `processing_expires_at < now()`, un proceso de recuperación lo mueve a `retry_pending` (si `attempt_count < max_attempts` y no fue ambiguo) o a `failed` (`LOCK_EXPIRED_AMBIGUOUS`) para revisión manual.
- **Limitación explícita:** una restricción `UNIQUE` en PostgreSQL evita múltiples filas locales, pero **no garantiza por sí sola** que un proveedor externo sin idempotencia nativa no reciba dos mensajes si la red falla tras aceptar el primero; por ello las respuestas ambiguas pasan a `failed` (`AMBIGUOUS_PROVIDER_RESPONSE`) para revisión manual.

---

## 5. Evaluación del patrón *Transactional Outbox*

| Alternativa | Descripción | Ventajas | Riesgos |
|---|---|---|---|
| **A. En la misma transacción de `process_advisor_decision` (`009`)** | Insertar `notification_events` (`pending`) dentro de `009` al confirmar cita | Atomicidad total cita ↔ evento `pending`; cero eventos perdidos si n8n cae | Obliga a modificar `009` (fuera de alcance actual) |
| **B. Creación posterior + reconciliación sobre `appointments`** | `enqueue_confirmation_notification` llamada por Workflow `03` + job de reconciliación | Mantiene `009` intacta | Ventana corta si n8n cae tras `200`, mitigada con reconciliación |
| **C. Híbrida por etapas *(Recomendada)*** | Etapa 1B: `010` crea `notification_events` + RPCs con reconciliación; Etapa futura opcional: hook en `009` | Respeta `009` intacta hoy, prepara esquema Outbox y permite conciliación determinista | Requiere una sola tarea de reconciliación si se dispara asíncronamente |

**Conclusión:** `process_advisor_decision` (`009`) **puede conservarse intacta** en Etapa 1B usando la **Alternativa C** (tabla `notification_events` lista para Outbox + `enqueue_confirmation_notification` idempotente + reconciliación sobre `appointments WHERE status = 'confirmed'`), sin revertir ni bloquear jamás una cita confirmada. Esta alternativa híbrida ofrece **consistencia eventual** (no un *Transactional Outbox* transaccional completo mientras `009` no se modifique), por lo que requiere **reconciliación periódica, idempotencia, observabilidad y recuperación** de locks/eventos pendientes.

---

## 6. Diseño de RPCs y permisos (modelo mínimo de 3 RPCs)

Siguiendo el patrón de `007` (`create_service_request`): todas son `SECURITY DEFINER`, `SET search_path = ''`, con `REVOKE ALL FROM public, anon, authenticated` y **`GRANT EXECUTE TO service_role`** (exclusivo para el backend/worker n8n; ni `anon`, ni `authenticated`, ni Gemini pueden invocarlas).

1. **`public.enqueue_confirmation_notification(p_payload jsonb) returns jsonb`**
   - **Valida:** `request_id`, `appointment_id`, `channel`, `template_version`, `correlation_id`; existencia y estado `confirmed` en `service_requests` y `appointments` (`appointments.request_id = service_requests.id`); cliente en `customers` con canal válido y `privacy_notice_accepted_at IS NOT NULL`.
   - **Comportamiento:** genera `idempotency_key` determinista e inserta `pending` con `ON CONFLICT (idempotency_key) DO NOTHING`, devolviendo el registro existente (`idempotent_replay: true`).
2. **`public.claim_notification_for_processing(p_payload jsonb) returns jsonb`**
   - **Valida:** `notification_id` (o siguiente `pending`/`retry_pending` elegible) con `FOR UPDATE`.
   - **Revalidación:** comprueba que `service_requests.status = 'confirmed'` y `appointments.status = 'confirmed'`. Si la cita fue cancelada, marca `cancelled` y no entrega datos de envío.
   - **Efecto:** pasa `pending`/`retry_pending` → `processing`, incrementa `attempt_count`, fija `processing_started_at` y `processing_expires_at`, y devuelve datos mínimos para construir la plantilla.
3. **`public.record_notification_result(p_payload jsonb) returns jsonb`**
   - **Valida:** transición permitida según tabla §3 (`processing` → `sent` | `retry_pending` | `failed` | `cancelled`; `sent` → `delivered` | `failed`; `delivered` → `read`).
   - **Efecto:** registra `provider_message_id`, `last_error_code`, `last_error_message_sanitized`, `next_retry_at` o marcas `sent_at`/`delivered_at`/`read_at`. Nunca modifica `appointments` ni `service_requests`.

**RLS sobre `public.notification_events`:**
- `ALTER TABLE public.notification_events ENABLE ROW LEVEL SECURITY;`
- Sin privilegios para `anon`; para `authenticated`, opcionalmente `GRANT SELECT` limitado por política `dealer_id = current_advisor_dealer_id()` (sin `INSERT`/`UPDATE`/`DELETE`) para visibilidad en el panel del asesor.

---

## 7. Seguridad y privacidad

- **Minimización de PII:** `notification_events` no copia `email` ni `phone`; `recipient_reference` usa `cust_ref:<customer_id>` y `idempotency_key` solo usa UUIDs y nombres de canal/plantilla.
- **Sin síntomas mecánicos:** la plantilla de confirmación excluye `customer_description`, `symptom_data` y `ai_triage`.
- **Separación contacto–vehículo:** las validaciones leen `customers` vinculados a la solicitud sin exponer datos a contactos no autorizados.
- **Riesgo `B-03`:** `access_token` en `sessionStorage` del panel web permanece registrado como riesgo independiente y pendiente.

---

## 8. Matriz de pruebas `pgTAP` propuestas (no ejecutadas)

| ID | Caso de prueba | Tipo | Resultado esperado |
|---|---|---|---|
| `PGT-N01` | Creación válida de evento (`confirmed` + consentimiento) | `pgTAP` | `200`, fila `pending` con `idempotency_key` determinista |
| `PGT-N02` | Rechazo de solicitud no confirmada (`pending_approval`) | `pgTAP` | `409 INVALID_STATE`, `0` filas en `notification_events` |
| `PGT-N03` | Rechazo de `appointment_id` inexistente o de otra solicitud | `pgTAP` | `404` / `409`, `0` filas |
| `PGT-N04` | Rechazo por falta de consentimiento (`privacy_notice_accepted_at IS NULL`) | `pgTAP` | `422 CONSENT_REQUIRED` |
| `PGT-N05` | Rechazo de canal no autorizado o sin dato de contacto | `pgTAP` | `422 INVALID_CHANNEL_OR_RECIPIENT` |
| `PGT-N06` | Idempotencia ante evento duplicado (`enqueue` x2) | `pgTAP` | `1` sola fila, segundo devuelve `idempotent_replay: true` |
| `PGT-N07` | Dos reclamos concurrentes (`claim`) para el mismo evento | `pgTAP` / HTTP | Solo `1` adquiere `processing`; segundo recibe conflicto controlado |
| `PGT-N08` | Recuperación de evento `processing` con `processing_expires_at < now()` | `pgTAP` | Transición controlada sin bloqueo perpetuo |
| `PGT-N09` | Error transitorio del proveedor y programación de `retry_pending` | `pgTAP` | `status = 'retry_pending'`, `next_retry_at` fijado |
| `PGT-N10` | Respuesta ambigua del proveedor (`AMBIGUOUS_PROVIDER_RESPONSE`) | `pgTAP` + n8n | `status = 'failed'`, no habilita reintento automático |
| `PGT-N11` | Transiciones de estado inválidas (ej. `pending` → `delivered`) | `pgTAP` | Error `409 INVALID_STATE_TRANSITION` |
| `PGT-N12` | Confirmación de entrega (`sent` → `delivered`) y lectura (`delivered` → `read`) | `pgTAP` | `delivered_at` y `read_at` registrados |
| `PGT-N13` | Protección de permisos (`anon` y `authenticated` bloqueados en RPCs y escritura) | `pgTAP` | `42501 permission denied` |
| `PGT-N14` | Integridad: fallo de notificación no altera `appointments` ni `service_requests` | `pgTAP` + n8n | Ambos permanecen `confirmed` |

---

## 9. Orden recomendado para implementar la migración `010` (cuando se autorice)

1. Crear tabla `public.notification_events`, restricciones `CHECK`, `UNIQUE` e índices.
2. Habilitar RLS y otorgar privilegios mínimos (`REVOKE ALL`, `SELECT` opcional por `dealer_id`).
3. Implementar las 3 RPCs (`enqueue_confirmation_notification`, `claim_notification_for_processing`, `record_notification_result`) con `GRANT EXECUTE` exclusivo a `service_role`.
4. Escribir y ejecutar la batería `pgTAP` `PGT-N01`..`PGT-N14` en Supabase local antes de construir el Workflow `03`.
