# Evidencias de Supabase

Guardar aquí capturas reales de configuración y pruebas. Usar nombres numerados y descriptivos; no incluir contraseñas, tokens, API keys, service-role/secret keys ni datos personales.

## Inventario

| Archivo | Propósito / descripción | Estado |
|---|---|---|
| `fig-01-project-status.png` | Estado general del proyecto `mazda-posventa` (`Healthy`, región `us-east-2`, última migración `advisor_read_policies`) | Disponible |
| `fig-02-database-tables.png` | Tablas creadas en el esquema `public` y conteos estimados de filas del seed sintético | Disponible |
| `fig-03-rls-policies.png` | Políticas RLS habilitadas y configuradas para `authenticated` en `public` | Disponible |
| `fig-04-advisor-function.png` | Función `public.current_advisor_dealer_id()` (`uuid`, `Security Definer`) | Disponible |
| `fig-05-anon-access-test.png` | Prueba `SEC-RLS-001` en SQL Editor: rol `anon` con `0` concesionarias visibles | Disponible |
| `fig-06-advisor-isolation-test.png` | Pruebas `SEC-RLS-002` a `SEC-RLS-004` con claims simuladas: `1` perfil, solo `SYN-064`, `0` otras concesionarias, `7` horarios y `200` espacios | Disponible |
| `fig-07-authenticated-select-grants.png` | Prueba `SEC-PERM-001`: permisos `SELECT` para `authenticated` y `error_logs` en `false` | Disponible |
| `fig-08-write-permissions-test.png` | Prueba `SEC-PERM-002`: `INSERT`, `UPDATE` y `DELETE` en `false` para 6 tablas críticas | Disponible |
| `fig-09-migration-003-applied.png` | Migraciones `001`, `002` y `003` (`20261119000100`, `20261119000200`, `20261119000300`) aplicadas y sincronizadas en local y remoto (`npx supabase migration list --remote`) | Disponible |
| `fig-10-auth-real-session-isolation.png` | Validación con sesión real Supabase Auth y aislamiento de lectura entre dos asesores (`SYN-064` y `SYN-065`) en las tablas consultadas por el HTML (`SEC-AUTH-001`, `SEC-RLS-005`) | Disponible |

La migración 004 y la suite pgTAP se validaron localmente; su aplicación remota permanece pendiente. Las figuras 09 y 10 corresponden a evidencias remotas verificadas. Los resultados detallados y limitaciones se documentan en [`docs/testing/rls-test-results.md`](../../docs/testing/rls-test-results.md) y el procedimiento reproducible de aislamiento entre asesores en [`docs/testing/rls-advisor-isolation.md`](../../docs/testing/rls-advisor-isolation.md).

## Evidencias técnicas locales U3 T3.4 (`TAREA 8.7.26`, `2026-11-23`, Supabase Studio `:54323`)

| Archivo | Propósito / descripción | Limitación / alcance |
|---|---|---|
| `cap-02-maintenance-catalog.png` | Vista de `public.maintenance_catalog` en Supabase Studio local (`127.0.0.1:54323`). | La tabla local aparece vacía (`0` filas) tras el último `db reset` / limpieza QA; demuestra el esquema de catálogo definido en `001`. |
| `cap-13-persisted-tables-local.png` | Vista de `public.service_requests` en Supabase Studio local (`127.0.0.1:54323`). | Muestra `0` filas tras la limpieza de fixtures sintéticos de QA (`T8610`/`T8713`); la persistencia real se demostró en `pgTAP` (`173/173`), `exec 94/102` y `INT-09/10`. |
| `cap-20-notification-events-schema.png` | Definición de `public.notification_events` (`010`) en Supabase Studio local. | Muestra columnas de auditoría sanitizada (`last_error_code`, `last_error_message_sanitized`) y RLS activa en local (remoto sigue en `001`–`004`). |
