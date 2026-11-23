# Diseño Técnico y Contrato del Workflow 03 — `Mazda Posventa - Notification Processing DEV` (`TAREA 8.7.9`)

> Prototipo académico `mazda-posventa-agent`. Documento exclusivamente de análisis y diseño técnico (`Etapa 2 — Pre-implementación`). **No crea ni modifica workflows en n8n, no activa flujos, no modifica credenciales, no envía correos ni ejecuta SQL de escritura.**

---

## 1. Objetivo y alcance

### 1.1 Propósito
Definir la arquitectura técnica, el contrato de integración con las RPCs de la migración `010`, el diseño lógico de nodos en n8n (`2.47.5`), la integración local con `supabase_inbucket_mazda-posventa-agent` (Mailpit `v1.31.3`), la estrategia de idempotencia y recuperación, los controles de privacidad y la matriz de pruebas `NTF-01`..`NTF-10` para el futuro Workflow `03`:

- **Nombre propuesto:** `Mazda Posventa - Notification Processing DEV`
- **Estado inicial al crearse en Etapa 2:** `active: false` (borrador controlado, ejecución manual inicial).
- **Entorno:** 100 % local (`n8n` `2.47.5` en Docker + Supabase local `http://supabase_kong_mazda-posventa-agent:8000` + Mailpit/Inbucket local `supabase_inbucket_mazda-posventa-agent`).

### 1.2 Principio rector (desacoplamiento total)
**El resultado de una notificación nunca modifica el estado de la cita ni de la solicitud.**
1. Workflow `02` (`SHoMcRAQzd7H16ZX`) persiste la aprobación mediante `process_advisor_decision` (`009`).
2. Si `notify_customer_confirmation = true`, se genera (vía disparo controlado o reconciliación) un evento en `public.notification_events`.
3. Workflow `03` procesa la cola de `notification_events` de forma asíncrona, idempotente y tolerante a fallos.
4. Ante caída de Inbucket/Mailpit, timeout o error de envío, `appointments.status` y `service_requests.status` permanecen `confirmed`.

---

## 2. Arquitectura y flujo lógico

### 2.1 Diagrama de arquitectura

```mermaid
flowchart LR
    W02["Workflow 02 (SHoMcRAQzd7H16ZX)"] -->|"Opcional: disparo con request_id + appointment_id"| ENQ["enqueue_confirmation_notification (service_role)"]
    SCH["Trigger Manual / Schedule Futuro"] -->|"Modo process o reconcile"| W03["Workflow 03: Notification Processing DEV"]
    W03 -->|"1. Reclamar lote (SKIP LOCKED)"| CLAIM["RPC claim_notification_for_processing"]
    CLAIM -->|"claimed = true + payload_summary"| RES["Resolver destinatario en customers (solo en memoria)"]
    RES -->|"Validar email + consentimiento"| TPL["Construir plantilla sanitizada (sin síntomas ni PII en logs)"]
    TPL -->|"SMTP local :1025"| MAIL["supabase_inbucket_mazda-posventa-agent (Mailpit v1.31.3)"]
    MAIL -->|"250 OK / Error / Timeout"| REC["RPC record_notification_result"]
    REC -->|"sent / retry_pending / failed / cancelled"| DB[("Supabase Local: notification_events")]
```

### 2.2 Diagrama de secuencia

