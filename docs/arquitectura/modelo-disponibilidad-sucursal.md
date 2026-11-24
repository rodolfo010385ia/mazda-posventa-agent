# Modelo de datos para disponibilidad por sucursal (TAREA 8.7.44)

> **Alcance académico:** Este modelo opera exclusivamente con datos sintéticos en Supabase local. No está conectado a ERP, sistemas de agenda ni entornos productivos de Mazda.

## 1. Objetivo

Proveer una **fuente única de verdad** en PostgreSQL/Supabase para consultar y reservar disponibilidad de servicios de posventa por sucursal, de modo que distintos consumidores —portal web HTML, bot de Telegram y futuras integraciones vía API REST (`/api/v1/`)— consulten las mismas reglas de capacidad, horarios y excepciones de calendario sin duplicar lógica por canal.

## 2. Diagrama entidad-relación

```mermaid
erDiagram
    dealers ||--o{ dealer_business_hours : "tiene horario semanal"
    dealers ||--o{ dealer_calendar_exceptions : "tiene excepciones"
    dealers ||--o{ dealer_services : "habilita"
    services ||--o{ dealer_services : "es ofrecido en"
    dealers ||--o{ availability_slots : "ofrece bloques"
    services ||--o{ availability_slots : "opcionalmente especializa"
    availability_slots ||--o{ slot_holds : "apartado temporal"
    dealers ||--o{ slot_holds : "pertenece a"
    services ||--o{ slot_holds : "para servicio"
    service_requests ||--o{ slot_holds : "puede asociar"
    availability_slots ||--o{ appointments : "reserva"
    service_requests ||--o{ appointments : "genera"
    slot_holds ||--o| appointments : "se convierte en"
    dealers ||--o{ appointments : "atiende en"
    services ||--o{ appointments : "ejecuta"

    dealers {
        uuid id PK
        text code UK
        text name
        text state
        text city
        text address
        text postal_code
        text phone
        text email
        text timezone
        boolean is_active
    }

    services {
        uuid id PK
        text code UK
        text name
        text service_category
        integer default_duration_minutes
        boolean requires_parts_check
        boolean is_active
    }

    dealer_services {
        uuid id PK
        uuid dealer_id FK
        uuid service_id FK
        boolean is_active
        integer max_concurrent_capacity
        integer duration_minutes_override
    }

    dealer_calendar_exceptions {
        uuid id PK
        uuid dealer_id FK
        date exception_date
        boolean is_closed
        time opens_at
        time closes_at
        text reason
    }

    availability_slots {
        uuid id PK
        uuid dealer_id FK
        text service_type
        uuid service_id FK
        timestamptz starts_at
        timestamptz ends_at
        integer capacity
        integer reserved_count
        integer held_count
        boolean is_active
    }

    slot_holds {
        uuid id PK
        uuid slot_id FK
        uuid dealer_id FK
        uuid service_id FK
        uuid request_id FK
        text channel
        text hold_token UK
        text status
        timestamptz expires_at
    }

    appointments {
        uuid id PK
        uuid request_id FK
        uuid slot_id FK
        uuid dealer_id FK
        uuid service_id FK
        uuid hold_id FK
        text status
        text confirmation_code UK
    }
```

## 3. Entidades nuevas y extensiones (compatibles con `001`–`004`)

### 3.1 `public.dealers` (extensión aditiva)
Se agregaron columnas opcionales de ubicación y contacto sintético: `address`, `postal_code`, `phone`, `email`.

### 3.2 `public.services`
Catálogo maestro de servicios de posventa (`preventive` / `corrective`), con `code` único, `default_duration_minutes`, `requires_parts_check` y `is_active`.

### 3.3 `public.dealer_services`
Relación muchos-a-muchos entre `dealers` y `services`. Permite:
- Habilitar o deshabilitar servicios por sucursal (`is_active`).
- Configurar capacidad concurrente base (`max_concurrent_capacity`) y duración específica (`duration_minutes_override`).
- Restricción `uq_dealer_services_dealer_service` sobre `(dealer_id, service_id)`.

### 3.4 `public.dealer_calendar_exceptions`
Representa días inhábiles, cierres por inventario o horarios especiales por fecha (`exception_date`) y sucursal (`dealer_id`).
- `uq_dealer_calendar_exception` sobre `(dealer_id, exception_date)`.
- `dealer_exception_hours_range`: si `is_closed = true`, `opens_at` y `closes_at` son nulos; si `is_closed = false`, `closes_at > opens_at`.

### 3.5 `public.availability_slots` (extensión aditiva)
- `service_id` (opcional, FK a `public.services(id)`): conserva compatibilidad con los slots existentes por `service_type` (`preventive`/`corrective`).
- `held_count` (`integer not null default 0`): número de apartados temporales activos.
- `chk_availability_slots_capacity_total`: garantiza `(reserved_count + held_count) <= capacity` en base de datos.
- Índice único compuesto `(id, dealer_id)` (`uq_availability_slots_id_dealer`) usado por llaves foráneas compuestas.

