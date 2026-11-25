# Decisiones técnicas

## Confirmadas
- Canales de interacción previstos para el prototipo: web HTML y Telegram. Su integración funcional contra n8n sigue pendiente.
- Motor de orquestación seleccionado: n8n local (versión comprobada: `2.47.5`).
- Modelo seleccionado: Gemini mediante Google AI Studio, plan gratuito. La ejecución HTTP real desde n8n con credenciales configuradas sigue pendiente.
- **Aprobación humana:** se diseñó y versionó un módulo desacoplado en n8n mediante webhook dedicado (`02-mazda-posventa-human-approval.json`). La autenticación de extremo a extremo con Supabase Auth (`Bearer` JWT), la validación de concesionaria y las transiciones de la máquina de estados aún no se han ejecutado ni verificado en una integración viva. La vista del asesor, Slack o correo electrónico son posibles superficies de interacción/notificación; no se consideran integradas todavía.
- **Persistencia:** Supabase es el motor de persistencia seleccionado. La configuración de credenciales de backend en n8n y las operaciones reales de lectura y escritura quedan pendientes de la fase de integración. No se han ejecutado escrituras remotas desde n8n.
- Contratos JSON y esquemas de validación: definidos y versionados en `n8n/schemas/` (`assistant-request`, `assistant-response`, `approval-webhook-request`, `gemini-classification`).
- Pruebas automatizadas locales: Python con biblioteca estándar (`unittest`) sin dependencias externas para garantizar reproducibilidad en macOS Intel.
- **Estrategia de mejora V1 → V2:** el diseño/versionado de V2 incorpora guardia previa anti-prompt-injection, detección determinista de datos faltantes de vehículo, delimitadores `<user_input>`, reintentos HTTP (`maxTries: 2`) y registro sanitizado previsto en `error_logs`. Estas capacidades no equivalen a una ejecución real de V2: los reintentos HTTP, la conexión a Gemini/Supabase y la escritura de registros aún no se han probado de extremo a extremo en n8n.
- Repositorio y control de versiones: GitHub; trabajar en ramas de funcionalidad y no hacer commits directos a `main`.
- **Modelo unificado de disponibilidad por sucursal (`docs/arquitectura/modelo-disponibilidad-sucursal.md`):** se extiende el esquema inicial (`001`–`004`) y de operación (`005`–`010`) de forma aditiva (`011`–`012`) con `services`, `dealer_services`, `dealer_calendar_exceptions`, `slot_holds`, la vista `v_branch_availability` (`security_invoker = true`) y funciones transaccionales (`create_slot_hold`, `release_slot_hold`, `expire_stale_slot_holds`, `confirm_appointment_from_slot`) con bloqueo `FOR UPDATE` y restricción `(reserved_count + held_count) <= capacity`, para que portal web, Telegram y la API REST `/api/v1` compartan una única fuente de verdad.
- **API REST `/api/v1` con FastAPI (`docs/arquitectura/api-disponibilidad-v1.md`):** implementada sobre HTTP/PostgREST (`httpx`) contra Supabase local para evitar dependencias nativas de PostgreSQL en Python 3.15; reutiliza Supabase Auth (`Bearer` JWT + `advisor_profiles`) y `X-API-Key` interna para mutaciones y consultas privadas, manteniendo `service_role` exclusivamente en backend.
- **Alineación de FastAPI `/api/v1` al contrato V2.7 (`013`–`016`):** sobre `feature/v27-api-chatbot-telegram` se actualizó la API para operar bajo privilegios mínimos `service_role` (solo `SELECT` en tablas críticas y mutaciones vía RPCs `SECURITY DEFINER`):
  - `POST /api/v1/requests/draft` envuelve `create_draft_service_request(p_payload)` con consentimiento de privacidad versionado (`v2.5-syn`).
  - `POST /api/v1/availability/holds` exige `request_id` (después de autenticar, para conservar `401` antes de `422`) y delega en `create_slot_hold`.
  - `POST /api/v1/approvals/decision` envuelve `process_advisor_decision(p_payload)` fijando `actor_user_id` desde Supabase Auth cuando el actor es asesor (y exigiendo `actor_user_id` explícito bajo `X-API-Key`), propagando errores JSON estructurados (`400`/`401`/`403`/`409`).
  - `POST /api/v1/appointments` adopta la firma V2.6/V2.7 `confirm_appointment_from_slot(p_request_id, p_approval_event_id, p_hold_token, p_idempotency_key)` sin permitir `confirmation_code` forjado por cliente, devolviendo `201 Created` en creación y `200 OK` en `idempotent_replay=true`, además de ampliar el mapeo `P0001 -> 409 AVAILABILITY_CONFLICT` en `api/supabase_client.py`.
