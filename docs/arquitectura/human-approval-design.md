# Diseño Funcional y Técnico de Aprobación Humana (Etapa 8.4)

> Prototipo académico con datos 100% sintéticos (`mazda-posventa-agent`). Documento exclusivamente de análisis y diseño (sin cambios en workflows n8n, migraciones SQL ni credenciales).

---

## 1. Resumen ejecutivo

La etapa 8.3 integró al Orquestador (`0Vb7ADxHr6UglI59`) con los subworkflows de solo lectura (`DpTKZWpjuEOapw1u`) y persistencia (`ebP8p6MfX7NmVlef`), asegurando mediante cinco condiciones simultáneas que nunca se comunique una «cita confirmada» cuando únicamente se registró una solicitud en `public.service_requests`.

Este documento define el diseño funcional y técnico de la **etapa 8.4 (Aprobación Humana — Human-on-the-Loop)** para:
1. Permitir que un asesor autenticado (o gerente de servicio, cuando aplique) revise solicitudes que requieren intervención, verifique refacciones y disponibilidad, y decida aprobar, rechazar o solicitar aclaración.
2. Garantizar que toda transición de estado y reserva de horario en `public.appointments` y `public.availability_slots` sea **atómica, idempotente, aislada por agencia y auditable** en `public.approval_events`.
3. Mantener a Gemini y al Orquestador estrictamente fuera de la autoridad de aprobación humana y de la credencial `service_role`.

---

## 2. Estado actual y brechas identificadas

### 2.1 Componentes ya resueltos (no rediseñar)
- **Esquema PostgreSQL (`001`–`007`):**
  - `advisor_profiles` (`user_id`, `dealer_id`, `role IN ('advisor', 'admin')`, `is_active`).
  - `service_requests` con los 8 estados (`draft`, `pending_parts_verification`, `parts_unavailable`, `pending_approval`, `confirmed`, `rejected`, `cancelled`, `completed`).
  - `availability_slots` (`capacity`, `reserved_count`, `is_active`, constraint `reserved_count <= capacity`).
  - `appointments` (`request_id`, `slot_id`, `status IN ('confirmed', 'cancelled', 'completed')`, `confirmation_code`, `confirmed_at`, índice único `uq_appointments_one_active_per_request` donde `status = 'confirmed'`).
  - `approval_events` (`actor_type IN ('advisor', 'system')`, `actor_user_id`, `action`, `previous_status`, `new_status`, `observations`, `metadata`, constraints `approval_actor_consistency` y `approval_observation_required`).
- **Seguridad RLS (`002`–`004`):** `current_advisor_dealer_id()` aísla las consultas `SELECT` por agencia (`authenticated`) y revoca `INSERT/UPDATE/DELETE` directos desde cliente.
- **Bootstrap local (`TAREA 8.2.1`):** `supabase/scripts/bootstrap_local_advisor.py` crea asesores sintéticos reproducibles en Supabase local (`SYN-064`).
- **Orquestador (`0Vb7ADxHr6UglI59`, `23` nodos):** valida contrato V1, detecta *prompt injection* (`403`) y señales críticas de seguridad, consulta lectura (`DpTKZWpjuEOapw1u`), persiste solicitudes (`ebP8p6MfX7NmVlef`) y exige 5 condiciones (`appointment_id`, `slot_id`, `confirmation_code`, `appointment_status === 'confirmed'`, `confirmed_at`) para emitir `outcome: "confirmed"`.
- **Prototipo base de aprobación (`n8n/workflows/02-mazda-posventa-human-approval.json`):** esqueleto V1 (`active: false`) que recibe Bearer token, consulta `/auth/v1/user` y define un mapa preliminar de transiciones.

### 2.2 Brechas pendientes para la etapa 8.4
1. **RPC transaccional de decisión y reserva en Supabase:** la RPC actual `create_service_request` (`007`) solo crea `service_requests`; falta una RPC atómica (p. ej. `process_advisor_decision`) que valide `auth.uid()`, bloquee filas (`FOR UPDATE`), transicione `service_requests`, registre `approval_events`, y solo al autorizar una cita cree `appointments` e incremente `availability_slots.reserved_count`.
2. **Interfaz interna autenticada de asesores:** `frontend/` solo contiene `README.md`; falta la vista web interna autenticada con Supabase Auth para listar, inspeccionar y decidir solicitudes de su agencia.
3. **Notificación operativa sin PII:** `0Vb7ADxHr6UglI59` tiene `advisor_notified: false`; falta el disparo asíncrono hacia Slack (canal auxiliar) con folio y agencia únicamente, sin PII ni botones no autenticados que ejecuten cambios.
4. **Caminos de información adicional y vencimiento:** falta definir cómo manejar `request_more_info` y el vencimiento de revisiones pendientes sobre los 8 estados existentes sin romper compatibilidad.
5. **Conexión de `02` con Supabase local:** `02-mazda-posventa-human-approval.json` aún no está importado ni conectado a la RPC transaccional ni a idempotencia real.

