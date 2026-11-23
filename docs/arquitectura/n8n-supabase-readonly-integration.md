# Integración n8n–Supabase de Solo Lectura — `Mazda Posventa - Supabase Read Only DEV`

> Prototipo académico con datos 100% sintéticos. Workflow independiente (`DpTKZWpjuEOapw1u`, `active: false`, `16` nodos) ejecutado en **n8n local (`2.47.5`)**, con disparadores `Manual Trigger` y `Execute Workflow Trigger` (`Envelope V1`), exclusivamente de lectura (`HTTP GET`) y **sin `service_role`**. Opera contra **Supabase local** (`http://supabase_kong_mazda-posventa-agent:8000/rest/v1`) usando la credencial `Supabase Local Advisor ReadOnly Auth` (`5H8KD9gu4jcLnI2i`), resolución segura de `dealer_code` a `dealer_id=eq.<uuid>` para `availability_slots` y `dealer_business_hours`, y salida normalizada compatible con **Response V1**.

## 1. Fundamento verificado en migraciones Supabase (`001`–`004`)

- **Migración `002` (`20261119000200_advisor_read_policies.sql`)**: define `public.current_advisor_dealer_id()` y políticas `SELECT` para `authenticated` filtradas por concesionaria del asesor autenticado (`dealers_select_own_dealer`, `availability_slots_select_own_dealer`, `dealer_business_hours_select_own_dealer`, entre otras).
- **Migraciones `003` y `004` (`20261120000400_minimum_table_privileges.sql`)**: revocan `INSERT`, `UPDATE` y `DELETE` para `anon` y `authenticated` en las 11 tablas; conceden únicamente `SELECT` a `authenticated` en las 10 tablas autorizadas y mantienen `error_logs` sin `SELECT`.
- **Lista blanca cerrada de recursos permitidos** (sin `customers` ni `error_logs`):
  - `dealers`: `id,code,name,state,city,timezone,is_active`
  - `availability_slots`: `id,dealer_id,service_type,starts_at,ends_at,capacity,reserved_count,is_active`
  - `dealer_business_hours`: `id,dealer_id,weekday,opens_at,closes_at,is_closed,valid_from,valid_until`

---

## 2. Estructura del workflow (`n8n/workflows/mazda-posventa-supabase-readonly-dev-sanitized.json`)

```mermaid
flowchart LR
    MT["1. Manual Trigger<br/>(sin webhook expuesto)"] --> PAR["2. Parametros Consulta Manual<br/>(Set v3.5)"]
    PAR --> VAL["3. Validar Entrada y Configuracion<br/>(Code v2 - URL fija Supabase remoto HTTPS y lista blanca)"]
    VAL --> IF1["4. If Configuracion y Entrada Validas<br/>(If v2.4)"]
    IF1 -->|"false"| RVAL["5. Resultado Error Validacion<br/>(NoOp inspeccionable)"]
    IF1 -->|"true"| GET["6. Consultar Supabase REST (GET)<br/>(HTTP Request v4.5, timeout 5s, retryOnFail: false)"]
    GET -->|"output 0 (2xx)"| NORM["7. Normalizar Respuesta ReadOnly<br/>(Code v2 - empty_result neutro)"]
    NORM --> ROK["8. Resultado Consulta OK<br/>(NoOp inspeccionable)"]
    GET -->|"output 1 (error)"| ERR["9. Clasificar Error HTTP<br/>(Code v2 - 401/403/404/429/5xx)"]
    ERR --> RERR["10. Resultado Error HTTP<br/>(NoOp inspeccionable)"]
```

