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

**Cablear la integración V1 entre el Orquestador (`0Vb7ADxHr6UglI59`) y Persistencia (`ebP8p6MfX7NmVlef`) mediante `Execute Sub-workflow` conforme a [`docs/arquitectura/n8n-integration-contract-v1.md`](arquitectura/n8n-integration-contract-v1.md)**

1. **Contrato V1 y decisiones cerradas (`contract_version: "1.0"`):** entorno DEV coherente en Supabase local, `Execute Sub-workflow` + `Execute Workflow Trigger`, matriz de estados de negocio vs HTTP, reglas HOTL, reintentos con la misma `idempotency_key` y aislamiento de `service_role`.
2. **Bloqueos / pendientes previos al cableado:** agregar `Execute Workflow Trigger` en lectura y persistencia (sin activar workflows), definir/cargar seed sintético de `maintenance_catalog` en Supabase local si se consulta en vivo, y autorizar el commit local del contrato V1.

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
