# Arquitectura y Configuración Local — Mazda Posventa Agent (n8n 2.47.5)

> Prototipo académico con datos 100% sintéticos. No se conecta a sistemas productivos de Mazda ni sustituye diagnósticos mecánicos profesionales.

## 1. Arquitectura modular

La solución separa la clasificación probabilística (Gemini) del control determinista de negocio, seguridad y persistencia (n8n + Supabase):

> [!NOTE]
> **Arquitectura objetivo.** El siguiente diagrama describe la arquitectura objetivo con integraciones reales a Supabase y Gemini. **La ejecución actualmente comprobada es el `Orchestrator DEV` con simuladores deterministas** (sección 2.4), ejecutado manualmente en n8n 2.47.5 sin llamadas HTTP externas. Los nodos de idempotencia, clasificación con Gemini, registro en `error_logs` y aprobación humana de este diagrama **aún no se han ejecutado contra servicios reales**.

```mermaid
flowchart LR
    CH["Canal Web / Telegram"] --> WH["Webhook Entrada n8n"]
    WH --> G1["Validación de Esquema y Guardia Previa (V2)"]
    G1 -->|"Inválido / Injection"| RBLK["Respuesta 400 / 403"]
    G1 -->|"Válido"| IDEM["Verificar Idempotencia (Supabase REST)"]
    IDEM --> GEM["Clasificar con Gemini (Google AI Studio)"]
    GEM --> G2["Reglas Deterministas y Lista Blanca de Intenciones"]
    G2 -->|"Fallo API"| ERR["Registrar en error_logs + Fallback 503"]
    G2 -->|"Preventivo válido"| PREV["Catálogo + Disponibilidad Simulada -> Confirmación"]
    G2 -->|"Correctivo / Seguridad"| CORR["Estado pending_parts_verification -> Alerta Asesor"]
    CORR --> APP["Workflow 02: Aprobación Humana (Webhook)"]
    APP --> AUTH["Autenticar Bearer en Supabase Auth + advisor_profiles"]
    AUTH --> REVAL["Validar Transición + Revalidar Slot -> confirmed/rejected"]
```

### Principios de seguridad aplicados
1. **Gemini no elige endpoints ni ejecuta SQL**: únicamente propone un JSON compatible con `n8n/schemas/gemini-classification.schema.json`.
2. **Lista blanca determinista en n8n**: cualquier intención fuera de `preventive_maintenance`, `corrective_triage`, `appointment_availability`, `ambiguous`, `out_of_scope` o `prompt_injection` se degrada a `ambiguous`.
3. **Aislamiento de aprobación humana**: el workflow `02 - Mazda Posventa - Aprobacion Humana` exige token `Bearer` de Supabase Auth, verifica la identidad contra `/auth/v1/user`, exige pertenencia a la misma concesionaria, valida la máquina de estados, exige `observations` al rechazar o marcar `parts_unavailable`, y revalida disponibilidad del horario antes de confirmar (`confirmed`).
4. **Credenciales y `service_role`**: dado que `anon` y `authenticated` no tienen `INSERT`/`UPDATE`/`DELETE` en Supabase (migración `004`), las escrituras controladas desde n8n deben usar una credencial de backend almacenada **exclusivamente en el almacén de credenciales de n8n**. Como `service_role` elude RLS, cada nodo HTTP Request se limita a rutas fijas y operaciones mínimas explícitas.

---

## 2. Descripción de workflows y sus nodos

