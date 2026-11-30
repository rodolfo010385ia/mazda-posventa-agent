# Runbook de infraestructura E2E y despliegue (`local`, `test`, `prod`)

> **Alcance:** Procedimiento reproducible y automatizado para preparar, validar y operar la arquitectura V2.7 en entorno **local** (Modalidad A sin túnel y Modalidad B con Slack/Telegram), **test** (QA/staging) y **producción**. Nunca versionar `.env`, tokens ni llaves privadas en Git.

> **Regla vigente de promoción:** todo cambio se desarrolla y valida primero en `DEV` local. `TEST` es estable y permanece sin modificaciones hasta que DEV pase las validaciones pertinentes, se presente SHA/diff/evidencia/plan de reversa y el usuario autorice esa promoción específica. Un push de una rama no autoriza ni ejecuta un despliegue a TEST. Durante trabajo por turnos/agentes, dejar el relevo actualizado en `Memory.md` y `docs/PROJECT_STATUS.md` según `AGENTS.md`.

---

## 1. Topología de componentes

1. **Base de datos y Auth (`Supabase`):** migraciones `001`–`016` + datos semilla sintéticos en `local`/`test`.
2. **API transaccional (`FastAPI`):** `uvicorn api.main:app` (`/health`, `/api/v1/branches`, `/requests/draft`, `/availability/holds`, `/approvals/decision`, `/appointments`, `/slack/interactions`).
3. **Worker Outbox (`api.jobs.process_booking_outbox`):** reclama eventos en `booking_continuation_outbox` y confirma citas llamando a `POST /api/v1/appointments` con `X-API-Key`.
4. **Proxy y Portal Web (`scripts/dev_panel_server.py` en local / reverse proxy TLS en test-prod):** sirve `frontend/chat.html` y `frontend/index.html`.
5. **Orquestación (`n8n`):** `n8n-dev` local en `:5678`, ligado solo a loopback y gestionado por `infra/docker-compose.dev.yml`; reutiliza el volumen `n8n_data`. `n8n-test` vive aparte en `:5679` con volumen y compose independientes. Los workflows versionados empiezan inactivos (`active: false`) y se prueban primero en DEV mediante webhook de prueba o se activan solo en DEV para una prueba local controlada.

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

Desde la raíz del repositorio en una rama de trabajo `feature/*`, `fix/*` o `docs/*` (nunca desde `main`):

```bash
# 1. Asegurar Supabase local arriba (sin resetear si ya tiene datos válidos)
./node_modules/.bin/supabase status

# 2. Generar .env local automáticamente (sin imprimir secretos) y preparar asesor sintético
.venv/bin/python scripts/e2e_infra.py bootstrap-local

# 3. Construir/levantar API, worker y n8n DEV en Compose; el script inicia el Proxy + Portal Web (:4173)
.venv/bin/python scripts/e2e_infra.py up

# 4. Verificar Supabase, FastAPI, worker/outbox, Proxy/Portal y n8n DEV
.venv/bin/python scripts/e2e_infra.py preflight --env local --check-services
```

`up` y `down` se limitan a `api-dev`, `worker-dev`, `n8n-dev` y el proxy local. Supabase local se administra con Supabase CLI. No usan `infra/docker-compose.n8n-env.yml`, no llaman a `secrets/deploy_env.sh` y no modifican `n8n-test`.

#### Estado operativo del perfil local DEV

- `infra/docker-compose.dev.yml` administra `mazda-posventa-n8n-dev` en `127.0.0.1:5678` y reutiliza `n8n_data`; el perfil TEST es independiente (`n8n-test`, `:5679`, `infra_n8n_test_data`). No copiar volúmenes ni variables entre perfiles.
- En n8n DEV están publicados `Mazda Posventa - Multichannel Adapter DEV`, `Mazda Posventa - IA_agentTools Orchestrator DEV` y Availability Bridge. El estado publicado vive en la base local de n8n y persiste en su volumen; los JSON sanitizados versionados conservan `active: false` para no activar workflows automáticamente al importar.
- La consulta sintética `/horarios SYN-043 2026-12-01` desde el chat del portal comprobó Web → Adapter → FastAPI local y devolvió disponibilidad. No creó draft/hold/cita. Esta evidencia no cubre Gemini, Telegram, Slack, SMTP ni el flujo transaccional.
- Availability Bridge rechaza entradas inválidas con HTTP 422 antes de llamar a FastAPI. Antes del E2E de escritura, confirmar que su credencial Header Auth corresponde al token interno de API DEV. Un hold con UUID ficticios debe devolver el error de horario inexistente. Request Persistence permanece sin publicar. La confirmación correctiva requiere un evento de aprobación vigente vinculado al apartado.
- Para volver a publicar/despublicar workflows, hacerlo solo en la instancia `http://127.0.0.1:5678` y documentar el estado; verificar que el puerto del navegador sea `5678`, nunca `5679`. Nunca usar despliegue TEST como método de sincronización de DEV.

