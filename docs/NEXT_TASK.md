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

**Conectar el RPC `public.create_service_request(p_payload jsonb)` al workflow de persistencia en n8n (en borrador inactivo `active: false`) y autorizar revisión/PR**

1. **Migración `007` y RPC ya implementados localmente:** `20261122000700_create_service_request_rpc.sql` (`normalize_phone_e164` restringida a `service_role`, unicidad en `customers.phone`, `customer_phone_audit`, `update_customer_phone` y `create_service_request` con `response.status` real en PostgREST y clasificación por `CONSTRAINT_NAME`) validados en `pgTAP` local (`93/93 PASS`), Python (`26/26 PASS`) y peticiones HTTP reales contra PostgREST local (`201`, `200`, `400`, `401`, `409`, `422`).
2. **Integración n8n (cuando se autorice):** invocar `POST /rest/v1/rpc/create_service_request` desde n8n local con credencial `service_role` fuera de Git/exportaciones, manteniendo el workflow inactivo hasta validación.

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