| # | Nodo | Tipo y versión | Responsabilidad |
|---|---|---|---|
| 1 | `Manual Trigger` | `manualTrigger` v1 | Único disparador en DEV; elimina toda exposición HTTP/webhook sin autenticación. |
| 2 | `Parametros Consulta Manual` | `set` v3.5 | Define los parámetros sintéticos de prueba (`correlation_id`, `resource`, `dealer_code`, `limit`). |
| 3 | `Validar Entrada y Configuracion` | `code` v2 | Fija internamente el destino autorizado del proyecto Supabase de desarrollo (`https://kvhhrtvvtsiczdikdyqw.supabase.co/rest/v1`), rechaza cualquier campo adicional (como `supabase_rest_url`, `url` o `host`), valida `correlation_id`, lista blanca de `resource`, `dealer_code` (`^SYN-[0-9]{3}$`), `limit` (`1..20`) y codifica parámetros con `encodeURIComponent`. |
| 4 | `If Configuracion y Entrada Validas` | `if` v2.4 | Separa entradas inválidas antes de ejecutar el nodo HTTP. |
| 5 | `Resultado Error Validacion` | `noOp` v1 | Salida terminal inspeccionable en n8n con el detalle de `VALIDATION_ERROR`. |
| 6 | `Consultar Supabase REST (GET)` | `httpRequest` v4.5 | Ejecuta exclusivamente `GET` con `timeout: 5000`, `retryOnFail: false`, `onError: continueErrorOutput` y referencia `httpCustomAuth`. |
| 7 | `Normalizar Respuesta ReadOnly` | `code` v2 | Devuelve `rows`, `row_count`, `empty_result` (neutro, sin asumir filtrado RLS) y `correlation_id` sin PII. |
| 8 | `Resultado Consulta OK` | `noOp` v1 | Salida terminal inspeccionable en n8n para respuestas HTTP 200. |
| 9 | `Clasificar Error HTTP` | `code` v2 | Distingue `401 AUTH_CREDENTIAL_MISSING`, `401 AUTH_JWT_EXPIRED`, `401 AUTH_UNAUTHORIZED`, `403 RLS_OR_PERMISSION_FORBIDDEN`, `404 RESOURCE_NOT_FOUND`, `429 RATE_LIMITED` y `5xx`/timeout (`503 UPSTREAM_UNAVAILABLE`). |
| 10 | `Resultado Error HTTP` | `noOp` v1 | Salida terminal inspeccionable en n8n para errores HTTP controlados. |

### Controles de seguridad y decisiones técnicas clave
- **Sin exposición HTTP en DEV (`H-01`)**: no existe ningún webhook activo ni alternativo. **Requisito obligatorio antes de exponer este flujo como servicio HTTP en el futuro**: configurar autenticación entrante en el Webhook, control de acceso por identidad y limitación de solicitudes (rate limiting) para impedir uso indirecto de la credencial de Supabase.
- **Destino Supabase remoto HTTPS fijado internamente (`H-02`)**: n8n se ejecuta localmente (`n8n 2.47.5`), pero consulta el proyecto **Supabase remoto mediante HTTPS** en el destino fijo `https://kvhhrtvvtsiczdikdyqw.supabase.co/rest/v1` (no utiliza el gateway Docker local).
  - El destino no se recibe desde la entrada del usuario.
  - No se permite modificar el host, protocolo o `project_ref` mediante parámetros; cualquier campo fuera de `{ correlation_id, resource, dealer_code, limit }` se rechaza con `VALIDATION_ERROR`.
  - Los recursos siguen sujetos a la lista blanca cerrada (`dealers`, `availability_slots`, `dealer_business_hours`).
  - El método HTTP continúa siendo exclusivamente `GET`.
  - La autenticación utiliza la clave pública del proyecto y el JWT de sesión del asesor sintético (`Custom Auth`).
  - Nunca se utiliza `service_role`.
- **Política de reintentos (`H-03`)**: `retryOnFail` está desactivado (`false`) porque el nodo `HTTP Request` v4.5 de n8n reintenta cualquier fallo sin discriminar por código de estado (reintentando también errores no recuperables como credencial ausente, `401`, `403` o `404`). Se prioriza **no reintentar** hasta implementar una lógica que identifique exclusivamente errores transitorios recuperables (`429`, `5xx`, timeout).
- **Interpretación neutra de respuestas vacías (`H-04`)**: `Normalizar Respuesta ReadOnly` emite `empty_result: rows.length === 0`. Una respuesta vacía **no demuestra por sí sola** filtrado RLS; para comprobar aislamiento RLS se requiere una contraprueba positiva que confirme que el registro sí existe bajo la sesión de su concesionaria propietaria.

