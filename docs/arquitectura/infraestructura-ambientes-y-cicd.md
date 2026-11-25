# Marco de Referencia de Infraestructura, Tres Ambientes, Contenedores y Evolución a CI/CD

> **Propósito:** Establecer el estándar oficial de infraestructura, operación, pruebas reales sin suposiciones y promoción entre ambientes (**Desarrollo**, **TEST** y **Producción**) para `mazda-posventa-agent`. Cualquier *feature*, corrección o integración futura deberá seguir este marco.
>
> **Estado actual:** **Diseñado y documentado** (referencia normativa en `feature/e2e-infra-automation`). La provisión remota de proyectos `TEST`/`PROD`, los contenedores `Dockerfile`/`docker-compose` y el pipeline de GitHub Actions se implementarán por fases tras autorización explícita.
>
> **Restricción de gobierno (`AGENTS.md`):** Este proyecto es un prototipo académico con datos **100% sintéticos**; el ambiente denominado `Producción` corresponde a una instancia estable de demostración controlada y **nunca** se conecta a sistemas productivos reales de Mazda.

---

## 1. Principios de diseño e ingeniería

1. **Verificación real al 100% (cero suposiciones):** una funcionalidad o corrección nunca se da por terminada solo por inspección de código o pruebas con mocks. Todo cambio debe reproducirse y validarse contra servicios reales (base de datos con migraciones `001`–`016`, FastAPI, worker outbox, proxy/frontend y n8n) antes de promoverse.
2. **Aislamiento estricto por ambiente:** `DEV`, `TEST` y `PROD` no comparten bases de datos, credenciales, tokens internos (`API_INTERNAL_TOKEN`), secretos de webhooks (`TELEGRAM_WEBHOOK_SECRET_TOKEN`, `SLACK_SIGNING_SECRET`), espacios de Slack ni volúmenes de n8n.
3. **Inmutabilidad del artefacto:** el código probado en `TEST` debe ser el mismo commit/imagen promovido a `PROD`, variando únicamente la configuración inyectada por variables de entorno.
4. **Compatibilidad macOS Intel (`x86_64` / `linux/amd64`):** toda imagen Docker y herramienta local debe declararse compatible con `linux/amd64` (arquitectura nativa del equipo de desarrollo).
5. **Seguridad y gobierno de secretos:** ningún secreto, `.env`, credencial n8n ni clave `service_role` se versiona en Git. Los workflows exportados al repositorio se mantienen sanitizados y con `"active": false`.

---

## 2. Arquitectura de los tres ambientes (`DEV`, `TEST`, `PROD`)

```mermaid
flowchart TB
    subgraph DEV["Ambiente 1: DESARROLLO (100% Local en macOS Intel)"]
        D_WEB["Web + Panel (:4173)"] --> D_API["FastAPI + Outbox Worker (:8000)"]
        D_WEB --> D_N8N["n8n-dev Docker (:5678)"]
        D_N8N --> D_API
        D_API --> D_SB["Supabase Local (:54321/:54322)"]
        D_SLK["Simulador Slack Local Firmado HMAC"] --> D_API
    end

    subgraph TEST["Ambiente 2: TEST / QA (Híbrido Público HTTPS)"]
        T_WEB["Web + Panel Remoto (Cloudflare Pages - URL TEST)"] --> T_API["FastAPI + Outbox Worker Remoto (URL API TEST)"]
        T_WEB --> T_TS["Tailscale Funnel (:8443) -> n8n-test (:5679)"]
        T_TG["Telegram Bot TEST"] --> T_TS
        T_TS --> T_API
        T_SLK["Slack Workspace/App TEST (Free)"] --> T_API
        T_API --> T_SB["Supabase Cloud Remoto (Proyecto TEST)"]
    end

    subgraph PROD["Ambiente 3: PRODUCCIÓN / DEMO ESTABLE (Híbrido Público HTTPS)"]
        P_WEB["Web + Panel Remoto (Cloudflare Pages - URL PROD)"] --> P_API["FastAPI + Outbox Worker Remoto (URL API PROD)"]
        P_WEB --> P_TS["Tailscale Funnel (:443) -> n8n-prod (:5680)"]
        P_TG["Telegram Bot PROD"] --> P_TS
        P_TS --> P_API
        P_SLK["Slack Workspace/App PROD (Free)"] --> P_API
        P_API --> P_SB["Supabase Cloud Remoto (Proyecto PROD)"]
    end
```

