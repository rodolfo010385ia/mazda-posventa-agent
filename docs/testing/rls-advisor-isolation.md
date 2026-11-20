# Prueba de aislamiento entre asesores (`SYN-064` vs `SYN-065`)

> **Alcance:** guía reproducible para verificar el aislamiento Row Level Security (RLS) entre dos asesores de concesionarias diferentes (`SYN-064` y `SYN-065`), el bloqueo de acceso anónimo, los privilegios SQL y la denegación de escrituras desde cliente autenticado.

## 1. Tipos de verificación y separación de capas

En este documento se distinguen explícitamente cinco tipos de prueba:

1. **Pruebas SQL con claims simuladas:** ejecutadas manualmente en SQL Editor (`SEC-RLS-001` a `SEC-RLS-004`). Útiles para validación inicial, pero no sustituyen sesiones reales de Auth.
2. **Inspección de privilegios SQL:** verificación sobre `has_table_privilege` (`SEC-PERM-001`, `SEC-PERM-002` y aserciones dedicadas en `pgTAP`). Confirma qué operaciones (`SELECT`, `INSERT`, `UPDATE`, `DELETE`) tiene concedidas cada rol conforme a la migración `20261120000400_minimum_table_privileges.sql`:
   - `authenticated`: `SELECT` en 10 tablas; sin `SELECT` en `error_logs`; sin `INSERT`/`UPDATE`/`DELETE` en ninguna de las 11 tablas.
   - `anon`: sin `INSERT`/`UPDATE`/`DELETE` en las 11 tablas y sin `SELECT` en 10 tablas; **excepción controlada** de `GRANT SELECT` únicamente sobre `public.dealers` para mantener `SEC-RLS-001` como prueba real de filtrado RLS (`0` filas visibles al no existir política para `anon`).
3. **Inspección de políticas RLS:** verificación sobre `pg_policies` para confirmar que existen políticas `SELECT` por concesionaria y que no existen políticas `INSERT`, `UPDATE`, `DELETE` ni `ALL` en `public`.
4. **Pruebas automatizadas locales `pgTAP`:** suite [`supabase/tests/database/rls_advisor_isolation.test.sql`](../../supabase/tests/database/rls_advisor_isolation.test.sql) (48 aserciones dentro de `BEGIN ... ROLLBACK;`).
   - **Nota técnica:** cuando `authenticated` intenta `INSERT`, `UPDATE` o `DELETE`, PostgreSQL evalúa primero los privilegios SQL y lanza `42501` (`permission denied for table ...`) antes de evaluar políticas RLS. Por ello, esas pruebas demuestran bloqueo por privilegio SQL y **no** evaluación de una política RLS de escritura.
5. **Pruebas de sesiones reales con Supabase Auth:** ejecutadas desde [`tests/manual-auth-isolation/index.html`](../../tests/manual-auth-isolation/index.html) con dos clientes independientes en memoria (`persistSession: false`). Actualmente verifican lecturas sobre 6 tablas (`advisor_profiles`, `dealers`, `dealer_business_hours`, `availability_slots`, `service_requests` y bloqueo de `error_logs`). Las pruebas `INSERT`, `UPDATE` y `DELETE` están deshabilitadas en el navegador.

## 2. Suite automatizada local con pgTAP

Archivo: [`supabase/tests/database/rls_advisor_isolation.test.sql`](../../supabase/tests/database/rls_advisor_isolation.test.sql)