```mermaid
sequenceDiagram
    participant W02 as Workflow 02 (Aprobación)
    participant W03 as Workflow 03 (Notification Processing)
    participant SB as Supabase Local (Kong :8000 / RPC 010)
    participant MP as Mailpit Local (:1025 / API :8025)

    Note over W02,SB: Workflow 02 persiste cita confirmed (process_advisor_decision)
    opt Disparo directo o Reconciliación periódica
        W03->>SB: POST /rest/v1/rpc/enqueue_confirmation_notification (service_role)
        SB-->>W03: 201 pending | 200 idempotent_replay | 409/422 rechazo
    end

    loop Hasta batch_limit mientras claimed = true
        W03->>SB: POST /rest/v1/rpc/claim_notification_for_processing (ttl_seconds=120)
        alt Sin trabajo elegible
            SB-->>W03: claimed=false, reason=NO_ELIGIBLE_NOTIFICATION
        else Cita ya no está confirmada
            SB-->>W03: claimed=false, reason=APPOINTMENT_NOT_CONFIRMED (status=cancelled)
        else Límite de intentos agotado
            SB-->>W03: claimed=false, reason=MAX_ATTEMPTS_EXCEEDED (status=failed)
        else Evento reclamado
            SB-->>W03: claimed=true, notification_id, attempt_number, recipient_reference, payload_summary
            W03->>SB: GET /rest/v1/customers?id=eq.<uuid>&select=email,preferred_contact_channel,privacy_notice_accepted_at
            alt Datos de contacto o consentimiento inválidos
                W03->>SB: POST /rest/v1/rpc/record_notification_result (target_status=cancelled, attempt_number)
            else Listo para envío
                W03->>W03: Renderizar asunto y cuerpo (sin síntomas ni datos sensibles)
                W03->>MP: SMTP DATA (supabase_inbucket_mazda-posventa-agent:1025)
                alt SMTP 250 OK
                    MP-->>W03: messageId
                    W03->>SB: record_notification_result(target_status=sent, attempt_number, provider_message_id)
                else Error transitorio o conexión rechazada
                    MP-->>W03: ECONNREFUSED / 4xx / 5xx
                    W03->>SB: record_notification_result(target_status=retry_pending, attempt_number, error_code, error_message_sanitized)
                else Timeout tras envío / respuesta ambigua
                    MP-->>W03: ETIMEDOUT / socket hang up
                    W03->>SB: record_notification_result(target_status=retry_pending, attempt_number, error_code=AMBIGUOUS_PROVIDER_RESPONSE)
                    Note over SB: La RPC fuerza status=failed sin reintento automático
                end
            end
        end
    end
```

---

## 3. Contratos reales de las RPC (`010`) y discrepancias con diseños previos

La referencia técnica autoritativa es [`supabase/migrations/20261123001000_notification_events.sql`](../../supabase/migrations/20261123001000_notification_events.sql). Todas las llamadas desde n8n deben usar `POST http://supabase_kong_mazda-posventa-agent:8000/rest/v1/rpc/<nombre_rpc>` con cuerpo `{"p_payload": { ... }}` y la credencial `Supabase Local Service Role Auth` (`ptA9f6FyAcRt9hpa`). **Permisos:** `REVOKE ALL` para `public`, `anon` y `authenticated`; `GRANT EXECUTE` exclusivo a `service_role`.

### 3.1 `public.enqueue_confirmation_notification(p_payload jsonb)`
- **Cuándo se invoca:**
  - Al confirmar una cita (`mode = 'single'`), o
  - En ciclos de reconciliación (`mode = 'reconcile'`).
- **Parámetros (`p_payload`):**
  - `mode` (opcional, default `'single'`): `'single'` | `'reconcile'`.
  - En `mode = 'single'`:
    - Obligatorios: `request_id` (UUID), `appointment_id` (UUID).
    - Opcionales: `channel` (`'email' | 'telegram' | 'whatsapp' | 'web_panel'`), `template_version` (default `'confirm_v1'`), `correlation_id` (8..64 chars; default `'notif_' || ...`).
  - En `mode = 'reconcile'`:
    - Opcionales: `limit` (clamp `1..200`, default `50`), `template_version` (default `'confirm_v1'`).
- **Respuestas de éxito:**
  - Creación nueva (`single`): `{"ok": true, "http_status": 201, "idempotent_replay": false, "notification_id": "<uuid>", "status": "pending", "idempotency_key": "notif:appointment_confirmed:<appointment_id>:<channel>:<template_version>", "error": null}`.
  - Replay idempotente (`single`): `{"ok": true, "http_status": 200, "idempotent_replay": true, "notification_id": "<uuid>", "status": "<actual>", "idempotency_key": "...", "error": null}`.
  - Reconciliación (`reconcile`): `{"ok": true, "http_status": 200, "mode": "reconcile", "reconciled_count": <int>, "skipped_count": <int>, "error": null}`.
