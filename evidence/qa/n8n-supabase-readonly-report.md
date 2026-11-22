# Reporte de Evidencia QA — Integración n8n–Supabase de Solo Lectura (`Mazda Posventa - Supabase Read Only DEV`)

- **Workflow en n8n 2.47.5:** `Mazda Posventa - Supabase Read Only DEV` (`DpTKZWpjuEOapw1u`, estado `active: false`).
- **Arquitectura de red:** n8n local (`2.47.5`) → **Supabase remoto por HTTPS** (`https://kvhhrtvvtsiczdikdyqw.supabase.co/rest/v1`, destino fijo sin gateway Docker local).
- **Disparador:** `Manual Trigger` (sin webhook expuesto).
- **Método HTTP:** exclusivamente `GET` (`retryOnFail: false`, `timeout: 5000 ms`, clave pública + JWT de asesor sintético, sin `service_role`).
- **Resumen:** `6` casos ejecutados aprobados (`PASS`: `RO-01`, `RO-02`, `RO-03a`, `RO-03b`, `RO-04` y `RO-05`), sustentados en `8` ejecuciones únicas verificadas (`78`, `79`, `83`, `87`, `88`, `89`, `90` y `91`); `exec 88` se reutiliza como evidencia directa de `RO-04` y como contraprueba positiva de `RO-05` (confirmando que `SYN-064` existe cuando `SYN-065` recibe `0` filas en `exec 91`). Adicionalmente, `RO-02b` cuenta con `PASS` (estática) sin `executionId`, y `RO-06` permanece `BLOCKED` porque no se indujo el fallo contra el servicio remoto.
- **Alcance del reporte:** corresponde exclusivamente a la suite del workflow n8n `Mazda Posventa - Supabase Read Only DEV`, separada de la suite automatizada QA de Supabase (`evidence/qa/qa-isolation-report.md`).

## Ejecuciones verificadas en n8n 2.47.5

| Caso | `executionId` | Sesión / Rol | Recurso y filtro | Resultado obtenido | Nodo terminal | Estado |
|---|---|---|---|---|---|---|
| **RO-01** | `78` | N/A (previo a HTTP) | `dealers` (sin destino configurado) | `500 CONFIG_INCOMPLETE` | `Responder Error Configuracion` | **PASS** |
| **RO-02** | `79` | N/A (previo a HTTP) | `error_logs` (fuera de lista blanca) | `400 VALIDATION_ERROR` | `Responder Error Configuracion` | **PASS** |
| **RO-02b** | N/A (validación estática) | N/A | Campo extra (`supabase_rest_url`, `url`, `host`) | Validación estática de `allowedInputKeys` en `Validar Entrada y Configuracion` (sin ejecución real) | N/A | **PASS** (estática) |
| **RO-03a** | `83` | Sin credencial en n8n | `dealers?code=eq.SYN-064` | `401 AUTH_CREDENTIAL_MISSING` (`4 ms`, `retryable: false`) | `Resultado Error HTTP` | **PASS** |
| **RO-03b** | `87` | Rol `anon` | `dealer_business_hours` | HTTP `401`; código normalizado: `AUTH_UNAUTHORIZED`; Postgres: `SQLSTATE 42501` | `Resultado Error HTTP` | **PASS** |
| **RO-04** | `88` | Asesor sintético `SYN-064` | `dealers?code=eq.SYN-064` | `200 OK`, `row_count: 1`, `empty_result: false` (`SYN-064`) | `Resultado Consulta OK` | **PASS** |
| **RO-05B** | `89` | Asesor sintético `SYN-064` | `dealers?code=eq.SYN-065` | `200 OK`, `row_count: 0`, `empty_result: true` | `Resultado Consulta OK` | **PASS** |
| **RO-05A** | `90` | Asesor sintético `SYN-065` | `dealers?code=eq.SYN-065` | `200 OK`, `row_count: 1`, `empty_result: false` (`SYN-065`) | `Resultado Consulta OK` | **PASS** |
| **RO-05C** | `91` | Asesor sintético `SYN-065` | `dealers?code=eq.SYN-064` | `200 OK`, `row_count: 0`, `empty_result: true` (contraprueba positiva en `exec 88`) | `Resultado Consulta OK` | **PASS** |
| **RO-06** | N/A | N/A | Fallo 5xx / timeout en destino fijo | No se indujo el fallo contra el servicio remoto | N/A | **BLOCKED** |

## Evidencias gráficas capturadas (`evidence/n8n/`)

- [`fig-11-supabase-readonly-workflow-canvas.png`](../n8n/fig-11-supabase-readonly-workflow-canvas.png) — Lienzo de 10 nodos en estado inactivo (`active: false`).
- [`fig-12-exec-88-ro04-syn064-own-dealer.png`](../n8n/fig-12-exec-88-ro04-syn064-own-dealer.png) — Ejecución `#88` (`RO-04`: `SYN-064` → `SYN-064`, `row_count: 1`).
- [`fig-13-exec-89-ro05b-syn064-query-syn065-empty.png`](../n8n/fig-13-exec-89-ro05b-syn064-query-syn065-empty.png) — Ejecución `#89` (`RO-05B`: `SYN-064` → `SYN-065`, `row_count: 0`).
- [`fig-14-exec-90-ro05a-syn065-own-dealer.png`](../n8n/fig-14-exec-90-ro05a-syn065-own-dealer.png) — Ejecución `#90` (`RO-05A`: `SYN-065` → `SYN-065`, `row_count: 1`).
- [`fig-15-exec-91-ro05c-syn065-query-syn064-empty.png`](../n8n/fig-15-exec-91-ro05c-syn065-query-syn064-empty.png) — Ejecución `#91` (`RO-05C`: `SYN-065` → `SYN-064`, `row_count: 0`).
