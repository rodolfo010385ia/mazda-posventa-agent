# Modelo de datos propuesto — Supabase

> Estado: migraciones `001`–`003` aplicadas en Supabase remoto y seed sintético cargado; migración `004` (`20261120000400_minimum_table_privileges.sql`) aplicada y probada únicamente en Supabase local (`48/48` pruebas `pgTAP`). El aislamiento de lectura con dos sesiones reales de Supabase Auth (`SYN-064` y `SYN-065`) y el bloqueo de `error_logs` están verificados desde HTML local. Siguen pendientes la aplicación remota de la migración `004`, las pruebas de escritura vía API remota y las operaciones transaccionales de negocio y reservas. El proyecto usa exclusivamente datos sintéticos.

## 1. Objetivo y criterios

El modelo debe soportar consulta de mantenimiento preventivo, captura de prediagnóstico orientativo, solicitudes de servicio, agenda simulada, revisión/autorización del asesor y trazabilidad.

Criterios:
- PostgreSQL administrado por Supabase; claves primarias UUID.
- Fechas almacenadas como `timestamptz` en UTC; la interfaz presenta la zona horaria del distribuidor.
- Códigos técnicos y estados en inglés; etiquetas visibles en español.
- Datos de cliente/vehículo separados de solicitudes para evitar duplicación.
- Gemini propone clasificación y extracción; n8n valida y persiste. Gemini nunca escribe tablas ni cambia estados.
- Las operaciones privilegiadas pasan por n8n/servidor. Nunca exponer `service_role` en HTML, JavaScript o Git.
- Las acciones del asesor deben derivarse de la identidad autenticada de Supabase Auth, no de un ID libre enviado por el navegador.

## 2. Entidades y responsabilidad

| Tabla | Propósito | Datos principales |
|---|---|---|
| `dealers` | Concesionarias ficticias para pruebas | nombre, ubicación, zona horaria, activo |
| `advisor_profiles` | Perfil/rol interno vinculado a Auth | `user_id`, distribuidor, rol, activo |
| `customers` | Contacto ficticio del cliente | nombre, correo, teléfono, preferencias y consentimientos mínimos |
| `vehicles` | Vehículos ficticios | cliente, modelo, año, placa/VIN sintéticos, kilometraje |
| `maintenance_catalog` | Paquetes preventivos | distribuidor, modelo/año, intervalos, actividades, precio, fuente y vigencia |
| `service_requests` | Registro principal de cada solicitud | folio, cliente, vehículo, tipo, estado, síntomas, clasificación IA, prioridad |
| `dealer_business_hours` | Horario semanal recurrente por concesionaria ficticia | día de semana, apertura, cierre, zona horaria, vigencia |
| `availability_slots` | Horarios ficticios ofrecidos | distribuidor, inicio/fin, capacidad y disponibilidad |
| `appointments` | Reserva/resultado de agendamiento | solicitud, horario, estado, folio de cita |
| `approval_events` | Historial append-only de acciones humanas | solicitud, asesor, acción, estado anterior/nuevo, observaciones |
| `error_logs` | Registro técnico de fallas | componente, código, request_id, mensaje saneado, fecha |

## 3. Relaciones

- Un distribuidor tiene muchos perfiles de asesores, registros de catálogo y horarios.
- Un cliente puede tener varios vehículos y solicitudes.
- Un vehículo puede aparecer en varias solicitudes a lo largo del tiempo.
- Una solicitud pertenece a un cliente, un vehículo y un distribuidor.
- Una solicitud puede tener cero o una cita activa en el prototipo; el historial de acciones se conserva en `approval_events`.
- Una cita referencia un horario simulado. La confirmación debe revalidar que el horario siga disponible.
- Una solicitud puede tener muchos eventos de aprobación/revisión, cada uno asociado al asesor autenticado cuando la acción sea humana.

## 4. Campos recomendados

### `dealers`
- `id uuid primary key`
- `code text unique not null`
- `name text not null`
- `state text`, `city text`
- `timezone text not null default 'America/Mexico_City'`
- `is_active boolean not null default true`
- `created_at timestamptz not null default now()`

### `dealer_business_hours`
- `id uuid primary key`
- `dealer_id uuid not null references dealers(id)`
- `weekday smallint not null check (weekday between 0 and 6)` — domingo = 0.
- `opens_at time`, `closes_at time`
- `is_closed boolean not null default false`
- `valid_from date not null`, `valid_until date`
- Restricción: si no está cerrado, `closes_at > opens_at`; unicidad por concesionaria, día y vigencia.

