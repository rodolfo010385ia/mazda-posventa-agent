# Evidencias visuales de n8n — Integración Supabase de Solo Lectura

Capturas reales de la instancia local n8n 2.47.5 sobre el workflow `Mazda Posventa - Supabase Read Only DEV` (`DpTKZWpjuEOapw1u`, estado inactivo `active: false`), ejecutado con datos 100% sintéticos y sin exponer secretos de credenciales:

- `fig-11-supabase-readonly-workflow-canvas.png`: Lienzo de los 10 nodos (`Manual Trigger`, validación con destino fijo, `HTTP Request GET` con `retryOnFail: false` y ramas de salida/error) en estado inactivo.
- `fig-12-exec-88-ro04-syn064-own-dealer.png`: Ejecución `#88` (`RO-04`) — salida del nodo `Resultado Consulta OK` mostrando `row_count: 1`, `empty_result: false` para el asesor `SYN-064` consultando su propia concesionaria `SYN-064`.
- `fig-13-exec-89-ro05b-syn064-query-syn065-empty.png`: Ejecución `#89` (`RO-05B`) — salida del nodo `Resultado Consulta OK` mostrando `row_count: 0`, `empty_result: true` cuando el asesor `SYN-064` intenta consultar `SYN-065`.
- `fig-14-exec-90-ro05a-syn065-own-dealer.png`: Ejecución `#90` (`RO-05A`, contraprueba positiva) — salida del nodo `Resultado Consulta OK` mostrando `row_count: 1`, `empty_result: false` para el asesor `SYN-065` consultando su propia concesionaria `SYN-065`.
- `fig-15-exec-91-ro05c-syn065-query-syn064-empty.png`: Ejecución `#91` (`RO-05C`, aislamiento simétrico) — salida del nodo `Resultado Consulta OK` mostrando `row_count: 0`, `empty_result: true` cuando el asesor `SYN-065` intenta consultar `SYN-064`.
