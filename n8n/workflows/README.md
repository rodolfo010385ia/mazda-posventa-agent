# Workflows n8n

Guardar aquí exportaciones JSON sin credenciales ni secretos.

- `mazda-posventa-multichannel-adapter-dev-sanitized.json`: adaptador multicanal Web + Telegram (`active: false`). Usa exclusivamente `Webhook Telegram Adapter DEV` autenticado mediante `X-Telegram-Bot-Api-Secret-Token` (`TELEGRAM_WEBHOOK_SECRET_TOKEN`), captura conversacional explícita de consentimiento (`ACEPTO`), teléfono y vehículo en Telegram, y reutilización de `existing_request_id` / `existing_hold` en Web para no duplicar borradores ni holds.
- `mazda-posventa-slack-human-approval-dev-sanitized.json`: subworkflow DEV para Block Kit; queda inactivo, no contiene credenciales y remite las decisiones a FastAPI. La continuidad y confirmación de citas se implementan en el worker backend documentado en `docs/arquitectura/slack-outbox-v27.md`.
