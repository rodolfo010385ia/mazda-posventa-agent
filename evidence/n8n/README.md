# Evidencias visuales de n8n — Integración Supabase de Solo Lectura

Capturas reales de la instancia local n8n 2.47.5 sobre el workflow `Mazda Posventa - Supabase Read Only DEV` (`DpTKZWpjuEOapw1u`, estado inactivo `active: false`), ejecutado con datos 100% sintéticos y sin exponer secretos de credenciales:

- `fig-11-supabase-readonly-workflow-canvas.png`: Lienzo de los 10 nodos (`Manual Trigger`, validación con destino fijo, `HTTP Request GET` con `retryOnFail: false` y ramas de salida/error) en estado inactivo.
- `fig-12-exec-88-ro04-syn064-own-dealer.png`: Ejecución `#88` (`RO-04`) — salida del nodo `Resultado Consulta OK` mostrando `row_count: 1`, `empty_result: false` para el asesor `SYN-064` consultando su propia concesionaria `SYN-064`.
- `fig-13-exec-89-ro05b-syn064-query-syn065-empty.png`: Ejecución `#89` (`RO-05B`) — salida del nodo `Resultado Consulta OK` mostrando `row_count: 0`, `empty_result: true` cuando el asesor `SYN-064` intenta consultar `SYN-065`.
- `fig-14-exec-90-ro05a-syn065-own-dealer.png`: Ejecución `#90` (`RO-05A`, contraprueba positiva) — salida del nodo `Resultado Consulta OK` mostrando `row_count: 1`, `empty_result: false` para el asesor `SYN-065` consultando su propia concesionaria `SYN-065`.
- `fig-15-exec-91-ro05c-syn065-query-syn064-empty.png`: Ejecución `#91` (`RO-05C`, aislamiento simétrico) — salida del nodo `Resultado Consulta OK` mostrando `row_count: 0`, `empty_result: true` cuando el asesor `SYN-065` intenta consultar `SYN-064`.

## Evidencias técnicas U3 T3.4 (`TAREA 8.7.26`, `2026-11-23`, `active: false`)

- `cap-07-orchestrator-dev-canvas.png`: Lienzo completo (`14` nodos, `Inactive`) de `Mazda Posventa Agent - Orchestrator DEV` (`0Vb7ADxHr6UglI59`, ejecución simulada en DEV).
- `cap-07-workflow-02-approval-canvas.png`: Lienzo completo (`6` nodos, `Inactive`) de `02 - Mazda Posventa - Aprobacion Humana` (`SHoMcRAQzd7H16ZX`).
- `cap-07-workflow-03-notifications-canvas.png`: Lienzo completo (`16` nodos, `Inactive`) de `Mazda Posventa - Notification Processing DEV` (`PVCgj6vdNUmyMg17`).
- `cap-11-http-node-credential-masked.png`: Inspector de nodo `RPC Claim Notification` en `PVCgj6vdNUmyMg17` mostrando selector de credencial `Supabase Local Service Role Auth` sin revelar secretos.
- `cap-16-exec-64-tc04-prompt-injection.png`: Ejecución histórica `#64` (`TC-04`, simulada en DEV) en `0Vb7ADxHr6UglI59` deteniéndose en `Responder Bloqueo o Validacion` con `is_prompt_injection: true` (HTTP `403`).
- `cap-17-exec-194-ehostunreach-retry-pending.png`: Ejecución histórica `#194` (E2E local) en `PVCgj6vdNUmyMg17` mostrando falla `EHOSTUNREACH` hacia Mailpit y clasificación hacia `retry_pending`.
- `cap-18-error-handling-classify-delivery.png`: Configuración de `Send Email via Mailpit` en `PVCgj6vdNUmyMg17` (`On Error: Continue (using error output)`).
- `cap-19-exec-195-recovered-sent.png`: Ejecución histórica `#195` (E2E local) en `PVCgj6vdNUmyMg17` mostrando recuperación tras lock expirado y `Build Sanitized Summary` con `sent`.
