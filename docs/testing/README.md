# Documentación de pruebas

Índice de documentos y artefactos de prueba del proyecto **Mazda Posventa Agent**.

## Documentos en `docs/testing/`

- [rls-test-cases.md](./rls-test-cases.md): casos de prueba iniciales de RLS y permisos SQL (`SEC-RLS-001` a `SEC-PERM-003`).
- [rls-test-results.md](./rls-test-results.md): resultados registrados de las pruebas iniciales en SQL Editor e inventario de evidencias visuales.
- [rls-advisor-isolation.md](./rls-advisor-isolation.md): guía reproducible y matriz actualizada para la prueba de aislamiento entre dos asesores (`SYN-064` vs `SYN-065`), suite pgTAP local y prueba con sesiones reales de Supabase Auth.

## Artefactos ejecutables

- [`supabase/tests/database/rls_advisor_isolation.test.sql`](../../supabase/tests/database/rls_advisor_isolation.test.sql): suite SQL con pgTAP (48 aserciones dentro de `BEGIN ... ROLLBACK;`): prueba de filtrado RLS para `anon` en `dealers` (`0` filas mediante excepción controlada de `GRANT SELECT` sin política RLS), aislamiento de lectura RLS en las 10 tablas para `authenticated` y bloqueo de `error_logs`, inspección de `pg_policies` y de privilegios SQL de escritura (`has_table_privilege`) sobre las 11 tablas, más `throws_ok()` de operaciones seleccionadas en un subconjunto de tablas (errores `42501` por falta de privilegios SQL, no evaluación de políticas RLS de escritura).
- [`supabase/migrations/20261120000400_minimum_table_privileges.sql`](../../supabase/migrations/20261120000400_minimum_table_privileges.sql): migración que revoca privilegios heredados/amplios de `PUBLIC`, `anon` y `authenticated` en las 11 tablas, restablece `SELECT` para `authenticated` en 10 tablas (sin `error_logs`) y conserva `GRANT SELECT` para `anon` únicamente en `public.dealers` como excepción controlada para `SEC-RLS-001`.
- [`supabase/scripts/link_advisor_syn065.sql`](../../supabase/scripts/link_advisor_syn065.sql): script manual para vincular el segundo usuario real de Supabase Auth a `SYN-065`.
- [`tests/manual-auth-isolation/index.html`](../../tests/manual-auth-isolation/index.html): aplicación HTML local para probar dos sesiones reales independientes con `@supabase/supabase-js` (lecturas en `advisor_profiles`, `dealers`, `dealer_business_hours`, `availability_slots`, `service_requests` y bloqueo de `error_logs`; escrituras deshabilitadas).
