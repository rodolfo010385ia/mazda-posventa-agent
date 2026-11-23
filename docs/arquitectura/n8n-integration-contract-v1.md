# Contrato de Integración V1 entre Workflows n8n (`mazda-posventa-agent`)

- **Versión del contrato:** `1.0.0` (`contract_version: "1.0"`)
- **Estado:** Diseñado y documentado (sin cablear ni modificar workflows en esta tarea).
- **Alcance:** Define la interfaz entre el **Orquestador** (`0Vb7ADxHr6UglI59`), **Lectura Supabase DEV** (`DpTKZWpjuEOapw1u`) y **Persistencia DEV** (`ebP8p6MfX7NmVlef`).

---

## 1. Inspección previa de los workflows existentes (estado real)

| Workflow | ID n8n | Estado | Trigger actual | Credenciales | Salida / Comportamiento actual |
|---|---|---|---|---|---|
| `Mazda Posventa Agent - Orchestrator DEV` | `0Vb7ADxHr6UglI59` | `active: false` (`14` nodos) | `Webhook Entrada` (`POST /webhook/dev/mazda-posventa/orchestrator`, `responseMode: responseNode`) | Ninguna | Valida contrato de entrada, detecta *prompt injection* (`403`) y señales críticas de seguridad (`freno`, `dirección`, `humo`, `fuga`), simula clasificación y responde `AssistantResponse` con `simulation_only: true`, `request_persisted: false`. |
| `Mazda Posventa - Supabase Read Only DEV` | `DpTKZWpjuEOapw1u` | `active: false` (`10` nodos) | `Manual Trigger` (sin webhook ni `Execute Workflow Trigger`) | `Supabase Advisor ReadOnly Auth` (`httpCustomAuth`, JWT asesor sintético) | `HTTP GET` fijo a `https://kvhhrtvvtsiczdikdyqw.supabase.co/rest/v1` para `dealers`, `availability_slots` y `dealer_business_hours`; devuelve `{ http_status, response: { ok, row_count, empty_result, rows } }`. |
| `Mazda Posventa - Request Persistence DEV` | `ebP8p6MfX7NmVlef` | `active: false` (`10` nodos) | `Webhook Solicitud Persistencia` (`POST /webhook/mazda-posventa-request-persistence-dev`, `responseMode: responseNode`) | `Supabase Local Service Role Auth` (`httpCustomAuth`, `service_role` local) | Valida lista blanca estructural, invoca `POST .../rpc/create_service_request` en Supabase local, genera `sanitized_log` sin PII y responde `{ ok, http_status, idempotent_replay, data \| error }`. |

### Brechas detectadas respecto a la invocación entre workflows
1. **Sub-workflow vs Webhook actual:** ni `DpTKZWpjuEOapw1u` (usa `Manual Trigger`) ni `ebP8p6MfX7NmVlef` (usa `Webhook`) cuentan aún con `Execute Workflow Trigger`. Mientras no se añada ese trigger en una tarea autorizada, `ebP8p6MfX7NmVlef` ya es compatible con invocación vía webhook interno de pruebas.
2. **Entorno local vs remoto en lectura/escritura:** `DpTKZWpjuEOapw1u` apunta al Supabase remoto HTTPS (solo lectura RLS), mientras que `ebP8p6MfX7NmVlef` apunta al Supabase local Docker donde vive la migración `007` (`create_service_request`).

---

## 2. Contrato de entrada (`Envelope V1`)

```json
{
  "contract_version": "1.0",
  "correlation_id": "corr_v1_20261122_0001",
  "idempotency_key": "web:syn064:idem_20261122_0001",
  "operation": "persist_service_request",
  "channel_context": {
    "channel": "web",
    "dealer_code": "SYN-064",
    "verified_identity": false,
    "verified_customer_id": null
  },
  "payload": {
    "correlation_id": "corr_v1_20261122_0001",
    "idempotency_key": "web:syn064:idem_20261122_0001",
    "channel": "web",
    "dealer_code": "SYN-064",
    "service_type": "preventive",
    "message": "Quiero agendar mantenimiento de 20,000 km para mi Mazda3 2024.",
    "is_safety_critical": false,
    "customer": {
      "first_name": "Laura",
      "last_name": "Sintetica",
      "phone": "+524428890101",
      "email": "laura.sintetica@example.invalid",
      "preferred_contact_channel": "web",
      "privacy_notice_accepted": true,
      "terms_accepted": true,
      "marketing_opt_in": false
    },
    "vehicle": {
      "make": "Mazda",
      "model": "Mazda3",
      "model_year": 2024,
      "odometer_km": 20000
    },
    "vehicle_brought_by": {
      "same_as_customer": false,
      "first_name": "Carlos",
      "last_name": "Portador",
      "phone": "+524428890102"
    }
  }
}
```