### 2.1 Matriz comparativa por componente

| Componente | Desarrollo (`DEV`) | Pruebas (`TEST`) | Producción (`PROD`) |
|---|---|---|---|
| **Base de datos y Auth (Supabase)** | Instancia local Docker (`127.0.0.1:54321` / `54322`), migraciones `001`–`016` + seeds sintéticos. | Proyecto Supabase Cloud dedicado `mazda-posventa-test` (plan gratuito 1/2), migraciones `001`–`016` + datos sintéticos QA. | Proyecto Supabase Cloud dedicado `mazda-posventa-prod` (plan gratuito 2/2), migraciones `001`–`016` sin seeds destructivos. |
| **n8n (Orquestación)** | Contenedor local `n8n-dev` (`:5678`, volumen `n8n_dev_data`, prefijo `/webhook/dev/...`). | Contenedor local `n8n-test` (`:5679`, volumen `n8n_test_data`, prefijo `/webhook/test/...`), expuesto por Tailscale Funnel en `:8443`. | Contenedor local `n8n-prod` (`:5680`, volumen `n8n_prod_data`, prefijo `/webhook/prod/...`), expuesto por Tailscale Funnel en `:443`. |
| **APIs (`FastAPI` + `Outbox Worker`)** | Contenedor local `api-dev` + `worker-dev` (`http://127.0.0.1:8000`) o `scripts/e2e_infra.py up`. | Servicio público HTTPS dedicado (`https://mazda-posventa-api-test...`) con worker/cron propio. | Servicio público HTTPS dedicado (`https://mazda-posventa-api-prod...`) con worker/cron propio. |
| **App Web (`frontend/`: Chatbot + Panel Asesor)** | Proxy/servidor local (`http://127.0.0.1:4173`). | Servicio público HTTPS dedicado en **Google Cloud Run** (`mazda-posventa-web-test`, `Dockerfile.web`). | Servicio público HTTPS dedicado en **Google Cloud Run** (`mazda-posventa-web-prod`, `Dockerfile.web`). |
| **Slack (Aprobación humana)** | **Simulador local HTTP firmado con HMAC-SHA256** contra `/api/v1/slack/interactions` (Slack no ofrece servidor local self-hosted). Opcional: canal `#dev` en workspace de prueba. | Workspace gratuito Slack dedicado a `TEST` (`#aprobaciones-test`) con App `Mazda Posventa TEST` apuntando a API `TEST`. | Workspace gratuito Slack dedicado a `PROD` (`#aprobaciones-prod`) con App `Mazda Posventa PROD` apuntando a API `PROD`. |
| **Telegram** | Pruebas HTTP locales firmadas con `X-Telegram-Bot-Api-Secret-Token` contra `n8n-dev`. | Bot dedicado (`@mazda_posventa_test_bot`) registrado con `secret_token` de `TEST` hacia Tailscale `:8443`. | Bot dedicado (`@mazda_posventa_prod_bot`) registrado con `secret_token` de `PROD` hacia Tailscale `:443`. |
| **IA (Gemini)** | Simulador determinista local o clave de Google AI Studio de desarrollo. | Clave Google AI Studio asignada a `TEST` (cuota gratuita controlada). | Clave Google AI Studio asignada a `PROD` (cuota gratuita controlada). |

---

## 3. Análisis técnico de decisiones clave de infraestructura

### 3.1 Exposición pública de n8n local con Tailscale (`rodolfo010385ia.taila7fe53.ts.net`)

Dado que ya se dispone de un endpoint público HTTPS vía **Tailscale Funnel** (`https://rodolfo010385ia.taila7fe53.ts.net`), la forma más limpia y segura de separar `TEST` y `PROD` en la misma Mac es mediante **dos contenedores n8n aislados y dos puertos TLS soportados por Tailscale Funnel (`443` y `8443`)**:

