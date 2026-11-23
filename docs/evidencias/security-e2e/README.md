# Evidencias de Verificación E2E de Seguridad (`SEC-01` a `SEC-12`) — `TAREA 8.7.21`

> Prototipo académico `mazda-posventa-agent` · Rama: `feat/n8n-request-persistence` · Commit base: `7ee29ff825abb4d1c4753294cb397446512a0890`.
> Todos los datos utilizados son 100 % sintéticos (`sec.qa.syn064@example.invalid`, `REQ-SEC-064`, `REQ-SEC-065`), limpiados al concluir. **No contiene JWT, contraseñas, `service_role` ni PII real.**

---

## 1. Entorno y versiones verificadas

- **Servidor local del panel:** `scripts/dev_panel_server.py` en `http://127.0.0.1:4173` (con cabeceras `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`).
- **Supabase local:** `http://127.0.0.1:54321` / PostgreSQL `17.12` en `127.0.0.1:54322`.
- **Node.js:** `v24.21.0` (`node --test tests/qa/test_frontend_session.mjs` — `9/9 PASS`).
- **Python:** `3.15.2` (`python3 -m unittest python/test_dev_panel_server.py` — `11/11 PASS`).
- **pgTAP local:** `npx supabase test db --local` (`6/6` archivos, `173/173` pruebas `PASS`).
- **Workflows n8n (`2.47.5`):** los `6` workflows del proyecto permanecieron `active: false`.

---

## 2. Matriz de resultados `SEC-01` a `SEC-12`

