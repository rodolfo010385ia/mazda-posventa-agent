# Resultados de pruebas — RLS y permisos Supabase

## Datos de ejecución

- Proyecto: `mazda-posventa` (ref `kvhhrtvvtsiczdikdyqw`).
- Uso acordado: desarrollo/pruebas académicas con datos sintéticos.
- Fecha de actualización: 2026-11-20.
- Usuario de prueba: `Asesor Demo Querétaro`, rol `advisor`, activo, dealer `SYN-064`.
- UUID de Auth de prueba: `70e609ce-69e1-41cc-bf7c-7023e6da6e7d`.
- Procedimientos: SQL Editor de Supabase; para las pruebas del asesor se simularon el rol y las claims JWT dentro de una transacción.

## Resumen

| ID | Resultado observado | Estado |
|---|---|---|
| SEC-RLS-001 | Usuario anon: 0 dealers visibles | Aprobado |
| SEC-RLS-002 | Asesor: 1 perfil visible | Aprobado |
| SEC-RLS-003 | Asesor: solo SYN-064; 0 otros dealers | Aprobado |
| SEC-RLS-004 | Asesor: 7 horarios y 200 espacios | Aprobado |
| SEC-PERM-001 | SELECT authenticated true en 10 tablas; error_logs false | Aprobado |
| SEC-PERM-002 | INSERT/UPDATE/DELETE false en 6 tablas críticas | Aprobado |
| SEC-AUTH-001 | Sesión real Auth para asesor SYN-064 desde HTML local; aislamiento y bloqueo error_logs | Aprobado |
| SEC-RLS-005 | Aislamiento con dos sesiones reales: SYN-064 y SYN-065 | Aprobado |
| SEC-PGTAP-001 | Suite automatizada local pgTAP, migraciones 001–004 | 48/48 aprobadas |
| SEC-PERM-003 | Denegación de escrituras en pgTAP local con rollback (errores 42501 por privilegio SQL) | Aprobado localmente; no probado mediante API remota |



## Incidencias y resolución

1. **Columna incorrecta en consulta de perfil.** La consulta inicial usó `dealers.dealer_code`; el esquema real utiliza `dealers.code`. Se inspeccionó `information_schema.columns` y se corrigió la consulta. No se modificó el esquema.
2. **Prueba anónima detenida por permiso SQL.** Inicialmente el rol anon no tenía SELECT en la mayoría de las tablas; la consulta combinada se detuvo al consultar `dealers` por falta de permiso. Se inspeccionaron permisos con `has_table_privilege`. La tabla `dealers` ya tenía SELECT para anon, por lo que se probó RLS específicamente y devolvió cero filas.
3. **Permisos de lectura para authenticated.** Se concedió SELECT al rol authenticated en diez tablas con políticas de lectura. `error_logs` quedó sin permiso. Los GRANT se ejecutaron inicialmente desde SQL Editor y se versionan ahora en la migración 003 para reproducibilidad.
4. **Validación de identidad.** Se confirmó que el usuario demo está activo y asignado a SYN-064.

## Interpretación

Los resultados demuestran que las políticas filtran la lectura anónima de `dealers` y aíslan las lecturas simuladas del asesor a su concesionaria. Los permisos SQL de escritura también están ausentes en las seis tablas críticas consultadas.

Las sesiones reales verificaron el aislamiento de lectura en las seis tablas consultadas por el HTML y el rechazo de `error_logs`; no cubren las cinco tablas restantes mediante cliente real. La suite pgTAP local pasó 48/48 aserciones y comprueba privilegios/aislamiento dentro de transacciones con rollback. La denegación de escrituras se probó localmente por privilegios SQL (`42501`), no mediante API remota. No se han probado reservas concurrentes, idempotencia ni transiciones de estado, porque las operaciones de negocio todavía no están implementadas.

## Evidencias visuales

Las capturas reales de solo lectura se encuentran en `evidence/supabase/`:

| Figura | Archivo en `evidence/supabase/` | Prueba o configuración relacionada | Estado |
|---|---|---|---|
| Figura 01 | `fig-01-project-status.png` | Estado general del proyecto `mazda-posventa` (`Healthy`, `us-east-2`, última migración `advisor_read_policies`) | Disponible |
| Figura 02 | `fig-02-database-tables.png` | Tablas creadas en `public` y estructura inicial con datos sintéticos | Disponible |
| Figura 03 | `fig-03-rls-policies.png` | Políticas RLS configuradas para `authenticated` en `public` | Disponible |
| Figura 04 | `fig-04-advisor-function.png` | Función `public.current_advisor_dealer_id()` (`uuid`, `Security Definer`) | Disponible |
| Figura 05 | `fig-05-anon-access-test.png` | `SEC-RLS-001`: restricción de lectura del rol `anon` (`0` dealers visibles) | Disponible |
| Figura 06 | `fig-06-advisor-isolation-test.png` | `SEC-RLS-002` a `SEC-RLS-004` (con claims simuladas, no sesión real): `1` perfil, solo `SYN-064`, `0` otros dealers, `7` horarios, `200` espacios | Disponible |
| Figura 07 | `fig-07-authenticated-select-grants.png` | `SEC-PERM-001`: permisos `SELECT` para `authenticated` y `error_logs` en `false` | Disponible |
| Figura 08 | `fig-08-write-permissions-test.png` | `SEC-PERM-002`: `INSERT`, `UPDATE` y `DELETE` en `false` para 6 tablas críticas | Disponible |
| Figura 09 | `fig-09-migration-003-applied.png` | Migraciones `001`, `002` y `003` (`20261119000100`, `20261119000200`, `20261119000300`) aplicadas y sincronizadas en local y remoto | Disponible |
| Figura 10 | `fig-10-auth-real-session-isolation.png` | Sesiones reales Supabase Auth y aislamiento de lectura entre SYN-064 y SYN-065; `error_logs` rechazado en ambas (`SEC-AUTH-001`, `SEC-RLS-005`) | Disponible |

Nota: `SEC-RLS-002` a `SEC-RLS-004` son pruebas SQL con claims simuladas; `SEC-AUTH-001` y `SEC-RLS-005` son pruebas independientes con sesiones reales de Auth desde el HTML local. `SEC-PGTAP-001` y `SEC-PERM-003` se ejecutaron en Supabase local tras `db reset`; no demuestran que la migración 004 esté aplicada en el proyecto remoto. Las capturas no exponen contraseñas, tokens, API keys ni claves privilegiadas.

## Próximas acciones

1. Aplicar y verificar la migración 004 en Supabase remoto, después de revisar el dry-run.
2. Diseñar una prueba segura de denegación de escritura vía API remota si la rúbrica requiere esa evidencia; no habilitar escrituras en el HTML actual.
3. Implementar y probar operaciones transaccionales, idempotencia y protección contra sobre-reserva cuando inicie el workflow de negocio.
