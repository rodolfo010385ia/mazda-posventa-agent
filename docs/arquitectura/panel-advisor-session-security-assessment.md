# Evaluación de Seguridad del Panel Asesor y Tratamiento del Riesgo `B-03` (`TAREA 8.7.15`)

> Prototipo académico `mazda-posventa-agent`. Documento exclusivamente de análisis, diagnóstico y diseño de mitigación. **No modifica código de `frontend/`, no altera Supabase, no cambia workflows n8n ni introduce dependencias.**

---

## 1. Resumen ejecutivo

El Panel del Asesor v1 (`frontend/`) autentica al asesor contra Supabase Auth local (`/auth/v1/token?grant_type=password`) y almacena el `access_token` (JWT) en `window.sessionStorage` bajo la clave `mazda_posventa_session_v1` (`B-03`).

**Hallazgos principales comprobados en el código:**
1. **Exposición a lectura JS (`sessionStorage`):** cualquier ejecución de script arbitrario en el origen (`http://127.0.0.1:4173`) —por ejemplo mediante XSS futuro o extensión maliciosa— puede leer `window.sessionStorage.getItem('mazda_posventa_session_v1')` y exfiltrar el JWT.
2. **Controles actuales sólidos pero incompletos:** el frontend no utiliza `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write` ni `eval` (renderizado seguro vía `textContent`), no expone `service_role`, y el proxy local (`scripts/dev_panel_server.py`) opera en mismo origen (`127.0.0.1:4173`) sin registrar tokens en logs. Sin embargo, faltan cabeceras HTTP de defensa en profundidad (`Content-Security-Policy`, `X-Content-Type-Options`, `X-Frame-Options`).
3. **Ausencia de renovación automática:** el código **no** extrae ni almacena `refresh_token`; cuando el `access_token` expira durante el uso, la operación devuelve HTTP `401` (`SESSION_EXPIRED`), limpia `sessionStorage` y retorna al login.
4. **Recomendación técnica:** adoptar **Alternativa D / Híbrida pragmática (Memoria JS como objetivo inmediato de bajo costo + endurecimiento CSP/proxy)** para el prototipo académico actual, o **Alternativa C (BFF con cookie `HttpOnly` + `SameSite=Strict` + CSRF)** si el proyecto evoluciona a despliegue multiusuario real fuera de `localhost`. En el §6 se justifica la recomendación por etapas.

---

## 2. Arquitectura actual y flujo de autenticación

```mermaid
sequenceDiagram
    participant U as Asesor (Navegador :4173)
    participant SS as sessionStorage / localStorage
    participant SB as Supabase Auth/REST (:54321)
    participant PX as Proxy Local (:4173 /api/v1/approval)
    participant W02 as Workflow 02 n8n (:5678)

    U->>SB: POST /auth/v1/token?grant_type=password (email, password, apikey=ANON_KEY)
    SB-->>U: access_token (JWT), expires_in/expires_at, user
    U->>SS: sessionStorage.setItem('mazda_posventa_session_v1', {access_token, expires_at, user})
    U->>SB: GET /rest/v1/* (apikey=ANON_KEY, Authorization: Bearer <JWT>)
    U->>PX: POST /api/v1/approval (mismo origen, Authorization: Bearer <JWT>)
    PX->>W02: POST /webhook/v1/mazda-posventa/approval (JWT intacto, sin loguearlo)
    W02->>SB: GET /auth/v1/user + POST /rest/v1/rpc/process_advisor_decision
```

---

## 3. Evidencia de código y archivos implicados