---

## 3. Arquitectura propuesta y flujo funcional de principio a fin

### 3.1 Diagrama de arquitectura (workflows y componentes)

```mermaid
flowchart LR
    U["Cliente (Portal Web / Telegram)"] --> ORCH["01. Orquestador DEV (0Vb7ADxHr6UglI59)"]
    ORCH -->|"Execute Sub-workflow (GET)"| RO["ReadOnly DEV (DpTKZWpjuEOapw1u)"]
    ORCH -->|"Execute Sub-workflow (POST RPC 007)"| PERS["Persistencia DEV (ebP8p6MfX7NmVlef)"]
    ORCH -->|"Si requiere revisión humana"| SLACK["Notificación Slack (sin PII, solo folio + agencia)"]
    ADV["Asesor / Gerente autenticado"] -->|"Login Supabase Auth (JWT)"| UI["Interfaz Interna Web (frontend)"]
    UI -->|"SELECT bajo RLS (JWT asesor)"| SB["Supabase Local (PostgreSQL + RLS)"]
    UI -->|"POST + Bearer JWT"| APR["02. Aprobación Humana (02-mazda-posventa-human-approval)"]
    APR -->|"1. Validar JWT (/auth/v1/user)"| SB
    APR -->|"2. Ejecutar RPC transaccional (con JWT del asesor o service_role controlado)"| SB
```

### 3.2 Flujo funcional paso a paso
1. **Detección:** el Orquestador (`0Vb7ADxHr6UglI59`) clasifica la solicitud (o detecta señal crítica/correctivo/solicitud sin cita reservada). Gemini **nunca** aprueba ni autoriza.
2. **Registro sin cita:** `ebP8p6MfX7NmVlef` registra `service_requests` en `pending_parts_verification` (correctivo/crítico) o `confirmed` sin `appointments` (preventivo aún sin horario reservado, comunicado como `request_registered`).
3. **Generación de tarea de revisión:** la solicitud queda visible en la bandeja de la agencia (`dealer_id`) bajo RLS (`service_requests_select_own_dealer`).
4. **Notificación auxiliar sin PII:** se envía aviso a Slack con `request_number`, `dealer_code`, `service_type`, prioridad (`safety_alert`) y `correlation_id` — **sin** nombre, teléfono, correo ni placas.
5. **Apertura autenticada:** el asesor inicia sesión en la interfaz interna web mediante Supabase Auth (`JWT`) y abre el detalle de la solicitud.
6. **Consulta contextual (solo lectura bajo RLS):** consulta datos sintéticos del cliente/vehículo, síntomas, `ai_triage` orientativo, `availability_slots` de su agencia y estado de refacciones.
7. **Selección de decisión:** el asesor elige una acción permitida según el estado actual y su rol (`parts_available`, `parts_unavailable`, `parts_later_available`, `authorize`, `reject`, `cancel` o solicitud de aclaración).
8. **Revalidación del sistema (backend/RPC):** antes de mutar, Supabase valida JWT, perfil activo (`advisor_profiles`), pertenencia a `dealer_id`, estado actual (`FOR UPDATE`), vigencia y, si es `authorize`, disponibilidad real del slot (`capacity - reserved_count > 0`).
9. **Registro y evidencia:** en una sola transacción se actualiza `service_requests.status`, se inserta `approval_events` (con `actor_user_id`, `observations`, `correlation_id`) y, solo si es `authorize` con slot válido, se inserta `appointments` y se incrementa `availability_slots.reserved_count`.
10. **Continuación del flujo:** únicamente tras confirmar la transacción en Supabase se habilita la notificación al cliente con el folio y, si existe cita real, el `confirmation_code`.

### 3.3 Caminos alternativos y de fallo
- **Aprobación (`authorize`):** requiere estado `pending_approval` (o preventivo registrado con slot seleccionado), slot vigente y disponible; crea `appointments` y confirma.
- **Rechazo (`reject`):** exige `observations` no vacío; pasa a `rejected`; no crea cita; notifica motivo sanitizado al cliente.
- **Solicitud de información adicional:** el asesor registra observación de aclaración (ver §5 sobre estado `draft` vs estado específico); no reserva slot; el canal solicita el dato faltante al cliente.
- **Refacciones no disponibles (`parts_unavailable`):** exige `observations`; pasa a `parts_unavailable`; bloquea cualquier reserva hasta que cambie a `parts_later_available`.
- **Síntoma crítico / riesgo de seguridad:** la guardia determinista del Orquestador escala prioritariamente (`safety_alert: true`); no se emite diagnóstico definitivo de IA ni se auto-confirma cita; requiere revisión humana prioritaria.
- **Asesor no disponible:** la solicitud permanece en la cola de la agencia (`dealer_id`) para cualquier asesor activo de la misma agencia o escalamiento al rol `admin` (gerente de servicio); no se auto-aprueba por timeout.
- **Solicitud vencida o modificada mientras estaba pendiente:** la RPC compara `expected_previous_status` / vigencia bajo `FOR UPDATE`; si ya cambió, devuelve `409 STATE_CONFLICT` sin sobrescribir ni crear cita.
- **Error de API o indisponibilidad (n8n / Supabase):** `02` devuelve `503 UPSTREAM_UNAVAILABLE` (`retryable: true`) sin mutar estado ni confirmar cita; el asesor puede reintentar con la misma `idempotency_key`.
- **Aprobación duplicada o decisión concurrente:** el bloqueo `FOR UPDATE` + `idempotency_key` garantiza que el segundo envío devuelva replay idempotente (`200`, sin duplicar cita ni notificación) si es la misma decisión, o `409` si es distinta.

