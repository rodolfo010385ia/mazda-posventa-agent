# Reporte de Evidencia QA — Integración n8n–Supabase de Solo Lectura (`Mazda Posventa - Supabase Read Only DEV`)

- **Workflow en n8n 2.47.5:** `Mazda Posventa - Supabase Read Only DEV` (`DpTKZWpjuEOapw1u`, estado `active: false`).
- **Disparador:** `Manual Trigger` (sin webhook expuesto).
- **Método HTTP:** exclusivamente `GET` (`retryOnFail: false`, `timeout: 5000 ms`, sin `service_role`).
- **Resumen:** `6` casos aprobados (`PASS`, en `8` ejecuciones verificadas) y `1` caso `BLOCKED` (`RO-06`, fallo 5xx no inducido contra Supabase remoto).

## Ejecuciones verificadas en n8n 2.47.5

| Caso | `executionId` | Sesión / Rol (`sb-jwt-sub`) | Recurso y filtro | Resultado obtenido | Nodo terminal | Estado |
|---|---|---|---|---|---|---|
| **RO-01** | `78` | N/A (previo a HTTP) | `dealers` (sin destino configurado) | `500 CONFIG_INCOMPLETE` | `Responder Error Configuracion` | **PASS** |
| **RO-02** | `79` | N/A (previo a HTTP) | `error_logs` (fuera de lista blanca) | `400 VALIDATION_ERROR` | `Responder Error Configuracion` | **PASS** |
| **RO-03a** | `83` | Sin credencial en n8n | `dealers?code=eq.SYN-064` | `401 AUTH_CREDENTIAL_MISSING` (`4 ms`, `retryable: false`) | `Resultado Error HTTP` | **PASS** |
| **RO-03b** | `87` | Rol `anon` | `dealer_business_hours` | `401 AUTH_UNAUTHORIZED` (`SQLSTATE 42501`) | `Resultado Error HTTP` | **PASS** |
| **RO-04** | `88` | Asesor `SYN-064` (`70e609ce...`) | `dealers?code=eq.SYN-064` | `200 OK`, `row_count: 1`, `empty_result: false` (`SYN-064`) | `Resultado Consulta OK` | **PASS** |
| **RO-05B** | `89` | Asesor `SYN-064` (`70e609ce...`) | `dealers?code=eq.SYN-065` | `200 OK`, `row_count: 0`, `empty_result: true` | `Resultado Consulta OK` | **PASS** |
| **RO-05A** | `90` | Asesor `SYN-065` (`b6cdd42a...`) | `dealers?code=eq.SYN-065` | `200 OK`, `row_count: 1`, `empty_result: false` (`SYN-065`) | `Resultado Consulta OK` | **PASS** |
| **RO-05C** | `91` | Asesor `SYN-065` (`b6cdd42a...`) | `dealers?code=eq.SYN-064` | `200 OK`, `row_count: 0`, `empty_result: true` | `Resultado Consulta OK` | **PASS** |
| **RO-06** | N/A | N/A | Fallo 5xx / timeout en destino fijo | No inducido contra Supabase remoto | N/A | **BLOCKED** |

## Evidencias gráficas capturadas (`evidence/n8n/`)

- [`fig-11-supabase-readonly-workflow-canvas.png`](../n8n/fig-11-supabase-readonly-workflow-canvas.png) — Lienzo de 10 nodos en estado inactivo (`active: false`).
- [`fig-12-exec-88-ro04-syn064-own-dealer.png`](../n8n/fig-12-exec-88-ro04-syn064-own-dealer.png) — Ejecución `#88` (`RO-04`: `SYN-064` → `SYN-064`, `row_count: 1`).
- [`fig-13-exec-89-ro05b-syn064-query-syn065-empty.png`](../n8n/fig-13-exec-89-ro05b-syn064-query-syn065-empty.png) — Ejecución `#89` (`RO-05B`: `SYN-064` → `SYN-065`, `row_count: 0`).
- [`fig-14-exec-90-ro05a-syn065-own-dealer.png`](../n8n/fig-14-exec-90-ro05a-syn065-own-dealer.png) — Ejecución `#90` (`RO-05A`: `SYN-065` → `SYN-065`, `row_count: 1`).
- [`fig-15-exec-91-ro05c-syn065-query-syn064-empty.png`](../n8n/fig-15-exec-91-ro05c-syn065-query-syn064-empty.png) — Ejecución `#91` (`RO-05C`: `SYN-065` → `SYN-064`, `row_count: 0`).