- **`n8n-test` (contenedor Docker, puerto local `5679`):**
  - `WEBHOOK_URL=https://rodolfo010385ia.taila7fe53.ts.net:8443/`
  - Exposición: `tailscale funnel --bg --https=8443 http://127.0.0.1:5679`
  - URL webhook Telegram `TEST`: `https://rodolfo010385ia.taila7fe53.ts.net:8443/webhook/v1/mazda-posventa/telegram-adapter`
- **`n8n-prod` (contenedor Docker, puerto local `5680`):**
  - `WEBHOOK_URL=https://rodolfo010385ia.taila7fe53.ts.net/`
  - Exposición: `tailscale funnel --bg --https=443 http://127.0.0.1:5680`
  - URL webhook Telegram `PROD`: `https://rodolfo010385ia.taila7fe53.ts.net/webhook/v1/mazda-posventa/telegram-adapter`

> [!IMPORTANT]
> **Por qué puertos `:8443` y `:443` en lugar de subrutas (`/test`, `/prod`) sobre un solo n8n:**
> 1. Telegram Bot API acepta webhooks únicamente en los puertos `443`, `80`, `88` u `8443` — tanto `:443` como `:8443` son **100% compatibles con Telegram** y con **Tailscale Funnel**.
> 2. Separar contenedores evita que una edición en `TEST` rompa `PROD`, aísla `$getWorkflowStaticData('global').telegramSessions`, aísla `TELEGRAM_WEBHOOK_SECRET_TOKEN` y aísla las credenciales `httpHeaderAuth` (`X-API-Key`) de cada entorno.
> 3. **Limitación operativa documentada:** mientras `n8n-test` y `n8n-prod` corran en la Mac local vía Tailscale, su disponibilidad depende de que el equipo esté encendido y con red. Si más adelante se requiere disponibilidad 24/7 independiente del equipo local, el mismo contenedor Docker de `n8n` puede moverse sin cambios de diseño a un VPS económico o contenedor administrado.

### 3.2 Propuesta de alojamiento público remoto para APIs (`FastAPI` + `Outbox Worker`) y App Web (`frontend/`)

El proyecto tiene dos piezas de alojamiento bien diferenciadas: el **frontend estático** (`frontend/`: `index.html`, `chat.html`, JS/CSS) y el **backend Python** (`FastAPI` + `api.jobs.process_booking_outbox`).

#### A. App Web (`frontend/`) — Hosting en Google Cloud Run (`Dockerfile.web`) con URL de `TEST` y `PROD`
- **Decisión adoptada: Google Cloud Run (`mazda-posventa-web-test` y `mazda-posventa-web-prod`)** con `Dockerfile.web` (Nginx Alpine).
  - **Costo:** \$0 dentro de la capa gratuita de Cloud Run (mismo proyecto GCP que API y Worker).
  - **URLs separadas:** `mazda-posventa-web-test-...run.app` para `TEST` y `mazda-posventa-web-prod-...run.app` para `PROD`.
  - **Configuración por entorno:** al arrancar el contenedor, `infra/web-entrypoint.sh` genera `frontend/js/runtime-config.js` con las variables públicas (`WEB_API_BASE_URL`, `WEB_CHAT_WEBHOOK_URL`, `WEB_SUPABASE_URL`, `WEB_SUPABASE_ANON_KEY`, nunca `service_role`).
  - **Nota sobre CORS:** al alojar Web y API en servicios Cloud Run distintos, `FastAPI` configura `CORS_ALLOWED_ORIGINS` con la URL exacta de Web `TEST` en API `TEST` y la de Web `PROD` en API `PROD` (nunca `*`).

#### B. Backend API (`FastAPI`) + Worker Outbox — Comparativa de hosting remoto