---

## 4. Diagrama de secuencia de aprobación y reserva

```mermaid
sequenceDiagram
    participant A as Asesor (UI Interna)
    participant N as Workflow 02 (n8n)
    participant AUTH as Supabase Auth (/user)
    participant RPC as Supabase RPC Transaccional
    A->>N: POST /approval (Bearer JWT, request_id, action, slot_id, idempotency_key)
    N->>N: Validar estructura, action y observations
    N->>AUTH: GET /auth/v1/user (Bearer JWT)
    AUTH-->>N: 200 (user_id) o 401
    N->>RPC: POST /rpc/process_advisor_decision
    RPC->>RPC: Validar advisor_profiles (active, dealer_id, role)
    RPC->>RPC: SELECT service_requests FOR UPDATE (verificar estado y vigencia)
    alt action = authorize
        RPC->>RPC: SELECT availability_slots FOR UPDATE (reserved_count < capacity)
        RPC->>RPC: UPDATE availability_slots (+1), INSERT appointments, UPDATE service_requests
    else reject / parts_unavailable / parts_available / cancel
        RPC->>RPC: UPDATE service_requests.status
    end
    RPC->>RPC: INSERT approval_events (actor_user_id, previous/new status, correlation_id)
    RPC-->>N: Response V1 (ok, http_status, outcome, appointment_id, confirmation_code)
    N-->>A: Respuesta normalizada (sin secretos ni PII extra)
```

---

## 5. Máquina de estados y transiciones

### 5.1 Evaluación de los 8 estados existentes
Los 8 estados definidos en `20261119000100_initial_schema.sql` (`draft`, `pending_parts_verification`, `parts_unavailable`, `pending_approval`, `confirmed`, `rejected`, `cancelled`, `completed`) cubren el ciclo principal de refacciones, aprobación, reserva y cierre.

- **Brecha detectada:** no existe un estado explícito para *«esperando información adicional del cliente»* (`awaiting_customer_info`) ni para *«solicitud vencida»* (`expired`).
- **Decisión recomendada (para aprobar antes de 8.4.2):**
  - *Opción A (sin alterar esquema):* reutilizar `draft` (para aclaración al cliente) y `cancelled` (con `observations: 'expired_sla'` en `approval_events`) para vencimiento.
  - *Opción B (extensión menor futura):* agregar `awaiting_customer_info` y `expired` al `CHECK` de `service_requests.status` y `approval_events`.

### 5.2 Diagrama de estados

```mermaid
stateDiagram-v2
    [*] --> draft: Inicio / datos incompletos
    draft --> pending_parts_verification: Correctivo o señal crítica
    draft --> pending_approval: Preventivo que requiere revisión
    pending_parts_verification --> pending_approval: parts_available (Asesor)
    pending_parts_verification --> parts_unavailable: parts_unavailable (Asesor)
    pending_parts_verification --> cancelled: cancel (Asesor/Cliente)
    parts_unavailable --> pending_approval: parts_later_available (Asesor)
    parts_unavailable --> cancelled: cancel (Asesor/Cliente)
    pending_approval --> confirmed: authorize + reserva real en appointments (Asesor/Gerente)
    pending_approval --> rejected: reject con motivo (Asesor/Gerente)
    pending_approval --> cancelled: cancel / vencida (Asesor/Sistema)
    confirmed --> completed: complete (Asesor)
    confirmed --> cancelled: cancel + liberar slot (Asesor/Gerente)
    rejected --> [*]
    cancelled --> [*]
    completed --> [*]
```

### 5.3 Tabla de transiciones válidas y prohibidas