| Aspecto | Archivo y símbolo exacto | Comportamiento comprobado |
|---|---|---|
| **Obtención del token** | [`frontend/js/auth.js`](../../frontend/js/auth.js) → `signInWithPassword` (`L42-L91`) | `POST ${config.supabaseUrl}/auth/v1/token?grant_type=password`. Toma `body.access_token`, `body.expires_at` (o `expires_in`) y `body.user` (`id`, `email`). **No lee ni guarda `refresh_token`.** |
| **Almacenamiento en navegador** | [`frontend/js/auth.js`](../../frontend/js/auth.js) → `saveStoredSession` (`L30-L36`) | Escribe `{ access_token, expires_at, user }` en `window.sessionStorage` (`'mazda_posventa_session_v1'`). |
| **Configuración pública** | [`frontend/js/config.js`](../../frontend/js/config.js) → `savePublicConfig` (`L32-L40`) | Guarda `supabaseUrl`, `supabaseAnonKey` y `n8nApprovalWebhookUrl` en `window.localStorage` (`'mazda_posventa_panel_config_v1'`), sin `service_role`. |
| **Recuperación tras recarga** | [`frontend/js/main.js`](../../frontend/js/main.js) → `bootstrap` (`L331-L350`) + `loadStoredSession` (`auth.js:L12-L28`) | Lee `sessionStorage`, valida `expires_at` local, y llama `verifySession` (`GET /auth/v1/user`) antes de habilitar el panel. |
| **Consultas Supabase REST** | [`frontend/js/api.js`](../../frontend/js/api.js) → `supabaseRestGet` (`L14-L50`) | Envía `apikey: config.supabaseAnonKey` y `Authorization: Bearer ${accessToken}`. Ante `401` lanza `AuthError('SESSION_EXPIRED', 401)`. |
| **Envío al proxy y Workflow 02** | [`frontend/js/api.js`](../../frontend/js/api.js) → `sendAdvisorDecision` (`L111-L155`) + [`scripts/dev_panel_server.py`](../../scripts/dev_panel_server.py) (`L202-L320`) | El navegador envía `Authorization: Bearer <JWT>` a `POST /api/v1/approval`. El proxy valida formato `Bearer`, no loguea headers/payloads (`log_message` `L93-L100`) y reenvía byte-a-byte a Workflow `02`. |
| **Renovación automática** | [`frontend/js/`](../../frontend/js/) | **Inexistente.** Comprobado mediante búsqueda en todo `frontend/`: no existe llamada a `grant_type=refresh_token` ni temporizador de renovación. |
| **Expiración durante operación** | [`frontend/js/main.js`](../../frontend/js/main.js) (`L117-L120`, etc.) | Al recibir `AuthError` (`401`), ejecuta `clearStoredSession()`, `showLogin(err.message)` (`currentSession = null`, `retryManager.clear()`). |
| **Cierre de sesión (logout)** | [`frontend/js/auth.js`](../../frontend/js/auth.js) → `signOut` (`L120-L134`) + `main.js:L311-L315` | Primero elimina `SESSION_KEY` de `sessionStorage` (`clearStoredSession()`) y luego invoca `POST /auth/v1/logout` con `Bearer ${accessToken}`. |
| **Superficie XSS actual** | [`frontend/`](../../frontend/) | Búsqueda de `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval(`: `0` coincidencias (`NO_UNSAFE_DOM_SINKS`). Falta CSP explícita en HTML/proxy. |

---

## 4. Amenazas y evaluación de riesgos

*(Se distingue explícitamente entre **riesgo demostrado en el código** y **riesgo teórico/condicional**).*

| # | Escenario | Tipo | Prob. | Impacto | Riesgo | Controles existentes | Controles faltantes | Mitigación propuesta |
|---|---|---|---|---|---|---|---|---|
| 1 | **Ataque XSS y lectura de `sessionStorage`** | Teórico (superficie DOM limpia hoy, pero `sessionStorage` legible por JS) | Baja (hoy) / Alta si entra XSS | Alto (suplantación de asesor hasta expirar JWT) | **Medio** | Renderizado con `textContent`, `0` sinks `innerHTML`/`eval` | Cabecera `Content-Security-Policy` estricta; sacar JWT de Web Storage | Agregar CSP estricta + migrar token a memoria o BFF `HttpOnly` |
| 2 | **Robo o reutilización de `access_token`** | Demostrado (token en `sessionStorage` accesible vía DevTools/extensiones) | Media (local/compartido) | Alto (acceso RLS de la agencia y envío de decisiones en Workflow `02` mientras viva el JWT) | **Medio-Alto** | RLS por `dealer_id`, verificación `/auth/v1/user`, JWT con TTL acotado | Aislamiento fuera de JS (`HttpOnly`) y/o rotación | BFF con cookie `HttpOnly` o token solo en memoria + TTL corto |
| 3 | **Sesión abandonada en equipo compartido** | Demostrado (`sessionStorage` persiste entre recargas de la pestaña) | Media | Alto (otro operador decide citas con la identidad del asesor) | **Medio-Alto** | `sessionStorage` se borra al cerrar la pestaña | Timeout de inactividad en UI + cierre automático | Temporizador de inactividad (`idle timeout`) con `signOut()` |
| 4 | **Expiración del JWT durante operación** | Demostrado (sin refresh automático) | Media | Medio (fallo `401` al confirmar/rechazar; pérdida de contexto de pantalla) | **Medio** | Detección de `401` limpia sesión y regresa al login sin corromper BD | Aviso previo a expiración o renovación controlada | Aviso visual antes de `expires_at` o renovación vía BFF |
| 5 | **Logout y persistencia residual** | Mitigado en storage / residual en DOM/memoria | Baja | Bajo-Medio | **Bajo** | `clearStoredSession()` + `POST /auth/v1/logout` + `currentSession = null` | Limpiar también estado en `store` y campo `loginEmail` al hacer logout | Reset explícito de `store` y formularios en `showLogin()` |
| 6 | **Exposición accidental en logs / DevTools** | Demostrado parcial (visible en DevTools Storage/Network; oculto en logs de proxy/n8n) | Baja-Media | Medio | **Medio** | `dev_panel_server.py` no loguea `Authorization`; `02` sanitiza logs | Desactivar acceso JS al token (`HttpOnly`) | Mantener política de logs sanitizados + BFF si se requiere ocultar de JS |
| 7 | **Uso de credenciales en el proxy local** | Mitigado | Baja | Bajo (proxy no guarda ni inyecta `service_role`) | **Bajo** | `127.0.0.1` exclusivo, destino fijo, rechaza headers de suplantación | Cabeceras de seguridad en respuestas estáticas (CSP, `X-Frame-Options`) | Añadir cabeceras de seguridad en `dev_panel_server.py` |
| 8 | **Riesgos de almacenar `refresh_token` en navegador** | No aplica hoy (no se almacena `refresh_token`) | N/A | Alto si se agregara en `sessionStorage`/`localStorage` | **N/A (preventivo)** | No se almacena `refresh_token` | Prohibición explícita de guardar `refresh_token` en Web Storage | Si se implementa renovación, hacerlo exclusivamente en BFF (`HttpOnly`) |

