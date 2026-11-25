# Workflows n8n

Guardar aquí exportaciones JSON sin credenciales ni secretos.

- `mazda-posventa-multichannel-adapter-dev-sanitized.json`: adaptador multicanal Web + Telegram (`active: false`). Usa exclusivamente `Webhook Telegram Adapter DEV` autenticado mediante `X-Telegram-Bot-Api-Secret-Token` (`TELEGRAM_WEBHOOK_SECRET_TOKEN`), captura conversacional explícita de consentimiento (`ACEPTO`), teléfono y vehículo en Telegram, y reutilización de `existing_request_id` / `existing_hold` en Web para no duplicar borradores ni holds.
- `mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json`: **orquestador oficial por defecto** (`active: false`, sin credenciales), basado en `@n8n/n8n-nodes-langchain.agent` (AI Agent + Gemini `models/gemini-3.5-flash` + `Simple Memory` + `Structured Output Parser` con `autoFix` + 3 `httpRequestTool` hacia `/api/v1/branches`, `/services` y `/availability`) para razonamiento autónomo y llamadas multi-paso a FastAPI.
- `mazda-posventa-orchestrator-dev-sanitized.json`: flujo de **respaldo** determinista con *pre-fetch* de sucursales/disponibilidad hacia Gemini/fallback sin tools dinámicos (`active: false`). Se promueve junto al stack y puede activarse en el adaptador usando `--use-backup-orchestrator` en `scripts/promote_n8n_workflows.py`.
- `mazda-posventa-slack-human-approval-dev-sanitized.json`: subworkflow DEV para Block Kit; queda inactivo, no contiene credenciales y remite las decisiones a FastAPI. La continuidad y confirmación de citas se implementan en el worker backend documentado en `docs/arquitectura/slack-outbox-v27.md`.
