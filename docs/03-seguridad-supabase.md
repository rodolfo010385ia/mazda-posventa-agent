# Seguridad y permisos de Supabase

> Estado: migraciones 001–003 aplicadas en el proyecto académico remoto; migración 004 aplicada y probada únicamente en Supabase local (`48/48` pruebas pgTAP). Se aprobaron pruebas RLS con claims simuladas, sesiones reales de dos asesores (`SYN-064` y `SYN-065`) con `error_logs` bloqueado desde HTML local. Siguen pendientes la aplicación remota de la migración 004, las escrituras mediante API remota y las operaciones transaccionales de negocio y reservas.
>
> Entorno: proyecto Supabase `mazda-posventa` (`kvhhrtvvtsiczdikdyqw`). Aunque la CLI lo identifica como `production`, el uso acordado es exclusivamente desarrollo/pruebas académicas con datos sintéticos.

## 1. Objetivo

Limitar la lectura de datos del asesor a su concesionaria y bloquear las escrituras directas desde el cliente. Las reservas, cambios de estado y aprobaciones se implementarán después mediante operaciones de backend/RPC con validaciones transaccionales.

## 2. Migraciones

| Migración | Propósito | Estado remoto |
|---|---|---|
| `20261119000100_initial_schema.sql` | Esquema inicial, 11 tablas, restricciones, índices y RLS activado | Aplicada |
| `20261119000200_advisor_read_policies.sql` | Función de concesionaria del asesor y políticas SELECT por concesionaria | Aplicada |
| `20261119000300_authenticated_read_grants.sql` | Permisos SELECT para el rol authenticated | Aplicada y sincronizada en remoto (evidencia fig-09) |
| `20261120000400_minimum_table_privileges.sql` | Revoca privilegios amplios y establece permisos mínimos para las 11 tablas | Aplicada y probada localmente; **pendiente de aplicar/verificar en remoto** |

Las migraciones 001, 002 y 003 están registradas en Supabase remoto. La migración 004 se aplicó en el entorno local mediante `npx supabase db reset` y forma parte de la suite local; no se ha confirmado su aplicación remota.

## 3. Modelo de acceso

- `anon`: no debe consultar información interna. La prueba ejecutada sobre `dealers` devolvió cero filas. El rol conserva permiso SQL SELECT sobre esa tabla, pero RLS filtra sus filas.
- `authenticated`: tiene permiso SQL SELECT en diez tablas. Las políticas RLS limitan las filas visibles según el perfil activo y la concesionaria asociada.
- `error_logs`: no se concedió SELECT a `authenticated` y no se creó política de lectura para el asesor.
- En remoto (`SEC-PERM-002`) se verificó ausencia de INSERT, UPDATE y DELETE para `authenticated` en seis tablas críticas: `appointments`, `approval_events`, `availability_slots`, `customers`, `service_requests` y `vehicles`. En local (migración 004 + `pgTAP`), la revocación explícita cubre las once tablas para `PUBLIC`, `anon` y `authenticated`; su aplicación remota sigue pendiente.

## 4. Políticas RLS instaladas

La migración 002 crea `public.current_advisor_dealer_id()`, función SQL `STABLE SECURITY DEFINER`, con `search_path` vacío. Obtiene el `dealer_id` desde el perfil activo asociado a `auth.uid()` y con rol `advisor` o `admin`.

Políticas SELECT:

- `advisor_profiles`: solo el propio perfil.
- `dealers`, `dealer_business_hours`, `availability_slots` y `service_requests`: solo registros de la concesionaria del asesor.
- `maintenance_catalog`: catálogo activo global (`dealer_id IS NULL`) o de la concesionaria del asesor.
- `customers` y `vehicles`: solo si están relacionados con solicitudes de la concesionaria del asesor.
- `appointments` y `approval_events`: solo si su solicitud asociada pertenece a la concesionaria del asesor.
- `error_logs`: sin política de lectura para el asesor.

No hay políticas de escritura para el cliente. La función auxiliar revoca ejecución a `public` y `anon`, y la concede a `authenticated`.