| ID | Nombre original | Tipo de evidencia | Estado | Resultado observado y evidencia |
|---|---|---|---|---|
| `SEC-01` | Login correcto del asesor | Chrome real (`:4173` + `:54321`) | **PASS** | Login con `sec.qa.syn064@example.invalid` mostró `Asesor QA SEC SYN064` (`advisor · SYN-064`) y cargó `REQ-SEC-064` bajo RLS. `0` errores CSP. |
| `SEC-02` | Recarga del Panel Asesor (`F5`) | Chrome real (`reload`) + unitario | **PASS** | Tras `F5`, la UI regresó de inmediato a `login-view` (`loginVisible: true`, `panelHidden: true`) con `sessionStorageLength: 0`. |
| `SEC-03` | Expiración del `access_token` | Unitario ESM (`test_frontend_session.mjs` #6 y #7) | **PASS** *(unitario)* | Token expirado bloqueó `fetchAdvisorWorkspaceData` antes de `fetch` (`SESSION_EXPIRED`); HTTP `401` limpió `memorySession`. *(No se esperó TTL real de 1 h en Chrome).* |
| `SEC-04` | Renovación de sesión | Unitario + inspección `auth.js` | **PASS** *(por diseño Alt. B)* | No existe `refresh_token` ni renovación automática; al expirar exige reautenticación manual. |
| `SEC-05` | Logout explícito | Chrome real (`btn-logout`) + red | **PASS** | Clic en `Cerrar sesión` disparó `POST /auth/v1/logout [204]`, limpió `advisorNameText` (`""`), dejó `sessionStorageLength: 0` y volvió a login. |
| `SEC-06` | Reutilización de sesión cerrada | HTTP local contra Supabase Auth (`:54321`) + unitario | **PASS** | `GET /auth/v1/user` pasó de `200` (antes de logout) a **`403`** tras `POST /auth/v1/logout [204]`; en frontend `getValidAccessToken()` lanza `AUTH_REQUIRED`. |
| `SEC-07` | Acceso a solicitudes de otra agencia (`SYN-065` vs `SYN-064`) | Chrome real + `pgTAP` (`173/173 PASS`) | **PASS** | En Chrome, `Asesor QA SEC SYN064` vio únicamente `REQ-SEC-064` (`1` ítem); `REQ-SEC-065` (`SYN-065`) no apareció. La validación RPC `403` está cubierta en `process_advisor_decision_rpc.test.sql`. |
| `SEC-08` | Decisión de aprobación con sesión válida | Chrome real (`:4173` → `Workflow 02` → Supabase local) + API (`TAREA 8.7.27`) | **PASS** | Ventana QA `2026-11-23T16:24:45Z`–`16:27:12Z`: `REQ-T8727-001` aprobada en Chrome (`POST /api/v1/approval [200]`, `CONF-SYN064-7E997C75`, `confirmed`, `1` `approval_event`, `reserved_count=1`, `0` `notification_events`). También verificados `409 ALREADY_BOOKED` y `403 DEALER_MISMATCH` (`REQ-T8727-003` `SYN-065`). Captura [`evidence/qa/cap-12-panel-advisor-approval-confirmed.png`](../../../evidence/qa/cap-12-panel-advisor-approval-confirmed.png). |
| `SEC-09` | Decisión con sesión expirada | Unitario + proxy + `Workflow 02` en vivo (`TAREA 8.7.27`) | **PASS** | Bloqueo cliente previo a `fetch` (`SESSION_EXPIRED` en unitario) y rechazo en vivo contra `Workflow 02` con JWT cerrado (`POST /auth/v1/logout [204]` → `POST /api/v1/approval [401]`, `AUTH_INVALID_OR_EXPIRED`). `REQ-T8727-002` intacta en `pending_approval` (`0` citas, `0` eventos). |
| `SEC-10` | Protección CSRF (solo si se implementa BFF) | No aplica en Alt. B | **NOT RUN** | No se implementó BFF con cookies; el panel usa `Authorization: Bearer` explícito. |
| `SEC-11` | Ausencia de `service_role` en navegador | Chrome real + grep estático | **PASS** | `0` referencias a `service_role` o `refresh_token` en `frontend/`, `localStorage` y `sessionStorage`. *(Observación: en la 1.ª carga previa a `F5`, Chrome tenía una clave heredada `mazda_posventa_session_v1` en caché que fue purgada al recargar, quedando `sessionStorageLength: 0` tras `F5` y tras el 2.º login).* |
| `SEC-12` | Ausencia de tokens en logs | Log real `scripts/dev_panel_server.py` | **PASS** | Salida del servidor local (`[2026-11-23T08:50:04Z] GET /js/auth.js -> 200`, etc.) registró únicamente método, ruta y código HTTP, sin `Authorization`, JWT ni `apikey`. |

---

## 3. Prueba unitaria de `sessionEpoch` (`test_frontend_session.mjs` #15)

- **Escenario:** sesión A lanza consulta y error pendientes → se cierra A y se inicia sesión B (`SYN-065`) → se resuelven respuesta tardía (`SYN-064`) y error tardío de A.
- **Resultado:** `outA = { applied: false, reason: 'stale_epoch' }`, `outAErr = { applied: false, reason: 'stale_epoch_error' }`, workspace de B permanece íntegro (`dealer_id = 'd-065'`, `requests = ['req-B']`).
- **Regresión completa:** `node --test tests/qa/test_frontend_session.mjs` → **`9/9 PASS`** (`270.6 ms`); `python3 -m unittest python/test_dev_panel_server.py` → **`11/11 PASS`** (`1.040 s`); `npx supabase test db --local` → **`6/6` archivos, `173/173 PASS`**.

---

## 4. Cierre de ventana QA (`TAREA 8.7.27`)

- **Ventana controlada:** `Workflow 02` (`SHoMcRAQzd7H16ZX`) activado a `2026-11-23T16:24:45Z` y desactivado a `2026-11-23T16:27:12Z` (duración: `2 min 27 s`). Los `6` workflows n8n regresaron a `active: false` y el servidor `:4173` quedó detenido.
- **Integridad de datos:** los fixtures sintéticos aislados (`REQ-T8727-001` `confirmed`, `REQ-T8727-002` y `REQ-T8727-003` `pending_approval`) se conservan en Supabase local sin borrados destructivos y con `0` filas en `notification_events`. `SEC-10` permanece `NOT RUN` (arquitectura sin BFF).
