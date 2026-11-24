# Consolidación de ramas y arquitectura unificada (TAREA 8.7.47)

> **Alcance:** Consolidación estrictamente local en la rama `integration/mazda-posventa-unified` sin modificar `main`, sin eliminar ramas originales y sin cambios en Supabase remoto.

## 1. Ramas y commits de origen

- **Base común (`main`):** `917f45c` (`Merge pull request #5 from rodolfo010385ia/feat/supabase-n8n-readonly-integration`).
- **Rama 1 (`feat/n8n-request-persistence`):** commit `ac68f40` (36 commits exclusivos sobre `main`: modelo persona–vehículo, RPCs `create_service_request` y `process_advisor_decision`, notificaciones, chatbot web, portal/panel asesor, proxy local, workflows n8n DEV y pruebas).
- **Rama 2 (`feature/branch-availability-model`):** commit `0d66443` (2 commits exclusivos sobre `main`: modelo de disponibilidad por sucursal `8971998` y API REST `/api/v1` en FastAPI `0d66443`).

## 2. Procedimiento de consolidación

1. Creación de `integration/mazda-posventa-unified` desde `main` (`917f45c`).
2. `git merge --no-ff feat/n8n-request-persistence` (merge limpio sin conflictos).
3. `git merge --no-ff feature/branch-availability-model` (conflictos únicamente en `docs/PROJECT_STATUS.md` y `docs/DECISIONES_TECNICAS.md`, resueltos combinando ambos historiales).
4. Renumeración cronológica de las migraciones de disponibilidad (`005`/`006` → `011`/`012`) para mantener el orden posterior a `20261123001000_notification_events.sql`.
5. Actualización de fixtures de prueba en `branch_availability_model.test.sql` y `tests/api/test_availability_api.py` para cumplir con la restricción `NOT NULL` + E.164 en `customers.phone` introducida en la migración `007`.

## 3. Tabla de migraciones (antes y después)

| Orden | Archivo antes | Archivo consolidado | Origen |
|---|---|---|---|
| 001–004 | `20261119000100`..`20261120000400` | Sin cambios | `main` |
| 005 | `20261122000500_vehicle_customer_relationships.sql` | Sin cambios | `feat/n8n-request-persistence` |
| 006 | `20261122000600_vehicle_relationships_hardening.sql` | Sin cambios | `feat/n8n-request-persistence` |
| 007 | `20261122000700_create_service_request_rpc.sql` | Sin cambios | `feat/n8n-request-persistence` |
| 008 | `20261122000800_approval_states_and_events_extension.sql` | Sin cambios | `feat/n8n-request-persistence` |
| 009 | `20261122000900_process_advisor_decision_rpc.sql` | Sin cambios | `feat/n8n-request-persistence` |
| 010 | `20261123001000_notification_events.sql` | Sin cambios | `feat/n8n-request-persistence` |
| 011 | `20261123000500_branch_availability_model.sql` | `20261123001100_branch_availability_model.sql` | `feature/branch-availability-model` |
| 012 | `20261123000600_branch_availability_rls_and_grants.sql` | `20261123001200_branch_availability_rls_and_grants.sql` | `feature/branch-availability-model` |

## 4. Conflictos detectados y solución

- **Documentación (`docs/PROJECT_STATUS.md`, `docs/DECISIONES_TECNICAS.md`):** resueltos manualmente integrando todas las entradas y decisiones de ambas líneas.
- **Orden de migraciones SQL:** `20261123000500`/`000600` ordenaban antes de `20261123001000`; renumeradas a `20261123001100` y `20261123001200`.
- **Compatibilidad de esquema (`customers.phone`):** la migración `007` exige `phone NOT NULL` en formato E.164; se agregó teléfono sintético E.164 en los fixtures de `branch_availability_model.test.sql` y `tests/api/test_availability_api.py`.
- **Compatibilidad `process_advisor_decision` (`009`) con `appointments` (`011`):** `009` inserta `(id, request_id, slot_id, status, confirmation_code, confirmed_at)` sin pasar `dealer_id`/`service_id`/`hold_id`, lo cual es compatible porque esas columnas nuevas en `011` son nullable y la restricción `chk_availability_slots_capacity_total` protege el cupo total.

## 5. Arquitectura unificada

```mermaid
flowchart LR
    Web["Portal Web + Chatbot HTML"] --> Proxy["Proxy Local (dev_panel_server.py)"]
    Web -. "TAREA 8.7.46 (pendiente)" .-> FastAPI
    Proxy --> N8N["n8n local (workflows DEV inactivos)"]
    N8N --> FastAPI["FastAPI /api/v1"]
    N8N --> Supabase["Supabase Local (001-012 + seeds 02-03)"]
    FastAPI --> Supabase
```

## 6. Pruebas ejecutadas y resultados

- `npx supabase db reset`: **PASS** (12 migraciones `001`–`012` + seeds `02`–`03` aplicados desde base vacía).
- `npx supabase test db`: **PASS — 7 archivos, 199/199 aserciones aprobadas**.
- `.venv/bin/python -m pytest -v tests/api/test_availability_api.py`: **PASS — 15/15 pruebas aprobadas**.
- `.venv/bin/python -m unittest discover -s python -p "test_*.py" -v`: **PASS — 45/45 pruebas aprobadas**.
- Revisión estática de `n8n/workflows/*.json` y `frontend/`: 7 workflows con `active: false` y sin secretos reales; `frontend/` sin exposición de `service_role`.

## 7. Pendientes

- Ejecutar la **TAREA 8.7.46** (conectar el chatbot web con la API `/api/v1` vía n8n) sobre esta rama consolidada.
- Mantener sin `push`, sin PR y sin cambios remotos hasta autorización expresa.
