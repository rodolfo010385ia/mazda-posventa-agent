# Diseño Técnico del Flujo de Notificaciones de Confirmación (`notify_customer_confirmation`)

> Prototipo académico `mazda-posventa-agent`. Documento exclusivamente de análisis y diseño (`TAREA 8.7.1`). No implementa código, no crea tablas ni migraciones, no modifica workflows ni envía notificaciones reales.

---

## 1. Objetivo y alcance

### 1.1 Propósito
Definir la arquitectura, el contrato JSON, el ciclo de vida independiente, la estrategia de idempotencia, los controles de privacidad y el manejo de fallas del flujo `notify_customer_confirmation`, encargado de notificar al cliente cuando una cita de servicio ha sido confirmada y persistida en Supabase.

### 1.2 Principio fundamental (desacoplamiento de cita)
**La notificación nunca determina ni modifica el estado de la cita.**
1. El asesor autoriza la cita mediante Workflow `02` (`SHoMcRAQzd7H16ZX`).
2. `process_advisor_decision` (`009`) persiste `appointments` (`status = 'confirmed'`) y actualiza `service_requests` (`status = 'confirmed'`).
3. Únicamente cuando `notify_customer_confirmation === true` (las 5 condiciones de confirmación presentes y `!idempotent_replay`), se emite o encola el evento de notificación pendiente.
4. Si la entrega falla, caduca o el proveedor responde con error/timeout, **la cita y la solicitud permanecen `confirmed`**; nunca se revierte ni cancela una cita por un fallo de notificación.

### 1.3 Clasificación de elementos
- **Aprobado (existente):** `process_advisor_decision` (`009`), Workflow `02` (`notify_customer_confirmation` calculado tras las 5 condiciones y `!idempotent_replay`), `customers` (`preferred_contact_channel`, `privacy_notice_accepted_at`, `terms_accepted_at`), `supabase_inbucket_mazda-posventa-agent` local para pruebas sin red externa.
- **Propuesto (en este documento):** sub-workflow dedicado `03 - Notificación al Cliente`, contrato JSON `notify_customer_confirmation`, máquina de estados independiente y tabla/RPC futura de auditoría `notification_events`.
- **Pendiente de autorización:** creación de tabla/migración `010`, elección definitiva del canal simulado inicial y activación de cualquier envío real.

---

## 2. Diagrama de arquitectura

```mermaid
flowchart LR
    W02["Workflow 02: Aprobación Humana (SHoMcRAQzd7H16ZX)"] -->|"Si notify_customer_confirmation = true"| Q["Cola / Evento Pendiente (notification_events)"]
    Q -->|"Disparo controlado"| NOTIF["Workflow 03 (Propuesto): Notificación Cliente"]
    NOTIF -->|"1. Revalidar cita y solicitud confirmed"| SB["Supabase Local (PostgreSQL + RPC)"]
    NOTIF -->|"2. Validar canal, consentimiento y lock idempotente"| SB
    NOTIF -->|"3. Construir plantilla sin síntomas ni PII extra"| NOTIF
    NOTIF -->|"4. Envío simulado / canal autorizado"| PROV["Proveedor Simulado (Inbucket / Mock / Log)"]
    PROV -->|"Resultado (sent / timeout / error)"| NOTIF
    NOTIF -->|"5. Registrar resultado y auditoría"| SB
    NOTIF -->|"Si fallo ambiguo o agotados reintentos"| ESC["Revisión Manual / Alerta Interna"]
```

### Responsabilidades por componente
- **Workflow `02` (`SHoMcRAQzd7H16ZX`):** calcula `notify_customer_confirmation` de forma determinista; solo dispara la notificación cuando `hasVerifiedAppointment && !idempotentReplay`.
- **Supabase (RPC futura propuesta):** fuente única de verdad; revalida que `service_requests.status = 'confirmed'` y `appointments.status = 'confirmed'`, verifica consentimiento/canal válido, aplica bloqueo idempotente único y registra `notification_events`.
- **Workflow `03` (propuesto):** orquesta la lectura mínima, construcción de plantilla sanitizada, llamada al proveedor simulado y actualización del estado de la notificación.
- **Gemini / LLM:** **sin participación**; nunca decide confirmaciones, no redacta destinatarios ni autoriza envíos.

---

## 3. Secuencia de procesamiento