Esta tabla representa el horario semanal de operación. Los espacios concretos consultables por el chatbot se generan en `availability_slots`, usando la zona horaria de cada concesionaria y una ventana móvil de 14 días. Los domingos se mantienen cerrados en el conjunto inicial. El prototipo usa bloques de una hora y capacidad inicial de una unidad por bloque; son parámetros de simulación, no tiempos oficiales de taller.

### `advisor_profiles`
- `user_id uuid primary key references auth.users(id)`
- `dealer_id uuid references dealers(id)`
- `role text not null check (role in ('advisor','admin'))`
- `display_name text not null`
- `is_active boolean not null default true`
- `created_at timestamptz not null default now()`

El alta de usuarios será administrativa; el cliente no podrá asignarse a sí mismo el rol. Para el alcance académico, el rol mínimo operativo es `advisor`; `admin` queda reservado para configuración.

### `customers`
- `id uuid primary key`
- `first_name text not null`, `last_name text`
- `email text`, `phone text`
- `preferred_contact_channel text check (...)`
- `marketing_opt_in boolean not null default false`
- `privacy_notice_accepted_at timestamptz`
- `terms_accepted_at timestamptz`
- `created_at timestamptz not null default now()`

No recopilar preferencias de marketing como condición para gestionar una cita. En el prototipo, usar exclusivamente datos ficticios.

### `vehicles`
- `id uuid primary key`
- `customer_id uuid not null references customers(id)`
- `make text not null default 'Mazda'`
- `model text not null`, `model_year smallint not null`
- `plate_demo text`, `vin_demo text`
- `odometer_km integer check (odometer_km >= 0)`
- `created_at timestamptz not null default now()`

Los valores de placa y VIN serán claramente ficticios. No se usarán identificadores reales.

### `maintenance_catalog`
- `id uuid primary key`
- `dealer_id uuid references dealers(id)`
- `model text not null`, `model_year_from smallint`, `model_year_to smallint`
- `service_code text not null`, `service_name text not null`
- `interval_km integer`, `interval_months integer`
- `included_activities jsonb not null default '[]'`
- `displayed_price numeric(12,2)`, `currency char(3) not null default 'MXN'`
- `source_url text`, `source_checked_at timestamptz`, `valid_until date`
- `is_active boolean not null default true`
- `created_at timestamptz not null default now()`

No inferir precios ni intervalos faltantes. Una coincidencia debe indicar si es exacta, aproximada o requiere confirmación del distribuidor.

### `service_requests`
- `id uuid primary key`, `request_number text unique not null`
- `customer_id uuid not null references customers(id)`
- `vehicle_id uuid not null references vehicles(id)`
- `dealer_id uuid not null references dealers(id)`
- `service_type text not null check (service_type in ('preventive','corrective'))`
- `status text not null check (status in ('draft','pending_parts_verification','parts_unavailable','pending_approval','confirmed','rejected','cancelled','completed'))`
- `channel text not null check (channel in ('web','telegram'))`
- `customer_description text`
- `symptom_data jsonb not null default '{}'`
- `ai_triage jsonb not null default '{}'` — clasificación orientativa, preguntas y prioridad; no diagnóstico definitivo.
- `is_safety_critical boolean not null default false`
- `maintenance_catalog_id uuid references maintenance_catalog(id)`
- `preferred_slot_start timestamptz`, `preferred_slot_end timestamptz`
- `idempotency_key text unique`
- `created_at timestamptz not null default now()`, `updated_at timestamptz not null default now()`

El campo `status` solo podrá cambiar mediante operaciones de backend que validen la transición permitida. No permitir escrituras directas desde el cliente web.

### `availability_slots`
- `id uuid primary key`
- `dealer_id uuid not null references dealers(id)`
- `service_type text not null`
- `starts_at timestamptz not null`, `ends_at timestamptz not null`
- `capacity integer not null default 1 check (capacity > 0)`
- `reserved_count integer not null default 0 check (reserved_count >= 0)`
- `is_active boolean not null default true`
- `created_at timestamptz not null default now()`
- Restricción: `ends_at > starts_at`.

La disponibilidad se considera válida solo después de verificar capacidad al momento de confirmar; no basta con una consulta anterior.

### `appointments`
- `id uuid primary key`
- `request_id uuid not null references service_requests(id)`
- `slot_id uuid not null references availability_slots(id)`
- `status text not null check (status in ('confirmed','cancelled','completed'))`
- `confirmation_code text unique not null`
- `confirmed_at timestamptz`, `cancelled_at timestamptz`
- `created_at timestamptz not null default now()`

Aplicar unicidad/controles transaccionales para impedir dos citas activas para una misma solicitud y sobre-reserva de un horario. La confirmación y el incremento de `reserved_count` deben ocurrir en una única operación transaccional del servidor.