### Reglas de distinción en el contrato de entrada
- **`operation` permitidas:** `read_availability`, `read_dealer_info`, `persist_service_request`.
- **Identidad verificada vs declarada:** `verified_identity: true` y `verified_customer_id` solo pueden venir de una sesión autenticada confiable (nunca del texto libre del usuario). En canales públicos (`verified_identity: false`), `payload.customer.customer_id` se omite; si el teléfono E.164 ya existe en `customers`, la RPC devuelve `409 PHONE_ALREADY_REGISTERED` (sin coincidencia por nombre).
- **Solicitante vs portador vs vehículo:** `payload.customer` mapea a `service_requests.customer_id` (quien solicita); `payload.vehicle` identifica el automóvil (`vehicles.id` permanente o alta nueva); `payload.vehicle_brought_by` (opcional) mapea a `service_requests.vehicle_brought_by_customer_id`.
- **Privacidad y tipo de servicio:** `customer.privacy_notice_accepted = true` es obligatorio para persistir; `service_type` solo admite `preventive` o `corrective`.
- **Prohibido en el envelope:** credenciales, JWT, `service_role`, `supabase_rest_url`, nombres de tablas o funciones RPC.

---

## 3. Contrato de respuesta normalizada (`Response V1`)

```json
{
  "contract_version": "1.0",
  "correlation_id": "corr_v1_20261122_0001",
  "ok": true,
  "outcome": "confirmed",
  "http_status": 201,
  "request_id": "a11474ff-42e8-46c3-acf4-c77783b807fa",
  "request_number": "REQ-SYN-A11474FF42",
  "idempotent_replay": false,
  "error_code": null,
  "retryable": false,
  "next_action": "inform_customer_confirmed"
}
```

### Mapeo entre resultado de negocio (`outcome`), estado persistido y código HTTP

| `outcome` (contrato V1) | Estado persistido en `service_requests.status` | Código HTTP de origen | `retryable` | `next_action` |
|---|---|---|---|---|
| `confirmed` | `confirmed` (`preventive` sin señal crítica) | `201` o `200` (replay) | `false` | `inform_customer_confirmed` |
| `pending_human_review` | `pending_parts_verification` (`corrective` o señal crítica) | `201` o `200` (replay) | `false` | `escalate_to_advisor` |
| `rejected` | N/A (sin registro o `403` seguridad) | `403` | `false` | `block_and_inform` |
| `conflict` | N/A (`PHONE_ALREADY_REGISTERED`, `IDEMPOTENCY_CONFLICT`, `M-01`/`M-02`) | `409` | `false` | `request_human_verification` o `inform_conflict` |
| `validation_error` | N/A (`VALIDATION_ERROR`, `PRIVACY_NOTICE_REQUIRED`, `CUSTOMER_PHONE_REQUIRED`) | `400` / `422` | `false` | `ask_customer_clarification` |
| `resource_not_found` | N/A (`RESOURCE_NOT_FOUND`: dealer/vehículo inexistente) | `404` | `false` | `ask_customer_clarification` |
| `upstream_unavailable` | N/A (`UPSTREAM_UNAVAILABLE`, `RATE_LIMITED`) | `429` / `503` | `true` | `retry_with_same_key_or_escalate` |
| `internal_error` | N/A (`INTERNAL_PERSISTENCE_ERROR`, `AUTH_CREDENTIAL_MISSING`) | `500` / `503` | `false` | `escalate_to_advisor` |

