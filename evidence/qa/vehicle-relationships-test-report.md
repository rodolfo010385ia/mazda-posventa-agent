# Reporte de Pruebas — Modelo Persona–Vehículo e Historial Permanente (`feat/n8n-request-persistence`)

> Distinción obligatoria de niveles de evidencia: **Estática** vs **Local (Python / Supabase Docker)** vs **Remota (`BLOCKED`)**. No se ejecutaron migraciones ni escrituras en Supabase remoto.

## Resumen

| Nivel | Alcance | Resultado |
|---|---|---|
| **Estática** | Contratos JSON (`n8n/schemas/assistant-request.schema.json`, `assistant-response.schema.json`), workflows sin secretos y migración aditiva `005` | **PASS** |
| **Local (Python `unittest`)** | `python/test_assistant_core.py` (`13` pruebas) + `python/test_vehicle_relationships.py` (`10` pruebas que cubren los `11` escenarios obligatorios) | **23/23 PASS** (`0.018s`) |
| **Local (Supabase pgTAP)** | `npx --no-install supabase db reset --local` + `npx --no-install supabase test db --local` (`rls_advisor_isolation.test.sql` + `vehicle_customer_relationships.test.sql`) | **64/64 PASS** (`48 + 16` aserciones) |
| **Remoto (Supabase remoto / n8n activo)** | Aplicación de migración `005` y pruebas de escritura reales en Supabase remoto | **BLOCKED** (no autorizado en esta etapa) |

## Detalle de escenarios verificados localmente (`test_vehicle_relationships.py` + `vehicle_customer_relationships.test.sql`)

| # | Escenario | Python (`unittest`) | pgTAP local | Remoto |
|---|---|---|---|---|
| 1 | Una persona relacionada con dos vehículos | **PASS** (`test_01`) | **PASS** (2 relaciones en `padre`) | **BLOCKED** |
| 2 | Dos o más personas relacionadas simultáneamente con un mismo vehículo | **PASS** (`test_02`, incluye teléfono compartido sin fusión) | **PASS** (`padre` + `madre` en `v_veh_a`) | **BLOCKED** |
| 3 | Persona A solicita cita y persona B lleva el vehículo | **PASS** (`test_03`) | **PASS** (`REQ-VCR-001`) | **BLOCKED** |
| 4 | Misma persona solicita y lleva el vehículo | **PASS** (`test_04`) | **PASS** (`REQ-VCR-002`) | **BLOCKED** |
| 5 | Solicitud sin conocer aún quién llevará el vehículo (`null`) | **PASS** (`test_05`) | **PASS** (`REQ-VCR-003`) | **BLOCKED** |
| 6 | Venta del vehículo: cerrar relaciones anteriores y registrar nuevo `owner` sin cambiar `vehicle_id` | **PASS** (`test_06_y_07`) | **PASS** (`valid_until` en 2 previas, 1 `owner` vigente) | **BLOCKED** |
| 7 | Solicitudes, citas y eventos históricos intactos tras la venta | **PASS** (`test_06_y_07`) | **PASS** (2 solicitudes conservan `vehicle_id`) | **BLOCKED** |
| 8 | Nuevo contacto no obtiene teléfonos, correos ni notas del cliente anterior | **PASS** (`test_08`) | **PASS** (por diseño de consulta técnica + política dealer-scoped) | **BLOCKED** |
| 9 | Aislamiento RLS por concesionaria y privilegios mínimos (`anon` / `authenticated`) | **PASS** (`test_09`, incluye backfill `legacy_association`) | **PASS** (`42501` en `INSERT` `authenticated` y `SELECT` `anon`; aislamiento `SYN-064` vs `SYN-065`) | **BLOCKED** |
| 10 | Reintento idempotente sin duplicar clientes, vehículos ni solicitudes | **PASS** (`test_10`) | N/A (regla de idempotencia validada en Python y restricción `UNIQUE` en esquema) | **BLOCKED** |
| 11 | Compatibilidad de payloads anteriores y rechazo controlado de `vehicle_brought_by` inválido | **PASS** (`test_11`) | N/A (contrato JSON/Python) | **BLOCKED** |