### `approval_events`
- `id uuid primary key`
- `request_id uuid not null references service_requests(id)`
- `actor_user_id uuid references auth.users(id)`
- `actor_type text not null check (actor_type in ('advisor','system'))`
- `action text not null check (action in ('parts_available','parts_unavailable','parts_later_available','authorize','reject','cancel','complete','preventive_auto_confirm'))`
- `previous_status text`, `new_status text not null`
- `observations text`
- `metadata jsonb not null default '{}'`
- `created_at timestamptz not null default now()`

El historial será de solo inserción para roles de aplicación: no se permitirá editar ni borrar eventos desde la interfaz. Para acciones humanas, `actor_user_id` se obtendrá de la sesión verificada. Observaciones obligatorias para `parts_unavailable` y `reject`.

### `error_logs`
- `id uuid primary key`
- `request_id uuid` (referencia lógica a la solicitud, puede ser nulo)
- `correlation_id text`
- `component text not null`, `error_code text`
- `message_sanitized text not null`
- `retryable boolean not null default false`
- `created_at timestamptz not null default now()`

No registrar tokens, claves, contraseñas, prompts con información sensible ni datos personales innecesarios.

## 5. Matriz de estados y eventos

| Estado actual | Acción válida | Estado resultante | Actor |
|---|---|---|---|
| `draft` | Confirmar preventivo con validaciones completas y horario disponible | `confirmed` | system/n8n |
| `draft` | Registrar solicitud correctiva | `pending_parts_verification` | system/n8n |
| `pending_parts_verification` | Refacciones disponibles | `pending_approval` | advisor |
| `pending_parts_verification` | Refacciones no disponibles + observación | `parts_unavailable` | advisor |
| `parts_unavailable` | Refacciones disponibles posteriormente | `pending_approval` | advisor |
| `pending_approval` | Autorizar + revalidar horario y capacidad | `confirmed` | advisor + backend |
| `pending_approval` | Rechazar + observación | `rejected` | advisor |
| Estados activos | Cancelación autorizada | `cancelled` | actor autorizado |
| `confirmed` | Registrar servicio concluido | `completed` | advisor |

La alerta de seguridad es una condición paralela de prioridad y escalamiento; no debe desaparecer por una transición de estado ni por la aprobación de refacciones.

## 6. Seguridad y RLS: política objetivo

1. Activar RLS en todas las tablas expuestas por la API de Supabase.
2. `anon`: sin acceso de lectura/escritura a tablas internas.
3. `authenticated`: acceso de asesor limitado a registros de su distribuidor y a las operaciones permitidas por su rol. No otorgar actualización libre de `service_requests.status`.
4. `advisor_profiles`: cada asesor puede leer su propio perfil; solo un administrador/proceso administrativo puede asignar roles y distribuidor.
5. `approval_events`: el asesor puede consultar eventos de solicitudes de su distribuidor; inserción validada por backend; sin update/delete.
6. `maintenance_catalog` y horarios: exponer solo las consultas necesarias mediante endpoints controlados; evitar publicar datos administrativos.
7. Operaciones de transición, reserva de horario y auditoría: función SQL/RPC o API backend transaccional; validar sesión/rol, estado actual, reglas y concurrencia.
8. `service_role`: únicamente en secretos/credenciales de n8n o backend; nunca en navegador, repositorio, capturas o exportaciones.

**Estado comprobado:**
- **Supabase remoto (migraciones `001`–`003`):** RLS activado en las 11 tablas, 10 políticas `SELECT` para `authenticated` y `error_logs` sin política de lectura. El aislamiento de lectura entre dos sesiones reales de Supabase Auth (`SYN-064` y `SYN-065`) y el rechazo a `error_logs` (`403` / `42501`) fueron verificados desde el HTML local.
- **Supabase local (migraciones `001`–`004`):** la migración `004` (`20261120000400_minimum_table_privileges.sql`) revoca privilegios amplios y fija permisos mínimos en las 11 tablas; la suite `pgTAP` local aprobó `48/48` aserciones.
- **Pendiente:** aplicar y verificar la migración `004` en Supabase remoto, validar denegación de escrituras mediante API remota e implementar/probar las operaciones transaccionales de negocio y reservas. Antes de usar datos reales se requiere revisión de seguridad y privacidad; el prototipo solo utilizará datos sintéticos.

## 7. Índices y restricciones recomendadas