---

## 5. Comparación de alternativas

| Criterio | Alternativa A: Mantener `sessionStorage` + reforzar controles | Alternativa B: Solo memoria JS (`currentSession` en RAM) | Alternativa C: BFF completo en servidor Python/backend (`HttpOnly` + `SameSite` + CSRF) |
|---|---|---|---|
| **Seguridad frente a XSS** | Media: sigue legible por JS si ocurriera XSS, pero CSP + `textContent` reducen probabilidad. | Media-Alta: no sobrevive en storage ni entre pestañas; aún vulnerable a XSS activo en la misma pestaña. | **Muy alta:** el JWT y el `refresh_token` nunca tocan JavaScript (`HttpOnly`, `SameSite=Strict`/`Lax`, `Secure` en HTTPS). |
| **Experiencia tras recarga (`F5`)** | Conserva sesión hasta expirar JWT. | **Pierde sesión en cada `F5`** (obliga a reingresar credenciales). | Conserva sesión sin exponer JWT a JS. |
| **Renovación de sesión** | No recomendada en navegador (expondría `refresh_token`). | Limitada (sin `refresh_token` persistente). | Segura en backend (el BFF guarda `refresh_token` en memoria/sesión de servidor). |
| **Protección CSRF** | No requiere (usa `Bearer` explícito). | No requiere (usa `Bearer` explícito). | **Obligatoria:** requiere token CSRF (`Double Submit` o `SameSite=Strict` + `Origin` check) en `/api/v1/approval` y `/api/v1/logout`. |
| **Complejidad y cambios** | **Muy baja:** agregar CSP + `X-Frame-Options` + `idle timeout` + limpieza de `store`. | **Baja:** eliminar `saveStoredSession`/`loadStoredSession` de `auth.js` + `idle timeout` + CSP. | **Alta:** `dev_panel_server.py` dejaría de ser proxy passthrough; necesitaría almacén de sesiones en servidor, endpoints `/api/v1/auth/login`, `/logout`, `/me`, proxy REST Supabase `/api/v1/rest/*` y CSRF. |
| **Compatibilidad n8n + Supabase** | 100 % compatible sin tocar Supabase ni Workflow `02`. | 100 % compatible sin tocar Supabase ni Workflow `02`. | Compatible con Workflow `02` (el BFF inyectaría `Authorization: Bearer <JWT>`), pero exige enrutar también todas las lecturas REST de `api.js` a través del BFF para no exponer el JWT al navegador. |
| **Adecuación al prototipo académico** | **Alta** (si se acompaña de CSP + `idle timeout`). | **Media-Alta** (máxima simplicidad sin storage, a costa de re-login en `F5`). | **Baja para prototipo local / Alta para producción futura** (sobreingeniería para 127.0.0.1 de un solo usuario, aunque es el estándar industrial). |