- **Slack y continuidad outbox Codex sobre V2.7 (`feature/slack-outbox-v27`):** FastAPI valida la firma Slack, workspace, canal y un mapeo local `Slack user ID -> advisor_profiles.user_id`; `process_advisor_decision` conserva la autorización pendiente y encola la continuación de manera transaccional. Un worker backend reclama outbox y solo solicita confirmación a `POST /api/v1/appointments`, con la clave idempotente persistida; `confirm_appointment_from_slot` sigue siendo la única autoridad que crea la cita. `013`–`016` permanecen congeladas. No hay credenciales reales en Git; el workflow exportado queda inactivo. El detalle está en `docs/arquitectura/slack-outbox-v27.md`.

### Identidad de personas, vehículos e historial (decisión confirmada)
- Cada persona conserva su propio registro en `customers`; cada automóvil conserva una identidad permanente en `vehicles.id`.
- La relación entre personas y automóviles será múltiple y temporal mediante `vehicle_customer_relationships`. Una persona puede relacionarse con varios automóviles y un automóvil con varias personas simultáneamente.
- No se usará `customer_groups` como entidad obligatoria ni se requerirá autorización especial para que una persona relacionada solicite una cita.
- `service_requests.customer_id` conserva el significado de persona que realiza/representa la solicitud; `service_requests.vehicle_id` identifica el automóvil al que pertenece el historial.
- Se propone `service_requests.vehicle_brought_by_customer_id` nullable para registrar quién lleva físicamente el automóvil, que puede ser distinto de quien agenda.
- En una venta se cierran las relaciones anteriores y se crean las nuevas. No se cambia `vehicles.id`, ni se borran/reasignan solicitudes, citas o eventos históricos.
- `vehicles.customer_id` se conserva temporalmente por compatibilidad; no se interpretará como propietario exclusivo ni se migrará a relación `owner` sin evidencia. Un backfill heredado debe usar `legacy_association`.
- El historial técnico permanece con el vehículo, pero los datos personales, conversaciones y notas privadas de anteriores clientes no se transfieren automáticamente.
- Esta decisión está documentada en `docs/DECISION-MODELO-PERSONA-VEHICULO-HISTORIAL.md`. En la rama `feat/n8n-request-persistence` se implementaron y validaron localmente las migraciones aditivas `005`–`007`, el RPC transaccional `public.create_service_request(jsonb)`, la unicidad del teléfono E.164 (`public.customers.phone`, sin coincidencia por nombre y con auditoría en `customer_phone_audit`), los ajustes a los contratos (`n8n/schemas/`), las reglas deterministas en Python y las suites locales (`unittest` y `pgTAP`). La aplicación de migraciones y pruebas en Supabase remoto siguen pendientes de autorización explícita.