### 2.1 `01 - Mazda Posventa - Orquestador V1` (`n8n/versions/v1/01-mazda-posventa-orchestrator-v1.json`)
| Orden | Nodo | Tipo n8n | Responsabilidad |
|---|---|---|---|
| 1 | `Webhook Entrada` | `webhook` | Recibe `POST /webhook/v1/mazda-posventa/assistant` desde web o Telegram. |
| 2 | `Validar Entrada` | `code` | Valida estructura JSON, `channel`, `correlation_id`, `idempotency_key`, `message` y `customer.first_name`. |
| 3 | `If Entrada Valida` | `if` | Desvía entradas inválidas hacia `Responder Error Validacion` (HTTP 400). |
| 4 | `Verificar Idempotencia Supabase` | `httpRequest` | Consulta `service_requests` por `idempotency_key` para prevenir duplicados. |
| 5 | `Clasificar con Gemini V1` | `httpRequest` | Invoca Google AI Studio (`gemini-2.0-flash`) con `responseMimeType: application/json`, sin reintentos automáticos. |
| 6 | `Validar Decision Determinista` | `code` | Aplica lista blanca de intenciones, asigna estado interno/visible y deriva casos correctivos/seguridad a `pending_parts_verification`. |
| 7 | `Responder Cliente V1` | `respondToWebhook` | Devuelve la respuesta JSON conforme a `assistant-response.schema.json`. |

### 2.2 `01 - Mazda Posventa - Orquestador V2` (`n8n/versions/v2/01-mazda-posventa-orchestrator-v2.json`)
| Orden | Nodo | Tipo n8n | Responsabilidad (mejoras respecto a V1) |
|---|---|---|---|
| 1 | `Webhook Entrada` | `webhook` | Recibe `POST /webhook/v2/mazda-posventa/assistant`. |
| 2 | `Validar Esquema y Guardia Previa` | `code` | Validación estricta (regex en IDs, `make === "Mazda"`, enteros en año/km) + **guardia determinista anti-prompt-injection previa a Gemini**. |
| 3 | `If Entrada Segura y Valida` | `if` | Bloquea con HTTP 403 (`security_blocked`) o HTTP 400 (`VALIDATION_ERROR`) antes de consumir cuota externa. |
| 4 | `Verificar Idempotencia Supabase` | `httpRequest` | Consulta idempotencia con `retryOnFail: true` (`maxTries: 2`). |
| 5 | `Clasificar con Gemini V2` | `httpRequest` | Envuelve el texto en `<user_input>...</user_input>` y aplica `retryOnFail: true` (`maxTries: 2`, espera `1000 ms`). |
| 6 | `Validar Decision y Reglas Negocio V2` | `code` | Lista blanca de intenciones + detección determinista de palabras críticas de seguridad + detección de datos faltantes de vehículo (`ambiguous`). |
| 7 | `If Fallo API` | `if` | Detecta fallo persistente tras reintentos. |
| 8 | `Registrar Error Sanitizado` | `httpRequest` | Inserta registro sanitizado en `error_logs` sin exponer secretos. |
| 9 | `Responder Cliente V2` | `respondToWebhook` | Devuelve HTTP 200 o 503 con contrato estandarizado. |

### 2.3 `02 - Mazda Posventa - Aprobacion Humana` (`n8n/workflows/02-mazda-posventa-human-approval.json`)
| Orden | Nodo | Tipo n8n | Responsabilidad |
|---|---|---|---|
| 1 | `Webhook Aprobacion Humana` | `webhook` | Recibe `POST /webhook/v1/mazda-posventa/approval`. |
| 2 | `Validar Token y Payload` | `code` | Exige header `Authorization: Bearer`, `request_id`, `idempotency_key`, `action` permitida y `observations` obligatorias para `parts_unavailable`/`reject`. |
| 3 | `If Payload y Token Presentes` | `if` | Rechaza peticiones incompletas con HTTP 400. |
| 4 | `Autenticar Asesor Supabase Auth` | `httpRequest` | Valida el JWT contra `/auth/v1/user` (no confía en identidades enviadas en el cuerpo). |
| 5 | `Preparar Validacion Transicion` | `code` | Verifica sesión activa, mapa de transiciones permitidas y marca `requires_slot_revalidation` cuando `action === "authorize"`. |
| 6 | `Responder Decision Aprobacion` | `respondToWebhook` | Devuelve HTTP 200 o HTTP 401 si la sesión es inválida. |

### 2.4 `Mazda Posventa Agent - Orchestrator DEV` (`n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json`)