---

## 3. Credencial manual, vigencia y renovación del JWT (`H-05`)

### Diferencia entre clave pública Supabase y JWT de sesión
- **Clave pública (`anon` / publishable key)**: identifica al proyecto ante el API Gateway de Supabase (header `apikey`), pero **no autentica a ningún asesor**; por sí sola opera bajo el rol `anon`, que tiene `0` filas visibles por RLS en `dealers` y acceso denegado en el resto de tablas.
- **JWT de sesión (`access_token`)**: token firmado por Supabase Auth emitido al iniciar sesión con un **usuario asesor sintético** (por ejemplo, `asesor.demo@example.com`, vinculado a `SYN-064`). Se envía en el header `Authorization: Bearer <JWT>` para que Postgres evalúe `auth.uid()` y `public.current_advisor_dealer_id()` bajo el rol `authenticated` con permisos exclusivamente de lectura (`SELECT`).
- **Prohibición expresa**: **nunca usar `service_role`** en este workflow ni en ninguna credencial de solo lectura, ya que `service_role` elude RLS y permite escrituras.

### Configuración manual en n8n (cuando se autorice configurar credenciales)
1. En n8n local, ir a **Settings → Credentials → Add Credential**.
2. Seleccionar el tipo exacto: **`Custom Auth`** (`httpCustomAuth`).
3. Nombrar la credencial: **`Supabase Advisor ReadOnly Auth`**.
4. Configurar el objeto JSON exclusivamente con la clave pública del entorno y el JWT de sesión del asesor sintético (sin incluir valores reales en archivos ni documentación):
   ```json
   {
     "headers": {
       "apikey": "<CLAVE_PUBLICA_SUPABASE>",
       "Authorization": "Bearer <JWT_SESION_ASESOR_SINTETICO>"
     }
   }
   ```
5. Asignar esa credencial al nodo **`Consultar Supabase REST (GET)`** del borrador `Mazda Posventa - Supabase Read Only DEV`, manteniéndolo inactivo (`active: false`).

### Expiración del JWT y procedimiento de renovación
1. **Detección de expiración**: los `access_token` de Supabase Auth tienen vigencia limitada (por defecto ~1 hora). Al caducar, Supabase devuelve HTTP `401` y `Clasificar Error HTTP` responde `AUTH_JWT_EXPIRED` (`retryable: false`).
2. **Obtención de un nuevo JWT**: iniciar una nueva sesión del usuario asesor sintético contra Supabase Auth del proyecto remoto (`https://kvhhrtvvtsiczdikdyqw.supabase.co/auth/v1/token?grant_type=password`) desde el cliente local, fuera de Git y sin guardar la respuesta en el repositorio.
3. **Sustitución segura en n8n**: abrir **Settings → Credentials → `Supabase Advisor ReadOnly Auth`**, reemplazar únicamente el valor de `Authorization` por el nuevo `Bearer <JWT>` y guardar. No es necesario editar ni re-exportar el workflow.
4. **Protección estricta del token**: está terminantemente prohibido registrar, pegar o conservar JWTs o claves en logs, capturas de pantalla, JSON exportados, mensajes de chat o archivos de Git.

---

## 4. Evidencias sugeridas para capturar en el reporte académico

1. **Captura del lienzo de n8n** mostrando los 10 nodos con `Manual Trigger` y estado inactivo (`active: false`).
2. **Captura de la credencial `Custom Auth`** en n8n (con valores ocultos/censurados), confirmando uso de asesor sintético y ausencia de `service_role`.
3. **Captura de ejecución manual sin credencial (`RO-03`, `exec 83`)** mostrando `401 AUTH_CREDENTIAL_MISSING` en `4 ms` (sin reintento sobre error no recuperable).
4. **Captura de consulta autenticada exitosa (`RO-04`)** del asesor `SYN-064` devolviendo únicamente su concesionaria (`row_count: 1`, `empty_result: false`).
5. **Captura de contraprueba RLS (`RO-05`)**:
   - Evidencia positiva con sesión `SYN-065` consultando `SYN-065` (`row_count: 1`).
   - Evidencia de aislamiento con sesión `SYN-064` consultando `SYN-065` (`row_count: 0`, `empty_result: true`).
