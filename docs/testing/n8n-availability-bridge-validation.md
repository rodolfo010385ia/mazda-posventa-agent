# Validación operativa en n8n local: `mazda-posventa-availability-bridge-dev-sanitized.json` (TAREA 8.7.48)

> **Rama:** `test/n8n-availability-bridge-validation` (basada en `feature/chatbot-availability-integration` `599fcb6`).
> **Entorno comprobado:** n8n `2.47.5` (Docker `http://127.0.0.1:5678`), FastAPI `0.165.0` (`http://127.0.0.1:8000` / `host.docker.internal:8000`), Supabase local (`127.0.0.1:54321`).

## 1. Preparación e importación segura

- Workflow importado en n8n local con ID `sVZ32jQP5pCTSlSF` manteniendo **`active: false`** (sin publicación pública).
- Credencial `httpHeaderAuth` (`FastAPI Availability Internal Key`, header `X-API-Key`) configurada exclusivamente en n8n local (no exportada en JSON ni en Git).
- Evidencia visual del canvas inactivo: `evidence/n8n/cap-35-availability-bridge-canvas.png`.

## 2. Resultados observados en n8n 2.47.5 (`Execute workflow` / `/webhook-test/...`)

| Caso | Ruta / Flujo | Resultado observado | Evidencia |
|---|---|---|---|
| **A.1 / A.2 / A.3** | `POST /webhook-test/v1/mazda-posventa/availability-hold` (slot disponible) | **PASS** — `HTTP 201`, `hold_id: 5ba560d1-c76f-4bec-9010-48fa56dc0575`, `status: active`, `appointment_confirmed: false`, persistido en `public.slot_holds` (`1` fila) | `evidence/n8n/cap-36-availability-hold-201-exec.png` |
| **A.4 / A.8** | Reintento idempotente con el mismo `hold_token` | **PASS** — `HTTP 201`, devolvió exactamente el mismo `hold_id`, `slot_holds count = 1` (0 duplicados) | Salida directa n8n + consulta Supabase local |
| **A.5** | Solicitud sin capacidad en el mismo slot | **Hallazgo corregido / Parcial en n8n** — FastAPI devolvió `409 Conflict`, pero `httpRequest` v4.2 de n8n colocó el código bajo `res.error` haciendo que el nodo `Code` emitiera `503`. Se corrigió `Formatear Respuesta Hold` y `Formatear Respuesta Cita` en el JSON y se re-importó `sVZ32jQP5pCTSlSF`; la re-ejecución manual en test webhook dio `404` por expiración de escucha tras re-importación CLI. La propagación de `409` en FastAPI queda confirmada por logs de `uvicorn` y por `pytest` (`20/20`) | Log `uvicorn` (`409 Conflict`) + commit de corrección en JSON |
| **B.1 / B.2 / B.3 / B.4** | `v1/mazda-posventa/appointment-confirm` | **Pendiente / Dependencia documentada** — La aprobación humana real depende del workflow `02-mazda-posventa-human-approval.json` y `process_advisor_decision`; conforme a las reglas, no se simularon aprobaciones falsas. Los rechazos de hold inexistente/vencido (`409`) y confirmación válida (`201`) están cubiertos en la suite automatizada `pytest` (`20/20`) | `tests/api/test_chatbot_availability_integration.py` |

## 3. Regresión ejecutada tras el ajuste al workflow

- `.venv/bin/python -m pytest -v tests/api/test_chatbot_availability_integration.py tests/api/test_availability_api.py`: **20/20 PASSED**.
- `.venv/bin/python -m unittest discover -s python -p "test_*.py" -v`: **45/45 OK**.
- `npx supabase test db`: **199/199 PASS** (`Files=7, Tests=199`).
- Revisión de seguridad: `active: false` confirmado, cero secretos en `n8n/workflows/mazda-posventa-availability-bridge-dev-sanitized.json` y cero secretos en logs de FastAPI.