- **Errores reales:**
  - `400 VALIDATION_ERROR` (payload inválido, UUID faltante/inválido, `correlation_id` fuera de 8..64 chars)
  - `404 APPOINTMENT_NOT_FOUND` | `404 REQUEST_NOT_FOUND` | `404 CUSTOMER_NOT_FOUND`
  - `409 APPOINTMENT_REQUEST_MISMATCH` | `409 NOT_CONFIRMED` | `409 IDEMPOTENCY_CONFLICT`
  - `422 CONSENT_REQUIRED` (`privacy_notice_accepted_at IS NULL`)
  - `422 INVALID_CHANNEL` | `422 CHANNEL_NOT_AUTHORIZED` | `422 INVALID_RECIPIENT`

### 3.2 `public.claim_notification_for_processing(p_payload jsonb default '{}'::jsonb)`
- **Cuándo se invoca:** al inicio de cada iteración de procesamiento en Workflow `03`.
- **Parámetros (`p_payload`):**
  - `notification_id` (UUID, opcional: si se omite, reclama la notificación elegible más antigua por `created_at ASC` con `FOR UPDATE SKIP LOCKED`).
  - `ttl_seconds` (integer, opcional, clamp `10..900`, default `120`).
- **Elegibilidad en cola:** `status = 'pending'`, o `status = 'retry_pending'` con `next_retry_at IS NULL OR next_retry_at <= now()`, o `status = 'processing'` con `processing_expires_at < now()`.
- **Respuestas sin trabajo / bloqueo:**
  - `{"ok": true, "http_status": 200, "claimed": false, "reason": "NO_ELIGIBLE_NOTIFICATION", "error": null}` (incluye filas saltadas por `SKIP LOCKED`).
  - `reason: "ALREADY_HANDLED"` (si se pasó `notification_id` explícito en estado no elegible).
  - `reason: "MAX_ATTEMPTS_EXCEEDED"` (cambia a `status = 'failed'`).
  - `reason: "APPOINTMENT_NOT_CONFIRMED"` (si `service_requests` o `appointments` dejaron de ser `'confirmed'`, cambia a `status = 'cancelled'`).
- **Respuesta de éxito (`claimed: true`):**
  - Devuelve `notification`: `notification_id`, `event_type`, `request_id`, `appointment_id`, `channel`, `recipient_reference` (`cust_ref:<customer_id>`), `idempotency_key`, `template_version`, `correlation_id`, `attempt_number` (token de intento), `max_attempts`, y `payload_summary` (`request_number`, `dealer_name`, `confirmation_code`, `slot_starts_at`, `slot_ends_at`).
- **Errores reales:** `400 VALIDATION_ERROR` (`notification_id` inválido).

### 3.3 `public.record_notification_result(p_payload jsonb)`
- **Cuándo se invoca:** inmediatamente después del intento de envío (éxito, fallo o cancelación), o ante eventos futuros de `delivered`/`read`.
- **Parámetros (`p_payload`):**
  - Obligatorios: `notification_id` (UUID), `target_status` (`'sent' | 'retry_pending' | 'failed' | 'cancelled' | 'delivered' | 'read'`).
  - Opcionales: `attempt_number` (token recibido del `claim`; obligatorio operativamente en Workflow `03` para proteger contra workers obsoletos), `provider_message_id`, `error_code` (normalizado a mayúsculas), `error_message_sanitized` (truncado a `240` caracteres en SQL), `retry_delay_seconds` (clamp `5..3600`, default `60`).
- **Reglas clave implementadas:**
  - Si `status = 'processing'` y `attempt_number <> attempt_count` → `409 STALE_WORKER_ATTEMPT`.
  - Si `target_status = 'retry_pending'` y `error_code = 'AMBIGUOUS_PROVIDER_RESPONSE'` → la RPC fuerza `status = 'failed'` (sin reintento automático).
  - Si `target_status = 'retry_pending'` y `attempt_count >= max_attempts` → fuerza `status = 'failed'`.
  - Permite rebote asíncrono `sent -> failed`, pero prohíbe saltos como `processing -> read` (`409 INVALID_STATE_TRANSITION`).
  - Nunca modifica `appointments` ni `service_requests`.

