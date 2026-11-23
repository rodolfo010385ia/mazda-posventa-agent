# Bootstrap Reproducible de Usuario Asesor DEV (`SYN-064`) en Supabase Local

> Prototipo académico con datos 100% sintéticos. Este procedimiento crea un asesor sintético en **Supabase local** exclusivamente, sin modificar migraciones, políticas RLS ni Supabase remoto.

## 1. Requisitos

- Contenedores locales de Supabase activos (`npx supabase status`).
- Python 3 (solo biblioteca estándar).
- Variables locales obtenidas de `npx supabase status` (`Publishable`/`ANON_KEY` y `Secret`/`SERVICE_ROLE_KEY`), sin guardarlas en Git.

## 2. Ejecución idempotente

```bash
export SUPABASE_LOCAL_URL="http://127.0.0.1:54321"
export SUPABASE_LOCAL_ANON_KEY="<LOCAL_ANON_KEY>"
export SUPABASE_LOCAL_SERVICE_ROLE_KEY="<LOCAL_SERVICE_ROLE_KEY>"
export DEV_ADVISOR_EMAIL="asesor.local.syn064@example.invalid"
export DEV_ADVISOR_PASSWORD="<PASSWORD_SINTETICA_LOCAL>"
export DEV_ADVISOR_DEALER_CODE="SYN-064"

python3 supabase/scripts/bootstrap_local_advisor.py
```

- **Primera ejecución:** crea el usuario en `auth.users` vía `/auth/v1/admin/users`, inserta su perfil en `public.advisor_profiles` (`role = 'advisor'`, `dealer_id` de `SYN-064`, `is_active = true`) y valida un JWT real mediante `/auth/v1/token?grant_type=password`.
- **Ejecuciones repetidas:** detecta el usuario y el perfil existentes sin duplicarlos ni sobrescribir inconsistencias (si el perfil apunta a otro `dealer_id`, otro `role` o está inactivo, aborta con código `3`).

## 3. Configuración manual en n8n (`Supabase Local Advisor ReadOnly Auth`)

1. En n8n local (`http://localhost:5678`), ir a **Settings → Credentials → Add Credential → `Custom Auth`**.
2. Nombrar **`Supabase Local Advisor ReadOnly Auth`**.
3. Configurar los encabezados con el `ANON_KEY` local y el JWT emitido para `asesor.local.syn064@example.invalid` (nunca `service_role`):
   ```json
   {
     "headers": {
       "apikey": "<LOCAL_ANON_KEY>",
       "Authorization": "Bearer <LOCAL_ADVISOR_JWT>"
     }
   }
   ```
4. Asignar esa credencial a ambos nodos HTTP (**`Resolver Dealer ID (GET)`** y **`Consultar Supabase REST (GET)`**) del workflow inactivo **`Mazda Posventa - Supabase Read Only DEV`** (`DpTKZWpjuEOapw1u`).

## 4. Recuperación tras `supabase db reset` o expiración del JWT

- Si se ejecuta `npx supabase db reset --local`, volver a correr `python3 supabase/scripts/bootstrap_local_advisor.py`.
- Si el JWT expira (~1 hora), volver a ejecutar el script (reutiliza usuario y perfil existentes y obtiene un nuevo JWT) y actualizar `Authorization` en `Supabase Local Advisor ReadOnly Auth` dentro de n8n.
