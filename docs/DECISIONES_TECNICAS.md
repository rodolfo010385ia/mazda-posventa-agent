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
- Repositorio y control de versiones: GitHub (`feat/n8n-assistant-core`, sin commits directos a `main`).
- **Modelo unificado de disponibilidad por sucursal (`docs/arquitectura/modelo-disponibilidad-sucursal.md`):** se extiende el esquema inicial (`001`–`004`) de forma aditiva con `services`, `dealer_services`, `dealer_calendar_exceptions`, `slot_holds`, la vista `v_branch_availability` (`security_invoker = true`) y funciones transaccionales (`create_slot_hold`, `release_slot_hold`, `expire_stale_slot_holds`, `confirm_appointment_from_slot`) con bloqueo `FOR UPDATE` y restricción `(reserved_count + held_count) <= capacity`, para que portal web, Telegram y la futura API REST `/api/v1/` compartan una única fuente de verdad. Validado localmente con `pgTAP` (`74/74`); sin cambios en Supabase remoto.
- **API REST `/api/v1` con FastAPI (`docs/arquitectura/api-disponibilidad-v1.md`):** implementada sobre HTTP/PostgREST (`httpx`) contra Supabase local para evitar dependencias nativas de PostgreSQL en Python 3.15; reutiliza Supabase Auth (`Bearer` JWT + `advisor_profiles`) y `X-API-Key` interna para mutaciones y consultas privadas, manteniendo `service_role` exclusivamente en backend. Validada con `15/15 PASS` en `pytest` y `74/74 PASS` en `pgTAP`.

## Criterios
- El agente no puede aprobar sus propias acciones ni modificar estados críticos sin autorización humana verificada.
- Gemini solo propone clasificación orientativa; n8n valida determinísticamente intenciones, reglas de seguridad y transiciones.
- Como `service_role` elude RLS, cualquier operación de escritura desde n8n debe restringirse estrictamente a endpoints y columnas acotadas.
- Supabase será la persistencia principal; no duplicar almacenamiento en Sheets sin necesidad.
- Telegram complementa al portal web como canal de conversación y pruebas.
- Python se utiliza para validación de contratos, reglas deterministas y pruebas automatizadas reproducibles.
- El prototipo usa datos sintéticos y no se conecta a sistemas productivos de Mazda.
- **Evolución hacia un estilo híbrido idiomático de n8n**: en la fase DEV se priorizó un pipeline determinista con nodos `Code` y simuladores locales para garantizar 0 llamadas externas y validación estricta de contratos. En las siguientes etapas de integración real se buscará que los flujos adopten progresivamente nodos nativos de n8n (`Telegram Trigger`, `Chat Trigger`, `Set` para normalización, `Google Gemini Chat Model` con modelo de respaldo y `Simple Memory`, nodos nativos de notificación/aprobación HITL y `errorWorkflow`), **conservando siempre** las guardias deterministas previas y sin delegar al LLM escrituras en Supabase ni confirmaciones de citas.

## Pendientes de validar
- Ejecución viva de los workflows V1, V2 y aprobación humana dentro de la instancia local n8n 2.47.5 con credenciales configuradas manualmente.
- Configuración y prueba de autenticación/lectura/escritura de Supabase desde n8n, con permisos mínimos y datos sintéticos.
- Integración real de Gemini desde n8n, incluidos límites de cuota y reintentos HTTP.
- Ejecución de extremo a extremo de aprobación humana: JWT de Supabase Auth, validación de concesionaria, autorización explícita y auditoría de transiciones.
- Catálogo definitivo y vigencia de precios en la fuente pública de referencia.
- Integración del portal web HTML y del bot de Telegram contra los webhooks locales de n8n.
- KPI operativo y método de medición con resultados observados.
