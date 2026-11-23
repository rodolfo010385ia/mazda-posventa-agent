# Workflow Independiente de Persistencia en n8n DEV — `Mazda Posventa - Request Persistence DEV`

> Prototipo académico con datos 100% sintéticos. Workflow independiente (`ebP8p6MfX7NmVlef`, `active: false`, `11` nodos), sin modificar `0Vb7ADxHr6UglI59` ni `DpTKZWpjuEOapw1u`. Acepta tanto `Webhook Solicitud Persistencia` (`POST`) como `Execute Workflow Trigger` (`Envelope V1` / `Response V1`).

## 1. Arquitectura y nodos (`n8n/workflows/mazda-posventa-request-persistence-dev-sanitized.json`)

```mermaid
flowchart LR
    WH["1. Webhook Solicitud Persistencia<br/>(POST /mazda-posventa-request-persistence-dev)"] --> VAL["2. Validar Estructura Entrada<br/>(Code v2 - lista blanca y tipos)"]
    VAL --> IF1["3. If Entrada Estructuralmente Valida<br/>(If v2.4)"]
    IF1 -->|"false"| R400["4. Responder Error Validacion<br/>(Respond 400)"]
    IF1 -->|"true"| PREP["5. Preparar Payload RPC<br/>(Code v2 - p_payload)"]
    PREP --> RPC["6. Invocar RPC create_service_request<br/>(HTTP POST local, retryOnFail: false)"]
    RPC -->|"output 0 (respuesta HTTP)"| INT["7. Interpretar Respuesta RPC<br/>(Code v2 - 201/200/4xx/5xx)"]
    RPC -->|"output 1 (red / timeout / credencial)"| ERR["8. Manejar Error Conexion o Timeout<br/>(Code v2 - 503 sin PII)"]
    INT --> LOG["9. Registrar Evento Controlado<br/>(Code v2 - bitácora sin PII)"]
    ERR --> LOG
    LOG --> RESP["10. Responder al Solicitante<br/>(Respond to Webhook dinámico)"]
```

| # | Nodo | Tipo y versión | Responsabilidad |
|---|---|---|---|
| 1 | `Webhook Solicitud Persistencia` | `webhook` v2.1 | Disparador `POST` independiente (`responseMode: responseNode`, inactivo en DEV). |
| 2 | `Validar Estructura Entrada` | `code` v2 | Acepta solo campos permitidos, rechaza intentos de inyectar URL/tabla/función/método y valida tipos básicos (`400 VALIDATION_ERROR`). |
| 3 | `If Entrada Estructuralmente Valida` | `if` v2.4 | Separa entradas estructuralmente inválidas antes de invocar HTTP. |
| 4 | `Responder Error Validacion` | `respondToWebhook` v1.5 | Devuelve HTTP `400` estructurado. |
| 5 | `Preparar Payload RPC` | `code` v2 | Envuelve `{ p_payload }` para PostgREST RPC. |
| 6 | `Invocar RPC create_service_request` | `httpRequest` v4.5 | `POST` fijo a `http://supabase_kong_mazda-posventa-agent:8000/rest/v1/rpc/create_service_request`, `timeout: 5000`, `retryOnFail: false`, `neverError: true`, `onError: continueErrorOutput`, `httpCustomAuth`. |
| 7 | `Interpretar Respuesta RPC` | `code` v2 | Mapea `201`, `200`, `400`, `404`, `409`, `422` y `5xx` sin filtrar secretos ni PII. |
| 8 | `Manejar Error Conexion o Timeout` | `code` v2 | Maneja ausencia de credencial o caída/timeout de Supabase local (`503`, sin PII ni secretos). |
| 9 | `Registrar Evento Controlado` | `code` v2 | Genera `sanitized_log` únicamente con `correlation_id`, `idempotency_key`, `http_status`, `request_id` y `error_code` (sin teléfono, correo, nombre ni síntomas). |
| 10 | `Responder al Solicitante` | `respondToWebhook` v1.5 | Responde con el código HTTP exacto (`$json.http_status`) y cuerpo JSON sanitizado. |

## 2. Configuración manual de credencial en n8n local (para pruebas vivas)

1. En n8n local, ir a **Settings → Credentials → Add Credential**.
2. Seleccionar tipo **`Custom Auth`** (`httpCustomAuth`).
3. Nombrar **`Supabase Local Service Role Auth`**.
4. Configurar el JSON con la clave `SERVICE_ROLE_KEY` de `npx supabase status` (nunca en Git ni en el navegador):
   ```json
   {
     "headers": {
       "apikey": "<LOCAL_SERVICE_ROLE_KEY>",
       "Authorization": "Bearer <LOCAL_SERVICE_ROLE_KEY>"
     }
   }
   ```
5. Asignar la credencial al nodo **`Invocar RPC create_service_request`** del workflow `Mazda Posventa - Request Persistence DEV` (`ebP8p6MfX7NmVlef`).

## 3. Integración con el Orquestador (`TAREA 8.3.2`)

- El Orquestador (`0Vb7ADxHr6UglI59`, `n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json`, `23` nodos, `active: false`) invoca `ebP8p6MfX7NmVlef` mediante `Execute Sub-workflow` (`Ejecutar Persistencia Subworkflow`) tras superar `Preparar Envelope Persistencia` y `If Guardia Persistencia OK`, sin poseer ni recibir `service_role`.
- `Integrar Respuesta Persistencia V1` exige `internal_status === 'confirmed'` para confirmar cita y desactiva `notify_customer_confirmation` cuando `idempotent_replay: true`.