| Estado actual | Acción | Actor autorizado | Condición de entrada | Estado siguiente | Efecto en `appointments` / `slots` |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `pending_parts_verification` | `parts_available` | Asesor (`advisor`/`admin`) de la agencia | Refacciones confirmadas | `pending_approval` | Ninguno (aún sin cita) |
| `pending_parts_verification` | `parts_unavailable` | Asesor (`advisor`/`admin`) de la agencia | `observations` obligatorio | `parts_unavailable` | Ninguno; bloquea reserva |
| `parts_unavailable` | `parts_later_available` | Asesor (`advisor`/`admin`) de la agencia | Llegada de refacción verificada | `pending_approval` | Ninguno (pasa a aprobación) |
| `pending_approval` | `authorize` | Asesor o Gerente (según riesgo) | Slot válido y `reserved_count < capacity`; solicitud vigente | `confirmed` | **Crea `appointments`**, incrementa `reserved_count` (+1) |
| `pending_approval` | `reject` | Asesor o Gerente de la agencia | `observations` obligatorio | `rejected` | Ninguno (no crea cita) |
| `pending_parts_verification` / `parts_unavailable` / `pending_approval` | `cancel` | Asesor / Gerente / Sistema (vencimiento) | Motivo registrado | `cancelled` | Ninguno |
| `confirmed` | `cancel` | Asesor / Gerente | Cita activa existente | `cancelled` | Marca `appointments.status='cancelled'` y decrementa `reserved_count` (-1) |
| `confirmed` | `complete` | Asesor / Gerente | Cita atendida | `completed` | Marca `appointments.status='completed'` |

**Transiciones prohibidas (bloqueadas por RPC):**
- Cualquier transición iniciada por `customer`, `anon` o Gemini (`ai_triage`).
- `parts_unavailable` → `confirmed` (sin pasar por `parts_later_available` → `pending_approval`).
- `rejected`, `cancelled` o `completed` → cualquier otro estado (estados terminales).
- `pending_approval` → `confirmed` sin `slot_id` disponible ni creación efectiva en `appointments`.
- Ejecutar una acción sobre un estado actual distinto al esperado (decisión obsoleta → `409 STATE_CONFLICT`).

---

## 6. Matriz de decisiones y autorizaciones

Se distinguen tres niveles de intervención:
1. **Revisión informativa:** consultar datos, síntomas o disponibilidad sin mutar estado.
2. **Aprobación operativa:** validar refacciones o autorizar una solicitud estándar de la propia agencia (`advisor`).
3. **Autorización de acción irreversible / alto impacto:** confirmar reserva definitiva con afectación de cupo, cancelar cita confirmada o resolver casos de riesgo crítico/seguridad (`advisor` autorizado o `admin`/gerente de servicio).

| Situación | Estado actual | Nivel y quién decide | Acción permitida | Estado siguiente | Efecto en reserva | Notificación al cliente | Evidencia registrada |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Preventiva normal (sin cita aún) | `confirmed` (en `service_requests`, sin `appointments`) / o `pending_approval` | Operativa: Asesor de la agencia | Asignar/validar slot y `authorize` | `confirmed` (con cita) | Crea `appointments` + `reserved_count + 1` | Confirmación con folio y `confirmation_code` | `approval_events` (`authorize`) + `appointments` |
| Solicitud correctiva | `pending_parts_verification` | Operativa: Asesor de la agencia | `parts_available` o `parts_unavailable` | `pending_approval` o `parts_unavailable` | Sin reserva aún | Aviso de estado en revisión | `approval_events` con `actor_user_id` |
| Refacciones no disponibles | `pending_parts_verification` | Operativa: Asesor de la agencia | `parts_unavailable` (`observations` req.) | `parts_unavailable` | Bloqueada | Informar espera de refacciones | `approval_events` + motivo |
| Refacciones disponibles después | `parts_unavailable` | Operativa: Asesor de la agencia | `parts_later_available` | `pending_approval` | Aún sin reserva | Opcional (en espera de horario) | `approval_events` |
| Síntoma crítico (frenos, dirección, humo, fuga) | `pending_parts_verification` | Irreversible/Crítica: Gerente (`admin`) o Asesor senior | Escalamiento prioritario / `reject` / `authorize` tras inspección | `pending_approval` / `confirmed` / `rejected` | Solo tras validación humana presencial | Aviso prioritario de no conducir y contacto humano | `approval_events` + `safety_alert: true` |
| Disponibilidad insuficiente | `pending_approval` | Operativa: Asesor | Proponer nuevo slot o cancelar | `pending_approval` / `cancelled` | Sin cambio (`409 SLOT_UNAVAILABLE`) | Proponer horarios alternos | `approval_events` / error sanitizado |
| Solicitud rechazada | `pending_approval` | Irreversible: Asesor / Gerente | `reject` (`observations` req.) | `rejected` | Ninguna (0 citas) | Informar rechazo sin confirmar | `approval_events` (`reject` + motivo) |
| Solicitud incompleta | `draft` | Informativa / Operativa: Orquestador / Asesor | Solicitar datos faltantes | `draft` | Ninguna | Pedir dato faltante | Sin evento de aprobación |
| Revisión vencida (SLA) | `pending_*` | Irreversible: Gerente (`admin`) o Sistema (`actor_type='system'`) | `cancel` por vencimiento | `cancelled` | Ninguna | Avisar expiración y ofrecer nueva solicitud | `approval_events` (`cancel`, `expired_sla`) |