```mermaid
sequenceDiagram
    participant W02 as Workflow 02 (Aprobación)
    participant W03 as Workflow 03 (Notificación)
    participant DB as Supabase (RPC / Persistencia)
    participant CH as Canal Simulado (Inbucket / Mock)

    W02->>W03: Evento confirmación (request_id, appointment_id, correlation_id)
    W03->>DB: Validar estado persistido (sr.status='confirmed', appt.status='confirmed')
    DB-->>W03: Datos mínimos (folio, fecha/hora slot, código, sucursal, recipient_reference, canal, consentimiento)
    W03->>DB: Adquirir lock idempotente (pending/retry_pending -> processing)
    alt Estado inválido, cita cancelada o sin consentimiento
        W03->>DB: Marcar notification = cancelled / failed (sin tocar cita)
    else Válido para envío
        W03->>W03: Construir mensaje desde plantilla versionada (sin síntomas)
        W03->>CH: Enviar notificación simulada
        alt Aceptado por proveedor
            CH-->>W03: provider_message_id (HTTP 2xx)
            W03->>DB: Actualizar notification = sent (no asumir delivered)
        else Timeout o error transitorio
            CH-->>W03: Timeout / 5xx
            W03->>DB: Actualizar notification = retry_pending (o failed si agota reintentos)
        else Respuesta ambigua (conexión cortada tras envío)
            W03->>DB: Actualizar notification = failed_ambiguous (requiere revisión manual)
        end
    end
```

---

## 4. Contrato JSON conceptual (`notify_customer_confirmation`)

```json
{
  "contract_version": "1.0",
  "notification_id": "9f1c2e3a-4b5d-4e6f-8a9b-0c1d2e3f4a5b",
  "event_type": "appointment_confirmed",
  "request_id": "86100000-0000-4000-8000-000000000201",
  "appointment_id": "59c53b7b-2b99-4898-957b-f5aded30828d",
  "channel": "email",
  "recipient_reference": "cust_ref:86100000-0000-4000-8000-000000000301",
  "idempotency_key": "notif:appointment_confirmed:59c53b7b-2b99-4898-957b-f5aded30828d:email:v1",
  "template_version": "confirm_v1",
  "correlation_id": "ui_86100000_mwswiiyr_6u24e8p4",
  "created_at": "2026-11-23T06:45:00Z",
  "payload_summary": {
    "request_number": "REQ-T8610-A",
    "dealer_name": "Mazda Test 064",
    "confirmation_code": "CONF-SYN064-59C53B7B",
    "slot_starts_at": "2026-12-05T15:00:00Z",
    "slot_ends_at": "2026-12-05T16:00:00Z"
  }
}
```

### Reglas del contrato
1. **Sin PII en identificadores ni logs:** `recipient_reference` referencia al `customer_id` persistido; nunca se incluyen teléfonos, correos ni nombres completos en `idempotency_key`, `correlation_id` ni `sanitized_log`.
2. **Precondiciones obligatorias antes de enviar:**
   - `appointments` existe con `id = appointment_id`, `request_id = request_id` y `status = 'confirmed'`.
   - `service_requests` existe con `id = request_id` y `status = 'confirmed'`.
   - El destinatario tiene `preferred_contact_channel` válido y dato de contacto no vacío en `customers` (resuelto solo en el paso de envío en memoria).
   - Existe base de contacto / consentimiento documentado (`privacy_notice_accepted_at` y `terms_accepted_at` presentes o política explícita para mensajes transaccionales).
   - No existe otro registro `sent`, `delivered`, `read` o `processing` para la misma `idempotency_key`.

---

## 5. Modelo de estados independiente

El estado de la notificación vive separado de `service_requests.status` y `appointments.status`:

| Estado | Significado | ¿Permite reintento? | Siguientes estados válidos |
| :--- | :--- | :---: | :--- |
| `pending` | Evento creado tras confirmación; aún no procesado | Sí | `processing`, `cancelled` |
| `processing` | Lock adquirido por un worker de notificación | No (en curso) | `sent`, `retry_pending`, `failed`, `cancelled` |
| `retry_pending` | Fallo transitorio (`5xx`/timeout claro antes de entrega); en espera de backoff | Sí (con límite) | `processing`, `failed`, `cancelled` |
| `sent` | Proveedor aceptó la solicitud de envío (`2xx` + `provider_message_id`). **No equivale a entrega.** | No | `delivered`, `failed` *(si rebote asíncrono)* |
| `delivered` | Proveedor confirmó entrega en destino (webhook de estado) | No | `read` |
| `read` | Canal confirmó lectura por el cliente | No | *(terminal)* |
| `failed` | Fallo permanente (destinatario inválido, sin consentimiento, reintentos agotados o fallo ambiguo) | No automático (requiere revisión manual) | `pending` *(solo reenvío manual auditado)* |
| `cancelled` | Cita cancelada o solicitud ya no `confirmed` antes del envío | No | *(terminal)* |

**Distinción obligatoria:** `sent` indica únicamente aceptación de la API del proveedor; `delivered` y `read` solo se marcan si el proveedor emite confirmación explícita.