### 3.4 Discrepancias detectadas entre documentos de diseño (`8.7.1`/`8.7.3`) y SQL (`010`)
1. **Códigos de error en `enqueue`:** `notification-persistence-design.md` §8 citaba `INVALID_STATE` y `INVALID_CHANNEL_OR_RECIPIENT`; el SQL real `010` emite `NOT_CONFIRMED`, `APPOINTMENT_REQUEST_MISMATCH`, `INVALID_CHANNEL`, `CHANNEL_NOT_AUTHORIZED` e `INVALID_RECIPIENT`.
2. **Códigos en `claim` y `record`:** el diseño §4 mencionaba `ALREADY_PROCESSING`, `ALREADY_SENT` y `LOCK_EXPIRED_AMBIGUOUS`; el SQL real `010` implementa `FOR UPDATE SKIP LOCKED` con razones `NO_ELIGIBLE_NOTIFICATION`, `ALREADY_HANDLED`, `MAX_ATTEMPTS_EXCEEDED`, `APPOINTMENT_NOT_CONFIRMED` y protección `STALE_WORKER_ATTEMPT`.
3. **Sufijo de `idempotency_key`:** `notification-flow-design.md` §4 mostraba `:v1`; el SQL real `010` usa `:<template_version>` (default `:confirm_v1`).
4. **Resolución del correo destinatario:** `claim_notification_for_processing` devuelve `recipient_reference` (`cust_ref:<customer_id>`) sin `email` ni `phone` para evitar PII en logs de cola; por ello, Workflow `03` debe consultar `GET /rest/v1/customers?id=eq.<uuid>` en memoria justo antes de enviar a Inbucket/Mailpit.
5. **Contenedor de correo local:** `supabase_inbucket_mazda-posventa-agent` ejecuta `public.ecr.aws/supabase/mailpit:v1.31.3` (API/UI en `54324->8025`, SMTP interno en `1025`).

---

## 4. Diseño de nodos del Workflow 03 (`Mazda Posventa - Notification Processing DEV`)

### 4.1 Decisión sobre subworkflow
- **Decisión:** en Etapa 2 inicial, **mantener un único workflow autocontenido con bucle controlado (`Split in Batches` o iteración por índice)** en lugar de extraer un subworkflow separado.
- **Justificación (según `AGENTS.md` — *"No crear agentes múltiples si un flujo único cubre el caso"*):** el procesamiento por notificación consta de `4` pasos lineales (`claim` → lectura de destinatario → `Send Email` → `record_notification_result`). Dividirlo en dos workflows añadiría latencia de arranque por ítem y fragmentaría la trazabilidad en esta etapa DEV; si en el futuro se agregan múltiples canales (Telegram, WhatsApp), podrá extraerse un subworkflow por canal.

### 4.2 Tabla de nodos propuestos (capacidades verificadas en n8n `2.47.5`)