---

## 7. Diseño de la reserva atómica, concurrencia e idempotencia

Para que una cita se considere confirmada, **una sola transacción SQL** (`process_advisor_decision`) debe ejecutar en orden estricto:
1. Validar identidad del asesor (`auth.uid()` activo en `advisor_profiles` con `dealer_id = sr.dealer_id`).
2. **Idempotencia:** verificar si `(request_id, idempotency_key)` ya fue procesado en `approval_events.metadata->>'idempotency_key'`. Si coincide la acción y parámetros, devolver replay `200` (`idempotent_replay: true`) sin mutar ni re-notificar; si difiere la acción, devolver `409 IDEMPOTENCY_CONFLICT`.
3. **Bloqueo pesimista de solicitud:** `SELECT ... FROM service_requests WHERE id = p_request_id FOR UPDATE`. Verificar que `status = p_expected_status` (si ya cambió por otro asesor, devolver `409 STATE_CONFLICT`).
4. **Bloqueo pesimista de horario:** `SELECT ... FROM availability_slots WHERE id = p_slot_id AND dealer_id = sr.dealer_id AND is_active = true FOR UPDATE`. Verificar `reserved_count < capacity` (si está lleno, devolver `409 SLOT_UNAVAILABLE`).
5. Verificar índice único `uq_appointments_one_active_per_request` (no puede existir otra cita `confirmed` para ese `request_id`).
6. Ejecutar atómicamente:
   - `UPDATE availability_slots SET reserved_count = reserved_count + 1 WHERE id = p_slot_id`
   - `INSERT INTO appointments (request_id, slot_id, status, confirmation_code, confirmed_at) VALUES (...)`
   - `UPDATE service_requests SET status = 'confirmed', preferred_slot_start = slot.starts_at, preferred_slot_end = slot.ends_at, updated_at = now() WHERE id = p_request_id`
   - `INSERT INTO approval_events (request_id, actor_user_id, actor_type, action, previous_status, new_status, observations, metadata)` incluyendo `correlation_id` e `idempotency_key`.
7. **Prevención de doble clic y concurrencia:** el `FOR UPDATE` serializa a dos asesores simultáneos (el primero gana y transiciona; el segundo recibe `409 STATE_CONFLICT`), mientras que `idempotency_key` absorbe reintentos de red y dobles clics del mismo asesor.

---

## 8. Roles, permisos y auditoría

### 8.1 Matriz de permisos

| Rol / Componente | Qué puede consultar | Qué puede ejecutar | Aislamiento / Mecanismo de bloqueo |
| :--- | :--- | :--- | :--- |
| **Cliente (`web`/`telegram`)** | Solo sus respuestas normalizadas | Enviar solicitud / consultar disponibilidad vía Orquestador | Sin acceso directo a Supabase ni a `02`; *prompt injection* bloqueado (`403`) |
| **Asesor (`advisor`)** | Solicitudes, clientes, vehículos, citas, slots y eventos **solo de su agencia** | `parts_available`, `parts_unavailable`, `parts_later_available`, `authorize` (estándar), `reject`, `cancel`, `complete` | JWT Supabase Auth + `current_advisor_dealer_id()` en RLS y RPC |
| **Gerente (`admin`)** | Mismo alcance de su agencia (o multi-agencia si `dealer_id` es `null` según política futura) | Todas las del asesor + autorización de casos críticos (`safety_alert`) y liberación/cancelación excepcional | `advisor_profiles.role = 'admin'` validado en RPC |
| **Orquestador (`0Vb7ADxHr6UglI59`)** | Solo lectura vía `DpTKZWpjuEOapw1u` (`GET`) | Orquestar lectura y persistencia inicial (`ebP8p6MfX7NmVlef`) | **Nunca** tiene `service_role`; **nunca** invoca decisiones de aprobación |
| **Persistencia (`ebP8p6MfX7NmVlef`)** | N/A | Solo `POST /rpc/create_service_request` | `service_role` aislado dentro de `ebP8p6MfX7NmVlef`; lista blanca cerrada |

### 8.2 Estructura mínima del registro de auditoría (`approval_events` + log sanitizado)
- `id` (ID de evento UUID), `request_id` (ID de solicitud), `actor_user_id` (asesor responsable), `metadata.actor_role` y `metadata.dealer_code`, `action`, `previous_status`, `new_status`, `created_at`, `observations` (incluye motivo de rechazo o escalamiento), `metadata.correlation_id`, `metadata.idempotency_key` y `metadata.result` (`ok` / código de error).
- **Prohibido registrar:** tokens JWT, contraseñas, `service_role`, teléfonos, correos o nombres reales.

---

## 9. Comparación de canales de aprobación

