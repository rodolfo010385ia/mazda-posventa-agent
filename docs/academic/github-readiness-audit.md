# Auditoría de Readiness para GitHub (`TAREA 8.7.33`)

- **Fecha de auditoría:** `2026-11-23`
- **Repositorio:** `mazda-posventa-agent`
- **Rama inspeccionada:** `feat/n8n-request-persistence`
- **HEAD inspeccionado:** `20f0a056aca0b12873cd602baf6dcd14c3c88a95`
- **Referencia local de `main` y `origin/main`:** `917f45c07c70bb25dd461bb8d0425b0d0f828b86` *(referencia local en caché; podría estar desactualizada respecto a GitHub porque no se ejecutó `git fetch`)*
- **Referencia local de `origin/feat/n8n-request-persistence`:** `8d4a9404cdebbc6274c59735f6f561a87ac8150b`
- **Base común (`git merge-base main HEAD`):** `917f45c07c70bb25dd461bb8d0425b0d0f828b86`

---

## 1. Comparación de commits y archivos (`main...HEAD`)

- **Divergencia:** `34` commits exclusivos en `feat/n8n-request-persistence` (`main..HEAD`), `0` commits exclusivos en `main` local (`HEAD..main`).
- **Totales del diff (`git diff --stat main...HEAD`):** `117` archivos cambiados, `+16260 / -114` líneas.
- **Últimos commits locales (`TAREA 8.7.32` confirmados):**
  - `20f0a05` — `docs: consolidar borrador U3-T3.4, matriz de evidencias y estado del proyecto`
  - `1eca4b6` — `feat: implementar chatbot web, adaptador multicanal Telegram y QA visual`
  - `52b0233` — `test: agregar protocolo KPI sintetico N=10 y evidencia CAP-23`
  - `4795959` — `test: registrar cierre QA de aprobacion humana SEC-08 y SEC-09`

---

## 2. Escaneo global de secretos y archivos sensibles

