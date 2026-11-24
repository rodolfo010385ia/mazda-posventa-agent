# API REST de Disponibilidad por Sucursal (`/api/v1`) — TAREA 8.7.45

> **Alcance académico:** Capa centralizada en FastAPI sobre Supabase local con datos 100% sintéticos. Sin conexión a ERP, agenda productiva ni sistemas oficiales de Mazda.

## 1. Arquitectura

La API actúa como puerta de acceso única para:
- Portal web y Panel Asesor.
- Chatbot de posventa.
- Workflows de n8n.
- Futuras integraciones externas.

Toda la lógica de capacidad, excepciones de calendario, apartados temporales (`slot_holds`) y confirmación atómica de citas reside en PostgreSQL (`public.v_branch_availability` y funciones `SECURITY DEFINER`), evitando duplicar reglas en Python o por canal.

```text
Consumidores (Web / Chatbot / n8n)
        │  HTTP/JSON (/api/v1)
        ▼
FastAPI (api/main.py)
  ├── Públicos (lectura no personal) ──► PostgREST (dealers, services, v_branch_availability)
  └── Protegidos (Bearer JWT o X-API-Key)
        ├── Validación de identidad y sucursal (Supabase Auth / advisor_profiles)
        └── RPCs transaccionales (create_slot_hold, release_slot_hold, confirm_appointment_from_slot)
```

## 2. Instalación local y arranque

```bash
# 1. Asegurar Supabase local activo
npx supabase start

# 2. Crear entorno virtual e instalar dependencias
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3. Configurar variables locales (sin subir .env a Git)
cp .env.example .env

# 4. Iniciar FastAPI en local
.venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
```

### Documentación OpenAPI interactiva
- Swagger UI: `http://127.0.0.1:8000/api/v1/docs`
- ReDoc: `http://127.0.0.1:8000/api/v1/redoc`
- Esquema OpenAPI JSON: `http://127.0.0.1:8000/api/v1/openapi.json`

## 3. Variables de entorno (`.env.example`)

| Variable | Propósito | Requerida |
|---|---|---|
| `SUPABASE_URL` | URL del gateway local de Supabase (`http://127.0.0.1:54321`) | Sí |
| `SUPABASE_ANON_KEY` | Clave pública usada únicamente para validar JWT en `/auth/v1/user` | Sí (para Bearer JWT) |
| `SUPABASE_SERVICE_ROLE_KEY` | Clave privilegiada exclusiva del backend | Sí |
| `API_INTERNAL_TOKEN` | Token interno (`X-API-Key`) para n8n / servicios confiables | Opcional (recomendado) |
| `API_RATE_LIMIT_PER_MINUTE` | Límite de solicitudes por minuto por IP (`120` por defecto) | No |
| `SUPABASE_TIMEOUT_SECONDS` | Timeout HTTP hacia Supabase (`10.0` por defecto) | No |
| `LOG_LEVEL` | Nivel de logging (`INFO` por defecto) | No |

## 4. Seguridad, autenticación y permisos

- **`service_role` exclusivamente en backend:** nunca se expone al navegador, chatbot ni logs.
- **Endpoints públicos (solo lectura de catálogo y disponibilidad sin PII):**
  - `GET /health`
  - `GET /api/v1/branches`
  - `GET /api/v1/branches/{branch_id}`
  - `GET /api/v1/services`
  - `GET /api/v1/branches/{branch_id}/services`
  - `GET /api/v1/branches/{branch_id}/availability`
- **Endpoints protegidos:**
  - `POST /api/v1/availability/holds`
  - `DELETE /api/v1/availability/holds/{hold_id}`
  - `POST /api/v1/appointments`
  - `GET /api/v1/appointments/{appointment_id}`
- **Mecanismos aceptados en endpoints protegidos:**
  1. `Authorization: Bearer <jwt>` emitido por **Supabase Auth**, validado contra `GET /auth/v1/user` y vinculado a un registro activo en `public.advisor_profiles`. Se aplica aislamiento estricto por sucursal (`403 Forbidden` si intenta operar sobre otra sucursal).
  2. `X-API-Key: <API_INTERNAL_TOKEN>` para integraciones backend/n8n confiables.

## 5. Catálogo de endpoints y relación con SQL