### Flujo de prueba E2E (Modalidad A)

1. Abrir **Chatbot Web**: `http://127.0.0.1:4173/chat.html`
   - Consultar disponibilidad (`SYN-064`), seleccionar horario (crea 1 borrador + 1 apartado temporal) y enviar solicitud (reutiliza `existing_request_id` y `existing_hold`, `appointment_confirmed = false`).
2. Abrir **Panel del Asesor**: `http://127.0.0.1:4173/`
   - Iniciar sesión con el asesor sintético (`SYN-064`) y autorizar la solicitud (`outcome = pending_confirmation`).
3. El **Worker Outbox** de Compose procesa la continuación de manera continua. Para inspección puntual, solo si el worker Compose está detenido, se puede ejecutar el modo de una sola vez:
   ```bash
   .venv/bin/python scripts/e2e_infra.py run-outbox
   ```
4. Verificar en Supabase local (`appointments` + `booking_continuation_outbox`) que la cita quedó `confirmed` con `confirmation_code` y el outbox en `processed`.
5. Al terminar, apagar los servicios DEV administrados (Supabase local y TEST permanecen intactos):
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

---

## 6. Prerrequisitos y guía paso a paso para promover a `TEST` y `PROD` (`secrets/deploy_env.sh`)

Para automatizar migraciones, compilación Docker (`linux/amd64`), despliegue en Google Cloud Run y promoción de workflows en `n8n`, los archivos privados de configuración y el script de despliegue local se guardan dentro de `secrets/` (excluido de Git en `.gitignore`), junto con `.env.n8n-test` y `.env.n8n-prod` en la raíz (también ignorados por Git).

> **Regla de seguridad:** nunca escribas contraseñas, API keys ni `SUPABASE_DB_URL` dentro de `docs/` o archivos versionados en Git; colócalos únicamente en `secrets/` o `.env.n8n-*`.

### 6.1 Prerrequisitos previos en tu Mac (`macOS Intel / x86_64`)

1. **Docker Desktop** activo y con `buildx` funcionando para compilar imágenes `linux/amd64`.
2. **Google Cloud CLI (`gcloud`)** autenticado y autorizado contra Artifact Registry y Cloud Run:
   ```zsh
   gcloud auth login
   gcloud auth configure-docker us-central1-docker.pkg.dev
   ```
3. **Dependencias del proyecto instaladas:**
   - Node/Supabase CLI (`v3.2+` en `./node_modules/.bin/supabase`): `npm install`
   - Entorno virtual Python (`.venv/bin/python`) con dependencias de `requirements.txt`.
