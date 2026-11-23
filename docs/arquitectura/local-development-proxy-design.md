# Diseño del Proxy Local de Desarrollo — Panel del Asesor (`TAREA 8.6.7`)

> Prototipo académico `mazda-posventa-agent`. Diseño e implementación local de la Alternativa C (`scripts/dev_panel_server.py`, sin activación de workflows y sin cambios en Supabase o n8n).

---

## 1. Problema identificado

El Panel del Asesor v1 (`frontend/`) se sirve localmente en un origen distinto al de n8n (`http://127.0.0.1:4173` frente a `http://localhost:5678`). Al invocar desde el navegador `POST http://localhost:5678/webhook/v1/mazda-posventa/approval`:

1. El navegador exige preflight CORS (`OPTIONS`) y cabeceras `Access-Control-Allow-Origin` / `Access-Control-Allow-Headers: Authorization, Content-Type`, que el contenedor local `n8n` no expone por defecto.
2. Mientras el Workflow `02` (`SHoMcRAQzd7H16ZX`) permanezca inactivo (`active: false`), el endpoint `/webhook/v1/mazda-posventa/approval` no está publicado en n8n.
3. Sin un canal HTTP controlado entre el navegador y n8n, no es posible validar extremo a extremo desde la UI los flujos `200`, `409`, `503` y el reintento con la misma `idempotency_key` (`B-01`).

---

## 2. Alternativas evaluadas

| Criterio | A. Proxy local independiente | B. CORS configurado en n8n | C. Servidor local integrado con el frontend *(Recomendada)* |
| :--- | :--- | :--- | :--- |
| **Seguridad** | Alta si fija destino y lista blanca, pero requiere abrir cabeceras CORS entre dos puertos (`4173` → `4174`). | Media/Baja: modifica la configuración global del contenedor `n8n` y amplía orígenes permitidos para todos los workflows locales. | **Muy alta:** mismo origen (`127.0.0.1:4173`), sin CORS cross-origin, sin tocar `n8n`, ruta y método únicos. |
| **Complejidad** | Media: obliga a levantar y coordinar dos procesos locales (`http.server` + proxy). | Baja en apariencia, pero requiere recrear/reiniciar el contenedor Docker `n8n` y validar comportamiento de webhooks ante `OPTIONS`. | **Baja:** un único script Python (`stdlib`, sin dependencias externas, compatible con macOS Intel `x86_64`). |
| **Mantenimiento** | Dos comandos de arranque y dos puertos locales que documentar. | Dependiente de variables de entorno del contenedor local fuera del repo o de `docker-compose`. | **Mínimo:** versionable en `scripts/` y configurable por variables de entorno locales opcionales. |
| **Facilidad de pruebas (`200`/`409`/`503`)** | Buena, permite simular `503` deteniendo el proxy, aunque con dos procesos. | Limitada: no permite simular `503` sin detener el contenedor `n8n` compartido. | **Óptima:** permite probar `200`/`409` con Workflow `02` activo y simular `503` controladamente en la ruta proxy sin detener Supabase ni n8n. |

**Decisión recomendada:** **Alternativa C — Servidor local integrado con el frontend** (mismo origen en `http://127.0.0.1:4173`, exponiendo únicamente `POST /api/v1/approval` hacia el destino fijo local de Workflow `02`).

---

## 3. Arquitectura actual vs. arquitectura propuesta

### 3.1 Arquitectura actual (bloqueada en decisiones desde navegador)

```mermaid
flowchart LR
    NAV["Navegador (http://127.0.0.1:4173)"] -->|"Auth + RLS SELECT (HTTP 200)"| SB["Supabase Local (:54321)"]
    NAV -.->|"POST :5678/webhook/... (CORS / 02 inactivo)"| N8N["n8n Local (:5678)"]
```

### 3.2 Arquitectura propuesta (desarrollo local integrado)

```mermaid
flowchart LR
    NAV["Navegador (http://127.0.0.1:4173)"] -->|"Auth + RLS SELECT (JWT asesor)"| SB["Supabase Local (:54321)"]
    NAV -->|"POST /api/v1/approval (mismo origen, JWT asesor)"| DEV["Servidor + Proxy Local (127.0.0.1:4173)"]
    DEV -->|"POST fijo /webhook/v1/mazda-posventa/approval (JWT intacto)"| N8N["n8n Local (:5678) - Workflow 02"]
    N8N -->|"GET /auth/v1/user + POST /rpc/process_advisor_decision"| SB_KONG["Supabase Kong Docker (:8000)"]
```

