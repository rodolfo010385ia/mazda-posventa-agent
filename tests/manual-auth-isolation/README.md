# Prueba manual de sesiones reales — Aislamiento RLS

Esta carpeta contiene una página HTML local para validar el aislamiento Row Level Security (RLS) de lectura entre dos sesiones reales e independientes de Supabase Auth (`SYN-064` y `SYN-065`), así como el bloqueo de lectura sobre `error_logs` y el acceso anónimo sobre `dealers`.

## Requisitos previos

1. Haber creado manualmente en Supabase Dashboard el segundo usuario de prueba (por ejemplo `asesor.demo2@example.com`) y haberlo vinculado a `SYN-065` con [`supabase/scripts/link_advisor_syn065.sql`](../../supabase/scripts/link_advisor_syn065.sql).
2. Tener a la mano la **Supabase URL** y la clave pública (`sb_publishable_*` o JWT `anon`) desde **Project Settings → API** en Supabase Dashboard.

> **Advertencia de seguridad:** la página valida que la **Supabase URL** use `https://` con un dominio válido de proyecto Supabase (`*.supabase.co`), permitiendo `http://` únicamente para `localhost`/`127.0.0.1` en Supabase local (no acepta URLs arbitrarias ni dominios personalizados sin registro explícito). Además, rechaza automáticamente claves `sb_secret_*`, JWT con `role: "service_role"` y cualquier clave cuyo tipo no pueda validarse con seguridad. Nunca guardes contraseñas, tokens o claves en archivos del repositorio.

## Alcance de tablas y política sobre escrituras

- **Tablas consultadas actualmente en este HTML (sesiones reales Auth):**
  - Lectura aislada por concesionaria: `advisor_profiles`, `dealers`, `dealer_business_hours`, `availability_slots` y `service_requests`.
  - Lectura denegada: `error_logs`.
  - Las tablas `customers`, `vehicles`, `appointments`, `approval_events` y `maintenance_catalog` **no** se consultan todavía en este HTML; su cobertura de aislamiento se verifica en la suite local `pgTAP`.
- **Pruebas de escritura (`INSERT`, `UPDATE`, `DELETE`) deshabilitadas:**
  - La función `handleWriteTest()` y los botones de escritura están deshabilitados en [`index.html`](./index.html) para no ejecutar intentos de inserción ni mutación contra el proyecto remoto.
  - Todas las pruebas de `INSERT`, `UPDATE` y `DELETE` se ejecutarán únicamente en `pgTAP` local mediante [`supabase/tests/database/rls_advisor_isolation.test.sql`](../../supabase/tests/database/rls_advisor_isolation.test.sql), dentro de una transacción con `ROLLBACK`.

## Cómo ejecutarla localmente

1. Inicia un servidor HTTP local desde la raíz del repositorio:

   ```bash
   python3 -m http.server 8080 --directory tests/manual-auth-isolation
   ```

2. Abre en el navegador:

   ```text
   http://127.0.0.1:8080/index.html
   ```

3. En la sección **1. Configuración del proyecto**:
   - Ingresa la **Supabase URL** y la clave pública (`sb_publishable_*` o JWT `anon`).
   - Haz clic en **Inicializar clientes independientes**.
   - Haz clic en **Probar acceso anónimo (`SEC-RLS-001`)** y verifica `filas_visibles: 0`.
4. En **2A. Asesor 1 (`SYN-064`)**:
   - Ingresa correo y contraseña de `asesor.demo@example.com` y haz clic en **Iniciar sesión**.
   - Ejecuta **Probar lecturas RLS**.
5. En **2B. Asesor 2 (`SYN-065`)**:
   - Ingresa correo y contraseña de `asesor.demo2@example.com` y haz clic en **Iniciar sesión**.
   - Ejecuta **Probar lecturas RLS**.
6. Revisa la sección **3. Resumen comparativo de aislamiento**:
   - Asesor 1 debe ver únicamente `SYN-064` activo (`is_active = true`), su propio perfil (`user_id`, `dealer_id`, `role = 'advisor'`, `is_active = true`), filas `> 0` en `dealer_business_hours` y `availability_slots` de su concesionaria, y `0` filas ajenas en `service_requests`.
   - Asesor 2 debe ver únicamente `SYN-065` activo (`is_active = true`), su propio perfil y filas equivalentes de su concesionaria.
   - Ambos asesores deben recibir rechazo de autorización (`SQLSTATE 42501`) al consultar `error_logs`; cualquier error de red, sesión vencida o configuración se marca como **Inconcluso** (nunca aprobado).
7. Puedes cerrar sesión en cualquiera de los dos paneles sin afectar al otro; al cerrar sesión se limpian también los resultados mostrados en ese panel.
8. Si vas a capturar la evidencia `evidence/supabase/fig-10-auth-real-session-isolation.png`, oculta o borra antes los campos de contraseña y clave en pantalla.