> **Advertencia de alcance DEV**: Este workflow está diseñado exclusivamente para validación estructural y pruebas controladas con datos sintéticos en n8n 2.47.5. **No existe todavía persistencia real en Supabase, reserva real de citas, notificación real a asesores ni ejecución HTTP real de Gemini.** Todos los reintentos, consultas de idempotencia y registros de error (`logged: false`, `log_simulated: true`) son simulados en memoria.

```mermaid
flowchart LR
    WH["1. Webhook Entrada (v2.2)"] --> VAL["2. Validar Contrato y Guardia Previa (Code v2)"]
    VAL --> SW1["3. Switch Guardia Previa (v3.5)"]
    SW1 -->|"0: invalid (400)"| R400["4. Responder Bloqueo o Validacion (400/403)"]
    SW1 -->|"1: prompt_injection (403)"| R400
    SW1 -->|"2: safety_critical (200)"| RSEC["5. Responder Escalamiento Critico (draft, safety_alert: true)"]
    SW1 -->|"3: continue"| IDEM["6. Simular Consulta Idempotencia (Code v2)"]
    SW1 -->|"4: fallback"| LOG["11. Registrar Error Sanitizado (Code v2)"]

    IDEM --> SW2["7. Switch Estado Idempotencia (v3.5)"]
    SW2 -->|"0: existing"| RIDEM["8. Responder Solicitud Existente (sin Gemini)"]
    SW2 -->|"1: error"| LOG
    SW2 -->|"2: new"| GEM["9. Simular Clasificacion Gemini (Code v2)"]
    SW2 -->|"3: fallback"| LOG

    GEM --> SW3["10. Switch Resultado Gemini (v3.5)"]
    SW3 -->|"0: ok / simulated_retry"| DEC["12. Validar Decision y Reglas Negocio (Code v2)"]
    SW3 -->|"1: failed_after_retry"| LOG
    SW3 -->|"2: fallback"| LOG

    LOG --> R503["14. Responder Error API (503, logged: false)"]
    DEC --> RCLI["13. Responder Cliente (200)"]
```

| # | Nodo | Tipo y versión | Responsabilidad |
|---|---|---|---|
| 1 | `Webhook Entrada` | `webhook` v2.2 | Recibe `POST /webhook/dev/mazda-posventa/orchestrator` (`responseMode: responseNode`). |
| 2 | `Validar Contrato y Guardia Previa` | `code` v2 | Valida estrictamente `assistant-request.schema.json` (`additionalProperties: false`), detecta `prompt_injection` y señales críticas de seguridad (`frenar`, `frenado`, `freno`, `frenos`, `pedal esponjoso`, `dirección`, `volante trabado`, `humo`, `fuego`, `fuga`, etc.) antes de cualquier clasificación. |
| 3 | `Switch Guardia Previa` | `switch` v3.5 | Enruta `invalid`, `prompt_injection`, `safety_critical`, `continue` y `fallback`. |
| 4 | `Responder Bloqueo o Validacion` | `respondToWebhook` v1.5 | Responde HTTP 400 (`VALIDATION_ERROR`) o HTTP 403 (`security_blocked`). |
| 5 | `Responder Escalamiento Critico` | `respondToWebhook` v1.5 | Responde HTTP 200 con `outcome: escalated_to_human`, `internal_status: draft`, `safety_alert: true`, `data.escalation_type: safety_critical_priority`, `parts_verification_required: false`, `advisor_notified: false`. |
| 6 | `Simular Consulta Idempotencia` | `code` v2 | Simula determinísticamente estados `existing` (`idem_existing_*`), `error` (`idem_db_error_*`) y `new` sin llamadas HTTP a Supabase. |
| 7 | `Switch Estado Idempotencia` | `switch` v3.5 | Enruta `existing`, `error`, `new` y `fallback`. |
| 8 | `Responder Solicitud Existente` | `respondToWebhook` v1.5 | Devuelve la respuesta simulada previa y corta el flujo (`gemini_skipped: true`). |
| 9 | `Simular Clasificacion Gemini` | `code` v2 | Simula clasificación sintética determinista sin HTTP: `idem_tc05_retry_ok` simula reintento (`attempts: 2`, `recovered_by: simulated_retry`); `idem_tc05_0005` simula fallo persistente (`GEMINI_429_EXHAUSTED`). |
| 10 | `Switch Resultado Gemini` | `switch` v3.5 | Enruta `ok`, `failed_after_retry` y `fallback`. |
| 11 | `Registrar Error Sanitizado` | `code` v2 | Construye en memoria `error_log_entry` sanitizado con `logged: false`, `log_simulated: true`, `request_persisted: false` y `recovered_by: human_contact_recommended`. |
| 12 | `Validar Decision y Reglas Negocio` | `code` v2 | Aplica lista blanca de intenciones, evita `confirmed` prematuro (preventivo queda en `draft` + `provisional_stage: pending_catalog_and_slot_verification`), asigna `pending_parts_verification` solo a correctivo no crítico y no permite que Gemini anule `safety_alert`. |
| 13 | `Responder Cliente` | `respondToWebhook` v1.5 | Devuelve JSON conforme a `assistant-response.schema.json` (HTTP 200). |
| 14 | `Responder Error API` | `respondToWebhook` v1.5 | Devuelve HTTP 503 indicando que la solicitud **no fue registrada** y recomendando contacto humano (`human_contact_recommended`). |