| Plataforma | Costo estimado | Cold start vs. límite 3s de Slack | Soporte `FastAPI` + `Worker Outbox` | Compatibilidad macOS Intel (`linux/amd64`) | Recomendación |
|---|---|---|---|---|---|
| **Google Cloud Run** + **Cloud Scheduler** | Plan gratuito mensual muy amplio (2M req/mes; \$0 en uso académico si se apaga `min-instances` fuera de demos) | Con `min-instances=0` ~1–3s (puede rozar el timeout de Slack); con `min-instances=1` durante pruebas: **0s** | Nativo vía `Dockerfile`: 1 servicio Cloud Run por ambiente (`api-test`, `api-prod`) + **Cloud Run Job** o endpoint interno cron para `process_booking_outbox` | **100% nativo (`linux/amd64`)** | **Opción 1 recomendada** si se busca costo mínimo y estándar industrial de contenedores |
| **Railway** (Plan Hobby) | ~\$5 USD/mes en crédito (cubre `TEST` + `PROD` académicos) | **0s (sin sleep)** — ideal para Slack Interactivity (3s) y webhooks en vivo | Nativo vía `Dockerfile`: despliega servicio web `FastAPI` + servicio background `run-outbox --loop` en dos entornos (`test`, `production`) dentro del mismo proyecto | **100% nativo (`linux/amd64`)** | **Opción 1 recomendada** si se prioriza simplicidad operativa y cero cold starts |
| **Render** (Free / Starter) | Free (\$0) o Starter (\$7 USD/mes por servicio) | **Alto riesgo en Free:** se suspende tras 15 min (~30–50s para despertar → **Slack falla por timeout de 3s**) | Web Service Docker + Cron Job (pago para cron/background worker estable) | **100% nativo (`linux/amd64`)** | Viable solo en plan Starter o si no se depende de Slack sin despertar previo |

**Recomendación consolidada:**
- **Frontend Web (`TEST` y `PROD`):** **Cloudflare Pages** (gratis, HTTPS inmediato, ramas `test` y `main`).
- **Backend `FastAPI` + `Outbox Worker` (`TEST` y `PROD`):** **Google Cloud Run** (si se desea mantener costo \$0 con arquitectura de contenedores `linux/amd64`) o **Railway** (si se prefiere 1 clic, cero cold starts para Slack y proceso `worker` continuo).

### 3.3 Aclaración sobre Slack en `DEV` vs `TEST` vs `PROD`

- **¿Se puede correr Slack localmente en `DEV`?** No existe un servidor oficial de Slack ejecutable en local (Slack es SaaS).
- **Cómo resolverlo de forma realista sin depender de internet en `DEV`:**
  1. Mantener un **simulador local de Slack (`scripts/simulate_slack_callback.py` — a crear en Paso 1)** que construye payloads reales `block_actions` y `view_submission`, calcula la firma `v0=<hmac-sha256>` real con `SLACK_SIGNING_SECRET` del `.env` local y hace `POST` real a `http://127.0.0.1:8000/api/v1/slack/interactions` contra Supabase local. Así se valida en vivo el 100% del backend (firma, ventana antireplay, allowlist, mapeo `SLACK_ADVISOR_MAPPING`, `process_advisor_decision`, outbox y confirmación).
  2. En **`TEST`** y **`PROD`**, usar **dos workspaces gratuitos separados de Slack** (o dos Slack Apps independientes con canales separados `#aprobaciones-test` y `#aprobaciones-prod`), cada una con su propio `SLACK_SIGNING_SECRET`, `SLACK_BOT_TOKEN`, `SLACK_TEAM_ID`, `SLACK_APPROVAL_CHANNEL_ID` y `SLACK_ADVISOR_MAPPING`.

---

## 4. ¿Conviene usar contenedores (Docker) y en qué nos ayuda exactamente?

**Sí, altamente recomendable**, especialmente porque tu equipo es **macOS Intel (`x86_64`)**, cuya arquitectura coincide de forma nativa con `linux/amd64` (la arquitectura de Cloud Run, Railway, Render y los runners de GitHub Actions), evitando problemas de compilación cruzada o emulación lenta.

### Beneficios concretos para este proyecto