### 3.3 Secuencia de comunicación

```mermaid
sequenceDiagram
    participant U as Asesor (Navegador)
    participant P as Servidor/Proxy Local (:4173)
    participant N as Workflow 02 n8n (:5678)
    participant S as Supabase Local (Auth + RPC 009)
    U->>P: POST /api/v1/approval (Bearer JWT, JSON V1, idempotency_key)
    P->>P: Validar método=POST, ruta exacta, Content-Type JSON, sin URL destino
    P->>N: POST http://127.0.0.1:5678/webhook/v1/mazda-posventa/approval (body y JWT byte-a-byte)
    N->>S: GET /auth/v1/user (apikey ANON_KEY + Bearer JWT)
    N->>S: POST /rest/v1/rpc/process_advisor_decision (p_payload + Bearer JWT)
    S-->>N: 200 / 403 / 404 / 409 / 422
    N-->>P: Respuesta JSON normalizada V1
    P-->>U: Mismo status HTTP y cuerpo JSON V1 (o 503 JSON V1 si timeout/red)
```

---

## 4. Contrato HTTP y reglas de seguridad del proxy

### 4.1 Contrato Frontend ↔ Proxy
- **Origen y ruta única:** `POST http://127.0.0.1:4173/api/v1/approval` (configurable en `frontend/js/config.js` durante la fase de implementación autorizada).
- **Cuerpo esperado:** exactamente el JSON del contrato V1 de Workflow `02` (`contract_version`, `request_id`, `action`, `correlation_id`, `idempotency_key`, y opcionales permitidos `observations`, `reason`, `slot_id`, `expected_status`).
- **Preservación estricta:** el proxy **no** parsea para reescribir ni altera `idempotency_key`, `correlation_id`, `request_id`, `action`, `expected_status` ni `Authorization`. Reenvía el payload íntegro como bytes UTF-8 tras validar que sea JSON válido y de tamaño acotado (p. ej. `<= 32 KiB`).

### 4.2 Encabezados permitidos y rechazados
- **Permitidos hacia n8n:** `Authorization` (`Bearer <JWT>`), `Content-Type` (`application/json`), `Content-Length`.
- **Rechazados / ignorados:** `X-Target-Url`, `X-Forwarded-Host`, `Host` arbitrario, `Cookie`, `apikey` de `service_role`, o cualquier cabecera de suplantación (`X-Advisor-Id`, `X-Dealer-Id`, `X-Role`).
- **Política anti-proxy-abierto:**
  - Enlace exclusivo en `127.0.0.1` (nunca `0.0.0.0`).
  - Destino fijo en el servidor (`http://127.0.0.1:5678/webhook/v1/mazda-posventa/approval`); **nunca** se lee una URL destino desde query params, headers o body.
  - Cualquier método distinto de `GET`/`HEAD` (para estáticos de `frontend/`) o `POST /api/v1/approval` responde `405 Method Not Allowed` o `404 Not Found`.

### 4.3 Tratamiento de errores, timeouts y reintentos
- **Timeout del proxy hacia n8n:** `8000 ms` (superior al timeout interno de `5000 ms` de cada nodo HTTP de Workflow `02` hacia Supabase, para evitar cortes prematuros antes de recibir una respuesta normalizada).
- **Fallo de conexión o timeout (`ConnectionRefusedError`, `TimeoutError`, `URLError`):** el proxy responde `HTTP 503` con formato V1 compatible con `api.js`:
  ```json
  {
    "contract_version": "1.0",
    "correlation_id": "unknown",
    "ok": false,
    "outcome": "upstream_unavailable",
    "http_status": 503,
    "error_code": "UPSTREAM_UNAVAILABLE",
    "retryable": true,
    "next_action": "retry_with_same_key",
    "response": null,
    "error": {
      "code": "UPSTREAM_UNAVAILABLE",
      "message_es": "Workflow 02 no disponible temporalmente en n8n local."
    }
  }
  ```
- **Reintentos:** el proxy **no** reintenta automáticamente operaciones de escritura; devuelve `503` (`retryable: true`) para que `createRetryIdempotencyManager` en el frontend conserve la misma `idempotency_key` y el asesor decida reintentar.
- **Logs del proxy:** registrar únicamente `timestamp`, `method`, `path`, `http_status` y duración en ms; **prohibido** registrar `Authorization`, JWT, cuerpo completo o PII.

