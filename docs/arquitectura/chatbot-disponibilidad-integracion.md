# Integración del Chatbot Web con la API de Disponibilidad (`/api/v1`) — TAREA 8.7.46

> **Rama:** `feature/chatbot-availability-integration` (basada en `integration/mazda-posventa-unified` commit `7a68016`, y no en `main`, porque requiere simultáneamente el chatbot web + workflows n8n de `feat/n8n-request-persistence` y el modelo/API de disponibilidad de `feature/branch-availability-model`).

## 1. Arquitectura implementada

```mermaid
flowchart LR
    Browser["Chatbot Web (frontend/chat.html + js/chat.js)"] -->|"GET público (branches, services, availability)"| Proxy["Proxy Local (scripts/dev_panel_server.py)"]
    Browser -->|"POST holds / appointments / chat"| Proxy
    Proxy -->|"GET en lista blanca cerrada"| FastAPI["FastAPI /api/v1"]
    Proxy -->|"POST webhook local fijo"| N8N["n8n local (availability-bridge + multichannel-adapter)"]
    N8N -->|"X-API-Key (solo backend n8n)"| FastAPI
    FastAPI -->|"SERVICE_ROLE_KEY (solo backend FastAPI)"| Supabase["Supabase Local (001-012)"]
```

## 2. Reglas de seguridad aplicadas

- **`SUPABASE_SERVICE_ROLE_KEY`** permanece exclusivamente en `api/supabase_client.py` (FastAPI).
- **`X-API-Key`** permanece exclusivamente en la credencial `httpHeaderAuth` de n8n (`mazda-posventa-availability-bridge-dev-sanitized.json`).
- **Frontend (`frontend/chat.html`, `js/chat.js`, `css/chat.css`):** cero secretos, cero `innerHTML`/`eval`, cero cálculo local de disponibilidad.
- **Proxy local (`scripts/dev_panel_server.py`):** lista blanca cerrada por regex para `GET` públicos (`/api/v1/branches`, `/api/v1/branches/{id}`, `/api/v1/branches/{id}/services`, `/api/v1/branches/{id}/availability`, `/api/v1/services`) y `POST` fijos (`/api/v1/approval`, `/api/v1/chat`, `/api/v1/availability/holds`, `/api/v1/appointments`), bloqueando headers/parámetros de destino externo.

## 3. Flujo funcional y distinción de estados

1. **Sucursales y servicios:** el chatbot carga `GET /api/v1/branches` y `GET /api/v1/branches/{branch_id}/services` al seleccionar sucursal.
2. **Disponibilidad real:** consulta `GET /api/v1/branches/{branch_id}/availability` con fecha, `service_code` y `timezone`. Muestra únicamente slots con `is_bookable = true`; si no hay cupo o hay cierre por excepción de calendario, muestra el motivo real y sugiere cambiar fecha o sucursal.
3. **Apartado temporal (`hold`):** al elegir horario, envía `POST /api/v1/availability/holds` vía proxy → n8n → FastAPI usando un `hold_token` estable por sesión y slot (idempotencia en reintentos). Muestra explícitamente **"Apartado temporal activo (NO es cita confirmada)"** y su vigencia (`expires_at`).
4. **Aprobación humana y confirmación:** el chatbot envía la solicitud por `POST /api/v1/chat` conservando `pending_parts_verification`, `parts_unavailable`, `pending_approval` e `is_safety_critical`. Solo tras aprobación válida y con un hold activo se habilita `POST /api/v1/appointments`, mostrando el resumen final permitido (folio, código de confirmación, sucursal, servicio, fecha/horario y estado).

## 4. Escenarios de prueba y evidencias

| ID | Escenario | Tipo | Resultado |
|---|---|---|---|
| `01`–`04` | Sucursales, servicios, disponibilidad normal y fecha cerrada | Automatizada (`pytest` + Supabase local) | `PASSED` |
| `05`, `06`, `14` | Hold válido, rechazo `409` sin capacidad y reintento idempotente | Automatizada (`pytest` + puente n8n + FastAPI) | `PASSED` |
| `07`, `10` | Rechazo de hold vencido (`409`) y confirmación tras aprobación (`201`) | Automatizada (`pytest` + puente n8n + FastAPI) | `PASSED` |
| `08`, `09`, `12` | Revisión humana, `parts_unavailable` y bloqueo de prompt injection | Automatizada (`pytest` + `assistant_rules.py`) | `PASSED` |
| `11`, `13`, `15` | Error `503` n8n/FastAPI, rechazo `401`/`404` y cero secretos en navegador | Automatizada (`pytest` + `dev_panel_server.py`) | `PASSED` |