1. **Paridad real entre `DEV`, `TEST` y `PROD`:** el mismo `Dockerfile` que empaqueta Python + `requirements.txt` + `api/` se prueba en tu Mac (`DEV`) y se despliega sin cambios en `TEST` y `PROD`. Elimina fallos por versiones distintas de Python (`3.12` vs `3.15`), librerías faltantes o rutas locales.
2. **Aislamiento limpio de 3 instancias n8n locales (`n8n-dev`, `n8n-test`, `n8n-prod`):** cada contenedor tiene su volumen de datos, puerto (`5678`/`5679`/`5680`), variables de entorno (`WEBHOOK_URL`, `TELEGRAM_WEBHOOK_SECRET_TOKEN`) y credenciales independientes. Puedes experimentar en `n8n-dev` sin riesgo de romper `n8n-test` o `n8n-prod`.
3. **Arreglo reproducible y rollback en segundos:** cada contenedor se etiqueta con el SHA de Git (`mazda-posventa-api:<git-sha>`). Si un cambio falla en `TEST`, el rollback consiste en volver al tag/digest anterior.
4. **Entorno de pruebas E2E de un solo comando:** con `docker compose -f infra/docker-compose.dev.yml up -d` levantas `FastAPI` + `Worker Outbox` + `Proxy Web` + `n8n-dev` conectados a la red de Supabase local en segundos.

### Qué SÍ y qué NO meter en Docker en tu Mac Intel

| Servicio | ¿En Docker local? | Motivo |
|---|---|---|
| **Supabase `DEV`** | Sí (gestionado por Supabase CLI) | Ya opera así en tu equipo (`54321`/`54322`). |
| **Supabase `TEST` y `PROD`** | **No en local** (Supabase Cloud remoto) | Evita saturar RAM/CPU en macOS Intel y replica la red HTTPS real de producción. |
| **`FastAPI` + `Worker Outbox`** | **Sí (`Dockerfile` único)** | Misma imagen para `DEV`, `TEST` y `PROD`. |
| **`n8n-dev`, `n8n-test`, `n8n-prod`** | **Sí (3 contenedores aislados)** | ~200–350 MB RAM c/u; aislamiento total de flujos, sesiones y secretos. |
| **Frontend estático (`DEV`)** | Sí (Nginx/proxy ligero o `dev_panel_server.py`) | En `TEST`/`PROD` se sirve desde Cloudflare Pages (sin contenedor). |

---

## 5. Metodología obligatoria de iteración verificada (sin suposiciones)

A partir de este marco, **ningún feature o corrección se considera completado por análisis estático o solo por mocks**. Cada iteración sigue 4 compuertas verificables con evidencia reproducible:

### Compuerta 1 — Pruebas automatizadas en `DEV` (rápidas y deterministas)
- `unittest` (`python/test_*.py`), validadores JS/nodos de workflow y pruebas unitarias de API/Slack/Outbox.
- Si es un **bugfix**, primero se escribe la prueba que **reproduce el fallo** y luego se confirma que pasa tras el fix.

### Compuerta 2 — Prueba E2E real en `DEV` (contenedores + Supabase local + n8n-dev)
- Levantamiento con `docker compose` (o `scripts/e2e_infra.py up`) + `preflight --env local --check-services`.
- Ejecución de flujo real completo (sin mocks de BD):
  1. Disponibilidad → borrador (`/api/v1/requests/draft`) → apartado (`/api/v1/availability/holds`).
  2. Aprobación humana (JWT en Panel Web **y** callback firmado HMAC en `/api/v1/slack/interactions`).
  3. Worker outbox real → `POST /api/v1/appointments` → cita `confirmed` + outbox `processed`.
  4. Casos negativos obligatorios: doble clic/replay idempotente, rechazo con observaciones, intento de suplantación `403`, y verificación de `0` residuos tras limpieza.
- Verificación de bases de datos: `supabase test db` (`pgTAP`) y `test_concurrency_v27.py` cuando se toquen contratos SQL/API.

### Compuerta 3 — Validación real en `TEST` (ambiente público remoto)
- Despliegue del commit a `TEST` (Supabase `TEST` + API `TEST` + Web `TEST` + `n8n-test` vía Tailscale `:8443` + Slack `TEST` + Telegram `TEST`).
- Prueba real de usuario desde navegador (URL `TEST`), Slack `TEST` y Telegram `TEST` con datos sintéticos etiquetados (`QA-TEST-*`).
- Registro de evidencia real en `docs/PROJECT_STATUS.md` (SHA, URLs verificadas sin secretos, códigos HTTP reales, `confirmation_code` generado y resultado de limpieza).