| Método | Ruta | Autenticación | Fuente SQL / RPC |
|---|---|---|---|
| `GET` | `/health` | Pública | — |
| `GET` | `/api/v1/branches` | Pública | `public.dealers` |
| `GET` | `/api/v1/branches/{branch_id}` | Pública | `public.dealers` (por UUID o `code`) |
| `GET` | `/api/v1/services` | Pública | `public.services` |
| `GET` | `/api/v1/branches/{branch_id}/services` | Pública | `public.dealer_services` + `public.services` |
| `GET` | `/api/v1/branches/{branch_id}/availability` | Pública | `public.v_branch_availability` + `public.dealer_services` |
| `POST` | `/api/v1/availability/holds` | Bearer JWT o `X-API-Key` | `public.create_slot_hold(...)` |
| `DELETE` | `/api/v1/availability/holds/{hold_id}` | Bearer JWT o `X-API-Key` | `public.release_slot_hold(...)` |
| `POST` | `/api/v1/appointments` | Bearer JWT o `X-API-Key` | `public.confirm_appointment_from_slot(...)` |
| `GET` | `/api/v1/appointments/{appointment_id}` | Bearer JWT o `X-API-Key` | `public.appointments` (con aislamiento por `dealer_id`) |

## 6. Ejemplos de solicitud, respuesta y errores

### Consulta de disponibilidad (`GET /api/v1/branches/SYN-064/availability`)

```bash
curl -s "http://127.0.0.1:8000/api/v1/branches/SYN-064/availability?date=2027-02-15&service_code=SRV-PREV-10K&timezone=America/Monterrey"
```

```json
{
  "branch": {
    "id": "e1b9...",
    "code": "SYN-064",
    "name": "Concesionaria ficticia 064 — NO REAL",
    "state": "Querétaro",
    "city": "Santiago de Querétaro",
    "timezone": "America/Mexico_City",
    "is_active": true
  },
  "total_slots": 1,
  "slots": [
    {
      "slot_id": "bbbb...",
      "dealer_code": "SYN-064",
      "service_type": "preventive",
      "service_code": "SRV-PREV-10K",
      "local_date": "2027-02-15",
      "local_starts_at": "10:00:00",
      "local_ends_at": "11:00:00",
      "requested_timezone": "America/Monterrey",
      "capacity": 1,
      "reserved_count": 0,
      "held_count": 0,
      "available_capacity": 1,
      "exception_is_closed": false,
      "is_bookable": true
    }
  ]
}
```

### Crear apartado temporal (`POST /api/v1/availability/holds`)

```bash
curl -s -X POST "http://127.0.0.1:8000/api/v1/availability/holds" \
  -H "Authorization: Bearer <ADVISOR_JWT>" \
  -H "Content-Type: application/json" \
  -d '{
    "slot_id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001",
    "channel": "web",
    "hold_token": "HOLD-WEB-20270215-001",
    "ttl_minutes": 15
  }'
```

### Errores HTTP estándar (`ErrorResponse`)

| Código HTTP | `error_code` | Cuándo ocurre |
|---|---|---|
| `400` | `BUSINESS_RULE_ERROR` / `BAD_REQUEST` | Regla de negocio incumplida |
| `401` | `AUTHENTICATION_REQUIRED` / `INVALID_TOKEN` | Falta credencial o JWT/API Key inválido |
| `403` | `DEALER_ISOLATION_VIOLATION` / `FORBIDDEN` | Asesor intentando acceder a otra sucursal |
| `404` | `BRANCH_NOT_FOUND` / `SLOT_NOT_FOUND` / `HOLD_NOT_FOUND` | Recurso inexistente |
| `409` | `AVAILABILITY_CONFLICT` / `DUPLICATE_CONFLICT` | Sin capacidad, hold vencido, sucursal cerrada o doble confirmación |
| `422` | `VALIDATION_ERROR` / `INVALID_TIMEZONE` | Parámetros o cuerpo Pydantic inválidos |
| `429` | `RATE_LIMIT_EXCEEDED` | Límite de solicitudes por minuto superado |
| `503` | `SUPABASE_UNAVAILABLE` | Error de conectividad con Supabase |

## 7. Expiración periódica de apartados (`expire_stale_slot_holds`)

Se implementó el comando ejecutable [`api/jobs/expire_holds.py`](file:///Users/rodolfoemmanuelanaya/Documents/cursoIA/ProyectoIntegrador/mazda-posventa-agent/api/jobs/expire_holds.py):

```bash
.venv/bin/python -m api.jobs.expire_holds
```

En una fase posterior podrá programarse cada 1–5 minutos mediante `cron` del sistema, `pg_cron` en PostgreSQL o un `Schedule Trigger` dedicado en n8n.

## 8. Ejemplos de consumo por canal (referencia futura)

- **Portal web:** consulta `GET /api/v1/branches`, `GET /api/v1/branches/{code}/services` y `GET /api/v1/branches/{code}/availability` directamente; las mutaciones (`holds`, `appointments`) pasan por el backend/asesor autenticado.
- **Chatbot / n8n:** usa nodos `HTTP Request` contra `GET /api/v1/branches/{code}/availability?only_bookable=true` y `POST /api/v1/availability/holds` con `X-API-Key` configurado como credencial en n8n.