---

## 5. Configuración, operación y reversión

- **Variables de entorno locales opcionales (sin secretos):**
  - `PANEL_BIND_HOST=127.0.0.1`
  - `PANEL_PORT=4173`
  - `N8N_APPROVAL_TARGET=http://127.0.0.1:5678/webhook/v1/mazda-posventa/approval`
  - `PROXY_TIMEOUT_SEC=8`
- **Arranque y apagado:**
  - Arranque desde la raíz del repo: `python3 scripts/dev_panel_server.py` (escucha exclusivamente en `http://127.0.0.1:4173`, sirviendo `frontend/` y exponiendo `POST /api/v1/approval`).
  - Apagado inmediato con `Ctrl+C` (`SIGINT`); al detenerlo no quedan puertos abiertos ni cambios en Docker/Supabase/n8n.
- **Reversión:** basta con restaurar `DEFAULT_CONFIG.n8nApprovalWebhookUrl` en `frontend/js/config.js` (o configurarlo en la UI) y detener el servidor; ningún archivo de backend o workflow queda acoplado al proxy.

---

## 6. Plan de pruebas propuesto (pendiente de autorización e implementación)

| # | Caso | Tipo | Resultado esperado | Estado actual |
|---|---|---|---|---|
| 1 | Solicitud `POST /api/v1/approval` válida | Integración | Proxy reenvía JSON y JWT intactos a Workflow `02` | Propuesto (no ejecutado) |
| 2 | Respuesta `200 confirmed` (5 condiciones) | Integración | Frontend muestra confirmación y código de cita; limpia `retryManager` | Propuesto (no ejecutado) |
| 3 | Respuesta `409` (`STATE_CONFLICT` / `IDEMPOTENCY_CONFLICT`) | Integración | Frontend muestra conflicto sin duplicar decisión | Propuesto (no ejecutado) |
| 4 | Respuesta `503` (n8n detenido o ruta de fallo controlada) | Integración | Proxy devuelve `503 UPSTREAM_UNAVAILABLE` (`retryable: true`); frontend conserva `idempotency_key` | Propuesto (no ejecutado) |
| 5 | Reintento tras `503` con misma `idempotency_key` | Integración | Se envía exactamente la misma `idempotency_key`; RPC no duplica cita | Propuesto (no ejecutado) |
| 6 | Cambio de parámetros tras `503` | Integración | `retryManager` genera una nueva `idempotency_key` | Propuesto (no ejecutado) |
| 7 | JWT ausente | Seguridad | Rechazado con `401 AUTH_REQUIRED` | Propuesto (no ejecutado) |
| 8 | JWT inválido o expirado | Seguridad | Rechazado con `401 AUTH_INVALID_OR_EXPIRED`; frontend cierra sesión | Propuesto (no ejecutado) |
| 9 | Ruta no permitida (ej. `/api/v1/other`) | Seguridad | Proxy responde `404` sin reenviar a n8n | Propuesto (no ejecutado) |
| 10 | Método no permitido (`GET`/`PUT`/`DELETE /api/v1/approval`) | Seguridad | Proxy responde `405` sin reenviar a n8n | Propuesto (no ejecutado) |
| 11 | Intento de destino externo arbitrario en headers/body | Seguridad | Proxy ignora destino externo y/o rechaza solicitud (`400`/`403`) | Propuesto (no ejecutado) |

---

## 7. Plan por etapas y decisiones que requieren autorización

1. **Etapa 1 (Autorización requerida):** aprobar la implementación de `scripts/dev_panel_server.py` (Alternativa C) y el uso de `/api/v1/approval` como `n8nApprovalWebhookUrl` por defecto en desarrollo local.
2. **Etapa 2 (Autorización requerida):** autorizar la activación temporal y controlada exclusivamente de Workflow `02` (`SHoMcRAQzd7H16ZX`) durante la ventana de pruebas de navegador (manteniendo inactivos `0Vb7ADxHr6UglI59`, `DpTKZWpjuEOapw1u` y `ebP8p6MfX7NmVlef`).
3. **Etapa 3:** ejecutar la matriz de 11 pruebas en navegador con usuarios/solicitudes sintéticas y limpiar datos temporales + desactivar Workflow `02` al concluir.