| # | Nombre propuesto | Tipo de nodo n8n | Propósito | Entrada / Salida | Manejo de errores y continuación |
|---|---|---|---|---|---|
| 1 | `Manual Trigger DEV` | `n8n-nodes-base.manualTrigger` | Arranque manual controlado en desarrollo (`active: false`) | Disparo vacío → pasa a parámetros | Sin estado externo |
| 2 | `Set Run Parameters` | `n8n-nodes-base.set` | Definir `mode` (`process` \| `reconcile`), `batch_limit` (`1..20`, default `10`), `ttl_seconds` (`120`), `notification_id` opcional y `run_correlation_id` | Entrada manual → objeto normalizado | Clamp defensivo en expresiones |
| 3 | `Optional Reconcile Check` | `n8n-nodes-base.if` | Enrutar si `mode === 'reconcile'` antes de procesar cola | `{mode}` → rama true (reconcile) / false (process) | Continúa hacia `Claim` tras reconciliar |
| 4 | `RPC Reconcile Confirmed` | `n8n-nodes-base.httpRequest` v4.5 | Invocar `POST /rest/v1/rpc/enqueue_confirmation_notification` con `mode: 'reconcile'` (`Supabase Local Service Role Auth`) | `{limit}` → `{reconciled_count, skipped_count}` | `onError: continueRegularOutput`; si falla HTTP, registra en resumen sin abortar citas |
| 5 | `Build Batch Slots` | `n8n-nodes-base.code` | Generar lista de `1..batch_limit` iteraciones para reclamo seguro uno por uno | `{batch_limit}` → N ítems índice | Límite duro `<= 20` por ejecución |
| 6 | `Loop Over Batch` | `n8n-nodes-base.splitInBatches` v3 | Iterar secuencialmente `1` ítem por ciclo (`batchSize = 1`) evitando ráfagas | Índice → ítem actual / salida `done` | Al terminar o al detectar `claimed=false`, pasa a resumen |
| 7 | `RPC Claim Notification` | `n8n-nodes-base.httpRequest` v4.5 | Invocar `POST /rest/v1/rpc/claim_notification_for_processing` (`ttl_seconds`, `notification_id` opcional) | Parámetros → `{claimed, reason, notification}` | `onError: continueRegularOutput`; error HTTP corta ciclo y registra fallo |
| 8 | `IF Claimed` | `n8n-nodes-base.if` | Continuar solo si `claimed === true`; si `claimed === false`, saltar envío | Resultado `claim` → true / false (`done`) | Si `NO_ELIGIBLE_NOTIFICATION`, sale del bucle hacia resumen |
| 9 | `Fetch Recipient In Memory` | `n8n-nodes-base.httpRequest` v4.5 | `GET /rest/v1/customers?id=eq.<uuid>&select=email,preferred_contact_channel,privacy_notice_accepted_at` (`service_role`) | `recipient_reference` → `{email, consent}` | `neverError: true`; si falta email o consentimiento, marca `cancelled` en nodo 13 |
| 10 | `Validate & Render Email` | `n8n-nodes-base.code` | Revalidar `channel === 'email'`, `privacy_notice_accepted_at != null`, email no vacío; construir asunto y cuerpo sin síntomas ni PII en logs | `payload_summary` + `customer` → `{valid, to, subject, text, cancel_reason}` | Si inválido, enruta directo a `RPC Record Result` (`cancelled`) |
| 11 | `IF Valid To Send` | `n8n-nodes-base.if` | Separar ítems válidos para envío de ítems a cancelar | `{valid}` → true (SMTP) / false (record `cancelled`) | Evita envío sin consentimiento |
| 12 | `Send Email via Mailpit` | `n8n-nodes-base.emailSend` v2.1 | Enviar correo SMTP local (`supabase_inbucket_mazda-posventa-agent:1025`) con credencial dedicada `Mazda Posventa Local Mailpit SMTP` (sin tocar la credencial compartida `SMTP account`) | `{to, subject, text}` → `{messageId}` o error SMTP | `onError: continueRegularOutput`, timeout explícito (`10s`); nunca detiene el workflow |
| 13 | `Classify Delivery Result` | `n8n-nodes-base.code` | Mapear salida de nodo 12 (o nodo 10): `sent`, `retry_pending`, o `retry_pending` + `AMBIGUOUS_PROVIDER_RESPONSE` ante timeout/corte | Resultado SMTP → payload exacto para `record_notification_result` incluyendo `attempt_number` | Sanitiza mensaje de error (`<= 240` chars, sin correos/tokens) |
| 14 | `RPC Record Result` | `n8n-nodes-base.httpRequest` v4.5 | Invocar `POST /rest/v1/rpc/record_notification_result` (`notification_id`, `target_status`, `attempt_number`, `provider_message_id`, `error_code`, `error_message_sanitized`) | Payload clasificado → `{ok, status}` | `onError: continueRegularOutput`; si falla el registro, conserva `sanitized_log` y el TTL recuperará si sigue `processing` |
| 15 | `Build Sanitized Summary` | `n8n-nodes-base.code` | Agregar contadores (`claimed`, `sent`, `retry_pending`, `failed`, `cancelled`, `reconciled`) sin emails ni nombres | Salida `done` de `Loop Over Batch` → resumen final JSON | Trazabilidad por `correlation_id` |

---

## 5. Integración con Inbucket / Mailpit local