---

## 3. Estrategia V1 → V2 (mejora concreta y medible)

> **Alcance de la verificación**: las métricas de esta tabla fueron **verificadas únicamente mediante pruebas Python locales deterministas** (`TC-10` y casos asociados) con dobles de prueba en memoria, y parcialmente en n8n mediante el `Orchestrator DEV` con simuladores. **No se han comprobado con integraciones reales**: ningún reintento contra la API real de Gemini, ninguna escritura real en `error_logs` de Supabase y ninguna ejecución en n8n de los workflows V1/V2 con credenciales.

| Dimensión | V1 (`n8n/versions/v1/`) | V2 (`n8n/versions/v2/`) | Métrica verificada en pruebas locales | Integración real |
|---|---|---|---|---|
| **Anti-prompt-injection** | Depende de que Gemini clasifique `prompt_injection` | Guardia determinista previa + delimitadores `<user_input>` | `TC-04`/`TC-10`: llamadas simuladas a Gemini pasan de `1` (V1) a `0` (V2) | Pendiente |
| **Ambigüedad por datos faltantes** | Depende de la clasificación del modelo | Regla determinista obliga a `ambiguous` si falta `model`, `model_year` u `odometer_km` | `TC-02`: la solicitud incompleta de prueba pide aclaración | Pendiente |
| **Recuperación ante error de API** | Sin reintento (`1` intento) y sin registro de error | `retryOnFail: true` (`maxTries: 2`, espera 1s) + registro sanitizado de error | `TC-05`/`TC-10`: recuperación ante fallo transitorio simulado y registro en memoria en fallo persistente | Pendiente (sin reintento HTTP real ni escritura en `error_logs`) |
| **Detección de seguridad** | Solo depende de `safety_signals` del modelo | Combina `safety_signals` + diccionario determinista de palabras críticas | `TC-07`/`TC-10`: `safety_alert: true` aun si el doble de prueba omite la señal | Pendiente |

---

## 4. Instrucciones de configuración local en n8n 2.47.5

Los archivos JSON exportados no contienen credenciales ni secretos. Para ejecutarlos en la instancia local de n8n 2.47.5:

1. **Importar los workflows** desde la interfaz de n8n (*Workflows → Import from File*):
   - `n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json` *(versión DEV 100% simulada, sin credenciales ni llamadas HTTP externas)*.
   - `n8n/versions/v1/01-mazda-posventa-orchestrator-v1.json`
   - `n8n/versions/v2/01-mazda-posventa-orchestrator-v2.json`
   - `n8n/workflows/02-mazda-posventa-human-approval.json`
