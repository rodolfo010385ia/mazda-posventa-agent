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

**Diseñar e implementar la capa de persistencia transaccional de solicitudes (`RPC SQL + workflow n8n de persistencia`)**

1. **RPC SQL transaccional (`SECURITY DEFINER`, `SET search_path = ''`):**
   - Registrar de forma atómica `customers` (solicitante y, si aplica, portador del vehículo), `vehicles`, `vehicle_customer_relationships` y `service_requests` con control de `idempotency_key`.
   - Validar que `valid_from` no se programe en el futuro (`valid_from <= now()`) ni se cierre con `valid_until > now()` mientras relación activa equivalga a `valid_until IS NULL`.
2. **Pruebas locales:** ampliar `pgTAP` y `unittest` para cubrir el RPC transaccional, reintentos idempotentes y rechazos de vigencias futuras.
3. **Integración n8n (en borrador inactivo `active: false`):** conectar el flujo de persistencia tras autorización y sin exponer credenciales ni `service_role`.

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
