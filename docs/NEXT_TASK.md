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

**Crear la credencial local de asesor de solo lectura en n8n (`Supabase Local Advisor ReadOnly Auth`) y conectar el Orquestador (`0Vb7ADxHr6UglI59`) vía `Execute Sub-workflow`**

1. **Workflows hijos ya preparados (`11` nodos cada uno, `active: false`):**
   - `DpTKZWpjuEOapw1u` (`Supabase Read Only DEV`): `Execute Workflow Trigger` + destino local `http://supabase_kong_mazda-posventa-agent:8000/rest/v1`. Bloqueo actual: `CrS13gCDuYhQQVnj` apunta al JWT remoto, por lo que `exec 101` devolvió `401 AUTH_UNAUTHORIZED` contra Kong local hasta crear la credencial local de solo lectura.
   - `ebP8p6MfX7NmVlef` (`Request Persistence DEV`): `Execute Workflow Trigger` + `Webhook` + `Envelope V1` / `Response V1` verificado (`exec 102`: HTTP `201`, `confirmed`).
2. **Siguiente paso cuando autorices:** hacer commit de los cambios de sub-workflows, crear la credencial local de solo lectura en n8n UI y cablear `0Vb7ADxHr6UglI59` vía `Execute Sub-workflow`.

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