- **Herramientas disponibles:** `gitleaks` y `detect-secrets` no están instalados; se ejecutó escaneo exhaustivo con `git grep` sobre todo el árbol rastreado (`HEAD`) y revisión de `.gitignore` y archivos `.env*`.
- **Resultados del escaneo:**
  - API keys (`AIza...`, `sk-...`), GitHub PAT (`ghp_...`), claves privadas (`-----BEGIN ...`) y tokens BotFather (`[0-9]{8,10}:AA...`): **`0` coincidencias**.
  - Coincidencia de `eyJ`: `1` resultado en [`python/test_assistant_core.py:28`](../../python/test_assistant_core.py#L28) — **Falso positivo** (expresión regular de la prueba unitaria anti-secretos).
  - Archivos `.env` locales: `.env.local-advisor.runtime` y `.env.qa.local` existen en disco pero están correctamente excluidos por `.gitignore` (`.env.*`), versionándose únicamente plantillas `.example`.
  - **Conclusión:** **`0` secretos reales**, **`0` credenciales n8n** y **`0` PII real** en el historial rastreado de la rama.

---

## 3. Auditoría de migraciones y Supabase (`001`–`010`)

- **Archivos presentes (`10` consecutivos, sin duplicados):** `20261119000100_initial_schema.sql` a `20261123001000_notification_events.sql`.
- **Suite `pgTAP` (`6` archivos):** `rls_advisor_isolation.test.sql`, `vehicle_customer_relationships.test.sql`, `vehicle_relationships_hardening.test.sql`, `create_service_request_rpc.test.sql`, `process_advisor_decision_rpc.test.sql`, `notification_events_rpc.test.sql` (`173/173 PASS` en local en auditoría `8.7.24`).
- **Diferencia local vs remoto:**
  - **Supabase remoto:** migraciones **`001`–`004`**.
  - **Supabase local:** migraciones **`001`–`010`** aplicadas y validadas.
- **Plan de despliegue ordenado requerido:** si se autoriza integración a nube, aplicar secuencialmente `005` → `006` → `007` → `008` → `009` → `010` antes de habilitar RPCs de escritura o notificaciones en remoto.

---

## 4. Estado de los siete workflows n8n

Verificado mediante `search_workflows` (`0` workflows activados en esta auditoría):
- `EH7RKv0Dpm5sCN78` (`Mazda Posventa - Multichannel Adapter DEV`): **`active: false`**
- `YuVjxuZLtAF6CD1r` (`Mazda Posventa - SMTP Mock QA DEV`): **`active: false`**
- `PVCgj6vdNUmyMg17` (`Mazda Posventa - Notification Processing DEV`): **`active: false`**
- `SHoMcRAQzd7H16ZX` (`02 - Mazda Posventa - Aprobacion Humana`): **`active: false`**
- `0Vb7ADxHr6UglI59` (`Mazda Posventa Agent - Orchestrator DEV`): **`active: false`**
- `DpTKZWpjuEOapw1u` (`Mazda Posventa - Supabase Read Only DEV`): **`active: false`**
- `ebP8p6MfX7NmVlef` (`Mazda Posventa - Request Persistence DEV`): **`active: false`**

Todos los exports en `n8n/workflows/` y `n8n/versions/` carecen de bloques `"credentials"` y secretos (`45/45` Python PASS).

---

## 5. Resolución documental aplicada para `CAP-28`

Se inspeccionaron ambos archivos en `evidence/qa/`:
1. [`evidence/qa/cap-27b-telegram-bot-live-e2e.jpg`](../../evidence/qa/cap-27b-telegram-bot-live-e2e.jpg) (`149 KB`, `1024×776` JPEG, renombrado desde `cap-28-telegram-bot-live-e2e.jpg` en `TAREA 8.7.34`): **demuestra una ejecución real en vivo contra Telegram** (`@MazdaPostventaQaBot`) vía Tailscale Funnel + credencial `telegramApi` (`Mazda Posventa Telegram QA Bot`) cargada posteriormente por el propietario en n8n local (el bloqueo inicial reportado en `TAREA 8.7.30` ocurrió antes de que el propietario creara dicha credencial).
2. [`evidence/qa/cap-28-web-chatbot-desktop.png`](../../evidence/qa/cap-28-web-chatbot-desktop.png) (`125 KB`, `1440×819` PNG): **demuestra la interfaz del chatbot web en escritorio (`1440×900`)** tras corregir `chat.js` (`HTTP 404` + botón `Reintentar`) durante `TAREA 8.7.31`.

**Nomenclatura vigente sin colisiones (`TAREA 8.7.34`):**
- **`CAP-27B`:** [`evidence/qa/cap-27b-telegram-bot-live-e2e.jpg`](../../evidence/qa/cap-27b-telegram-bot-live-e2e.jpg) (fase multicanal `8.7.30` junto a `CAP-26` y `CAP-27`).
- **`CAP-28`:** exclusivamente [`evidence/qa/cap-28-web-chatbot-desktop.png`](../../evidence/qa/cap-28-web-chatbot-desktop.png) (`TAREA 8.7.31`).

---

## 6. Estado de evidencias, documentación académica y pruebas

- **Pruebas ejecutadas en esta auditoría (sin modificar archivos de código):**
  - `python3 -m unittest discover -s python -p "test_*.py"`: **`45/45 PASS`** (`2.685 s`).
  - `node --test tests/qa/test_frontend_session.mjs`: **`9/9 PASS`** (`355.25 ms`).
  - `git diff --check`: **`0` errores**.
- **Documentación académica (`U3-T3.4-report-draft.md`, `U3-T3.4-evidence-matrix.md`, `kpi-n10-protocol-and-results.md`):**
  - Distingue correctamente entre implementado, probado localmente, simulado (`Orchestrator DEV`, `KPI N=10`), en vivo (`Panel Asesor`, `Telegram Bot`) y pendiente (`Gemini vivo`, `Slack`, `WhatsApp` futuro, `005`–`010` en remoto).
  - Separa explícitamente el tiempo computacional en memoria (`-32.26 %` en microsegundos) del tiempo de atención al cliente (`No disponible`) y de los supuestos económicos del caso de negocio (`12 min`, `$180 MXN`, `22 %`).

---

## 7. Riesgos, bloqueos y condiciones pendientes

1. **Colisión menor de nomenclatura (`CAP-28`):** **RESUELTA en `TAREA 8.7.34`** mediante el renombre `cap-28-telegram-bot-live-e2e.jpg` → `cap-27b-telegram-bot-live-e2e.jpg` (`CAP-27B`) y actualización de matriz, borrador y diseño multicanal.
2. **Migraciones `005`–`010` únicamente locales:** Supabase remoto permanece en `001`–`004`.
3. **Referencia `origin/main` local:** podría diferir de GitHub si hubo cambios remotos no descargados (`fetch` prohibido en esta tarea).
4. **Pendientes funcionales fuera de alcance actual:** llamadas HTTP reales a Gemini desde n8n, Slack real, WhatsApp (futuro), `CAP-10` / `CAP-14` / `CAP-24`, y volcado final a `Formato_Reporte_U3_T3.4.docx`.

---

## 8. Dictamen final de readiness

### **`READY WITH CONDITIONS`**

La rama `feat/n8n-request-persistence` (`20f0a056aca0b12873cd602baf6dcd14c3c88a95`) **no presenta bloqueos de seguridad ni secretos expuestos** (`0` credenciales en Git, `45/45` Python PASS, `9/9` JS PASS, `7/7` workflows `active: false`) y **puede autorizarse para `git push` y Pull Request hacia `main`**, bajo las condiciones siguientes:
1. ~~Resolver la colisión documental `CAP-28` (`cap-28-telegram-bot-live-e2e.jpg` → `cap-27b-telegram-bot-live-e2e.jpg`)~~ *(resuelto en `TAREA 8.7.34`)*.
2. Verificar en GitHub que `origin/main` siga en `917f45c` al momento de hacer `push`/PR.
3. Mantener explícito en el PR que las migraciones `005`–`010` requieren despliegue ordenado si se integran a Supabase remoto (`001`–`004`).