### 5.1 Configuración verificada del entorno
- **Contenedor:** `supabase_inbucket_mazda-posventa-agent`
- **Imagen real:** `public.ecr.aws/supabase/mailpit:v1.31.3`
- **Red Docker compartida con `n8n`:** `supabase_network_mazda-posventa-agent`
- **Puertos expuestos en contenedor:** `1025/tcp` (SMTP), `8025/tcp` (UI/API HTTP), `1110/tcp` (POP3).
- **Puerto publicado al host macOS:** `0.0.0.0:54324->8025/tcp` (`http://127.0.0.1:54324`). El puerto `1025` no está publicado al host, por lo que `n8n` se conecta por red Docker interna.

### 5.2 Protocolo recomendado y conexión
- **Protocolo recomendado:** **SMTP interno** mediante `n8n-nodes-base.emailSend` v2.1 hacia `supabase_inbucket_mazda-posventa-agent:1025` (SSL/TLS deshabilitado, sin autenticación en Mailpit local, reutilizando el tipo de credencial `smtp` sin guardar secretos en el JSON del workflow).
- **Justificación:** Mailpit recibe mensajes reales por SMTP (`1025/tcp`) y devuelve un `messageId` estándar en el `250 OK`; su API REST (`:8025/api/v1/...`) sirve para **inspección/verificación QA** (`GET /api/v1/messages`, `GET /api/v1/message/{ID}`), no como endpoint de envío transaccional.
- **Aislamiento:** no enviar jamás a dominios externos; los correos sintéticos usarán únicamente dominios reservados (`.invalid`, p. ej. `*.example.invalid`).

### 5.3 Formato del correo simulado y verificación QA
- **Asunto:** `Confirmación de cita Mazda - {{confirmation_code}}`
- **Cuerpo mínimo permitido:** número de solicitud (`request_number`), sucursal (`dealer_name`), código de confirmación (`confirmation_code`), fecha/hora de inicio y fin (`slot_starts_at`, `slot_ends_at`). **Prohibido incluir síntomas mecánicos, diagnósticos o notas clínicas.**
- **Comprobación QA:** consultar `http://127.0.0.1:54324/api/v1/messages` (desde host) y validar `Subject`, `To` y `Snippet` sin exponer PII en logs de Git/evidencia.
- **Límite técnico (`sent` vs `delivered`/`read`):** Mailpit **únicamente confirma aceptación SMTP (`sent`)**. No implementa webhooks de rebote SMTP reales ni confirmaciones de entrega al buzón final (`delivered`) ni lectura (`read`). Por lo tanto, Workflow `03` solo transiciona a `sent` tras `250 OK`; `delivered` y `read` quedan reservados para proveedores futuros con callbacks verificados (o pruebas controladas de transición en API).

---

## 6. Estrategia de reintentos, idempotencia y recuperación

| Escenario | Comportamiento de Workflow 03 y RPC `010` | ¿Recuperable automáticamente? |
|---|---|---|
| **Inbucket/Mailpit no disponible (`ECONNREFUSED`)** | Nodo 13 clasifica como `target_status = 'retry_pending'`, `error_code = 'UPSTREAM_UNAVAILABLE'`, `retry_delay_seconds = 60` | Sí, hasta `max_attempts` (`3`) |
| **Error SMTP `4xx` / `5xx` explícito** | `target_status = 'retry_pending'` con `error_code = 'SMTP_DELIVERY_ERROR'` (mensaje sanitizado `<= 240` chars) | Sí, hasta `max_attempts` (`3`), luego `failed` |
| **Timeout tras enviar petición (`ETIMEDOUT` / corte de socket)** | Nodo 13 envía `target_status = 'retry_pending'` con `error_code = 'AMBIGUOUS_PROVIDER_RESPONSE'` | **No:** `record_notification_result` fuerza `status = 'failed'` para evitar envío doble sin revisión humana |
| **Error al registrar resultado en Supabase** | Workflow `03` no reenvía el correo; el evento queda en `processing` hasta vencer `processing_expires_at` (`ttl_seconds = 120`) | Sí, por recuperación de TTL en `claim` (o revisión manual si hubo envío previo) |
| **Trabajador interrumpido tras `claim`** | Al expirar `processing_expires_at < now()`, la siguiente llamada a `claim_notification_for_processing` recupera la fila incrementando `attempt_count` | Sí (`attempt_count < max_attempts`) |
| **Resultado tardío de trabajador obsoleto** | `record_notification_result` compara `attempt_number` recibido vs `attempt_count` actual y rechaza con `409 STALE_WORKER_ATTEMPT` | Protegido por token de intento |
| **Cita cancelada antes de enviar** | `claim_notification_for_processing` revalida `sr.status = 'confirmed' AND appt.status = 'confirmed'` y marca `cancelled` (`APPOINTMENT_NOT_CONFIRMED`) | Terminal (`cancelled`), no reenvía |
| **Reejecución de Workflow 03** | `enqueue` es idempotente por `uq_notification_events_idempotency_key`; `claim` usa `FOR UPDATE SKIP LOCKED` y nunca reclama filas `sent`/`delivered`/`read`/`failed`/`cancelled` | Seguro ante reejecución |