### 3.6 `public.slot_holds`
Apartados temporales de horario con TTL configurable (`expires_at`), canal (`web`, `telegram`, `api`), `hold_token` único e idempotente, y ciclo de vida controlado (`active`, `converted`, `released`, `expired`).
- `fk_slot_holds_slot_dealer`: FK compuesta `(slot_id, dealer_id)` hacia `availability_slots(id, dealer_id)` para impedir que un hold pertenezca a una sucursal distinta a la del slot.
- `uq_slot_holds_one_active_per_request`: índice único parcial que impide más de un hold activo por `request_id`.

### 3.7 `public.appointments` (extensión aditiva)
- Columnas opcionales `dealer_id`, `service_id`, `hold_id` con FK compuesta `fk_appointments_slot_dealer` sobre `(slot_id, dealer_id)`.
- `uq_appointments_one_active_per_request` (existente): impide dos citas `confirmed` para una misma solicitud.
- `uq_appointments_one_per_hold`: impide que un mismo `hold_id` genere más de una cita `confirmed`.

### 3.8 Vista `public.v_branch_availability`
Vista unificada (`security_invoker = true`) que calcula en tiempo real:
- Horario local de la sucursal (`local_date`, `local_starts_at`, `local_ends_at`).
- `available_capacity = greatest(0, capacity - reserved_count - held_count)`.
- `is_bookable`: `true` únicamente si la sucursal, el horario y el servicio están activos, no existe excepción de cierre para esa fecha local y `available_capacity > 0`.

## 4. Funciones transaccionales y prevención de conflictos

Para evitar condiciones de carrera entre canales concurrentes, las escrituras críticas operan mediante funciones `SECURITY DEFINER` (`SET search_path = ''`) con bloqueo pesimista `SELECT ... FOR UPDATE` sobre `availability_slots`:

- `public.create_slot_hold(...)`: expira holds vencidos del slot, valida sucursal/slot/excepción/servicio, verifica `(reserved_count + held_count) < capacity`, incrementa `held_count` e inserta en `slot_holds` (idempotente por `hold_token`).
- `public.release_slot_hold(p_hold_token)`: libera un hold activo y decrementa `held_count`.
- `public.expire_stale_slot_holds()`: limpia holds expirados de forma masiva y restaura `held_count`.
- `public.confirm_appointment_from_slot(...)`: valida consistencia entre solicitud y horario, convierte el hold (si aplica) o valida capacidad directa, actualiza `reserved_count` / `held_count`, crea la cita en `appointments` y marca `service_requests.status = 'confirmed'`.

## 5. Seguridad, RLS y privilegios mínimos

- RLS activado en todas las tablas nuevas (`services`, `dealer_services`, `dealer_calendar_exceptions`, `slot_holds`).
- `anon` no tiene acceso `SELECT`/`INSERT`/`UPDATE`/`DELETE` sobre las tablas nuevas ni sobre `v_branch_availability`, ni `EXECUTE` sobre las funciones transaccionales.
- `authenticated` (asesores) solo tiene `SELECT` filtrado por `current_advisor_dealer_id()` (y `services` activos).
- Las funciones de mutación (`create_slot_hold`, `release_slot_hold`, `expire_stale_slot_holds`, `confirm_appointment_from_slot`) tienen `EXECUTE` concedido exclusivamente a `service_role` (para ser invocadas desde la futura API REST o backend controlado).

## 6. Consumo previsto por la futura API REST (`/api/v1/`)

La futura capa FastAPI (fuera del alcance de esta tarea) consumirá este modelo con `service_role` o JWT de servicio bajo endpoints versionados:

| Endpoint futuro | Fuente en Supabase | Propósito |
|---|---|---|
| `GET /api/v1/branches` | `public.dealers` | Listar sucursales activas (`is_active = true`), ubicación y contacto. |
| `GET /api/v1/branches/{dealer_code}/services` | `public.dealer_services` + `public.services` | Consultar servicios habilitados, duración y requisitos de refacciones por sucursal. |
| `GET /api/v1/branches/{dealer_code}/availability` | `public.v_branch_availability` | Consultar bloques disponibles por fecha, `service_type` o `service_id`, respetando excepciones de calendario y holds activos. |
| `POST /api/v1/availability/holds` | `public.create_slot_hold(...)` | Crear un apartado temporal idempotente (`hold_token`) antes de confirmar. |
| `DELETE /api/v1/availability/holds/{hold_token}` | `public.release_slot_hold(...)` | Liberar un apartado temporal si el usuario cancela o cambia de horario. |
| `POST /api/v1/appointments` | `public.confirm_appointment_from_slot(...)` | Confirmar cita de forma atómica consumiendo el hold o validando capacidad residual. |

De este modo, el portal web, el bot de Telegram y cualquier consumidor futuro invocan los mismos endpoints `/api/v1/`, respaldados por restricciones e invariantes únicos en PostgreSQL.