4. **Proyectos remotos aprovisionados previamente en `TEST` y `PROD`:**
   - Proyectos separados en Supabase Cloud (`TEST` y `PROD`).
   - Servicios Cloud Run (`api` y `web`) creados con sus variables de entorno ya configuradas en Cloud Run (`SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `API_INTERNAL_TOKEN`, `CORS_ALLOWED_ORIGINS`, `WEB_API_BASE_URL`, `WEB_CHAT_WEBHOOK_URL`, `WEB_SUPABASE_URL`).
   - Repositorio Docker en Artifact Registry (`us-central1-docker.pkg.dev/<GCP_PROJECT_ID>/mazda-posventa`).
   - Contenedores locales `n8n-test` (`:5679`) / `n8n-prod` (`:5680`) definidos en `infra/docker-compose.n8n-env.yml`.

---

### 6.2 Paso a paso: cómo obtener cada dato requerido

#### A. Archivo `.env.n8n-test` / `.env.n8n-prod` (basado en `.env.n8n-test.example` y `.env.n8n-prod.example`)

| Variable | Cómo obtenerla |
|---|---|
| `N8N_ENCRYPTION_KEY` | Genera una cadena aleatoria de 32+ caracteres (ej. `openssl rand -hex 24`). Debe conservarse fija por instancia para no perder credenciales guardadas en n8n. |
| `N8N_API_KEY` | Entra a la UI de tu n8n (`http://127.0.0.1:5679` en `test` o `:5680` en `prod`) → **Settings → n8n API → Create an API key**. |
| `TELEGRAM_WEBHOOK_SECRET_TOKEN` | Genera un token propio de 16 a 256 caracteres `[A-Za-z0-9_-]` distinto por ambiente (`openssl rand -hex 24`) y regístralo al configurar el bot con `scripts/register_telegram_webhook.py`. |
| `API_BASE_URL` | URL pública del servicio FastAPI en Cloud Run de ese ambiente (`https://proyectoservicioposventa-api-<env>-...run.app`). |
| `GEMINI_API_KEY` | Google AI Studio (`https://aistudio.google.com/apikey`) → **Create API key** (plan gratuito). |
| `GEMINI_API_URL` | `https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-lite-latest:generateContent` (o modelo activo configurado). |

#### B. Archivo local `secrets/deploy.test.env` / `secrets/deploy.prod.env`

| Variable | Dónde y cómo obtenerla |
|---|---|
| `ENV_NAME` | Literal `test` o `prod`. |
| `GCP_PROJECT_ID` | Ejecuta `gcloud projects list` y copia exactamente la columna **`PROJECT_ID`** (en minúsculas, ej. `agenciaescolarservicioposventa`). También aparece en Google Cloud Console en el selector superior de proyecto. |
| `GCP_REGION` | Región donde viven Artifact Registry y Cloud Run (ej. `us-central1`). Confirma con `gcloud run services list`. |
| `CLOUD_RUN_API_SERVICE` / `CLOUD_RUN_WEB_SERVICE` | Nombres exactos de tus servicios en Cloud Run (`gcloud run services list --region us-central1`). |
| `IMAGE_TAG` | Etiqueta de imagen a publicar (`test-latest` o `prod-latest`). |
| `API_URL` / `WEB_URL` | Ejecuta `gcloud run services describe <NOMBRE_SERVICIO> --region us-central1 --format='value(status.url)'`. |
| `SUPABASE_DB_URL` | **Supabase Dashboard** (del proyecto `test` o `prod`) → botón superior **Connect** → pestaña **URI** → **Method: Session pooler** (puerto `5432`, compatible con IPv4 en macOS). Sustituye `[YOUR-PASSWORD]` por la contraseña de BD (**Project Settings → Database → Database password**). **Importante:** escribir sin sintaxis `${...:-}`, p. ej. `SUPABASE_DB_URL="postgresql://postgres.<ref>:<pass>@aws-0-<region>.pooler.supabase.com:5432/postgres"`. |
| `SEED_SQL_FILES` | En `test`, rutas separadas por espacio de seeds idempotentes (ej. `supabase/seed/04-servicios-precios-y-catalogo-mazda.sql`). Todo SQL que vaya a ejecutarse con `supabase db query --file` debe venir envuelto en un único bloque `DO $seed$ BEGIN ... END $seed$;` (requisito de sentencias preparadas en Postgres). En `prod`, **nunca usar seeds sintéticos** (dejar `""` o usar solo catálogos aprobados). |
| `N8N_URL` / `N8N_ENV_FILE` | `http://127.0.0.1:5679` + `.env.n8n-test` (para `test`) o `http://127.0.0.1:5680` + `.env.n8n-prod` (para `prod`). |
| `N8N_HTTP_HEADER_CRED_ID` | En la UI de n8n (`Credentials`) abre tu credencial **Header Auth** (`X-API-Key` con el valor de `API_INTERNAL_TOKEN` de ese ambiente) y copia el ID al final de la URL del navegador (`/credentials/<ID>`), o consulta `GET /api/v1/credentials` con tu `N8N_API_KEY`. |
| `N8N_TELEGRAM_CRED_ID` | En n8n (`Credentials`) abre la credencial **Telegram API** del bot de ese ambiente y copia su `<ID>`. |
| `N8N_GEMINI_CRED_ID` | En n8n (`Credentials`) abre la credencial **Google Gemini (PaLM) API** y copia su `<ID>`. |

---

### 6.3 Ejecución y banderas de `secrets/deploy_env.sh`

1. **Simulación previa (sin cambios remotos):**
   ```zsh
   ./secrets/deploy_env.sh test --dry-run
   ```
2. **Despliegue completo a `TEST`:**
   ```zsh
   ./secrets/deploy_env.sh test
   ```
3. **Despliegue selectivo (solo lo que necesites):**
   - Solo BD y verificación: `./secrets/deploy_env.sh test --skip-api --skip-web --skip-n8n`
   - Solo API y Web (sin BD ni n8n): `./secrets/deploy_env.sh test --skip-db --skip-n8n`
   - Recrear contenedor n8n si editaste `.env.n8n-test`: `./secrets/deploy_env.sh test --recreate-n8n`
4. **Promoción controlada a `PROD` (exige escribir `PROD` o pasar `--yes-prod`):**
   ```zsh
   ./secrets/deploy_env.sh prod --dry-run
   ./secrets/deploy_env.sh prod
   ```
