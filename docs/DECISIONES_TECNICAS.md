# Decisiones técnicas

## Confirmadas
- Canales de interacción: web HTML y Telegram.
- Motor de orquestación: n8n local (`2.47.5`).
- Modelo: Gemini mediante Google AI Studio, plan gratuito.
- Aprobación humana: módulo desacoplado en n8n mediante webhook dedicado (`02-mazda-posventa-human-approval.json`), compatible con vista del asesor, Slack o correo electrónico, autenticado vía Supabase Auth (`Bearer` JWT) y validado por concesionaria y máquina de estados.
- Persistencia: Supabase (credencial de backend almacenada exclusivamente en n8n; sin cambios ni escrituras en Supabase remoto durante desarrollo local).
- Contratos JSON y esquemas de validación: definidos en `n8n/schemas/` (`assistant-request`, `assistant-response`, `approval-webhook-request`, `gemini-classification`).
- Pruebas automatizadas locales: Python con biblioteca estándar (`unittest`) sin dependencias externas para garantizar reproducibilidad en macOS Intel.
- Estrategia de mejora V1 → V2: V2 añade guardia previa anti-prompt-injection, detección determinista de datos faltantes de vehículo, delimitadores `<user_input>`, reintentos HTTP (`maxTries: 2`) y registro sanitizado en `error_logs`.
- Repositorio y control de versiones: GitHub (`feat/n8n-assistant-core`, sin commits directos a `main`).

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
- Catálogo definitivo y vigencia de precios en la fuente pública de referencia.
- Integración del portal web HTML y del bot de Telegram contra los webhooks locales de n8n.
- Límites de cuota reales de Gemini en pruebas vivas y KPI operativo medido.
