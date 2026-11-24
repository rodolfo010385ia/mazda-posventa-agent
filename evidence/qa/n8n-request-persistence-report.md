# Reporte de Pruebas — Workflow `Mazda Posventa - Request Persistence DEV` (`ebP8p6MfX7NmVlef`)

- **Workflow:** `Mazda Posventa - Request Persistence DEV` (`ebP8p6MfX7NmVlef`, `active: false`, `10` nodos).
- **Credencial local utilizada:** `Supabase Local Service Role Auth` (`httpCustomAuth`, creada manualmente en n8n local apuntando a `http://supabase_kong_mazda-posventa-agent:8000/rest/v1/rpc/create_service_request`).
- **JSON exportado y verificado:** [`n8n/workflows/mazda-posventa-request-persistence-dev-sanitized.json`](../../n8n/workflows/mazda-posventa-request-persistence-dev-sanitized.json) (`PASS` en validación de importabilidad y ausencia de secretos/credenciales mediante `python/test_assistant_core.py`).

## Matriz de pruebas de aceptación (`8/8 PASS`)

| # | Escenario | `executionId` | Resultado observado en n8n | `sanitized_log` (sin PII) | Estado |
|---|---|---|---|---|---|
| 1 | Solicitud válida (`HTTP 201`) | `94` | HTTP `201 Created`, `REQ-SYN-A11474FF42`, `confirmed` (`Cita confirmada`) | `ok: true`, `request_id`, sin teléfono/correo/síntomas | **PASS** |
| 2 | Repetición con misma clave y mismo payload (`HTTP 200`) | `95` | HTTP `200 OK`, `idempotent_replay: true`, mismo `request_id` | `idempotent_replay: true`, `http_status: 200` | **PASS** |
| 3 | Misma clave y payload distinto (`HTTP 409`) | `96` | HTTP `409 Conflict`, `IDEMPOTENCY_CONFLICT` | `error_code: "IDEMPOTENCY_CONFLICT"` | **PASS** |
| 4 | Teléfono ya registrado sin identidad verificada (`HTTP 409`) | `97` | HTTP `409 Conflict`, `PHONE_ALREADY_REGISTERED` (sin PII) | `error_code: "PHONE_ALREADY_REGISTERED"` | **PASS** |
| 5 | Falta de aviso de privacidad (`HTTP 422`) | `98` | HTTP `422 Unprocessable Entity`, `PRIVACY_NOTICE_REQUIRED` | `error_code: "PRIVACY_NOTICE_REQUIRED"` | **PASS** |
| 6 | Dealer inexistente (`SYN-999`, `HTTP 404`) | `99` | HTTP `404 Not Found`, `RESOURCE_NOT_FOUND` | `error_code: "RESOURCE_NOT_FOUND"` | **PASS** |
| 7 | Payload mal formado (`HTTP 400`) | `92` | `Responder Error Validacion`, `http_status: 400`, `VALIDATION_ERROR` | N/A (rechazado previo a HTTP) | **PASS** |
| 8 | Credencial ausente / Supabase local no disponible (`HTTP 503`) | `93` | `2 ms` (0 reintentos) → `http_status: 503`, `AUTH_CREDENTIAL_MISSING` sin PII ni secretos | `error_code: "AUTH_CREDENTIAL_MISSING"` | **PASS** |