---

## 7. Seguridad y privacidad

1. **Sin `service_role` en navegador ni en JSON versionado:** el JSON exportado de Workflow `03` solo referenciará el nombre/ID lógico de credencial local en n8n (`Supabase Local Service Role Auth`), sin incrustar llaves ni tokens.
2. **Minimización de PII en logs:** `notification_events` y `claim_notification_for_processing` no almacenan `email` ni `phone`; `Fetch Recipient In Memory` resuelve el correo únicamente para el nodo `Send Email`, y `Build Sanitized Summary` omite direcciones de correo, nombres completos y síntomas.
3. **Sin intervención de Gemini/LLM:** ningún modelo decide destinatarios, canales, plantillas ni estados de cita/notificación.
4. **Validación estricta de consentimiento y canal:** verificados tanto en `enqueue` como en `Validate & Render Email` antes de disparar SMTP.
5. **Aislamiento de red:** Mailpit local no tiene salida SMTP hacia Internet.

---

## 8. Propuesta de Scheduler y Reconciliación (pendiente de implementación)

- **Capacidad SQL ya implementada:** `public.enqueue_confirmation_notification('{"mode":"reconcile","limit":50}'::jsonb)` localiza citas `confirmed` + solicitudes `confirmed` sin registro `'appointment_confirmed'` en `notification_events` y las encola idempotentemente.
- **Programación n8n aún pendiente (Etapa 2 posterior):**
  - **Frecuencia recomendada:** cada **5 minutos** mediante `n8n-nodes-base.scheduleTrigger` v1.4 (activado únicamente tras validar ejecución manual `NTF-01`..`NTF-10`).
  - **Tamaño de lote:** `reconcile_limit = 50`, `process_batch_limit = 10` por ciclo para proteger Supabase local.
  - **Prevención de solapamiento:** el propio `FOR UPDATE SKIP LOCKED` en `claim` y `ON CONFLICT (idempotency_key) DO NOTHING` en `enqueue` garantizan seguridad ante ciclos solapados; adicionalmente configurar en n8n `executionTimeout = 120s` y política de concurrencia controlada cuando se active.
  - **Trazabilidad:** cada ciclo genera `correlation_id` con prefijo `reconcile_sched_<timestamp>` y registra `reconciled_count`, `skipped_count` y resumen de envíos.

---

## 9. Matriz de pruebas futura `NTF-01` a `NTF-10` (no ejecutada)