## 5. Resultados comprobados

### Usuario anónimo

Consulta ejecutada en SQL Editor dentro de una transacción con `SET LOCAL ROLE anon`:

```sql
select count(*) as dealers_visibles
from public.dealers;
```

Resultado observado: `0`.

### Asesor de prueba

Identidad comprobada mediante consulta administrativa: perfil `Asesor Demo Querétaro`, rol `advisor`, activo, concesionaria `SYN-064`. UUID de usuario de prueba: `70e609ce-69e1-41cc-bf7c-7023e6da6e7d`.

Se simuló el rol `authenticated` y las claims JWT en SQL Editor. Resultado:

- perfiles visibles: 1
- concesionarias visibles: 1
- código visible: `SYN-064`
- otras concesionarias visibles: 0
- horarios visibles: 7
- espacios disponibles visibles: 200

Esta prueba SQL con claims simuladas es distinta de las pruebas posteriores con sesiones reales de Supabase Auth desde la aplicación.

### Sesiones reales de Supabase Auth

Se ejecutó `tests/manual-auth-isolation/index.html` con dos clientes independientes y usuarios de prueba reales de Auth:

- `asesor.demo@example.com`, vinculado a `SYN-064`: solo vio su concesionaria, un perfil, 7 horarios y 200 espacios; `error_logs` fue rechazado con HTTP 403 / código `42501`.
- `asesor.demo2@example.com`, vinculado a `SYN-065`: solo vio su concesionaria, un perfil, 7 horarios y 200 espacios; `error_logs` fue rechazado con HTTP 403 / código `42501`.
- La prueba anónima de `dealers` devolvió cero filas.
- La evidencia de ambas sesiones está en `evidence/supabase/fig-10-auth-real-session-isolation.png`.

### Suite automatizada local

`npx supabase test db` terminó con **48/48 pruebas aprobadas** después de `npx supabase db reset` local, aplicando las migraciones 001–004 y el seed sintético. Las pruebas de escritura se ejecutan en la base local con transacción/rollback y verifican denegación por privilegios SQL (`42501`); no equivalen a una prueba de escritura contra la API remota.

### Permisos SQL

- `authenticated` tiene SELECT en diez tablas; `error_logs` permanece sin SELECT.
- La migración 004 define ausencia de INSERT, UPDATE y DELETE para `anon` y `authenticated` en las once tablas; 48 aserciones locales aprobadas.
- `anon` conserva SELECT SQL solo sobre `dealers`, pero RLS devuelve cero filas.

## 6. Limitaciones y pendientes

- [ ] Aplicar la migración 004 en Supabase remoto y verificarla con `npx supabase migration list --remote` y comprobación de privilegios.
- [ ] Si se requiere evidencia de escritura vía API remota, diseñar una prueba segura que no persista cambios; el HTML de sesiones reales no ejecuta INSERT/UPDATE/DELETE.
- [ ] Probar la matriz funcional de autorización del asesor y las operaciones de negocio cuando estén implementadas.
- [ ] Diseñar funciones RPC/backend para crear solicitudes, reservar horarios y registrar decisiones del asesor.
- [ ] Implementar reserva atómica, idempotencia y protección contra sobre-reserva.
- [ ] Revisar permisos efectivos de funciones y vistas antes de exponer endpoints.

## 7. Evidencias

Las capturas deben guardarse en `evidence/supabase/`, numeradas y sin secretos, tokens, contraseñas ni datos personales. El inventario se mantiene en `evidence/supabase/README.md` y los resultados detallados en `docs/testing/rls-test-results.md`.

## 8. Decisión de seguridad

El navegador no tendrá permisos directos para aprobar, cambiar estados, reservar horarios ni alterar datos. Gemini tampoco decide permisos ni ejecuta acciones arbitrarias. n8n/servidor validará la solicitud y llamará operaciones específicas; la identidad del asesor se verificará en backend. Las credenciales privilegiadas nunca se exponen en HTML, JavaScript ni Git.