---

## 6. Estrategia de idempotencia y prevención de duplicados

1. **Clave determinista estable:** `notif:<event_type>:<appointment_id>:<channel>:<template_version>` (sin timestamps variables ni PII).
2. **Restricción única en persistencia:** índice único propuesto `uq_notification_events_idempotency_key` sobre `idempotency_key` (y bloqueo `FOR UPDATE` al pasar `pending`/`retry_pending` → `processing`).
3. **Concurrencia:** dos workers simultáneos compiten por `FOR UPDATE`; solo uno transiciona a `processing` y ejecuta el envío; el segundo detecta `processing`/`sent` y aborta sin duplicar.
4. **Timeout y respuestas ambiguas:**
   - Si el timeout ocurre **antes** de recibir confirmación y el proveedor **no** ofrece endpoint de consulta por `idempotency_key`/`correlation_id`, **no** reintentar automáticamente de forma ciega: marcar como `failed` con subcódigo `AMBIGUOUS_PROVIDER_RESPONSE` y escalar a revisión manual para evitar enviar dos mensajes al cliente.
   - Si el proveedor soporta consulta de estado o idempotencia nativa por clave, reconciliar antes de reintentar.
5. **Reconciliación:** una tarea periódica (futura) revisa registros atascados en `processing` más allá del TTL (`> 2 min`) para pasarlos a `retry_pending` (si es seguro) o `failed` para revisión manual.

---

## 7. Comparación de canales candidatos

| Criterio | Correo electrónico | Telegram | WhatsApp | Notificación en panel / chat web |
| :--- | :--- | :--- | :--- | :--- |
| **Facilidad de prototipo** | **Alta** (Inbucket SMTP ya corre en Docker local `:54324`) | Media (requiere bot token y `chat_id` sintético) | Baja (requiere Meta Business / Twilio sandbox) | **Muy alta** (0 proveedores externos, persistido en BD local) |
| **Consentimiento** | Aviso de privacidad / términos (`privacy_notice_accepted_at`) | Opt-in explícito al iniciar chat con el bot | Opt-in estricto requerido por políticas de Meta | Implícito en la sesión/solicitud activa |
| **Credenciales** | SMTP local sin credenciales reales (Inbucket) | Token de bot (secreto en n8n) | Token API + App Secret (secreto en n8n) | JWT / RLS existente |
| **Costos y límites** | Gratuito en Inbucket local | Gratuito (rate limits de Telegram Bot API) | De pago por conversación tras cuota | Gratuito (sin límites externos) |
| **Confirmación de entrega** | `sent` (SMTP 250); `delivered` solo con webhooks de proveedor comercial | `sent` (respuesta `ok: true` con `message_id`) | `sent`, `delivered` y `read` vía webhooks | Estado directo en consulta de usuario |
| **Riesgos de PII** | Expone correo si no se protege en logs | Expone `telegram_chat_id` | Expone teléfono E.164 | Mínimo (usa folio y sesión) |
| **Adecuación académica** | **Óptima para pruebas SMTP locales (Inbucket)** | Buena como canal secundario opcional | Innecesaria en fase académica inicial | **Óptima para trazabilidad y estado sin riesgo externo** |

**Recomendación inicial:** combinar **registro simulado en panel/persistencia local** como canal base determinista y **Correo electrónico sintético vía Inbucket local (`supabase_inbucket_mazda-posventa-agent:54324`)** para pruebas de entrega sin red externa ni datos reales.

---

## 8. Seguridad y privacidad

- **Minimización de datos:** el mensaje de confirmación incluye exclusivamente folio (`request_number`), sucursal (`dealer_name`), fecha/hora del horario y `confirmation_code`. **Prohibido incluir síntomas mecánicos** (`customer_description`, `symptom_data`, `ai_triage`).
- **Aislamiento vehículo–contacto:** no revelar placas, VIN ni historial del vehículo a un contacto que no sea el titular/autorizado validado en `customers` / `vehicle_customer_relationships`.
- **Protección de teléfonos y correos:** nunca registrar `email` ni `phone` en `sanitized_log`, `error_logs` ni mensajes de error HTTP.
- **Separación de secretos:** las credenciales SMTP/Bot viven exclusivamente en el gestor de credenciales de n8n, nunca en `frontend/` ni en Git.
- **Anti-prompt-injection:** el destinatario y el contenido se obtienen exclusivamente de filas persistidas en Supabase, jamás de texto libre del usuario ni de salidas de Gemini.
- **Riesgo `B-03` vigente:** `access_token` en `sessionStorage` del panel del asesor permanece documentado como riesgo independiente y pendiente.

---