### Compuerta 4 — Promoción controlada a `PROD`
- Solo se promueve el **mismo SHA/imagen** aprobado en Compuerta 3 (prohibido hacer "fixes rápidos" directo en `PROD`).
- Se ejecuta un *smoke test* controlado post-despliegue (`/health`, consulta de disponibilidad de solo lectura, y verificación de rechazo de webhooks no autenticados).

---

## 6. Plan de implementación en dos etapas: Paso 1 (Infraestructura) → Paso 2 (CI/CD)

### Etapa 1 (Paso 1) — Infraestructura de 3 ambientes y operación controlada

Objetivo: dejar operativos los 3 ambientes con scripts reproducibles y validación E2E real antes de automatizar el despliegue continuo.

1. **Contenerización base (`infra/`):**
   - Crear `Dockerfile` multi-etapa (`python:3.12-slim`, plataforma `linux/amd64`) capaz de arrancar tanto `uvicorn api.main:app` como `python -m api.jobs.process_booking_outbox`.
   - Crear `infra/docker-compose.dev.yml` (`api-dev`, `worker-dev`, `panel-dev`, `n8n-dev`) conectado a la red Docker de Supabase local.
   - Crear `infra/docker-compose.n8n-remote.yml` para aislar `n8n-test` (`:5679`) y `n8n-prod` (`:5680`) con volúmenes y archivos `.env.n8n-test` / `.env.n8n-prod` (ignorados por Git).
2. **Simulador local de Slack (`DEV`):**
   - Agregar `scripts/simulate_slack_callback.py` para enviar interacciones reales `block_actions` y `view_submission` firmadas con HMAC-SHA256 contra `FastAPI` local.
3. **Parametrización de Frontend y CORS:**
   - Añadir `CORS_ALLOWED_ORIGINS` en `api/config.py` y `api/main.py` (cerrado por ambiente).
   - Permitir inyectar URLs de `API_BASE_URL` y `SUPABASE_URL`/`SUPABASE_ANON_KEY` en `frontend/js/config.js` según entorno (`dev`, `test`, `prod`).
4. **Provisión de ambientes remotos (`TEST` y `PROD`):**
   - Crear proyectos Supabase Cloud `mazda-posventa-test` y `mazda-posventa-prod` y aplicar migraciones `001`–`016`.
   - Desplegar `frontend/` en Cloudflare Pages (URL `TEST` y URL `PROD`).
   - Desplegar imagen Docker de `FastAPI` + `Worker Outbox` en Cloud Run (o Railway) para `TEST` y `PROD`.
   - Configurar Tailscale Funnel (`:8443` → `n8n-test`, `:443` → `n8n-prod`), 2 Slack Apps gratuitas y 2 bots Telegram con `secret_token` distintos.
5. **Validación E2E real completa en `DEV` y `TEST`:**
   - Correr `scripts/e2e_infra.py preflight --env test --require-slack --require-telegram` y ejecutar el checklist de la Compuerta 3.

---

### Etapa 2 (Paso 2) — Evolución hacia CI/CD automatizado (GitHub Actions)

Una vez que el **Paso 1** funciona de forma probada y estable, evolucionar a **CI/CD** significa trasladar los comandos y compuertas que ya ejecutamos manualmente a pipelines automáticos en `.github/workflows/`.

#### Estrategia de ramas para CI/CD
- `feature/*`, `fix/*`, `docs/*` → PR hacia `test` (o `main` con promoción por entornos).
- Integración en `test` → dispara despliegue automático a **`TEST`** + smoke E2E.
- Integración en `main` (o tag `vX.Y.Z`) → dispara promoción a **`PROD`** bloqueada por aprobación humana obligatoria (*GitHub Environments → Required Reviewers*).

#### Pipelines propuestos (`.github/workflows/`)

