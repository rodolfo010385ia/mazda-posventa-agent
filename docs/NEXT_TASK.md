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

**Revisar e integrar los cambios de `feat/n8n-request-persistence` (workflow `Mazda Posventa - Request Persistence DEV` validado `8/8 PASS` en local) y planear el enlace controlado desde canales / orquestador**

1. **Workflow independiente validado (`ebP8p6MfX7NmVlef`, `active: false`):** `8/8` pruebas de aceptación aprobadas en n8n 2.47.5 local (`exec 92`–`99`: `400`, `503`, `201`, `200`, `409` x2, `422`, `404`) usando `Supabase Local Service Role Auth`, y exportación saneada verificada en [`n8n/workflows/mazda-posventa-request-persistence-dev-sanitized.json`](../n8n/workflows/mazda-posventa-request-persistence-dev-sanitized.json).
2. **Siguiente paso cuando autorices:** hacer commit local de los entregables del workflow, revisar PR hacia `main` o continuar con la integración de aprobación humana / canales.

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
