# Resultados de pruebas — RLS y permisos Supabase

## Datos de ejecución

- Proyecto: `mazda-posventa` (ref `kvhhrtvvtsiczdikdyqw`).
- Uso acordado: desarrollo/pruebas académicas con datos sintéticos.
- Fecha de registro: 2026-11-19.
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
| SEC-AUTH-001 | Sesión real Supabase Auth desde aplicación | Pendiente |
| SEC-RLS-005 | Aislamiento con segundo asesor/dealer | Pendiente |
| SEC-PERM-003 | Escritura denegada mediante API con sesión real | Pendiente |

## Incidencias y resolución

1. **Columna incorrecta en consulta de perfil.** La consulta inicial usó `dealers.dealer_code`; el esquema real utiliza `dealers.code`. Se inspeccionó `information_schema.columns` y se corrigió la consulta. No se modificó el esquema.
2. **Prueba anónima detenida por permiso SQL.** Inicialmente el rol anon no tenía SELECT en la mayoría de las tablas; la consulta combinada se detuvo al consultar `dealers` por falta de permiso. Se inspeccionaron permisos con `has_table_privilege`. La tabla `dealers` ya tenía SELECT para anon, por lo que se probó RLS específicamente y devolvió cero filas.
3. **Permisos de lectura para authenticated.** Se concedió SELECT al rol authenticated en diez tablas con políticas de lectura. `error_logs` quedó sin permiso. Los GRANT se ejecutaron inicialmente desde SQL Editor y se versionan ahora en la migración 003 para reproducibilidad.
4. **Validación de identidad.** Se confirmó que el usuario demo está activo y asignado a SYN-064.

## Interpretación

Los resultados demuestran que las políticas filtran la lectura anónima de `dealers` y aíslan las lecturas simuladas del asesor a su concesionaria. Los permisos SQL de escritura también están ausentes en las seis tablas críticas consultadas.

No se afirma todavía que toda la superficie de la API esté validada: falta probar sesiones reales de Auth, un segundo distribuidor y denegaciones de escritura desde la API. Tampoco se han probado aún reservas concurrentes, idempotencia ni transiciones de estado, porque las operaciones de escritura no están implementadas.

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
| Figura 10 | — | Validación con sesión real Supabase Auth y aislamiento entre dos asesores (`SEC-AUTH-001`, `SEC-RLS-005`, `SEC-PERM-003`) | Pendiente |

Nota: las pruebas `SEC-RLS-002` a `SEC-RLS-004` utilizaron claims simuladas dentro del SQL Editor y no una sesión real emitida por Supabase Auth. No se registran capturas ficticias ni se afirman pruebas pendientes como aprobadas. Las capturas no exponen contraseñas, tokens, API keys, claves `service_role` ni datos personales reales.

## Próximas acciones

1. Ejecutar pruebas `SEC-AUTH-001`, `SEC-RLS-005` y `SEC-PERM-003` con sesión real de Supabase Auth desde aplicación cliente y un segundo asesor de otra concesionaria.
2. Capturar y adjuntar la Figura 10 como evidencia de las pruebas de autenticación real.