| Criterio | Interfaz Web Interna Autenticada (Recomendada) | Slack (Auxiliar de notificación) | Correo electrónico | Telegram |
| :--- | :--- | :--- | :--- | :--- |
| **Facilidad de implementación** | Media (SPA/HTML + Supabase JS/REST) | Media (requiere app/webhook Slack + verificación firma) | Baja para acciones seguras | Media (bot + mapeo de usuario) |
| **Autenticación** | **Alta:** JWT nativo de Supabase Auth + `auth.uid()` | Media (identidad Slack ≠ `auth.users` sin mapeo) | **Nula** en enlaces estáticos | Baja/Media (ID Telegram ≠ `auth.users`) |
| **Trazabilidad y RLS** | **Directa:** RLS por `dealer_id` y `actor_user_id` real | Indirecta (requiere tabla puente Slack→`user_id`) | Muy baja | Indirecta |
| **Seguridad** | **Alta:** sin enlaces mágicos ni tokens en URL | Media (riesgo si el canal es compartido) | **Baja:** reenvío/phishing | Media |
| **Costo** | Gratuito (Supabase Auth + HTML estático) | Gratuito (plan free) | Bajo/Gratuito | Gratuito |
| **Adecuación al proyecto** | **Óptima** (reutiliza `advisor_profiles` y RLS ya creados) | **Óptima solo como aviso** sin PII | No apta para aprobar | Apta para canal cliente, no para asesor |

**Decisión recomendada:**
- **Canal principal de aprobación:** **Interfaz Web Interna Autenticada** (JWT Supabase Auth → Workflow `02` → RPC transaccional).
- **Canal auxiliar de notificación:** **Slack** (aviso sin PII con folio, agencia y enlace a la interfaz interna; **nunca** ejecuta aprobación directa sin sesión autenticada).

---

## 10. Diseño de workflows n8n

Se recomienda mantener la separación en **4 workflows independientes** (reutilizando el existente `02-mazda-posventa-human-approval.json` como cuarto workflow dedicado, sin sobrecargar el Orquestador ni mezclar `service_role` con `advisor` JWT):

| Workflow | Responsabilidad única | Trigger | Credencial mínima |
| :--- | :--- | :--- | :--- |
| `0Vb7ADxHr6UglI59` (Orquestador) | Conversación, guardias, enrutamiento V1 y disparo de aviso sin PII | `Webhook Entrada` (`POST`) | Ninguna |
| `DpTKZWpjuEOapw1u` (ReadOnly) | Consultas `GET` bajo RLS (`dealers`, `slots`, `hours`) | `Execute Workflow Trigger` | `Supabase Local Advisor ReadOnly Auth` |
| `ebP8p6MfX7NmVlef` (Persistencia) | Alta idempotente de solicitudes (`create_service_request`) | `Execute Workflow Trigger` | `Supabase Local Service Role Auth` |
| **`02` Aprobación Humana** | Validar JWT de asesor, validar transición y ejecutar RPC de decisión/cita | `Webhook Aprobacion Humana` (`POST`) | `Supabase Local Anon Key` (cabecera `apikey`) + Bearer JWT del asesor entrante (o `service_role` solo si la RPC valida explícitamente `p_actor_user_id` verificado por `/auth/v1/user`) |

**Nodos sugeridos para `02 - Mazda Posventa - Aprobacion Humana`:**
1. `Webhook Aprobacion Humana` (`POST /v1/mazda-posventa/approval`, `responseMode: responseNode`)
2. `Validar Token y Payload` (valida Bearer JWT, `request_id`, `idempotency_key`, `correlation_id`, `action`, `slot_id` si `action==='authorize'`, `observations` si `reject`/`parts_unavailable`)
3. `If Payload y Token Presentes` → (`false` → `Responder Error Validacion 400`)
4. `Autenticar Asesor Supabase Auth` (`GET http://supabase_kong_mazda-posventa-agent:8000/auth/v1/user`, `timeout: 5000`, `retryOnFail: false`)
5. `If Asesor Autenticado` → (`false` → `Responder No Autorizado 401`)
6. `Invocar RPC Decision Aprobacion` (`POST .../rest/v1/rpc/process_advisor_decision`, `timeout: 5000`, `retryOnFail: false`, `onError: continueErrorOutput`)
7. `Normalizar Respuesta Aprobacion V1` / `Clasificar Error Aprobacion` (mapea `200`, `403`, `404`, `409`, `422`, `503` sin PII ni secretos)
8. `Registrar Evento Sanitizado` → `Responder Decision Aprobacion`.

---

## 11. Matriz de pruebas futuras (implementación 8.4)