| ID | Escenario | Preparación | Ejecución | Resultado esperado | Evidencia a conservar |
|---|---|---|---|---|---|
| `NTF-01` | Confirmación y generación de evento | Cita y solicitud sintéticas `confirmed` + consentimiento | Invocar `enqueue_confirmation_notification` (`single`) | HTTP `201`, fila `pending` con `idempotency_key` determinista | Respuesta JSON RPC |
| `NTF-02` | Envío simulado exitoso a Mailpit | Evento `pending` de `NTF-01` | Ejecutar Workflow `03` manual (`mode = process`) | `claim` → SMTP `250 OK` → `record` (`sent`, `provider_message_id`); cita sigue `confirmed` | Ejecución n8n + captura/JSON Mailpit `:54324` |
| `NTF-03` | Idempotencia ante reejecución | Evento ya en `sent` de `NTF-02` | Reejecutar `enqueue` y luego Workflow `03` | `enqueue` devuelve `200 idempotent_replay: true`; `claim` devuelve `NO_ELIGIBLE_NOTIFICATION`; `1` solo correo en Mailpit | Conteo Mailpit = `1` + JSON RPC |
| `NTF-04` | Ausencia de consentimiento | Cliente con `privacy_notice_accepted_at IS NULL` | Invocar `enqueue` (y probar defensa en nodo 10 si existiera evento) | `enqueue` rechaza `422 CONSENT_REQUIRED`; `0` correos enviados | Respuesta `422` + `0` mensajes |
| `NTF-05` | Cita deja de estar confirmada | Evento `pending`; cambiar cita/solicitud a `cancelled` | Ejecutar Workflow `03` manual | `claim` marca `cancelled` (`APPOINTMENT_NOT_CONFIRMED`); `0` correos | Fila `notification_events.status = 'cancelled'` |
| `NTF-06` | Mailpit/Inbucket no disponible | Detener `supabase_inbucket_mazda-posventa-agent` temporalmente | Ejecutar Workflow `03` manual con evento `pending` | `record` marca `retry_pending` (`UPSTREAM_UNAVAILABLE`), `next_retry_at` fijado; cita permanece `confirmed` | Estado BD `retry_pending` + `appointments.status = 'confirmed'` |
| `NTF-07` | Error de envío y reintento controlado | Evento `retry_pending` vencido; restaurar Mailpit | Ejecutar Workflow `03` manual | `claim` entrega `attempt_number = 2` → SMTP OK → `sent` | Ejecución n8n (`attempt_number = 2`) |
| `NTF-08` | Respuesta ambigua del proveedor | Simular timeout/corte SMTP (`AMBIGUOUS_PROVIDER_RESPONSE`) | Ejecutar rama de error de Workflow `03` | `record_notification_result` fuerza `status = 'failed'` sin reintento automático | Fila `status = 'failed'`, `last_error_code = 'AMBIGUOUS_PROVIDER_RESPONSE'` |
| `NTF-09` | Recuperación de procesamiento vencido | Fila en `processing` con `processing_expires_at < now()` | Ejecutar Workflow `03` manual | `claim` recupera fila incrementando `attempt_count` y completa envío | Fila final `sent` con `attempt_count` incrementado |
| `NTF-10` | Reconciliación de cita sin evento | Cita `confirmed` sin fila en `notification_events` | Ejecutar Workflow `03` (`mode = 'reconcile'`) | `enqueue(reconcile)` crea evento (`reconciled_count = 1`) y el flujo lo procesa hasta `sent` | Respuesta `reconciled_count = 1` + correo en Mailpit |

---

## 10. Riesgos y decisiones pendientes

1. **Disparo desde Workflow `02` vs. polling/reconciliación:** queda pendiente decidir en Etapa 2 si Workflow `02` (`SHoMcRAQzd7H16ZX`) invocará `enqueue_confirmation_notification` inmediatamente tras `process_advisor_decision` (recomendado para baja latencia) o si todo entrará por reconciliación.
2. **Canal `telegram` / `whatsapp`:** fuera del alcance inicial de Etapa 2 (solo `email` simulado en Mailpit).
3. **Riesgo `B-03`:** `access_token` en `sessionStorage` en el Panel Asesor sigue pendiente e independiente.

---

## 11. Criterios de aceptación para la futura implementación (Etapa 2)

1. Workflow `03` creado en n8n local con `active: false` y exportado sanitizado a `n8n/workflows/` sin credenciales ni PII.
2. Uso exclusivo de `Supabase Local Service Role Auth` en n8n y SMTP interno `supabase_inbucket_mazda-posventa-agent:1025`.
3. Ejecución y aprobación documentada de `NTF-01`..`NTF-10` en Supabase local + Mailpit (`:54324`).
4. `appointments` y `service_requests` sin alteración ante cualquier fallo de notificación.
5. `0` correos enviados a Internet y `0` secretos en el repositorio.
