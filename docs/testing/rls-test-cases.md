# Casos de prueba — RLS y permisos Supabase

> Alcance: pruebas iniciales de lectura y permisos SQL del prototipo académico. Los resultados de ejecución están en [rls-test-results.md](./rls-test-results.md). No confundir estas pruebas con la matriz funcional V1 → V2 exigida para el agente n8n/Gemini.

## Convenciones

- **Aprobado:** el resultado observado coincide con el esperado.
- **Fallido:** el resultado no coincide.
- **Pendiente:** todavía no se ejecutó.
- **Bloqueado:** no puede ejecutarse por una dependencia pendiente.

Entorno: Supabase `mazda-posventa`, datos sintéticos. Identidad de prueba: asesor activo `SYN-064`. Las pruebas que simulan claims dentro de SQL Editor no sustituyen pruebas con sesión real de Auth.

## Matriz de casos

| ID | Objetivo | Precondición | Resultado esperado | Resultado registrado |
|---|---|---|---|---|
| SEC-RLS-001 | Evitar lectura anónima de concesionarias | RLS activa; rol anon | 0 filas visibles | 0; aprobado |
| SEC-RLS-002 | Limitar perfiles al propio asesor | Claim sub del asesor demo | 1 perfil visible | 1; aprobado |
| SEC-RLS-003 | Aislar concesionarias por asesor | Asesor asignado a SYN-064 | Solo SYN-064; otras = 0 | SYN-064; otras = 0; aprobado |
| SEC-RLS-004 | Limitar horarios y espacios | Asesor asignado a SYN-064 | Solo filas de su concesionaria | 7 horarios y 200 espacios; aprobado |
| SEC-PERM-001 | Verificar permisos SELECT | GRANT configurados | SELECT en 10 tablas para authenticated; error_logs sin SELECT | Coincide; aprobado |
| SEC-PERM-002 | Bloquear escrituras directas | Rol authenticated | Sin INSERT/UPDATE/DELETE en tablas críticas | Los tres permisos false en 6 tablas; aprobado |
| SEC-AUTH-001 | Probar sesión real Supabase Auth | Cliente de prueba integrado | JWT real permite solo filas de SYN-064 | Pendiente |
| SEC-RLS-005 | Aislamiento entre dos concesionarias | Segundo asesor activo de otro dealer | Cada asesor ve solo su dealer | Pendiente |
| SEC-PERM-003 | Denegación de escritura vía API | Sesión real authenticated | INSERT/UPDATE/DELETE rechazados | Pendiente |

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

No marcar la fase de seguridad como completamente terminada hasta ejecutar SEC-AUTH-001, SEC-RLS-005 y SEC-PERM-003 con sesiones reales de la aplicación. Antes de operaciones de agenda, agregar casos de concurrencia, idempotencia, transiciones válidas/inválidas y autorización humana.
