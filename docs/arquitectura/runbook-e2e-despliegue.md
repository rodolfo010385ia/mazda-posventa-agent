# Runbook de infraestructura E2E y despliegue (`local`, `test`, `prod`)

> **Alcance:** Procedimiento reproducible y automatizado para preparar, validar y operar la arquitectura V2.7 en entorno **local** (Modalidad A sin túnel y Modalidad B con Slack/Telegram), **test** (QA/staging) y **producción**. Nunca versionar `.env`, tokens ni llaves privadas en Git.

---

## 1. Topología de componentes

1. **Base de datos y Auth (`Supabase`):** migraciones `001`–`016` + datos semilla sintéticos en `local`/`test`.
2. **API transaccional (`FastAPI`):** `uvicorn api.main:app` (`/health`, `/api/v1/branches`, `/requests/draft`, `/availability/holds`, `/approvals/decision`, `/appointments`, `/slack/interactions`).
3. **Worker Outbox (`api.jobs.process_booking_outbox`):** reclama eventos en `booking_continuation_outbox` y confirma citas llamando a `POST /api/v1/appointments` con `X-API-Key`.
4. **Proxy y Portal Web (`scripts/dev_panel_server.py` en local / reverse proxy TLS en test-prod):** sirve `frontend/chat.html` y `frontend/index.html`.
5. **Orquestación (`n8n`):** workflows sanitizados en `n8n/workflows/` (`active: false` en repositorio).

---

## 2. Matriz de configuración por entorno

| Variable | `local` (Modalidad A) | `test` (QA) | `prod` |
|---|---|---|---|
| `SUPABASE_URL` | `http://127.0.0.1:54321` | `https://<proyecto-test>.supabase.co` | `https://<proyecto-prod>.supabase.co` |
| `SUPABASE_ANON_KEY` | Generada por `supabase status` | Anon key de `test` | Anon key de `prod` |
| `SUPABASE_SERVICE_ROLE_KEY` | Generada por `supabase status` | Secret manager `test` | Secret manager `prod` |
| `API_INTERNAL_TOKEN` | Aleatorio local (`bootstrap-local`) | Secreto rotado QA (`>= 32` chars) | Secreto rotado Prod (`>= 32` chars) |
| `API_BASE_URL` | `http://127.0.0.1:8000` | URL interna HTTPS/VPC API `test` | URL interna HTTPS/VPC API `prod` |
| `SLACK_*` | Opcional (solo Modalidad B) | App Slack QA dedicada | App Slack Producción dedicada |
| `TELEGRAM_WEBHOOK_SECRET_TOKEN` | Opcional (solo Modalidad B) | Token `[A-Za-z0-9_-]{16,256}` | Token `[A-Za-z0-9_-]{16,256}` |

---

## 3. Procedimiento automatizado en `local` (Modalidad A — E2E completo)

Desde la raíz del repositorio en `main` (o rama de trabajo):

```bash
# 1. Asegurar Supabase local arriba (sin resetear si ya tiene datos válidos)
./node_modules/.bin/supabase status

# 2. Generar .env local automáticamente (sin imprimir secretos) y preparar asesor sintético
.venv/bin/python scripts/e2e_infra.py bootstrap-local

# 3. Levantar FastAPI (:8000) y Proxy + Portal Web (:4173)
.venv/bin/python scripts/e2e_infra.py up

# 4. Verificar salud de todos los servicios locales (Supabase, FastAPI, Proxy y n8n)
.venv/bin/python scripts/e2e_infra.py preflight --env local --check-services
```

### Flujo de prueba E2E (Modalidad A)

1. Abrir **Chatbot Web**: `http://127.0.0.1:4173/chat.html`
   - Consultar disponibilidad (`SYN-064`), seleccionar horario (crea 1 borrador + 1 apartado temporal) y enviar solicitud (reutiliza `existing_request_id` y `existing_hold`, `appointment_confirmed = false`).
2. Abrir **Panel del Asesor**: `http://127.0.0.1:4173/`
   - Iniciar sesión con el asesor sintético (`SYN-064`) y autorizar la solicitud (`outcome = pending_confirmation`).
3. Ejecutar el **Worker Outbox** para procesar la continuación durable:
   ```bash
   .venv/bin/python scripts/e2e_infra.py run-outbox
   ```
4. Verificar en Supabase local (`appointments` + `booking_continuation_outbox`) que la cita quedó `confirmed` con `confirmation_code` y el outbox en `processed`.
5. Al terminar, apagar los servicios locales levantados:
   ```bash
   .venv/bin/python scripts/e2e_infra.py down
   ```

---

## 4. Extensión a Modalidad B (Slack y/o Telegram reales en local)

1. Exponer con túnel HTTPS:
   - `:8000` → URL pública para Slack Interactivity (`https://<tu-tunel-api>/api/v1/slack/interactions`).
   - `:5678` → URL pública (`N8N_PUBLIC_WEBHOOK_BASE`) para Telegram (`https://<tu-tunel-n8n>/webhook/v1/mazda-posventa/telegram-adapter`).
2. Completar `SLACK_*` en `.env` (con `SLACK_ADVISOR_MAPPING` apuntando al `user_id` del asesor sintético) y validar:
   ```bash
   .venv/bin/python scripts/e2e_infra.py preflight --env local --require-slack --require-telegram --check-services
   ```
3. Registrar webhook Telegram con `secret_token` obligatorio:
   ```bash
   .venv/bin/python scripts/register_telegram_webhook.py
   ```
4. Activar manualmente los workflows en n8n solo durante la ventana de prueba y desactivarlos al concluir.

---

## 5. Replicación en `test` y `producción`

1. **Base de datos:** aplicar migraciones `001`–`016` en orden mediante pipeline controlado (nunca ejecutar seeds sintéticos en `prod`).
2. **Secretos:** inyectar variables mediante gestor de secretos del entorno (GitHub Actions / Vault / Cloud Secret Manager), nunca con `.env` en el repositorio.
3. **Pre-vuelo obligatorio antes de abrir tráfico:**
   ```bash
   python scripts/e2e_infra.py preflight --env test --require-slack --require-telegram
   # o para producción:
   python scripts/e2e_infra.py preflight --env prod --require-slack --require-telegram
   ```
4. **Servicios continuos:**
   - Proceso web/API (`uvicorn api.main:app` detrás de TLS/reverse proxy).
   - Servicio/cron del worker outbox (`python -m api.jobs.process_booking_outbox` o `scripts/e2e_infra.py run-outbox --loop --interval 5`).
   - Instancia n8n con credencial `httpHeaderAuth` (`X-API-Key` = `API_INTERNAL_TOKEN` del entorno) y `TELEGRAM_WEBHOOK_SECRET_TOKEN` único por entorno.