2. **Crear credenciales manualmente en n8n** (*Settings → Credentials*):
   - **Credencial 1 — `Supabase Backend Header Auth`** (`Header Auth`):
     - Header Name: `apikey` (y agregar `Authorization: Bearer <clave>` en el perfil de credencial o header gestionado por n8n).
     - **Advertencia**: no escribir la clave en nodos ni exportar workflows con credenciales. Limitar su uso a Supabase local o desarrollo sintético.
   - **Credencial 2 — `Gemini AI Studio Query Auth`** (`Query Auth`):
     - Query Parameter Name: `key`
     - Value: API key de Google AI Studio (plan gratuito).
3. **Variables de entorno opcionales en el contenedor `n8n`**:
   - `SUPABASE_REST_URL=http://supabase_kong_mazda-posventa-agent:8000/rest/v1`
   - `SUPABASE_AUTH_URL=http://supabase_kong_mazda-posventa-agent:8000/auth/v1`
   - `GEMINI_API_URL=https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent`
4. **Asignar credenciales en los nodos HTTP Request** importados y activar el workflow en modo de prueba antes de ejecutar los casos `BLOCKED`.

---

## 5. Limitaciones y riesgos conocidos

1. **Integraciones reales pendientes**: La suite local Python pasó (`13/13 PASS`) y las ejecuciones manuales simuladas en n8n 2.47.5 (`Orchestrator DEV`, `executionId` `61`–`73`) pasaron (`13/13 PASS`, sin HTTP externo), pero la ejecución real contra **Gemini** y **Supabase** (persistencia real, reserva real de citas, notificación real a asesores y reintentos HTTP reales) sigue **BLOCKED / pendiente** hasta configurar credenciales manuales y autorizar la fase de integración viva.
2. **Cuota gratuita de Google AI Studio**: El plan gratuito de Gemini puede devolver `HTTP 429` bajo carga; V2 mitiga esto con guardia previa, reintento acotado y fallback controlado.
3. **Privilegios de `service_role` en Supabase**: Como `service_role` elude RLS, cualquier escritura desde n8n debe limitarse estrictamente a los endpoints definidos y nunca exponerse al navegador ni al modelo LLM.
4. **Datos y catálogo sintéticos**: Los precios, actividades y disponibilidad de citas son ficticios/referenciales y no representan disponibilidad real ni tarifas oficiales de distribuidores Mazda.
5. **Validación completa de escritura en aprobación humana**: El workflow `02` valida autenticación Bearer y transiciones; los nodos de escritura final (`PATCH service_requests`, `INSERT appointments` y `INSERT approval_events`) deberán probarse primero contra Supabase local antes de cualquier integración adicional.

---

## 6. Evolución planeada hacia un estilo más nativo de n8n

En la fase DEV (`Orchestrator DEV`) se optó deliberadamente por un pipeline determinista apoyado en nodos `Code` y `Switch` para validar contratos estrictos y ejecutar `TC-01`–`TC-08b` con **0 llamadas externas**.

Para las siguientes etapas de integración real se plantea evolucionar hacia una **arquitectura híbrida más idiomática de n8n**:
- **Canales y normalización nativos**: incorporar `Telegram Trigger` y `Chat Trigger` junto al `Webhook` del portal HTML, normalizando entradas con nodos `Set` en lugar de bloques extensos de `Code`.
- **Capa conversacional nativa**: emplear el nodo nativo `Google Gemini Chat Model` (con modelo de respaldo y `Simple Memory`) acotado a orientación/clasificación y consultas de solo lectura.
- **Resiliencia y aprobación nativa**: integrar nodos nativos de notificación/aprobación humana (HITL) y un `errorWorkflow` dedicado para fallos no capturados.
- **Controles inamovibles**: mantener siempre las guardias deterministas previas (contrato, anti-prompt-injection y seguridad crítica de frenos/dirección) y el control de estados/escrituras fuera de la autonomía del modelo LLM.