## 9. Manejo de fallas (preservando la cita)

| Escenario | Acción del flujo de notificación | Estado notificación | Estado de cita / solicitud |
| :--- | :--- | :--- | :--- |
| Proveedor no disponible (`503`/`ECONNREFUSED`) | Registrar error sanitizado; programar backoff | `retry_pending` (o `failed` al agotar) | Permanece **`confirmed`** |
| Timeout de red | Si proveedor no reconcilia idempotencia → revisión manual | `failed` (`AMBIGUOUS_PROVIDER_RESPONSE`) | Permanece **`confirmed`** |
| Error de autenticación con proveedor (`401`/`403`) | No reintentar en bucle; alertar configuración | `failed` (`PROVIDER_AUTH_ERROR`) | Permanece **`confirmed`** |
| Destinatario inválido (`400`/sin email/phone) | Abortar envío; registrar motivo sin PII | `failed` (`INVALID_RECIPIENT`) | Permanece **`confirmed`** |
| Ausencia de consentimiento | Bloquear envío antes de llamar al proveedor | `failed` (`CONSENT_REQUIRED`) | Permanece **`confirmed`** |
| Cita cancelada antes del envío | Abortar envío tras revalidar `appointments.status` | `cancelled` | `cancelled` (estado real en BD) |
| Solicitud no `confirmed` | Abortar envío tras revalidar `service_requests.status` | `cancelled` | Conserva su estado actual |
| Notificación duplicada (`idempotency_key` existente) | Omitir envío y devolver no-op idempotente | Sin cambio (`sent`/`delivered`) | Permanece **`confirmed`** |
| Error al persistir resultado de envío en BD | Log sanitizado de error de auditoría; no reenviar proveedor | `processing` → reconciliación | Permanece **`confirmed`** |

---

## 10. Matriz de pruebas futuras (propuesta — no ejecutada)

| ID | Escenario propuesto | Resultado esperado | Estado |
|---|---|---|---|
| `NTF-01` | Notificación válida simulada (cita `confirmed`, consentimiento válido) | Pasa a `sent` en Inbucket/mock; `0` PII en logs | Propuesto |
| `NTF-02` | Solicitud en `pending_approval` (no `confirmed`) | Bloqueada (`cancelled`); `0` envíos | Propuesto |
| `NTF-03` | `appointment_id` inexistente o de otra solicitud | Rechazada; `0` envíos | Propuesto |
| `NTF-04` | Cliente sin consentimiento (`privacy_notice_accepted_at IS NULL`) | Marcada `failed` (`CONSENT_REQUIRED`); cita sigue `confirmed` | Propuesto |
| `NTF-05` | Destinatario inválido o vacío | Marcada `failed` (`INVALID_RECIPIENT`); cita sigue `confirmed` | Propuesto |
| `NTF-06` | Doble ejecución concurrente del mismo evento | `1` solo envío; segundo aborta por lock/índice único | Propuesto |
| `NTF-07` | Timeout simulado hacia proveedor | Marcada `retry_pending` o `failed` (`AMBIGUOUS_PROVIDER_RESPONSE`); cita sigue `confirmed` | Propuesto |
| `NTF-08` | Error `503` del proveedor seguido de reintento | Primer intento `retry_pending`, segundo `sent` sin duplicar | Propuesto |
| `NTF-09` | Cita cancelada antes de procesar cola | Marcada `cancelled`; `0` envíos | Propuesto |
| `NTF-10` | Fallo de envío y verificación de integridad de cita | `appointments.status` y `service_requests.status` siguen `confirmed` | Propuesto |

---

## 11. Decisiones pendientes y plan por etapas

### Decisiones que requieren autorización antes de implementar
1. Autorizar la creación de una migración futura (`010`) con la tabla `public.notification_events` y una RPC dedicada (`enqueue_or_claim_notification` / `record_notification_result`), o definir si `process_advisor_decision` (`009`) debe encolar eventos `pending` dentro de la misma transacción.
2. Confirmar **Inbucket local** (SMTP sintético) + registro en panel como canales iniciales de simulación.
3. Definir política de reintentos máximos (p. ej. máximo `3` intentos con backoff) y procedimiento de revisión manual para `AMBIGUOUS_PROVIDER_RESPONSE`.

### Implementación recomendada por etapas
1. **Etapa 1:** Migración `010` (`notification_events` + RPCs con RLS/privilegios mínimos + pruebas `pgTAP`).
2. **Etapa 2:** Workflow `03` en n8n (`active: false`) conectado a un proveedor simulado / Inbucket local.
3. **Etapa 3:** Pruebas `NTF-01`..`NTF-10` en entorno local antes de integrar el disparo desde Workflow `02`.