*(Nota: no se crean estados persistidos nuevos; se reutilizan exclusivamente los definidos en [`20261119000100_initial_schema.sql`](../../supabase/migrations/20261119000100_initial_schema.sql#L83-L86).)*

---

## 4. Reglas de orquestación (Human-on-the-Loop)

1. **Consultar disponibilidad (`read_availability`):** solo cuando el vehículo (`model`, `model_year`, `odometer_km`) y la concesionaria (`dealer_code`) están completos y sin señales críticas ni *prompt injection*.
2. **Solicitar persistencia (`persist_service_request`):** cuando existen `customer` (con teléfono y `privacy_notice_accepted = true`), `vehicle`, `dealer_code`, `service_type` e `idempotency_key`.
3. **Pedir aclaraciones (`ask_customer_clarification`):** cuando faltan datos del vehículo, falta el aviso de privacidad (`422`) o la validación estructural devuelve `400`/`404`.
4. **Transferir a un asesor (`escalate_to_advisor`):** ante cualquier señal crítica de seguridad (`freno`, `dirección`, `humo`, `fuga`), conflicto de identidad/teléfono (`409`) o fallo irrecuperable de persistencia (`500`/`503`).
5. **Esperar aprobación humana (`pending_human_review`):** toda solicitud `corrective` o con `is_safety_critical = true` queda en `pending_parts_verification` / `pending_approval`; la IA nunca aprueba ni emite diagnóstico mecánico definitivo.
6. **Comunicar cita confirmada (`confirmed`):** **únicamente** cuando Persistencia devuelve `ok: true` y `outcome: "confirmed"` (estado `confirmed` realmente persistido en Supabase). Si la persistencia falla, está prohibido comunicar confirmación al cliente.

---

## 5. Idempotencia, errores y reintentos

- **Generación y conservación de `idempotency_key`:** generada en el canal de entrada (portal web o bot de Telegram) por intención de solicitud (`<canal>:<dealer_code>:<uuid_o_nonce>`). El orquestador la propaga intacta en `envelope.idempotency_key` y `payload.idempotency_key`.
- **Misma operación vs operación nueva:** dos envíos con la misma `idempotency_key` y el mismo payload canónico (`p_payload - 'correlation_id'`) corresponden a la misma operación y devuelven `200 OK` (`idempotent_replay: true`). Si cambia el payload bajo la misma clave, la RPC devuelve `409 IDEMPOTENCY_CONFLICT`.
- **No regenerar la clave en reintentos:** al reintentar un `503 UPSTREAM_UNAVAILABLE` o `429 RATE_LIMITED`, el orquestador **debe reutilizar exactamente la misma `idempotency_key` y el mismo payload** para evitar duplicar clientes, vehículos o solicitudes.
- **Política de reintentos:**
  - **Prohibido reintentar automáticamente:** `400`, `403`, `404`, `409`, `422`, `500` y `AUTH_CREDENTIAL_MISSING`.
  - **Reintento acotado permitido (máximo 1–2 reintentos con espera):** `503 UPSTREAM_UNAVAILABLE` y `429 RATE_LIMITED` (`retryable: true`). Si persiste el fallo, escalar al asesor sin confirmar cita.

---

## 6. Seguridad y privacidad

- **Aislamiento de credenciales:** el Orquestador (`0Vb7ADxHr6UglI59`) **nunca** posee ni recibe `service_role`. Únicamente Persistencia (`ebP8p6MfX7NmVlef`) referencia `Supabase Local Service Role Auth` mediante el gestor seguro de n8n.
- **Lectura acotada:** Lectura (`DpTKZWpjuEOapw1u`) permanece exclusivamente `GET` con identidad de asesor bajo RLS y lista blanca de 3 recursos.
- **Sin enrutamiento dinámico por el usuario:** ni el mensaje del cliente ni Gemini pueden elegir URLs, tablas o funciones RPC.
- **Sin PII en logs ni errores:** `sanitized_log` omite teléfonos, correos, nombres y síntomas; `409 PHONE_ALREADY_REGISTERED` nunca revela datos del titular registrado; los mensajes técnicos SQL/HTTP internos nunca se muestran al cliente final.

---

## 7. Diagramas de secuencia y ejemplos reproducibles

### 7.1 Solicitud válida (`201 Created`)
```mermaid
sequenceDiagram
    participant U as Canal (Web/Telegram)
    participant O as Orquestador (0Vb7ADxHr6UglI59)
    participant P as Persistencia (ebP8p6MfX7NmVlef)
    participant DB as Supabase Local (RPC 007)
    U->>O: Solicitud preventiva + idempotency_key
    O->>O: Validar contrato y guardias previas
    O->>P: Envelope V1 (operation: persist_service_request)
    P->>DB: POST /rpc/create_service_request (service_role)
    DB-->>P: HTTP 201 (confirmed, REQ-SYN-...)
    P-->>O: Response V1 (ok: true, outcome: confirmed)
    O-->>U: Cita confirmada con request_number
```

### 7.2 Error transitorio y reintento idempotente
```mermaid
sequenceDiagram
    participant O as Orquestador
    participant P as Persistencia
    participant DB as Supabase Local
    O->>P: Envelope V1 (idempotency_key: K1)
    P->>DB: POST /rpc/create_service_request
    DB--xP: Timeout / ECONNREFUSED
    P-->>O: Response V1 (ok: false, outcome: upstream_unavailable, retryable: true)
    O->>P: Reintento con misma K1 y mismo payload
    P->>DB: POST /rpc/create_service_request
    DB-->>P: HTTP 201 (o 200 idempotent_replay: true)
    P-->>O: Response V1 (ok: true, outcome: confirmed)
```

### 7.3 Escalamiento humano (síntoma crítico / correctivo)
```mermaid
sequenceDiagram
    participant U as Canal
    participant O as Orquestador
    participant P as Persistencia
    participant A as Asesor Humano
    U->>O: "El pedal de freno se siente esponjoso"
    O->>O: Guardia crítica detecta señal de seguridad
    O->>P: Envelope V1 (service_type: corrective, is_safety_critical: true)
    P-->>O: Response V1 (outcome: pending_human_review, status: pending_parts_verification)
    O-->>U: Aviso prioritario sin diagnóstico ni confirmación automática
    O->>A: Notificación para revisión humana (HOTL)
```

### 7.4 Ejemplos JSON de respuesta (datos sintéticos)

- **Confirmada (`201`):**
  ```json
  { "contract_version": "1.0", "correlation_id": "corr_v1_20261122_0001", "ok": true, "outcome": "confirmed", "http_status": 201, "request_id": "a11474ff-42e8-46c3-acf4-c77783b807fa", "request_number": "REQ-SYN-A11474FF42", "idempotent_replay": false, "error_code": null, "retryable": false, "next_action": "inform_customer_confirmed" }
  ```
- **Replay idempotente (`200`):**
  ```json
  { "contract_version": "1.0", "correlation_id": "corr_v1_20261122_0001_r", "ok": true, "outcome": "confirmed", "http_status": 200, "request_id": "a11474ff-42e8-46c3-acf4-c77783b807fa", "request_number": "REQ-SYN-A11474FF42", "idempotent_replay": true, "error_code": null, "retryable": false, "next_action": "inform_customer_confirmed" }
  ```
- **Conflicto de teléfono (`409`):**
  ```json
  { "contract_version": "1.0", "correlation_id": "corr_v1_20261122_0004", "ok": false, "outcome": "conflict", "http_status": 409, "request_id": null, "request_number": null, "idempotent_replay": false, "error_code": "PHONE_ALREADY_REGISTERED", "retryable": false, "next_action": "request_human_verification" }
  ```
- **Indisponibilidad de Supabase (`503`):**
  ```json
  { "contract_version": "1.0", "correlation_id": "corr_v1_unavail_01", "ok": false, "outcome": "upstream_unavailable", "http_status": 503, "request_id": null, "request_number": null, "idempotent_replay": false, "error_code": "UPSTREAM_UNAVAILABLE", "retryable": true, "next_action": "retry_with_same_key_or_escalate" }
  ```

---

## 8. Evaluación del mecanismo de comunicación

| Criterio | `Execute Sub-workflow` (nativo n8n) | Webhook HTTP interno |
|---|---|---|
| **Seguridad** | No expone puerto/endpoint HTTP adicional en red ni requiere gestionar token de autenticación entre webhooks internos. | Expone un endpoint HTTP en n8n; en producción exige autenticación entrante y rate limiting (`H-01`). |
| **Trazabilidad** | Vincula ejecución padre–hijo directamente en el historial de ejecuciones de n8n y conserva `correlation_id`. | Ejecuciones desacopladas por HTTP; requiere correlacionar manualmente por `correlation_id`. |
| **Mantenimiento** | Permite contratos tipados de entrada/salida en el trigger y reutilización limpia sin serialización HTTP intermedia. | Útil solo para pruebas aisladas con `curl` o clientes externos. |
| **Pruebas** | Se prueba de extremo a extremo desde el Orquestador o con `execute_workflow` al tener `Execute Workflow Trigger`. | Ya operativo en `ebP8p6MfX7NmVlef` (`Webhook Solicitud Persistencia`) para pruebas unitarias de endpoint. |

**Recomendación:** adoptar **`Execute Sub-workflow`** como mecanismo oficial de integración entre el Orquestador (`0Vb7ADxHr6UglI59`) y los módulos de Lectura y Persistencia en la siguiente fase autorizada (añadiendo un `Execute Workflow Trigger` en los workflows hijos sin eliminar su soporte de pruebas DEV).

---

## 9. Cierre de decisiones de arquitectura V1

### 9.1 Decisión 1 — Entorno DEV coherente (lecturas y escrituras en Supabase local)
- **Decisión:** toda la integración DEV (lecturas de disponibilidad/horarios/concesionarias y escrituras transaccionales vía `create_service_request`) operará exclusivamente contra **Supabase local** (`http://supabase_kong_mazda-posventa-agent:8000/rest/v1/...`), dejando **Supabase remoto fuera del circuito DEV**.
- **Tablas y endpoints verificados en esquema local (`public`, `13` tablas):**
  - `GET /rest/v1/dealers` (`96` concesionarias sintéticas cargadas).
  - `GET /rest/v1/dealer_business_hours` (`672` filas cargadas).
  - `GET /rest/v1/availability_slots` (`19,200` espacios sintéticos cargados).
  - `GET /rest/v1/maintenance_catalog` (tabla existente con `0` filas cargadas; requiere seed sintético en una tarea posterior si se consulta en vivo).
  - `POST /rest/v1/rpc/create_service_request` (escritura atómica sobre `customers`, `vehicles`, `vehicle_customer_relationships`, `service_requests`, `approval_events`).

### 9.2 Decisión 2 — Comunicación entre workflows (`Execute Workflow Trigger` + `Execute Sub-workflow`)
- **En Lectura DEV (`DpTKZWpjuEOapw1u` o variante local) y Persistencia DEV (`ebP8p6MfX7NmVlef`):** en la siguiente fase autorizada se agregará un nodo **`Execute Workflow Trigger`** para recibir `Envelope V1` (manteniendo el `Webhook Solicitud Persistencia` independiente en `ebP8p6MfX7NmVlef` para pruebas HTTP aisladas).
- **En el Orquestador (`0Vb7ADxHr6UglI59`):** invocará ambos módulos mediante **`Execute Sub-workflow`**, propagando `correlation_id` e `idempotency_key` en el `Envelope V1` y recibiendo `Response V1` normalizado (capturando errores de sub-workflow con `onError: continueErrorOutput`).

### 9.3 Decisión 3 — Matriz de estados de negocio, códigos HTTP y confirmación

| Código HTTP | Código de error | Estado persistido (`service_requests.status`) | `outcome` (V1) | Acción del orquestador | Mensaje permitido al cliente |
|---|---|---|---|---|---|
| `201` | `null` | `confirmed` | `confirmed` | Confirmar cita con `request_number` | "Tu cita preventiva quedó confirmada con folio `REQ-...`." |
| `200` (replay) | `null` | `confirmed` | `confirmed` | Reutilizar confirmación sin re-notificar | Misma confirmación idempotente con folio existente (sin doble aviso). |
| `201` / `200` | `null` | `pending_parts_verification` | `pending_human_review` | Escalar a asesor humano (HOTL) | "Registramos tu solicitud; un asesor verificará refacciones y te confirmará." |
| `200` (consulta) | `null` | `parts_unavailable` | `pending_human_review` | Informar espera de refacciones | "Tu solicitud permanece abierta en espera de disponibilidad de refacciones." |
| `200` (consulta) | `null` | `pending_approval` | `pending_human_review` | Esperar autorización humana | "Tu solicitud está pendiente de autorización del asesor." |
| `200` (consulta) | `null` | `rejected` | `rejected` | Informar rechazo sin confirmar | "Tu solicitud no fue autorizada; un asesor puede ofrecerte alternativas." |
| `200` (consulta) | `null` | `cancelled` | `rejected` | Informar cancelación | "La solicitud fue cancelada." |
| `400` / `422` | `VALIDATION_ERROR`, `PRIVACY_NOTICE_REQUIRED`, `CUSTOMER_PHONE_REQUIRED` | N/A | `validation_error` | Solicitar datos faltantes o aviso | Pedir dato faltante; **prohibido** afirmar que hubo registro o cita. |
| `404` | `RESOURCE_NOT_FOUND` | N/A | `resource_not_found` | Pedir corrección de dealer/vehículo | Indicar que la concesionaria o referencia no existe. |
| `409` | `PHONE_ALREADY_REGISTERED`, `IDEMPOTENCY_CONFLICT` | N/A | `conflict` | Escalar o pedir verificación sin PII | Mensaje neutral sin revelar datos del titular existente. |
| `429` / `503` / `500` | `UPSTREAM_UNAVAILABLE`, `INTERNAL_PERSISTENCE_ERROR` | N/A | `upstream_unavailable` / `internal_error` | Reintentar solo si `retryable: true` con misma clave; si falla, escalar | "No pudimos confirmar tu registro en este momento; un asesor dará seguimiento." |

### 9.4 Decisión 4 — Identidad e idempotencia
- El contrato separa explícitamente `customer` (solicitante), `vehicle` (automóvil permanente), `vehicle_brought_by` (portador físico opcional), `channel_context.verified_identity` / `verified_customer_id` (sesión confiable) y datos declarados por el usuario (sin coincidencia por nombre).
- Ante `503`/`429` (`retryable: true`), el Orquestador reintenta usando la **misma `idempotency_key`** y el mismo payload canónico; si el resultado devuelve `idempotent_replay: true`, no dispara una segunda notificación de confirmación al cliente.

### 9.5 Tabla de decisiones cerradas

| Decisión | Alternativa seleccionada | Alternativas descartadas | Justificación | Costo | Limitación pendiente |
|---|---|---|---|---|---|
| **Entorno DEV** | Lectura y escritura DEV en Supabase local | Lectura remota + escritura local (mixto) | Coherencia de migraciones (`007`) y datos sin tocar remoto | Requiere Docker local activo y credencial local de lectura si se usa RLS | `maintenance_catalog` local tiene `0` filas (requiere seed futuro) |
| **Comunicación** | `Execute Sub-workflow` + `Execute Workflow Trigger` | Webhook HTTP interno entre workflows | Menor superficie HTTP (`H-01`), trazabilidad padre–hijo y aislamiento de `service_role` | Requiere añadir `Execute Workflow Trigger` en fase de cableado | Los workflows actuales aún no tienen `Execute Workflow Trigger` |
| **Estados y HTTP** | Separar `http_status` de `service_requests.status` y `outcome` | Asumir HTTP `200`/`201` = cita confirmada | Evita falsas confirmaciones en correctivos (`pending_parts_verification`) y replays | Mayor detalle en nodo de mapeo del Orquestador | Aprobación humana (`02`) aún desacoplada |
| **Identidad e idempotencia** | `verified_customer_id` solo por sesión confiable + `idempotency_key` preservada | Reutilizar cliente por nombre o regenerar clave en reintento | Evita suplantación/colisión y evita solicitudes o confirmaciones duplicadas | El canal debe generar y retener `idempotency_key` | Integración de canales reales (web/Telegram) pendiente |