- **Aserciones:** `plan(48)`:
  - Bloque A (`anon`): 4 aserciones:
    - 1 aserción de **filtrado RLS** sobre `public.dealers` (`0` filas visibles gracias a la excepción controlada de `GRANT SELECT` para `anon` sin política RLS).
    - 3 aserciones de **privilegio SQL** (`42501`, no política RLS): ausencia de `SELECT` en `advisor_profiles` y `service_requests`, y ausencia de `EXECUTE` en `current_advisor_dealer_id()`.
  - Bloque B (Asesor `SYN-064`): 15 aserciones (`current_advisor_dealer_id()`, `dealers`, `dealer_business_hours`, `availability_slots`, `advisor_profiles`, `service_requests`, `appointments`, `customers`, `vehicles`, `approval_events`, `maintenance_catalog`).
  - Bloque C (Asesor `SYN-065`, simétrico): 15 aserciones equivalentes.
  - Bloque D (diferenciación SQL/RLS y rechazos): 14 aserciones:
    - Inspección de `pg_policies` (ausencia de políticas `INSERT`/`UPDATE`/`DELETE`/`ALL`).
    - Inspección de `has_table_privilege` de escritura (`INSERT`/`UPDATE`/`DELETE`) en las 11 tablas y de `SELECT` en `error_logs`.
    - 11 pruebas `throws_ok()` con operaciones seleccionadas sobre un subconjunto de tablas (`SELECT` en `error_logs`; `INSERT`/`UPDATE`/`DELETE` en `dealers`; `INSERT` en `customers`; `UPDATE`/`DELETE` en `service_requests`; `UPDATE` en `availability_slots`, `appointments` y `advisor_profiles`; `INSERT` en `approval_events`), documentando explícitamente que los errores `42501` demuestran falta de privilegios SQL y **no** evaluación de políticas RLS de escritura.

### Ejecución local

```bash
npx supabase start
npx supabase test db
```

> **Nota:** Requiere Docker activo localmente para levantar el contenedor PostgreSQL de Supabase.

## 3. Creación y vinculación manual del segundo asesor (`SYN-065`)

1. En **Supabase Dashboard**, abre el proyecto `mazda-posventa`.
2. Ve a **Authentication → Users → Add user → Create new user**.
3. Crea el usuario sintético `asesor.demo2@example.com` con una contraseña definida localmente y marca **Auto Confirm User**.
4. Copia el **User UID** (UUID) generado por Supabase Auth.
5. Abre **SQL Editor** y pega el contenido de [`supabase/scripts/link_advisor_syn065.sql`](../../supabase/scripts/link_advisor_syn065.sql).
6. Reemplaza `'00000000-0000-0000-0000-000000000000'` por el UUID real y ejecuta el script.
7. Confirma en la salida que el perfil quedó creado con `role = 'advisor'`, `profile_active = true` y `dealer_code = 'SYN-065'`.

## 4. Prueba con dos sesiones reales de Supabase Auth

Usa [`tests/manual-auth-isolation/index.html`](../../tests/manual-auth-isolation/index.html) siguiendo [`tests/manual-auth-isolation/README.md`](../../tests/manual-auth-isolation/README.md):

- Solo acepta claves `sb_publishable_*` o JWT válidos con `role: "anon"` (bloquea `sb_secret_*` y JWT `service_role`).
- No usa `innerHTML` para renderizar datos externos y no imprime contraseñas ni tokens.
- **Tablas verificadas actualmente por el HTML (Auth real):** `advisor_profiles`, `dealers`, `dealer_business_hours`, `availability_slots`, `service_requests` (lectura aislada por concesionaria) y `error_logs` (denegación de `SELECT`).
- **Tablas verificadas únicamente en `pgTAP` local (no consultadas aún por el HTML):** `customers`, `vehicles`, `appointments`, `approval_events` y `maintenance_catalog` (además de las 6 anteriores, completando las 11 tablas del esquema `public`).
- **Política de escrituras:** la ejecución de `INSERT` desde `handleWriteTest()` está deshabilitada, al igual que `UPDATE` y `DELETE` en el navegador, para eliminar cualquier riesgo de persistencia sobre el proyecto remoto. Las pruebas `INSERT`, `UPDATE` y `DELETE` se ejecutarán únicamente en `pgTAP` local, dentro de una transacción con `ROLLBACK`.

## 5. Matriz de pruebas y estado actual