- Índices en `service_requests(status, created_at)`, `service_requests(dealer_id, status)`, `service_requests(customer_id)`.
- Índices en `vehicles(customer_id)`, `maintenance_catalog(dealer_id, model, model_year_from, model_year_to)`.
- Índices en `availability_slots(dealer_id, starts_at)`, `dealer_business_hours(dealer_id, weekday)`, `approval_events(request_id, created_at)`.
- `CHECK` para kilometraje no negativo, año razonable, rangos horarios y enumeraciones.
- Restricciones únicas para folio, clave de idempotencia, código de cita y código de distribuidor.
- Transacciones para reserva y confirmación; evitar sobre-reservas ante solicitudes concurrentes.

## 8. Datos sintéticos de concesionarias y horarios

El conjunto inicial deberá incluir **al menos 3 concesionarias ficticias por cada una de las 32 entidades federativas (mínimo 96 registros)**. Cada registro tendrá identificador/código sintético, nombre inequívocamente ficticio, entidad, ciudad y zona horaria. No se usarán nombres, domicilios, teléfonos ni ubicaciones que aparenten corresponder a sucursales reales de Mazda.

Reglas iniciales de horario simulado (uniformes para facilitar pruebas):
- Lunes a viernes: 09:00–18:00, bloques de una hora.
- Sábado: 09:00–14:00, bloques de una hora.
- Domingo: cerrado.
- Zona horaria local asignada a cada entidad/concesionaria; los instantes de `availability_slots` se almacenan como `timestamptz`.
- Ventana móvil inicial: próximos 14 días; capacidad 1 por bloque.
- Los espacios se generan como disponibles y se consumen al confirmar una reserva. La disponibilidad debe revalidarse transaccionalmente.

Todos los registros, horarios y espacios se etiquetarán como sintéticos. No representan cobertura nacional, concesionarios reales, horarios oficiales ni disponibilidad efectiva. El dataset se almacenará en un script de carga independiente y reproducible; los registros reales no forman parte del prototipo.

### Datos de demostración adicionales

- Al menos 96 concesionarias ficticias: tres por cada entidad federativa, sin asociación con sucursales reales.
- Horarios semanales sintéticos y espacios disponibles para los próximos 14 días, generados desde la zona horaria local.
- Dos perfiles de asesor de prueba, creados mediante Supabase Auth y vinculados por `advisor_profiles`.
- Clientes y vehículos totalmente ficticios.
- Catálogo inicial reducido, con cada registro marcado con fuente y fecha real de verificación; no cargar precios/intervalos no confirmados.
- Horarios simulados para probar disponibilidad, conflicto, cancelación y reintento.
- Solicitudes que cubran flujo preventivo, correctivo con refacciones disponibles, refacciones no disponibles y alerta crítica.

## 9. Orden de implementación

1. [x] Crear proyecto Supabase de desarrollo y proteger credenciales.
2. [x] Ejecutar la migración versionada `supabase/migrations/20261119000100_initial_schema.sql`; verificar las 11 tablas en `public` y la migración remota registrada.
3. [x] Ejecutar `supabase/seed/02-concesionarias-horarios-sinteticos.sql`; el usuario confirmó registros visibles en `dealers`, `dealer_business_hours` y `availability_slots`.
4. [ ] Verificar conteos exactos, horarios y ventana de slots.
5. [x] Configurar Supabase Auth y perfiles de asesor (dos usuarios sintéticos de prueba vinculados a `SYN-064` y `SYN-065`).
6. [x] Definir y probar políticas RLS de lectura y acceso por rol (`001`–`003` en remoto con sesiones reales; `004` + `pgTAP` `48/48` en local). Pendiente aplicar `004` en remoto y probar escrituras vía API remota.
7. [ ] Implementar operaciones transaccionales de estado y reserva.
8. [ ] Probar acceso por rol, transiciones inválidas, concurrencia e idempotencia.
9. [ ] Conectar n8n mediante credenciales del servidor.
10. [ ] Documentar evidencias reproducibles y no marcar como implementado hasta probarlo.

El proyecto `mazda-posventa` se reserva para desarrollo/pruebas académicas. La versión estable para revisión docente se desplegará posteriormente en un proyecto Supabase separado.

## 10. Decisiones aún por confirmar

- Si el catálogo se limitará a un distribuidor de referencia o si usaremos uno completamente ficticio.
- Campos mínimos obligatorios por intención y política de retención de datos.
- Si la vista del asesor consultará Supabase directamente con RLS o utilizará endpoints backend para todas las operaciones de negocio. La recomendación es lectura limitada con RLS y cambios de estado exclusivamente por backend.
- Definición final de cancelación, expiración de horarios y reintentos.
- Política de acceso administrativo y recuperación de cuentas de asesores.