```mermaid
flowchart LR
    PR["Pull Request (feature/*)"] --> CI["1. CI Automático\nLint + Secret Scan + Unittest +\nSupabase pgTAP + pytest + Concurrencia +\nDocker Build"]
    CI -->|Verde + Review| MERGE_TEST["Merge a rama test"]
    MERGE_TEST --> CD_TEST["2. CD a TEST\nPush imagen GHCR (:sha) +\nMigraciones Supabase TEST +\nDeploy API/Web TEST +\nSmoke E2E TEST"]
    CD_TEST -->|Verificación E2E real OK| GATE["Compuerta Humana\n(GitHub Environment: production)"]
    GATE -->|Aprobación explícita| CD_PROD["3. CD a PROD\nMigraciones Supabase PROD +\nPromoción MISMA imagen (:sha) +\nDeploy Web PROD +\nSmoke Test PROD"]
```

#### Qué implica técnicamente pasar del Paso 1 al Paso 2

| Dimensión | Paso 1 (Manual / Scripted) | Paso 2 (CI/CD en GitHub Actions) | Requisitos para el salto |
|---|---|---|---|
| **Pruebas en PR** | Se corren en la Mac local antes de abrir PR. | Automáticas en cada push/PR en runner `ubuntu-latest` (`linux/amd64`) con Supabase CLI efímero. | Crear `.github/workflows/ci.yml` que corra `unittest`, `supabase start`, `supabase test db`, `pytest tests/api/`, `test_concurrency_v27.py` y `docker build`. |
| **Secretos y configuración** | Archivos `.env` locales y paneles web de cada proveedor. | **GitHub Environments** (`test` y `production`) con secretos separados por ambiente y *branch protection rules*. | Cargar `SUPABASE_ACCESS_TOKEN`, `SUPABASE_PROJECT_REF`, `API_INTERNAL_TOKEN`, tokens de Cloudflare/Cloud Run o Railway en cada Environment. |
| **Migraciones SQL** | Aplicadas con `supabase db push` manual en `TEST` y luego `PROD`. | Aplicadas automáticamente antes del despliegue del código; nunca `db reset` en remotos. | Regla estricta de migraciones aditivas/retrocompatibles (*expand-and-contract*) y respaldo previo en `PROD`. |
| **Construcción de contenedores** | `docker build` local. | Build único en CI y publicación inmutable en **GitHub Container Registry (`ghcr.io`)** por digest `@sha256:...`. | Desplegar exactamente el mismo digest en `TEST` y `PROD` (sin recompilar en `PROD`). |
| **Workflows n8n locales** | Importados/activados manualmente en `n8n-test` y `n8n-prod`. | Sincronización controlada mediante API REST de n8n (vía Tailscale OAuth/ACL o *self-hosted runner* ligero) **o** mantener promoción semi-automática con script versionado que compara diffs JSON antes de publicar. | Elegir si n8n se mantiene semi-automático (más seguro en etapa académica) o si se migra n8n a contenedor remoto para CD completo. |
| **Rollback y observabilidad** | Rollback manual cambiando tag/revisión. | Rollback automático si el *smoke test* (`/health`) falla tras el deploy + alertas de fallo en Slack/GitHub. | Definir endpoint `/health` con verificación de conectividad + límite de reintentos y logs estructurados sin PII. |

---

## 7. Criterios de aceptación para dar por cerrado el Paso 1

1. `Dockerfile` y `infra/docker-compose.dev.yml` levantan `DEV` en macOS Intel (`linux/amd64`) y pasan el flujo E2E completo (incluido el simulador local de Slack firmado).
2. `TEST` responde en URLs públicas HTTPS propias (Web `TEST`, API `TEST`, `n8n-test` en `:8443` vía Tailscale, Supabase Cloud `TEST`, Slack `TEST`, Telegram `TEST`) y completa 1 corrida E2E real verificada en BD.
3. `PROD` está completamente aislado de `TEST` (Supabase Cloud `PROD`, API/Web `PROD`, `n8n-prod` en `:443`, Slack `PROD`, Telegram `PROD`) y supera el *smoke test* sin datos de prueba residuales.
4. `scripts/e2e_infra.py preflight` devuelve `ok: true` en los tres entornos sin exponer ningún secreto en logs ni en Git.