| ID | Objetivo | Tipo de prueba | Procedimiento | Resultado esperado | Resultado obtenido | Estado |
|---|---|---|---|---|---|---|
| SEC-RLS-001 | Evitar lectura anónima de `dealers` | Claims simuladas (SQL Editor) | `set local role anon; select count(*) from public.dealers;` | `0` filas visibles | `0` filas visibles (`fig-05`) | Aprobado |
| SEC-RLS-002 | Limitar `advisor_profiles` al propio asesor (`SYN-064`) | Claims simuladas (SQL Editor) | `set local role authenticated` + UUID de `asesor.demo@example.com` | `1` perfil visible | `1` perfil visible (`fig-06`) | Aprobado |
| SEC-RLS-003 | Aislar `dealers` para asesor `SYN-064` | Claims simuladas (SQL Editor) | Consultar `dealers` y `code <> 'SYN-064'` | Solo `SYN-064`; otras = `0` | Solo `SYN-064`; otras = `0` (`fig-06`) | Aprobado |
| SEC-RLS-004 | Limitar horarios y espacios a `SYN-064` | Claims simuladas (SQL Editor) | Consultar `dealer_business_hours` y `availability_slots` | Solo filas de `SYN-064` | `7` horarios y `200` espacios (`fig-06`) | Aprobado |
| SEC-PERM-001 | Verificar `GRANT SELECT` para `authenticated` | Inspección de privilegios SQL | Consultar 11 tablas con `has_table_privilege` | `true` en 10 tablas; `error_logs = false` | Coincide (`fig-07`) | Aprobado |
| SEC-PERM-002 | Verificar ausencia de `INSERT`/`UPDATE`/`DELETE` | Inspección de privilegios SQL | Consultar 6 tablas críticas con `has_table_privilege` | Los 3 permisos en `false` | Los 3 permisos en `false` (`fig-08`) | Aprobado |
| SEC-PGTAP-001 | Suite automatizada simétrica `SYN-064` vs `SYN-065`, `anon`, inspección RLS, privilegios SQL en las 11 tablas y `throws_ok()` en un subconjunto de tablas/operaciones | Automatizada `pgTAP` local + Inspección RLS/SQL | `npx supabase test db` sobre `rls_advisor_isolation.test.sql` | 48/48 aserciones aprobadas con `ROLLBACK`; `42501` por falta de privilegios SQL (no evaluación de políticas RLS de escritura) | No ejecutada en este entorno (sin Docker activo) | Pendiente |
| SEC-AUTH-001 | Sesión real Supabase Auth para `asesor.demo@example.com` (`SYN-064`) | Sesión real Auth (HTML local) | Login con `signInWithPassword` y consultas RLS en `index.html` (`advisor_profiles`, `dealers`, `dealer_business_hours`, `availability_slots`, `service_requests`, `error_logs`) | Solo `SYN-064`, horarios, slots y solicitudes propias; `error_logs` bloqueado | Aislamiento completo aprobado; `error_logs` rechazado con `403` / `42501` (`fig-10`) | Aprobado |
| SEC-RLS-005 | Aislamiento cruzado entre dos sesiones reales (`SYN-064` y `SYN-065`) | Sesión real Auth (HTML local) | Dos clientes independientes en `index.html` con `asesor.demo` y `asesor.demo2` sobre las 6 tablas consultadas por el HTML | Asesor 1 solo ve `SYN-064`; Asesor 2 solo ve `SYN-065`; `error_logs` bloqueado en ambos | Asesor 1 (`SYN-064`) y Asesor 2 (`SYN-065`) aprobados en las 6 tablas (`fig-10`) | Aprobado |
| SEC-PERM-003 | Denegación de escrituras (`INSERT`/`UPDATE`/`DELETE`) | Deshabilitada en HTML remoto; cubierta en `pgTAP` local (`SEC-PGTAP-001`) | `handleWriteTest()` deshabilitada en `index.html`; verificación ejecutada únicamente en `pgTAP` local dentro de `BEGIN ... ROLLBACK;` | Error `42501` por privilegio SQL en `pgTAP` local sin persistencia | No ejecutada aún (pendiente en `pgTAP` local) | Pendiente |
