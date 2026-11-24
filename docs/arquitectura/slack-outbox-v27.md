# Integración Slack y worker outbox sobre V2.7

## Estado

Implementación en `feature/slack-outbox-v27`, derivada de `2debb20ee764c5db97af74df2f71349534deb226`. El código y el workflow son DEV: no se configuró una app real de Slack, no se activó n8n y no se ejecutaron llamadas externas.

## Flujo de aprobación

1. El workflow Block Kit inactivo prepara una notificación mínima para solicitudes `pending_approval`; omite nombres, teléfono, correo y texto libre del cliente.
2. `POST /api/v1/slack/interactions` valida la firma HMAC v0 y una ventana de 5 minutos, luego valida workspace, canal y usuario Slack contra configuración del backend.
3. El usuario Slack debe tener una correspondencia local `SLACK_ADVISOR_MAPPING` hacia un UUID de `advisor_profiles`. La RPC V2.7 `process_advisor_decision` vuelve a validar estado, asesor activo, rol, sucursal, hold y vigencia de 30 minutos. Slack no proporciona autoridad de identidad al cliente.
4. La RPC conserva `pending_approval` al autorizar, escribe el evento y crea `booking_continuation_outbox` atómicamente. El rechazo exige observaciones y no llega al worker de reserva.

## Worker de continuidad

`python -m api.jobs.process_booking_outbox` procesa una tanda; `run_booking_outbox_worker()` permite ejecutar polling como proceso separado. El worker llama `claim_booking_continuation` (lease y `SKIP LOCKED`), comprueba que el hold corresponda a solicitud y sucursal, y llama a `POST /api/v1/appointments` con la clave idempotente persistida. FastAPI delega la confirmación a `confirm_appointment_from_slot`, que revalida disponibilidad y consume el hold de forma transaccional. El worker informa éxito a `record_booking_continuation_result` con el `claim_token`.

Si el proceso cae tras confirmar, puede reclamar el evento al vencer el lease. Se admite el hold `converted` en la repetición y se conserva la misma clave; la confirmación V2.7 debe devolver la misma cita idempotentemente. Los errores se traducen a códigos allowlist; mensajes de excepción, tokens y credenciales no se guardan ni se registran. Un resultado que no pueda guardarse queda recuperable por lease, y no se declara procesado fuera de la RPC.

## Configuración local

- `SLACK_SIGNING_SECRET`, `SLACK_BOT_TOKEN`, `SLACK_TEAM_ID`, `SLACK_APPROVAL_CHANNEL_ID` y `SLACK_ADVISOR_MAPPING` se configuran solo en variables de entorno/`.env` local, nunca en Git.
- El workflow usa credencial n8n `httpHeaderAuth` manual para publicar; la exportación en Git no contiene credenciales y permanece `active: false`.
- El worker requiere `SUPABASE_SERVICE_ROLE_KEY` solo en su proceso backend y `API_INTERNAL_TOKEN` para FastAPI. No ejecutar este proceso con credenciales en cliente, Slack o n8n.
- Para polling continuo se recomienda un único servicio worker interno; varios workers son compatibles por `SKIP LOCKED` y leases. La ejecución y despliegue quedan fuera de esta tarea.

## Verificación y límites

Las pruebas de Slack usan mocks para firma, allowlists, identidad asignada, rechazo y RPC. Los errores 4xx de negocio lanzados por `SupabaseGateway.rpc()` se convierten a HTTP 200 con respuesta efímera para `block_actions` o actualización del modal para `view_submission`; los errores 5xx se conservan como errores HTTP para permitir reintentos. Las pruebas del worker usan un gateway/API simulados. La suite focalizada Slack/worker pasó **22/22** el 2026-11-24 usando `/private/tmp/mazda-posventa-slack-venv/bin/python -m pytest -p no:cacheprovider`; emitió una advertencia de deprecación Starlette/httpx. No son pruebas de integración real con Supabase, Slack ni n8n. La validación E2E requiere el stack Supabase local V2.7 y credenciales sintéticas locales; no se permite apuntar a Supabase remoto.