### Análisis específico del proxy local actual (`scripts/dev_panel_server.py`) frente a BFF
El proxy actual (`scripts/dev_panel_server.py`, `380` líneas) **no es suficiente tal cual para un BFF completo**: hoy únicamente sirve archivos estáticos y reenvía `POST /api/v1/approval` conservando el `Authorization: Bearer` enviado por el navegador, mientras las lecturas REST (`GET /rest/v1/*`) van directo del navegador a `:54321`. Convertir esto en un BFF real requeriría añadir gestión de sesiones en servidor, cookies `HttpOnly`, validación CSRF, endpoints de auth (`/api/v1/auth/*`) y proxy autenticado para `/rest/v1/*`.

---

## 6. Recomendación técnica justificada

Para el alcance actual del proyecto (`mazda-posventa-agent`, prototipo académico ejecutado en `127.0.0.1` con datos sintéticos):

- **Recomendación inmediata (Corto plazo — Etapa actual):** combinar **Alternativa B opcional o Alternativa A endurecida** según tolerancia a `F5`:
  - **Opción recomendada para cerrar `B-03` con mínimo impacto y sin sobreingeniería:** **Alternativa B (JWT exclusivamente en memoria JS) + endurecimiento de cabeceras en `dev_panel_server.py` (CSP estricta, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`) + `idle timeout` + limpieza de `store` en `showLogin()`**.
  - **Por qué:** elimina por completo la persistencia del JWT en `sessionStorage` (cerrando literalmente el hallazgo `B-03`), mantiene `0` dependencias externas, conserva intactos Supabase RLS, `process_advisor_decision` y Workflow `02`, y evita construir un BFF completo con almacén de sesiones en memoria y proxy REST completo para un entorno local académico.
- **Evolución futura (Si pasa a entorno multiusuario/producción):** migrar a **Alternativa C (BFF con cookies `HttpOnly`, `Secure`, `SameSite=Strict` y protección CSRF)** para aislar completamente el `access_token` y `refresh_token` de JavaScript.

---

## 7. Arquitectura objetivo propuesta (Corto plazo: Memoria + Endurecimiento HTTP)

1. **`frontend/js/auth.js`:** eliminar `saveStoredSession` / `loadStoredSession` sobre `sessionStorage` (el `access_token` vive únicamente en la variable de módulo/closure en RAM dentro de `main.js`, y se destruye al recargar o cerrar pestaña).
2. **`scripts/dev_panel_server.py`:** añadir cabeceras en todas las respuestas HTML/estáticas/JSON:
   - `Content-Security-Policy: default-src 'self'; connect-src 'self' http://127.0.0.1:54321; script-src 'self'; style-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'`
   - `X-Content-Type-Options: nosniff`
   - `X-Frame-Options: DENY`
   - `Referrer-Policy: no-referrer`
3. **`frontend/js/main.js`:** agregar `idle timeout` (ej. `15` min sin interacción → `signOut()`) y limpieza explícita del estado en memoria (`store`) al invocar `showLogin()`.
4. **Restricciones preservadas:** sin `service_role` en navegador, RLS intacta por identidad del asesor, `process_advisor_decision` sin cambios, Slack sin cambios.

---

## 8. Estado de implementación por etapas

1. **Etapa 1 — Endurecimiento HTTP del servidor local (`TAREA 8.7.17`, completada en `916ca0b`):** cabeceras `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff` y `Referrer-Policy: no-referrer` implementadas en `scripts/dev_panel_server.py`.
2. **Etapa 2 — Eliminación de `sessionStorage` y control de inactividad (`TAREA 8.7.19`, implementada en `frontend/js/`):**
   - [`frontend/js/auth.js`](../../frontend/js/auth.js): almacén de sesión privado en memoria JavaScript (`memorySession`, `sessionEpoch`, `isLoggingOut`), purga defensiva de la clave heredada `mazda_posventa_session_v1` en `sessionStorage`, validación de `expires_at` antes de entregar el token (`getValidAccessToken()`), `idle timeout` de `15` minutos (`DEFAULT_IDLE_TIMEOUT_MS = 15 * 60 * 1000`, decisión del prototipo) sobre eventos `pointerdown`, `keydown`, `click` y `touchstart` sin listeners ni temporizadores duplicados, y `signOut()` que invalida primero el estado local antes de notificar `/auth/v1/logout`.
   - [`frontend/js/api.js`](../../frontend/js/api.js): bloquea solicitudes si el token expiró antes de `fetch()`, limpia la sesión ante HTTP `401`, y distingue errores de red (`503 UPSTREAM_UNAVAILABLE`) sin cerrar la sesión.
   - [`frontend/js/requests.js`](../../frontend/js/requests.js) y [`frontend/js/main.js`](../../frontend/js/main.js): `bootstrap()` inicia siempre en login tras `F5` (sin reconstruir sesión desde Web Storage), `clearAdvisorUIState()` + `store.resetWorkspace()` limpian todos los datos del asesor al cerrar sesión o expirar, y `sessionEpoch` descarta respuestas tardías de peticiones previas.
   - **Pruebas:** [`tests/qa/test_frontend_session.mjs`](../../tests/qa/test_frontend_session.mjs) (`9/9` bloques `PASS` incluyendo concurrencia `sessionEpoch`), `python/test_dev_panel_server.py` (`11/11 PASS`) y verificación E2E `SEC-01`..`SEC-12` documentada en [`docs/evidencias/security-e2e/README.md`](../evidencias/security-e2e/README.md) (`SEC-01`, `02`, `03`, `04`, `05`, `06`, `07`, `11`, `12` **PASS**; `SEC-08` y parte en vivo de `SEC-09` **BLOCKED** por `Workflow 02` inactivo; `SEC-10` **NOT RUN** por no aplicar BFF).
3. **Etapa 3 (Opcional / futura):** completar `SEC-08`/`SEC-09` con `Workflow 02` temporalmente activo si se autoriza, o evolución a BFF (`Alternativa C`) si pasa a producción multiusuario.

---

## 9. Matriz de pruebas propuesta para la futura implementación

| ID | Caso de prueba | Resultado esperado |
|---|---|---|
| `SEC-01` | Login correcto del asesor | Token en memoria JS; `sessionStorage.length === 0` para sesión; bandeja carga bajo RLS |
| `SEC-02` | Recarga del Panel Asesor (`F5`) | En Alt. B: vuelve a pantalla de login limpia sin token residual; en Alt. C (BFF): mantiene sesión con cookie `HttpOnly` |
| `SEC-03` | Expiración del `access_token` | Operación devuelve `401`, limpia memoria, muestra aviso y redirige al login |
| `SEC-04` | Renovación de sesión | En Alt. B: reautenticación manual; en Alt. C (BFF): renovación transparente sin exponer `refresh_token` a JS |
| `SEC-05` | Logout explícito | `POST /auth/v1/logout`, limpieza de memoria y `store`, retorno a login |
| `SEC-06` | Reutilización de sesión cerrada | Cualquier petición posterior con token previo es rechazada (`401`) |
| `SEC-07` | Acceso a solicitudes de otra agencia (`SYN-065` vs `SYN-064`) | RLS devuelve `0` filas ajenas; `process_advisor_decision` rechaza con `403` |
| `SEC-08` | Decisión de aprobación con sesión válida | `POST /api/v1/approval` → Workflow `02` → `200 confirmed` |
| `SEC-09` | Decisión con sesión expirada | `401 SESSION_EXPIRED`, sin modificar citas ni `approval_events` |
| `SEC-10` | Protección CSRF (solo si se implementa BFF) | `POST /api/v1/approval` sin token CSRF válido o con `Origin` externo → `403` |
| `SEC-11` | Ausencia de `service_role` en navegador | Inspección de `frontend/`, `localStorage`, `sessionStorage` y red → `0` referencias a `service_role` |
| `SEC-12` | Ausencia de tokens en logs | Logs de `dev_panel_server.py` y `n8n` sin `Bearer <JWT>` ni `apikey` |

---

## 10. Riesgos residuales y limitaciones

- En **Alternativa B**, una recarga accidental (`F5`) cierra la sesión y exige volver a autenticarse; además, mientras la pestaña esté abierta, un XSS activo en el mismo contexto JS aún podría usar la sesión en RAM (mitigado por CSP estricta y ausencia de `innerHTML`).
- Solo **Alternativa C (BFF)** aísla completamente los tokens de JavaScript.

---

## 11. Criterios de aceptación de la futura implementación

1. `window.sessionStorage` y `window.localStorage` no contienen `access_token` ni `refresh_token`.
2. Cabeceras `Content-Security-Policy`, `X-Frame-Options: DENY` y `X-Content-Type-Options: nosniff` activas en `scripts/dev_panel_server.py`.
3. `idle timeout` y limpieza de `store` al cerrar sesión o expirar JWT comprobados en Chrome.
4. `SEC-01`..`SEC-12` (según arquitectura elegida) ejecutadas y aprobadas sin regresiones en `process_advisor_decision` ni RLS.
