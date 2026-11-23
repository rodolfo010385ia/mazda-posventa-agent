# Siguiente Tarea — `mazda-posventa-agent`

## Último punto de control

- **Rama:** `feat/n8n-request-persistence`
- **Commit:** `5ce2ad926fe4e6095e50175aae8216952ff44094` (`feat: add vehicle-customer relationship model`)
- **Estado de `HEAD`:** limpio respecto al commit anterior; sin cambios en `main`, sin `push` ni migraciones remotas ejecutadas.

## Trabajo terminado en esta unidad

- Migraciones aditivas locales `005` (`20261122000500_vehicle_customer_relationships.sql`) y `006` (`20261122000600_vehicle_relationships_hardening.sql`) con índices `M-01`/`M-02` y política RLS `L-01`.
- Contratos [`n8n/schemas/assistant-request.schema.json`](../n8n/schemas/assistant-request.schema.json) y [`assistant-response.schema.json`](../n8n/schemas/assistant-response.schema.json) actualizados con paridad de validación (`L-02`) y compatibilidad retroactiva.
- Lógica espejo y pruebas Python (`26/26 PASS` en `0.020s`) y pruebas locales `pgTAP` (`73/73 PASS` en `3` archivos).
- Reportes QA en `evidence/qa/vehicle-relationships-*.md` y documentación técnica en [`docs/arquitectura/n8n-request-persistence-model.md`](arquitectura/n8n-request-persistence-model.md).

## Siguiente tarea autorizable

**Implementar y probar en local el workflow `02 - Mazda Posventa - Aprobacion Humana` conectado a `process_advisor_decision` (`TAREA 8.5.2`) — y consolidar commit de etapa 8.4**

1. **Auditoría de `02` completada (`TAREA 8.5.1`):** identificadas 5 brechas en [`n8n/workflows/02-mazda-posventa-human-approval.json`](../n8n/workflows/02-mazda-posventa-human-approval.json) para integrarlo de forma segura con `public.process_advisor_decision(p_payload jsonb)` usando JWT de asesor + `ANON_KEY` local (sin `service_role`).
2. **Siguiente incremento recomendado:**
   - Opción A: crear el commit local pendiente de la etapa 8.4 (`human-approval-design.md`, migraciones `008`/`009`, pruebas `process_advisor_decision_rpc.test.sql`, docs).
   - Opción B (`TAREA 8.5.2`): importar/actualizar `02` en n8n local (`active: false`), conectarlo a `POST .../rest/v1/rpc/process_advisor_decision` con `{"p_payload": ...}`, `apikey` local y JWT del asesor, y probar los flujos `200`/`401`/`403`/`404`/`409`/`422`.

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