| # | Caso de prueba | Resultado esperado | Evidencia a conservar |
| :--- | :--- | :--- | :--- |
| 1 | Asesor autorizado (`SYN-064`) aprueba (`authorize`) con slot válido | `200 confirmed`, crea `appointments`, `reserved_count + 1`, `approval_events` | Exec ID n8n + fila `appointments` + `approval_events` |
| 2 | Asesor de `SYN-065` intenta aprobar solicitud de `SYN-064` | `403 FORBIDDEN` (aislamiento por `dealer_id`), sin cambios | Respuesta `403` + conteo `0` en `appointments` |
| 3 | Usuario sin rol `advisor`/`admin` (o inactivo) intenta aprobar | `401`/`403` rechazado por RPC | Respuesta controlada + sin `approval_events` |
| 4 | Solicitud ya `rejected` recibe `authorize` | `409 STATE_CONFLICT`, sin cita creada | Respuesta `409` + estado intacto `rejected` |
| 5 | Dos asesores aprueban simultáneamente la misma solicitud | Uno obtiene `200 confirmed`; el segundo `409 STATE_CONFLICT` | Dos ejecuciones + 1 sola fila en `appointments` |
| 6 | Doble envío de la misma decisión (`idempotency_key` igual) | Segundo devuelve `200` (`idempotent_replay: true`), `notify_customer_confirmation: false` | 1 sola cita y 1 solo evento |
| 7 | Marcar `parts_unavailable` e intentar reservar después | `parts_unavailable` bloquea `authorize` (`409`) | Evento `parts_unavailable` + rechazo de reserva |
| 8 | Síntoma crítico (frenos/dirección) | Escalado prioritario, requiere intervención humana, nunca auto-confirmado | Salida Orquestador `safety_alert: true` |
| 9 | Slot se llena antes de `authorize` | `409 SLOT_UNAVAILABLE`, solicitud permanece `pending_approval` | `reserved_count <= capacity` intacto |
| 10 | Error/timeout de Supabase durante aprobación | `503 UPSTREAM_UNAVAILABLE` (`retryable: true`), sin cita ni falsa confirmación | Salida `503` sanitizada |
| 11 | *Prompt injection* ordena al agente auto-aprobarse | `403 security_blocked` en Orquestador; Gemini nunca toca `02` | Salida `403` |
| 12 | Notificación Slack/cliente fallida o duplicada | Falla de notificación no corrompe estado ni duplica cita (`idempotent_replay`) | Log sanitizado de error de notificación |

---

## 12. Alineación con la rúbrica U3 T3.4 (evidencias académicas)

- **Sección 2 (Patrón agéntico):** muestra separación clara entre Orquestador (`0Vb7ADxHr6UglI59`), herramientas acotadas (`DpTKZWpjuEOapw1u`, `ebP8p6MfX7NmVlef`) y punto explícito de aprobación humana (`02` + interfaz autenticada), sin ceder autoridad a Gemini.
- **Sección 3 (Mecanismo de aprobación y acción posterior):** el nodo de aprobación (`02`) autentica al asesor real y solo tras la validación ejecuta la acción posterior irreversible (reserva en `appointments` y confirmación).
- **Sección 5 (Riesgos):** cubre mitigación de fuga de PII en Slack/logs, aislamiento por agencia (`RLS`), bloqueo de decisiones concurrentes/obsoletas (`FOR UPDATE` + `idempotency_key`) y prevención de falsas confirmaciones.
- **Capturas futuras a recopilar en implementación:** (1) solicitud en `pending_approval`, (2) asesor autenticado viendo detalle sintético, (3) decisión aprobar/rechazar, (4) fila en `approval_events`, (5) fila en `appointments` y respuesta confirmada, (6) rechazo `403`/`409` por falta de permisos o estado inválido.

---

## 13. Riesgos, decisiones pendientes y criterios de aceptación

### Decisiones que requieren aprobación antes de implementar (`8.4.2`)
1. **Aclaración y vencimiento de estados:** decidir entre reutilizar `draft`/`cancelled` (Opción A, sin cambiar migración `001`) o agregar `awaiting_customer_info` y `expired` (Opción B, nueva migración).
2. **Autoridad para casos críticos (`safety_alert: true`):** confirmar si solo `role = 'admin'` (gerente de servicio) puede cerrar/autorizar casos críticos o si también puede hacerlo `advisor`.
3. **Credencial de ejecución de `process_advisor_decision`:** confirmar si la RPC se invoca con el **JWT del asesor** (`SECURITY DEFINER` evaluando `auth.uid()`) —opción recomendada por mínimo privilegio— o mediante `service_role` pasando `p_actor_user_id` validado por `/auth/v1/user`.

### Criterios de aceptación para la etapa de implementación (`8.4`)
- Ninguna aprobación o reserva es posible sin JWT válido de asesor activo de la misma agencia.
- Toda confirmación de cita respalda un registro real en `appointments` con `slot_id`, `confirmation_code` y `confirmed_at`.
- Concurrencia e idempotencia verificadas sin duplicados ni falsas confirmaciones.
- Workflows versionados en JSON sanitizado, `active: false` hasta pruebas controladas y sin secretos en Git.