6. **Captura de error temporal controlado (`RO-06`)** devolviendo `503 UPSTREAM_UNAVAILABLE` sin escrituras ni reintentos ilimitados.

---

## 5. Actualización V1 (`TAREA 8.2.5`) — Aislamiento por concesionaria y envoltura normalizada

- **Aislamiento obligatorio por agencia (`dealer_id=eq.<uuid>`):**
  - `dealer_code` es obligatorio (`^SYN-[0-9]{3}$`) para cualquier recurso permitido.
  - Para `dealers`, se filtra directamente con `code=eq.<dealer_code>`.
  - Para `availability_slots` y `dealer_business_hours`, `Resolver Dealer ID (GET)` resuelve primero `/dealers?select=id%2Ccode&limit=1&code=eq.<dealer_code>` bajo RLS (`5H8KD9gu4jcLnI2i`), `Preparar Consulta Por Dealer ID` valida que el `id` devuelto sea UUID y construye `dealer_id=eq.<uuid>` en la consulta final. Si el lookup devuelve `[]` (por ejemplo, otra agencia bajo RLS), `If Short-Circuit Vacio` responde directamente `200 read_empty` sin ejecutar la segunda consulta.
- **Envoltura Response V1 en todas las ramas terminales (`Resultado Consulta OK`, `Resultado Error Validacion`, `Resultado Error HTTP`):**
  - Campos comunes: `contract_version`, `correlation_id`, `ok`, `outcome`, `http_status`, `mode` (`"readonly_get"`), `error_code`, `retryable`, `next_action`, `response`, `error`.
  - Mapeo de `outcome` y `next_action`: `read_ok` (`200`, `next_action: null`), `read_empty` (`200`, `next_action: null`), `validation_error` (`400`, `ask_customer_clarification`), `rejected` (`403`, `block_and_inform`), `resource_not_found` (`404`, `ask_customer_clarification`), `upstream_unavailable` (`429`/`503`, `retry_with_same_key_or_escalate`), `internal_error` (`401`/`502`, `escalate_to_advisor`). Un `GET` exitoso nunca representa confirmación ni reserva de cita.
- **Exportación sanitizada y reproducibilidad (`TAREA 8.2.6`):**
  - Archivo versionado: [`n8n/workflows/mazda-posventa-supabase-readonly-dev-sanitized.json`](../../n8n/workflows/mazda-posventa-supabase-readonly-dev-sanitized.json) (`16` nodos, `18` conexiones, `active: false`, sin credenciales incrustadas ni IDs sensibles).
  - Para reproducir la validación tras importar en un entorno limpio:
    1. Crear o verificar la credencial `Custom Auth` (`httpCustomAuth`) `Supabase Local Advisor ReadOnly Auth` mediante [`supabase/scripts/bootstrap_local_advisor.py`](../../supabase/scripts/bootstrap_local_advisor.py) (sin `service_role`).
    2. Asignar dicha credencial a ambos nodos HTTP (`Resolver Dealer ID (GET)` y `Consultar Supabase REST (GET)`), manteniendo `active: false`.
    3. Ejecutar `Manual Trigger` (o `Execute Workflow Trigger` con `Envelope V1`) para `dealers`, `availability_slots` y `dealer_business_hours` sobre `SYN-064`, verificando `outcome: "read_ok"` y `applied_filter` por `code` / `dealer_id`, así como `read_empty` al consultar `SYN-065` bajo sesión `SYN-064`.
- **Integración con el Orquestador (`TAREA 8.3.1`):**
  - El workflow `0Vb7ADxHr6UglI59` (`n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json`, `18` nodos, `active: false`) invoca a `DpTKZWpjuEOapw1u` mediante `Execute Sub-workflow` (`Ejecutar ReadOnly Subworkflow`) cuando `operation` es `read_availability` o `read_dealer_info`, propagando `contract_version`, `correlation_id` e `idempotency_key` y manteniendo `request_persisted: false` e `internal_status: "draft"`.
