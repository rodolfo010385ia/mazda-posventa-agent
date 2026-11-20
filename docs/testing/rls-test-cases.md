# Casos de prueba — RLS y permisos Supabase

> Alcance: pruebas iniciales de lectura y permisos SQL del prototipo académico. Los resultados de ejecución están en [rls-test-results.md](./rls-test-results.md). No confundir estas pruebas con la matriz funcional V1 → V2 exigida para el agente n8n/Gemini.

## Convenciones

- **Aprobado:** el resultado observado coincide con el esperado.
- **Fallido:** el resultado no coincide.
- **Pendiente:** todavía no se ejecutó.
- **Bloqueado:** no puede ejecutarse por una dependencia pendiente.

Entorno: Supabase `mazda-posventa`, datos sintéticos. Identidades de prueba: asesores activos `SYN-064` (`asesor.demo@example.com`) y `SYN-065` (`asesor.demo2@example.com`). Las pruebas con claims simuladas en SQL Editor corresponden al entorno remoto inicial; las pruebas de sesiones reales Auth se ejecutaron desde el HTML local contra el proyecto remoto (migraciones 001–003), y la suite `pgTAP` (`SEC-PGTAP-001`) se ejecutó en Supabase local con las migraciones 001–004.

## Matriz de casos

| ID | Objetivo | Precondición | Resultado esperado | Resultado registrado |
|---|---|---|---|---|
| SEC-RLS-001 | Evitar lectura anónima de concesionarias | RLS activa; rol anon con `GRANT SELECT` en `dealers` | 0 filas visibles | 0; aprobado (`fig-05` y HTML local) |
| SEC-RLS-002 | Limitar perfiles al propio asesor | Claim sub del asesor demo | 1 perfil visible | 1; aprobado (`fig-06`) |
| SEC-RLS-003 | Aislar concesionarias por asesor | Asesor asignado a SYN-064 | Solo SYN-064; otras = 0 | SYN-064; otras = 0; aprobado (`fig-06`) |
| SEC-RLS-004 | Limitar horarios y espacios | Asesor asignado a SYN-064 | Solo filas de su concesionaria | 7 horarios y 200 espacios; aprobado (`fig-06`) |
| SEC-PERM-001 | Verificar permisos SELECT | GRANT configurados | SELECT en 10 tablas para authenticated; error_logs sin SELECT | Coincide; aprobado (`fig-07`) |
| SEC-PERM-002 | Bloquear escrituras directas | Rol authenticated | Sin INSERT/UPDATE/DELETE en tablas críticas | Los tres permisos false en 6 tablas; aprobado (`fig-08`) |
| SEC-AUTH-001 | Probar sesión real Supabase Auth | Cliente HTML local con sesión real (`asesor.demo@example.com`) | JWT real permite solo filas de SYN-064 y bloquea `error_logs` | Aislamiento completo aprobado; `error_logs` rechazado con `403` / `42501`; aprobado (`fig-10`) |
| SEC-RLS-005 | Aislamiento entre dos concesionarias | Dos sesiones reales independientes (`SYN-064` y `SYN-065`) | Cada asesor ve solo su dealer y ambos reciben rechazo en `error_logs` | `SYN-064` y `SYN-065` aislados en las 6 tablas consultadas; `error_logs` `403` / `42501` en ambos; aprobado (`fig-10`) |
| SEC-PGTAP-001 | Suite automatizada local de aislamiento RLS y privilegios mínimos | Base local con `npx supabase db reset` (migraciones 001–004 + seed) | 48/48 aserciones aprobadas en transacción con `ROLLBACK` | 48/48 aprobadas en local (`npx supabase test db`); migración 004 pendiente en remoto |
| SEC-PERM-003 | Denegación de escritura vía API remota | Sesión real authenticated contra API remota | INSERT/UPDATE/DELETE rechazados sin mutación remota | Pendiente (el HTML local mantiene `INSERT`/`UPDATE`/`DELETE` deshabilitados) |

## Procedimientos reproducibles

### SEC-RLS-001 — Usuario anónimo

Ejecutar en SQL Editor:

```sql
begin;
set local role anon;

select count(*) as dealers_visibles
from public.dealers;

rollback;
```

Esperado: `dealers_visibles = 0`.

### SEC-RLS-002 a SEC-RLS-004 — Asesor con claims simuladas

Sustituir el UUID solo si cambia el usuario de prueba. Ejecutar en SQL Editor:

```sql
begin;
set local role authenticated;

select set_config(
  'request.jwt.claim.sub',
  '70e609ce-69e1-41cc-bf7c-7023e6da6e7d',
  true
);
select set_config(
  'request.jwt.claims',
  '{"sub":"70e609ce-69e1-41cc-bf7c-7023e6da6e7d","role":"authenticated"}',
  true
);

select count(*) as perfiles_visibles
from public.advisor_profiles;

select code
from public.dealers;

select count(*) as otras_concesionarias_visibles
from public.dealers
where code <> 'SYN-064';

select count(*) as horarios_visibles
from public.dealer_business_hours;

select count(*) as espacios_disponibles_visibles
from public.availability_slots;

rollback;
```

Esperado: 1 perfil, dealer SYN-064, cero otras concesionarias, y horarios/espacios de ese dealer.

### SEC-PERM-001 — Permisos SELECT

```sql
select
  table_name,
  has_table_privilege('anon', 'public.' || table_name, 'SELECT') as anon_can_select,
  has_table_privilege('authenticated', 'public.' || table_name, 'SELECT') as authenticated_can_select
from information_schema.tables
where table_schema = 'public'
  and table_type = 'BASE TABLE'
order by table_name;
```

Esperado: `authenticated_can_select = true` en las diez tablas definidas en `docs/03-seguridad-supabase.md`; `error_logs = false`. El permiso SQL de anon sobre dealers puede ser true, pero RLS debe filtrar filas.

### SEC-PERM-002 — Permisos de escritura

```sql
select
  table_name,
  has_table_privilege('authenticated', 'public.' || table_name, 'INSERT') as can_insert,
  has_table_privilege('authenticated', 'public.' || table_name, 'UPDATE') as can_update,
  has_table_privilege('authenticated', 'public.' || table_name, 'DELETE') as can_delete
from information_schema.tables
where table_schema = 'public'
  and table_name in (
    'service_requests',
    'appointments',
    'approval_events',
    'availability_slots',
    'customers',
    'vehicles'
  )
order by table_name;
```

Esperado: los tres permisos false en las seis tablas.

## Criterio de cierre

`SEC-AUTH-001`, `SEC-RLS-005` (sesiones reales desde HTML local) y `SEC-PGTAP-001` (`48/48` en local) ya fueron ejecutados y aprobados. Para cerrar completamente la fase de seguridad y persistencia siguen pendientes: aplicar y verificar la migración `004` en Supabase remoto, validar `SEC-PERM-003` (denegación de escritura vía API remota), e incorporar casos de concurrencia, idempotencia, transiciones válidas/inválidas, operaciones transaccionales de reservas y autorización humana.
