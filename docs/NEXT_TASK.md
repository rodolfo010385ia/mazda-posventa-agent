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

**Integrar el Orquestador (`0Vb7ADxHr6UglI59`) con Lectura (`DpTKZWpjuEOapw1u`) y Persistencia (`ebP8p6MfX7NmVlef`)**

1. **Subworkflow de Lectura (`DpTKZWpjuEOapw1u`) completado y versionado (`TAREA 8.2.5` y `8.2.6`):** aislamiento por `dealer_id=eq.<uuid>`, envoltura V1 normalizada en todas las ramas, pruebas aprobadas para los 3 recursos (`dealers` `exec 106`, `availability_slots` `exec 107`, aislamiento `SYN-065` `exec 108`, validación `exec 109`, `dealer_business_hours` `exec 110`) y exportación sanitizada actualizada en [`n8n/workflows/mazda-posventa-supabase-readonly-dev-sanitized.json`](../n8n/workflows/mazda-posventa-supabase-readonly-dev-sanitized.json) (`16` nodos, `18` conexiones, `active: false`).
2. **Siguiente paso técnico:** cablear el Orquestador (`0Vb7ADxHr6UglI59`) con Lectura (`DpTKZWpjuEOapw1u`) y Persistencia (`ebP8p6MfX7NmVlef`) mediante `Execute Sub-workflow` conforme a [`docs/arquitectura/n8n-integration-contract-v1.md`](arquitectura/n8n-integration-contract-v1.md).
3. **Respaldo Git:** preparar commit local en `feat/n8n-request-persistence` con los cambios validados cuando se autorice.

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
