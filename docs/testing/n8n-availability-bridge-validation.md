# Validación operativa en n8n local: `mazda-posventa-availability-bridge-dev-sanitized.json` (TAREAS 8.7.48 y 8.7.48-B)

> **Rama:** `test/n8n-availability-bridge-validation` (basada en `feature/chatbot-availability-integration` `599fcb6`).
> **Entorno comprobado:** n8n `2.47.5` (Docker `http://127.0.0.1:5678`, workflow `sVZ32jQP5pCTSlSF`, **`active: false`**), FastAPI `0.165.0` (`http://127.0.0.1:8000` / `host.docker.internal:8000`), Supabase local (`127.0.0.1:54321`).

## 1. Preparación e importación segura

- Workflow importado en n8n local con ID `sVZ32jQP5pCTSlSF` manteniendo **`active: false`** (sin publicación pública).
- Credencial `httpHeaderAuth` (`FastAPI Availability Internal Key`, header `X-API-Key`) configurada exclusivamente en n8n local (no exportada en JSON ni en Git).
- Evidencia visual del canvas inactivo: `evidence/n8n/cap-35-availability-bridge-canvas.png`.

## 2. Resultados observados en n8n 2.47.5 (`Execute workflow` / `/webhook-test/...`)

| Caso | Ruta / Flujo | `executionId` | Resultado observado | Evidencia |
|---|---|---|---|---|
| **A.1 / A.2 / A.3** | `POST /webhook-test/v1/mazda-posventa/availability-hold` (slot disponible) | `#266` (`411 ms`) | **PASS** — `HTTP 201`, `hold_id: 5ba560d1-c76f-4bec-9010-48fa56dc0575`, `status: active`, `appointment_confirmed: false`, persistido en `public.slot_holds` (`1` fila) | `evidence/n8n/cap-36-availability-hold-201-exec.png` |
| **A.4 / A.8** | Reintento idempotente con el mismo `hold_token` | `#267` (`305 ms`) | **PASS** — `HTTP 201`, devolvió exactamente el mismo `hold_id`, `slot_holds count = 1` (0 duplicados) | Salida directa n8n + consulta Supabase local |
| **A.5 (cierre 8.7.48-B)** | `POST /webhook-test/v1/mazda-posventa/availability-hold` sobre slot sin capacidad (`held_count = 1`) | `#269` (`338 ms`) | **PASS** — FastAPI devolvió `409 Conflict` y n8n devolvió **`HTTP 409`** (`ok: false`, `AVAILABILITY_CONFLICT`, `appointment_confirmed: false`); `0` apartados creados en `slot_holds` | `evidence/n8n/cap-37-availability-hold-409-exec.png` + log `uvicorn` |
| **B.1 (cierre 8.7.48-B)** | `POST /webhook-test/v1/mazda-posventa/appointment-confirm` con `hold_token` inexistente | `#270` (`263 ms`) | **PASS** — FastAPI devolvió `409 Conflict` y n8n devolvió **`HTTP 409`** (`ok: false`, `AVAILABILITY_CONFLICT`, `appointment_confirmed: false`); `0` citas creadas en `appointments` | `evidence/n8n/cap-38-appointment-confirm-409-exec.png` + log `uvicorn` |

## 3. Análisis de integración con aprobación humana (`02-mazda-posventa-human-approval.json` y `process_advisor_decision`)

Se inspeccionaron [`n8n/workflows/02-mazda-posventa-human-approval.json`](../n8n/workflows/02-mazda-posventa-human-approval.json) (`SHoMcRAQzd7H16ZX`, `active: false`) y `public.process_advisor_decision` ([`20261122000900_process_advisor_decision_rpc.sql`](../../supabase/migrations/20261122000900_process_advisor_decision_rpc.sql)):

- **Brecha arquitectónica identificada (no forzada):**
  1. `process_advisor_decision` (acción `approve`) verifica `reserved_count >= capacity` sin considerar `held_count`/`slot_holds`, incrementa `reserved_count + 1` directamente e inserta la cita en `public.appointments`.
  2. El flujo de disponibilidad (`011` + FastAPI `POST /api/v1/appointments` + `confirm_appointment_from_slot`) espera convertir un `hold` activo (`held_count - 1`, `reserved_count + 1`) e insertar en `public.appointments`.
  3. Si existe un `hold` activo (`held_count = 1` en slot de `capacity = 1`) y luego se ejecuta `process_advisor_decision` (`approve`), `reserved_count + held_count <= capacity` (`chk_availability_slots_capacity_total`) rechazaría la operación (`23514`); y si ya se creó la cita en `process_advisor_decision`, una llamada posterior a `POST /api/v1/appointments` fallaría por `uq_appointments_one_active_per_request`.
  4. Por tanto, la secuencia integrada `hold -> aprobación humana -> appointment-confirm` requiere alinear `process_advisor_decision` (soportar `hold_token` o separar aprobación de reserva) o adaptar `02-mazda-posventa-human-approval.json` para delegar la confirmación final en `POST /api/v1/appointments`.

## 4. Diferencia entre ejecución real en n8n y pruebas de API

- **Ejecución real en n8n 2.47.5 (`/webhook-test/...`, `active: false`):** valida los nodos `Webhook`, `Code` (validación y formateo de errores `httpRequest` v4.2), credenciales `httpHeaderAuth` en contenedor Docker (`host.docker.internal:8000`) y respuestas HTTP hacia FastAPI + Supabase local (`#266`, `#267`, `#269`, `#270`).
- **Pruebas automatizadas `pytest` (`tests/api/test_chatbot_availability_integration.py` y `test_availability_api.py`):** cubren adicionalmente los 15 escenarios de extremo a extremo incluyendo concurrencia, JWT de Supabase Auth, aislamiento de sucursales (`403`) y expiración de holds mediante un puente HTTP equivalente en memoria para evitar dependencia de UI manual en CI/regresión.

## 5. Regresión y seguridad

- `npx supabase test db`: **199/199 PASS** (`Files=7, Tests=199`).
- Regresión previa de la misma rama sin cambios en código Python/SQL: `pytest` **20/20 PASSED**, `unittest` **45/45 OK**.
- Seguridad: workflow `active: false`, cero secretos en Git/logs/capturas, datos 100 % sintéticos y sin cambios en Supabase remoto.