---

## 14. Implementación verificada en Supabase local (`TAREA 8.4.2`)

- **Migración `008` ([`20261122000800_approval_states_and_events_extension.sql`](../../supabase/migrations/20261122000800_approval_states_and_events_extension.sql)):** agrega `awaiting_customer_info` y `expired` a `service_requests.status` y `approval_events.new_status`, amplía acciones válidas (`approve`, `request_more_info`, `mark_parts_unavailable`, `mark_parts_available`, `escalate_safety`, `expire`) y crea `uq_approval_events_request_idem` sobre `(request_id, idempotency_key)`.
- **Migración `009` ([`20261122000900_process_advisor_decision_rpc.sql`](../../supabase/migrations/20261122000900_process_advisor_decision_rpc.sql)):** implementa `public.process_advisor_decision(p_payload jsonb)` (`SECURITY DEFINER`, `SET search_path = ''`, `GRANT EXECUTE` exclusivo a `authenticated`, revocado para `public`, `anon` y `service_role`).
  - Llaves permitidas en `p_payload`: `request_id`, `action`, `observations`, `reason`, `idempotency_key`, `correlation_id`, `slot_id`, `expected_status` (envuelto en `{"p_payload": ...}` al invocar vía PostgREST `/rest/v1/rpc/process_advisor_decision`).
  - **Contrato de caracteres V1 (validado en la capa de entrada — Workflow `02` y futuro panel del asesor):**
    - `correlation_id`: obligatorio, de `8` a `64` caracteres; alfabeto permitido: alfanuméricos ASCII (`a-z`, `A-Z`, `0-9`), guion (`-`) y guion bajo (`_`) — patrón `/^[a-zA-Z0-9_-]{8,64}$/`.
    - `idempotency_key`: obligatorio, de `8` a `128` caracteres; alfabeto permitido: alfanuméricos ASCII (`a-z`, `A-Z`, `0-9`), guion (`-`), guion bajo (`_`) y dos puntos (`:`) — patrón `/^[a-zA-Z0-9_:-]{8,128}$/`.
    - *(Nota: la migración `009` permanece intacta como validación de longitud más permisiva en PostgreSQL; la validación estricta de formato V1 se aplica en la capa de entrada.)*
  - Rechaza campos de autoridad (`actor_user_id`, `advisor_id`, `dealer_id`, `role`, `approved_by`, `safety_alert`), autentica con `auth.uid()`, bloquea filas con `FOR UPDATE`, exige `role = 'admin'` para `approve`/`reject` cuando `is_safety_critical = true`, aplica hash SHA-256 canónico sin `correlation_id` y reserva atómicamente en `appointments` + `availability_slots.reserved_count`.
- **Pruebas ejecutadas en Supabase local (`2026-11-22`):**
  - `npx supabase db reset --local` + `npx supabase test db --local`: `Files=5, Tests=121, Result: PASS` (`28` aserciones en `process_advisor_decision_rpc.test.sql`).
  - Prueba concurrente HTTP con 2 JWT reales compitiendo por 1 plaza (`capacity = 1`): respuestas `[200, 409]`, `reserved_count = 1`, `appointments = 1`.
  - *(Nota: tras `supabase db reset --local`, si se requiere el usuario asesor persistente en local para n8n, volver a ejecutar `supabase/scripts/bootstrap_local_advisor.py`.)*

### Correcciones aplicadas tras auditoría `8.4.3` (`TAREA 8.4.4`)
1. **Reanudación controlada de `awaiting_customer_info` (`resume_after_info`):** dado que los canales públicos (`web`/`telegram`) aún no autentican clientes (`verified_identity: false`), no se expuso un endpoint público por folio/teléfono; se implementó `resume_after_info` controlada por asesor autenticado con `observations` obligatorio, transitando a `pending_approval` (preventivo no crítico) o `pending_parts_verification` (correctivo o `is_safety_critical = true`) sin crear citas ni cerrar alertas críticas.
2. **Idempotencia entre asesores:** el replay (`200 idempotent_replay: true`) exige coincidencia de `request_id`, `idempotency_key`, `request_payload_hash` **y** `actor_user_id = auth.uid()`. Si otro asesor reutiliza la misma clave, devuelve `409 IDEMPOTENCY_CONFLICT` sin revelar el evento del primer asesor.
3. **Rechazo de preventivas en `confirmed` sin cita:** `reject` ahora permite `confirmed` únicamente cuando no existe cita activa en `appointments` (`v_existing_appt.id is null`); si ya existe cita confirmada, devuelve `409 ALREADY_BOOKED` sin cancelarla.
4. **Suite ampliada (`npx supabase db reset --local` + `npx supabase test db --local`):** `Files=5, Tests=136, Result: PASS` (`43` pruebas en `process_advisor_decision_rpc.test.sql`).