## Criterios
- El agente no puede aprobar sus propias acciones ni modificar estados críticos sin autorización humana verificada.
- Gemini solo propone clasificación orientativa; n8n valida determinísticamente intenciones, reglas de seguridad y transiciones.
- Como `service_role` elude RLS, cualquier operación de escritura desde n8n debe restringirse estrictamente a endpoints y columnas acotadas.
- Supabase será la persistencia principal; no duplicar almacenamiento en Sheets sin necesidad.
- Telegram complementa al portal web como canal de conversación y pruebas.
- Python se utiliza para validación de contratos, reglas deterministas y pruebas automatizadas reproducibles.
- El prototipo usa datos sintéticos y no se conecta a sistemas productivos de Mazda.
- **Evolución hacia un estilo híbrido idiomático de n8n**: en la fase DEV se priorizó un pipeline determinista con nodos `Code` y simuladores locales para garantizar 0 llamadas externas y validación estricta de contratos. En las siguientes etapas de integración real se buscará que los flujos adopten progresivamente nodos nativos de n8n (`Telegram Trigger`, `Chat Trigger`, `Set` para normalización, `Google Gemini Chat Model` con modelo de respaldo y `Simple Memory`, nodos nativos de notificación/aprobación HITL y `errorWorkflow`), **conservando siempre** las guardias deterministas previas y sin delegar al LLM escrituras en Supabase ni confirmaciones de citas.
- **Contrato de integración V1 entre workflows n8n (`docs/arquitectura/n8n-integration-contract-v1.md`):**
  1. **Entorno DEV coherente:** lecturas y escrituras DEV operarán contra Supabase local (`http://supabase_kong_mazda-posventa-agent:8000`); Supabase remoto queda fuera del circuito DEV.
  2. **Comunicación entre workflows:** se adopta **`Execute Sub-workflow`** + **`Execute Workflow Trigger`** (manteniendo `service_role` aislado en Persistencia y conservando su webhook independiente para pruebas DEV).
  3. **Estados de negocio vs HTTP:** HTTP `200`/`201` no equivale automáticamente a cita confirmada; solo `outcome: "confirmed"` con `service_requests.status = 'confirmed'` permite comunicar confirmación.
  4. **Identidad e idempotencia:** separación estricta entre solicitante, vehículo, portador e identidad verificada (`verified_customer_id`), conservando la misma `idempotency_key` en reintentos transitorios. Su implementación en workflows queda pendiente de autorización.

## Pendientes de validar
- Ejecución viva de los workflows V1, V2 y aprobación humana dentro de la instancia local n8n 2.47.5 con credenciales configuradas manualmente.
- Configuración y prueba de autenticación/lectura/escritura de Supabase desde n8n, con permisos mínimos y datos sintéticos.
- Integración real de Gemini desde n8n, incluidos límites de cuota y reintentos HTTP.
- Ejecución de extremo a extremo de aprobación humana: JWT de Supabase Auth, validación de concesionaria, autorización explícita y auditoría de transiciones.
- Catálogo definitivo y vigencia de precios en la fuente pública de referencia.
- Integración del portal web HTML y del bot de Telegram contra los webhooks locales de n8n.
- KPI operativo y método de medición con resultados observados.
- Implementación y pruebas de `vehicle_customer_relationships`, campo opcional de quién lleva el automóvil, backfill conservador, RLS y conservación del historial al transferir el vehículo.
- **Marco de infraestructura en 3 ambientes, Docker y evolución a CI/CD (`docs/arquitectura/infraestructura-ambientes-y-cicd.md`):** propuesto y documentado (pendiente de autorización para provisión remota):
  - `DEV` local en macOS Intel (`x86_64`/`linux/amd64`) con Supabase local, `n8n-dev` en Docker, FastAPI + Outbox Worker en contenedor y simulador local firmado HMAC de Slack (Slack no tiene servidor self-hosted).
  - `TEST` y `PROD` con proyectos Supabase Cloud separados (plan gratuito 2/2), instancias Docker locales aisladas `n8n-test` (`:5679`, Tailscale Funnel `:8443`) y `n8n-prod` (`:5680`, Tailscale Funnel `:443`) sobre `rodolfo010385ia.taila7fe53.ts.net`, espacios/apps gratuitos de Slack independientes, Frontend Web (`Dockerfile.web` en **Google Cloud Run**, URL `TEST` y URL `PROD`) y Backend FastAPI + Outbox Worker en **Google Cloud Run** (decisión confirmada por el usuario el 2026-11-24).
  - Evolución en dos etapas: Paso 1 (contenedores + ambientes operativos + verificación E2E real sin suposiciones) → Paso 2 (CI/CD en GitHub Actions con GHCR, `supabase db push` controlado y aprobación humana en `production`).
